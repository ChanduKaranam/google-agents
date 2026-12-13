"""The Cloud Run server file (deploy/main.py) only uses names the package really has, so a clean-up cannot break a deploy."""
import ast
import importlib
from pathlib import Path

import pytest

pytest.importorskip("google.adk")

MAIN = Path(__file__).resolve().parents[2] / "deploy" / "main.py"


def test_every_name_the_server_takes_from_the_package_exists():
    tree = ast.parse(MAIN.read_text())
    modules = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module.startswith("timetable_builder"):
            for alias in node.names:
                module = importlib.import_module(node.module)
                assert hasattr(module, alias.name), f"{node.module}.{alias.name}"
                modules[alias.asname or alias.name] = getattr(module, alias.name)
    used = [(n.value.id, n.attr) for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
            and n.value.id in modules]
    assert used and all(hasattr(modules[m], attr) for m, attr in used), used
