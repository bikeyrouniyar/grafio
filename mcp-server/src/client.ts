import type {
  ContextQueryRequest,
  ContextQueryResponse,
  FeedbackRequest,
  GraphSearchResponse,
  HealthResponse,
  ImpactAnalysisRequest,
  ImpactAnalysisResponse,
  IndexStartRequest,
  IndexStartResponse,
  IndexStatusResponse,
  NodeDetailResponse,
} from "./types.js";

export class GrafioClient {
  private baseUrl: string;

  constructor(baseUrl: string = "http://127.0.0.1:9742") {
    this.baseUrl = baseUrl;
  }

  async health(): Promise<HealthResponse> {
    return this.get("/health");
  }

  async contextQuery(request: ContextQueryRequest): Promise<ContextQueryResponse> {
    return this.post("/context/query", request);
  }

  async impactAnalysis(request: ImpactAnalysisRequest): Promise<ImpactAnalysisResponse> {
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
  }): Promise<GraphSearchResponse> {
    return this.post("/graph/search", request);
  }

  async indexStart(request: IndexStartRequest): Promise<IndexStartResponse> {
    return this.post("/index/start", request);
  }

  async indexStatus(repoId: string): Promise<IndexStatusResponse> {
    return this.get(`/index/status/${repoId}`);
  }

  async indexUpdate(request: {
    repo_id: string;
    changed_files: string[];
  }): Promise<{ files_processed: number; nodes_created: number; edges_created: number }> {
    return this.post("/index/update", request);
  }

  async submitFeedback(request: FeedbackRequest): Promise<void> {
    await this.post("/feedback/submit", request);
  }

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
