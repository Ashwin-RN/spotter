"""A field an assistant sends is used, or the answer names it as it was sent; and the call log holds each name a function
publishes, with the kind that was meant, refused or not. Every call goes through /mcp. Synthetic data; no network."""
import urllib.error

import pytest

from app import calllog, log_shape, mcp_server, services
from app.services import usda
from tests.test_calllog import rows
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_usda import Fake
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def send(site):  # noqa: F811
    http, token, uid, _ = site

    def one(function, **sent):
        return call(http, token, function, **sent)

    one.uid = uid
    return one


# ---------------------------------------------------------------- a field of two types

SETS = [{"exercise": "Deadlift", "weight": 100, "reps": 5}]


@pytest.mark.parametrize("function, sent, message", [
    ("import_entries", {"rows": [{"kind": "bodyweight", "date": "2026-11-01", "weight": [80]}], "weight_unit": "kg"},
     "Row 1: weight must be a number, not [80]."),
    ("import_entries", {"rows": [{"kind": "lift_session", "date": "2026-11-01", "sets": SETS, "source": {"id": [1]}}],
                        "weight_unit": "kg"}, "Row 1: id must be text, not [1]."),
    ("get_figures", {"show": [5]}, "show item 1 must be text, not 5."),
], ids=["a row's weight", "a source's id", "an item of show"])
def test_a_field_of_two_types_has_one_refusal_by_its_own_name(send, function, sent, message):
    out = send(function, **sent)
    assert (out["error"], out["message"]) == ("invalid_field", message) and len(out["errors"]) == 1


def test_the_failures_of_one_field_s_types_are_one_and_a_fault_inside_it_is_the_one_said():
    schema = {"properties": {"x": {"anyOf": [{"type": "string"}, {"$ref": "#/$defs/In"}, {"type": "null"}]},
                             "n": {"anyOf": [{"type": "integer"}, {"type": "null"}]}},
              "$defs": {"In": {"type": "object", "properties": {"id": {"type": "integer"}}}}}
    errors = [{"type": "string_type", "loc": ("x", "str")}, {"type": "int_type", "loc": ("x", "In", "id")},
              {"type": "int_type", "loc": ("n",)}]
    assert [e["loc"] for e in mcp_server._once_a_field(schema, errors)] == [("x", "id"), ("n",)]
    neither = [{"type": "string_type", "loc": ("x", "str")}, {"type": "model_type", "loc": ("x", "In")}]
    assert [e["loc"] for e in mcp_server._once_a_field(schema, neither)] == [("x",)]


# ---------------------------------------------------------------- used, or refused

@pytest.mark.parametrize("field, value", [("note_kind", "aim"), ("subject", "body"), ("body_region", "knee"),
                                          ("for_date", "2026-12-20"), ("until", "2026-12-20"), ("exercise", "Bench Press")])
def test_a_note_s_field_sent_for_a_weigh_in_changes_nothing(send, field, value):
    entry = send("log", kind="bodyweight", details={"kg": 80})
    out = send("edit_entry", kind="bodyweight", entry_id=entry["id"], revision=1, kg=81, **{field: value})
    assert out["error"] == "invalid_field"
    assert services.get_entry(send.uid, "bodyweight", entry["id"])["entry"]["kg"] == 80
    done = send("edit_entry", kind="bodyweight", entry_id=entry["id"], revision=1, kg=81, **{field: None})
    assert done["changed"] == ["kg"]  # a null is a field that was not sent


def test_an_edit_hands_on_every_field_its_schema_has_but_those_read_before_it():
    """From the function's own arguments: a field published later is handed on too."""
    given = {"kind": "bodyweight", "entry_id": 1, "items": None, "key": None, "weight": None, "distance": None,
             "sets": None, "kg": 80.0, "a_new_field": "x", "notes": None, "avg_hr": mcp_server.NOT_SENT, "until": None}
    assert mcp_server.edit_changes(given) == {"kg": 80.0, "a_new_field": "x", "notes": None}
    assert mcp_server.edit_changes({**given, "kind": "context"})["until"] is None


def test_view_is_refused_where_an_area_has_none_alone_and_among_queries(send):
    out = send("get_data", area="weigh_ins", view="markdown")
    assert (out["error"], out["message"]) == ("invalid_field", "area weigh_ins does not take view.")
    first, second, third = send("get_data", queries=[{"area": "weigh_ins"}, {"area": "weigh_ins", "view": "markdown"},
                                                     {"area": "zzz", "view": "markdown"}])["results"]
    assert first["result"]["area"] == "weigh_ins" and second["message"] == out["message"]
    assert "view" not in third["message"]  # the area's own refusal comes first


# ---------------------------------------------------------------- named as it was sent

@pytest.mark.parametrize("kind, field", [("measurement", "unit"), ("measurement", "mode"), ("measurement", "occurred_at"),
                                         ("bodyweight", "intent"), ("lifts", "session_id"), ("day", "state")])
def test_a_wrong_detail_is_named_with_the_details_it_was_sent_in(send, kind, field):
    parts = {"parts": [{"movement": "Back Squat", "weight_kg": 60, "reps": 5}]} if kind == "lifts" else {}
    good = {"measurement": {"kind": "waist", "value": 84}, "bodyweight": {"kg": 80}, "day": {"about": "food"}}.get(kind, {})
    out = send("log", kind=kind, details={**good, field: [1]}, **parts)
    assert out["error"] == "invalid_field"
    assert out["message"].startswith(f"details.{field} must be ") and out["fix"].startswith(f"Give details.{field} ")


def test_a_plain_word_that_is_a_field_s_name_too_stays_a_word():
    said = log_shape.said("mode 'x' is not a mode. Send unit in for a number said in inches.", "measurement")
    assert said == "details.mode 'x' is not a mode. Send details.unit in for a number said in inches."
    assert log_shape.said("This proposal is no longer available.", "bodyweight") == "This proposal is no longer available."


def test_a_body_size_in_inches_goes_in_as_its_refusal_says(send):
    fix = log_shape.route({"kind": "measurement", "details": {"kind": "waist", "value": 33, "units": "in"}}).refusal["fix"]
    assert fix.endswith("Send details.unit in for a number said in inches.")
    out = send("log", kind="measurement", details={"kind": "waist", "value": 33, "unit": "in"})
    assert services.get_entry(send.uid, "measurement", out["id"])["entry"]["value"] == 83.82
    edit = send("edit_entry", kind="measurement", entry_id=out["id"], revision=1, value=34, unit="in")
    assert "send write_log for that day with details.unit in: it takes the place of the value there" in edit["fix"]
    again = send("log", kind="measurement", details={"kind": "waist", "value": 34, "unit": "in"})
    assert again["replaced"]


# ---------------------------------------------------------------- what the call log keeps

def test_the_names_known_are_those_of_the_functions_on_offer_and_of_no_page(send):
    assert {"revision", "queries", "view", "over", "context", "plan", "state", "token"} <= calllog.known_names()
    assert not {"by", "drawn_at"} & calllog.known_names() and {"mode", "proposal"} <= calllog.known_names()
    assert calllog.tried("log_bodyweight", {"kg": 80, "mode": "reading"}) == "kg mode"
    assert calllog.tried("log_bodyweight", {"kg": 80, "mode": "reading"}, page=True) == "kg"


REFUSED = {  # what was sent, and what its row says it was about
    "a key log has not": ({"kind": "bodyweight", "details": {"kg": 80}, "zz": 1}, "kind=bodyweight word=bodyweight"),
    "a detail its kind has not": ({"kind": "waist", "details": {"value": 80, "zz": 1}}, None),
    "a value of the wrong type": ({"kind": "bodyweight", "details": {"kg": [80]}}, "kind=bodyweight word=bodyweight"),
    "no kind Spotter has": ({"kind": "zz-top-secret"}, "kind=none word=other"),
}


@pytest.mark.parametrize("sent, notes", REFUSED.values(), ids=list(REFUSED))
def test_a_log_refused_before_its_work_says_its_kind_and_word(send, sent, notes):
    out = send("log", **sent)
    [row] = rows()
    assert "error" in out and row.outcome == "refused" and "zz" not in (row.notes or "") + (row.tried or "")
    assert row.notes.startswith("kind=measurement word=") if notes is None else row.notes == notes


def test_a_log_that_waits_on_a_food_database_that_is_down_says_its_kind(send, monkeypatch):
    monkeypatch.setattr(usda, "urlopen", Fake(urllib.error.URLError("no route")))
    out = send("log", kind="food", details={"entries": [{"usda_fdc_id": 1, "grams": 100}]})
    assert "error" in out and "kind=food word=food" in rows()[-1].notes


def test_a_log_of_several_and_a_note_of_the_person_s_say_no_more_than_that(send):
    send("log", items=[{"kind": "bodyweight", "details": {"kg": 80}}])
    assert "word=" not in (rows()[-1].notes or "")
    send("log", kind="context", details={"text": "sore knee", "note_kind": "zz"})
    assert rows()[-1].notes == "kind=context"
