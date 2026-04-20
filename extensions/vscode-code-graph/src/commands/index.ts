import * as path from "path";
import * as vscode from "vscode";
import type { GrafioApiClient } from "../api.js";
import type { ChatPanelProvider } from "../chat/chatPanelProvider.js";
import type { GraphExplorerProvider } from "../graph-explorer/graphExplorerProvider.js";
import { getRepoId, getWorkspaceRoot, getIconForKind } from "../utils.js";

export function registerCommands(
  context: vscode.ExtensionContext,
  client: GrafioApiClient,
  chatProvider: ChatPanelProvider,
  graphProvider: GraphExplorerProvider
): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("codeGraph.askAboutCode", () =>
      askAboutCode(chatProvider)
    ),
    vscode.commands.registerCommand("codeGraph.explainFlow", () =>
      explainFlow(chatProvider)
    ),
    vscode.commands.registerCommand("codeGraph.impactAnalysis", () =>
      impactAnalysis(client)
    ),
    vscode.commands.registerCommand("codeGraph.openChat", () =>
      vscode.commands.executeCommand("codeGraph.chatPanel.focus")
    ),
    vscode.commands.registerCommand("codeGraph.openGraphExplorer", () => {
      vscode.commands.executeCommand("codeGraph.graphExplorer.focus");
      graphProvider.loadCurrentFile();
    }),
    vscode.commands.registerCommand("codeGraph.indexWorkspace", () =>
      indexWorkspace(client)
    )
  );
}

async function askAboutCode(chatProvider: ChatPanelProvider): Promise<void> {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage("Open a file first.");
    return;
  }

  const question = await vscode.window.showInputBox({
    prompt: "What do you want to know about this code?",
    placeHolder: "e.g., How does this function work?",
  });
  if (!question) return;

  chatProvider.handleUserMessage(question);
  vscode.commands.executeCommand("codeGraph.chatPanel.focus");
}

async function explainFlow(chatProvider: ChatPanelProvider): Promise<void> {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage("Open a file first.");
    return;
  }

  const filePath = vscode.workspace.asRelativePath(editor.document.uri);
  const line = editor.selection.active.line + 1;
  const query = `Explain the complete call flow and external dependencies for the symbol at ${filePath}:${line}. Trace what it calls, what calls it, and any external services or APIs involved.`;

  chatProvider.handleUserMessage(query);
  vscode.commands.executeCommand("codeGraph.chatPanel.focus");
}

async function impactAnalysis(client: GrafioApiClient): Promise<void> {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage("Open a file first.");
    return;
  }

  const filePath = vscode.workspace.asRelativePath(editor.document.uri);
  const line = editor.selection.active.line + 1;
  const repoId = getRepoId();

  const result = await vscode.window.withProgress(
    {
      location: vscode.ProgressLocation.Notification,
      title: "Analyzing impact...",
      cancellable: false,
    },
    async () => {
      return client.impactAnalysis({
        repo_id: repoId,
        file_path: filePath,
        line,
      });
    }
  );

  if (result.impacted_nodes.length === 0) {
    vscode.window.showInformationMessage("No impacted symbols found.");
    return;
  }

  const items = result.impacted_nodes.map((n) => ({
    label: `$(${getIconForKind(n.kind)}) ${n.fq_name}`,
    description: `${n.impact_type} (${n.distance} hop${n.distance > 1 ? "s" : ""})`,
    detail: `${n.file_path}:${n.start_line}`,
    node: n,
  }));

  const selected = await vscode.window.showQuickPick(items, {
    placeHolder: `${items.length} impacted symbols found. Click to navigate.`,
    matchOnDescription: true,
    matchOnDetail: true,
  });

  if (selected) {
    const root = getWorkspaceRoot();
    const doc = await vscode.workspace.openTextDocument(
      vscode.Uri.file(path.join(root, selected.node.file_path))
    );
    const ed = await vscode.window.showTextDocument(doc);
    const pos = new vscode.Position(selected.node.start_line - 1, 0);
    ed.selection = new vscode.Selection(pos, pos);
    ed.revealRange(
      new vscode.Range(pos, pos),
      vscode.TextEditorRevealType.InCenter
    );
  }
}

async function indexWorkspace(client: GrafioApiClient): Promise<void> {
  const root = getWorkspaceRoot();
  if (!root) {
    vscode.window.showWarningMessage("No workspace folder open.");
    return;
  }

  const repoId = getRepoId();

  await vscode.window.withProgress(
    {
      location: vscode.ProgressLocation.Notification,
      title: "Indexing workspace...",
      cancellable: false,
    },
    async (progress) => {
      try {
        const res = await client.indexStart({
          repo_id: repoId,
          root_path: root,
        });
        progress.report({ message: `Job ${res.job_id} started` });

        // Poll for completion
        let done = false;
        while (!done) {
          await new Promise((r) => setTimeout(r, 2000));
          try {
            const status = await client.indexStatus(repoId);
            if (status.progress) {
              progress.report({
                message: `${status.progress.phase}: ${status.progress.percentage.toFixed(0)}%`,
              });
            }
            if (
              status.status === "ready" ||
              status.status === "error" ||
              status.status === "idle"
            ) {
              done = true;
              if (status.status === "error") {
                vscode.window.showErrorMessage("Indexing failed.");
              } else {
                vscode.window.showInformationMessage(
                  `Indexing complete: ${status.stats.node_count} nodes, ${status.stats.edge_count} edges.`
                );
              }
            }
          } catch {
            done = true;
          }
        }
      } catch (e: unknown) {
        const message = e instanceof Error ? e.message : String(e);
        vscode.window.showErrorMessage(
          `Failed to start indexing: ${message}. Is the daemon running?`
        );
      }
    }
  );
}
