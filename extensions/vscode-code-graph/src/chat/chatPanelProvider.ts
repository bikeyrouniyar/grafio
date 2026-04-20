import * as vscode from "vscode";
import type { GrafioApiClient } from "../api.js";
import type { ContextNode } from "../types.js";
import { getRepoId, buildLlmPrompt } from "../utils.js";
import { getChatHtml } from "./chatHtml.js";

export class ChatPanelProvider implements vscode.WebviewViewProvider {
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
    webviewView.webview.html = getChatHtml(webviewView.webview);

    webviewView.webview.onDidReceiveMessage(async (msg) => {
      switch (msg.type) {
        case "userMessage":
          await this.handleUserMessage(msg.text);
          break;
        case "feedback":
          await this.handleFeedback(msg.requestId, msg.rating);
          break;
        case "openFile":
          await this.openFile(msg.filePath, msg.line);
          break;
      }
    });
  }

  async handleUserMessage(text: string): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    const filePath = editor
      ? vscode.workspace.asRelativePath(editor.document.uri)
      : "";
    const line = editor ? editor.selection.active.line + 1 : 1;
    const repoId = getRepoId();

    this.postMessage({ type: "addMessage", role: "user", text });

    // Fetch context from graph
    this.postMessage({ type: "showLoading", text: "Querying code graph..." });
    let contextBundle;
    try {
      contextBundle = await this.client.contextQuery({
        repo_id: repoId,
        file_path: filePath,
        cursor_line: line,
        query: text,
      });

      const chips: Array<{
        name: string;
        kind: string;
        filePath: string;
        nodeId: number;
        startLine: number;
      }> = contextBundle.nodes.map((n: ContextNode) => ({
        name: n.name,
        kind: n.kind,
        filePath: n.file_path,
        nodeId: n.node_id,
        startLine: n.start_line,
      }));

      this.postMessage({ type: "showContextChips", nodes: chips });
    } catch {
      this.postMessage({
        type: "showError",
        text: "Failed to query code graph. Is the daemon running?",
      });
      return;
    }

    // Build LLM prompt with context and stream to chat
    this.postMessage({ type: "showLoading", text: "Thinking..." });
    try {
      const prompt = buildLlmPrompt(text, contextBundle);
      const response = await this.callLlm(prompt);
      this.postMessage({
        type: "addMessage",
        role: "assistant",
        text: response,
        requestId: contextBundle.request_id,
      });
    } catch (e: unknown) {
      const message = e instanceof Error ? e.message : String(e);
      this.postMessage({ type: "showError", text: `LLM error: ${message}` });
    }
  }

  private async handleFeedback(
    requestId: string,
    rating: number
  ): Promise<void> {
    const repoId = getRepoId();
    try {
      await this.client.submitFeedback({
        repo_id: repoId,
        request_id: requestId,
        rating,
      });
      this.postMessage({
        type: "feedbackAck",
        requestId,
        text: "Thanks for the feedback!",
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

  private async callLlm(prompt: string): Promise<string> {
    const config = vscode.workspace.getConfiguration("codeGraph");
    const provider = config.get<string>("llmProvider", "claude");
    const apiKey = config.get<string>("llmApiKey", "");
    const model = config.get<string>("llmModel", "claude-sonnet-4-20250514");

    if (!apiKey) {
      throw new Error(
        `No API key configured. Set codeGraph.llmApiKey in settings.`
      );
    }

    if (provider === "claude") {
      const res = await fetch("https://api.anthropic.com/v1/messages", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": apiKey,
          "anthropic-version": "2023-06-01",
        },
        body: JSON.stringify({
          model,
          max_tokens: 4096,
          messages: [{ role: "user", content: prompt }],
        }),
      });
      if (!res.ok) throw new Error(`Claude API ${res.status}: ${await res.text()}`);
      const data = (await res.json()) as {
        content: Array<{ type: string; text: string }>;
      };
      return data.content
        .filter((b) => b.type === "text")
        .map((b) => b.text)
        .join("");
    }

    if (provider === "openai") {
      const res = await fetch("https://api.openai.com/v1/chat/completions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${apiKey}`,
        },
        body: JSON.stringify({
          model,
          messages: [{ role: "user", content: prompt }],
          max_tokens: 4096,
        }),
      });
      if (!res.ok) throw new Error(`OpenAI API ${res.status}: ${await res.text()}`);
      const data = (await res.json()) as {
        choices: Array<{ message: { content: string } }>;
      };
      return data.choices[0]?.message?.content ?? "";
    }

    if (provider === "ollama") {
      const ollamaUrl = "http://127.0.0.1:11434/api/generate";
      const res = await fetch(ollamaUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model, prompt, stream: false }),
      });
      if (!res.ok) throw new Error(`Ollama API ${res.status}: ${await res.text()}`);
      const data = (await res.json()) as { response: string };
      return data.response;
    }

    throw new Error(`Unknown LLM provider: ${provider}`);
  }

  postMessage(message: unknown): void {
    this.view?.webview.postMessage(message);
  }
}
