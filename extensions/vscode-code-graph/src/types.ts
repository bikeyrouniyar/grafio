// --- Context Query ---

export interface SelectionRange {
  start_line: number;
  end_line: number;
}

export interface QueryOptions {
  max_nodes?: number;
  max_token_budget?: number;
  include_snippets?: boolean;
  include_summaries?: boolean;
  depth?: number;
  tier?: string;
}

export interface ContextQueryRequest {
  repo_id: string;
  file_path: string;
  selection?: SelectionRange;
  cursor_line?: number;
  query: string;
  options?: QueryOptions;
}

export interface AnchorInfo {
  node_id: number;
  kind: string;
  fq_name: string;
  file_path: string;
  start_line: number;
  end_line: number;
}

export interface GitSignals {
  last_modified: string | null;
  modification_count: number;
  primary_author: string | null;
}

export interface ContextNode {
  node_id: number;
  kind: string;
  fq_name: string;
  name: string;
  file_path: string;
  start_line: number;
  end_line: number;
  language: string;
  signature?: string;
  summary?: string;
  code_snippet?: string;
  relevance_score: number;
  git_signals?: GitSignals;
}

export interface RelationshipPath {
  from_node: number;
  to_node: number;
  relations: string[];
  confidence: string;
}

export interface QueryStats {
  total_candidates: number;
  nodes_returned: number;
  estimated_tokens: number;
  query_time_ms: number;
  retrieval_method: string;
}

export interface ContextQueryResponse {
  request_id: string;
  tier: string;
  anchor: AnchorInfo;
  high_level_summary: string;
  nodes: ContextNode[];
  paths: RelationshipPath[];
  stats: QueryStats;
}

// --- Impact Analysis ---

export interface ImpactAnalysisRequest {
  repo_id: string;
  node_id?: number;
  file_path?: string;
  line?: number;
  symbol?: string;
  depth?: number;
}

export interface ImpactedNode {
  node_id: number;
  kind: string;
  fq_name: string;
  file_path: string;
  start_line: number;
  end_line: number;
  impact_type: string;
  distance: number;
}

export interface ImpactAnalysisResponse {
  target_node: AnchorInfo;
  impacted_nodes: ImpactedNode[];
  impact_paths: RelationshipPath[];
  summary: string;
}

// --- Indexing ---

export interface IndexStartRequest {
  repo_id: string;
  root_path: string;
  languages?: string[];
  force?: boolean;
}

export interface IndexStartResponse {
  job_id: string;
  status: string;
}

export interface IndexUpdateRequest {
  repo_id: string;
  changed_files: string[];
}

export interface IndexStatsInfo {
  node_count: number;
  edge_count: number;
  file_count: number;
  last_full_index: string | null;
  last_incremental: string | null;
}

export interface IndexStatusResponse {
  repo_id: string;
  status: string;
  progress: {
    phase: string;
    files_processed: number;
    files_total: number;
    percentage: number;
  } | null;
  stats: IndexStatsInfo;
}

// --- Graph Explorer ---

export interface EdgeInfo {
  edge_id: number;
  kind: string;
  confidence: string;
  source: string;
  other_node: Record<string, unknown>;
}

export interface NodeDetailResponse {
  node: ContextNode;
  incoming_edges: EdgeInfo[];
  outgoing_edges: EdgeInfo[];
  code_snippet: string;
}

// --- Health ---

export interface RepoInfo {
  id: string;
  node_count: number;
  edge_count: number;
}

export interface HealthResponse {
  status: string;
  version: string;
  uptime_seconds: number;
  repos: RepoInfo[];
}

// --- Feedback ---

export interface FeedbackRequest {
  repo_id: string;
  request_id: string;
  rating: number;
}

// --- Graph Search ---

export interface GraphSearchResult {
  node_id: number;
  kind: string;
  fq_name: string;
  name: string;
  file_path: string;
  start_line: number;
  end_line: number;
  language: string;
  signature?: string;
}

// --- Chat Messages ---

export interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  requestId?: string;
}
