"""What an area takes is asked once, before any read, and what the call log may write is read from the schemas and from the
table of entries (docs/contracts/data-on-request.md, trace.md decisions 5 and 6). Made-up data; no network; no clock but the
test's."""
import dataclasses

import pytest
from sqlalchemy import select

from app import calllog, db, mcp_server
from app.models import CallLog
from app.services import data, entries, fields
from tests.test_days_that_count import send  # noqa: F401 - a fixture
from tests.test_mcp import tool_list
from tests.test_pieces_areas import ago, switched  # noqa: F401 - a fixture among them
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import site  # noqa: F401 - a fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

AREAS = sorted(fields.AREAS)
FULL = ("food", "weigh_ins", "cardio", "lift_sets")  # those whose answer is long


# ================================================================ what an area takes

@pytest.fixture
def full(send, site):  # noqa: F811
    """get_data over 200 entries in each of these areas, more than one query of two is let have, refusals and all."""
    record = send.record
    for n in range(200):
        on = ago(n % 25)
        record.eat(on, 500, f"Rice and dal with a long name, bowl {n}")
        record.weigh(on, 80)
        record.cardio(on, "Outdoor Run", 30, 5)
        record.lift(on, ("Back Squat", 60, 5))
    record.save()
    client, token, *_ = site
    return lambda **arguments: call(client, token, "get_data", **arguments)


@pytest.mark.parametrize("area", FULL)
def test_a_refused_query_takes_no_rows_from_the_next(full, area):
    after = {"area": "weigh_ins", "fields": ["weight_kg"], "limit": 200}
    refused, answer = full(queries=[{"area": area, "limit": 200, "view": "markdown"}, after])["results"]
    assert (refused["error"], refused["message"]) == ("invalid_field", f"area {area} does not take view.")
    assert len(answer["result"]["rows"]) == 200


@pytest.mark.parametrize("area", [area for area in FULL if area != "weigh_ins"])
def test_a_refused_query_never_costs_the_others_their_answer(full, area):
    good = [{"area": "food", "limit": 100}, {"area": "food", "limit": 100, "fields": ["description"]}]
    out = full(queries=[{"area": area, "view": "markdown", "limit": 200}, *good])
    assert out["results"][0]["error"] == "invalid_field"
    assert [len(each["result"]["rows"]) for each in out["results"][1:]] == [100, 100]


@pytest.mark.parametrize("among", [False, True], ids=["alone", "one of several"])
def test_a_field_no_area_takes_is_refused_before_any_read(send, site, monkeypatch, among):  # noqa: F811
    read = []
    for name in AREAS:
        area = fields.AREAS[name]
        monkeypatch.setitem(fields.AREAS, name, dataclasses.replace(area, load=lambda *_, name=name: read.append(name) or []))
    client, token, *_ = site
    for name in AREAS:
        sent = {"area": name, "view": "markdown"}
        out = call(client, token, "get_data", **({"queries": [sent]} if among else sent))
        out = out["results"][0] if among else out
        assert out["message"] == f"area {name} does not take view." and out["field"] == "view", out
    assert read == []


def test_every_field_is_asked_of_and_every_problem_comes_back_at_once(send):  # noqa: F811
    for area in AREAS:
        out = data.get_data(send.uid, {"area": area, "view": "markdown", "zz": 1, "limit": 0})
        said = [err["message"] for err in out["errors"]]
        assert {f"area {area} does not take view.", f"area {area} does not take zz."} < set(said) and len(said) == 3
        assert data.get_data(send.uid, {"area": area, "view": "markdown"})["error"] == "invalid_field"


def test_a_field_left_blank_is_not_sent(send):  # noqa: F811
    """data.py: "A null or a blank text is left out"."""
    for area in AREAS:
        assert send("get_data", area=area, view=" ") == send("get_data", area=area)


# ================================================================ the names a row may hold

def every_name(schema):
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key == "properties" and isinstance(value, dict):
                yield from value
            yield from every_name(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from every_name(value)


def test_every_name_a_function_publishes_is_one_a_row_may_hold_and_no_other_is(site):  # noqa: F811
    client, token, *_ = site
    tools = [*listed(client, token).values(), *tool_list(client, token)]  # as registered, and as an app is given them
    assert calllog.known_names() == {name for tool in tools for name in every_name(tool["inputSchema"])}


def test_a_schema_is_read_to_its_end():
    inner = {"type": "object", "properties": {"deep": {"items": {"anyOf": [{"properties": {"deeper": {}}}]}}}}
    schema = {"properties": {"top": {"anyOf": [{"type": "null"}, inner]}, "row": {"$ref": "#/$defs/Row"}},
              "$defs": {"Row": {"properties": {"field": {"default": {"kept": 1}}}}}, "additionalProperties": False}
    assert mcp_server.names_in(schema) == {"top", "row", "field", "deep", "deeper"}
    assert mcp_server.names_in(schema, inside=False) == {"top", "row", "field"}


SAID = {"an answer to a question": ("bodyweight", {"action": "confirm", "proposal": "tok"}, "details{action,proposal} kind"),
        "an amount added": ("measurement", {"kind": "water_ml", "value": 500, "mode": "increment",
                                            "occurred_at": "2026-12-17T09:00:00+00:00"},
                            "details{kind,mode,occurred_at,value} kind"),
        "a size in inches": ("measurement", {"kind": "waist", "value": 33, "unit": "in"}, "details{kind,unit,value} kind")}


@pytest.mark.parametrize("name", SAID)
def test_a_log_s_row_names_the_details_that_were_sent(send, site, name):  # noqa: F811
    kind, details, want = SAID[name]
    client, token, *_ = site
    call(client, token, "log", kind=kind, details=details)
    with db.new_session() as s:
        assert s.scalar(select(CallLog.tried).order_by(CallLog.id.desc()).limit(1)) == want


# ================================================================ the kinds a row may say

@pytest.mark.parametrize("function", ["edit_entry", "delete_entry", "restore_entry"])
def test_a_change_s_row_says_every_kind_the_entries_are_read_by(function):
    for kind in (*entries._readable(), "context"):
        sent = {"kind": kind, "entry_id": 1}
        assert calllog.tried(function, sent) == f"entry_id kind={kind}"
        assert calllog.tried(function, {"items": [sent, sent]}) == f"items[2]{{entry_id,kind}} items.kind{{{kind}=2}}"


@pytest.mark.parametrize("word, table", [("lifts", "lift_session"), ("food", "food_entry"), ("cardio", "cardio_entry")])
def test_a_word_of_log_s_is_the_table_s_among_several_as_it_is_alone(word, table):
    assert calllog.tried("edit_entry", {"kind": word}) == f"kind={table}"
    assert calllog.tried("edit_entry", {"items": [{"kind": word}, {"kind": table}]}) == f"items[2]{{kind}} items.kind{{{table}=2}}"


def test_a_kind_added_to_the_table_is_written_with_no_change_here(monkeypatch):
    held = entries._readable()
    monkeypatch.setattr(entries, "_readable", lambda: {**held, "nap": held["day"]})
    assert calllog.tried("edit_entry", {"kind": "nap"}) == "kind=nap"
    assert calllog.tried("edit_entry", {"kind": "naps"}) == "kind"


def test_no_more_of_a_note_is_written_than_that_it_is_one():
    sent = {"kind": "Context", "entry_id": 7, "text": "No overhead pressing.", "note_kind": "constraint", "subject": "body"}
    assert calllog.tried("edit_entry", sent) == "entry_id kind=context note_kind subject text"
