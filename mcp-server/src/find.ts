import type { GrafioClient } from "./client.js";
import type { ContextQueryResponse } from "./types.js";
import { formatContextResponse } from "./formatters.js";

/**
 * code_graph_find — one-shot hybrid orchestrator.
 *
 * Classifies the query intent and runs the right sequence internally:
 *   - Symbol lookup (class/method/function name) → search
 *   - Structure question (what calls / called by / flow) → search → discover(tight)
 *   - Impact question (rename / signature / breakage) → search → impact
 *   - Filepath + line given → discover(tight) directly
 *
 * Returns a bundled result labeled with the strategy used, so callers can see
 * what the tool decided.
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

// Heuristic classifiers. Kept deterministic and transparent on purpose.
const IMPACT_KEYWORDS = [
  "rename",
  "renaming",
  "impact",
  "breaking",
  "breaks",
  "callers",
  "who calls",
  "who uses",
  "safe to",
  "remove ",
  "deprecate",
  "change signature",
];

const STRUCTURE_KEYWORDS = [
  "what does",
  "what calls",
  "how does",
  "flow",
  "call graph",
  "calls",
  "called by",
  "depends on",
  "uses",
  "touches",
];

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
  // Default: structural discovery via search → discover. Cheaper to over-invest
  // in structure once than under-invest and trigger a reflex Read later.
  return "search_then_discover";
}

export async function runFind(client: GrafioClient, args: FindArgs): Promise<string> {
  const hasAnchor = Boolean(args.filePath && args.line);
  const strategy = classify(args.query, hasAnchor);
  const maxNodes = args.maxNodes ?? 8;

  let out = `## code_graph_find — strategy: \`${strategy}\`\n\n`;

  // Path 1: caller already has a file+line anchor. Skip search, go straight to tight discover.
  if (strategy === "direct_discover") {
    const result = await client.contextQuery({
      repo_id: args.repoId,
      file_path: args.filePath as string,
      cursor_line: args.line as number,
      query: args.query,
      options: { max_nodes: maxNodes, max_token_budget: 2000, detail: "code" },
    });
    out += formatContextResponse(result, "code", "tight");
    return out;
  }

  // Path 2 & 3 & 4: need search first.
  const matches = await client.graphSearch({
    repo_id: args.repoId,
    query: extractSymbolTerm(args.query),
    limit: 5,
  });

  if (matches.length === 0) {
    out +=
      `_No symbols matched the search term._ ` +
      `If you're looking for a string literal, log message, config key, or env var, use **Grep** — ` +
      `Grafio doesn't index strings. ` +
      `If you expected a symbol, reformulate the query with the exact class/function name.\n`;
    return out;
  }

  // Show the top matches for transparency.
  out += `### Symbol matches (${matches.length})\n`;
  for (const m of matches) {
    const fq = (m["fq_name"] as string | undefined) ?? (m["name"] as string | undefined);
    out += `- **${m["kind"]}** \`${fq}\` in ${m["file_path"]}:${m["start_line"]}\n`;
  }
  out += "\n";

  const top = matches[0];
  const topFile = top["file_path"] as string;
  const topLine = top["start_line"] as number;

  // Search-only → return matches and stop. (Rare — classify doesn't currently emit this,
  // but kept for future classifier additions.)
  if (strategy === "search_only") {
    return out;
  }

  // Impact path: run impact analysis on the top match.
  if (strategy === "search_then_impact") {
    const impact = await client.impactAnalysis({
      repo_id: args.repoId,
      file_path: topFile,
      line: topLine,
      depth: 1,
    });
    out += `### Impact analysis on top match\n`;
    out += `**Target:** \`${impact.target_node.fq_name}\` in ${impact.target_node.file_path}:${impact.target_node.start_line}\n`;
    out += `**Summary:** ${impact.summary}\n\n`;
    if (impact.impacted_nodes.length === 0) {
      out += "_No impacted callers — this change looks isolated._\n";
    } else {
      const isTest = (fp: string) =>
        fp.includes("/test/") || fp.includes("/tests/") || fp.includes("Test.");
      const prod = impact.impacted_nodes.filter((n) => !isTest(n.file_path));
      const tests = impact.impacted_nodes.filter((n) => isTest(n.file_path));
      if (prod.length > 0) {
        out += `**Production callers (${prod.length}):**\n`;
        for (const n of prod) {
          out += `- \`${n.fq_name}\` in ${n.file_path}:${n.start_line} [${n.impact_type}]\n`;
        }
      }
      if (tests.length > 0) out += `\n**Test coverage:** ${tests.length} tests across callers.\n`;
    }
    return out;
  }

  // Default path: search → discover(tight). Gives structure + small-body inlines for constants.
  const context = await client.contextQuery({
    repo_id: args.repoId,
    file_path: topFile,
    cursor_line: topLine,
    query: args.query,
    options: { max_nodes: maxNodes, max_token_budget: 2000, detail: "code" },
  });
  out += `### Structure around \`${top["fq_name"]}\`\n`;
  out += renderContextCompact(context);
  return out;
}

/**
 * Extract a likely symbol term from a natural-language query. Falls back to the
 * full query if no obvious noun phrase is present. Deliberately simple — we want
 * predictable behavior, not clever NLP.
 */
function extractSymbolTerm(query: string): string {
  // If the query contains a CamelCase or snake_case identifier, prefer it.
  const camel = query.match(/\b[A-Z][a-zA-Z0-9]{2,}\b/);
  if (camel) return camel[0];
  const snake = query.match(/\b[a-z][a-z0-9_]{2,}_[a-z0-9_]+\b/);
  if (snake) return snake[0];
  return query;
}

function renderContextCompact(result: ContextQueryResponse): string {
  return formatContextResponse(result, "code", "tight");
}
