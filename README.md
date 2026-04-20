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

## Supported languages

Python, TypeScript, JavaScript, Java, Go, Rust

## License

MIT
