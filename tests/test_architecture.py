import ast
from pathlib import Path
import unittest


class ArchitectureTests(unittest.TestCase):
    def test_package_dependencies_only_point_downward(self):
        root=Path(__file__).resolve().parents[1]
        layers=["books","engine","adventures","dm","app"]
        for rank,layer in enumerate(layers):
            paths=[root/"app.py"] if layer=="app" else (root/layer).rglob("*.py")
            for path in paths:
                tree=ast.parse(path.read_text(encoding="utf-8-sig"))
                for node in ast.walk(tree):
                    names=([node.module or ""] if isinstance(node,ast.ImportFrom) else
                           [alias.name for alias in node.names] if isinstance(node,ast.Import) else [])
                    for name in names:
                        self.assertNotIn(name.split(".")[0], layers[rank+1:], f"{path}:{node.lineno} imports {name}")
