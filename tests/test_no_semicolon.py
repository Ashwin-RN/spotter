"""No ";" in the words Spotter sends that are ready to say: an assistant says them on as they stand, and a person reads a ";" as
clutter. Every string of app/services is read, so a new way of joining parts is seen too."""
import ast
from pathlib import Path

import pytest

SERVICES = sorted((Path(__file__).parent.parent / "app" / "services").glob("*.py"))
# What is not a sentence for the person: how a figure is worked out or a setting is filled in, told to the assistant alone, a
# list's sign in a file, and a pattern.
NOT_SAID = {"goals.py": {"GOALS_HOW"}, "progress.py": {"HOW", "CARDIO_HOW"}, "routines.py": {"HOW"}, "trends.py": None,
            "account.py": {"SETUP_FIRST"}, "fields.py": None, "export.py": None, "subjects.py": None, "import_parts.py": None}


def _strings(tree: ast.Module, skipped: set[str]):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) in skipped for t in node.targets):
            continue
        docs = {id(x.body[0].value) for x in ast.walk(node) if isinstance(
            x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and isinstance(x.body[0], ast.Expr)}
        yield from (x for x in ast.walk(node) if isinstance(x, ast.Constant) and isinstance(x.value, str) and id(x) not in docs
                    and not (isinstance(node, ast.Expr) and node.value is x))


@pytest.mark.parametrize("path", [x for x in SERVICES if NOT_SAID.get(x.name, set()) is not None], ids=lambda x: x.name)
def test_no_words_for_a_person_hold_a_semicolon(path):
    held = [(x.lineno, x.value) for x in _strings(ast.parse(path.read_text(encoding="utf-8")), NOT_SAID.get(path.name, set()))
            if ";" in x.value]
    assert held == []
