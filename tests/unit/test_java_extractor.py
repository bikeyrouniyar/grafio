from __future__ import annotations

import pytest
import tree_sitter_java
from tree_sitter import Language, Parser

from grafio.indexer.languages.java import JavaExtractor
from grafio.models import EdgeKind, NodeKind


@pytest.fixture
def extractor():
    return JavaExtractor()


@pytest.fixture
def parse_java():
    lang = tree_sitter_java.language()
    parser = Parser(Language(lang))

    def _parse(source: str):
        return parser.parse(source.encode())

    return _parse


class TestClassExtraction:
    def test_extracts_class_with_methods(self, extractor, parse_java):
        source = """
package com.example.service;

public class UserService {
    private final UserRepository repo;

    public UserService(UserRepository repo) {
        this.repo = repo;
    }

    public User createUser(String name, String email) {
        User user = new User(name, email);
        return repo.save(user);
    }

    public User getUser(Long id) {
        return repo.findById(id);
    }
}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(
            tree, source.encode(), "src/main/java/com/example/service/UserService.java"
        )

        class_nodes = [n for n in nodes if n.kind == NodeKind.CLASS]
        assert len(class_nodes) == 1
        assert class_nodes[0].name == "UserService"
        assert class_nodes[0].fq_name == "com.example.service.UserService"

        method_nodes = [n for n in nodes if n.kind == NodeKind.METHOD]
        method_names = {n.name for n in method_nodes}
        assert "UserService" in method_names  # constructor
        assert "createUser" in method_names
        assert "getUser" in method_names

    def test_extracts_extends(self, extractor, parse_java):
        source = """
public class AppException extends RuntimeException {
    public AppException(String message) {
        super(message);
    }
}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main/java/AppException.java")

        extends_edges = [e for e in edges if e.kind == EdgeKind.EXTENDS]
        assert len(extends_edges) >= 1
        assert extends_edges[0].dst_name == "RuntimeException"

    def test_extracts_implements(self, extractor, parse_java):
        source = """
public class UserServiceImpl implements UserService {
    public User getUser(Long id) {
        return null;
    }
}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(
            tree, source.encode(), "src/main/java/UserServiceImpl.java"
        )

        impl_edges = [e for e in edges if e.kind == EdgeKind.IMPLEMENTS]
        assert len(impl_edges) == 1
        assert impl_edges[0].dst_name == "UserService"


class TestInterfaceExtraction:
    def test_extracts_interface(self, extractor, parse_java):
        source = """
package com.example.service;

public interface UserService {
    User createUser(String name, String email);
    User getUser(Long id);
}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main/java/UserService.java")

        iface_nodes = [n for n in nodes if n.kind == NodeKind.INTERFACE]
        assert len(iface_nodes) == 1
        assert iface_nodes[0].name == "UserService"


class TestEnumExtraction:
    def test_extracts_enum(self, extractor, parse_java):
        source = """
public enum UserRole {
    ADMIN,
    USER,
    MODERATOR;
}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main/java/UserRole.java")

        enum_nodes = [n for n in nodes if n.kind == NodeKind.ENUM]
        assert len(enum_nodes) == 1
        assert enum_nodes[0].name == "UserRole"


class TestImportExtraction:
    def test_extracts_imports(self, extractor, parse_java):
        source = """
import java.util.List;
import java.util.Optional;
import com.example.model.User;

public class UserService {}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main/java/UserService.java")

        import_edges = [e for e in edges if e.kind == EdgeKind.IMPORTS]
        imported_names = {e.dst_name for e in import_edges}
        assert "List" in imported_names
        assert "Optional" in imported_names
        assert "User" in imported_names


class TestCallExtraction:
    def test_extracts_method_calls(self, extractor, parse_java):
        source = """
public class OrderProcessor {
    public void process(Long orderId) {
        Order order = orderRepo.findById(orderId);
        validator.validate(order);
        orderRepo.save(order);
    }
}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main/java/OrderProcessor.java")

        call_edges = [e for e in edges if e.kind == EdgeKind.CALLS]
        callee_names = {e.dst_name for e in call_edges}
        assert "findById" in callee_names
        assert "validate" in callee_names
        assert "save" in callee_names


class TestVisibility:
    def test_detects_visibility(self, extractor, parse_java):
        source = """
public class Foo {
    public void pubMethod() {}
    private void privMethod() {}
    protected void protMethod() {}
    void packageMethod() {}
}
"""
        tree = parse_java(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/main/java/Foo.java")

        methods = {n.name: n for n in nodes if n.kind == NodeKind.METHOD}
        assert methods["pubMethod"].visibility == "public"
        assert methods["privMethod"].visibility == "private"
        assert methods["protMethod"].visibility == "protected"
        assert methods["packageMethod"].visibility == "package"


class TestTestDetection:
    def test_detects_test_file(self, extractor, parse_java):
        source = """
public class UserServiceTest {
    public void testCreateUser() {}
}
"""
        tree = parse_java(source)
        nodes, _ = extractor.extract(tree, source.encode(), "src/test/java/UserServiceTest.java")

        class_nodes = [n for n in nodes if n.kind == NodeKind.CLASS]
        assert all(n.is_test for n in class_nodes)
