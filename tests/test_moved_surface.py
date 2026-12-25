"""Stage 11: what a person and an assistant meet on the site once every store has switched. The pilot's three
functions are gone from the list and refused by name, the home page counts what is offered, and the privacy page's
import numbers are the code's own. Synthetic data only; no network; in-process clients only."""

import html
import re
from datetime import timedelta

import pytest

from app import mcp_server, web
from app.services import import_file, import_parts, import_shapes
from tests.conftest import rpc
from tests.test_rebirth_activity_surfaces import listed
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

PILOT = {"review_context": {"job": "timeline"}, "query_context": {"queries": [{"area": "food"}]},
         "record_precision": {"kind": "ambiguous", "on": "2026-12-17", "kg": 90, "key": "gone-key-0001"}}
OPERATOR = dict(operator_name="Asha Example", operator_city="Testpur", operator_state="Teststate",
                contact_email="operator@example.test")


def words(page: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def test_the_pilots_three_are_neither_listed_nor_answered(site):
    client, token, _, _ = site
    tools = listed(client, token)
    assert set(tools) == set(mcp_server.NEEDS) | set(mcp_server.FIGURES_READS) and not set(PILOT) & set(tools)
    unknown = rpc(client, "tools/call", {"name": "no_such_function", "arguments": {}}, token=token).json()
    for name, sent in PILOT.items():
        answer = rpc(client, "tools/call", {"name": name, "arguments": sent}, token=token).json()
        same = str(answer).replace(name, "no_such_function").replace(str(answer["id"]), str(unknown["id"]))
        assert same == str(unknown), answer  # as any name Spotter does not have


def test_the_home_page_counts_the_functions_offered(site, monkeypatch):
    client, token, _, _ = site
    offered = len(listed(client, token))
    assert web.function_count() == offered == web.FUNCTION_COUNT + 1
    assert f"{offered} functions your assistant can call" in words(client.get("/").text)


@pytest.mark.old_side
def test_before_the_move_the_count_is_the_old_one(web_client):
    assert web.function_count() == web.FUNCTION_COUNT
    assert f"{web.FUNCTION_COUNT} functions your assistant can call" in words(web_client().get("/").text)


@pytest.mark.parametrize("module, name, value, said", [
    (import_file, "ROWS_LIFE", timedelta(hours=987), "after 987 hours if you do not say yes"),
    (import_parts, "REVIEW_DAYS", 987, "waits up to 987 days"),
    (import_shapes, "THRESHOLD", 987, "When 987 or more accounts")])
def test_the_privacy_pages_import_numbers_follow_the_code(web_client, monkeypatch, module, name, value, said):
    client = web_client(**OPERATOR)
    assert said not in words(client.get("/privacy").text)
    monkeypatch.setattr(module, name, value)
    assert said in words(client.get("/privacy").text)
