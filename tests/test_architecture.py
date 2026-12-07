"""Import contracts include function-local imports and facade module identities."""
import ast
from graphlib import TopologicalSorter
from importlib import import_module
from importlib.util import resolve_name
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAYERS = ("books", "llm", "engine", "adventures", "storage", "view", "builder", "dm", "app")
ALLOWED = {
    "books": set(), "llm": set(), "engine": {"books"},
    "adventures": {"books", "engine"}, "storage": {"books", "engine"},
    "view": {"books", "engine", "storage"},
    "builder": {"books", "llm", "engine", "storage", "view"},
    "dm": set(LAYERS[:7]), "app": set(LAYERS[:8]),
}


def imports(path):
    package = ".".join(path.relative_to(ROOT).parent.parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            yield base
            yield from (base + "." + alias.name for alias in node.names)
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            fn = node.func
            if getattr(fn, "id", None) in {"__import__", "import_module"} or getattr(fn, "attr", None) == "import_module":
                if isinstance(node.args[0].value, str):
                    yield resolve_name(node.args[0].value, package)


class ArchitectureTests(unittest.TestCase):
    def test_package_dependencies_only_point_downward(self):
        packages = {}
        internal = {}
        for layer in LAYERS:
            paths = [ROOT / "app.py"] if layer == "app" else list((ROOT / layer).rglob("*.py"))
            self.assertTrue(paths, layer)
            for path in paths:
                module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
                deps = set(imports(path))
                cross = ({d.split(".")[0] for d in deps} & set(LAYERS)) - {layer}
                self.assertFalse(cross - ALLOWED[layer], f"{module} imports {cross - ALLOWED[layer]}")
                packages.setdefault(layer, set()).update(cross)
                if layer in {"storage", "view", "builder", "dm"}:
                    internal[module] = {d for d in deps if d.startswith(layer + ".")}
        tuple(TopologicalSorter(packages).static_order())
        tuple(TopologicalSorter({k: v & internal.keys() for k, v in internal.items()}).static_order())

    def test_legacy_names_share_the_canonical_module(self):
        for layer, names in {
            "llm": ["deepseek"], "storage": ["persistence"],
            "view": ["projection", "player_catalog", "player_journal", "reference_service"],
            "builder": ["quick_build", "build_facts", "growth_drafts", "growth_options", "growth_pending"],
        }.items():
            for name in names:
                with self.subTest(module=name):
                    self.assertIs(import_module("dm." + name), import_module(layer + "." + name))
