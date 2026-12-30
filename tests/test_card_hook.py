"""The logging card through the MCP endpoint: its address on the functions that log and correct, its page, and its figures beside the
answer and never in it. Synthetic data; no network."""
from datetime import timedelta

import pytest

from app import cards as page
from app import services
from app.services import cards
from tests.conftest import claims, rpc, sign
from tests.test_rebirth_memory import ok, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

SQUAT = {"kind": "lifts", "parts": [{"movement": "squat", "weight_kg": 100, "reps": 5}] * 3}


@pytest.fixture
def ask(switched, web_client):
    """ask(cards=True) -> a function that sends one MCP method of a signed-in person, the clock moved a minute a call."""
    options, clock = switched

    def make(**more):
        client = web_client(**options, **more)
        sign_in(client)
        user = only_user()
        ok(services.update_settings(user.id, {"time_zone": "UTC"}, "web"))
        token = sign(claims(sub=user.subject), seed=False)

        def send(method, **params):
            clock[0] += timedelta(minutes=1)
            return rpc(client, method, params, token=token).json()["result"]
        return send
    return make


def test_the_functions_that_log_and_correct_name_the_card_s_address_and_no_other_does(ask):
    tools = {tool["name"]: tool.get("_meta") or {} for tool in ask(cards=True)("tools/list")["tools"]}
    assert {name: meta["ui"]["resourceUri"] for name, meta in tools.items() if "ui" in meta} == {
        **dict.fromkeys(("write_log", "edit_entry", "set_goal", "save_routine", "set_look"), page.ADDRESS), "get_figures": page.ANSWER_ADDRESS}
    assert tools["write_log"] == tools["edit_entry"] == {"ui": {"resourceUri": page.ADDRESS}, "ui/resourceUri": page.ADDRESS}


@pytest.mark.parametrize("uri", [page.ADDRESS, page.OLDER.format(build="0123456789")], ids=["today's", "an older build's"])
def test_the_address_answers_with_today_s_page(ask, uri):
    [held] = ask(cards=True)("resources/read", uri=uri)["contents"]
    assert held["text"] == page.PAGE and held["mimeType"] == "text/html;profile=mcp-app" and held["uri"] == uri


def test_the_figures_go_beside_the_answer_and_make_it_no_longer(ask):
    send = ask(cards=True)
    sent = {**SQUAT, "key": "the-same-call-1"}
    answer = send("tools/call", name="write_log", arguments=sent)
    [tile] = answer["_meta"][page.KEY]["tiles"]
    assert tile["figure"] == "100 kg" and tile["sets"]["text"] == "3 × 5 at 100 kg"
    assert tile["figure"] in answer["structuredContent"]["summary"] and tile["sets"]["text"] in answer["structuredContent"]["summary"]
    assert page.KEY not in answer["content"][0]["text"] and "tiles" not in answer["structuredContent"]
    again = send("tools/call", name="write_log", arguments=sent)
    assert again["_meta"][page.KEY]["lines"][0]["name"] == "Already logged: Back Squat"
    refused = send("tools/call", name="write_log", arguments={"kind": "lifts", "parts": [{"movement": "squat", "reps": -1}]})
    assert refused["isError"] and refused["_meta"][page.KEY]["lines"][0]["name"] == "One try did not go in"
    assert "_meta" not in send("tools/call", name="read_log", arguments={}) or page.KEY not in send(
        "tools/call", name="read_log", arguments={})["_meta"]


def test_a_card_that_fails_leaves_the_entry_saved_and_the_words_as_they_were(ask, monkeypatch):
    def broken(*args, **more):
        raise RuntimeError
    monkeypatch.setattr(cards._Card, "drawn", broken)
    answer = ask(cards=True)("tools/call", name="write_log", arguments=SQUAT)
    assert not answer.get("isError") and answer["structuredContent"]["summary"].startswith("Back Squat 3 × 5 at 100 kg")
    assert page.KEY not in (answer.get("_meta") or {})


def test_with_cards_off_nothing_of_them_is_sent(ask):
    send = ask(cards=False)
    assert not any("ui" in (tool.get("_meta") or {}) for tool in send("tools/list")["tools"])
    assert not any(held["uri"].startswith("ui:") for held in send("resources/list")["resources"])
    assert page.KEY not in (send("tools/call", name="write_log", arguments=SQUAT).get("_meta") or {})
