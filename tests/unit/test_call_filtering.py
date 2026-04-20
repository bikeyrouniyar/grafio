"""Tests for built-in method filtering in CALLS extraction."""

from __future__ import annotations

import pytest
import tree_sitter_typescript
from tree_sitter import Language, Parser

from grafio.indexer.languages.base import LanguageExtractor
from grafio.indexer.languages.typescript import TypeScriptExtractor
from grafio.models import EdgeKind


@pytest.fixture
def extractor():
    return TypeScriptExtractor()


@pytest.fixture
def parse_ts():
    lang = tree_sitter_typescript.language_typescript()
    parser = Parser(Language(lang))

    def _parse(source: str):
        return parser.parse(source.encode())

    return _parse


class TestShouldExtractCall:
    """Test the base filter method directly."""

    def setup_method(self):
        self.ext = TypeScriptExtractor()

    def test_filters_console_log(self):
        assert not self.ext.should_extract_call("console", "log")

    def test_filters_console_error(self):
        assert not self.ext.should_extract_call("console", "error")

    def test_filters_array_map(self):
        assert not self.ext.should_extract_call(None, "map")

    def test_filters_string_split(self):
        assert not self.ext.should_extract_call(None, "split")

    def test_filters_json_parse(self):
        assert not self.ext.should_extract_call("JSON", "parse")

    def test_filters_math_random(self):
        # Math is a builtin receiver, so any method on it is filtered
        assert not self.ext.should_extract_call("Math", "random")

    def test_filters_promise_then(self):
        assert not self.ext.should_extract_call(None, "then")

    def test_filters_push(self):
        assert not self.ext.should_extract_call(None, "push")

    def test_filters_foreach(self):
        assert not self.ext.should_extract_call(None, "forEach")

    def test_filters_tostring(self):
        assert not self.ext.should_extract_call(None, "toString")

    def test_keeps_project_method(self):
        assert self.ext.should_extract_call("this.paymentClient", "charge")

    def test_keeps_standalone_function(self):
        assert self.ext.should_extract_call(None, "validateOrder")

    def test_keeps_self_method(self):
        assert self.ext.should_extract_call("self.repo", "save")

    def test_filters_short_names(self):
        assert not self.ext.should_extract_call(None, "x")
        assert not self.ext.should_extract_call(None, "")

    def test_filters_all_caps(self):
        assert not self.ext.should_extract_call(None, "MAX_RETRIES")

    def test_keeps_imported_name(self):
        assert self.ext.should_extract_call("OrderService", "processOrder", {"OrderService"})

    def test_filters_non_imported_receiver(self):
        # With import info, non-imported non-self receivers are filtered
        assert not self.ext.should_extract_call("unknownLib", "doStuff", {"OrderService"})

    def test_keeps_this_receiver_with_imports(self):
        # "this" receiver should always pass, even with import info
        assert self.ext.should_extract_call("this.paymentClient", "charge", {"PaymentClient"})


class TestTypeScriptCallFiltering:
    """Integration tests: parse real TS code and check CALLS edges."""

    def test_filters_console_log(self, extractor, parse_ts):
        source = """
        function doSomething() {
            console.log("hello");
            console.error("fail");
            const x = [1,2,3].map(n => n * 2);
            const y = "hello".split(",");
        }
        """
        tree = parse_ts(source)
        _, edges = extractor.extract(tree, source.encode(), "src/test.ts")
        call_edges = [e for e in edges if e.kind == EdgeKind.CALLS]
        call_names = [e.dst_name for e in call_edges]

        assert "log" not in call_names
        assert "error" not in call_names
        assert "map" not in call_names
        assert "split" not in call_names

    def test_keeps_project_function_calls(self, extractor, parse_ts):
        source = """
        import { PaymentClient } from "./PaymentClient";

        function createOrder() {
            const payment = this.paymentClient.charge(100);
            validateOrder(payment);
        }
        """
        tree = parse_ts(source)
        _, edges = extractor.extract(tree, source.encode(), "src/test.ts")
        call_edges = [e for e in edges if e.kind == EdgeKind.CALLS]
        call_names = [e.dst_name for e in call_edges]

        assert "charge" in call_names
        assert "validateOrder" in call_names

    def test_filters_builtin_in_method_body(self, extractor, parse_ts):
        source = """
        class UserService {
            getUsers() {
                console.log("fetching users");
                const names = users.map(u => u.name);
                const result = JSON.stringify(names);
                return this.repo.findAll();
            }
        }
        """
        tree = parse_ts(source)
        _, edges = extractor.extract(tree, source.encode(), "src/UserService.ts")
        call_edges = [e for e in edges if e.kind == EdgeKind.CALLS]
        call_names = [e.dst_name for e in call_edges]

        assert "log" not in call_names
        assert "map" not in call_names
        assert "stringify" not in call_names
        assert "findAll" in call_names
