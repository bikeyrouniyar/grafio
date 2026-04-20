import * as vscode from "vscode";
import type { ContextQueryResponse } from "./types.js";

export function getRepoId(): string {
  const config = vscode.workspace.getConfiguration("codeGraph");
  const configured = config.get<string>("repoId", "");
  if (configured) return configured;

  const folders = vscode.workspace.workspaceFolders;
  if (folders && folders.length > 0) {
    return folders[0].name;
  }
  return "default";
}

export function getWorkspaceRoot(): string {
  const folders = vscode.workspace.workspaceFolders;
  if (folders && folders.length > 0) {
    return folders[0].uri.fsPath;
  }
  return "";
}

export function getIconForKind(kind: string): string {
  const icons: Record<string, string> = {
    function: "symbol-method",
    method: "symbol-method",
    class: "symbol-class",
    interface: "symbol-interface",
    module: "symbol-namespace",
    file: "file-code",
    variable: "symbol-variable",
    constant: "symbol-constant",
    enum: "symbol-enum",
    type: "symbol-misc",
    property: "symbol-property",
    parameter: "symbol-parameter",
    import: "package",
    external: "globe",
  };
  return icons[kind] ?? "symbol-misc";
}

export function buildLlmPrompt(
  query: string,
  context: ContextQueryResponse
): string {
  let prompt = `You are a code assistant. Use the following context from the repository's code graph to answer the user's question accurately. Reference specific files and line numbers when relevant.

## Code Graph Context

${context.high_level_summary}

### Anchor
${context.anchor.kind}: \`${context.anchor.fq_name}\` at ${context.anchor.file_path}:${context.anchor.start_line}

### Related Symbols
`;

  for (const n of context.nodes) {
    prompt += `\n#### ${n.kind}: \`${n.fq_name}\`\n`;
    prompt += `File: ${n.file_path}:${n.start_line}-${n.end_line}\n`;
    if (n.summary) prompt += `Summary: ${n.summary}\n`;
    if (n.code_snippet) prompt += `\`\`\`\n${n.code_snippet}\n\`\`\`\n`;
  }

  if (context.paths.length > 0) {
    prompt += `\n### Relationships\n`;
    for (const p of context.paths) {
      const from = context.nodes.find((n) => n.node_id === p.from_node);
      const to = context.nodes.find((n) => n.node_id === p.to_node);
      prompt += `- \`${from?.name}\` --[${p.relations.join(", ")}]--> \`${to?.name}\`\n`;
    }
  }

  prompt += `\n## User Question\n${query}`;
  return prompt;
}
