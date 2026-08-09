#!/usr/bin/env node

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import { spawn } from "node:child_process";
import { GrafioClient } from "./client.js";
import { runFind } from "./find.js";
import { deferToGrepMessage } from "./routing.js";
import { cacheGet, cacheInvalidateRepo, cacheSet, isCacheable } from "./responseCache.js";
import {
  formatContextResponse,
  formatImpactResponse,
  formatNodeResponse,
  formatSearchResponse,
  formatStatusResponse,
} from "./formatters.js";
import { TOOLS } from "./tools.js";

const client = new GrafioClient(
  process.env.GRAFIO_URL || "http://127.0.0.1:9742"
);

const server = new Server(
  { name: "grafio-code-intelligence", version: "1.0.0" },
  { capabilities: { tools: {} } }
);

// Mode flag: GRAFIO_MODE controls which tools are exposed to the model.
//
//   default       — all 8 tools (legacy behavior; what previous users have)
//   narration     — pared-down surface for use with `grafio narrate`. Hides
//                   tools that invite per-question exploration (discover,
//                   read, node, find) because the CLAUDE.md / GRAFIO_MAP.md
//                   already answers most architectural questions for free
//                   on every turn. Keeps:
//                     - code_graph_impact (the one structural answer the
//                       map can't precompute — depends on the question)
//                     - code_graph_search (symbol disambiguation)
//                     - code_graph_status (operational)
//                     - code_graph_update (operational)
//                   Removing the others drops the always-loaded description
//                   budget AND prevents the model from making unnecessary
//                   tool calls — exactly the two cost levers we control.
//
// We resolve this once at startup. Clients (Claude Code) cache the tool
// list per session, so a mid-session env change won't take effect until
// the daemon restarts.
const GRAFIO_MODE = (process.env.GRAFIO_MODE ?? "default").toLowerCase();
const NARRATION_KEEP = new Set([
  "code_graph_impact",
  "code_graph_search",
  "code_graph_status",
  "code_graph_update",
]);
const EXPOSED_TOOLS =
  GRAFIO_MODE === "narration"
    ? TOOLS.filter((t) => NARRATION_KEEP.has(t.name))
    : TOOLS;

if (GRAFIO_MODE === "narration") {
  console.error(
    `[grafio-mcp] GRAFIO_MODE=narration — exposing ${EXPOSED_TOOLS.length}/${TOOLS.length} ` +
      `tools (${[...NARRATION_KEEP].join(", ")}). ` +
      `Make sure GRAFIO_MAP.md is referenced from your CLAUDE.md.`
  );
}

// List tools handler
server.setRequestHandler(ListToolsRequestSchema, async () => ({
  tools: EXPOSED_TOOLS,
}));

// Wrap a successful text result: cache it (when cacheable) and return the MCP
// response shape. Keeping this in one place ensures every tool benefits from
// the cache without touching its case body.
function cacheAndRespond(name: string, args: Record<string, unknown>, text: string) {
  if (isCacheable(name)) cacheSet(name, args, text);
  return { content: [{ type: "text" as const, text }] };
}

// Call tool handler
server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name, arguments: args } = request.params;

  if (!args) {
    return {
      content: [{ type: "text", text: "Error: No arguments provided" }],
      isError: true,
    };
  }

  // Cache fast-path. Same (tool, args) within the 5-minute TTL returns the
  // exact same bytes — which also lets Anthropic's prompt cache hit on the
  // next turn. Two caches stack here. cacheGet also performs an async
  // freshness check against the daemon (1-sec mini-cached) so file edits
  // picked up by the watcher transparently invalidate stale entries.
  if (isCacheable(name)) {
    const cached = await cacheGet(client, name, args);
    if (cached !== undefined) {
      return { content: [{ type: "text", text: cached }] };
    }
  }

  try {
    switch (name) {
      case "code_graph_find": {
        const text = await runFind(client, {
          repoId: args.repoId as string,
          query: args.query as string,
          filePath: args.filePath as string | undefined,
          line: args.line as number | undefined,
          maxNodes: args.maxNodes as number | undefined,
        });
        return cacheAndRespond(name, args, text);
      }

      case "code_graph_discover":
      case "code_graph_context": {
        const bodyPreview =
          (args.bodyPreview as "none" | "tight" | undefined) ?? "none";
        // "tight" mode: fetch in code mode with tight budget; formatter will prune to short bodies only.
        const detail: "signatures" | "code" = bodyPreview === "tight" ? "code" : "signatures";
        // Lowered defaults (was 2000 / 1500). With sibling enrichment off,
        // gutter stripped, and the duplicate summary block removed, the
        // assembler produces ~3-4x more compact bundles — so the budget can
        // shrink without losing answers. Callers can still override.
        const budget =
          (args.maxTokenBudget as number | undefined) ??
          (bodyPreview === "tight" ? 800 : 500);
        const result = await client.contextQuery({
          repo_id: args.repoId as string,
          file_path: args.filePath as string,
          cursor_line: args.line as number,
          query: args.query as string,
          options: {
            max_nodes: (args.maxNodes as number | undefined) ?? 4,
            max_token_budget: budget,
            detail,
          },
        });
        return cacheAndRespond(name, args, formatContextResponse(result, detail, bodyPreview));
      }

      case "code_graph_read": {
        const detail: "code" = "code";
        const budget = (args.maxTokenBudget as number | undefined) ?? 4000;
        const result = await client.contextQuery({
          repo_id: args.repoId as string,
          file_path: args.filePath as string,
          cursor_line: args.line as number,
          query: args.query as string,
          options: {
            max_nodes: (args.maxNodes as number | undefined) ?? 12,
            max_token_budget: budget,
            detail,
          },
        });
        return cacheAndRespond(name, args, formatContextResponse(result, detail));
      }

      case "code_graph_impact": {
        const result = await client.impactAnalysis({
          repo_id: args.repoId as string,
          file_path: args.filePath as string | undefined,
          line: args.line as number | undefined,
          symbol: args.symbol as string | undefined,
          depth: (args.depth as number | undefined) ?? 2,
        });
        return cacheAndRespond(name, args, formatImpactResponse(result));
      }

      case "code_graph_search": {
        // Literal gate: symbol search can't find string/log/config literals.
        const defer = deferToGrepMessage(args.query as string);
        if (defer) return cacheAndRespond(name, args, defer);
        const result = await client.graphSearch({
          repo_id: args.repoId as string,
          query: args.query as string,
          kinds: args.kinds as string[] | undefined,
          limit: args.limit as number | undefined,
        });
        return cacheAndRespond(name, args, formatSearchResponse(result));
      }

      case "code_graph_node": {
        const result = await client.graphNodeDetail(args.nodeId as number);
        return cacheAndRespond(name, args, formatNodeResponse(result));
      }

      case "code_graph_status": {
        // Status is in NEVER_CACHE — short-circuits cacheAndRespond's set call.
        try {
          const status = await client.indexStatus(args.repoId as string);
          // If repo is registered but empty/idle and rootPath provided, start indexing
          if (
            args.rootPath &&
            status.stats.node_count === 0 &&
            status.status === "idle"
          ) {
            await client.indexStart({
              repo_id: args.repoId as string,
              root_path: args.rootPath as string,
            });
            // A fresh index makes any prior cached results stale.
            cacheInvalidateRepo(args.repoId as string);
            return cacheAndRespond(
              name,
              args,
              "Repository was empty. Indexing started. Check status again shortly."
            );
          }
          return cacheAndRespond(name, args, formatStatusResponse(status));
        } catch {
          // Repo not registered at all, trigger indexing
          if (args.rootPath) {
            await client.indexStart({
              repo_id: args.repoId as string,
              root_path: args.rootPath as string,
            });
            cacheInvalidateRepo(args.repoId as string);
            return cacheAndRespond(
              name,
              args,
              "Indexing started for repository. Check status again shortly."
            );
          }
          return cacheAndRespond(
            name,
            args,
            "Repository not indexed. Provide rootPath to start indexing."
          );
        }
      }

      case "code_graph_update": {
        const result = await client.indexUpdate({
          repo_id: args.repoId as string,
          changed_files: args.changedFiles as string[],
        });
        // Files changed → drop every cached response for this repo so the
        // next read sees fresh data.
        cacheInvalidateRepo(args.repoId as string);
        return cacheAndRespond(
          name,
          args,
          `Updated ${result.files_processed} file(s): ` +
            `${result.nodes_created} nodes, ${result.edges_created} edges re-indexed.`
        );
      }

      default:
        return {
          content: [{ type: "text", text: `Unknown tool: ${name}` }],
          isError: true,
        };
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    return {
      content: [{ type: "text", text: `Error: ${message}` }],
      isError: true,
    };
  }
});

async function ensureDaemonRunning(): Promise<void> {
  try {
    await client.health();
  } catch {
    // Daemon not running, try to start it
    const daemonPath = process.env.GRAFIO_DAEMON || "grafio";
    try {
      const child = spawn(daemonPath, ["serve"], {
        detached: true,
        stdio: "ignore",
      });
      child.unref();

      // Wait for daemon to be ready (up to 30s)
      for (let i = 0; i < 30; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        try {
          await client.health();
          return;
        } catch {
          // Not ready yet
        }
      }
      console.error("grafio daemon started but not responding after 30s");
    } catch {
      console.error(
        "Could not start grafio daemon. Ensure it is installed and on your PATH, " +
          "or set GRAFIO_DAEMON to the path of the executable."
      );
    }
  }
}

async function main(): Promise<void> {
  await ensureDaemonRunning();
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch(console.error);
