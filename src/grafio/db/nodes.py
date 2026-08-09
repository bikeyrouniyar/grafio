from __future__ import annotations

import hashlib
import json
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .connection import Database


# ---------------------------------------------------------------------------
# Search query tokenization
# ---------------------------------------------------------------------------
# The model often hands search prose like "SalesRevenue overview performance"
# or "salesApi revenuePerformance api call" — sequences of identifier-like
# words that aren't a single symbol name. The old SQL AND'd each word's LIKE
# clause, so any phrase whose words didn't all co-occur in one symbol name
# returned zero matches. We now OR-match across tokens and score by how many
# matched, plus a bonus for whole-query substring hits. Result: graceful
# degradation — narrow queries still rank their best matches first, broad
# queries return a useful ranked list instead of nothing.

# Stopwords are *only* words that essentially never appear inside an
# identifier. Anything that COULD be a meaningful part of a symbol name
# stays out of this set — even if it sometimes appears as LLM filler.
# Examples that are NOT stopwords because they're common identifier
# components: api (ApiClient), get (getUserById), find (findOrder),
# show (showDialog), list (listOrders), call (callBackend), use
# (useState), service (UserService). The OR + scoring model below
# handles their occasional noise: real matches rank above generic ones
# via the multi-token + whole-query bonus.
_SEARCH_STOPWORDS = frozenset({
    # Articles / copulas / prepositions / conjunctions
    "a", "an", "the", "of", "in", "for", "and", "or", "is", "to", "on",
    "from", "with", "by", "as", "at", "into", "onto",
    # Question words
    "how", "what", "where", "which", "who", "why", "does", "do", "did",
    # Pronouns / demonstratives
    "me", "my", "i", "this", "that", "these", "those", "it",
    # Quantifiers
    "all", "any", "some", "every",
    # "Ask Claude" verbs (pure LLM-prose glue, never identifier names)
    "tell", "give", "explain", "describe",
    # Meta-vocabulary about code that's rarely part of a symbol
    "function", "method", "class", "module", "endpoint",
    "thing", "stuff",
})

_CAMEL_LOWER_UPPER = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_ACRONYM = re.compile(r"([A-Z]+)([A-Z][a-z])")
_SPLIT_SEP = re.compile(r"[_\-./\s]+")


def _expand_identifier_token(token: str) -> list[str]:
    """Expand 'SalesRevenue' -> ['Sales', 'Revenue'] and
    'sales_revenue_page' -> ['sales', 'revenue', 'page'] and
    'APIClient' -> ['API', 'Client'] and 'getXMLParser' -> ['get', 'XML', 'Parser'].

    Used to give the tokenizer a fighting chance at matching across
    naming conventions: a query mentioning 'SalesRevenue' should match
    snake_cased SALES_REVENUE_* constants, and vice versa.
    """
    parts = [p for p in _SPLIT_SEP.split(token) if p]
    out: list[str] = []
    for p in parts:
        s = _CAMEL_LOWER_UPPER.sub(r"\1 \2", p)
        s = _CAMEL_ACRONYM.sub(r"\1 \2", s)
        out.extend(s.split())
    return out


def _tokenize_search_query(query: str) -> tuple[list[str], bool]:
    """Return (tokens, include_tests).

    tokens are lowercased, deduped, stopword-filtered, with the original
    words AND their camel/snake/kebab-split components kept. Empty list
    only if the entire query is stopwords or punctuation.
    include_tests is True when the user explicitly mentioned tests.
    """
    raw_words = query.split()
    include_tests = any(w.lower() == "test" or "test" in w.lower().split("_")
                        for w in raw_words)
    seen: set[str] = set()
    out: list[str] = []
    for word in raw_words:
        # Try the whole word first (matches names that fuse multiple
        # concepts: "validateEmail" matches itself).
        candidates = [word, *_expand_identifier_token(word)]
        for tok in candidates:
            tl = tok.lower().strip()
            if len(tl) < 2 or tl in seen or tl in _SEARCH_STOPWORDS:
                continue
            seen.add(tl)
            out.append(tl)
    return out, include_tests


async def upsert_node(
    db: Database,
    repo_id: str,
    kind: str,
    name: str,
    fq_name: str,
    file_path: str,
    start_line: int,
    end_line: int,
    language: str,
    signature: str | None = None,
    docstring: str | None = None,
    visibility: str = "public",
    is_exported: bool = False,
    is_test: bool = False,
    metadata: dict | None = None,
) -> int:
    """Insert or update a node, returning its id."""
    content = f"{kind}:{fq_name}:{start_line}:{end_line}:{signature or ''}"
    content_hash = hashlib.sha256(content.encode()).hexdigest()[:16]

    existing = await db.fetchone(
        "SELECT id, content_hash FROM nodes WHERE repo_id = ? AND fq_name = ? AND file_path = ?",
        (repo_id, fq_name, file_path),
    )

    if existing and existing["content_hash"] == content_hash:
        return existing["id"]

    if existing:
        await db.execute(
            """UPDATE nodes SET kind=?, name=?, start_line=?, end_line=?, language=?,
               signature=?, docstring=?, visibility=?, is_exported=?, is_test=?,
               content_hash=?, metadata=?, updated_at=datetime('now')
               WHERE id=?""",
            (
                kind,
                name,
                start_line,
                end_line,
                language,
                signature,
                docstring,
                visibility,
                int(is_exported),
                int(is_test),
                content_hash,
                json.dumps(metadata or {}),
                existing["id"],
            ),
        )
        return existing["id"]

    cursor = await db.execute(
        """INSERT INTO nodes (repo_id, kind, name, fq_name, file_path, start_line, end_line,
           language, signature, docstring, visibility, is_exported, is_test, content_hash, metadata)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            repo_id,
            kind,
            name,
            fq_name,
            file_path,
            start_line,
            end_line,
            language,
            signature,
            docstring,
            visibility,
            int(is_exported),
            int(is_test),
            content_hash,
            json.dumps(metadata or {}),
        ),
    )
    return cursor.lastrowid  # type: ignore[return-value]


async def delete_nodes_for_file(db: Database, repo_id: str, file_path: str) -> int:
    """Delete all nodes for a file. Returns count deleted."""
    result = await db.fetchone(
        "SELECT COUNT(*) as cnt FROM nodes WHERE repo_id = ? AND file_path = ?",
        (repo_id, file_path),
    )
    await db.execute(
        "DELETE FROM nodes WHERE repo_id = ? AND file_path = ?",
        (repo_id, file_path),
    )
    return result["cnt"] if result else 0


async def get_node_by_id(db: Database, node_id: int) -> dict | None:
    return await db.fetchone("SELECT * FROM nodes WHERE id = ?", (node_id,))


async def get_node_by_fqname(db: Database, repo_id: str, fq_name: str) -> dict | None:
    return await db.fetchone(
        "SELECT * FROM nodes WHERE repo_id = ? AND fq_name = ?",
        (repo_id, fq_name),
    )


async def search_nodes(
    db: Database,
    repo_id: str,
    query: str,
    kinds: list[str] | None = None,
    languages: list[str] | None = None,
    limit: int = 5,
) -> list[dict]:
    """Token-aware ranked symbol search.

    Default limit is 5 (was 20). With OR-tokenization + ranking, the top-5
    answers the question in most cases; returning 20 candidates makes the
    model spend extra reasoning tokens evaluating low-quality matches and
    triggers more follow-up tool calls — net regression on cost. If the
    caller really wants a wider view, pass `limit=20` explicitly.

    Behavior:
      - The query is tokenized (whitespace + camelCase + snake_case +
        kebab-case) and stopwords are dropped. So "SalesRevenue overview
        performance" yields tokens [salesrevenue, sales, revenue, overview,
        performance]; "salesApi revenuePerformance api call" yields
        [salesapi, sales, revenueperformance, revenue, performance].
      - Any single token matching the symbol's name/fq_name/file_path
        qualifies the row (OR semantics — previously AND, which made
        multi-word queries return nothing).
      - Each row is scored as a weighted sum: name match × 4, fq_name × 2,
        file_path × 1 per matching token, plus +10 if the whole query
        appears as a substring of the name (catches exact symbol typos
        like 'UserService' → UserService directly).
      - Results are ranked by score, then by kind/name for stability.
      - Excludes external nodes always; excludes test nodes unless the
        query mentions "test".

    Returns each row with an extra `_score` field. Consumers ignore it
    (search formatter doesn't render it) but downstream code may
    inspect it for diagnostics.
    """
    tokens, include_tests = _tokenize_search_query(query)

    # Empty after stopword filtering — fall back to substring match on the
    # whole trimmed query so a query of just stopwords still returns
    # something useful instead of crashing.
    if not tokens:
        fallback = query.strip().lower()
        if fallback:
            tokens = [fallback]
        else:
            return []

    NAME_W, FQ_W, FILE_W = 4, 2, 1

    score_parts: list[str] = []
    where_parts: list[str] = []
    score_params: list = []
    where_params: list = [repo_id]

    for tok in tokens:
        pat = f"%{tok}%"
        score_parts.append(
            f"(CASE WHEN name LIKE ? COLLATE NOCASE THEN {NAME_W} ELSE 0 END) + "
            f"(CASE WHEN fq_name LIKE ? COLLATE NOCASE THEN {FQ_W} ELSE 0 END) + "
            f"(CASE WHEN file_path LIKE ? COLLATE NOCASE THEN {FILE_W} ELSE 0 END)"
        )
        score_params.extend([pat, pat, pat])
        where_parts.append(
            "name LIKE ? COLLATE NOCASE "
            "OR fq_name LIKE ? COLLATE NOCASE "
            "OR file_path LIKE ? COLLATE NOCASE"
        )
        where_params.extend([pat, pat, pat])

    # Whole-query bonus: someone typed the exact symbol name and we want
    # it floated to the top regardless of token-count ties.
    full = query.strip()
    full_l = full.lower()
    if full and full_l not in tokens:
        score_parts.append(
            "(CASE WHEN name LIKE ? COLLATE NOCASE THEN 10 ELSE 0 END)"
        )
        score_params.append(f"%{full}%")

    score_expr = " + ".join(score_parts)
    where_or = " OR ".join(f"({wp})" for wp in where_parts)

    sql = (
        f"SELECT *, ({score_expr}) AS _score FROM nodes "
        f"WHERE repo_id = ? AND kind != 'external' AND ({where_or})"
    )
    params: list = score_params + where_params

    if not include_tests:
        sql += " AND is_test = 0"

    if kinds:
        placeholders = ",".join("?" * len(kinds))
        sql += f" AND kind IN ({placeholders})"
        params.extend(kinds)

    if languages:
        placeholders = ",".join("?" * len(languages))
        sql += f" AND language IN ({placeholders})"
        params.extend(languages)

    sql += " ORDER BY _score DESC, kind, name LIMIT ?"
    params.append(limit)

    return await db.fetchall(sql, tuple(params))
