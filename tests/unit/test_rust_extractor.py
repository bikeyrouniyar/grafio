from __future__ import annotations

import pytest
import tree_sitter_rust
from tree_sitter import Language, Parser

from grafio.indexer.languages.rust_lang import RustExtractor
from grafio.models import EdgeKind, NodeKind


@pytest.fixture
def extractor():
    return RustExtractor()


@pytest.fixture
def parse_rs():
    lang = tree_sitter_rust.language()
    parser = Parser(Language(lang))

    def _parse(source: str):
        return parser.parse(source.encode())

    return _parse


class TestFunctionExtraction:
    def test_extracts_function(self, extractor, parse_rs):
        source = """
pub fn validate_email(email: &str) -> bool {
    email.contains('@')
}

fn internal_helper() -> u32 {
    42
}
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/utils.rs")

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) == 2

        pub_fn = [n for n in func_nodes if n.name == "validate_email"]
        assert len(pub_fn) == 1
        assert pub_fn[0].visibility == "public"
        assert pub_fn[0].is_exported

        priv_fn = [n for n in func_nodes if n.name == "internal_helper"]
        assert len(priv_fn) == 1
        assert priv_fn[0].visibility == "private"


class TestStructExtraction:
    def test_extracts_struct(self, extractor, parse_rs):
        source = """
pub struct User {
    pub id: u64,
    pub name: String,
    email: String,
}
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/models.rs")

        struct_nodes = [n for n in nodes if n.kind == NodeKind.STRUCT]
        assert len(struct_nodes) == 1
        assert struct_nodes[0].name == "User"
        assert struct_nodes[0].is_exported


class TestEnumExtraction:
    def test_extracts_enum(self, extractor, parse_rs):
        source = """
pub enum UserRole {
    Admin,
    User,
    Moderator,
}
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/models.rs")

        enum_nodes = [n for n in nodes if n.kind == NodeKind.ENUM]
        assert len(enum_nodes) == 1
        assert enum_nodes[0].name == "UserRole"


class TestTraitExtraction:
    def test_extracts_trait(self, extractor, parse_rs):
        source = """
pub trait Repository {
    fn save(&self, name: &str) -> Result<User, Error>;
    fn find_by_id(&self, id: u64) -> Option<User>;
}
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/traits.rs")

        trait_nodes = [n for n in nodes if n.kind == NodeKind.TRAIT]
        assert len(trait_nodes) == 1
        assert trait_nodes[0].name == "Repository"


class TestImplExtraction:
    def test_extracts_impl_methods(self, extractor, parse_rs):
        source = """
pub struct UserService {
    repo: Box<dyn Repository>,
}

impl UserService {
    pub fn new(repo: Box<dyn Repository>) -> Self {
        Self { repo }
    }

    pub fn create_user(&self, name: &str) -> Result<User, Error> {
        self.repo.save(name)
    }
}
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/service.rs")

        struct_nodes = [n for n in nodes if n.kind == NodeKind.STRUCT]
        assert len(struct_nodes) == 1

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) >= 2
        fn_names = {n.name for n in func_nodes}
        assert "new" in fn_names
        assert "create_user" in fn_names

        # OWNS edges from struct to impl methods
        owns_edges = [e for e in edges if e.kind == EdgeKind.OWNS]
        assert len(owns_edges) >= 2

    def test_extracts_trait_impl(self, extractor, parse_rs):
        source = """
pub struct SqliteRepo;

impl Repository for SqliteRepo {
    fn save(&self, name: &str) -> Result<User, Error> {
        todo!()
    }
}
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/repo.rs")

        impl_edges = [e for e in edges if e.kind == EdgeKind.IMPLEMENTS]
        assert len(impl_edges) == 1
        assert impl_edges[0].dst_name == "Repository"


class TestUseExtraction:
    def test_extracts_use_statements(self, extractor, parse_rs):
        source = """
use std::io::Read;
use crate::models::User;
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main.rs")

        import_edges = [e for e in edges if e.kind == EdgeKind.IMPORTS]
        imported_names = {e.dst_name for e in import_edges}
        assert "Read" in imported_names
        assert "User" in imported_names

    def test_extracts_grouped_use(self, extractor, parse_rs):
        source = """
use std::{io, fmt};
"""
        tree = parse_rs(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main.rs")

        import_edges = [e for e in edges if e.kind == EdgeKind.IMPORTS]
        imported_names = {e.dst_name for e in import_edges}
        assert "io" in imported_names
        assert "fmt" in imported_names
