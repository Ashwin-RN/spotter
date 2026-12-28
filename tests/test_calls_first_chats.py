"""First calls that land (contract calls, the addition of 2026-12-23, rules 1 to 9 and 11): what a client that strips a
schema's words still shows of log, edit_entry and restore_entry, and calls whose meaning is plain, read and not refused.
Through the app's own MCP endpoint, every store switched, but for the pure reader's own rules. Synthetic data only; no
network."""

import json
from datetime import timedelta

import jsonschema
import pytest

from app import agent_text, exercises, log_shape, mcp_server, reading, rules, services
from app.services import common, exercises_own, memory
from tests.test_calls_runner import everything, meal, rice, tape
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import DAY, choose, notes, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

ITEMS = ("log", "edit_entry", "restore_entry")
YESTERDAY = (DAY - timedelta(days=1)).isoformat()


@pytest.fixture
def send(site):
    """send(function, **arguments): one published call by the signed-in person; send.day(date): a day of get_log."""
    client, token, uid, _ = site
    raw(client, token, "whoami")  # the account's row takes its sign-in's issuer on the first call

    def sent(function, **arguments):
        return call(client, token, function, **arguments)
    sent.uid, sent.client, sent.token = uid, client, token
    sent.day = lambda date=DAY.isoformat(): ok(sent("get_log", date=date))["days"][0]
    return sent


# ---------------------------------------------------------------- what is left with the words taken off (rules 1 and 2)

def bare(schema: dict, tool: dict | None = None):
    """A published schema as a client that strips its words shows it: {name: its types}, a $ref followed, an object as
    such a dict, a list as [its item], and unknown where no type is published."""
    tool = tool or schema
    while "$ref" in schema:
        schema = tool["$defs"][schema["$ref"].removeprefix("#/$defs/")]
    if "anyOf" in schema:
        shown = [bare(option, tool) for option in schema["anyOf"] if option.get("type") != "null"]
        return shown[0] if len(shown) == 1 else " | ".join(shown) if all(isinstance(s, str) for s in shown) else shown
    if schema.get("type") == "array":
        return [bare(schema["items"], tool) if "items" in schema else "unknown"]
    if "properties" in schema:
        return {name: bare(field, tool) for name, field in schema["properties"].items()}
    return "any object" if schema.get("type") == "object" else schema.get("type", "unknown")


def untyped(shown, at="") -> list:
    """The places a bare schema says nothing of."""
    if isinstance(shown, dict):
        return [place for name, inner in shown.items() for place in untyped(inner, f"{at}.{name}")]
    if isinstance(shown, list):
        return [place for inner in shown for place in untyped(inner, f"{at}[]")]
    return [at] if shown in ("unknown", "any object") else []


def test_every_field_of_an_item_its_parts_and_its_details_has_a_type_with_the_words_taken_off(site):
    client, token, *_ = site
    tools = listed(client, token)
    for function in ITEMS:
        shown = bare(tools[function]["inputSchema"])
        assert untyped(shown) == [], function
        [item] = shown["items"]
        held = {name: field for name, field in shown.items() if name not in agent_text.NOT_IN_AN_ITEM}
        if "details" in held:
            held["details"] = {name: field for name, field in held["details"].items()
                               if name not in agent_text.NOT_IN_AN_ITEM or name in agent_text.NOTE_DETAILS}
        assert item == held, function
    log = bare(tools["log"]["inputSchema"])
    [item] = log["items"]
    assert set(item) == set(log_shape.LOG_FIELDS) - {"key"}
    assert set(item["parts"][0]) == {*log_shape.folded_row("lifts"), *log_shape.folded_row("cardio"), *agent_text.TOLD_IN_LOG}
    assert set(item["details"]) == {f for kind in agent_text.SHOWN_KINDS for f in log_shape.folded_details(kind)} - {"action", "proposal"} | {
        "text", "about", "lasts"}  # a note's, which an item takes too
    assert set(item["details"]["entries"][0]) == set(log_shape.folded_row("food"))
    [change] = bare(tools["edit_entry"]["inputSchema"])["items"]
    assert {"kind", "entry_id", "revision", "sets", "kcal", "minutes"} <= set(change) and change["sets"][0]["reps"]


def test_what_an_item_does_not_show_no_item_takes(send):
    choose(send.uid, True, True)
    answer = {"kind": "bodyweight", "details": {"action": "confirm", "proposal": "x"}}
    assert "not go in items" in send("log", items=[answer])["message"]
    note = {"kind": "context", "entry_id": 1, "revision": 1, "text": "a"}
    assert "not go in items" in send("edit_entry", items=[note])["message"]
    assert set(agent_text.NOT_IN_AN_ITEM) == {"items", "key", "action", "proposal", *mcp_server.NOTE_FIELDS}


def test_the_types_are_what_the_services_take():
    fields = agent_text.log_details()
    shown = bare({"properties": fields})
    assert shown["kg"] == shown["avg_hr"].replace("integer", "number") == shown["value"] == "number | string"
    assert shown["session_id"] == "integer" and shown["new_session"] == "boolean" and shown["action"] == "string"
    assert shown["own"] == ["string", ["string"], {"name": "string", "is": "string"}]
    assert shown["entries"][0]["kcal"] == "number | string" and shown["entries"][0]["estimated"] == "boolean"
    for kind, model in agent_text.COMMANDS.items():  # a number the reader takes with its unit says text too
        for field in set(log_shape.folded_details(kind)) & set(model.model_fields) & reading.AS_TEXT:
            assert "string" in shown[field], (kind, field)
    assert exercises_own.sent_names("Zorb Press", "own")[1] is None and exercises_own.sent_names(["Zorb Press"], "own")[1] is None


def test_a_field_with_no_type_cannot_be_published(monkeypatch):
    monkeypatch.setitem(agent_text.DETAIL_WORDS, "colour", "a new one.")
    monkeypatch.setattr(agent_text, "folded_details", lambda kind: (*log_shape.folded_details(kind), "colour"))
    with pytest.raises(KeyError):
        agent_text.log_details()


def test_an_item_stays_open_to_other_names_and_is_a_real_schema(site):
    client, token, *_ = site
    for function in ITEMS:
        schema = listed(client, token)[function]["inputSchema"]
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate({"items": [{"kind": "lifts", "exercise": "squat", "sets": 3}]}, schema) if function != \
            "edit_entry" else jsonschema.validate({"items": [{"kind": "lifts", "pounds": 3}]}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"items": [{"details": {"kg": [80]}}]}, listed(client, token)["log"]["inputSchema"])


def test_logs_description_says_what_a_first_call_needs(site):
    client, token, *_ = site
    words = listed(client, token)["log"]["description"]
    assert "A food needs kcal" in words and "estimated true" in words and "An item has the fields of a call of one" in words


# ---------------------------------------------------------------- a plain word names an activity (rules 3 and 4)

def activity_of(out) -> str:
    return ok(out)["entry"]["exercise"]


def run(send, movement, **more):
    return send("log", kind="cardio", parts=[{"movement": movement, "minutes": 30}], **more)


@pytest.mark.parametrize("word, activity", exercises.ACTIVITY_WORDS.items())
def test_each_plain_word_is_its_activity_and_the_answer_names_it(send, word, activity):
    for n, said in enumerate((word, word.title())):
        out = run(send, said, date=(DAY - timedelta(days=n)).isoformat())
        assert activity_of(out) == activity and activity in out["summary"], out


def test_the_words_are_no_name_or_alias_and_every_activity_is_on_the_list():
    names = {row["name"]: row for row in exercises.ROWS if row["kind"] == "cardio"}
    listed_names = {rules.name_key(n) for row in names.values() for n in (row["name"], *row["aliases"])}
    for word, activity in exercises.ACTIVITY_WORDS.items():
        assert activity in names and rules.name_key(word) not in listed_names, word


def test_a_word_no_activity_is_near_is_kept_as_theirs(send):
    out = run(send, "stroll")
    assert activity_of(out) == "stroll" and out["summary"].startswith("stroll on Thu 17 Dec for 30:00.")
    assert out["estimate"] is None and out["entry"]["estimated_kcal"] is None  # its calories are not known, and none are made up


@pytest.mark.parametrize("word", ["bike", "biking", "cycling", "cycle", "ride", "treadmill", "walkk", "jogg"])
def test_a_word_for_activities_that_cost_different_calories_or_none_is_refused_as_before(send, word):
    before = everything()
    out = run(send, word)
    assert out["error"] == "unknown_exercise" and "Ask the person whether they mean one of these or something else" in out["fix"]
    assert everything() == before


def test_a_persons_own_exercise_of_that_name_wins_over_the_plain_word(send):
    ok(exercises_own.keep_named(send.uid, [("run", "cardio", None, None)]))
    assert activity_of(run(send, "Run")) == "run"
    assert activity_of(send("log", kind="run", details={"minutes": 20})) == "run"
    assert activity_of(run(send, "jog")) == "Outdoor Run"
    ok(run(send, "walk", details={"own": ["walk"]}))  # kept in the same call
    assert activity_of(run(send, "walk", date="yesterday")) == "walk"


def test_a_plain_word_is_for_log_alone(send):
    assert services.log_cardio(send.uid, {"exercise": "run", "minutes": 30}, "web")["error"] == "unknown_exercise"
    held = ok(run(send, "Outdoor Walk"))
    changed = send("edit_entry", kind="cardio", entry_id=held["id"], revision=1, exercise="run")
    assert changed["error"] == "unknown_exercise"
    assert send("get_progress", exercise="run")["error"] == "unknown_exercise"
    names = [name for name, row in exercises.BY_NAME.items() if row.kind == "cardio"]
    assert rules.match_exercise("run", names)[0] is None


@pytest.mark.parametrize("sent", [
    {"kind": "run", "details": {"distance": 5, "minutes": 30}}, {"kind": "Running", "parts": [{"distance_km": 5, "minutes": 30}]},
    {"kind": "run", "minutes": 30, "distance": "5 km"}, {"kind": "run", "parts": [{"movement": None, "minutes": 30, "distance_km": 5}]}])
def test_the_kinds_own_word_names_the_activity(send, sent):
    out = ok(send("log", **sent))
    assert (out["entry"]["exercise"], out["entry"]["distance_km"], out["entry"]["minutes"]) == ("Outdoor Run", 5, 30)


def test_a_movement_that_is_said_wins_and_the_kinds_plain_name_names_none(send):
    assert activity_of(send("log", kind="run", parts=[{"movement": "Treadmill Run", "minutes": 30}])) == "Treadmill Run"
    assert activity_of(send("log", kind="swim", minutes=20)) == "Swimming"
    for kind in ("cardio", "Cardio_entry", "cardio-entry"):
        assert "movement is missing" in send("log", kind=kind, minutes=30)["message"]
    assert reading.tidy("log", {"kind": "run"}).arguments == {"kind": "run"}
    assert send("log", kind="cycling", minutes=30)["error"] == "unknown_exercise"


@pytest.mark.parametrize("sent, said", [
    ({"kind": "cardio", "details": {"mode": "run"}, "parts": [{"distance_km": 5, "minutes": 30}]}, "Outdoor Run"),
    ({"kind": "cardio", "type": "Rowing Machine", "minutes": 20}, "Rowing Machine"),
    ({"kind": "lifts", "lift": "squat", "parts": [{"weight": 100, "reps": 5}, {"weight": 100, "reps": 4}]}, "Back Squat")])
def test_a_name_under_a_field_the_kind_does_not_take_is_the_name_when_there_is_no_other(send, sent, said):
    assert said in ok(send("log", **sent))["summary"]


@pytest.mark.parametrize("sent, message", [
    ({"kind": "cardio", "mode": "run", "type": "walk", "minutes": 30}, "'mode' is not a field"),  # two of them
    ({"kind": "cardio", "mode": "easy", "minutes": 30}, "'mode' is not a field"),  # the name of nothing on the list
    ({"kind": "cardio", "mode": "run", "parts": [{"movement": "walk", "minutes": 30}]}, "'mode' is not a field"),
    ({"kind": "run", "mode": "walk", "parts": [{"minutes": 30}]}, "'mode' is not a field"),  # the kind says another
    ({"kind": "lifts", "mode": "run", "parts": [{"weight": 100, "reps": 5}]}, "'mode' is not a field")])  # no lift
def test_any_other_field_the_kind_does_not_take_is_refused_as_before(send, sent, message):
    before = everything()
    assert message in send("log", **sent)["message"] and everything() == before


# ---------------------------------------------------------------- set numbers that only count (rule 5)

def sets(*numbered, **top):
    return {"kind": "lifts", "parts": [{"movement": m, "weight": 60, "reps": 5, "set_number": n} for m, n in numbered], **top}


@pytest.mark.parametrize("numbered", [
    [("bench", 1), ("bench", 2), ("bench", 3)], [("bench", 1), ("squat", 1), ("Bench", 2), ("squat", 2)],
    [("bench", "1"), ("bench", 2.0)], [("bench", 1)]])
def test_numbers_that_run_in_the_order_sent_are_the_order(send, numbered):
    out = ok(send("log", **sets(*numbered)))
    assert len(out["session"]["sets"]) == len(numbered)


@pytest.mark.parametrize("numbered", [
    [("bench", 1), ("bench", 3)], [("bench", 2), ("bench", 1)], [("bench", 0), ("bench", 1)], [("bench", 2)],
    [("bench", 1), ("bench", 1)], [("bench", 1), ("bench", None)], [("bench", 1), ("squat", 2)]])
def test_any_other_numbers_are_refused_as_before(send, numbered):
    before = everything()
    out = send("log", **sets(*numbered))
    assert out["error"] == "invalid_session_reference" and "Numbered sets need an existing session id." in out["message"]
    assert everything() == before


def test_numbers_beside_a_session_are_kept(send):
    session = ok(send("log", **sets(("bench", 1))))
    more = sets(("bench", 2), details={"session_id": session["id"]})
    assert reading.tidy("log", more).arguments == more
    more = json.loads(json.dumps(more).replace("bench", "Bench Press"))
    ok(send("log", **more))
    assert ok(send("log", **more))["duplicate"] is True
    assert len(send.day()["sessions"][0]["sets"]) == 2


# ---------------------------------------------------------------- said once beside items (rule 6)

def test_a_date_and_a_kind_beside_items_are_each_items(send):
    out = ok(send("log", kind="cardio", items=[
        {"date": "yesterday", "parts": [{"movement": "run", "minutes": 30}]}, {"kind": "walk", "date": "yesterday", "minutes": 20}]))
    assert len(out["results"]) == 2
    assert {row["exercise"] for row in send.day(YESTERDAY)["cardio"]} == {"Outdoor Run", "Outdoor Walk"}
    held = [(row["id"], row["revision"]) for row in send.day(YESTERDAY)["cardio"]]
    ok(send("edit_entry", kind="cardio_entry", date="today", items=[
        {"entry_id": i, "revision": r} for i, r in held]))
    assert len(send.day()["cardio"]) == 2
    ok(send("restore_entry", kind="cardio_entry", items=[
        {"entry_id": i, "revision": r + 1, "undo_edit": True} for i, r in held]))
    assert len(send.day(YESTERDAY)["cardio"]) == 2


@pytest.mark.parametrize("beside, item, field", [
    ({"date": "yesterday"}, {**tape(84), "date": DAY.isoformat()}, "date"), ({"kind": "cardio"}, tape(84), "kind"),
    ({"kind": "run"}, {"kind": "walk", "minutes": 20}, "kind"), ({"kind": "waist"}, {"kind": "hips", "value": 90}, "kind"),
    ({"notes": "all of them"}, tape(84), "notes"), ({"allow_repeat": True}, tape(84), "allow_repeat")])
def test_another_value_in_an_item_and_every_other_field_beside_items_are_refused_as_before(send, beside, item, field):
    before = everything()
    out = send("log", items=[item, meal(rice())], **beside)
    assert f"{field} does not go beside items." in out["message"] and "Put each entry's own fields in its item" in out["fix"]
    assert everything() == before


def test_a_date_an_edits_item_says_is_not_overridden(send):
    held = ok(run(send, "run"))
    before = everything()
    out = send("edit_entry", kind="cardio", date="yesterday", items=[{"entry_id": held["id"], "revision": 1, "date": "2026-12-10"}])
    assert "date does not go beside items." in out["message"] and everything() == before


def test_a_date_said_once_beside_logs_items_is_every_entrys(send):
    ok(send("log", date="yesterday", items=[
        {"kind": "walk", "minutes": 20}, {"kind": "waist", "value": 84, "date": "yesterday"},
        {"kind": "food", "description": "rice", "kcal": 200}]))
    day = send.day(YESTERDAY)
    assert len(day["cardio"]) == len(day["measurements"]) == 1 and day["food"]["total_kcal"]
    assert not send.day()["cardio"] and not send.day()["measurements"]


def test_a_kind_an_item_says_under_another_name_is_not_overridden(send):
    before = everything()
    for own in ({"measurement_kind": "hips"}, {"details": {"kind": "hips"}}, {"measurement": "hips"}):
        out = send("log", kind="waist", items=[{"value": 80, **own}])
        assert "error" in out and "kind" in out["message"], out
    assert everything() == before


def test_a_note_is_an_item_and_is_never_made_of_what_does_not_say_what_and_how_long(send):
    choose(send.uid, True, True)
    for sent in ({"kind": "note", "items": [{"text": "a"}, {"text": "b"}]}, {"date": "yesterday", "items": [{"kind": "note"}]}):
        assert "error" in send("log", **sent) and notes(send.uid) == 0
    details = {"text": "a", "about": ["sleep"], "lasts": "passing"}
    shared = {"kind": "note", "date": "yesterday", "items": [{"details": details}, {"details": {**details, "text": "b"}}]}
    assert reading.tidy("log", shared).arguments == {"items": [
        {"kind": "context", "date": "yesterday", "details": {**details, "text": text}} for text in "ab"]}
    rows = ok(send("log", **shared))["results"]
    assert [row["kind"] for row in rows] == ["context", "context"] and notes(send.uid) == 2


def test_a_kind_is_never_made_up(send):
    out = send("log", items=[{"exercise": "squat", "weight": 60, "reps": 5}])
    assert "error" in out and "kind" in out["message"]


# ---------------------------------------------------------------- a measurement's kind, and a field that holds nothing (7, 8)

def test_measurement_is_a_name_of_the_measurement_logged(send):
    for back, sent in enumerate(({"measurement": "sleep", "value": 7}, {"details": {"measurement": "sleep", "value": 7}})):
        on = (DAY - timedelta(days=back)).isoformat()
        assert ok(send("log", kind="measurement", date=on, **sent))["measurement"]["kind"] == "sleep_hours"
    two = send("log", kind="measurement", measurement="sleep", details={"kind": "waist", "value": 7})
    assert "measurement" in two["message"] and "details.kind" in two["message"]


NOTHING = (None, False, "", [], {})


@pytest.mark.parametrize("function, sent", [
    ("get_figures", {"show": ["sleep"]}), ("get_log", {}), ("whoami", {}), ("get_data", {"area": "food"}),
    ("list_exercises", {"search": "row"}), ("guide", {"topic": "food"}), ("set_goal", {"kind": "lift"})])
def test_a_field_spotter_does_not_know_that_holds_nothing_is_left_out(send, function, sent):
    plain = send(function, **sent)
    for value in NOTHING:
        assert send(function, **sent, nonsense=value) == plain, value


@pytest.mark.parametrize("value", [0, 1, True, "x", " ", [None], {"a": None}])
def test_one_that_holds_something_is_refused_as_before(send, value):
    out = send("get_figures", show=["sleep"], nonsense=value)
    assert out["message"] == "'nonsense' is not a field of get_figures."
    out = send("log", **{**tape(84), "nonsense": value})
    assert "'nonsense' is not a field of write_log." in out["message"] and "measurements" not in str(send.day()["measurements"])


def test_a_field_that_holds_nothing_is_left_out_of_a_part_a_food_and_an_item(send):
    ok(send("log", kind="lifts", parts=[{"movement": "bench", "weight": 60, "reps": 5, "rpe": None}], details={"mood": ""}))
    ok(send("log", kind="food", details={"entries": [{**rice(), "brand": None}]}))
    ok(send("log", items=[{**tape(84), "key": None, "mood": []}]))
    ok(send("log", **tape(90, "hips", text=None, subject="")))  # a note's fields, and this is none
    assert "'mood' is not a field" in send("log", kind="lifts", parts=[{"movement": "bench", "reps": 5, "mood": 8}])["message"]


def test_an_import_rows_empty_field_is_left_out_and_a_full_one_is_refused(send):
    row = {"kind": "bodyweight", "date": YESTERDAY, "weight": 80}
    out = ok(send("import_entries", weight_unit="kg", rows=[{**row, "mood": None, "tags": []}]))
    assert out["row_outcomes"]["written"] == 1 and out["failed"] == []
    assert "'mood' is not a field" in json.dumps(send("import_entries", weight_unit="kg", rows=[{**row, "mood": "good"}]))


def test_an_edits_null_under_another_name_is_refused_and_never_dropped(send):
    """It may be meant to clear the field it names, so leaving it out would lose that."""
    held = ok(run(send, "run", details={"distance": 5}))
    for name in ("speed", "note"):
        out = send("edit_entry", kind="cardio", entry_id=held["id"], revision=1, minutes=20, **{name: None})
        assert f"'{name}' is not a field of edit_entry." in out["message"], out
    assert send.day()["cardio"][0]["minutes"] == 30


def test_a_note_keeps_its_own_empty_fields_words(send):
    choose(send.uid, True, True)
    out = send("log", kind="note", details={"text": "", "subject": "body"})
    assert "text" in out["message"] and "error" in out


def test_log_shows_a_notes_fields_and_takes_each_sort_of_name_its_words_give(send):
    [details] = [x for x in listed(send.client, send.token)["log"]["inputSchema"]["properties"]["details"]["anyOf"] if "properties" in x]
    shown = details["properties"]
    assert set(agent_text.NOTE_DETAILS) == {"text", "about", "lasts"} <= set(shown) and "subject" not in shown
    assert [bare(shown[name]) for name in ("text", "lasts")] == ["string", "string"] and ["string"] in bare(shown["about"])
    assert all("A note:" in shown[name]["description"] for name in ("text", "about", "lasts", "kind"))
    assert all(kind in shown["kind"]["description"].split("A note:")[1] for kind in memory.KINDS)
    assert set(agent_text.NOTE_DETAILS) <= set(reading.details_of("note"))
    choose(send.uid, True, True)
    names = {"Back Squat": "Back Squat", "Outdoor Run": "Outdoor Run", "shoulder": "shoulders", "dumbbell": "dumbbell",
             "sleep": "sleep", "food": "food", "weight": "weight", "wedding": "wedding", "new job": "new job"}
    assert all(name in shown["about"]["description"] for name in list(names)[3:])
    for name, held in names.items():
        details = {"text": f"About {name}", "about": [name], "lasts": "until changed"}
        assert ok(send("log", kind="note", details=details))["note"]["about"] == [held]


@pytest.mark.parametrize("kind, details", [("lifts", {"subject": None, "text": "", "avg_hr": None}), ("note", {"avg_hr": None, "entries": []})])
def test_an_empty_field_of_another_kinds_is_left_out(send, kind, details):
    choose(send.uid, True, True)
    own = {"parts": [{"movement": "squat", "weight": 100, "reps": 5}]} if kind == "lifts" else {}
    details = details if own else {**details, "text": "Left knee is sore", "about": ["body"], "lasts": "until changed"}
    ok(send("log", kind=kind, details=details, **own))
    assert "is not a field" in send("log", kind="lifts", details={"subject": "body"}, **own)["message"]


def test_a_long_schema_keeps_its_fields_in_a_client_that_cuts_it_at_5000_bytes(site):
    """Codex drops the words of a schema over 5,000 bytes, and past 5,000 without them what its lists hold."""
    def names_and_types(value, names=False):
        if isinstance(value, list):
            return [names_and_types(one) for one in value]
        if not isinstance(value, dict):
            return value
        return {k: names_and_types(one, k in ("properties", "$defs")) for k, one in value.items()
                if names or k not in ("description", "title", "default")}
    client, token, *_ = site
    for name, tool in listed(client, token).items():
        size = len(json.dumps(names_and_types(tool["inputSchema"]), separators=(",", ":")).encode())
        assert size < 5000, (name, size)


# ---------------------------------------------------------------- a food with no kcal (rule 9)

def test_a_food_with_no_kcal_is_told_the_way_on(send):
    eggs = {"description": "eggs", "portion": "2"}
    for sent in ({"kind": "food", "details": {"entries": [eggs]}}, {"items": [{"kind": "food", "details": {"entries": [eggs]}}]}):
        out = send("log", **sent)
        assert out["error"] == "missing_field" and agent_text.NO_KCAL in out["fix"], out
    out = ok(send("log", kind="food", details={"entries": [{**eggs, "kcal": 150, "estimated": True}]}))
    assert out["entries"][0]["source"] == "claude_estimate"
    many = send("log", kind="food", details={"entries": [eggs, {"description": "toast"}]})
    assert many["fix"].count(agent_text.NO_KCAL) == 1
    assert agent_text.NO_KCAL not in send("log", kind="food", details={"entries": [{**eggs, "kcal": "lots"}]})["fix"]


def test_the_way_on_is_an_assistants_alone(send):
    web = services.log_food(send.uid, {"entries": [{"description": "eggs"}]}, "web")
    row = {"kind": "food", "date": YESTERDAY, "meal": "lunch", "foods": [{"description": "eggs"}]}
    brought = send("import_entries", rows=[row])
    saved = send("save_food", name="Eggs", serving_label="2 eggs", items=[{"description": "eggs"}, {"description": "toast"}])
    for out in (web, brought, saved):
        assert agent_text.NO_KCAL not in json.dumps(out), out


# ---------------------------------------------------------------- the one field a read needs (rule 11)

@pytest.mark.parametrize("sent", [{"subject": "sleep"}, {"metrics": ["sleep", "steps"]}, {"zorb": ["sleep"], "over": "4w"},
                                  {"area": "sleep", "by": []}, {"show": None, "area": "sleep"}])
def test_the_one_field_get_figures_does_not_know_is_what_to_show(send, sent):
    [(name, value)] = [(k, v) for k, v in sent.items() if k not in ("show", "over", "by")]
    told = {k: v for k, v in sent.items() if k == "over"}
    assert ok(send("get_figures", **sent)) == ok(send("get_figures", show=value, **told))


@pytest.mark.parametrize("sent", [{"subject": "sleep", "metrics": ["steps"]}, {"subject": 7}, {"subject": {"area": "sleep"}},
                                  {"subject": ["sleep", 7]}, {"subject": " "}, {"subject": []}])
def test_two_such_fields_or_another_shape_are_refused_as_before(send, sent):
    out = send("get_figures", **sent)
    assert "error" in out and "show is missing" in out["message"] and "results" not in out


def test_it_holds_for_every_read_with_one_field_it_needs_and_no_write(send):
    assert ok(send("find_food", food="banana")) == ok(send("find_food", query="banana"))
    assert "query" in send("find_food", foods=["banana", "roti"])["message"]  # a list is not what query takes
    assert "'thoughts' is not a field" in send("send_feedback", thoughts="good")["message"]


def test_the_names_are_counted_under_another_name_too(send, monkeypatch):
    monkeypatch.setattr(common, "READS_LIMIT", 6)
    ok(send("get_figures", metrics=["sleep", "steps", "water", "waist"]))
    assert "error" in send("get_figures", metrics=["sleep", "steps", "water"])


# ---------------------------------------------------------------- what was sent, a retry, and the other surfaces

def test_a_call_sent_again_gives_its_first_answer_and_the_key_goes_with_what_was_sent(send):
    sent = {"kind": "cardio", "items": [{"date": "yesterday", "minutes": 30, "movement": "run", "mood": None}], "key": "run-key-0001"}
    first = raw(send.client, send.token, "log", **sent)
    before = everything()
    assert raw(send.client, send.token, "log", **sent) == first and everything() == before
    plain = {"items": [{"kind": "cardio", "date": "yesterday", "parts": [{"minutes": 30, "movement": "run"}]}]}
    assert send("log", **plain, key="run-key-0001")["error"] == "key_reused"


# ---------------------------------------------------------------- the calls the chats sent

CHATS = [
    ({"kind": "cardio", "items": [{"date": "yesterday", "parts": [{"movement": "walk", "minutes": 40}]}]}, "Outdoor Walk"),
    ({"kind": "measurement", "measurement": "sleep", "value": 7}, "Sleep"),
    ({"kind": "run", "details": {"distance_km": 5, "minutes": 30}}, "Outdoor Run"),
    ({"kind": "lifts", "parts": [{"movement": "squat", "weight": 100, "reps": 5, "set_number": n} for n in (1, 2, 3)]}, "Back Squat"),
    ({"kind": "lifts", "exercise": "squat", "sets": [{"weight": 100, "reps": 5}]}, "Back Squat"),
]


@pytest.mark.parametrize("sent, said", CHATS)
def test_a_first_call_of_the_chats_is_written(send, sent, said):
    out = ok(send("log", **sent))
    assert said in f"{out['summary']} {out.get('results')}", out


@pytest.mark.parametrize("sent, message", [
    ({"items": [{"exercise": "squat", "sets": [{"weight": 100, "reps": 5}]}]}, "kind"),
    ({"items": [{"kind": "cardio", "action": "run"}]}, "action")])
def test_a_call_with_no_kind_or_no_plain_meaning_stays_refused(send, sent, message):
    assert message in send("log", **sent)["message"]
