from __future__ import annotations

import pytest
import tree_sitter_go
from tree_sitter import Language, Parser

from grafio.indexer.languages.go import GoExtractor
from grafio.models import EdgeKind, NodeKind


@pytest.fixture
def extractor():
    return GoExtractor()


@pytest.fixture
def parse_go():
    lang = tree_sitter_go.language()
    parser = Parser(Language(lang))

    def _parse(source: str):
        return parser.parse(source.encode())

    return _parse


class TestFunctionExtraction:
    def test_extracts_function(self, extractor, parse_go):
        source = """
package main

func ValidateEmail(email string) bool {
    return len(email) > 0
}

func processOrder(id int) error {
    return nil
}
"""
        tree = parse_go(source)
        nodes, edges = extractor.extract(tree, source.encode(), "main.go")

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) == 2

        exported = [n for n in func_nodes if n.name == "ValidateEmail"]
        assert len(exported) == 1
        assert exported[0].is_exported
        assert exported[0].visibility == "public"

        private = [n for n in func_nodes if n.name == "processOrder"]
        assert len(private) == 1
        assert not private[0].is_exported
        assert private[0].visibility == "private"


class TestStructExtraction:
    def test_extracts_struct(self, extractor, parse_go):
        source = """
package models

type User struct {
    ID   int
    Name string
    Email string
}
"""
        tree = parse_go(source)
        nodes, edges = extractor.extract(tree, source.encode(), "models/user.go")

        struct_nodes = [n for n in nodes if n.kind == NodeKind.STRUCT]
        assert len(struct_nodes) == 1
        assert struct_nodes[0].name == "User"
        assert struct_nodes[0].is_exported


class TestMethodExtraction:
    def test_extracts_method_with_receiver(self, extractor, parse_go):
        source = """
package service

type UserService struct {
    repo UserRepository
}

func (s *UserService) CreateUser(name string) (*User, error) {
    return s.repo.Save(name)
}

func (s *UserService) GetUser(id int) (*User, error) {
    return s.repo.FindByID(id)
}
"""
        tree = parse_go(source)
        nodes, edges = extractor.extract(tree, source.encode(), "service/user.go")

        methods = [n for n in nodes if n.kind == NodeKind.METHOD]
        assert len(methods) == 2
        method_names = {n.name for n in methods}
        assert "CreateUser" in method_names
        assert "GetUser" in method_names

        # OWNS edges from struct to methods
        owns_edges = [e for e in edges if e.kind == EdgeKind.OWNS]
        assert len(owns_edges) >= 2


class TestInterfaceExtraction:
    def test_extracts_interface(self, extractor, parse_go):
        source = """
package service

type Repository interface {
    Save(name string) (*User, error)
    FindByID(id int) (*User, error)
}
"""
        tree = parse_go(source)
        nodes, edges = extractor.extract(tree, source.encode(), "service/repo.go")

        iface_nodes = [n for n in nodes if n.kind == NodeKind.INTERFACE]
        assert len(iface_nodes) == 1
        assert iface_nodes[0].name == "Repository"


class TestImportExtraction:
    def test_extracts_imports(self, extractor, parse_go):
        source = '''
package main

import (
    "fmt"
    "net/http"
    "github.com/example/pkg"
)
'''
        tree = parse_go(source)
        nodes, edges = extractor.extract(tree, source.encode(), "main.go")

        import_edges = [e for e in edges if e.kind == EdgeKind.IMPORTS]
        imported_names = {e.dst_name for e in import_edges}
        assert "fmt" in imported_names
        assert "http" in imported_names
        assert "pkg" in imported_names


class TestTestDetection:
    def test_detects_test_function(self, extractor, parse_go):
        source = """
package service

func TestCreateUser(t *testing.T) {
    // test code
}
"""
        tree = parse_go(source)
        nodes, _ = extractor.extract(tree, source.encode(), "service/user_test.go")

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) == 1
        assert func_nodes[0].is_test
