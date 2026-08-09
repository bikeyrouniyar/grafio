// Shared query-intent heuristics — single source of truth for find.ts
// (routing) and responseCache.ts (cache-key bucketing). These keyword lists
// were previously duplicated across both files with a "keep in sync" comment;
// a drift between them silently mis-routed or mis-cached queries. Centralized
// here so there's exactly one definition.

export const IMPACT_KEYWORDS = [
  "rename",
  "renaming",
  "impact",
  "breaking",
  "breaks",
  "callers",
  "who calls",
  "who uses",
  "safe to",
  "remove ",
  "deprecate",
  "change signature",
];

export const STRUCTURE_KEYWORDS = [
  "what does",
  "what calls",
  "how does",
  "flow",
  "call graph",
  "calls",
  "called by",
  "depends on",
  "uses",
  "touches",
];

// Filler words stripped from a natural-language query when no code identifier
// is present, so the residual is a usable search term. Deliberately limited
// to articles, prepositions, question words, and generic "ask verbs" — domain
// nouns (order, revenue, flow, auth, ...) are preserved because they're what
// the graph search actually matches on.
export const SYMBOL_FILLER = new Set<string>([
  "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
  "do", "does", "did", "of", "to", "for", "on", "in", "into", "and", "or",
  "what", "where", "which", "who", "whom", "whose", "how", "why", "when",
  "this", "that", "these", "those", "me", "my", "i", "it", "its",
  "find", "show", "list", "get", "give", "tell", "trace", "walk", "explain",
]);

/**
 * Classify a query into a coarse intent bucket. Used by responseCache as a
 * cache-key proxy (so rewordings of the same intent share a cache entry) and
 * mirrored by find.ts's routing. Cheap and deterministic.
 */
export function intentBucket(q: string): "impact" | "structure" {
  const s = q.toLowerCase();
  if (IMPACT_KEYWORDS.some((k) => s.includes(k))) return "impact";
  return "structure";
}
