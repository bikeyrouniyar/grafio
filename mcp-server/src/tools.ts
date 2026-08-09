import type { Tool } from "@modelcontextprotocol/sdk/types.js";

// Tool definitions.
//
// Always-loaded descriptions (defer_loading: false) are kept under ~40
// words each — they ship in every system prompt, so every word is taxed
// on every turn. The "decision table" and "call BEFORE editing" guidance
// that used to live here is moved into _meta.anthropic.usage_guide, which
// clients can surface on demand (and which we keep purely for reference;
// Claude Code currently ignores it harmlessly).
//
// Deferred descriptions (defer_loading: true) can afford more prose since
// they're only fetched when needed via tool_search_tool.
//
// `_meta.anthropic.input_examples` is forwarded by Claude Code into the
// Anthropic tool definition's `input_examples` field — Anthropic reports
// tool-selection accuracy rises from 72% → 90% on complex parameter
// handling with examples present, so they pay back their token cost.

type ToolWithMeta = Tool & {
  _meta?: {
    anthropic?: {
      input_examples?: Record<string, unknown>[];
      // Hint for clients that support per-tool defer_loading. Clients that
      // don't recognize this field will ignore it.
      defer_loading?: boolean;
      // Optional long-form guidance — clients may surface this in a tool
      // info panel or fetch it via tool_search_tool. Kept out of the main
      // description to keep always-loaded tokens minimal.
      usage_guide?: string;
    };
  };
};

export const TOOLS: ToolWithMeta[] = [
  {
    name: "code_graph_find",
    description:
      "Default entry point for code-structure questions: callers, flows, impact, symbol lookup. " +
      "Picks search/discover/impact internally. Skip for string/log/config lookups (use Grep) " +
      "and for reading a known file range (use Read).",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: { type: "string", description: "Repository identifier (workspace folder name)." },
        query: { type: "string", description: "Natural-language question or symbol name." },
        filePath: { type: "string", description: "Optional anchor file (pairs with line)." },
        line: { type: "number", description: "Optional 1-based line anchor." },
        maxNodes: { type: "number", description: "Max related nodes (default 4)." },
      },
      required: ["repoId", "query"],
    },
    _meta: {
      anthropic: {
        // Entry-point tool — keep loaded so the model can dispatch without
        // a tool_search round-trip on the very first call.
        defer_loading: false,
        input_examples: [
          { repoId: "dashboardfe", query: "how does order creation flow" },
          { repoId: "dashboardbe", query: "rename UserService.createUser" },
          { repoId: "dashboardfe", query: "what threshold triggers velocity warning", filePath: "src/kpi/Velocity.ts", line: 42 },
        ],
        usage_guide:
          "Picks one of:\n" +
          "  - 'rename X' / 'impact of changing X' → search + impact\n" +
          "  - 'what does X call' / 'how does X work' → search + discover(tight)\n" +
          "  - filePath + line given → discover(tight) directly\n" +
          "WHEN NOT TO USE: string/log/config search → Grep; reading a known file range → Read; " +
          "listing files → Glob/LS.",
      },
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
      "Common phrasings: 'what does X call', 'what calls X', 'how does X flow', 'walk through X', 'trace X', 'what does X depend on', 'how does X work'. " +
      "After this returns line ranges, use Read with offset+limit on ONLY the ranges you need — not the whole file.\n\n" +
      "TIP: pass bodyPreview='tight' when the question involves specific constants, thresholds, or magic numbers. " +
      "Short-body nodes (≤15 lines) get inlined so you don't need a follow-up Read for small functions.\n\n" +
      "REQUIRES filePath + line. If you don't have one, use code_graph_search first. " +
      "DO NOT call code_graph_read after this — targeted Read is ~70% cheaper.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: { type: "string", description: "Repository identifier. Use the workspace folder name if unsure." },
        filePath: { type: "string", description: "Relative path to the file (e.g., 'src/services/OrderService.ts')" },
        line: { type: "number", description: "Line number to anchor the query on (1-based)" },
        query: { type: "string", description: "Natural language question (e.g., 'what does order creation touch?')" },
        maxNodes: { type: "number", description: "Max context nodes to return (default 4)." },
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
    _meta: {
      anthropic: {
        defer_loading: true,
        input_examples: [
          { repoId: "dashboardbe", filePath: "src/services/OrderService.ts", line: 87, query: "what does createOrder call" },
          { repoId: "dashboardfe", filePath: "src/kpi/Velocity.ts", line: 42, query: "what threshold triggers warning", bodyPreview: "tight" },
        ],
      },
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
        maxNodes: { type: "number", description: "Max context nodes (default 12)." },
        maxTokenBudget: { type: "number", description: "Max tokens (default 4000). Raise to 8000 for full cross-service flows." },
      },
      required: ["repoId", "filePath", "line", "query"],
    },
    _meta: {
      anthropic: {
        defer_loading: true,
        input_examples: [
          { repoId: "dashboardbe", filePath: "src/payments/Webhook.ts", line: 15, query: "explain webhook handling end-to-end" },
        ],
      },
    },
  },
  {
    name: "code_graph_impact",
    description:
      "Call BEFORE renaming, changing a signature, removing a symbol, or changing a route/prop shape. " +
      "Returns transitive callers split prod/tests plus HTTP routes that handle the target. " +
      "Catches polymorphic and dynamic callers that Grep misses.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: { type: "string", description: "Repository identifier" },
        filePath: { type: "string", description: "File containing the symbol" },
        line: { type: "number", description: "Line number of the symbol" },
        symbol: { type: "string", description: "Symbol name (fallback when file+line not given)" },
        depth: { type: "number", description: "Traversal depth. Default 2; use 1 for direct callers, 3 for shared utilities." },
      },
      required: ["repoId"],
    },
    _meta: {
      anthropic: {
        // Keep loaded — the "call BEFORE editing" guarantee is undermined
        // if the model has to discover the tool via search first.
        defer_loading: false,
        input_examples: [
          { repoId: "dashboardbe", filePath: "src/services/UserService.ts", line: 23, depth: 1 },
          { repoId: "dashboardfe", symbol: "VelocityCard", depth: 2 },
        ],
        usage_guide:
          "REQUIRED BEFORE: renaming a function/method/class/prop/component; changing a signature " +
          "(params, return type, nullability); removing/deprecating a symbol; adding a required " +
          "parameter; changing a React prop shape or route request/response; introducing a name " +
          "that might collide with exports.\n" +
          "ALSO ANSWERS: which endpoints touch X, what routes use this helper, blast radius of X.\n" +
          "SKIP WHEN: reading unchanged code (Read), finding a literal (Grep), or adding isolated " +
          "code with no callers.",
      },
    },
  },
  {
    name: "code_graph_search",
    description:
      "Find symbols by name. Returns name + file + line + signature, ranked " +
      "by relevance (~50-150 tokens).\n\n" +
      "QUERY FORM: symbol-style identifiers or short keyword phrases. The tool " +
      "tokenizes on whitespace, camelCase, snake_case, and kebab-case, so all " +
      "of these work and return useful ranked results:\n" +
      "  - 'UserService'          (PascalCase symbol)\n" +
      "  - 'create_user'          (snake_case symbol)\n" +
      "  - 'SalesRevenue performance'  (multi-word — OR-matched, ranked)\n" +
      "  - 'revenue api'          (cross-cuts FE/BE — OR-matched)\n\n" +
      "AVOID full sentences ('how does the revenue api work') — wrap those in " +
      "code_graph_find instead, which classifies intent and dispatches.\n\n" +
      "After this returns a file+line, the result is usually the anchor for " +
      "code_graph_discover or code_graph_impact — do NOT reflexively Read.\n\n" +
      "DO NOT USE FOR: string literals/log messages/config keys (use Grep — " +
      "Grafio doesn't index strings); listing files/folders (use LS/Glob); " +
      "reading a known file range (use Read with offset+limit).",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: { type: "string", description: "Repository identifier" },
        query: { type: "string", description: "Symbol name, class name, or endpoint path (e.g., 'AuditController', '/api/audit/query')" },
        kinds: {
          type: "array",
          items: { type: "string" },
          description: "Filter by node kinds: 'function', 'class', 'method', 'interface', etc.",
        },
        limit: { type: "number", description: "Max ranked results (default 5). Raise to 10-20 only when you need to see lower-ranked candidates." },
      },
      required: ["repoId", "query"],
    },
    _meta: {
      anthropic: {
        defer_loading: true,
        input_examples: [
          { repoId: "dashboardbe", query: "AuditController" },
          { repoId: "dashboardfe", query: "createOrder", kinds: ["function", "method"] },
          { repoId: "fly91", query: "sales revenue performance" },
        ],
      },
    },
  },
  {
    name: "code_graph_node",
    description:
      "Get full details for a specific node including code and incoming/outgoing edges. " +
      "Use this to drill into a node returned by search or discover. " +
      "Rarely needed directly — code_graph_discover usually provides enough detail.",
    inputSchema: {
      type: "object" as const,
      properties: {
        nodeId: { type: "number", description: "Node ID from a previous graph query result" },
      },
      required: ["nodeId"],
    },
    _meta: { anthropic: { defer_loading: true } },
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
        repoId: { type: "string", description: "Repository identifier (typically the workspace folder name)" },
        rootPath: {
          type: "string",
          description: "Absolute path to repo root. Required for first-time indexing. Not needed for status checks on already-indexed repos.",
        },
      },
      required: ["repoId"],
    },
    _meta: { anthropic: { defer_loading: true } },
  },
  {
    name: "code_graph_update",
    description:
      "Incrementally re-index specific files after you've edited them. " +
      "The graph auto-freshens when you query a changed file via code_graph_discover, " +
      "but call this explicitly after edits if you need search or impact on other " +
      "files to reflect your changes. " +
      "\n\nUSE THIS WHEN: You just wrote/modified files and need code_graph_search " +
      "or code_graph_impact to see the changes. " +
      "\n\nNOT NEEDED WHEN: You're about to call code_graph_discover on the file " +
      "you just edited — it auto-detects changes.",
    inputSchema: {
      type: "object" as const,
      properties: {
        repoId: { type: "string", description: "Repository identifier" },
        changedFiles: {
          type: "array",
          items: { type: "string" },
          description: "Relative file paths that were changed (e.g., ['src/services/UserService.java'])",
        },
      },
      required: ["repoId", "changedFiles"],
    },
    _meta: { anthropic: { defer_loading: true } },
  },
];
