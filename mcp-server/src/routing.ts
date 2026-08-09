// Dynamic routing gates — let Grafio decide, per call, when it is the wrong
// tool and bounce the model to Grep/Read instead of returning a low-value
// answer. Two gates:
//
//   1. Pre-call literal gate  — string/log/config/env lookups. Grafio indexes
//      symbols, not literals, so these are -EV (the cost_bench.py "ungraphable"
//      type). Detect them from the query *before* touching the daemon and
//      return a one-line Grep redirect — no graph round-trip, no junk matches.
//
//   2. Post-call thin gate     — the query was structural, but the graph turned
//      up nothing useful (no related symbols / no edges). Only Grafio can know
//      this, because only Grafio ran the query. Return a targeted Read redirect
//      instead of an almost-empty bundle the model has to second-guess.
//
// Both gates are deliberately conservative: a false "use Grep" wastes a turn,
// so we only fire on high-confidence signals. The rules here are mirrored in
// tests/evaluation/cost_bench.py so the benchmark can price the gate.

import type { ContextQueryResponse } from "./types.js";

// Words that strongly imply the target is a literal, not a code symbol. URL /
// endpoint / route are deliberately excluded — those ARE graph-relevant.
const LITERAL_HINTS = [
  "log message",
  "log line",
  "logger",
  "logging",
  "error message",
  "error string",
  "string literal",
  "config key",
  "config value",
  "configuration",
  "setting",
  "env var",
  "environment variable",
  "header value",
  "feature flag",
  "regex",
];

/** A CamelCase, snake_case, or route-path token — a sign the query names code. */
export function hasCodeIdentifier(query: string): boolean {
  return (
    /\b[A-Z][a-zA-Z0-9]{2,}\b/.test(query) || // CamelCase
    /\b[a-z][a-z0-9]*_[a-z0-9_]+\b/.test(query) || // snake_case
    /\/[A-Za-z]/.test(query) // /route/path
  );
}

/**
 * If the query is a literal/log/config lookup, return a Grep-redirect string;
 * otherwise null. A quoted span, or a literal hint phrase with no code
 * identifier present, is treated as a literal.
 */
export function deferToGrepMessage(query: string): string | null {
  const q = query.toLowerCase();
  const quoted = /["'`][^"'`]{2,}["'`]/.test(query);
  const hinted = LITERAL_HINTS.some((h) => q.includes(h));
  if (quoted || (hinted && !hasCodeIdentifier(query))) {
    return (
      `grep: Grafio indexes symbols, not string/log/config literals. ` +
      `Use Grep to find this in source — code_graph_* won't have it.`
    );
  }
  return null;
}

/**
 * If a structural context query came back empty (no related symbols and no
 * edges), the graph has nothing to add over reading the anchor directly.
 * Return a targeted Read redirect; otherwise null.
 */
export function thinContextMessage(
  result: ContextQueryResponse
): string | null {
  const related = result.nodes.filter((n) => n.kind !== "external");
  if (related.length === 0 && result.paths.length === 0) {
    const a = result.anchor;
    return (
      `thin: no callers/callees indexed for ${a.fq_name}. ` +
      `Read ${a.file_path}:${a.start_line}-${a.end_line} directly.`
    );
  }
  return null;
}
