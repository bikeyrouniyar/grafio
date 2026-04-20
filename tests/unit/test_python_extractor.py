from __future__ import annotations

import pytest
import tree_sitter_python
from tree_sitter import Language, Parser

from grafio.indexer.languages.python_lang import PythonExtractor
from grafio.models import EdgeKind, NodeKind


@pytest.fixture
def extractor():
    return PythonExtractor()


@pytest.fixture
def parse_py():
    lang = tree_sitter_python.language()
    parser = Parser(Language(lang))

    def _parse(source: str):
        return parser.parse(source.encode())

    return _parse


class TestClassExtraction:
    def test_extracts_class_with_methods(self, extractor, parse_py):
        source = '''
class UserService:
    """Manages user operations."""

    def __init__(self, repo):
        self.repo = repo

    def create_user(self, name: str, email: str) -> User:
        """Create a new user."""
        return self.repo.save(User(name=name, email=email))

    def get_user(self, user_id: int) -> User:
        return self.repo.find_by_id(user_id)
'''
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/services/user_service.py")

        class_nodes = [n for n in nodes if n.kind == NodeKind.CLASS]
        assert len(class_nodes) == 1
        assert class_nodes[0].name == "UserService"
        assert class_nodes[0].docstring == "Manages user operations."

        method_nodes = [n for n in nodes if n.kind == NodeKind.METHOD]
        method_names = {n.name for n in method_nodes}
        assert "__init__" in method_names
        assert "create_user" in method_names
        assert "get_user" in method_names

        owns_edges = [e for e in edges if e.kind == EdgeKind.OWNS]
        assert len(owns_edges) >= 3

    def test_extracts_class_inheritance(self, extractor, parse_py):
        source = """
class NotFoundError(Exception):
    pass

class ValidationError(AppError):
    pass
"""
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/errors.py")

        classes = [n for n in nodes if n.kind == NodeKind.CLASS]
        assert len(classes) == 2

        extends = [e for e in edges if e.kind == EdgeKind.EXTENDS]
        # Exception is in the skip list, AppError is not
        assert any(e.dst_name == "AppError" for e in extends)


class TestFunctionExtraction:
    def test_extracts_top_level_function(self, extractor, parse_py):
        source = """
def validate_email(email: str) -> bool:
    \"\"\"Check if email is valid.\"\"\"
    return "@" in email
"""
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/utils/validate.py")

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) == 1
        assert func_nodes[0].name == "validate_email"
        assert func_nodes[0].signature == "def validate_email(email: str) -> bool"
        assert func_nodes[0].docstring == "Check if email is valid."

    def test_extracts_async_function(self, extractor, parse_py):
        source = """
async def fetch_user(user_id: int) -> User:
    return await db.get(user_id)
"""
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/fetchers.py")

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) == 1
        assert func_nodes[0].name == "fetch_user"


class TestImportExtraction:
    def test_extracts_import_from(self, extractor, parse_py):
        source = """
from app.models.user import User, UserCreate
from datetime import datetime
import os
"""
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/services.py")

        import_edges = [e for e in edges if e.kind == EdgeKind.IMPORTS]
        imported_names = {e.dst_name for e in import_edges}
        assert "User" in imported_names
        assert "UserCreate" in imported_names
        assert "datetime" in imported_names
        assert "os" in imported_names


class TestDecoratorExtraction:
    def test_extracts_decorators(self, extractor, parse_py):
        source = '''
from functools import lru_cache

class UserService:
    @staticmethod
    def validate(name: str) -> bool:
        return len(name) > 0

    @lru_cache(maxsize=128)
    def get_user(self, user_id: int):
        pass
'''
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/services.py")

        decorates_edges = [e for e in edges if e.kind == EdgeKind.DECORATES]
        decorator_names = {e.dst_name for e in decorates_edges}
        assert "staticmethod" in decorator_names
        assert "lru_cache" in decorator_names


class TestCallExtraction:
    def test_extracts_calls(self, extractor, parse_py):
        source = """
def process_order(order_id: int):
    order = get_order(order_id)
    validate_order(order)
    return order
"""
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/process.py")

        call_edges = [e for e in edges if e.kind == EdgeKind.CALLS]
        callee_names = {e.dst_name for e in call_edges}
        assert "get_order" in callee_names
        assert "validate_order" in callee_names

    def test_extracts_throws(self, extractor, parse_py):
        source = """
def divide(a: int, b: int) -> float:
    if b == 0:
        raise ValueError("Cannot divide by zero")
    return a / b
"""
        tree = parse_py(source)
        nodes, edges = extractor.extract(tree, source.encode(), "app/math.py")

        throws_edges = [e for e in edges if e.kind == EdgeKind.THROWS]
        assert len(throws_edges) >= 1
        assert throws_edges[0].dst_name == "ValueError"


class TestTestDetection:
    def test_detects_test_function(self, extractor, parse_py):
        source = """
def test_create_user():
    user = create_user("Alice", "alice@example.com")
    assert user.name == "Alice"
"""
        tree = parse_py(source)
        nodes, _ = extractor.extract(tree, source.encode(), "tests/test_users.py")
        assert all(n.is_test for n in nodes)

    def test_detects_test_class(self, extractor, parse_py):
        source = """
class TestUserService:
    def test_create(self):
        pass
"""
        tree = parse_py(source)
        nodes, _ = extractor.extract(tree, source.encode(), "tests/test_service.py")
        class_nodes = [n for n in nodes if n.kind == NodeKind.CLASS]
        assert all(n.is_test for n in class_nodes)


class TestVisibility:
    def test_private_method(self, extractor, parse_py):
        source = """
class Foo:
    def __private_method(self):
        pass

    def _protected_method(self):
        pass

    def public_method(self):
        pass
"""
        tree = parse_py(source)
        nodes, _ = extractor.extract(tree, source.encode(), "app/foo.py")

        methods = {n.name: n for n in nodes if n.kind == NodeKind.METHOD}
        assert methods["__private_method"].visibility == "private"
        assert methods["_protected_method"].visibility == "protected"
        assert methods["public_method"].visibility == "public"
