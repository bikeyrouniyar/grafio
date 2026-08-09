// MCP-side response cache.
//
// Real Claude sessions repeat the same tool calls constantly — the same symbol
// gets searched 3-4× as the model re-checks its understanding. Caching at the
// MCP layer makes those repeats zero-work (no daemon round-trip, no formatter
// pass) and — critically — returns byte-identical text so Anthropic's prompt
// cache also hits on the next turn's input. The two caches stack.
//
// TTL is matched to Anthropic's 5-minute prompt-cache window. Beyond that
// window, the next-turn-input cache benefit disappears anyway.
//
// Cache is keyed on (toolName, normalizedArgs). Two invalidation paths:
//   1. Explicit: code_graph_update calls cacheInvalidateRepo(repoId).
//   2. Implicit: cacheGet polls the daemon's index status and drops any entry
//      whose createdAt is older than the daemon's last index update for that
//      repo. The status poll itself is cached for 1 second to avoid spamming
//      the daemon during agentic loops that fire many tool calls in a burst.
//
// The implicit path means file edits picked up by the daemon's watcher
// transparently invalidate stale cache entries — users don't need to call
// code_graph_update manually after editing.

import type { GrafioClient } from "./client.js";
import { intentBucket } from "./intent.js";

const TTL_MS = 5 * 60 * 1000; // 5 minutes — matches Anthropic's prompt-cache TTL.
const MAX_ENTRIES = 256; // Soft cap; oldest evicted when exceeded.

// How long a status check is treated as fresh. 1s means: many rapid-fire tool
// calls in an agentic loop share one status check; a file edit is reflected
// in cache invalidation within at most 1 second.
const STATUS_TTL_MS = 1000;

interface CacheEntry {
  text: string;
  expiresAt: number;
  createdAt: number;
  repoId: string | undefined;
}

interface StatusEntry {
  // Daemon's most recent index update timestamp (ms epoch), or 0 if unknown.
  lastUpdateMs: number;
  // When we last polled the daemon for this repo's status.
  checkedAt: number;
}

const store = new Map<string, CacheEntry>();
const statusStore = new Map<string, StatusEntry>();

// Stopword set tuned for cache-key collapse. Small on purpose — the goal
// is to merge trivial rewordings ("who calls X" vs "callers of X" vs
// "find X" vs "where is X") onto the same key, not to do real NLP.
// Anything more aggressive risks merging keys that should stay separate.
// Three categories:
//   - articles/copulas/conjunctions: a, an, the, is, are, ...
//   - wh-question words: what, where, why, who, ...
//   - common LLM "search verbs" that don't change meaning: find, show, list, get
const STOPWORDS = new Set([
  "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
  "do", "does", "did", "doing", "of", "to", "for", "on", "in", "and", "or",
  "what", "where", "which", "who", "whom", "whose", "how", "why",
  "this", "that", "these", "those", "me", "my", "i",
  "find", "show", "list", "get", "give", "tell",
]);

/**
 * Normalize a free-text query into a stable, semantically-collapsed token.
 * Lowercases, strips punctuation, drops stopwords, sorts remaining tokens
 * alphabetically — so "who calls createOrder", "callers of createOrder",
 * and "what calls createOrder" all collapse to "callers createorder".
 *
 * Critical for cache hit rate: without this, every reworded re-ask of the
 * same question pays a full daemon round trip AND a full Anthropic
 * prompt-cache miss on the next turn.
 */
export function normalizeQuery(q: string): string {
  if (!q) return "";
  const tokens = q
    .toLowerCase()
    .replace(/[^a-z0-9_]+/g, " ")
    .split(/\s+/)
    .filter((t) => t.length > 0 && !STOPWORDS.has(t));
  tokens.sort();
  return tokens.join(" ");
}

/**
 * Tools whose cache key includes a free-text query field. For these we
 * substitute a normalized form (or, for find/discover, the intent bucket)
 * so that semantically-equal calls share a cache entry.
 *
 * Tools NOT in this set use raw args verbatim — appropriate when args are
 * already structured (filePath/line/symbol/nodeId/etc).
 */
const QUERY_NORMALIZATION: Record<
  string,
  (args: Record<string, unknown>) => Record<string, unknown>
> = {
  code_graph_find: (args) => {
    const q = typeof args.query === "string" ? args.query : "";
    return { ...args, query: undefined, _intent: intentBucket(q) };
  },
  code_graph_discover: (args) => {
    // For discover, the anchor (file+line) and bodyPreview dominate the
    // response — the prose query is mostly a hint. Drop it from the key.
    return { ...args, query: undefined };
  },
  code_graph_read: (args) => {
    return { ...args, query: undefined };
  },
  code_graph_search: (args) => {
    const q = typeof args.query === "string" ? args.query : "";
    return { ...args, query: normalizeQuery(q) };
  },
};

function makeKey(toolName: string, args: Record<string, unknown>): string {
  const normalizer = QUERY_NORMALIZATION[toolName];
  const effective = normalizer ? normalizer(args) : args;
  // Sort keys for stable serialization regardless of caller's argument
  // order, and drop keys whose value is undefined (so adding an undefined
  // field doesn't fork the cache).
  const sortedArgs: Record<string, unknown> = {};
  for (const k of Object.keys(effective).sort()) {
    if (effective[k] === undefined) continue;
    sortedArgs[k] = effective[k];
  }
  return `${toolName}::${JSON.stringify(sortedArgs)}`;
}

function evictExpiredAndOversize(): void {
  const now = Date.now();
  for (const [k, v] of store) {
    if (v.expiresAt <= now) store.delete(k);
  }
  while (store.size > MAX_ENTRIES) {
    const oldest = store.keys().next().value;
    if (oldest === undefined) break;
    store.delete(oldest);
  }
}

function parseTs(s: string | null | undefined): number {
  if (!s) return 0;
  const t = Date.parse(s);
  return Number.isFinite(t) ? t : 0;
}

// Returns the daemon's most recent index-update timestamp for this repo,
// using a 1-second mini-cache to avoid spamming the daemon. On daemon
// failures, returns the most recent successful value (or 0).
async function getDaemonLastUpdate(
  client: GrafioClient,
  repoId: string
): Promise<number> {
  const now = Date.now();
  const cached = statusStore.get(repoId);
  if (cached && now - cached.checkedAt < STATUS_TTL_MS) {
    return cached.lastUpdateMs;
  }
  try {
    const status = await client.indexStatus(repoId);
    const ts = Math.max(
      parseTs(status.stats.last_incremental),
      parseTs(status.stats.last_full_index)
    );
    statusStore.set(repoId, { lastUpdateMs: ts, checkedAt: now });
    return ts;
  } catch {
    // Daemon unreachable — fall back to whatever we last saw, or 0.
    return cached?.lastUpdateMs ?? 0;
  }
}

// Async cache get with daemon freshness check. Returns the cached text only
// if (a) the entry has not expired AND (b) the daemon has not reindexed the
// underlying repo since the entry was created.
export async function cacheGet(
  client: GrafioClient,
  toolName: string,
  args: Record<string, unknown>
): Promise<string | undefined> {
  const key = makeKey(toolName, args);
  const entry = store.get(key);
  if (!entry) return undefined;
  if (entry.expiresAt <= Date.now()) {
    store.delete(key);
    return undefined;
  }
  // Freshness check.
  //
  // Repo-scoped entries: poll the daemon (1s mini-cached) for that repo's
  // latest index timestamp; drop if anything moved since the entry was
  // created.
  //
  // No-repo entries (today: code_graph_node) can't poll a specific repo,
  // so we use the cached statusStore — if ANY repo we've recently observed
  // has a lastUpdate newer than the entry, drop it. Same over-invalidation
  // principle as cacheInvalidateRepo: safer to re-fetch a still-valid node
  // detail than to serve a stale one with an ID that no longer means what
  // the cache thought it meant.
  if (entry.repoId !== undefined) {
    const lastUpdate = await getDaemonLastUpdate(client, entry.repoId);
    if (lastUpdate > entry.createdAt) {
      store.delete(key);
      return undefined;
    }
  } else {
    for (const status of statusStore.values()) {
      if (status.lastUpdateMs > entry.createdAt) {
        store.delete(key);
        return undefined;
      }
    }
  }
  return entry.text;
}

export function cacheSet(
  toolName: string,
  args: Record<string, unknown>,
  text: string
): void {
  evictExpiredAndOversize();
  const repoId = typeof args.repoId === "string" ? args.repoId : undefined;
  const key = makeKey(toolName, args);
  // Re-insert (delete first) so insertion-order eviction treats this as new.
  store.delete(key);
  const now = Date.now();
  store.set(key, {
    text,
    expiresAt: now + TTL_MS,
    createdAt: now,
    repoId,
  });
}

// Drop every cached entry that referenced the given repo. Called when the
// daemon receives an explicit index update via code_graph_update.
//
// Also drops node-detail entries (which carry no repoId) — node IDs are
// only stable within an index generation, so any repo update potentially
// shifts them. Over-invalidation is fine and safer than risking stale
// drill-downs.
export function cacheInvalidateRepo(repoId: string): number {
  let n = 0;
  for (const [k, v] of store) {
    if (v.repoId === repoId || v.repoId === undefined) {
      store.delete(k);
      n++;
    }
  }
  statusStore.delete(repoId);
  return n;
}

// Tools that should never be cached:
//   - code_graph_status: status is volatile by nature; we re-poll the
//     daemon for the freshness check anyway.
//   - code_graph_update: a mutation; caching it would mask repeat-updates.
//
// code_graph_node is now cached. Its entries are invalidated by any repo
// update via cacheInvalidateRepo above (over-invalidation by design).
const NEVER_CACHE = new Set<string>([
  "code_graph_status",
  "code_graph_update",
]);

export function isCacheable(toolName: string): boolean {
  return !NEVER_CACHE.has(toolName);
}

// Test-only hook to clear all cache state. Not exported elsewhere.
export function _resetForTests(): void {
  store.clear();
  statusStore.clear();
}
