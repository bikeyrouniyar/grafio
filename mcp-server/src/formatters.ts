import type {
  ContextQueryResponse,
  ImpactAnalysisResponse,
  IndexStatusResponse,
  NodeDetailResponse,
} from "./types.js";

// Compact formatters: one fact per line, no instructional prose.

const SHORT_BODY_MAX_LINES = 15;

export function formatContextResponse(
  result: ContextQueryResponse,
  detail: "signatures" | "code" = "code",
  bodyPreview: "none" | "tight" = "none",
): string {
  const lines: string[] = [];
  const modeLabel = bodyPreview === "tight" ? "tight" : detail;
  lines.push(`ctx ${result.tier} ${modeLabel}`);
  lines.push(
    `anchor ${result.anchor.kind} ${result.anchor.fq_name} ${result.anchor.file_path}:${result.anchor.start_line}`
  );
  // Skip the summary line when it's just the anchor's fq_name (the new
  // minimal default). The anchor line above already prints it. Only emit
  // when a caller has put something substantive in the field.
  if (
    result.high_level_summary &&
    result.high_level_summary !== result.anchor.fq_name
  ) {
    lines.push(`summary: ${result.high_level_summary}`);
  }

  const nodeLines = result.nodes.length;
  // Note: previously included `~${stats.estimated_tokens} tok` here. That
  // number is a server-side status stat that varies subtly with file
  // content; the model never acts on it, but it broke byte-exact prompt
  // cache reuse across turns within a session — every call paid
  // cache_creation instead of cache_read. Removed.
  lines.push(`nodes (${nodeLines}):`);
  for (const node of result.nodes) {
    if (node.kind === "external") continue;
    const bodyLines = node.end_line - node.start_line + 1;
    const isShort = bodyLines <= SHORT_BODY_MAX_LINES;
    const showBody = bodyPreview === "tight" ? isShort : detail === "code";

    // Header is now byte-deterministic: kind, fq_name, file:line range only.
    // We used to append ` [${relevance_score.toFixed(2)}]` here, but the
    // score is non-deterministic (uses datetime.now() in the git_recency
    // term — see scorer.py) and the model never reads it. Dropping it
    // makes the same query on the same code return byte-identical text
    // across turns, which is what Anthropic's prompt cache needs to hit.
    let head = `${node.kind} ${node.fq_name} ${node.file_path}:${node.start_line}-${node.end_line}`;
    if (bodyPreview === "tight" && !isShort) head += ` (long ${bodyLines}L)`;
    lines.push(head);

    if (node.summary) lines.push(`  summary: ${node.summary}`);

    // When the body itself is a signatures-list (joined with " | "), the
    // separate `sig:` line is redundant. Otherwise show the signature.
    const bodyIsSigList = Boolean(
      showBody && node.code_snippet && node.code_snippet.includes(" | ")
    );
    if (node.signature && !bodyIsSigList) lines.push(`  sig: ${node.signature}`);

    if (showBody && node.code_snippet) {
      const lang = node.language || "";
      lines.push(`  \`\`\`${lang}`);
      lines.push(node.code_snippet);
      lines.push(`  \`\`\``);
    } else {
      const limit = Math.max(1, bodyLines);
      // Pre-formatted Read call — kept verbatim so the model can copy it.
      lines.push(`  → Read(file_path="${node.file_path}", offset=${node.start_line}, limit=${limit})`);
    }
  }

  if (result.paths.length > 0) {
    lines.push(`edges:`);
    for (const path of result.paths) {
      const fromNode = result.nodes.find((n) => n.node_id === path.from_node);
      const toNode = result.nodes.find((n) => n.node_id === path.to_node);
      if (fromNode && toNode) {
        lines.push(`  ${fromNode.name} -[${path.relations.join(",")}]-> ${toNode.name}`);
      }
    }
  }

  // Load-bearing nudge — without this the model reflex-Reads the whole anchor
  // file, defeating the point of returning line ranges.
  if (result.nodes.length > 0 && (detail === "signatures" || bodyPreview === "tight")) {
    lines.push(`next: Read with offset+limit on the ranges above; don't Read full files. Strings → Grep.`);
  }

  return lines.join("\n");
}

export function formatImpactResponse(result: ImpactAnalysisResponse): string {
  const lines: string[] = [];
  lines.push(
    `impact target ${result.target_node.kind} ${result.target_node.fq_name} ${result.target_node.file_path}:${result.target_node.start_line}`
  );
  if (result.summary) lines.push(`summary: ${result.summary}`);

  if (result.impacted_nodes.length === 0) {
    lines.push(`complete: no impacted nodes — change is isolated, no further impact analysis needed.`);
    return lines.join("\n");
  }

  const isTest = (fp: string) =>
    fp.includes("/test/") || fp.includes("/tests/") || fp.includes("Test.");
  const isRoute = (n: { kind: string }) => n.kind === "route";
  const routes = result.impacted_nodes.filter(isRoute);
  const prod = result.impacted_nodes.filter(
    (n) => !isTest(n.file_path) && !isRoute(n),
  );
  const tests = result.impacted_nodes.filter(
    (n) => isTest(n.file_path) && !isRoute(n),
  );

  // Routes first — these are usually the answer the caller is after.
  if (routes.length > 0) {
    lines.push(`routes (${routes.length}):`);
    for (const r of routes) {
      // r.fq_name has the form "<file>:route:<METHOD>:<path>" — show clean form.
      const m = r.fq_name.match(/route:([A-Z]+):(.+)$/);
      const label = m ? `${m[1]} ${m[2]}` : r.fq_name;
      lines.push(`  ${label}  ${r.file_path}:${r.start_line}`);
    }
  }

  // Split prod callers by trust. A "low" confidence edge came from
  // name-matching (a guess) during cross-file resolution, not a resolved
  // reference — these are the false-positive risk and must be verified.
  const isLowConf = (n: { confidence?: string }) => n.confidence === "low";
  const verified = prod.filter((n) => !isLowConf(n));
  const nameMatch = prod.filter(isLowConf);

  const emitProd = (label: string, nodes: typeof prod) => {
    if (nodes.length === 0) return;
    // Group by distance for at-a-glance hop ordering.
    const byDist = new Map<number, typeof nodes>();
    for (const n of nodes) {
      const list = byDist.get(n.distance) ?? [];
      list.push(n);
      byDist.set(n.distance, list);
    }
    lines.push(`${label} (${nodes.length}):`);
    for (const [distance, group] of [...byDist.entries()].sort((a, b) => a[0] - b[0])) {
      for (const node of group) {
        lines.push(
          `  ${node.fq_name} ${node.file_path}:${node.start_line} d=${distance} ${node.impact_type}`
        );
      }
    }
  };

  emitProd("prod", verified);
  // Keep the low-confidence callers clearly separated and labelled so the
  // model treats them as leads-to-verify, not facts.
  emitProd("prod name-match — verify with Grep", nameMatch);

  if (tests.length > 0) {
    const byFile = new Map<string, typeof tests>();
    for (const n of tests) {
      const fname = n.file_path.split("/").pop() ?? n.file_path;
      const list = byFile.get(fname) ?? [];
      list.push(n);
      byFile.set(fname, list);
    }
    lines.push(`tests (${tests.length} in ${byFile.size} files):`);
    for (const [fname, nodes] of [...byFile.entries()].sort((a, b) => b[1].length - a[1].length)) {
      const names = nodes.slice(0, 3).map((n) => n.fq_name.split(".").pop());
      const more = nodes.length > 3 ? ", ..." : "";
      lines.push(`  ${fname}: ${nodes.length} (${names.join(", ")}${more})`);
    }
  }

  // High fan-in target: the list is partial. Tell the model so it doesn't
  // treat the shown callers as exhaustive before a rename.
  if (result.truncated && result.truncated > 0) {
    lines.push(
      `truncated: ${result.truncated} more callers not shown — target is high fan-in; narrow with code_graph_search or lower depth.`
    );
  }

  // One trailing note only when there are name-match callers, so the model
  // knows that group is a guess to confirm rather than a resolved fact.
  if (nameMatch.length > 0) {
    lines.push(
      `note: "name-match" callers came from simple-name resolution (possible false positives) — confirm with Grep before relying on them.`
    );
  }

  return lines.join("\n");
}

export function formatSearchResponse(
  results: Record<string, unknown>[],
): string {
  if (results.length === 0) {
    return `no matches`;
  }

  const lines: string[] = [];
  lines.push(`search ${results.length} matches:`);
  for (const node of results) {
    const fq = node["fq_name"] ?? node["name"];
    const fp = node["file_path"];
    const line = node["start_line"];
    let row = `  ${node["kind"]} ${fq} ${fp}:${line}`;
    if (node["signature"]) row += ` | ${node["signature"]}`;
    lines.push(row);
  }

  return lines.join("\n");
}

export function formatNodeResponse(result: NodeDetailResponse): string {
  const { node } = result;
  const lines: string[] = [];
  lines.push(`node ${node.kind} ${node.fq_name} ${node.file_path}:${node.start_line}-${node.end_line} (${node.language})`);
  if (node.signature) lines.push(`sig: ${node.signature}`);
  if (node.summary) lines.push(`summary: ${node.summary}`);

  if (result.code_snippet) {
    lines.push(`\`\`\`${node.language || ""}`);
    lines.push(result.code_snippet);
    lines.push(`\`\`\``);
  }

  if (result.incoming_edges.length > 0) {
    lines.push(`in (${result.incoming_edges.length}):`);
    for (const edge of result.incoming_edges) {
      const other = edge.other_node;
      lines.push(`  ${other["fq_name"] ?? other["name"]} -[${edge.kind}]-> this (${edge.confidence})`);
    }
  }

  if (result.outgoing_edges.length > 0) {
    lines.push(`out (${result.outgoing_edges.length}):`);
    for (const edge of result.outgoing_edges) {
      const other = edge.other_node;
      lines.push(`  this -[${edge.kind}]-> ${other["fq_name"] ?? other["name"]} (${edge.confidence})`);
    }
  }

  return lines.join("\n");
}

export function formatStatusResponse(result: IndexStatusResponse): string {
  const lines: string[] = [];
  lines.push(
    `index ${result.repo_id} status=${result.status} nodes=${result.stats.node_count} edges=${result.stats.edge_count} files=${result.stats.file_count}`
  );
  if (result.stats.last_full_index) lines.push(`last_full: ${result.stats.last_full_index}`);
  if (result.stats.last_incremental) lines.push(`last_incr: ${result.stats.last_incremental}`);
  if (result.progress) {
    const p = result.progress;
    lines.push(`progress: ${p.phase} ${p.files_processed}/${p.files_total} (${p.percentage.toFixed(1)}%)`);
  }
  // Done marker — when index is idle with content, no follow-up is useful.
  if (result.status === "idle" && result.stats.node_count > 0 && !result.progress) {
    lines.push(`complete: index is ready — proceed with code_graph_search/find/discover.`);
  }
  return lines.join("\n");
}
