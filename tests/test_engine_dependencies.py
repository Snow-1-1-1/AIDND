"""Guard the engine's import boundary independently of Python's module cache."""
import ast
from graphlib import TopologicalSorter
from pathlib import Path
import unittest

import engine


class EngineDependencies(unittest.TestCase):
    def test_eager_domain_imports_form_a_dag(self):
        modules = {}
        for path in Path(engine.__file__).parent.glob("*.py"):
            deps = set()
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for node in tree.body:
                if isinstance(node, ast.ImportFrom):
                    if node.module == "engine":
                        deps.update(alias.name for alias in node.names)
                    elif (node.module or "").startswith("engine."):
                        deps.add(node.module.split(".")[1])
                elif isinstance(node, ast.Import):
                    deps.update(alias.name.split(".")[1] for alias in node.names
                                if alias.name.startswith("engine."))
            if path.stem != "rules":
                self.assertNotIn("rules", deps, path.name)
            modules[path.stem] = deps
        self.assertEqual(set(TopologicalSorter(modules).static_order()), set(modules))
