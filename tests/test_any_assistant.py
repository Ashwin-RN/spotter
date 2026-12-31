"""Any assistant may read Spotter, so no text it is given names the maker of one. The names inside the data stay (claude_can,
claude_estimate, logged_by's claude): they are in small letters, and no word of a sentence. The pages for a person who picks an app
do name the apps (app/site_apps.py and the public pages)."""
import ast
import re

import pytest

from app import agent_text, config
from tests.test_short_list import full, given, page, server, texts, told  # noqa: F401 - fixtures

MAKERS = re.compile(r"\b(Claude|Anthropic|ChatGPT|OpenAI|Gemini)\b")
NAMES_THE_APPS = {"site_apps.py"}  # the steps of /setup, one app at a time
FILES = sorted(path for path in (config.ROOT / "app").rglob("*.py") if path.name not in NAMES_THE_APPS)


def said(source: str) -> list[str]:
    """Every text of a module that is no docstring: what an answer, a refusal, a page or the download can say."""
    tree = ast.parse(source)
    notes = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)}
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in notes]


def test_the_opening_text_the_list_and_every_page_name_no_maker(told):  # noqa: F811
    assert [(where, found[0]) for where, text in told.items() if (found := MAKERS.search(text))] == []


def test_no_function_in_full_names_one(full):  # noqa: F811
    assert [name for name, tool in full.items()
            if any(MAKERS.search(text) for text in texts(tool.model_dump(mode="json", by_alias=True)))] == []


def test_the_page_on_what_spotter_can_and_cannot_tell_names_none():
    assert [line for line in agent_text.CAN_AND_CANT.read_text(encoding="utf-8").splitlines() if MAKERS.search(line)] == []


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.relative_to(config.ROOT / "app").as_posix())
def test_no_answer_refusal_or_line_of_the_download_names_one(path):
    assert [text for text in said(path.read_text(encoding="utf-8")) if MAKERS.search(text)] == []


def test_the_check_sees_a_text_and_passes_a_docstring_and_the_names_in_the_data():
    assert [text for text in said('"""Claude."""\nA = "claude_can"\nB = f"{A} is Claude\'s"') if MAKERS.search(text)] == [" is Claude's"]
