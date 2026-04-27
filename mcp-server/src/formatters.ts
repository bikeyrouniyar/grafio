import type {
  ContextQueryResponse,
  ImpactAnalysisResponse,
  IndexStatusResponse,
  NodeDetailResponse,
} from "./types.js";

// Compact formatters. The output is read by an LLM, not a human, so we drop
// markdown headers, decorative section dividers, and instructional essays in
// favor of one fact per line. We keep:
//   - all data fields (no information loss)
//   - the load-bearing behavioral nudges (the short "use Read with offset+limit"
//     and "use Grep for strings" hints — these prevent reflex full-file reads).
// Everything else is encoding tax and gets removed.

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
  if (result.high_level_summary) {
    lines.push(`summary: ${result.high_level_summary}`);
  }

  const nodeLines = result.nodes.length;
  lines.push(`nodes (${nodeLines}, ~${result.stats.estimated_tokens} tok):`);
  for (const node of result.nodes) {
    if (node.kind === "external") continue;
    const bodyLines = node.end_line - node.start_line + 1;
    const isShort = bodyLines <= SHORT_BODY_MAX_LINES;
    const showBody = bodyPreview === "tight" ? isShort : detail === "code";

    let head = `${node.kind} ${node.fq_name} ${node.file_path}:${node.start_line}-${node.end_line}`;
    if (node.relevance_score) head += ` [${node.relevance_score.toFixed(2)}]`;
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

  // Load-bearing nudge — short form. Without this the calling model often
  // reflex-Reads the whole anchor file after a discover, which negates the
  // point of getting line ranges.
  if (result.nodes.length > 0 && (detail === "signatures" || bodyPreview === "tight")) {
    lines.push(
      `next: use the pre-filled Read(...) calls on specific line ranges only; don't Read the full file. Strings/configs → Grep.`
    );
  }
  lines.push(
    `_${result.stats.query_time_ms}ms ${result.stats.total_candidates}cand ${result.stats.nodes_returned}ret_`
  );

  return lines.join("\n");
}

export function formatImpactResponse(result: ImpactAnalysisResponse): string {
  const lines: string[] = [];
  lines.push(
    `impact target ${result.target_node.kind} ${result.target_node.fq_name} ${result.target_node.file_path}:${result.target_node.start_line}`
  );
  if (result.summary) lines.push(`summary: ${result.summary}`);

  if (result.impacted_nodes.length === 0) {
    lines.push(`no impacted nodes — change appears isolated`);
    return lines.join("\n");
  }

  const isTest = (fp: string) =>
    fp.includes("/test/") || fp.includes("/tests/") || fp.includes("Test.");
  const prod = result.impacted_nodes.filter((n) => !isTest(n.file_path));
  const tests = result.impacted_nodes.filter((n) => isTest(n.file_path));

  if (prod.length > 0) {
    // Group by distance for at-a-glance hop ordering.
    const byDist = new Map<number, typeof prod>();
    for (const n of prod) {
      const list = byDist.get(n.distance) ?? [];
      list.push(n);
      byDist.set(n.distance, list);
    }
    lines.push(`prod (${prod.length}):`);
    for (const [distance, nodes] of [...byDist.entries()].sort((a, b) => a[0] - b[0])) {
      for (const node of nodes) {
        lines.push(
          `  ${node.fq_name} ${node.file_path}:${node.start_line} d=${distance} ${node.impact_type}`
        );
      }
    }
  }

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

  return lines.join("\n");
}

export function formatSearchResponse(
  results: Record<string, unknown>[],
  repoId?: string,
): string {
  if (results.length === 0) {
    return `no matches — for string literals/log messages/config keys use Grep (Grafio doesn't index strings)`;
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

  // Load-bearing one-liner — replaces the prior multi-line essay. Without this
  // the calling model often reads the whole file after a search match.
  const repo = repoId ? `repoId="${repoId}", ` : "";
  lines.push(
    `next: for call graph → code_graph_discover(${repo}filePath, line, query); for body → Read with offset+limit; for strings → Grep. Don't reflex-Read full files.`
  );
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
  return lines.join("\n");
}
