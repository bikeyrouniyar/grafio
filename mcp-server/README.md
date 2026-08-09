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

## Maximizing token efficiency

The single biggest cost lever is which model you run Claude Code on. Grafio's tool calls are the same regardless of model, but the model's output tokens (its reasoning, tool-call planning, and synthesis) dominate the bill.

| Model | Input | Output | Cache-read |
|---|---|---|---|
| Opus 4.7 | $15 / M | $75 / M | $1.50 / M |
| Sonnet 4.6 | $3 / M | $15 / M | $0.30 / M |
| Haiku 4.5 | $1 / M | $5 / M | $0.10 / M |

For agentic loops driven by Grafio — tool selection, reading tool results, planning the next step — **Sonnet 4.6 is plenty.** It's roughly 5× cheaper per output token than Opus and produces near-identical results on code-exploration tasks (search, discover, impact, trace).

Recommended pattern in Claude Code:

```
/model sonnet
```

Drive your day on Sonnet. Switch to `/model opus` for the rare task where you specifically need Opus's deeper reasoning (novel synthesis, subtle judgment calls, very long-context summarization). Switch back when done.

This is a zero-friction change: no new API key, no Grafio config, no auth setup. You're already authenticated to Claude Code; switching models uses the same connection.

Token-efficiency layers, in order of impact:
1. **Use Sonnet by default** (5× cheaper, same answers on Grafio-shaped tasks)
2. **Enable Tool Search Tool / `defer_loading`** — see below. Drops Grafio's per-turn system-prompt overhead from ~3,000 tokens to a few hundred, with no quality loss.
3. **Let Grafio cache repeats** — the MCP server caches identical tool calls within a 5-minute window, so re-asking the same question costs zero daemon work and hits Anthropic's prompt cache too.
4. **Prefer `code_graph_find` over individual sub-tools** — one orchestrated call replaces 3-5 manual calls.
5. **Don't reflex-Read whole files after a Grafio call** — every Grafio response includes pre-filled `Read(file_path, offset, limit)` calls; use those line ranges only.

### Defer loading (Anthropic advanced tool use)

Grafio ships 8 tool definitions (~3k tokens of descriptions). Without deferral, that overhead is paid on every model turn — even turns where Grafio isn't called. Anthropic's `defer_loading` (Nov 2025) keeps deferred tool schemas out of the system prompt; the model fetches them via `tool_search_tool` only when needed. Internal Anthropic evals showed Opus 4.5 jump from 79.5% → 88.1% accuracy with this enabled, alongside the ~85% token-overhead drop.

Grafio's tools are tagged with `_meta.anthropic.defer_loading`:
- **Always loaded:** `code_graph_find` (entry point), `code_graph_impact` (the "call BEFORE editing" gate must be discoverable without a search hop)
- **Deferred:** `code_graph_discover`, `code_graph_read`, `code_graph_search`, `code_graph_node`, `code_graph_status`, `code_graph_update`

To activate in Claude Code, set:

```sh
ENABLE_TOOL_SEARCH=true
```

in your environment, or add to Claude Code's settings. Clients that ignore `_meta` simply load all tools — no breakage.

### Tool use examples

Each tool also carries `_meta.anthropic.input_examples` — 2-3 canonical call patterns. Anthropic reports tool-selection accuracy improving from 72% → 90% on complex parameter handling. Forwarded automatically by Claude Code.

## Supported languages

Python, TypeScript, JavaScript, Java, Go, Rust

## License

MIT
