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

// List tools handler
server.setRequestHandler(ListToolsRequestSchema, async () => ({
  tools: TOOLS,
}));

// Call tool handler
server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name, arguments: args } = request.params;

  if (!args) {
    return {
      content: [{ type: "text", text: "Error: No arguments provided" }],
      isError: true,
    };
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
        return { content: [{ type: "text", text }] };
      }

      case "code_graph_discover":
      case "code_graph_context": {
        const bodyPreview =
          (args.bodyPreview as "none" | "tight" | undefined) ?? "none";
        // "tight" mode: fetch in code mode with tight budget; formatter will prune to short bodies only.
        const detail: "signatures" | "code" = bodyPreview === "tight" ? "code" : "signatures";
        const budget =
          (args.maxTokenBudget as number | undefined) ??
          (bodyPreview === "tight" ? 2000 : 1500);
        const result = await client.contextQuery({
          repo_id: args.repoId as string,
          file_path: args.filePath as string,
          cursor_line: args.line as number,
          query: args.query as string,
          options: {
            max_nodes: (args.maxNodes as number | undefined) ?? 8,
            max_token_budget: budget,
            detail,
          },
        });
        return {
          content: [{ type: "text", text: formatContextResponse(result, detail, bodyPreview) }],
        };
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
        return {
          content: [{ type: "text", text: formatContextResponse(result, detail) }],
        };
      }

      case "code_graph_impact": {
        const result = await client.impactAnalysis({
          repo_id: args.repoId as string,
          file_path: args.filePath as string | undefined,
          line: args.line as number | undefined,
          symbol: args.symbol as string | undefined,
          depth: (args.depth as number | undefined) ?? 1,
        });
        return {
          content: [{ type: "text", text: formatImpactResponse(result) }],
        };
      }

      case "code_graph_search": {
        const result = await client.graphSearch({
          repo_id: args.repoId as string,
          query: args.query as string,
          kinds: args.kinds as string[] | undefined,
          limit: args.limit as number | undefined,
        });
        return {
          content: [{ type: "text", text: formatSearchResponse(result, args.repoId as string) }],
        };
      }

      case "code_graph_node": {
        const result = await client.graphNodeDetail(args.nodeId as number);
        return {
          content: [{ type: "text", text: formatNodeResponse(result) }],
        };
      }

      case "code_graph_status": {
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
            return {
              content: [
                {
                  type: "text",
                  text: "Repository was empty. Indexing started. Check status again shortly.",
                },
              ],
            };
          }
          return {
            content: [{ type: "text", text: formatStatusResponse(status) }],
          };
        } catch {
          // Repo not registered at all, trigger indexing
          if (args.rootPath) {
            await client.indexStart({
              repo_id: args.repoId as string,
              root_path: args.rootPath as string,
            });
            return {
              content: [
                {
                  type: "text",
                  text: "Indexing started for repository. Check status again shortly.",
                },
              ],
            };
          }
          return {
            content: [
              {
                type: "text",
                text: "Repository not indexed. Provide rootPath to start indexing.",
              },
            ],
          };
        }
      }

      case "code_graph_update": {
        const result = await client.indexUpdate({
          repo_id: args.repoId as string,
          changed_files: args.changedFiles as string[],
        });
        return {
          content: [
            {
              type: "text",
              text:
                `Updated ${result.files_processed} file(s): ` +
                `${result.nodes_created} nodes, ${result.edges_created} edges re-indexed.`,
            },
          ],
        };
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
