import * as vscode from "vscode";
import type {
  ContextQueryRequest,
  ContextQueryResponse,
  FeedbackRequest,
  GraphSearchResult,
  HealthResponse,
  ImpactAnalysisRequest,
  ImpactAnalysisResponse,
  IndexStartRequest,
  IndexStartResponse,
  IndexStatusResponse,
  IndexUpdateRequest,
  NodeDetailResponse,
} from "./types.js";

export class GrafioApiClient {
  private baseUrl: string;
  private statusBar: vscode.StatusBarItem;
  private connectionTimer: ReturnType<typeof setInterval> | undefined;

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl;
    this.statusBar = vscode.window.createStatusBarItem(
      vscode.StatusBarAlignment.Right,
      100
    );
    this.statusBar.text = "$(database) Graph: connecting...";
    this.statusBar.show();
    this.checkConnection();

    // Recheck connection every 30s
    this.connectionTimer = setInterval(() => this.checkConnection(), 30_000);
  }

  dispose(): void {
    if (this.connectionTimer) {
      clearInterval(this.connectionTimer);
    }
    this.statusBar.dispose();
  }

  private async checkConnection(): Promise<void> {
    try {
      await this.health();
      this.statusBar.text = "$(database) Graph: connected";
      this.statusBar.tooltip = "Code Graph daemon is running";
      this.statusBar.command = undefined;
    } catch {
      this.statusBar.text = "$(database) Graph: offline";
      this.statusBar.tooltip =
        "Code Graph daemon is not running. Click to start indexing.";
      this.statusBar.command = "codeGraph.indexWorkspace";
    }
  }

  showIndexing(): void {
    this.statusBar.text = "$(sync~spin) Graph: indexing...";
  }

  showConnected(): void {
    this.statusBar.text = "$(database) Graph: connected";
  }

  // --- API Methods ---

  async health(): Promise<HealthResponse> {
    return this.get("/health");
  }

  async contextQuery(
    request: ContextQueryRequest
  ): Promise<ContextQueryResponse> {
    return this.post("/context/query", request);
  }

  async impactAnalysis(
    request: ImpactAnalysisRequest
  ): Promise<ImpactAnalysisResponse> {
    return this.post("/context/impact", request);
  }

  async graphNodeDetail(nodeId: number): Promise<NodeDetailResponse> {
    return this.get(`/graph/node/${nodeId}`);
  }

  async graphSearch(request: {
    repo_id: string;
    query: string;
    kinds?: string[];
    languages?: string[];
    limit?: number;
  }): Promise<GraphSearchResult[]> {
    return this.post("/graph/search", request);
  }

  async indexStart(request: IndexStartRequest): Promise<IndexStartResponse> {
    return this.post("/index/start", request);
  }

  async indexUpdate(request: IndexUpdateRequest): Promise<void> {
    await this.post("/index/update", request);
  }

  async indexStatus(repoId: string): Promise<IndexStatusResponse> {
    return this.get(`/index/status/${repoId}`);
  }

  async submitFeedback(request: FeedbackRequest): Promise<void> {
    await this.post("/feedback/submit", request);
  }

  // --- HTTP helpers ---

  private async get<T>(path: string): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}: ${await res.text()}`);
    }
    return res.json() as Promise<T>;
  }

  private async post<T>(path: string, body: unknown): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}: ${await res.text()}`);
    }
    return res.json() as Promise<T>;
  }
}
