import type {
  ContextQueryResponse,
  ImpactAnalysisResponse,
  IndexStatusResponse,
  NodeDetailResponse,
} from "./types.js";

export function formatContextResponse(
  result: ContextQueryResponse,
  detail: "signatures" | "code" = "code",
  bodyPreview: "none" | "tight" = "none",
): string {
  const modeLabel = bodyPreview === "tight" ? "tight-body" : detail;
  let text = `## Code Context (${result.tier} retrieval, ${modeLabel} mode)\n\n`;
  text += `**Anchor:** \`${result.anchor.fq_name}\` (${result.anchor.kind}) in ${result.anchor.file_path}:${result.anchor.start_line}\n\n`;
  text += `**Summary:** ${result.high_level_summary}\n\n`;
  text += `### Related code (${result.nodes.length} symbols, ~${result.stats.estimated_tokens} tokens)\n\n`;

  const SHORT_BODY_MAX_LINES = 15;
  for (const node of result.nodes) {
    if (node.kind === "external") {
      continue;
    }
    const bodyLines = node.end_line - node.start_line + 1;
    const isShort = bodyLines <= SHORT_BODY_MAX_LINES;
    // In tight mode, drop long-body nodes' code to keep output cheap — user can Read them targeted.
    const showBody =
      bodyPreview === "tight" ? isShort : detail === "code";

    text += `#### ${node.kind}: \`${node.fq_name}\`\n`;
    text += `File: ${node.file_path}:${node.start_line}-${node.end_line}`;
    if (node.relevance_score) text += ` (score: ${node.relevance_score.toFixed(2)})`;
    if (bodyPreview === "tight" && !isShort) text += ` _(long body, ${bodyLines} lines — not inlined)_`;
    text += "\n";
    if (node.summary) text += `Summary: ${node.summary}\n`;
    if (!showBody || bodyPreview === "tight" && !isShort) {
      const limit = Math.max(1, bodyLines);
      text += `→ To read body: \`Read(file_path="${node.file_path}", offset=${node.start_line}, limit=${limit})\`\n`;
    }
    if (showBody && node.code_snippet) {
      const hasCode = node.code_snippet.includes(" | ");
      if (!hasCode && node.signature) text += `Signature: \`${node.signature}\`\n`;
      const lang = node.language || "";
      text += `\`\`\`${lang}\n${node.code_snippet}\n\`\`\`\n`;
    } else if (node.signature) {
      text += `Signature: \`${node.signature}\`\n`;
    }
    text += "\n";
  }

  if (result.paths.length > 0) {
    text += `### Relationships\n`;
    for (const path of result.paths) {
      const fromNode = result.nodes.find((n) => n.node_id === path.from_node);
      const toNode = result.nodes.find((n) => n.node_id === path.to_node);
      if (fromNode && toNode) {
        text += `- \`${fromNode.name}\` --[${path.relations.join(", ")}]--> \`${toNode.name}\`\n`;
      }
    }
  }

  if (result.nodes.length > 0 && (detail === "signatures" || bodyPreview === "tight")) {
    const modeNote =
      bodyPreview === "tight"
        ? "Short bodies (≤15 lines) are inlined above — constants/thresholds should already be visible. "
        : "";
    text += `\n---\n**NEXT ACTION — do NOT Read the whole file.** ${modeNote}` +
      `Long-body nodes have a pre-computed \`Read(file_path, offset, limit)\` call. Use ONLY the ranges you need — ` +
      `reading the full file after discover wastes the map you just paid for (~70% overhead). ` +
      `For string literals/config → Grep. Reflex-reading the whole file is the #1 hybrid anti-pattern.\n` +
      `_${result.stats.estimated_tokens} tokens, ${result.stats.query_time_ms}ms._\n`;
  } else {
    text += `\n_Query: ${result.stats.query_time_ms}ms | ${result.stats.total_candidates} candidates | ${result.stats.nodes_returned} returned_\n`;
  }
  return text;
}

export function formatImpactResponse(result: ImpactAnalysisResponse): string {
  let text = `## Impact Analysis\n\n`;
  text += `**Target:** \`${result.target_node.fq_name}\` (${result.target_node.kind}) in ${result.target_node.file_path}:${result.target_node.start_line}\n\n`;
  text += `**Summary:** ${result.summary}\n\n`;

  if (result.impacted_nodes.length === 0) {
    text += "_No impacted nodes found._\n";
    return text;
  }

  // Separate production code from tests
  const isTest = (fp: string) =>
    fp.includes("/test/") || fp.includes("/tests/") || fp.includes("Test.");
  const prod = result.impacted_nodes.filter((n) => !isTest(n.file_path));
  const tests = result.impacted_nodes.filter((n) => isTest(n.file_path));

  // Production callers — show in full, grouped by distance
  if (prod.length > 0) {
    text += `### Production code (${prod.length} symbols)\n`;
    const byDist = new Map<number, typeof prod>();
    for (const n of prod) {
      const list = byDist.get(n.distance) ?? [];
      list.push(n);
      byDist.set(n.distance, list);
    }
    for (const [distance, nodes] of [...byDist.entries()].sort(
      (a, b) => a[0] - b[0]
    )) {
      for (const node of nodes) {
        text += `- \`${node.fq_name}\` (${node.kind}) in ${node.file_path}:${node.start_line} [${node.impact_type}] — ${distance} hop${distance > 1 ? "s" : ""}\n`;
      }
    }
    text += "\n";
  }

  // Tests — summarize by file instead of listing every method
  if (tests.length > 0) {
    const byFile = new Map<string, typeof tests>();
    for (const n of tests) {
      const fname = n.file_path.split("/").pop() ?? n.file_path;
      const list = byFile.get(fname) ?? [];
      list.push(n);
      byFile.set(fname, list);
    }
    text += `### Test coverage (${tests.length} methods in ${byFile.size} files)\n`;
    for (const [fname, nodes] of [...byFile.entries()].sort(
      (a, b) => b[1].length - a[1].length
    )) {
      text += `- ${fname}: ${nodes.length} test${nodes.length > 1 ? "s" : ""}`;
      // Show first 3 test names inline
      const names = nodes.slice(0, 3).map((n) => n.fq_name.split(".").pop());
      text += ` (${names.join(", ")}${nodes.length > 3 ? ", ..." : ""})\n`;
    }
    text += "\n";
  }

  return text;
}

export function formatSearchResponse(
  results: Record<string, unknown>[],
  repoId?: string,
): string {
  if (results.length === 0) {
    return "_No matching symbols found. If you're searching for a string literal, log message, or config value, use Grep instead — Grafio doesn't index strings._";
  }

  let text = `## Graph Search Results (${results.length} matches)\n\n`;
  for (const node of results) {
    const fq = node["fq_name"] ?? node["name"];
    const fp = node["file_path"];
    const line = node["start_line"];
    text += `- **${node["kind"]}** \`${fq}\` in ${fp}:${line}`;
    if (node["signature"]) text += `\n  Signature: \`${node["signature"]}\``;
    const repo = repoId ? `repoId="${repoId}", ` : "";
    text += `\n  → Next: \`code_graph_discover(${repo}filePath="${fp}", line=${line}, query="...")\` for call graph`;
    text += "\n";
  }
  text += `\n---\n**STOP — do NOT reflexively Read these files.** Pick the next tool by intent:\n` +
    `  • Want call graph / what this calls / what calls this → \`code_graph_discover\` (use the pre-filled call above)\n` +
    `  • Want a string literal, log msg, config → \`Grep\`\n` +
    `  • Want the full body and you'll read it line-by-line → \`Read\` with \`offset\`+\`limit\` on the exact line range\n` +
    `Reading the whole file after search is the #1 hybrid anti-pattern.\n`;
  return text;
}

export function formatNodeResponse(result: NodeDetailResponse): string {
  const { node } = result;
  let text = `## Node Detail: \`${node.fq_name}\`\n\n`;
  text += `- **Kind:** ${node.kind}\n`;
  text += `- **File:** ${node.file_path}:${node.start_line}-${node.end_line}\n`;
  text += `- **Language:** ${node.language}\n`;
  if (node.signature) text += `- **Signature:** \`${node.signature}\`\n`;
  if (node.summary) text += `- **Summary:** ${node.summary}\n`;
  text += "\n";

  if (result.code_snippet) {
    text += `### Code\n\`\`\`\n${result.code_snippet}\n\`\`\`\n\n`;
  }

  if (result.incoming_edges.length > 0) {
    text += `### Incoming edges (${result.incoming_edges.length})\n`;
    for (const edge of result.incoming_edges) {
      const other = edge.other_node;
      text += `- \`${other["fq_name"] ?? other["name"]}\` --[${edge.kind}]--> this (${edge.confidence})\n`;
    }
    text += "\n";
  }

  if (result.outgoing_edges.length > 0) {
    text += `### Outgoing edges (${result.outgoing_edges.length})\n`;
    for (const edge of result.outgoing_edges) {
      const other = edge.other_node;
      text += `- this --[${edge.kind}]--> \`${other["fq_name"] ?? other["name"]}\` (${edge.confidence})\n`;
    }
    text += "\n";
  }

  return text;
}

export function formatStatusResponse(result: IndexStatusResponse): string {
  let text = `## Repository Index Status: ${result.repo_id}\n\n`;
  text += `- **Status:** ${result.status}\n`;
  text += `- **Nodes:** ${result.stats.node_count}\n`;
  text += `- **Edges:** ${result.stats.edge_count}\n`;
  text += `- **Files indexed:** ${result.stats.file_count}\n`;
  if (result.stats.last_full_index) text += `- **Last full index:** ${result.stats.last_full_index}\n`;
  if (result.stats.last_incremental) text += `- **Last incremental:** ${result.stats.last_incremental}\n`;
  if (result.progress) {
    text += `\n### Progress\n`;
    text += `- Phase: ${result.progress.phase}\n`;
    text += `- Files: ${result.progress.files_processed}/${result.progress.files_total} (${result.progress.percentage.toFixed(1)}%)\n`;
  }
  return text;
}
