"""Each line of the list an app reads stands on its own: every input by name and type, made from the registration, and no word on how
to behave. Over every function and every kind there is, later ones too."""
import re

import pytest

from app import agent_text, log_shape, short_list
from app.services import meaning
from tests.test_day_facts import ago, ok, send  # noqa: F401 - fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_short_list import full, given, server  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

KINDS = (*log_shape.FOLDED_KINDS, "context")
# What tells an assistant to say, ask, offer or call something first. The order, not the word: "when they did not ask" is a fact.
ORDERS = re.compile(r"\b(ask (once|if|which|them|the person|first)|never ask|offer (it|once)|say (so|worth_saying|it)|save it unasked|"
                    r"send it only|(call|read|open|use) [\w' ]*(first|before)|before its first|(first|then) (call|find|read|send|ask)|"
                    r"one short line|do not retry)\b", re.I)


def nodes(node, path=""):
    """Every schema of an input inside this one, with where it stands."""
    yield path, node
    for name, held in node.get("properties", {}).items():
        yield from nodes(held, f"{path}.{name}")
    if isinstance(node.get("items"), dict):
        yield from nodes(node["items"], f"{path}[]")
    for one in node.get("anyOf", ()):
        yield from nodes(one, path)


def lines(given):  # noqa: F811
    return [(tool, short_list.ROWS[tool["name"]]) for tool in given]


def test_every_input_a_function_takes_is_in_its_line_with_its_types(given, full):  # noqa: F811
    for tool, row in lines(given):
        takes = full[short_list.registered(tool["name"])].input_schema.get("properties", {})
        shows = tool["inputSchema"].get("properties", {})
        inside = shows["details"].get("properties", {}) if short_list.rest_of(row, {"properties": takes}) else {}
        if not row.open:
            assert set(takes) == {*(set(shows) - {"details"}), *inside} | ({"details"} & set(takes)), tool["name"]
        for name, node in inside.items():
            types = {one.get("type", "object") for one in takes[name].get("anyOf", [takes[name]])} - {"null"}
            assert {one.get("type") for one in node.get("anyOf", [node])} == types, (tool["name"], name)


def test_every_kind_is_in_the_words_of_write_log_and_every_field_of_it_in_its_inputs(given):  # noqa: F811
    [tool] = [tool for tool in given if tool["name"] == "write_log"]
    item = tool["inputSchema"]["properties"]["items"]["items"]
    parts, details = item["properties"]["parts"]["items"]["properties"], item["properties"]["details"]["properties"]
    assert item["required"] == ["kind"] and tool["inputSchema"]["required"] == ["items"]
    for kind in KINDS:
        assert re.search(rf"^{kind}: ", tool["description"], re.M), kind
        page = agent_text.guide_answer({"topic": kind}, {"topic": kind})
        assert set(page.get("parts", {}).get("fields", {})) <= set(parts) and set(page["details"]["properties"]) <= set(details), kind


def test_a_field_said_as_a_number_or_a_yes_is_shown_as_one(given):  # noqa: F811
    [tool] = [tool for tool in given if tool["name"] == "write_log"]
    shown = dict(nodes(tool["inputSchema"], ""))
    at = ".items[].details."
    assert {name: shown[f"{at}{name}"]["type"] for name in ("effort", "attempts", "completed", "gear")} == {
        "effort": "number", "attempts": "integer", "completed": "boolean", "gear": "string"}
    assert shown[f"{at}follow"] and {"type": "boolean"} in dict(
        (path, node) for path, node in nodes(tool["inputSchema"]) if "anyOf" in node)[f"{at}follow"]["anyOf"]


def test_no_line_tells_the_assistant_how_to_behave(given):  # noqa: F811
    for tool, row in lines(given):
        if row.says is not None:
            words = [tool["description"], *(node.get("description", "") for _, node in nodes(tool["inputSchema"]))]
            assert [found.group() for text in words for found in ORDERS.finditer(text)] == [], tool["name"]


def test_the_orders_are_told_from_the_words_they_are_made_of():
    for order in ("Ask once for any other left out", "Save it unasked, and say so", "Read a function's page before its first use",
                  "offer it once", "Say worth_saying as written", "With neither, one short line", "first find what happened"):
        assert ORDERS.search(order), order
    assert not ORDERS.search("For talk, when they did not ask to see, compare or check a figure. Needs no earlier call.")


def test_no_input_of_a_line_holds_a_closed_list_of_words(given):  # noqa: F811
    for tool, row in lines(given):
        if row.shows is not None:
            assert [path for path, node in nodes(tool["inputSchema"]) if {"enum", "const"} & set(node)] == [], tool["name"]


def test_say_it_is_there_when_worth_saying_is_and_only_then(send):  # noqa: F811
    plain = ok(send("log", kind="cardio", date=ago(30), parts=[{"movement": "walk", "minutes": 20}]))
    ok(send("log", kind="lifts", date=ago(1), parts=[{"movement": "bench press", "weight_kg": 60, "reps": 5}]))
    best = ok(send("log", kind="lifts", parts=[{"movement": "bench press", "weight_kg": 70, "reps": 5}]))
    several = ok(send("log", items=[{"kind": "lifts", "date": day, "parts": [{"movement": "squat", "weight_kg": kg, "reps": 5}]}
                                    for day, kg in ((ago(2), 80), (ago(0), 90))]))
    assert best[meaning.WORTH_SAYING] and several[meaning.WORTH_SAYING]
    for out in (plain, best, several):
        assert out.get("say_it") == (agent_text.SAY_IT if meaning.WORTH_SAYING in out else None), out


@pytest.mark.parametrize("wrapped", [False, True])
def test_a_function_s_own_details_are_read_inside_the_details_its_line_shows(send, wrapped):  # noqa: F811
    run = ok(send("log", kind="cardio", parts=[{"movement": "run", "minutes": 30}]))
    entry = run.get("id") or run["ids"][0]
    own = {"effort": 7}
    out = ok(send("edit_entry", kind="cardio", entry_id=entry, revision=1, details={"notes": "hot", **({"details": own} if wrapped else own)}))
    assert "7" in str(out["after"]["details"]) and out["after"]["notes"] == "hot"
