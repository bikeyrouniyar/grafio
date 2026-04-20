# Grafio — Technical Document

**Version:** 0.1.1
**Author:** Bikey Rouniyar
**License:** MIT

---

## Table of Contents

1. [What is Grafio](#1-what-is-grafio)
2. [Why Grafio Exists — The Problem](#2-why-grafio-exists--the-problem)
3. [How It Works — Architecture Overview](#3-how-it-works--architecture-overview)
4. [Technology Stack](#4-technology-stack)
5. [Core Components](#5-core-components)
6. [Data Model](#6-data-model)
7. [Detailed Flows](#7-detailed-flows)
8. [API Reference](#8-api-reference)
9. [MCP Tools — AI Assistant Integration](#9-mcp-tools--ai-assistant-integration)
10. [VS Code Extension](#10-vs-code-extension)
11. [Configuration](#11-configuration)
12. [Deployment](#12-deployment)
13. [Supported Languages](#13-supported-languages)
14. [Performance Characteristics](#14-performance-characteristics)

---

## 1. What is Grafio

Grafio is a **daemon-based code intelligence sidecar** that builds a **structural knowledge graph** from your codebase. It indexes every symbol (class, function, method, interface, route, etc.) and the relationships between them (calls, imports, extends, implements, etc.) into a SQLite graph database. It then exposes this graph through three interfaces:

- **HTTP API** (FastAPI on port 9742) — for any tool or script to query the graph
- **MCP Server** (Model Context Protocol) — for AI assistants like Claude Code, Cursor, and Copilot
- **VS Code Extension** — for interactive chat, graph visualization, and inline commands

In short: Grafio gives AI coding assistants **structural understanding** of your code — not just text search, but actual knowledge of what calls what, what depends on what, and what breaks if you change something.

---

## 2. Why Grafio Exists — The Problem

AI coding assistants today rely on two primary strategies to understand code:

### Strategy 1: Grep + Read (Brute Force)

The assistant searches for text patterns with `grep`/`rg`, then reads the matching files. This works for simple lookups but fails for structural questions:

- **"What happens when `createOrder()` is called?"** — Grep finds the definition, but not the 5 services it calls across 3 microservices.
- **"What breaks if I rename `validateInventory()`?"** — Grep finds text matches for the name, but misses transitive callers two hops away.
- **"Show me the full flow from HTTP request to database write"** — Grep can't trace call chains.

### Strategy 2: Large Context Windows (Token Dumping)

The assistant reads entire directories into its context. This is expensive, slow, and hits token limits on any non-trivial codebase.

### What Grafio Solves

Grafio pre-computes the structural relationships in your code **once** (during indexing), then answers structural queries **instantly** by traversing the graph. Instead of 5–10 Grep+Read calls to trace a flow, a single `code_graph_context` call returns the anchor method, everything it calls, everything that calls it, and the relationship paths — all within a configurable token budget.

| Capability | Grep + Read | Grafio |
|---|---|---|
| Find a symbol by name | Works | Works |
| Trace a call chain across files | 5–10 tool calls | 1 tool call |
| Find all callers (transitive) | Misses indirect callers | Graph traversal |
| Impact analysis before refactor | Manual, incomplete | Automated, complete |
| Token cost for cross-file flows | 15,000–30,000 tokens | 3,000–8,000 tokens |
| Works without indexing | Yes | No (requires initial index) |

---

## 3. How It Works — Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                      DATA SOURCES                           │
│                                                             │
│  ┌──────────────┐  ┌──────────┐  ┌────────┐  ┌──────────┐  │
│  │  Tree-sitter  │  │   LSP    │  │  Git   │  │  File    │  │
│  │  (parsing)    │  │ (types)  │  │(blame) │  │ Watcher  │  │
│  └──────┬───────┘  └────┬─────┘  └───┬────┘  └────┬─────┘  │
└─────────┼───────────────┼────────────┼────────────┼─────────┘
          │               │            │            │
          ▼               ▼            ▼            ▼
┌─────────────────────────────────────────────────────────────┐
│                     CORE ENGINE                             │
│                                                             │
│  ┌──────────────────────────────────────────────────────┐   │
│  │               Indexer Orchestrator                    │   │
│  │  File Walker → Parser → Node/Edge Extraction →       │   │
│  │  Cross-file Resolution → Git Enrichment → LSP Enrich │   │
│  └──────────────────────┬───────────────────────────────┘   │
│                         │                                   │
│                         ▼                                   │
│  ┌──────────────────────────────────────────────────────┐   │
│  │            SQLite Graph Store (WAL mode)              │   │
│  │   repositories | nodes | edges | embeddings |        │   │
│  │   feedback | index_state | unresolved_references     │   │
│  └──────────────────────┬───────────────────────────────┘   │
│                         │                                   │
│                         ▼                                   │
│  ┌──────────────────────────────────────────────────────┐   │
│  │              Retrieval Layer                          │   │
│  │  Anchoring → Classification → Graph Traversal →      │   │
│  │  Hybrid Scoring → Token-Budgeted Context Assembly    │   │
│  └──────────────────────┬───────────────────────────────┘   │
└─────────────────────────┼───────────────────────────────────┘
                          │
          ┌───────────────┼───────────────┐
          ▼               ▼               ▼
┌──────────────┐  ┌─────────────┐  ┌─────────────────┐
│  HTTP API    │  │ MCP Server  │  │ VS Code Extension│
│  (FastAPI)   │  │ (Node.js)   │  │  (TypeScript)    │
│  :9742       │  │ (stdio)     │  │  Chat + Graph    │
└──────────────┘  └─────────────┘  └─────────────────┘
       │                │                    │
       ▼                ▼                    ▼
   Scripts/CI     Claude Code /         IDE Users
                  Cursor / Copilot
```

### The Three Layers

1. **Indexing Layer** — Parses source code using Tree-sitter, extracts symbols (nodes) and relationships (edges), resolves cross-file references, enriches with git history and LSP type information. Stores everything in SQLite.

2. **Retrieval Layer** — Receives a query anchored at a code location, classifies the query scope, traverses the graph, scores candidates using hybrid signals (graph distance, embeddings, git recency, co-change frequency), and assembles a token-budgeted context bundle.

3. **Interface Layer** — Exposes the retrieval layer through HTTP endpoints, MCP tools (for AI assistants), and a VS Code extension (for humans).

---

## 4. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Language (daemon)** | Python 3.12+ | Core indexing, retrieval, and API server |
| **Language (MCP bridge)** | TypeScript / Node.js | MCP protocol stdio transport |
| **Language (VS Code ext)** | TypeScript | IDE integration, chat panel, graph visualization |
| **HTTP Framework** | FastAPI + Uvicorn | Async REST API |
| **Database** | SQLite (via aiosqlite) | Graph storage, WAL journaling for concurrent reads |
| **Code Parsing** | Tree-sitter | AST-level parsing for 6+ languages |
| **LSP Integration** | Custom JSON-RPC client | Type-accurate edge enrichment |
| **Git Integration** | pygit2 (libgit2 bindings) | Blame, commit history, co-change detection |
| **File Watching** | watchdog | Incremental re-indexing on file save |
| **Embeddings (optional)** | OpenAI `text-embedding-3-small` | Semantic similarity search |
| **CLI** | Typer | Command-line interface |
| **Config** | Pydantic + pydantic-settings | Typed configuration with env var overrides |
| **Testing** | pytest + pytest-asyncio | Unit, integration, and evaluation tests |
| **Linting** | Ruff | Fast Python linting and formatting |
| **Type Checking** | mypy (strict mode) | Static type safety |
| **Build** | Hatchling | Python package building |

---

## 5. Core Components

### 5.1 Indexer (`src/grafio/indexer/`)

The indexer is responsible for parsing source code and building the knowledge graph.

#### Orchestrator (`orchestrator.py`)

The top-level entry point for indexing. Coordinates the full pipeline:

1. **`index_repo()`** — Full repository indexing. Walks all files, parses with Tree-sitter, extracts nodes/edges, resolves cross-file references, commits to database.
2. **`index_files()`** — Incremental indexing. Re-indexes only changed/deleted files, then re-resolves cross-file edges.
3. **`enrich_repo()`** — Post-indexing enrichment. Runs git enrichment (blame, co-change, test detection) and LSP enrichment (type-accurate edge resolution, call hierarchy).

#### File Walker (`walker.py`)

Traverses the repository respecting ignore rules:
- Skips directories: `.git`, `node_modules`, `__pycache__`, `venv`, `dist`, `build`, `target`, `vendor`, and 30+ more
- Skips file types: `.min.js`, `.map`, `.lock`, `.pyc`, `.class`, binaries, images
- Skips specific files: `package-lock.json`, `yarn.lock`, `Cargo.lock`
- Enforces max file size: 1 MB (configurable)

#### Tree-sitter Parser (`treesitter.py`)

Wraps the Tree-sitter library to parse source code into ASTs. Routes each file to the appropriate language-specific extractor based on file extension.

#### Language Extractors (`languages/`)

Each supported language has a dedicated extractor that inherits from `LanguageExtractor` (base class in `base.py`):

| File | Language | Extracts |
|---|---|---|
| `typescript.py` | TypeScript / JavaScript | Classes, interfaces, functions, methods, arrow functions, type aliases, enums, decorators, routes (Express/NestJS) |
| `python_lang.py` | Python | Classes, functions, methods, decorators, module-level variables, Flask/FastAPI routes |
| `java.py` | Java | Classes, interfaces, enums, methods, fields, annotations, Spring REST endpoints |
| `go.py` | Go | Structs, interfaces, functions, methods, type aliases |
| `rust_lang.py` | Rust | Structs, enums, traits, functions, methods, impl blocks |

Each extractor produces:
- **Nodes**: Symbols with kind, name, fully-qualified name, line range, signature, docstring, visibility, test flag
- **Edges**: Relationships like CALLS, IMPORTS, EXTENDS, IMPLEMENTS, USES_TYPE, OWNS

#### LSP Bridge (`lsp_bridge.py`)

Optionally starts language server processes (typescript-language-server, pyright, jdtls, gopls, rust-analyzer) to enrich the graph with type-accurate information:
- Resolves unresolved cross-file references using Go-to-Definition
- Enriches call hierarchy with callers/callees
- Upgrades edge confidence from MEDIUM to HIGH when LSP confirms the relationship

#### Git Enricher (`git_enricher.py`)

Uses pygit2 to extract signals from git history:
- **Node enrichment**: `last_modified_at`, `modification_count`, `primary_author` from git blame
- **Co-change edges**: Files that frequently change together get `CO_CHANGES` edges (symbols in co-changing files)
- **Test detection**: Heuristically links test files to their targets via naming conventions (`*Test.java`, `test_*.py`, `*.spec.ts`)

### 5.2 Retriever (`src/grafio/retriever/`)

The retriever answers queries by navigating the graph and assembling context.

#### Anchoring (`anchoring.py`)

Given a file path and line number, finds the nearest enclosing symbol (node) in the graph. This is the "anchor" — the starting point for graph traversal.

#### Query Classifier (`classifier.py`)

Classifies each natural-language query into one of three tiers that control traversal depth and breadth:

| Tier | Depth | Max Nodes | When Used |
|---|---|---|---|
| **LOCAL** | 1 hop | 5 | "What does this method do?", "Explain this function", "Fix this bug" |
| **NEIGHBORHOOD** | 2 hops | 12 | "How does this work?", general questions (default tier) |
| **CROSS_CUTTING** | 3 hops | 25 | "What will break if I change this?", "End to end flow", "All callers" |

Classification uses keyword matching against curated lists:
- **LOCAL keywords**: "what does this", "explain this", "fix this", "this method", "this function", "what's wrong with this"
- **CROSS_CUTTING keywords**: "impact", "break", "all callers", "end to end", "entire flow", "downstream", "upstream", "everywhere"
- **Default**: NEIGHBORHOOD (2 hops, 12 nodes)

#### Graph Traversal (`graph_traversal.py`)

BFS traversal of the graph from anchor node(s):
- **Forward traversal** (`traverse`): Follows outgoing edges (what does this call?)
- **Reverse traversal** (`traverse_reverse`): Follows incoming edges (what calls this?)
- Respects depth limits per tier
- Optionally includes/excludes test nodes
- Returns `TraversalCandidate` objects with the node, distance, traversal path, and edge confidence

#### Hybrid Scorer (`scorer.py`)

Ranks traversal candidates using five weighted signals:

| Signal | Weight | Description |
|---|---|---|
| **Graph Distance** | 35% | Exponential decay: `1 / 2^distance`. Depth-1 = 0.5, depth-2 = 0.25. High-confidence edges get a 1.2x multiplier. |
| **Embedding Similarity** | 25% | Cosine similarity between query embedding and node embedding (optional, requires OpenAI). |
| **Git Recency** | 20% | `1 / (1 + days_since_modified / 30)`. Recently changed code is more relevant. |
| **Git Co-change** | 10% | 0.8 boost if the candidate was reached via a `CO_CHANGES` edge. |
| **Node Kind Boost** | 10% | Functions/methods = 1.0, classes = 0.8, routes = 0.9, variables = 0.4, files = 0.1. |

**Penalty**: Sibling methods (reached by traversing UP to a class then DOWN to another method via OWNS edges) receive an 85% score penalty. These are almost always noise — when you ask about `createOrder()`, you don't need `deleteOrder()` just because they're in the same class.

#### Context Assembler (`context_assembler.py`)

Takes scored candidates and assembles a token-budgeted context bundle:
1. Always includes the anchor node (full code)
2. Adds candidates in score order until the token budget is exhausted
3. Reads actual source code from disk for code snippets
4. Supports two detail levels:
   - `code` — Full source code of each node (default)
   - `signatures` — Only method signatures (~10x fewer tokens)
5. Builds a high-level summary and relationship path descriptions

#### Feedback Tuner (`tuner.py`)

Accepts user ratings (1–5 stars) for query results and stores them in the `feedback` table. Future iterations will use this data to tune scoring weights per repository.

### 5.3 Server (`src/grafio/server/`)

#### App Factory (`app.py`)

Creates the FastAPI application with:
- CORS middleware (all origins, for local development)
- Lifespan management: connects to SQLite on startup, loads repository root paths, closes DB on shutdown
- Shared state: config, database, indexer, retriever, request cache
- Five route groups: health, index, context, graph, feedback

#### Route Handlers (`routes/`)

| Module | Endpoints | Purpose |
|---|---|---|
| `health.py` | `GET /health` | Health check with uptime and per-repo stats |
| `index.py` | `POST /index/start`, `POST /index/update`, `GET /index/status/{repo_id}` | Trigger full/incremental indexing, check status |
| `context.py` | `POST /context/query`, `POST /context/impact` | Core retrieval: context bundles and impact analysis |
| `graph.py` | `GET /graph/node/{node_id}`, `GET /graph/search` | Direct graph access: node details, symbol search |
| `feedback.py` | `POST /feedback` | User feedback on query results |

#### Request Cache (`request_cache.py`)

In-memory cache that links request IDs to their results, enabling the feedback loop to know which nodes were returned for a given query.

### 5.4 MCP Server (`mcp-server/`)

A Node.js bridge that translates MCP (Model Context Protocol) tool calls from AI assistants into HTTP requests to the Grafio daemon.

**Transport**: stdio (the AI assistant spawns the MCP server as a child process)

**Components**:
- `index.ts` — MCP server entrypoint, registers tools, handles stdio transport
- `client.ts` — HTTP client that calls the Grafio daemon API
- `tools.ts` — Defines the 6 MCP tools with schemas and descriptions
- `types.ts` — TypeScript interfaces mirroring the daemon's response models
- `formatters.ts` — Formats daemon responses into concise text for AI consumption

### 5.5 CLI (`src/grafio/cli.py`)

The `grafio` command-line interface built with Typer:

```
grafio index   --repo-id <id> --root <path> [--force] [--languages py,ts,java]
grafio serve   [--host 127.0.0.1] [--port 9742] [--no-watch]
grafio stats   --repo-id <id>
grafio enrich  --repo-id <id> --root <path>
```

| Command | Description |
|---|---|
| `index` | Run a full index of a repository. Skips unchanged files unless `--force`. |
| `serve` | Start the HTTP API server. Optionally starts file watchers for all indexed repos. |
| `stats` | Print index statistics (node counts, edge counts, languages, last indexed). |
| `enrich` | Run git + LSP enrichment on an already-indexed repository. |

---

## 6. Data Model

### 6.1 Node Types (16 kinds)

Nodes represent code symbols. Each node belongs to one repository and one file.

| Kind | Example |
|---|---|
| `file` | `src/services/OrderService.ts` |
| `module` | Python module |
| `class` | `OrderService`, `UserRepository` |
| `interface` | `IOrderService`, `Serializable` |
| `function` | `createOrder()`, `validateInput()` |
| `method` | `OrderService.create()` |
| `enum` | `OrderStatus` |
| `struct` | Go/Rust struct |
| `trait` | Rust trait |
| `type_alias` | `type UserId = string` |
| `variable` | Module-level variables |
| `constant` | `const MAX_RETRIES = 3` |
| `decorator` | `@Transactional`, `@app.route` |
| `route` | `POST /api/orders` |
| `test` | `testCreateOrder()` |
| `external` | Phantom node for external dependencies |

### 6.2 Edge Types (14 kinds)

Edges represent relationships between nodes. Each edge has a source (how it was detected) and a confidence level.

| Kind | Meaning | Example |
|---|---|---|
| `CALLS` | Function/method invocation | `createOrder() → validateInventory()` |
| `IMPORTS` | Module/package import | `OrderService → InventoryClient` |
| `EXTENDS` | Class inheritance | `AdminUser → BaseUser` |
| `IMPLEMENTS` | Interface implementation | `OrderServiceImpl → IOrderService` |
| `USES_TYPE` | Type reference | `createOrder() → OrderDTO` |
| `OWNS` | Containment (class owns method) | `OrderService → create()` |
| `OVERRIDES` | Method override | `AdminUser.save() → BaseUser.save()` |
| `DECORATES` | Decorator application | `@Transactional → createOrder()` |
| `RETURNS_TYPE` | Return type | `getUser() → UserDTO` |
| `PARAMETER_TYPE` | Parameter type | `createOrder(order: OrderDTO)` |
| `THROWS` | Exception throwing | `validate() → ValidationError` |
| `HTTP_CALLS` | HTTP endpoint call | `OrderService → POST /api/inventory` |
| `CO_CHANGES` | Git co-change correlation | Files that change together |
| `TESTS` | Test-to-target mapping | `OrderServiceTest → OrderService` |

### 6.3 Edge Sources

| Source | Description |
|---|---|
| `treesitter` | Detected by Tree-sitter AST parsing (primary source) |
| `lsp` | Confirmed/discovered by Language Server Protocol |
| `git` | Derived from git history (co-changes, test detection) |
| `heuristic` | Inferred by naming conventions or patterns |

### 6.4 Confidence Levels

| Level | Meaning |
|---|---|
| `high` | Exact FQ name match or LSP-confirmed |
| `medium` | Tree-sitter detection with reasonable certainty |
| `low` | Name-only match or heuristic inference |

### 6.5 Database Schema

SQLite database with 7 core tables:

```sql
repositories    — Registry of indexed repos (id, root_path, timestamps)
nodes           — Code symbols (kind, fq_name, file_path, line range, language, signature, git signals)
edges           — Relationships (src → dst, kind, confidence, source)
embeddings      — Optional vector embeddings (node_id, vector blob, model)
feedback        — User ratings for query results (query, rating, nodes returned)
index_state     — Per-file indexing state (content_hash for change detection)
unresolved_references — Dangling cross-file references awaiting resolution
```

**Performance indexes** (9 indexes):
- `nodes`: indexed on `(repo_id, kind)`, `(repo_id, file_path)`, `(repo_id, fq_name)`, `(repo_id, language)`
- `edges`: indexed on `(repo_id, src_node_id)`, `(repo_id, dst_node_id)`, `(repo_id, kind)`, `(repo_id, src_node_id, kind)`
- `index_state`: indexed on `(repo_id, content_hash)`

---

## 7. Detailed Flows

### 7.1 Full Indexing Flow

Triggered by: `grafio index --repo-id <id> --root <path>` or `POST /index/start`

```
START
  │
  ├─ 1. Ensure repository record exists in DB
  │
  ├─ 2. Walk repository files
  │     ├─ Skip ignored directories (node_modules, .git, venv, etc.)
  │     ├─ Skip ignored extensions (.min.js, .lock, .pyc, etc.)
  │     ├─ Skip files > 1MB
  │     └─ Filter by requested languages (optional)
  │
  ├─ 3. For each file:
  │     ├─ Detect language from extension
  │     ├─ Compute SHA-256 content hash
  │     ├─ Skip if hash matches index_state (unchanged) — unless --force
  │     ├─ Parse with Tree-sitter → AST
  │     ├─ Run language-specific extractor → ExtractedNodes + ExtractedEdges
  │     ├─ Delete old nodes/edges for this file (clean slate)
  │     ├─ Insert FILE node (anchor for IMPORTS edges)
  │     ├─ Insert extracted nodes → get node IDs
  │     ├─ Insert intra-file edges (both endpoints in this file)
  │     ├─ Store cross-file edges as unresolved_references
  │     └─ Update index_state with new content hash
  │
  ├─ 4. Resolve cross-file edges (all at once):
  │     ├─ Strategy 1: Exact fq_name match → HIGH confidence edge
  │     ├─ Strategy 2: Simple name match → LOW confidence edge
  │     ├─ Strategy 3: External dependency → Create phantom EXTERNAL node
  │     └─ Strategy 4: Leave as unresolved (for LSP to resolve later)
  │
  ├─ 5. Commit to database
  │
  └─ 6. Update repository timestamps
END → Returns IndexStats (files processed/skipped, nodes/edges created, duration)
```

### 7.2 Incremental Indexing Flow

Triggered by: File watcher (on save) or `POST /index/update` or `code_graph_update` MCP tool

```
START (with list of changed + deleted file paths)
  │
  ├─ 1. For each deleted file:
  │     └─ Delete all nodes, edges, and index_state for that file
  │
  ├─ 2. For each changed file:
  │     ├─ Detect language, compute hash
  │     ├─ Delete old data for this file
  │     ├─ Parse → Extract → Insert (same as full index, single file)
  │     └─ Update index_state
  │
  ├─ 3. Re-resolve cross-file edges (same strategies as full index)
  │
  └─ 4. Update repository incremental timestamp
END → Returns IndexStats
```

### 7.3 Enrichment Flow

Triggered by: `grafio enrich --repo-id <id> --root <path>`

```
START
  │
  ├─ Phase A: Git Enrichment
  │     ├─ Run git blame on all indexed files
  │     │   └─ Update nodes: last_modified_at, modification_count, primary_author
  │     ├─ Compute co-change edges
  │     │   └─ Find file pairs that appear together in 3+ commits → CO_CHANGES edges
  │     └─ Detect test targets
  │         └─ Match test files to source files by naming convention → TESTS edges
  │
  └─ Phase B: LSP Enrichment (if enabled)
        ├─ Start language server processes (one per language)
        ├─ Resolve unresolved_references via Go-to-Definition
        │   └─ Convert LOW-confidence edges to HIGH-confidence
        ├─ Enrich call hierarchy
        │   └─ Discover CALLS edges missed by Tree-sitter
        └─ Shutdown language servers
END → Returns enrichment stats
```

### 7.4 Context Query Flow

Triggered by: `POST /context/query` or `code_graph_context` MCP tool

This is the core retrieval flow — the most important flow in the system.

```
START (input: repo_id, file_path, line, query, options)
  │
  ├─ 1. ANCHOR — Find the nearest symbol at the given file:line
  │     └─ SQL: SELECT * FROM nodes WHERE repo_id=? AND file_path=?
  │            AND start_line <= ? AND end_line >= ? ORDER BY (end_line - start_line)
  │     (Finds the smallest enclosing node — a method inside a class, not the class itself)
  │
  ├─ 2. CLASSIFY — Determine query scope
  │     ├─ Check for CROSS_CUTTING keywords → 3 hops, 25 nodes max
  │     ├─ Check for LOCAL keywords → 1 hop, 5 nodes max
  │     └─ Default → NEIGHBORHOOD: 2 hops, 12 nodes max
  │
  ├─ 3. TRAVERSE — BFS through the graph
  │     ├─ LOCAL: traverse(anchor, depth=1, max_candidates=8)
  │     ├─ NEIGHBORHOOD: traverse(anchor, depth=2, max_candidates=30)
  │     └─ CROSS_CUTTING: traverse(anchor, depth=3, max=80) + traverse_reverse(anchor, depth=3)
  │
  ├─ 4. SCORE — Rank candidates using hybrid signals
  │     ├─ Graph distance (35%): 1/2^depth, high-confidence edge bonus
  │     ├─ Embedding similarity (25%): cosine similarity (if embeddings enabled)
  │     ├─ Git recency (20%): 1/(1 + days/30)
  │     ├─ Git co-change (10%): 0.8 if reached via CO_CHANGES edge
  │     ├─ Node kind boost (10%): functions=1.0, classes=0.8, variables=0.4
  │     └─ Sibling penalty: 85% penalty for methods in same class via OWNS traversal
  │
  ├─ 5. ASSEMBLE — Build token-budgeted context bundle
  │     ├─ Include anchor node (always, full code)
  │     ├─ Add scored candidates in order until budget exhausted
  │     ├─ Read source code from disk for snippets
  │     ├─ Build relationship path descriptions
  │     └─ Generate high-level summary
  │
  └─ 6. RESPOND — Return ContextQueryResponse
        ├─ anchor: { node_id, kind, fq_name, file_path, lines }
        ├─ nodes: [ { node_id, kind, fq_name, code_snippet, relevance_score, git_signals } ]
        ├─ paths: [ { from → to, relations, confidence } ]
        └─ stats: { candidates_found, nodes_returned, tokens_used, query_time_ms }
END
```

### 7.5 Impact Analysis Flow

Triggered by: `POST /context/impact` or `code_graph_impact` MCP tool

```
START (input: repo_id + one of: node_id, file_path+line, symbol name)
  │
  ├─ 1. Find the target node (by ID, location, or name search)
  │
  ├─ 2. Reverse traverse — find everything that DEPENDS on this node
  │     └─ BFS following incoming edges: who CALLS this? who IMPORTS this?
  │        who EXTENDS this? (up to configurable depth, default 3)
  │
  ├─ 3. Build impact report
  │     ├─ List all impacted nodes with distance and impact type
  │     ├─ Separate production code from test code
  │     ├─ Group test methods by file (summarize as "TestFile: N tests")
  │     └─ Build relationship paths showing HOW each node depends on target
  │
  └─ 4. Return ImpactAnalysisResponse
        ├─ target_node: { the node being changed }
        ├─ impacted_nodes: [ { node, impact_type, distance, file_path } ]
        ├─ impact_paths: [ { from → to, relations } ]
        └─ summary: "Changing X could impact N symbols across M files"
END
```

### 7.6 File Watcher Flow

Active when: `grafio serve` is running (unless `--no-watch`)

```
LOOP (continuous, using watchdog library)
  │
  ├─ File system event detected (create/modify/delete)
  │
  ├─ Debounce: wait 500ms for burst of changes to settle
  │
  ├─ Filter: Is the file in an indexed repository?
  │         Is it a supported language extension?
  │         Is it not in an ignored directory?
  │
  ├─ YES → Trigger incremental indexing (index_files flow)
  │         Re-resolve cross-file edges
  │
  └─ NO → Ignore
```

---

## 8. API Reference

Base URL: `http://127.0.0.1:9742`

### Health

**`GET /health`**

Returns daemon health status with per-repo statistics.

```json
{
  "status": "healthy",
  "uptime_seconds": 3600,
  "repos": {
    "nim-saver-uservice": {
      "nodes": 1250,
      "edges": 3400,
      "last_indexed": "2026-04-16T10:00:00Z"
    }
  }
}
```

### Indexing

**`POST /index/start`**

Start a full index of a repository.

```json
{
  "repo_id": "nim-saver-uservice",
  "root_path": "/opt/repos/nim-saver-uservice",
  "languages": ["java", "typescript"],
  "force": false
}
```

**`POST /index/update`**

Incrementally re-index specific files.

```json
{
  "repo_id": "nim-saver-uservice",
  "changed_files": ["src/services/OrderService.java"],
  "deleted_files": []
}
```

**`GET /index/status/{repo_id}`**

Get indexing status and statistics for a repository.

### Context (Core Retrieval)

**`POST /context/query`**

Get a context bundle for a code location. This is the primary retrieval endpoint.

```json
{
  "repo_id": "nim-saver-uservice",
  "file_path": "src/services/OrderService.java",
  "cursor_line": 45,
  "query": "How does order creation work and what services does it call?",
  "options": {
    "max_nodes": 12,
    "max_token_budget": 8000,
    "detail": "code",
    "tier": "auto"
  }
}
```

**`POST /context/impact`**

Analyze what breaks if a symbol changes.

```json
{
  "repo_id": "nim-saver-uservice",
  "file_path": "src/services/InventoryService.java",
  "line": 30,
  "depth": 3
}
```

### Graph (Direct Access)

**`GET /graph/node/{node_id}`**

Get full node details including incoming and outgoing edges.

**`GET /graph/search?repo_id=X&query=Y&kinds=class,method&limit=20`**

Search for symbols by name or endpoint path. Excludes test code by default.

### Feedback

**`POST /feedback`**

Submit a rating for a query result.

```json
{
  "request_id": "uuid-from-query-response",
  "repo_id": "nim-saver-uservice",
  "rating": 4
}
```

---

## 9. MCP Tools — AI Assistant Integration

Grafio exposes 6 tools via MCP that AI assistants (Claude Code, Cursor, Copilot) can invoke:

### `code_graph_context`

**Purpose**: Get code context from the structural knowledge graph — the anchor method, related symbols with code snippets, call relationships, and callers.

**When to use**:
- Understanding how a method works AND what it calls across multiple files/services
- Exploring unfamiliar code where you don't know which files to read
- Questions like "how does X work and what does it touch?"

**When NOT to use**:
- You already know the exact file — just Read it directly
- Searching for text patterns or config values — use Grep
- The method only calls external libraries — the graph has weak edges for externals

**Parameters**: `repoId`, `filePath`, `line`, `query`, `maxNodes?`, `maxTokenBudget?`, `detail?`

### `code_graph_impact`

**Purpose**: Find everything that breaks if you change a symbol — all callers, dependents, and test coverage.

**When to use**:
- Before any refactor or rename
- Before removing a method — find all callers across the entire repo
- Understanding test coverage for a specific method

**Parameters**: `repoId`, `filePath?`, `line?`, `symbol?`, `depth?`

### `code_graph_search`

**Purpose**: Search the code graph for symbols by name or endpoint path.

**When to use**:
- You know the symbol name but not the file
- Searching by REST endpoint path (e.g., `/api/audit/query`)
- Finding all classes/methods matching a name pattern

**Parameters**: `repoId`, `query`, `kinds?`, `limit?`

### `code_graph_node`

**Purpose**: Get full details for a specific node including code, incoming/outgoing edges.

**Parameters**: `nodeId`

### `code_graph_status`

**Purpose**: Check indexing status or trigger first-time indexing.

**Parameters**: `repoId`, `rootPath?`

### `code_graph_update`

**Purpose**: Incrementally re-index specific files after edits.

**Parameters**: `repoId`, `changedFiles`

---

## 10. VS Code Extension

Located in `extensions/vscode-code-graph/`.

### Features

- **Chat Panel** — Ask questions about code with graph-powered context. The extension sends queries to the Grafio daemon and displays streaming responses.
- **Graph Explorer** — Visual webview showing the code graph as an interactive node-and-edge diagram. Click nodes to navigate to source.
- **Commands**:
  - `Grafio: Ask About Code` — Open chat with a question about the current selection
  - `Grafio: Explain Flow` — Trace the call flow from the current cursor position
  - `Grafio: Impact Analysis` — Show what breaks if you change the symbol under cursor
  - `Grafio: Open Chat` — Open the chat panel
  - `Grafio: Open Graph` — Open the graph explorer
  - `Grafio: Index Workspace` — Trigger indexing of the current workspace
- **Auto-index on save** — When you save a file, the extension triggers incremental re-indexing

### Architecture

```
VS Code Extension
  ├── extension.ts       → Registers commands, activates panels
  ├── api.ts             → GrafioApiClient (HTTP calls to daemon)
  ├── chat/              → Chat webview panel (HTML + JS)
  ├── graph-explorer/    → Graph visualization webview (D3/force-graph)
  └── commands/          → Command handlers (ask, explain, impact, index)
```

---

## 11. Configuration

Grafio uses a layered configuration system:

### Config File

`~/.grafio/config.toml`

```toml
[server]
host = "127.0.0.1"
port = 9742
db_path = "~/.grafio/graph.db"

[indexing]
watch_enabled = true
watch_debounce_ms = 500
max_file_size_bytes = 1000000
batch_size = 50

[retrieval]
default_max_nodes = 12
default_max_token_budget = 6000
default_depth = 2

[retrieval.scoring_weights]
graph_distance = 0.35
embedding_similarity = 0.25
git_recency = 0.20
git_cochange = 0.10
node_kind_boost = 0.10

[lsp]
enabled = true
timeout_ms = 10000

[embedding]
enabled = false
provider = "openai"
model = "text-embedding-3-small"
api_key_env = "OPENAI_API_KEY"
dimensions = 1536
```

### Environment Variable Overrides

All config values can be overridden with environment variables using the `GRAFIO_` prefix and `__` as the nesting delimiter:

```bash
GRAFIO_SERVER__PORT=8080
GRAFIO_SERVER__DB_PATH=/data/grafio.db
GRAFIO_INDEXING__MAX_FILE_SIZE_BYTES=2000000
GRAFIO_RETRIEVAL__DEFAULT_MAX_NODES=20
GRAFIO_EMBEDDING__ENABLED=true
```

---

## 12. Deployment

### Option A: Shared Server (Recommended for Teams)

```
Developer Machines                 Shared Server
┌──────────────────┐              ┌────────────────────────┐
│ VS Code / IDE    │              │ Grafio daemon          │
│  └─ Claude Code  │              │  ├─ FastAPI :9742      │
│      └─ MCP ─────┼───HTTP──────►│  ├─ SQLite DB          │
│        bridge    │              │  ├─ File watchers       │
│  (grafio-mcp)    │              │  └─ Git repo clones     │
└──────────────────┘              └────────────────────────┘
```

**Requirements**: Linux server, Python 3.12+, Git, 2GB+ RAM, SSD

**Steps**:
1. Install Grafio on the server (`pip install -e .`)
2. Clone repos to `/opt/repos/`
3. Run `grafio index` for each repo
4. Start daemon as systemd service
5. Set up cron job for `git pull` every 15 minutes
6. Each developer installs `grafio-mcp` and configures MCP

### Option B: Docker

```bash
docker compose up -d
# Expose port 9742, mount repos read-only, persist DB in volume
```

### Option C: Local Development

```bash
pip install -e .
grafio serve             # Start daemon locally
grafio index --repo-id my-project --root /path/to/project
bash setup-mcp.sh        # Configure Claude Code
```

### Monitoring

```bash
curl http://localhost:9742/health              # Health check
curl http://localhost:9742/index/status/<id>    # Per-repo status
journalctl -u grafio -f                        # Logs (systemd)
ls -lh ~/.grafio/graph.db                      # Database size
```

### Security Notes

- The daemon has **no authentication**. Run on a private network or behind a reverse proxy with auth.
- The daemon has **read access** to source code on disk. Do not expose port 9742 publicly.

---

## 13. Supported Languages

### P0 — Launch Priority (Fully Supported)

| Language | Parser | Extracts |
|---|---|---|
| **TypeScript** | `tree-sitter-typescript` | Classes, interfaces, functions, methods, arrow functions, type aliases, enums, decorators, Express/NestJS routes |
| **JavaScript** | `tree-sitter-javascript` | Same as TypeScript (minus type annotations) |
| **Python** | `tree-sitter-python` | Classes, functions, methods, decorators, module variables, Flask/FastAPI routes |
| **Java** | `tree-sitter-java` | Classes, interfaces, enums, methods, fields, annotations, Spring REST endpoints |

### P1 — Supported

| Language | Parser | Extracts |
|---|---|---|
| **Go** | `tree-sitter-go` | Structs, interfaces, functions, methods, type aliases |
| **Rust** | `tree-sitter-rust` | Structs, enums, traits, functions, methods, impl blocks |

### P2 — Planned

C#, PHP, Ruby, Kotlin, C, C++

### Adding a New Language

1. Create a new extractor in `src/grafio/indexer/languages/` inheriting from `LanguageExtractor`
2. Install the corresponding `tree-sitter-<language>` package
3. Add the file extension mapping in `Language.from_extension()`
4. Register the extractor in the Tree-sitter parser

---

## 14. Performance Characteristics

### Indexing Speed

- ~100–500 files/second (depends on language complexity and file size)
- Incremental re-indexing: 50–200ms for a single file change
- File watcher debounce: 500ms

### Query Latency

- LOCAL queries: 5–20ms
- NEIGHBORHOOD queries: 10–50ms
- CROSS_CUTTING queries: 30–150ms
- Impact analysis: 20–100ms (depends on graph density)

### Storage

| Repo Size | DB Size |
|---|---|
| 150 files | ~5 MB |
| 800 files | ~25 MB |
| 5,000 files | ~150 MB |

### Token Efficiency

| Approach | Tokens for Cross-File Flow |
|---|---|
| Grep + Read (5 files) | 15,000–30,000 |
| Grafio context query | 3,000–8,000 |
| Grafio signatures mode | 500–1,500 |

### Concurrency

- SQLite with WAL journaling allows concurrent readers
- Single writer (indexing is serialized per repo)
- aiosqlite provides async I/O for non-blocking queries during indexing

---

*Document generated from source code analysis of Grafio v0.1.1*
