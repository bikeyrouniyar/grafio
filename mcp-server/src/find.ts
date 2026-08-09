import type { GrafioClient } from "./client.js";
import type { ContextQueryResponse } from "./types.js";
import { formatContextResponse, formatImpactResponse } from "./formatters.js";
import { IMPACT_KEYWORDS, STRUCTURE_KEYWORDS, SYMBOL_FILLER } from "./intent.js";
import { deferToGrepMessage, thinContextMessage } from "./routing.js";

/**
 * code_graph_find — one-shot hybrid orchestrator.
 *
 * Classifies the query intent and runs the right sequence internally:
 *   - Impact question (rename / signature / breakage) → search → impact
 *   - Filepath + line given → discover(tight) directly
 *   - Everything else → search; escalate to discover only if the search
 *     returned more than one candidate the caller might need to disambiguate
 *
 * Output format mirrors the rest of formatters.ts: one-fact-per-line, no
 * markdown headers/bullets/bold. The old "## strategy" preamble and the
 * "### Symbol matches" bullet list cost ~120 tokens per call for no
 * navigational benefit — they're gone. The strategy is reported as a
 * single leading tag so callers can still see what was decided.
 *
 * Cache compatibility: routing here and responseCache.ts:intentBucket() both
 * import the same keyword lists from intent.ts, so cache hits land on
 * equivalent paths without a manual "keep in sync" dance.
 */

type Strategy =
  | "direct_discover"
  | "search_only"
  | "search_then_discover"
  | "search_then_impact";

interface FindArgs {
  repoId: string;
  query: string;
  filePath?: string;
  line?: number;
  maxNodes?: number;
}

// Heuristic classifier. Deterministic and transparent on purpose. Keyword
// lists live in intent.ts and are shared with responseCache's bucketing.
function classify(query: string, hasAnchor: boolean): Strategy {
  const q = query.toLowerCase();

  if (IMPACT_KEYWORDS.some((kw) => q.includes(kw))) {
    return "search_then_impact";
  }
  if (hasAnchor) {
    return "direct_discover";
  }
  if (STRUCTURE_KEYWORDS.some((kw) => q.includes(kw))) {
    return "search_then_discover";
  }
  // Conservative default: search only. Previously this fell through to
  // search_then_discover and paid a full ~2000-token discover bundle for
  // any query that didn't match a keyword — a "where is X" lookup was
  // costing the same as "trace X end to end". Now: cheap search; if the
  // model needs structure it can follow up with code_graph_discover.
  return "search_only";
}

// Smaller than the old default of 8. Bundles scale linearly with node
// count, and 4 nodes covers the anchor + direct callees + 1-2 callers,
// which answers most "what does X touch" questions. Callers who need
// more can pass maxNodes explicitly.
const DEFAULT_MAX_NODES = 4;
// Was 2000. With sibling enrichment off and gutter stripped, 800 is
// enough headroom for 4 nodes with short bodies plus signatures.
const DEFAULT_TOKEN_BUDGET = 800;

export async function runFind(client: GrafioClient, args: FindArgs): Promise<string> {
  const hasAnchor = Boolean(args.filePath && args.line);

  // Gate 1 (pre-call): a string/log/config lookup with no anchor is -EV —
  // Grafio doesn't index literals. Bounce to Grep without a daemon round-trip.
  if (!hasAnchor) {
    const defer = deferToGrepMessage(args.query);
    if (defer) return `find grep\n${defer}`;
  }

  const strategy = classify(args.query, hasAnchor);
  const maxNodes = args.maxNodes ?? DEFAULT_MAX_NODES;
  const lines: string[] = [`find ${strategy}`];

  // Path 1: caller already has a file+line anchor. Skip search, go straight to tight discover.
  if (strategy === "direct_discover") {
    const result = await client.contextQuery({
      repo_id: args.repoId,
      file_path: args.filePath as string,
      cursor_line: args.line as number,
      query: args.query,
      options: {
        max_nodes: maxNodes,
        max_token_budget: DEFAULT_TOKEN_BUDGET,
        detail: "code",
      },
    });
    // Gate 2 (post-call): graph found nothing structural here — redirect to a
    // targeted Read instead of returning an anchor-only bundle.
    const thin = thinContextMessage(result);
    if (thin) return `find thin\n${thin}`;
    lines.push(formatContextResponse(result, "code", "tight"));
    return lines.join("\n");
  }

  // All other paths: search first.
  const matches = await client.graphSearch({
    repo_id: args.repoId,
    query: extractSymbolTerm(args.query),
    limit: 5,
  });

  if (matches.length === 0) {
    lines.push(
      "no matches; for strings/logs/config use Grep (grafio doesn't index literals)"
    );
    return lines.join("\n");
  }

  // Compact match list — one node per line, no bullets/bold.
  lines.push(`matches (${matches.length}):`);
  for (const m of matches) {
    const fq = (m["fq_name"] as string | undefined) ?? (m["name"] as string | undefined);
    lines.push(`  ${m["kind"]} ${fq} ${m["file_path"]}:${m["start_line"]}`);
  }

  const top = matches[0];
  const topFile = top["file_path"] as string;
  const topLine = top["start_line"] as number;

  // Search-only: caller asked a lookup-style question. Return matches and stop.
  if (strategy === "search_only") {
    return lines.join("\n");
  }

  if (strategy === "search_then_impact") {
    const impact = await client.impactAnalysis({
      repo_id: args.repoId,
      file_path: topFile,
      line: topLine,
      depth: 1,
    });
    lines.push(formatImpactResponse(impact));
    return lines.join("\n");
  }

  // search_then_discover — escalate to a tight discover on the top match.
  const context = await client.contextQuery({
    repo_id: args.repoId,
    file_path: topFile,
    cursor_line: topLine,
    query: args.query,
    options: {
      max_nodes: maxNodes,
      max_token_budget: DEFAULT_TOKEN_BUDGET,
      detail: "code",
    },
  });
  // Gate 2: thin structural result — the search matches above are enough;
  // point at a Read rather than padding with an empty discover bundle.
  const thin = thinContextMessage(context);
  if (thin) {
    lines.push(thin);
    return lines.join("\n");
  }
  lines.push(renderContextCompact(context));
  return lines.join("\n");
}

/**
 * Extract a likely search term from a natural-language query. Deliberately
 * simple — predictable behavior over clever NLP. Priority:
 *   1. A route-style path ("/api/orders/{id}") → pass through; search indexes
 *      endpoints, and slashes must survive.
 *   2. A CamelCase or snake_case identifier → that's almost certainly the
 *      symbol the user means.
 *   3. Otherwise strip filler/ask-verb words and keep the remaining domain
 *      nouns in order ("trace the order flow" → "order flow"), so the search
 *      gets real terms instead of a full sentence. Falls back to the original
 *      query only if stripping leaves nothing.
 */
function extractSymbolTerm(query: string): string {
  const route = query.match(/\/[A-Za-z0-9_\-/{}:.]+/);
  if (route) return route[0];

  const camel = query.match(/\b[A-Z][a-zA-Z0-9]{2,}\b/);
  if (camel) return camel[0];
  const snake = query.match(/\b[a-z][a-z0-9_]{2,}_[a-z0-9_]+\b/);
  if (snake) return snake[0];

  const tokens = query
    .toLowerCase()
    .replace(/[^a-z0-9_]+/g, " ")
    .split(/\s+/)
    .filter((t) => t.length > 1 && !SYMBOL_FILLER.has(t));
  return tokens.length > 0 ? tokens.join(" ") : query;
}

function renderContextCompact(result: ContextQueryResponse): string {
  return formatContextResponse(result, "code", "tight");
}
