from __future__ import annotations

import pytest
import tree_sitter_typescript
from tree_sitter import Language, Parser

from grafio.indexer.languages.typescript import TypeScriptExtractor
from grafio.models import EdgeKind, NodeKind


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


class TestClassExtraction:
    def test_extracts_class_with_methods(self, extractor, parse_ts):
        source = """
        export class OrderService {
            constructor(private repo: OrderRepository) {}

            async createOrder(dto: CreateOrderDto): Promise<Order> {
                const order = await this.repo.save(dto);
                return order;
            }

            getOrder(id: string): Order {
                return this.repo.findById(id);
            }
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/services/OrderService.ts")

        class_nodes = [n for n in nodes if n.kind == NodeKind.CLASS]
        assert len(class_nodes) == 1
        assert class_nodes[0].name == "OrderService"
        assert class_nodes[0].is_exported

        method_nodes = [n for n in nodes if n.kind == NodeKind.METHOD]
        assert len(method_nodes) >= 2
        method_names = {n.name for n in method_nodes}
        assert "createOrder" in method_names
        assert "getOrder" in method_names

        owns_edges = [e for e in edges if e.kind == EdgeKind.OWNS]
        assert len(owns_edges) >= 2

    def test_extracts_extends(self, extractor, parse_ts):
        source = """
        class Dog extends Animal {
            bark(): void {}
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/models/Dog.ts")

        extends_edges = [e for e in edges if e.kind == EdgeKind.EXTENDS]
        assert len(extends_edges) == 1
        assert extends_edges[0].dst_name == "Animal"

    def test_extracts_implements(self, extractor, parse_ts):
        source = """
        class UserRepo implements Repository {
            findById(id: string): User { return {} as User; }
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/repos/UserRepo.ts")

        impl_edges = [e for e in edges if e.kind == EdgeKind.IMPLEMENTS]
        assert len(impl_edges) == 1
        assert impl_edges[0].dst_name == "Repository"

    def test_extracts_extends_and_implements(self, extractor, parse_ts):
        source = """
        class Dog extends Animal implements Pet {
            name: string;
            bark(): void {}
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/models/Dog.ts")

        extends_edges = [e for e in edges if e.kind == EdgeKind.EXTENDS]
        impl_edges = [e for e in edges if e.kind == EdgeKind.IMPLEMENTS]
        assert len(extends_edges) == 1
        assert len(impl_edges) == 1


class TestFunctionExtraction:
    def test_extracts_function(self, extractor, parse_ts):
        source = """
        export function validateEmail(email: string): boolean {
            return email.includes("@");
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/utils/validate.ts")

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) == 1
        assert func_nodes[0].name == "validateEmail"
        assert func_nodes[0].is_exported

    def test_extracts_arrow_function(self, extractor, parse_ts):
        source = """
        export const formatName = (name: string): string => {
            return name.trim();
        };
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/utils/format.ts")

        func_nodes = [n for n in nodes if n.kind == NodeKind.FUNCTION]
        assert len(func_nodes) == 1
        assert func_nodes[0].name == "formatName"
        assert func_nodes[0].is_exported


class TestImportExtraction:
    def test_extracts_named_imports(self, extractor, parse_ts):
        source = """
        import { OrderRepository } from "./OrderRepository";
        import { Order, CreateOrderDto } from "../models/Order";
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/services/OrderService.ts")

        import_edges = [e for e in edges if e.kind == EdgeKind.IMPORTS]
        assert len(import_edges) >= 3
        imported_names = {e.dst_name for e in import_edges}
        assert "OrderRepository" in imported_names
        assert "Order" in imported_names
        assert "CreateOrderDto" in imported_names


class TestInterfaceAndEnum:
    def test_extracts_interface(self, extractor, parse_ts):
        source = """
        export interface IUserService {
            createUser(dto: CreateUserDto): Promise<User>;
            getUser(id: string): Promise<User>;
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/interfaces.ts")

        iface_nodes = [n for n in nodes if n.kind == NodeKind.INTERFACE]
        assert len(iface_nodes) == 1
        assert iface_nodes[0].name == "IUserService"

    def test_extracts_enum(self, extractor, parse_ts):
        source = """
        export enum UserRole {
            ADMIN = "admin",
            USER = "user"
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/models/UserRole.ts")

        enum_nodes = [n for n in nodes if n.kind == NodeKind.ENUM]
        assert len(enum_nodes) == 1
        assert enum_nodes[0].name == "UserRole"

    def test_extracts_type_alias(self, extractor, parse_ts):
        source = """
        export type UserWithRole = User & { role: UserRole };
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/types.ts")

        ta_nodes = [n for n in nodes if n.kind == NodeKind.TYPE_ALIAS]
        assert len(ta_nodes) == 1
        assert ta_nodes[0].name == "UserWithRole"


class TestCallExtraction:
    def test_extracts_calls(self, extractor, parse_ts):
        source = """
        function processOrder(id: string) {
            const order = getOrder(id);
            validateOrder(order);
            return order;
        }
        """
        tree = parse_ts(source)
        nodes, edges = extractor.extract(tree, source.encode(), "src/process.ts")

        call_edges = [e for e in edges if e.kind == EdgeKind.CALLS]
        callee_names = {e.dst_name for e in call_edges}
        assert "getOrder" in callee_names
        assert "validateOrder" in callee_names


class TestTestDetection:
    def test_detects_test_file(self, extractor, parse_ts):
        source = """
        function testCreateOrder() {}
        """
        tree = parse_ts(source)
        nodes, _ = extractor.extract(tree, source.encode(), "src/services/OrderService.test.ts")
        assert all(n.is_test for n in nodes)

    def test_detects_spec_file(self, extractor, parse_ts):
        source = """
        function verifyUser() {}
        """
        tree = parse_ts(source)
        nodes, _ = extractor.extract(tree, source.encode(), "src/services/UserService.spec.ts")
        assert all(n.is_test for n in nodes)
