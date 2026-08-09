# Grafio

Structural code knowledge graph for AI coding assistants.

Grafio indexes your codebase into a symbol-level graph and exposes it via MCP (Model Context Protocol) so AI assistants like Claude can understand cross-service flows, find callers, and analyze impact — without reading every file.

## Install

```bash
pip install grafio-mcp          # the daemon (Python 3.12+)
npm install -g grafio-mcp       # the MCP bridge for Claude Code
```

## Quick start

```bash
# Start the daemon
grafio serve

# Index a repo (first time only — watcher picks up changes after)
grafio index --repo-id my-project --root /path/to/my-project
```

## Configure Claude Code

Use the CLI (recommended — handles PATH correctly across platforms):

```bash
claude mcp add grafio node "$(npm root -g)/grafio-mcp/dist/index.js" \
  --env GRAFIO_URL=http://127.0.0.1:9742 \
  --scope user
```

Scopes:
- `--scope user` — available in every workspace on this machine
- `--scope project` — writes `.mcp.json` in the current workspace root

Reload the Claude Code window. Run `/mcp` to verify `grafio` is connected.

## What it does

- **`code_graph_find`** — one-shot hybrid orchestrator. Picks search / discover / impact internally based on your question. Use this for most code questions.
- **`code_graph_search`** — locate symbols by name, class, or REST endpoint
- **`code_graph_discover`** — call graph around an anchor (signatures + line ranges, or tight-body mode for constants)
- **`code_graph_impact`** — transitive callers grouped prod vs tests, before renames or signature changes
- **`code_graph_read`** — fallback bundled read when exploring totally unfamiliar code
- **`code_graph_update`** — manual reindex (rarely needed; the watcher auto-reindexes on save)

Claude automatically picks the cheapest correct tool via a decision table baked into each tool description.

## Cost profile (measured)

Whether Grafio saves tokens depends on the *kind* of question. `tests/evaluation/cost_bench.py` prices each task type as an agent loop under Anthropic's cached-prefix billing (Grafio MCP vs the model using native Grep/Read). On the bundled `python-sample` fixture, Opus 4.8:

| Question type | Winner | Why |
|---|---|---|
| Transitive impact ("what breaks if I change X") | **Grafio**, by a wide margin | one graph query replaces a chain of greps + reads the model can't reliably follow |
| Cross-file flow ("trace creation from route to repo") | **Grafio** | one call vs read-per-layer |
| Symbol lookup ("where is X") | **Grafio** (modest) | a ranked 5-line result beats a broad ripgrep dump |
| Single-file explanation ("what does X do") | ~tie | one targeted Read is about as cheap as the bundle |
| Strings / logs / config ("where is this message") | **native Grep** | Grafio doesn't index literals — the call is wasted, then you Grep anyway |

Run it yourself: `python tests/evaluation/cost_bench.py`. Validate the proxy against real billed tokens with `ANTHROPIC_API_KEY=… python tests/evaluation/live_ab.py`.

Takeaway: Grafio is +EV for **structural, multi-hop** questions and a wash-to-negative for **single-file and literal** lookups — which is why the tool descriptions route the latter to Grep/Read rather than the graph.

### Dynamic routing (the server decides, per call)

Beyond static descriptions, the MCP server applies two runtime **gates** so it can decline when it's the wrong tool (`mcp-server/src/routing.ts`):

- **Literal gate (pre-call):** a string/log/config/env query with no code identifier is bounced straight to Grep — no daemon round-trip, no junk symbol matches. In the benchmark this cuts the literal-lookup penalty by ~60%.
- **Thin gate (post-call):** if a structural query turns up no callers/callees, the server returns a one-line "Read `file:range` directly" instead of an empty bundle — only Grafio can know its own result is thin.

The `+gate` column in `cost_bench.py` measures these against the un-gated arm.

## Narration mode (recommended for cost-sensitive workflows)

Per-turn MCP tool calls each carry Anthropic's cache-creation premium (1.25× input price), and structured tool results can nudge the model into *more* output than a single Read. For sessions dominated by single-file or literal lookups (see the cost table above), this can make Grafio cost *more* than raw Grep+Read, especially on Opus.

Narration mode addresses this by moving structural knowledge **out of per-turn tool calls** and **into the session system prompt**, where it's written once at session start (one cache_creation) and read free on every subsequent turn.

### Setup

```bash
# 1. After indexing, generate an architectural map
grafio narrate --repo-id my-project

# Writes <repo-root>/GRAFIO_MAP.md — ~2-5K tokens of routes, layers,
# key types, permissions.

# 2. Tell Claude Code to load it. Add this line to your project's CLAUDE.md
#    (or create one):
echo "@GRAFIO_MAP.md" >> CLAUDE.md

# 3. Switch the MCP bridge to narration mode
claude mcp remove grafio
claude mcp add grafio node "$(npm root -g)/grafio-mcp/dist/index.js" \
  --env GRAFIO_URL=http://127.0.0.1:9742 \
  --env GRAFIO_MODE=narration \
  --scope project

# 4. Reload the Claude Code window.
```

In narration mode, only 4 tools are exposed: `code_graph_impact` (the one structural answer that can't be pre-baked), `code_graph_search` (symbol disambiguation), `code_graph_status`, `code_graph_update`. The map answers everything else without a tool call.

Re-run `grafio narrate` whenever the repo's structure changes meaningfully (new routes, big refactor). Re-running is cheap and idempotent.

## Supported languages

Python, TypeScript, JavaScript, Java, Go, Rust

## License

MIT
