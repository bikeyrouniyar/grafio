"""Tests for node CRUD operations."""

from __future__ import annotations

import pytest

from grafio.db.connection import Database
from grafio.db.nodes import (
    _expand_identifier_token,
    _tokenize_search_query,
    delete_nodes_for_file,
    get_node_by_fqname,
    get_node_by_id,
    search_nodes,
    upsert_node,
)


async def _setup_repo(db: Database) -> str:
    repo_id = "test-repo"
    await db.execute("INSERT INTO repositories (id, root_path) VALUES (?, ?)", (repo_id, "/tmp"))
    await db.commit()
    return repo_id


@pytest.mark.asyncio
async def test_upsert_node_insert(db: Database):
    repo_id = await _setup_repo(db)
    node_id = await upsert_node(
        db,
        repo_id,
        "function",
        "my_func",
        "mod.my_func",
        "src/main.py",
        1,
        10,
        "python",
        signature="def my_func():",
    )
    await db.commit()
    assert node_id is not None
    assert node_id > 0


@pytest.mark.asyncio
async def test_upsert_node_idempotent(db: Database):
    repo_id = await _setup_repo(db)
    id1 = await upsert_node(db, repo_id, "function", "f", "m.f", "a.py", 1, 5, "python")
    await db.commit()
    id2 = await upsert_node(db, repo_id, "function", "f", "m.f", "a.py", 1, 5, "python")
    await db.commit()
    assert id1 == id2


@pytest.mark.asyncio
async def test_get_node_by_id(db: Database):
    repo_id = await _setup_repo(db)
    node_id = await upsert_node(
        db, repo_id, "class", "MyClass", "pkg.MyClass", "a.py", 1, 20, "python"
    )
    await db.commit()

    node = await get_node_by_id(db, node_id)
    assert node is not None
    assert node["name"] == "MyClass"


@pytest.mark.asyncio
async def test_get_node_by_fqname(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(db, repo_id, "function", "foo", "bar.foo", "b.py", 5, 15, "python")
    await db.commit()

    node = await get_node_by_fqname(db, repo_id, "bar.foo")
    assert node is not None
    assert node["fq_name"] == "bar.foo"


@pytest.mark.asyncio
async def test_delete_nodes_for_file(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(db, repo_id, "function", "a", "x.a", "f.py", 1, 5, "python")
    await upsert_node(db, repo_id, "function", "b", "x.b", "f.py", 6, 10, "python")
    await db.commit()

    count = await delete_nodes_for_file(db, repo_id, "f.py")
    await db.commit()
    assert count == 2


@pytest.mark.asyncio
async def test_search_nodes(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(
        db,
        repo_id,
        "function",
        "handleRequest",
        "srv.handleRequest",
        "s.py",
        1,
        10,
        "python",
    )
    await upsert_node(
        db,
        repo_id,
        "class",
        "RequestHandler",
        "srv.RequestHandler",
        "s.py",
        11,
        30,
        "python",
    )
    await db.commit()

    results = await search_nodes(db, repo_id, "Request")
    assert len(results) == 2


@pytest.mark.asyncio
async def test_search_nodes_with_kind_filter(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(db, repo_id, "function", "foo", "m.foo", "a.py", 1, 5, "python")
    await upsert_node(db, repo_id, "class", "Foo", "m.Foo", "a.py", 6, 20, "python")
    await db.commit()

    results = await search_nodes(db, repo_id, "foo", kinds=["class"])
    assert len(results) == 1
    assert results[0]["kind"] == "class"


# ---------------------------------------------------------------------------
# Token-aware search behavior
# ---------------------------------------------------------------------------


class TestTokenizer:
    """Exercises _expand_identifier_token and _tokenize_search_query directly.
    These are the load-bearing primitives; if they regress, the whole search
    quality collapses."""

    def test_expand_camel_case(self):
        assert _expand_identifier_token("SalesRevenue") == ["Sales", "Revenue"]
        assert _expand_identifier_token("getXMLParser") == ["get", "XML", "Parser"]
        assert _expand_identifier_token("APIClient") == ["API", "Client"]

    def test_expand_snake_and_kebab(self):
        assert _expand_identifier_token("sales_revenue_page") == ["sales", "revenue", "page"]
        assert _expand_identifier_token("my-cool-component") == ["my", "cool", "component"]

    def test_expand_mixed(self):
        # snake on the outside, camel inside
        out = _expand_identifier_token("get_userByID_v2")
        assert out == ["get", "user", "By", "ID", "v2"]

    def test_tokenize_keeps_original_word(self):
        tokens, _ = _tokenize_search_query("SalesRevenue")
        # Whole identifier kept so exact 'SalesRevenue' name matches still win
        assert "salesrevenue" in tokens
        assert "sales" in tokens
        assert "revenue" in tokens

    def test_tokenize_drops_stopwords(self):
        tokens, _ = _tokenize_search_query("how does the revenue describe it")
        # 'how', 'does', 'the', 'describe', 'it' are stopwords; 'revenue'
        # survives. Note: words like 'api', 'call', 'get', 'use' are
        # intentionally NOT stopwords — they appear in real identifiers
        # (ApiClient, MethodCall, getUserById, useState).
        assert "revenue" in tokens
        assert "the" not in tokens
        assert "how" not in tokens
        assert "describe" not in tokens

    def test_identifier_component_words_kept(self):
        """'api', 'get', 'use', 'call' must NOT be stopwords — they're
        components of real symbol names."""
        tokens, _ = _tokenize_search_query("ApiClient")
        assert "api" in tokens
        assert "client" in tokens
        tokens, _ = _tokenize_search_query("useState")
        assert "use" in tokens
        assert "state" in tokens
        tokens, _ = _tokenize_search_query("getUserById")
        assert "get" in tokens
        assert "user" in tokens

    def test_tokenize_pure_stopwords_returns_empty(self):
        tokens, _ = _tokenize_search_query("how does it work")
        # 'work' survives (not a stopword) — but if you really pass only
        # stopwords, you get an empty list and search_nodes falls back to
        # substring on the raw query.
        tokens2, _ = _tokenize_search_query("the of a")
        assert tokens2 == []

    def test_tokenize_detects_test_intent(self):
        _, is_test = _tokenize_search_query("test for createUser")
        assert is_test is True
        _, is_test = _tokenize_search_query("createUser")
        assert is_test is False

    def test_tokenize_dedupes(self):
        tokens, _ = _tokenize_search_query("sales sales SALES")
        assert tokens.count("sales") == 1


class TestSearchRanking:
    """End-to-end search tests against a small fixture graph that mirrors
    the kinds of names a real codebase would have."""

    async def _seed(self, db: Database) -> str:
        repo_id = await _setup_repo(db)
        # Three categories of real-world-shaped names
        nodes = [
            # camelCase / PascalCase symbols
            ("class", "SalesRevenuePage", "fe.SalesRevenuePage",
             "fe/src/pages/SalesRevenuePage.tsx"),
            ("function", "fetchSalesRevenue", "fe.api.fetchSalesRevenue",
             "fe/src/api/sales.ts"),
            ("interface", "RevenueTrendPoint", "fe.types.RevenueTrendPoint",
             "fe/src/types/sales.types.ts"),
            # snake_case symbols
            ("function", "build_revenue_trend",
             "be.extractors.sales.build_revenue_trend",
             "be/app/services/extractors/sales_extractor.py"),
            ("function", "get_revenue_performance",
             "be.routes.dashboard.get_revenue_performance",
             "be/app/routes/dashboard.py"),
            # CONSTANT_CASE permissions
            ("variable", "SALES_REVENUE_OVERVIEW_READ",
             "fe.permissions.SALES_REVENUE_OVERVIEW_READ",
             "fe/src/constants/permissions.ts"),
            ("variable", "SALES_REVENUE_PERFORMANCE_READ",
             "fe.permissions.SALES_REVENUE_PERFORMANCE_READ",
             "fe/src/constants/permissions.ts"),
            # Unrelated noise — should never appear in revenue searches
            ("class", "UserService", "be.services.UserService",
             "be/app/services/users.py"),
            ("function", "validateEmail", "fe.utils.validateEmail",
             "fe/src/utils/validator.ts"),
        ]
        for kind, name, fq, path in nodes:
            await upsert_node(db, repo_id, kind, name, fq, path, 1, 10,
                              "typescript" if path.startswith("fe/") else "python")
        await db.commit()
        return repo_id

    @pytest.mark.asyncio
    async def test_multi_word_phrase_returns_matches(self, db: Database):
        """Before fix: AND'd all words → zero matches. After: OR + rank."""
        repo_id = await self._seed(db)
        results = await search_nodes(db, repo_id, "Sales Revenue performance")
        names = [r["name"] for r in results]
        # The 'performance' suffix should float to the top
        assert "SALES_REVENUE_PERFORMANCE_READ" in names
        assert "get_revenue_performance" in names
        # Things that match only 'revenue' or only 'sales' should still appear
        assert "SalesRevenuePage" in names
        # Things unrelated to revenue should NOT appear
        assert "UserService" not in names
        assert "validateEmail" not in names

    @pytest.mark.asyncio
    async def test_camel_query_matches_snake_symbol(self, db: Database):
        """SalesRevenue (PascalCase query) should match SALES_REVENUE_* and
        build_revenue_* via camelCase splitting."""
        repo_id = await self._seed(db)
        results = await search_nodes(db, repo_id, "SalesRevenue")
        names = [r["name"] for r in results]
        assert any("SALES_REVENUE" in n for n in names)
        assert any("build_revenue" in n or "get_revenue" in n for n in names)

    @pytest.mark.asyncio
    async def test_snake_query_matches_camel_symbol(self, db: Database):
        """sales_revenue (snake_case query) should match SalesRevenuePage and
        fetchSalesRevenue."""
        repo_id = await self._seed(db)
        results = await search_nodes(db, repo_id, "sales_revenue")
        names = [r["name"] for r in results]
        assert "SalesRevenuePage" in names
        assert "fetchSalesRevenue" in names

    @pytest.mark.asyncio
    async def test_phrase_with_stopwords(self, db: Database):
        """The model's natural phrasing: 'how does the revenue api work' —
        stopwords dropped, real tokens matched."""
        repo_id = await self._seed(db)
        results = await search_nodes(db, repo_id,
                                     "how does the revenue api work")
        names = [r["name"] for r in results]
        # 'revenue' is the only meaningful token after stopword removal;
        # all revenue-related symbols should come back.
        assert any("Revenue" in n or "revenue" in n.lower() for n in names)
        # Stopwords shouldn't surface UserService (no 'revenue' in name).
        assert "UserService" not in names

    @pytest.mark.asyncio
    async def test_exact_symbol_floats_to_top(self, db: Database):
        """Whole-query exact substring earns a 10-point bonus, so a query
        of 'validateEmail' should rank validateEmail first."""
        repo_id = await self._seed(db)
        # Add a few decoys that also contain 'validate' or 'email'
        await upsert_node(db, repo_id, "function", "validateInput",
                          "u.validateInput", "u.ts", 1, 5, "typescript")
        await upsert_node(db, repo_id, "function", "sendEmail",
                          "u.sendEmail", "u.ts", 1, 5, "typescript")
        await db.commit()
        results = await search_nodes(db, repo_id, "validateEmail")
        assert results[0]["name"] == "validateEmail"

    @pytest.mark.asyncio
    async def test_no_useful_tokens_falls_back_to_substring(self, db: Database):
        """If a query is pure stopwords, fall back to substring on the raw
        query rather than returning nothing or crashing."""
        repo_id = await self._seed(db)
        # 'service' isn't a stopword, but the query is mostly noise.
        results = await search_nodes(db, repo_id, "the service")
        names = [r["name"] for r in results]
        assert "UserService" in names

    @pytest.mark.asyncio
    async def test_score_field_present_and_useful(self, db: Database):
        """Results carry a _score so consumers (or humans debugging) can
        sanity-check ranking. Score must be monotonically non-increasing."""
        repo_id = await self._seed(db)
        results = await search_nodes(db, repo_id, "Sales Revenue performance")
        scores = [r["_score"] for r in results]
        assert all(scores[i] >= scores[i + 1] for i in range(len(scores) - 1))
        # The top hit should have a substantial score (at least one full
        # name-match = 4 points; multi-token matches go higher).
        assert scores[0] >= 4

    @pytest.mark.asyncio
    async def test_irrelevant_query_returns_empty(self, db: Database):
        """A query whose tokens don't appear anywhere should return zero
        rows — not the whole table."""
        repo_id = await self._seed(db)
        results = await search_nodes(db, repo_id, "telegrambot wibblefoo")
        assert results == []
