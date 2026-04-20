# Grafio — Structural Code Intelligence for AI Coding Assistants

> **Note**: This is a **trial version (v0.1.1)**. Features and APIs may evolve based on team feedback.

---

## What is Grafio?

Grafio is a **code intelligence sidecar** — a lightweight daemon that parses your entire codebase, builds a **symbol-level knowledge graph** (classes, methods, functions, interfaces, and all the relationships between them), and exposes it to AI assistants like **Claude Code** via the **Model Context Protocol (MCP)**.

---

## Data & Security

All data stays **100% local**. Grafio does not send your source code, graph data, or queries to any external server or cloud service.

- The knowledge graph is stored in a **local SQLite file** on disk (`~/.grafio/graph.db` or your configured path)
- The daemon runs on your machine or your team's internal server — no third-party services involved
- No telemetry, no analytics, no data leaves your network
- The only optional external call is for **embeddings** (OpenAI) — this is **disabled by default** and must be explicitly turned on

Your code stays yours.

---

## How It Works

### High-Level Architecture

```
Your Codebase (Java, TS, Python, etc.)
          │
          ▼
┌─────────────────────────────────────┐
│         GRAFIO DAEMON (Python)      │
│                                     │
│  1. INDEXER                         │
│     Tree-sitter parses source code  │
│     Extracts symbols + relationships│
│     Stores in SQLite graph DB       │
│                                     │
│  2. RETRIEVER                       │
│     Receives query + code location  │
│     Traverses the graph (BFS)       │
│     Scores & ranks results          │
│     Returns token-budgeted context  │
│                                     │
│  3. HTTP API (FastAPI :9742)        │
│     Serves queries, indexing,       │
│     search, and impact analysis     │
└──────────────┬──────────────────────┘
               │ HTTP
               ▼
┌──────────────────────────────────┐
│  MCP BRIDGE (Node.js, stdio)    │
│  Translates MCP tool calls      │
│  into HTTP requests to daemon   │
└──────────────┬───────────────────┘
               │ MCP (stdio)
               ▼
┌──────────────────────────────────┐
│  CLAUDE CODE / AI ASSISTANT     │
│  Sees 6 Grafio tools via /mcp   │
│  Auto-decides when to use them  │
└──────────────────────────────────┘
```

### What Gets Indexed

Grafio extracts **nodes** (symbols) and **edges** (relationships):

**Nodes** — every symbol in your code:
- Classes, Interfaces, Enums, Structs, Traits
- Functions, Methods
- Routes / API Endpoints (Spring `@GetMapping`, Express `app.get`, FastAPI `@app.route`)
- Constants, Variables, Type Aliases, Decorators

**Edges** — how symbols connect:
- `CALLS` — method A invokes method B
- `IMPORTS` — file A imports from file B
- `EXTENDS` / `IMPLEMENTS` — class inheritance and interface implementation
- `OWNS` — class contains method
- `USES_TYPE` / `RETURNS_TYPE` / `PARAMETER_TYPE` — type references
- `CO_CHANGES` — files that frequently change together (from git history)
- `TESTS` — test file mapped to the source it tests

### Impact Analysis Flow (What Happens When You Check "What Breaks?")

```
You ask: "What breaks if I change validateInventory()?"
                │
                ▼
    ┌───────────────────────┐
    │ 1. Find target node   │  Locate validateInventory in graph
    └───────────┬───────────┘
                ▼
    ┌───────────────────────┐
    │ 2. REVERSE TRAVERSE   │  Follow edges BACKWARDS:
    │    Who CALLS this?    │  who depends on this symbol?
    │    Who IMPORTS this?  │  Go up to 3 hops deep
    │    Who EXTENDS this?  │
    └───────────┬───────────┘
                ▼
    ┌───────────────────────┐
    │ 3. Build impact report│
    │                       │
    │  Production callers:  │
    │  ├ OrderService.create│  (direct caller)
    │  ├ BulkOrderJob.run   │  (2 hops away)
    │  └ RetryHandler.exec  │  (3 hops away)
    │                       │
    │  Test coverage:       │
    │  ├ InventoryTest: 12  │
    │  └ OrderServiceTest: 3│
    └───────────────────────┘
                ▼
    Summary: "Changing validateInventory() could impact
    5 symbols across 4 files up to 3 hops away"
```

---

**Supported Languages**: Java, TypeScript, JavaScript, Python, Go, Rust

---

## Why Should You Use It?

### 1. Cross-service flow tracing

Ask *"how does this endpoint work end to end?"* — get the full call chain from controller to service to repository to external HTTP calls. Without manually opening 10 files.

### 2. Impact analysis before refactoring

Ask *"what breaks if I change this method?"* — get every direct and transitive caller, every dependent, and every test that covers it. Grep only finds text matches; Grafio finds structural dependencies.

### 3. Faster, cheaper AI responses

| Approach | Tokens used for a cross-file question |
|---|---|
| Grep + Read (5–10 files) | 15,000 – 30,000 tokens |
| Grafio context query | 3,000 – 8,000 tokens |
| Grafio (signatures only) | 500 – 1,500 tokens |

Fewer tokens = faster responses, lower cost, less noise.

### 4. Faster onboarding on unfamiliar services

Point Claude at any method and ask *"explain this and everything it touches"*. You get the full picture — what it calls, who calls it, what types it uses, and which tests cover it.

### 5. It's automatic

Once configured, Claude **decides on its own** when to use Grafio vs Grep+Read based on the question. You don't invoke it manually — just ask your questions normally.

---

## How to Set It Up (Step by Step)

### Prerequisites

- Claude Code installed and working
- Node.js v18+ installed
- Access to the Grafio server (or Python 3.12+ if running locally)

### Step 1 — Install the MCP bridge

```bash
npm install -g grafio-mcp
```

### Step 2 — Configure Claude Code

Create or edit `~/.claude/.mcp.json`:

```json
{
  "mcpServers": {
    "grafio": {
      "command": "grafio-mcp",
      "env": {
        "GRAFIO_URL": "http://<GRAFIO_SERVER_URL>:9742"
      }
    }
  }
}
```

Replace `<GRAFIO_SERVER_URL>` with the server address. For local setup, use `127.0.0.1`.

### Step 3 — Restart Claude Code

Close and reopen Claude Code (or your IDE). This loads the MCP config.

### Step 4 — Verify

Type `/mcp` in Claude Code. You should see **grafio** with **6 tools**:

| Tool | What it does |
|---|---|
| `code_graph_context` | Get a method + everything it calls/is called by with code snippets |
| `code_graph_impact` | Find all dependents that break if you change a symbol |
| `code_graph_search` | Find symbols by name or REST endpoint path |
| `code_graph_node` | Get full details of a specific node |
| `code_graph_status` | Check indexing status of a repo |
| `code_graph_update` | Trigger incremental re-index for changed files |

### Step 5 — (Local only) Run the daemon and index

Skip this if a shared server is already running.

```bash
# Install
cd /path/to/grafio
python3 -m venv .venv
.venv/bin/pip install -e .

# Start daemon (runs on port 9742)
.venv/bin/grafio serve

# Index your repo (in another terminal)
.venv/bin/grafio index --repo-id my-project --root /path/to/my-project
```

Indexing typically takes a few seconds for small repos, under a minute for large ones.

---

## How to Use It (Day to Day)

**Just ask questions normally.** Claude auto-uses Grafio when it helps. Here are prompts that leverage it well:

### Understanding code flows

> *"How does createOrder work and what services does it call?"*
>
> *"Trace the full flow from the /api/inventory/reserve endpoint to the database"*
>
> *"What does this method do and who calls it?"*

### Pre-refactor impact checks

> *"What will break if I rename validateInventory()?"*
>
> *"Show me all callers of AuditService.log() across the repo"*
>
> *"What's the impact of changing this interface?"*

### Symbol discovery

> *"Find the class that handles order creation"*
>
> *"Which method serves the /api/users endpoint?"*
>
> *"Find all repository classes in this project"*

### After editing files

> *"Update the code graph for the files I just changed"*

In most cases Grafio detects changes automatically — you don't need to ask.

---

## Quick Reference

| What you want | What to ask Claude |
|---|---|
| Understand a method's full flow | *"How does [method] work and what does it call?"* |
| Check impact before refactoring | *"What breaks if I change [method/class]?"* |
| Find all callers of a method | *"Who calls [method name]?"* |
| Find a symbol by name | *"Find [ClassName] in the project"* |
| Search by API endpoint | *"Which method handles [/api/path]?"* |
| Check Grafio is connected | Type `/mcp` in Claude Code |
| Re-index after big changes | *"Re-index [repo-name]"* |
| Check index health | *"Check grafio status for [repo-name]"* |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `/mcp` doesn't show grafio | Check `~/.claude/.mcp.json` syntax, restart Claude Code |
| "Connection refused" errors | Daemon isn't running — verify with `curl http://<server>:9742/health` |
| Empty results | Repo not indexed — ask Claude: *"Check grafio status for [repo-name]"* |
| Stale results after edits | Ask: *"Update the code graph for [changed file]"* |
| Slow first query after restart | Normal — SQLite loads into cache on first access |

