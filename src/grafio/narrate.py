"""Auto-generate an architectural overview from the indexed code graph.

This is Grafio's biggest cost lever — and it's structural, not tweakable.

WHY THIS EXISTS
===============
Anthropic's token pricing is dominated, in order, by:
  1. Output tokens (5× input price)
  2. Cache_creation tokens (1.25× input price) — every new content segment
  3. Cache_read tokens (0.1× input price) — basically free

Each MCP tool result becomes a new cache segment with cache_creation
pricing. So a session with N tool calls pays N cache writes at 1.25×.
The structural information you'd normally retrieve via those N calls
(routes, layer map, key types, hot symbols) is largely STABLE per
session — it shouldn't be rewritten N times.

The fix: move that information into CLAUDE.md (or an equivalent file
loaded into the session system prompt). Claude Code reads it once at
session start, caches it once, and reads it back free on every turn.
Tool calls become OPTIONAL — used only for the specific deep dives
where a complete answer isn't in the static map.

WHAT THIS PRODUCES
==================
A markdown document with:
  - Repo overview (languages, file counts, symbol counts by kind)
  - HTTP route inventory (every Route → handler chain)
  - Layered architecture (controllers/services/repositories/types/pages)
  - Key exported types (top interfaces/classes by kind)
  - Permission/role constants (security context)
  - A footer that nudges Claude away from reflex-Reads

OUTPUT SHAPE / SIZE
===================
Aim ~2-5K tokens (~8-20K chars). Caller can pass a tighter budget; we
trim by dropping lower-priority sections first (permissions, then key
types, then layers). Routes and overview are kept — those are the
load-bearing sections that answer most "how does X work" questions.
"""
from __future__ import annotations

import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from .db.connection import Database


# Rough estimator that matches the rest of the codebase (and Grafio's own
# token budgeter). Real tokens vary by ~5% on Claude's tokenizer.
def _est_tokens(text: str) -> int:
    return len(text) // 4


# ---------------------------------------------------------------------------
# Section renderers — each returns a markdown chunk or empty string when
# there's nothing useful to include for this repo.
# ---------------------------------------------------------------------------


def _header(repo_id: str, root_path: Path) -> str:
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"<!-- grafio-narrate: regenerate with `grafio narrate --repo-id {repo_id}` -->\n\n"
        f"# {repo_id} — codebase architectural map\n\n"
        f"Auto-generated from the Grafio code graph at `{root_path}`.\n"
        f"Last generated: {ts}.\n\n"
        f"This file gives Claude the structural truth of this repo without "
        f"requiring per-question tool calls. For specific impact analysis "
        f"(\"who calls X\", \"what breaks if I rename Y\") use the "
        f"`code_graph_impact` MCP tool. Avoid reflex-Reading whole files — "
        f"this map + targeted Read with offset+limit covers most needs at a "
        f"fraction of the token cost."
    )


async def _overview(db: Database, repo_id: str) -> str:
    """Languages + symbol count breakdown. Cheap, always-included."""
    languages = await db.fetchall(
        "SELECT language, COUNT(DISTINCT file_path) as files, COUNT(*) as nodes "
        "FROM nodes WHERE repo_id = ? AND kind != 'external' "
        "GROUP BY language ORDER BY nodes DESC",
        (repo_id,),
    )
    kinds = await db.fetchall(
        "SELECT kind, COUNT(*) as cnt FROM nodes "
        "WHERE repo_id = ? AND kind != 'external' "
        "GROUP BY kind ORDER BY cnt DESC",
        (repo_id,),
    )
    edges = await db.fetchall(
        "SELECT kind, COUNT(*) as cnt FROM edges WHERE repo_id = ? GROUP BY kind",
        (repo_id,),
    )

    out = ["## Overview\n"]
    if languages:
        out.append("**Languages:**")
        for lang in languages:
            out.append(f"- `{lang['language']}` — {lang['files']} files, {lang['nodes']} symbols")
        out.append("")
    if kinds:
        # Group the long tail to keep this section bounded
        primary_kinds = {
            "class", "interface", "struct", "trait", "type_alias", "enum",
            "function", "method", "route", "module",
        }
        primary = [k for k in kinds if k["kind"] in primary_kinds]
        out.append("**Symbol counts:**")
        for k in primary[:12]:
            out.append(f"- {k['kind']}: {k['cnt']}")
        out.append("")
    if edges:
        rel_counts = {e["kind"]: e["cnt"] for e in edges}
        notable = ["CALLS", "IMPORTS", "EXTENDS", "IMPLEMENTS", "HANDLES", "HTTP_CALLS"]
        present = [(k, rel_counts[k]) for k in notable if k in rel_counts]
        if present:
            parts = ", ".join(f"{k.lower()}={v}" for k, v in present)
            out.append(f"**Relationships:** {parts}")
    return "\n".join(out)


async def _routes(db: Database, repo_id: str, max_routes: int = 60) -> str:
    """HTTP route inventory with handler bindings via HANDLES edges.

    This is the single most useful section for full-stack apps — the
    "what API endpoints does this expose" question is asked constantly
    and answered here in O(routes) tokens.
    """
    routes = await db.fetchall(
        "SELECT id, name, fq_name, file_path, start_line, signature "
        "FROM nodes WHERE repo_id = ? AND kind = 'route' "
        "ORDER BY file_path, start_line",
        (repo_id,),
    )
    if not routes:
        return ""

    # Find handlers via HANDLES edges (route -> handler function)
    route_ids = [r["id"] for r in routes]
    placeholders = ",".join("?" * len(route_ids))
    handler_rows = await db.fetchall(
        f"SELECT e.src_node_id AS route_id, n.name AS handler_name, "
        f"n.fq_name AS handler_fq, n.file_path AS handler_path, "
        f"n.start_line AS handler_line "
        f"FROM edges e JOIN nodes n ON n.id = e.dst_node_id "
        f"WHERE e.repo_id = ? AND e.kind = 'HANDLES' "
        f"AND e.src_node_id IN ({placeholders})",
        (repo_id, *route_ids),
    )
    handlers_by_route: dict[int, dict] = {h["route_id"]: h for h in handler_rows}

    truncated = len(routes) > max_routes
    routes = routes[:max_routes]

    out = [f"## HTTP Routes ({len(routes)}{'+' if truncated else ''})\n"]
    out.append("```")
    for r in routes:
        # Signature usually contains "METHOD /path" already
        label = r.get("signature") or r["fq_name"].split(":", 1)[-1]
        # Pad cleanly so handler names align
        line = f"{label:55}"
        h = handlers_by_route.get(r["id"])
        if h:
            line += f"  → {h['handler_name']}  {h['handler_path']}:{h['handler_line']}"
        else:
            line += f"  {r['file_path']}:{r['start_line']}"
        out.append(line)
    if truncated:
        out.append(f"... +{len(routes)} more routes (raise max-routes to see all)")
    out.append("```")
    return "\n".join(out)


# Directory-name patterns that strongly suggest a given architectural layer.
# Conservative — we'd rather skip a layer than misclassify it.
_LAYER_PATTERNS: list[tuple[str, list[str]]] = [
    ("Controllers / Routes", ["/routes/", "/controllers/", "/handlers/", "/api/routes/"]),
    ("Services", ["/services/", "/service/", "/usecases/"]),
    ("Repositories / Data access", ["/repositories/", "/repository/", "/repos/", "/dao/", "/data/"]),
    ("Models / Types", ["/models/", "/types/", "/schemas/", "/entities/", "/domain/"]),
    ("Pages / Components (UI)", ["/pages/", "/components/", "/views/", "/screens/"]),
    ("Utils / Lib", ["/utils/", "/lib/", "/common/", "/helpers/", "/shared/"]),
    ("Middleware", ["/middleware/", "/middlewares/", "/filters/"]),
    ("Tests", ["/tests/", "/test/", "/__tests__/", "/spec/"]),
]


async def _layers(db: Database, repo_id: str, max_per_layer: int = 6) -> str:
    """Detect layered architecture by directory patterns and list a few
    representative files per layer. Skipped entirely if nothing matches."""
    files = await db.fetchall(
        "SELECT DISTINCT file_path FROM nodes "
        "WHERE repo_id = ? AND kind != 'external' "
        "ORDER BY file_path",
        (repo_id,),
    )
    if not files:
        return ""

    by_layer: dict[str, list[str]] = {}
    for f in files:
        fp = f["file_path"]
        fp_l = "/" + fp.lower()
        for layer, patterns in _LAYER_PATTERNS:
            if any(p in fp_l for p in patterns):
                by_layer.setdefault(layer, []).append(fp)
                break

    if not by_layer:
        return ""

    out = ["## Layered architecture\n"]
    # Preserve _LAYER_PATTERNS order so it reads top-down (entry → core → utils)
    for layer, _patterns in _LAYER_PATTERNS:
        if layer not in by_layer:
            continue
        files_in_layer = by_layer[layer]
        out.append(f"**{layer}** ({len(files_in_layer)} files):")
        for fp in files_in_layer[:max_per_layer]:
            out.append(f"- `{fp}`")
        if len(files_in_layer) > max_per_layer:
            out.append(f"- ... +{len(files_in_layer) - max_per_layer} more")
        out.append("")
    return "\n".join(out).rstrip()


async def _key_types(db: Database, repo_id: str, max_types: int = 25) -> str:
    """Exported types — classes, interfaces, type aliases, enums. These are
    the contracts the rest of the code is built against."""
    types = await db.fetchall(
        "SELECT name, fq_name, file_path, start_line, signature, kind "
        "FROM nodes WHERE repo_id = ? "
        "AND kind IN ('class', 'interface', 'type_alias', 'enum', 'struct') "
        "AND is_exported = 1 AND is_test = 0 "
        "ORDER BY kind, name LIMIT ?",
        (repo_id, max_types),
    )
    if not types:
        return ""
    out = [f"## Key exported types ({len(types)})\n"]
    out.append("```")
    for t in types:
        sig = (t.get("signature") or "").strip()
        # Compact display — kind name location, sig if it adds info
        line = f"{t['kind']:10} {t['name']:30} {t['file_path']}:{t['start_line']}"
        if sig and t["name"] not in sig[:40]:
            # Show signature only when it carries info beyond the name
            line += f"  | {sig[:80]}"
        out.append(line)
    out.append("```")
    return "\n".join(out)


async def _hot_functions(db: Database, repo_id: str, max_fns: int = 40) -> str:
    """List the most-called functions/methods by CALLS-edge in-degree.

    Why this matters: without this section, Claude grep-searches for function
    names because the Key Types section only covers classes/interfaces. Listing
    hot functions explicitly in the map means "where is `load_active_sales_data`
    defined" is answered without a tool call. Ranked by callers so the section
    surfaces the functions that genuinely matter to the architecture, not a
    dump of every helper.
    """
    rows = await db.fetchall(
        "SELECT n.name, n.fq_name, n.file_path, n.start_line, n.signature, "
        "n.kind, COUNT(e.id) AS in_degree "
        "FROM nodes n "
        "LEFT JOIN edges e ON e.dst_node_id = n.id AND e.kind = 'CALLS' "
        "  AND e.repo_id = n.repo_id "
        "WHERE n.repo_id = ? AND n.kind IN ('function', 'method') "
        "AND n.is_test = 0 AND n.kind != 'external' "
        "GROUP BY n.id "
        "HAVING in_degree > 0 "
        "ORDER BY in_degree DESC, n.name "
        "LIMIT ?",
        (repo_id, max_fns),
    )
    if not rows:
        # Small repos / no resolved CALLS edges — fall back to listing
        # exported functions alphabetically so the section is still useful.
        rows = await db.fetchall(
            "SELECT name, fq_name, file_path, start_line, signature, kind "
            "FROM nodes WHERE repo_id = ? AND kind IN ('function', 'method') "
            "AND is_exported = 1 AND is_test = 0 "
            "ORDER BY name LIMIT ?",
            (repo_id, max_fns),
        )
        if not rows:
            return ""
        rows = [dict(r, in_degree=0) for r in rows]

    out = [f"## Hot functions ({len(rows)})\n"]
    out.append(
        "Most-called functions/methods in the repo. Listed here so you can "
        "answer \"where is X defined\" without a search — the file:line is "
        "right there. Ranked by caller count; ties broken by name."
    )
    out.append("")
    out.append("```")
    for r in rows:
        sig = (r.get("signature") or "").strip().splitlines()[0] if r.get("signature") else ""
        sig = sig[:80]
        callers = r.get("in_degree", 0)
        callers_tag = f" ({callers}x)" if callers > 0 else ""
        head = f"{r['kind']:8} {r['name']:32} {r['file_path']}:{r['start_line']}{callers_tag}"
        if sig and r["name"] not in sig[:40]:
            head += f"  | {sig}"
        out.append(head)
    out.append("```")
    return "\n".join(out)


async def _permissions(db: Database, repo_id: str, max_perms: int = 40) -> str:
    """Permission/role/scope constants. Surfacing these helps Claude reason
    about RBAC without grepping for them."""
    perms = await db.fetchall(
        "SELECT name, file_path, start_line FROM nodes "
        "WHERE repo_id = ? AND kind IN ('variable', 'constant') AND is_test = 0 "
        "AND (name LIKE '%\\_READ' ESCAPE '\\' OR name LIKE '%\\_WRITE' ESCAPE '\\' "
        "  OR name LIKE '%PERMISSION%' OR name LIKE 'PERM\\_%' ESCAPE '\\' "
        "  OR name LIKE 'ROLE\\_%' ESCAPE '\\' OR name LIKE '%\\_ROLE' ESCAPE '\\' "
        "  OR name LIKE '%\\_SCOPE' ESCAPE '\\' OR name LIKE 'SCOPE\\_%' ESCAPE '\\') "
        "ORDER BY name LIMIT ?",
        (repo_id, max_perms),
    )
    if not perms:
        return ""
    out = [f"## Permission / role / scope constants ({len(perms)})\n"]
    out.append("```")
    for p in perms:
        out.append(f"{p['name']:50} {p['file_path']}:{p['start_line']}")
    out.append("```")
    return "\n".join(out)


def _footer() -> str:
    return (
        "## How to use this with Grafio\n\n"
        "This document is loaded automatically into every Claude Code session "
        "via Anthropic's prompt cache — written once at session start, read "
        "free thereafter. Most \"explain how X works\" questions can be "
        "answered directly from the map above, with no tool call required.\n\n"
        "**When you DO need a tool:**\n"
        "- `code_graph_impact` — \"who calls X\" / \"what breaks if I rename Y\" / "
        "  \"which routes use this helper\"\n"
        "- `code_graph_search` — find a symbol by name (multi-word OK; "
        "  handles camelCase/snake_case)\n"
        "- `Read` with `offset`+`limit` — view a specific code range on demand\n\n"
        "**Avoid:** reading whole files, grepping for symbols Grafio already "
        "indexed, asking the same question across multiple turns in one session."
    )


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


# Drop-priority order: when over budget, drop later items first.
# Routes, hot_functions, and overview stay regardless — those are the
# load-bearing sections that answer the most-asked questions without a
# tool call. Permissions and the wider type listings go first when the
# budget is tight.
_OPTIONAL_SECTIONS_DROP_ORDER = ["permissions", "key_types", "layers"]


async def generate_claude_md(
    db: Database,
    repo_id: str,
    root_path: Path,
    max_tokens: int = 4000,
) -> str:
    """Render an architectural overview for `repo_id` as a markdown string.

    The caller decides where to write it. Token budget is approximate —
    we drop optional sections in priority order if we exceed it.

    Returns the rendered markdown; raises RuntimeError if the repo isn't
    indexed (no nodes).
    """
    check = await db.fetchone(
        "SELECT COUNT(*) AS cnt FROM nodes WHERE repo_id = ?",
        (repo_id,),
    )
    if not check or check["cnt"] == 0:
        raise RuntimeError(
            f"Repo '{repo_id}' has no indexed nodes — run `grafio index --repo-id {repo_id}` first"
        )

    sections: dict[str, str] = {
        "header": _header(repo_id, root_path),
        "overview": await _overview(db, repo_id),
        "routes": await _routes(db, repo_id),
        # hot_functions comes BEFORE layers/key_types because it answers
        # the highest-frequency Claude question shape ("where is X
        # defined") that otherwise triggers grep.
        "hot_functions": await _hot_functions(db, repo_id),
        "layers": await _layers(db, repo_id),
        "key_types": await _key_types(db, repo_id),
        "permissions": await _permissions(db, repo_id),
        "footer": _footer(),
    }

    # Trim optional sections if over budget
    for optional in _OPTIONAL_SECTIONS_DROP_ORDER:
        joined = "\n\n".join(s for s in sections.values() if s)
        if _est_tokens(joined) <= max_tokens:
            break
        sections[optional] = ""

    return "\n\n".join(s for s in sections.values() if s)
