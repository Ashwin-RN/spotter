"""The question card through the MCP endpoint: its address on get_figures, its page, and its figures beside the answer and never in
it. Synthetic data; no network."""
import pytest

from app import cards as page
from app.services import question_card
from tests.test_card_hook import SQUAT, ask  # noqa: F401 - fixture
from tests.test_rebirth_memory import switched  # noqa: F401 - fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

ASKED = {"show": ["lift:back-squat"]}


def figures(send, **more):
    return send("tools/call", name="get_figures", arguments={**ASKED, **more})


def test_get_figures_names_its_own_page_and_the_functions_that_log_theirs(ask):  # noqa: F811
    tools = {tool["name"]: tool.get("_meta") or {} for tool in ask(cards=True)("tools/list")["tools"]}
    named = {name: meta["ui"]["resourceUri"] for name, meta in tools.items() if "ui" in meta}
    assert named == {**dict.fromkeys(("write_log", "edit_entry", "set_goal", "save_routine", "set_look"), page.ADDRESS), "get_figures": page.ANSWER_ADDRESS}
    assert tools["get_figures"]["ui/resourceUri"] == page.ANSWER_ADDRESS


@pytest.mark.parametrize("uri", [page.ANSWER_ADDRESS, page.ANSWER_OLDER.format(build="0123456789")], ids=["today's", "an older build's"])
def test_the_address_answers_with_today_s_page(ask, uri):  # noqa: F811
    [held] = ask(cards=True)("resources/read", uri=uri)["contents"]
    assert held["text"] == page.ANSWER_PAGE and held["mimeType"] == "text/html;profile=mcp-app" and held["uri"] == uri


def test_the_figures_go_beside_the_answer_and_make_it_no_longer(ask):  # noqa: F811
    on, sent = ask(cards=True), {**SQUAT, "key": "the-same-call-1"}
    on("tools/call", name="write_log", arguments=sent)
    answer = figures(on)
    card = answer["_meta"][page.KEY]
    [part] = card["parts"]
    [one] = part["lines"]
    assert card["title"] and part["kind"] == "line" and one["points"] == []  # one session is its figure and its sets, and no line yet
    assert one["latest"][0] == "116.7 kg" and [(row["figure"], row["blocks"]) for row in one["sets"]] == [("100 kg", ["5", "5", "5"])]
    assert card["view"] == answer["structuredContent"]["links"]["view"]
    assert page.KEY not in answer["content"][0]["text"] and "parts" not in answer["structuredContent"]


def test_a_card_that_fails_or_a_refusal_leaves_the_words_as_they_were(ask, monkeypatch):  # noqa: F811
    send = ask(cards=True)
    send("tools/call", name="write_log", arguments=SQUAT)
    said = figures(send)["structuredContent"]
    assert send("tools/call", name="get_figures", arguments={"show": ["no such thing"]})["_meta"][page.KEY] == {"nothing": True}

    def broken(*args, **more):
        raise RuntimeError
    monkeypatch.setattr(question_card, "_part", broken)
    answer = figures(send)
    assert answer["structuredContent"]["results"] == said["results"] and page.KEY not in (answer.get("_meta") or {})


def test_with_cards_off_nothing_of_it_is_sent(ask):  # noqa: F811
    send = ask(cards=False)
    send("tools/call", name="write_log", arguments=SQUAT)
    assert not any("ui" in (tool.get("_meta") or {}) for tool in send("tools/list")["tools"])
    assert page.KEY not in (figures(send).get("_meta") or {})


def test_an_assistant_that_says_no_card_gets_the_same_answer_and_draws_nothing(ask):  # noqa: F811
    send = ask(cards=True)
    send("tools/call", name="write_log", arguments=SQUAT)
    with_one, without = figures(send), figures(send, card=False)
    assert without["_meta"][page.KEY] == {"nothing": True} != with_one["_meta"][page.KEY]
    assert without["structuredContent"] == with_one["structuredContent"] == figures(send, card=True)["structuredContent"]
