import type { Tool } from "@modelcontextprotocol/sdk/types.js";

export const TOOLS: Tool[] = [
  {
    name: "code_graph_find",
    description:
      "USE THIS FIRST for most code questions. One-shot hybrid orchestrator — picks search/discover/impact " +
      "internally based on your question and returns a bundled result. ~1 call instead of 3-4.\n\n" +
      "DECISION (automatic — you don't pick the sub-path):\n" +
      "  - 'rename X' / 'impact of changing X' → runs search + impact\n" +
      "  - 'what does X call' / 'flow of X' / 'how does X work' → runs search + discover(tight)\n" +
      "  - filePath + line given → skips search, runs discover(tight) directly\n\n" +
      "WHEN TO USE: any question about what exists, what calls what, what breaks, or how something flows.\n" +
      "WHEN NOT TO USE:\n" +
      "  - Looking for a string/log/config → Grep (Grafio doesn't index strings)\n" +
      "  - You already have a file path AND want the raw body → Read with offset+limit\n" +
      "  - You need to list files/dirs → Glob/LS\n\n" +
      "This tool is strictly more efficient than calling search + discover separately. " +
      "Prefer this over individual Grafio tools unless you have a specific reason.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: {
          type: "string",
          description: "Repository identifier (workspace folder name).",
        },
        query: {
          type: "string",
          description:
            "Natural-language question. Examples: 'how does order creation flow', " +
            "'rename UserService.createUser', 'what calls get_user_by_id', 'velocity KPI thresholds'.",
        },
        filePath: {
          type: "string",
          description:
            "Optional. If provided with line, skips the search step and anchors directly.",
        },
        line: {
          type: "number",
          description: "Optional. Line number anchor when filePath is provided.",
        },
        maxNodes: {
          type: "number",
          description: "Max related nodes in the structural result (default 8).",
        },
      },
      required: ["repoId", "query"],
    },
  },
  {
    name: "code_graph_discover",
    description:
      "DECISION TABLE — consult BEFORE every file access:\n" +
      "  Want STRUCTURE (what calls/called by) → code_graph_discover (THIS TOOL)\n" +
      "  Want a STRING/log/config/literal → Grep\n" +
      "  Want a CODE BODY you'll read line-by-line → Read\n" +
      "  Don't know where a symbol lives → code_graph_search first\n\n" +
      "Returns call graph: signatures + line ranges + typed relationships. NO bodies by default (~150-400 tokens). " +
      "Use whenever the question is 'what does X call / what calls X / how does X flow'. " +
      "After this returns line ranges, use Read with offset+limit on ONLY the ranges you need — not the whole file.\n\n" +
      "TIP: pass bodyPreview='tight' when the question involves specific constants, thresholds, or magic numbers. " +
      "Short-body nodes (≤15 lines) get inlined so you don't need a follow-up Read for small functions.\n\n" +
      "REQUIRES filePath + line. If you don't have one, use code_graph_search first. " +
      "DO NOT call code_graph_read after this — targeted Read is ~70% cheaper.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: {
          type: "string",
          description: "Repository identifier. Use the workspace folder name if unsure.",
        },
        filePath: {
          type: "string",
          description: "Relative path to the file (e.g., 'src/services/OrderService.ts')",
        },
        line: {
          type: "number",
          description: "Line number to anchor the query on (1-based)",
        },
        query: {
          type: "string",
          description: "Natural language question (e.g., 'what does order creation touch?')",
        },
        maxNodes: {
          type: "number",
          description: "Max context nodes to return (default 8).",
        },
        bodyPreview: {
          type: "string",
          enum: ["none", "tight"],
          description:
            "Per-node body handling. 'none' (default): signatures + line ranges only. " +
            "'tight': also inlines bodies for short nodes (≤15 lines) — catches constants, thresholds, " +
            "magic numbers in the same call so you don't need a follow-up Read. " +
            "Use 'tight' when the question involves specific values (e.g., 'what threshold triggers X', " +
            "'what's the cap on Y'). Cost: ~150 extra tokens; often saves ~500+ tokens on follow-up Reads.",
        },
      },
      required: ["repoId", "filePath", "line", "query"],
    },
  },
  {
    name: "code_graph_read",
    description:
      "EXPENSIVE fallback (~2000-4000 tokens). Anchor + related symbols WITH bodies in one response.\n\n" +
      "PREFER: code_graph_discover (line ranges) + Read (offset+limit) — ~70% cheaper and more precise. " +
      "Only use this tool when exploring TOTALLY UNFAMILIAR code where you can't predict which 5+ bodies you'll need. " +
      "If you can name the symbols you want, discover + Read is the right path.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: { type: "string", description: "Repository identifier." },
        filePath: { type: "string", description: "Relative path to the file." },
        line: { type: "number", description: "Line number to anchor on (1-based)." },
        query: { type: "string", description: "Natural language question." },
        maxNodes: {
          type: "number",
          description: "Max context nodes (default 12).",
        },
        maxTokenBudget: {
          type: "number",
          description: "Max tokens (default 4000). Raise to 8000 for full cross-service flows.",
        },
      },
      required: ["repoId", "filePath", "line", "query"],
    },
  },
  {
    name: "code_graph_impact",
    description:
      "VERIFICATION GATE — call BEFORE editing (not after). Returns all transitive callers, prod vs tests (~100-300 tokens).\n\n" +
      "REQUIRED BEFORE (not optional):\n" +
      "  - Renaming a function/method/class/prop/component\n" +
      "  - Changing a signature (params, return type, nullability)\n" +
      "  - Removing or deprecating a symbol\n" +
      "  - Adding a required parameter\n" +
      "  - Changing a React prop shape or a route request/response\n" +
      "  - Introducing a name that might collide with existing exports\n\n" +
      "Grep misses polymorphic dispatch, interface implementations, dynamic imports, and transitive callers. " +
      "This tool doesn't. 200 tokens of evidence beats a wrong fix + retry cycle.\n\n" +
      "SKIP WHEN: reading unchanged code (Read), finding a literal string (Grep), or adding isolated new code with no callers.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: {
          type: "string",
          description: "Repository identifier",
        },
        filePath: {
          type: "string",
          description: "File containing the symbol",
        },
        line: {
          type: "number",
          description: "Line number of the symbol",
        },
        symbol: {
          type: "string",
          description: "Symbol name (optional, used for search if file/line not given)",
        },
        depth: {
          type: "number",
          description:
            "Max traversal depth. DEFAULT: 1 (direct callers only, cheapest). " +
            "Use 2 for transitive dependents, 3 only for full blast-radius analysis of shared utilities.",
        },
      },
      required: ["repoId"],
    },
  },
  {
    name: "code_graph_search",
    description:
      "DECISION TABLE — consult BEFORE every file access, not once per session:\n" +
      "  Want STRUCTURE (what calls/called by) → code_graph_discover\n" +
      "  Want a STRING/log/config/literal → Grep\n" +
      "  Want a CODE BODY you'll actually read line-by-line → Read\n" +
      "  Don't know where a symbol lives → code_graph_search (this tool)\n\n" +
      "Find a symbol by name. Returns name + file + line + signature (~50-150 tokens). " +
      "After this returns a file+line, STOP and reconsult the table — do NOT reflexively Read. " +
      "The search result is an anchor for code_graph_discover 80% of the time.\n\n" +
      "DO NOT USE WHEN:\n" +
      "  - Looking for a string literal, log message, config key → Grep\n" +
      "  - Listing files/folders → LS/Glob\n" +
      "  - You already know the file path AND want the body → Read",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: {
          type: "string",
          description: "Repository identifier",
        },
        query: {
          type: "string",
          description:
            "Symbol name, class name, or endpoint path (e.g., 'AuditController', '/api/audit/query')",
        },
        kinds: {
          type: "array",
          items: { type: "string" },
          description: "Filter by node kinds: 'function', 'class', 'method', 'interface', etc.",
        },
        limit: {
          type: "number",
          description: "Max results (default 20)",
        },
      },
      required: ["repoId", "query"],
    },
  },
  {
    name: "code_graph_node",
    description:
      "Get full details for a specific node including code, incoming/outgoing edges. " +
      "Use this to drill into a node returned by search or context. " +
      "Rarely needed directly — code_graph_context usually provides enough detail.",
    inputSchema: {
      type: "object" as const,
      properties: {
        nodeId: {
          type: "number",
          description: "Node ID from a previous graph query result",
        },
      },
      required: ["nodeId"],
    },
  },
  {
    name: "code_graph_status",
    description:
      "Check indexing status or trigger first-time indexing for a repository. " +
      "Provide rootPath to start indexing a new or empty repo. " +
      "\n\nUSE THIS WHEN: Setting up a new repo with Grafio, or checking index health.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: {
          type: "string",
          description: "Repository identifier (typically the workspace folder name)",
        },
        rootPath: {
          type: "string",
          description:
            "Absolute path to repo root. Required for first-time indexing. " +
            "Not needed for status checks on already-indexed repos.",
        },
      },
      required: ["repoId"],
    },
  },
  {
    name: "code_graph_update",
    description:
      "Incrementally re-index specific files after you've edited them. " +
      "The graph auto-freshens when you query a changed file via code_graph_context, " +
      "but call this explicitly after edits if you need search or impact on other " +
      "files to reflect your changes. " +
      "\n\nUSE THIS WHEN: You just wrote/modified files and need code_graph_search " +
      "or code_graph_impact to see the changes. " +
      "\n\nNOT NEEDED WHEN: You're about to call code_graph_context on the file " +
      "you just edited — it auto-detects changes.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: {
          type: "string",
          description: "Repository identifier",
        },
        changedFiles: {
          type: "array",
          items: { type: "string" },
          description:
            "Relative file paths that were changed (e.g., ['src/services/UserService.java'])",
        },
      },
      required: ["repoId", "changedFiles"],
    },
  },
];
