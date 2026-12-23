"""What an assistant sees and what it is told of a private note (contract calls, T6 and T11), and get_figures as it is
published: a surface with a store not switched refuses the new fields in today's words; every field has words; with Keep
off every shape of a note call answers the same bytes; what a call was sent and what it means are two values, and the
key goes with the first. Through the app's own MCP endpoint. Synthetic data only; no network."""

import json

import pytest
from sqlalchemy import select

from app import db, pieces, services
from app.models import CallLog
from app.services import common, context_activity, memory, page_reads
from tests.conftest import rpc
from tests.test_calls_runner import everything, meal, on_the_rows, rice, rows_of, tape
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, choose, notes, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import client as web, only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

TODAY = DAY.isoformat()
SECRET = "qxsecret knee"


# ---------------------------------------------------------------- a store not switched (T6)

LOG_TAKES = "log takes: kind, parts, details, date, notes, allow_repeat, key."


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_a_surface_not_folded_refuses_the_new_fields_as_unknown_ones(mixed):
    client, token, uid = mixed
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    tools = listed(client, token)
    assert "get_figures" not in tools
    for function in ("log", "edit_entry", "restore_entry"):
        assert "items" not in tools[function]["inputSchema"]["properties"]
        out = call(client, token, function, items=[{"kind": "food"}])
        assert f"'items' is not a field of {function}." in out["message"]
    assert LOG_TAKES in call(client, token, "log", items=[])["fix"]
    before = everything()
    for sent, message in (
            ({"kind": "bodyweight", "details": {"weight": 80}}, "'details.weight' is not a field"),
            ({"kind": "lifts", "parts": [{"movement": "squat", "weight": 60, "reps": 5}]}, "'weight' is not a field"),
            ({"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30, "distance": 5}]},
             "'distance' is not a field")):
        assert message in call(client, token, "log", **sent)["message"], sent
    assert everything() == before


# ---------------------------------------------------------------- every field has words

def nameless(schema: dict, at="", tool=None) -> list:
    """The fields of a schema with no words, by their place."""
    tool, out = tool or schema, []
    if "$ref" in schema:
        schema = tool["$defs"][schema["$ref"].split("/")[-1]]
    for name, field in (schema.get("properties") or {}).items():
        if not (field.get("description") or "").strip():
            out.append(f"{at}{name}")
        out += nameless(field, f"{at}{name}.", tool)
    for inner in (schema.get("anyOf") or []) + ([schema["items"]] if isinstance(schema.get("items"), dict) else []):
        out += nameless(inner, at, tool)
    return out


def test_every_field_the_changed_functions_take_and_get_figures_gives_has_words(site):
    client, token, *_ = site
    tools = listed(client, token)
    for function in ("log", "edit_entry", "restore_entry", "get_figures"):
        assert nameless(tools[function]["inputSchema"]) == [], function
    assert nameless(tools["get_figures"]["outputSchema"]) == []
    [details] = [x for x in tools["log"]["inputSchema"]["properties"]["details"]["anyOf"] if x.get("type") == "object"]
    assert {"weight", "kg", "mode", "entries", "own", "kind", "value"} <= set(details["properties"])


def test_no_published_word_names_where_the_code_is(site):
    """A class's own docstring is published with its schema: none says a file, a contract or a decision."""
    client, token, *_ = site
    for name, tool in listed(client, token).items():
        text = json.dumps(tool)
        for word in (".py", "app/", "contract", "docs/"):
            assert word not in text, (name, word, text[max(0, text.find(word) - 80):text.find(word) + 40])


def test_the_two_forms_of_a_change_are_published_and_neither_is_both(site):
    client, token, *_ = site
    for function in ("edit_entry", "restore_entry"):
        schema = listed(client, token)[function]["inputSchema"]
        assert schema["type"] == "object" and {"kind", "entry_id", "items", "key"} <= set(schema["properties"])
        assert "required" not in schema or "kind" not in schema["required"]
        out = call(client, token, function)
        assert "error" in out and "kind" in out["message"] and "entry_id" in out["message"]


# ---------------------------------------------------------------- a note, with Keep off (T6, T11)

NOTE = {"kind": "context", "details": {"text": SECRET, "subject": "body"}}
SHAPES = [
    NOTE, {**NOTE, "kind": "note"}, {**NOTE, "kind": "Context"}, {**NOTE, "date": "yesterday"}, {**NOTE, "date": "last week"},
    {"kind": "note", "text": SECRET}, {"kind": "note", "notes": SECRET}, {"kind": "context", "details": SECRET},
    {"kind": "note", "details": json.dumps({"text": SECRET})}, {"kind": "note", "details": {"note": SECRET}},
    {"kind": "context", "details": {"text": SECRET, "body_region": "nowhere at all"}},
    {"kind": "context", "details": {"text": SECRET, "note": "another"}, "parts": [{"movement": "squat"}]},
    {"kind": "context"}, {**NOTE, "nonsense": 1}, {**NOTE, "allow_repeat": "x"},
]


def test_with_keep_off_every_shape_of_a_note_answers_the_same_bytes(site):
    client, token, uid, _ = site
    choose(uid, False, False)
    said = {raw(client, token, "log", **sent) for sent in SHAPES}
    said |= {raw(client, token, "log", **NOTE, key=key) for key in ("a-good-key-123", "bad", "", 7)}
    [only] = said
    assert json.loads(only)["error"] == "not_allowed" and "qxsecret" not in only and notes(uid) == 0


def test_with_keep_off_a_note_past_the_write_limit_answers_as_context_does(site):
    client, token, uid, _ = site
    choose(uid, False, False)
    rows_of(uid, common.WRITE_LIMIT)
    assert raw(client, token, "log", **{**NOTE, "kind": "note"}) == raw(client, token, "log", **NOTE)


def test_with_share_off_each_shape_answers_as_context_and_its_key_goes_with_what_was_sent(site):
    client, token, uid, _ = site
    choose(uid, True, False)
    private = json.dumps(memory.saved_privately(), separators=(",", ":"))
    shapes = ({**NOTE, "kind": "note"}, NOTE, {"kind": "note", "text": "Knee again", "subject": "body"})
    for n, sent in enumerate(shapes):
        for _ in range(2):  # the second is the call sent again
            assert json.loads(raw(client, token, "log", **sent, key=f"private-note-{n}")) == json.loads(private)
        assert notes(uid) == n + 1


def test_a_note_whose_text_is_in_notes_needs_one_thing_more_and_with_it_is_saved(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    out = call(client, token, "log", kind="note", notes="Left knee is sore")
    assert out["error"] == "ask_first" and len(out.get("errors", [out])) == 1 and notes(uid) == 0
    out = ok(call(client, token, "log", kind="note", notes="Left knee is sore", subject="body"))
    assert out["note"]["text"] == "Left knee is sore" and "first_log" not in out


def test_a_note_in_a_list_says_nothing_of_what_the_account_keeps(site):
    client, token, uid, _ = site
    sent = [{**NOTE, "kind": "note"}, {"kind": "food"}]
    said = set()
    for keep, share in ((False, False), (True, False), (True, True)):
        choose(uid, keep, share)
        said.add(raw(client, token, "log", items=sent))
    assert len(said) == 1 and "a note does not go in items" in said.pop()


def test_the_call_log_holds_names_and_counts_and_no_value(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    calls = [("log", {"items": [{**meal(rice()), "notes": SECRET}, tape(84)]}), ("log", {"items": [{SECRET: 1}]}),
             ("log", {"kind": "note", "notes": SECRET}), ("log", {"kind": SECRET, "weight": SECRET}),
             ("edit_entry", {"items": [{"kind": "food_entry", "entry_id": 9, "revision": 1, "notes": SECRET}]}),
             ("get_figures", {"show": [SECRET, "sleep"], "over": SECRET})]
    for function, sent in calls:
        raw(client, token, function, **sent)
    with db.new_session() as s:
        rows = [{c.name: getattr(r, c.name) for c in CallLog.__table__.columns}
                for r in s.scalars(select(CallLog).order_by(CallLog.id))][-len(calls):]
    assert "qxsecret" not in json.dumps(rows, default=str).lower()
    assert "items[2]" in rows[0]["tried"] and "show[2]" in rows[-1]["tried"]


# ---------------------------------------------------------------- get_figures

def test_get_figures_answers_what_is_named_with_one_link_and_says_what_is_not_kept(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", items=[
        {"kind": "lifts", "parts": [{"movement": "bench press", "weight": 60, "reps": 8}]}, meal(rice())]))
    out = ok(call(client, token, "get_figures", show=["bench", "soreness"], over="4w"))
    assert "60 kg" in json.dumps(out) and "soreness" in out["note"] and "/view?show=" in out["links"]["view"]
    assert ok(call(client, token, "get_figures", show="bench")) == ok(call(client, token, "get_figures", show=["bench"]))
    assert "a while" in ok(call(client, token, "get_figures", show=["bench"], over="a while"))["note"]
    day = ok(call(client, token, "get_figures", show=["day"], from_date="yesterday", to_date="today"))
    assert (day["from"], day["to"]) == ("2026-12-16", TODAY)


@pytest.mark.parametrize("sent, field", [
    ({"show": ["zzqq"]}, "show"), ({}, "show"), ({"show": []}, "show"), ({"show": ["sleep"] * 11}, "show"),
    ({"show": ["sleep"], "to_date": TODAY}, "from_date"),
    ({"show": ["sleep"], "from_date": "last week"}, "from_date")])
def test_a_get_figures_call_that_cannot_be_read_says_what_to_send(site, sent, field):
    client, token, *_ = site
    out = call(client, token, "get_figures", **sent)
    assert out["error"] not in ("internal_error", "invalid_request") and out["fix"]
    assert field in f"{out.get('field')} {out['message']} {out['fix']}", out


EMPTY = {"bench": "Bench Press: No sets of it logged yet.", "bench by sleep": "Bench Press: No sets of it logged yet.",
         "running": "Running: None of it logged yet.", "neck": "Neck: Nothing logged for it yet.",
         "waist": "No waist logged yet.", "workouts by weekday": "No workouts logged yet.", "goals": "No open goals yet.",
         "weight": "Weight: No weigh-ins logged yet.", "volume": "Volume: No sets with a weight logged yet.",
         "body": "Body: Nothing logged yet.", "progress": "Progress: Nothing logged yet.",
         "trends": "Trends: Nothing logged yet.", "day": "Day: Nothing logged yet."}


@pytest.mark.parametrize("show", EMPTY)
def test_a_sentence_that_says_nothing_is_logged_names_the_thing(site, show):
    """An answer is quoted by itself, with no heading over it (its summary above all)."""
    client, token, *_ = site
    out = ok(call(client, token, "get_figures", show=[show]))
    assert out["summary"] == EMPTY[show]


@pytest.mark.parametrize("name", [p.name for p in pieces.PIECES])
def test_every_piece_with_nothing_logged_names_itself_in_an_answer_and_a_page_keeps_its_sentence(site, name):
    """Every row of the list, so one added later is held too."""
    client, token, uid, _ = site
    show, said = {"lift": ("lift:bench-press", "bench press"), "activity": ("running", "running"),
                  "area": ("area:chest", "chest")}.get(name, (name, name.replace("-", " ")))
    if name == "goal":
        return  # none to name: goals, above, says it
    if name != "notes":  # private notes are for the page alone
        out = ok(call(client, token, "get_figures", show=[show]))
        assert said in out["summary"].casefold() and out["summary"] == out["results"][0]["says"][0]
    wanted, _ = page_reads.asked(uid, [show])
    _, lead, _ = page_reads.read(uid, wanted, page=True)
    assert lead == pieces.piece(name).empty


def test_a_day_a_time_and_a_read_that_fails_are_named_too(site, monkeypatch):
    client, token, *_ = site
    show = lambda *names, **more: ok(call(client, token, "get_figures", show=list(names), **more))  # noqa: E731
    assert show("bench", from_date=TODAY, to_date=TODAY)["summary"] == "Bench Press: No sets of it logged yet."
    ok(call(client, token, "log", items=[tape(84, back=40)]))
    assert show("body", over="7d")["summary"].startswith("Waist")  # an earlier tape is said with its day
    monkeypatch.setattr(page_reads, "_over_time", lambda *a: 1 / 0)
    out = show("sleep")
    assert out["summary"] == "Sleep: This could not be read." and out["results"][0]["says"] == [pieces.FAILED]


def test_get_figures_counts_each_name_against_the_reads_and_no_write(site, monkeypatch):
    client, token, uid, _ = site
    monkeypatch.setattr(common, "READS_LIMIT", 12)
    ok(call(client, token, "get_figures", show=["sleep", "steps", "water", "waist", "food", "weight", "sets"]))
    assert "error" in call(client, token, "get_figures", show=["sleep", "steps", "water", "waist", "food", "weight"])
    ok(call(client, token, "get_figures", show=["sleep", "steps"]))
    assert on_the_rows(uid) == 0


# ---------------------------------------------------------------- the link of each read, and today's standing

def test_each_of_the_four_reads_has_its_link_and_one_that_no_link_can_say_has_none(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="lifts", parts=[{"movement": "bench press", "weight": 60, "reps": 8}]))
    for function, sent, link in (
            ("get_log", {}, f"/view?on={TODAY}"), ("get_log", {"days": 7}, f"/view?on=2026-12-11,{TODAY}"),
            ("get_trends", {}, "/view?show=trends"), ("get_goals", {}, "/view?show=goals"),
            ("get_goals", {"include_closed": True}, "/view?show=goals&closed=1"), ("get_progress", {}, "/view?show=progress"),
            ("get_progress", {"exercise": "Bench Press"}, "/view?show=lift:bench-press")):
        out = ok(call(client, token, function, **sent))
        assert (out.get("links") or {}).get("view", "").endswith(link), (function, sent, out.get("links"))
    assert "view" not in (call(client, token, "get_log", date="2026-12-30").get("links") or {})


def test_an_answer_no_link_can_say_has_none(site):
    """A climbing scale in the person's own words is in the answer and in no link: what a link shows is never less."""
    client, token, uid, _ = site
    for n, scale in enumerate(("V", "House")):
        ok(context_activity.record_climb(uid, on=DAY, scale=scale, grade="4", attempts=1, completed=True,
                                         key=f"climb-key-{n}", approved=True))
    said = ok(call(client, token, "get_progress", exercise="climbing", scale="V"))
    assert "scale=V" in said["links"]["view"]
    said = ok(call(client, token, "get_progress", exercise="climbing", scale="House"))
    assert "House" in json.dumps(said) and "links" not in said


def test_standing_is_on_a_log_that_ends_today_alone(site):
    client, token, uid, _ = site
    assert ok(call(client, token, "get_log"))["standing"]["as_of"] == TODAY
    assert "standing" not in ok(call(client, token, "get_log", date="yesterday"))
