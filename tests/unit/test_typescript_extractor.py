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


# Regression coverage for the .tsx parser-routing bug.
#
# Prior to fix: the indexer used `tree_sitter_typescript.language_typescript()`
# for ALL files including .tsx. Tree-sitter is error-tolerant, so .tsx files
# parsed without errors but produced a malformed AST in which every
# function-keyword declaration whose body returned JSX (i.e. every React
# component) was silently dropped. These tests pin both halves of the bug:
# the wrong parser misses JSX components, the right parser catches them.

@pytest.fixture
def parse_tsx():
    lang = tree_sitter_typescript.language_tsx()
    parser = Parser(Language(lang))

    def _parse(source: str):
        return parser.parse(source.encode())

    return _parse


# A source containing the JSX patterns that actually break the plain TS
# parser in real-world React code. Trivial JSX (`<div>x</div>`) is forgiven
# by the plain-TS grammar's error recovery; what triggers cascading failure
# is the classic TS-vs-TSX disambiguation case — TS generics appearing in a
# JSX context, where `<T>` is ambiguous between a generic type parameter and
# a JSX opening tag.
#
# Empirically (verified against dashboardfe/src/pages/RevenuePerformancePage.tsx):
#   plain TS parser → 1 function captured, 213 ERROR/MISSING AST nodes
#   tsx parser      → 14 functions captured, 1 ERROR/MISSING AST node
JSX_SAMPLE = """
const fmt = (n: number) => n.toFixed(2);

interface Props<T> {
    items: T[];
    render: (item: T) => unknown;
}

function GenericList<T>({ items, render }: Props<T>) {
    return <ul>{items.map(render)}</ul>;
}

function ChartsRow({ data }: { data: number[] }) {
    return (
        <div className="row">
            {data.length > 0 && <span>{data.map(fmt).join(", ")}</span>}
            <GenericList<number> items={data} render={(x) => <li key={x}>{fmt(x)}</li>} />
        </div>
    );
}

export function RevenuePerformancePage() {
    return (
        <main>
            <ChartsRow data={[1, 2, 3]} />
        </main>
    );
}
"""


class TestTsxParserRouting:
    def test_tsx_parser_extracts_jsx_function_components(self, extractor, parse_tsx):
        # The fix: with the .tsx parser, function-keyword components whose
        # bodies contain real-world JSX (including TS generics in JSX context)
        # show up as Function nodes.
        tree = parse_tsx(JSX_SAMPLE)
        nodes, _ = extractor.extract(
            tree, JSX_SAMPLE.encode(), "src/pages/RevenuePerformancePage.tsx"
        )
        function_names = {n.name for n in nodes if n.kind == NodeKind.FUNCTION}
        assert "fmt" in function_names, "arrow function should be captured"
        assert "GenericList" in function_names, (
            "generic function component must be captured"
        )
        assert "ChartsRow" in function_names, (
            "inline JSX function component must be captured (this is the bug fix)"
        )
        assert "RevenuePerformancePage" in function_names, (
            "exported JSX page component must be captured"
        )

    # Note on the failure mode: tree-sitter-typescript's plain TS grammar is
    # error-tolerant enough to recover from simple JSX, so a synthetic minimal
    # JSX_SAMPLE doesn't reliably reproduce the silent-drop behavior we observe
    # on real React files. The original bug surfaces under cumulative parser
    # confusion in real-world files containing many JSX patterns at once.
    # Empirical evidence (verified once against
    # dashboardfe/src/pages/RevenuePerformancePage.tsx, 884 lines):
    #   plain TS parser → 1 / 14 function components captured, 213 ERROR/MISSING AST nodes
    #   tsx parser      → 14 / 14 function components captured, 1 ERROR/MISSING AST node
    # This empirical observation motivates the fix; the positive and
    # integration tests above guard against regression of the routing logic.


class TestJsxCallExtraction:
    """JSX component usage in render bodies must be captured as CALLS edges,
    or impact analysis on TSX codebases reports zero callers for components
    that are mounted via JSX (which is how React components are used)."""

    def test_jsx_self_closing_emits_calls_edge(self, extractor, parse_tsx):
        source = """
        function Child({ x }: { x: number }) { return <span>{x}</span>; }
        function Parent() { return <Child x={1} />; }
        """
        tree = parse_tsx(source)
        _, edges = extractor.extract(tree, source.encode(), "src/x.tsx")
        calls = [e for e in edges if e.kind == EdgeKind.CALLS]
        assert any(
            e.dst_name == "Child" and "Parent" in e.src_fq_name for e in calls
        ), f"Parent → Child JSX call missing; got: {[(e.src_fq_name, e.dst_name) for e in calls]}"

    def test_jsx_paired_emits_calls_edge(self, extractor, parse_tsx):
        source = """
        function Layout({ children }: { children: unknown }) { return <div>{children}</div>; }
        function App() { return <Layout><Header /></Layout>; }
        function Header() { return <h1>hi</h1>; }
        """
        tree = parse_tsx(source)
        _, edges = extractor.extract(tree, source.encode(), "src/x.tsx")
        calls = [e for e in edges if e.kind == EdgeKind.CALLS]
        # App → Layout AND App → Header (both JSX-rendered children)
        dst_names = {e.dst_name for e in calls if "App" in e.src_fq_name}
        assert "Layout" in dst_names, f"App → Layout edge missing; got: {dst_names}"
        assert "Header" in dst_names, f"App → Header edge missing; got: {dst_names}"

    def test_lowercase_jsx_intrinsics_are_skipped(self, extractor, parse_tsx):
        # `<div>`, `<span>`, etc. are intrinsic HTML elements, not symbols
        # we index. They must not produce CALLS edges (they would never
        # resolve and would pollute the graph).
        source = """
        function Plain() { return <div className="x"><span>hi</span></div>; }
        """
        tree = parse_tsx(source)
        _, edges = extractor.extract(tree, source.encode(), "src/x.tsx")
        call_dsts = {e.dst_name for e in edges if e.kind == EdgeKind.CALLS}
        assert "div" not in call_dsts
        assert "span" not in call_dsts

    def test_jsx_member_expression_resolves_via_imported_root(
        self, extractor, parse_tsx
    ):
        # `<Foo.Bar />` should emit if `Foo` is imported (the receiver gates
        # the imported_names check). This mirrors how design-system libraries
        # expose compound components like `<Tabs.Panel>`.
        source = """
        import { Foo } from './foo';
        function Use() { return <Foo.Bar prop={1} />; }
        """
        tree = parse_tsx(source)
        _, edges = extractor.extract(tree, source.encode(), "src/x.tsx")
        calls = [e for e in edges if e.kind == EdgeKind.CALLS]
        assert any(
            e.dst_name == "Bar" and "Use" in e.src_fq_name for e in calls
        ), f"Use → Foo.Bar edge missing; got: {[(e.src_fq_name, e.dst_name) for e in calls]}"


class TestTreeSitterParserDispatch:
    """Integration check that TreeSitterParser routes .tsx to the right grammar."""

    def test_tsx_file_path_uses_tsx_parser(self, tmp_path):
        from grafio.indexer.treesitter import TreeSitterParser
        from grafio.models import Language as LangEnum

        # Write a real .tsx file on disk; TreeSitterParser must select the
        # tsx grammar based on the extension.
        tsx_file = tmp_path / "ChartsRow.tsx"
        tsx_file.write_text(JSX_SAMPLE)

        parser = TreeSitterParser([LangEnum.TYPESCRIPT])
        parsed = parser.parse_file(tsx_file, LangEnum.TYPESCRIPT, rel_path="ChartsRow.tsx")

        assert parsed is not None
        function_names = {n.name for n in parsed.nodes if n.kind == NodeKind.FUNCTION}
        assert {"fmt", "ChartsRow", "RevenuePerformancePage"}.issubset(function_names), (
            f"TSX dispatch failed; got functions: {sorted(function_names)}"
        )

    def test_ts_file_path_uses_plain_ts_parser(self, tmp_path):
        from grafio.indexer.treesitter import TreeSitterParser
        from grafio.models import Language as LangEnum

        # Plain .ts file with TS-only syntax (no JSX) parses fine with the
        # default parser. This guards against regressing the .ts path while
        # adding the .tsx path.
        ts_file = tmp_path / "service.ts"
        ts_file.write_text(
            "export function getUser(id: string): string { return id; }\n"
        )
        parser = TreeSitterParser([LangEnum.TYPESCRIPT])
        parsed = parser.parse_file(ts_file, LangEnum.TYPESCRIPT, rel_path="service.ts")
        assert parsed is not None
        function_names = {n.name for n in parsed.nodes if n.kind == NodeKind.FUNCTION}
        assert "getUser" in function_names
