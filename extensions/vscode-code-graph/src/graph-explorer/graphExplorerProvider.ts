import * as vscode from "vscode";
import type { GrafioApiClient } from "../api.js";
import { getRepoId } from "../utils.js";
import { getGraphHtml } from "./graphHtml.js";

export class GraphExplorerProvider implements vscode.WebviewViewProvider {
  private view?: vscode.WebviewView;

  constructor(
    private extensionUri: vscode.Uri,
    private client: GrafioApiClient
  ) {}

  resolveWebviewView(webviewView: vscode.WebviewView): void {
    this.view = webviewView;
    webviewView.webview.options = {
      enableScripts: true,
      localResourceRoots: [this.extensionUri],
    };
    webviewView.webview.html = getGraphHtml(webviewView.webview);

    webviewView.webview.onDidReceiveMessage(async (msg) => {
      switch (msg.type) {
        case "expandNode":
          await this.handleExpandNode(msg.nodeId);
          break;
        case "searchSymbol":
          await this.handleSearch(msg.query);
          break;
        case "openFile":
          await this.openFile(msg.filePath, msg.line);
          break;
        case "ready":
          this.loadCurrentFile();
          break;
      }
    });
  }

  async loadCurrentFile(): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    if (!editor || !this.view) return;

    const filePath = vscode.workspace.asRelativePath(editor.document.uri);
    const repoId = getRepoId();

    try {
      const results = await this.client.graphSearch({
        repo_id: repoId,
        query: filePath,
        limit: 20,
      });

      if (results.length === 0) return;

      // Fetch details for the first node to get edges
      const centerNode = results[0];
      const detail = await this.client.graphNodeDetail(centerNode.node_id);

      const nodes = [
        {
          nodeId: detail.node.node_id,
          name: detail.node.name,
          kind: detail.node.kind,
          fqName: detail.node.fq_name,
          filePath: detail.node.file_path,
          startLine: detail.node.start_line,
        },
      ];

      const edges: Array<{
        from: number;
        to: number;
        kind: string;
      }> = [];

      for (const e of detail.incoming_edges) {
        const other = e.other_node;
        nodes.push({
          nodeId: other["node_id"] as number,
          name: (other["name"] as string) ?? "",
          kind: (other["kind"] as string) ?? "",
          fqName: (other["fq_name"] as string) ?? "",
          filePath: (other["file_path"] as string) ?? "",
          startLine: (other["start_line"] as number) ?? 0,
        });
        edges.push({
          from: other["node_id"] as number,
          to: detail.node.node_id,
          kind: e.kind,
        });
      }

      for (const e of detail.outgoing_edges) {
        const other = e.other_node;
        nodes.push({
          nodeId: other["node_id"] as number,
          name: (other["name"] as string) ?? "",
          kind: (other["kind"] as string) ?? "",
          fqName: (other["fq_name"] as string) ?? "",
          filePath: (other["file_path"] as string) ?? "",
          startLine: (other["start_line"] as number) ?? 0,
        });
        edges.push({
          from: detail.node.node_id,
          to: other["node_id"] as number,
          kind: e.kind,
        });
      }

      this.view.webview.postMessage({
        type: "setGraphData",
        nodes,
        edges,
      });
    } catch {
      // Daemon might not be running
    }
  }

  private async handleExpandNode(nodeId: number): Promise<void> {
    if (!this.view) return;

    try {
      const detail = await this.client.graphNodeDetail(nodeId);
      const nodes: Array<{
        nodeId: number;
        name: string;
        kind: string;
        fqName: string;
        filePath: string;
        startLine: number;
      }> = [];
      const edges: Array<{ from: number; to: number; kind: string }> = [];

      for (const e of detail.incoming_edges) {
        const other = e.other_node;
        nodes.push({
          nodeId: other["node_id"] as number,
          name: (other["name"] as string) ?? "",
          kind: (other["kind"] as string) ?? "",
          fqName: (other["fq_name"] as string) ?? "",
          filePath: (other["file_path"] as string) ?? "",
          startLine: (other["start_line"] as number) ?? 0,
        });
        edges.push({
          from: other["node_id"] as number,
          to: nodeId,
          kind: e.kind,
        });
      }

      for (const e of detail.outgoing_edges) {
        const other = e.other_node;
        nodes.push({
          nodeId: other["node_id"] as number,
          name: (other["name"] as string) ?? "",
          kind: (other["kind"] as string) ?? "",
          fqName: (other["fq_name"] as string) ?? "",
          filePath: (other["file_path"] as string) ?? "",
          startLine: (other["start_line"] as number) ?? 0,
        });
        edges.push({
          from: nodeId,
          to: other["node_id"] as number,
          kind: e.kind,
        });
      }

      this.view.webview.postMessage({
        type: "expandNode",
        nodes,
        edges,
      });
    } catch {
      // Non-critical
    }
  }

  private async handleSearch(query: string): Promise<void> {
    if (!this.view) return;
    const repoId = getRepoId();

    try {
      const results = await this.client.graphSearch({
        repo_id: repoId,
        query,
        limit: 10,
      });

      if (results.length === 0) {
        this.view.webview.postMessage({
          type: "searchEmpty",
          text: "No symbols found.",
        });
        return;
      }

      // Load the first result into the graph
      const first = results[0];
      const detail = await this.client.graphNodeDetail(first.node_id);

      const nodes = [
        {
          nodeId: detail.node.node_id,
          name: detail.node.name,
          kind: detail.node.kind,
          fqName: detail.node.fq_name,
          filePath: detail.node.file_path,
          startLine: detail.node.start_line,
        },
      ];
      const edges: Array<{ from: number; to: number; kind: string }> = [];

      for (const e of [...detail.incoming_edges, ...detail.outgoing_edges]) {
        const other = e.other_node;
        nodes.push({
          nodeId: other["node_id"] as number,
          name: (other["name"] as string) ?? "",
          kind: (other["kind"] as string) ?? "",
          fqName: (other["fq_name"] as string) ?? "",
          filePath: (other["file_path"] as string) ?? "",
          startLine: (other["start_line"] as number) ?? 0,
        });
        const isIncoming = detail.incoming_edges.includes(e);
        edges.push({
          from: isIncoming
            ? (other["node_id"] as number)
            : detail.node.node_id,
          to: isIncoming
            ? detail.node.node_id
            : (other["node_id"] as number),
          kind: e.kind,
        });
      }

      this.view.webview.postMessage({
        type: "setGraphData",
        nodes,
        edges,
      });
    } catch {
      // Non-critical
    }
  }

  private async openFile(filePath: string, line: number): Promise<void> {
    const folders = vscode.workspace.workspaceFolders;
    if (!folders) return;
    const uri = vscode.Uri.joinPath(folders[0].uri, filePath);
    const doc = await vscode.workspace.openTextDocument(uri);
    const editor = await vscode.window.showTextDocument(doc);
    const pos = new vscode.Position(line - 1, 0);
    editor.selection = new vscode.Selection(pos, pos);
    editor.revealRange(
      new vscode.Range(pos, pos),
      vscode.TextEditorRevealType.InCenter
    );
  }
}
