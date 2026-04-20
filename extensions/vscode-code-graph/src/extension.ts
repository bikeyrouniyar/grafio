import * as vscode from "vscode";
import { GrafioApiClient } from "./api.js";
import { ChatPanelProvider } from "./chat/chatPanelProvider.js";
import { GraphExplorerProvider } from "./graph-explorer/graphExplorerProvider.js";
import { registerCommands } from "./commands/index.js";
import { getRepoId, getWorkspaceRoot } from "./utils.js";

let client: GrafioApiClient;

export async function activate(
  context: vscode.ExtensionContext
): Promise<void> {
  const config = vscode.workspace.getConfiguration("codeGraph");
  const serverUrl = config.get<string>("serverUrl", "http://127.0.0.1:9742");

  client = new GrafioApiClient(serverUrl);
  context.subscriptions.push({ dispose: () => client.dispose() });

  // Register webview providers
  const chatProvider = new ChatPanelProvider(context.extensionUri, client);
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(
      "codeGraph.chatPanel",
      chatProvider
    )
  );

  const graphProvider = new GraphExplorerProvider(context.extensionUri, client);
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(
      "codeGraph.graphExplorer",
      graphProvider
    )
  );

  // Register commands
  registerCommands(context, client, chatProvider, graphProvider);

  // Auto-index if configured
  if (config.get<boolean>("autoIndex", true)) {
    autoIndexWorkspace(client);
  }

  // Watch for file saves to trigger incremental indexing
  context.subscriptions.push(
    vscode.workspace.onDidSaveTextDocument(async (doc) => {
      const repoId = getRepoId();
      const relativePath = vscode.workspace.asRelativePath(doc.uri);
      client.showIndexing();
      try {
        await client.indexUpdate({
          repo_id: repoId,
          changed_files: [relativePath],
        });
      } catch {
        // Silently fail — daemon might not be running
      }
      // Reset status after a brief delay
      setTimeout(() => client.showConnected(), 1000);
    })
  );
}

async function autoIndexWorkspace(apiClient: GrafioApiClient): Promise<void> {
  const root = getWorkspaceRoot();
  if (!root) return;

  const repoId = getRepoId();
  try {
    const status = await apiClient.indexStatus(repoId);
    if (status.status === "ready" || status.status === "indexing") return;
  } catch {
    // Daemon not running — skip auto-index
    return;
  }

  try {
    await apiClient.indexStart({ repo_id: repoId, root_path: root });
  } catch {
    // Non-critical failure
  }
}

export function deactivate(): void {
  // Cleanup handled by disposables
}
