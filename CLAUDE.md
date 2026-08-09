# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Grafio is a structural code knowledge graph for AI coding assistants. It parses a codebase into a symbol-level graph (nodes = functions/classes/routes/etc., edges = CALLS/IMPORTS/HANDLES/etc.) stored in SQLite, and exposes that graph over HTTP. A separate MCP bridge surfaces it to Claude Code so the assistant can answer "who calls this", "what breaks if I change this", and cross-service flow questions without reading every file.

There are **two codebases** in this repo:
- **`src/grafio/`** — the Python daemon (the engine: indexer, graph store, retriever, FastAPI server). Package name `grafio-mcp`, CLI entrypoint `grafio`.
- **`mcp-server/`** — a TypeScript MCP server that is a thin HTTP client of the daemon. It exposes tools to Claude Code and forwards calls to the daemon at `GRAFIO_URL` (default `http://127.0.0.1:9742`).

The MCP server holds no graph state — all intelligence lives in the Python daemon.

## Commands

### Python daemon (run from repo root)
```bash
pip install -e ".[dev]"               # install with dev deps (pytest, ruff, mypy)

grafio serve                          # start daemon on :9742, watches indexed repos & auto-reindexes
grafio serve --no-watch               # daemon without the file watcher
grafio index --repo-id X --root /path # full index of a repo (first time)
grafio enrich --repo-id X --root /path# run git + LSP enrichment after indexing
grafio narrate --repo-id X            # generate GRAFIO_MAP.md architectural summary
grafio stats --repo-id X              # node/edge counts and breakdowns

pytest                                # full test suite (asyncio_mode=auto)
pytest tests/unit/test_scorer.py      # single test file
pytest tests/unit/test_scorer.py::test_name   # single test
pytest -k traversal                   # tests matching a keyword
pytest tests/unit tests/integration   # by directory

python tests/evaluation/run_eval.py   # retrieval quality (recall/tier/anchor)
python tests/evaluation/cost_bench.py # Grafio-vs-native token COST per task type
ANTHROPIC_API_KEY=… python tests/evaluation/live_ab.py  # live A/B (real billed tokens)

ruff check src tests                  # lint (line-length 100, py312 target)
ruff format src tests                 # format
mypy src                              # type-check (strict mode)
```

### MCP server (run from `mcp-server/`)
```bash
npm install
npm run build      # tsc → dist/
npm run dev        # tsx src/index.ts (no build step)
npm start          # node dist/index.js
```
There is no TS test/lint setup; `tsc` (via `npm run build`) is the only check.

## Architecture

### Data flow, end to end
```
files → walker → TreeSitterParser (per-language extractor) → nodes + edges
      → orchestrator.Indexer → SQLite (db/) → [git + LSP enrichment]
                                            ↓
Claude Code → mcp-server (TS) → HTTP → FastAPI routes → Retriever → context bundle
```

### Indexing (`src/grafio/indexer/`)
- `orchestrator.Indexer` is the top-level driver: `index_repo` (full), `index_files` (incremental, used by the watcher), `enrich_repo`.
- Parsing is **tree-sitter based**. `treesitter.TreeSitterParser` maps a `Language` enum to a tree-sitter grammar and a `LanguageExtractor` subclass. Extractors live in `languages/` (`python_lang.py`, `typescript.py`, `go.py`, `java.py`, `rust_lang.py`). JS reuses the TS extractor. **`.ts` and `.tsx` need separate parsers** — parsing `.tsx` with the plain TS grammar silently drops React components.
- Edges are extracted intra-file first; cross-file references go to the `unresolved_references` table and are resolved in `_resolve_edges` by (1) exact FQ-name match, (2) simple-name match at downgraded confidence, (3) phantom `external` nodes for third-party imports.
- `LanguageExtractor.should_extract_call` + the large `BUILTIN_RECEIVERS`/`BUILTIN_METHODS` sets in `languages/base.py` filter out noise (stdlib calls, `.map()`, `console.log`, etc.) so CALLS edges point at user code. When a language over- or under-reports calls, this is usually the place to look.
- **Enrichment is a separate, optional phase** (`enrich_repo`): `git_enricher.py` adds modification recency/authorship and CO_CHANGES/TESTS edges from git history; `lsp_bridge.py` resolves remaining references and call hierarchy via language servers. Both are wrapped in try/except — failures degrade gracefully, they don't fail the index.

### Graph store (`src/grafio/db/`)
- Plain SQLite via `aiosqlite`, WAL mode. Schema in `schema.py` (`nodes`, `edges`, `repositories`, `unresolved_references`, `index_state`, `embeddings`, `feedback`). No ORM — raw SQL through `Database` (`db/connection.py`).
- DB lives at `~/.grafio/graph.db` by default. Everything is scoped by `repo_id`.
- Node/edge taxonomy is defined as `StrEnum`s in `models.py` (`NodeKind`, `EdgeKind`, `Confidence`, `EdgeSource`, `Language`, `QueryTier`). These string values are the contract between extractors, the DB, the retriever, and the formatters — changing one ripples across all four.

### Is Grafio worth the tokens? (`tests/evaluation/`)
The product's value claim — "fewer tokens than the model just using Grep/Read" — is **measured**, not asserted. `cost_bench.py` prices each task type (`cost_tasks.json`) as an agent loop under Anthropic's cached-prefix billing model (`token_model.py`) for both arms and prints per-type deltas; `live_ab.py` validates the proxy against real billed usage. The finding that shapes positioning: Grafio is clearly +EV for **transitive impact** and **cross-file flow**, roughly neutral on single-file explanation, and -EV for **string/log/config** lookups (it doesn't index literals) — which is why the tool descriptions route those to Grep/Read. `run_eval.py` is separate and measures retrieval *quality* (recall), not cost.

### Retrieval (`src/grafio/retriever/`)
The query pipeline in `retriever.Retriever.query`:
1. `anchoring.find_anchor_node` — locate the node at a file:line.
2. `classifier.classify_query` — pick a `QueryTier` (LOCAL / NEIGHBORHOOD / CROSS_CUTTING) which sets BFS depth and candidate caps.
3. `graph_traversal.traverse` / `traverse_reverse` — BFS over edges (forward for context, reverse for impact/callers).
4. `scorer.score_candidates` — rank by weighted blend (graph distance, embedding sim, git recency/cochange, node-kind boost; weights in `config.ScoringWeights`).
5. `context_assembler.assemble_context` — build a token-budgeted bundle (signatures vs. code snippets, summary, relationship paths).

`impact_analysis` is reverse traversal plus a route-enrichment step that surfaces HTTP `route` nodes (via `HANDLES` edges) affected by a change. Each impacted node carries the **confidence** of the weakest edge on its path: `low` means the edge came from simple-name matching in `_resolve_edges` (a guess), and the TS formatter renders those in a separate "name-match — verify with Grep" group so the model doesn't trust false positives. `traverse_reverse` caps total callers (`max_candidates`) and won't expand through high-fan-in hubs (`REVERSE_FANIN_LIMIT`); when it truncates, the response's `truncated` count is surfaced so the caller knows the list is partial.

### Server (`src/grafio/server/`)
FastAPI app factory in `app.py`. Routes under `routes/` (`index`, `context`, `graph`, `feedback`, `health`). Shared state (db, indexer, retriever, request cache) hangs off `app.state`. On startup `_load_root_paths` repopulates repo roots from the DB so code snippets work after a daemon restart. Request/response shapes are Pydantic models in `server/schemas.py`.

### MCP bridge (`mcp-server/src/`)
- `index.ts` — MCP server: registers tools, dispatches each to a daemon HTTP call, formats the result.
- `client.ts` — typed HTTP client of the daemon. `tools.ts` — tool definitions (the descriptions carry a decision table so Claude picks the cheapest correct tool). `formatters.ts` — turn JSON responses into compact text. `find.ts` — the `code_graph_find` orchestrator that internally routes to search/discover/impact. `intent.ts` — shared query-intent keyword lists used by both `find.ts` (routing) and `responseCache.ts` (cache-key bucketing). `routing.ts` — the dynamic gates: a pre-call **literal gate** (string/log/config queries → bounce to Grep without a daemon call) and a post-call **thin gate** (no callers/callees found → redirect to a targeted Read instead of an empty bundle). The gates' token effect is measured by the `+gate` arm in `cost_bench.py`. `responseCache.ts` — 5-minute TTL cache keyed on (tool, args) with a freshness check against the daemon.
- **`GRAFIO_MODE`** env var controls the exposed tool surface: `default` exposes all tools; `narration` exposes only 4 (`impact`, `search`, `status`, `update`) on the assumption that a pre-generated `GRAFIO_MAP.md` (from `grafio narrate`) answers most architectural questions for free in the system prompt. See the README "Narration mode" section for the rationale (per-turn MCP calls carry a cache-creation premium).
- `index.ts` auto-spawns `grafio serve` if the daemon isn't reachable.

## Conventions
- Python: 3.12+, strict mypy, ruff with `E,F,I,N,W,UP,B,SIM,TCH`. Heavy use of `from __future__ import annotations` + `TYPE_CHECKING` imports — keep runtime imports out of the type-only block. Async throughout (the daemon, DB, indexer are all `async`).
- The enum string values in `models.py` and the SQL column names in `schema.py` are a cross-cutting contract; touching either usually means updating extractors, retriever, schemas, and TS formatters together.
- Tests: `pytest-asyncio` in auto mode (no `@pytest.mark.asyncio` needed). Fixtures in `tests/conftest.py` give a fresh temp-file DB per test. Language extractor behavior is covered by `tests/unit/test_*_extractor.py` against fixtures in `tests/fixtures/`.

## Stray files to ignore / not commit
The working tree contains scratch files at `mcp-server/_smoke.mjs`, `_smoke2.mjs`, `_fmt_smoke.mjs` — ad-hoc smoke scripts, not part of the build.
