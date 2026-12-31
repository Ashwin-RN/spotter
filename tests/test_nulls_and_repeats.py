"""What an assistant sends twice, sends as null or sends blank, and what the record holds afterwards.

A repeat is what the record holds now, never only the key an entry was written under. A field sent as null is a field
not sent, but where a null clears one. Synthetic data only; no network; in-process clients only."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import db, fitness_store, import_store, measure_store, reading, services
from app.services import consent, entries
from tests.conftest import rpc
from tests.test_rebirth_activity_surfaces import listed
from tests.test_rebirth_memory import DAY, NOW, choose, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

TODAY = DAY.isoformat()
EARLIER = (DAY - timedelta(days=5)).isoformat()


@pytest.fixture
def ask(site):
    """ask(function, **arguments): one call by the signed-in person, every store switched."""
    client, token, uid, clock = site

    def ask(function, **arguments):
        out = rpc(client, "tools/call", {"name": function, "arguments": arguments}, token=token)
        assert out.status_code == 200, out.text[-400:]
        return out.json()["result"]["structuredContent"]

    ask.uid, ask.clock, ask.client, ask.token = uid, clock, client, token
    return ask


def day(ask, on=TODAY) -> dict:
    [found] = ok(ask("get_log", date=on))["days"]
    return found


@pytest.fixture(params=["old", "switched"])
def either(request, monkeypatch):
    """An account on the old tables, then one with every store switched, both at noon of DAY."""
    if request.param == "switched":
        return request.getfixturevalue("person")
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    return request.getfixturevalue("make_user")(time_zone="UTC").id


# ---------------------------------------------------------------- a repeat is what the record holds now

RICE = {"description": "Rice", "kcal": 200, "meal": "lunch"}
EGG = {"description": "Egg", "kcal": 70, "meal": "lunch"}


def foods(uid) -> list:
    model = fitness_store.FoodLog
    with db.new_session() as s:
        return sorted(row.description for row in s.scalars(select(model).where(
            model.user_id == uid, model.deleted_at.is_(None))))


def eat(uid, *some, **more):
    return ok(services.log_food(uid, {"date": TODAY, "entries": list(some), **more}, "claude"))


def drop(uid, kind, entry_id):
    ok(entries.delete_entry(uid, kind, entry_id, "web"))


def test_a_meal_with_a_food_gone_from_every_log_of_it_is_written_again(either):
    first, second = eat(either, RICE, EGG), eat(either, RICE, EGG, allow_repeat=True)
    for logged in (first, second):
        [egg] = [e["id"] for e in logged["entries"] if e["description"] == "Egg"]
        drop(either, "food_entry", egg)
    again = eat(either, RICE, EGG)
    assert again["duplicate"] is False and [e["description"] for e in again["entries"]] == ["Rice", "Egg"]
    assert foods(either) == ["Egg", "Rice", "Rice", "Rice"]


def test_a_meal_is_a_repeat_while_each_of_its_foods_is_there(either):
    first, second = eat(either, RICE, EGG), eat(either, RICE, EGG, allow_repeat=True)
    drop(either, "food_entry", first["ids"][1])   # the first's egg
    drop(either, "food_entry", second["ids"][0])  # the second's rice
    again = eat(either, EGG, RICE)
    assert again["duplicate"] is True and again["ids"] == [first["ids"][0], second["ids"][1]]
    assert foods(either) == ["Egg", "Rice"]


def test_two_of_one_food_need_two_there(either):
    two = eat(either, RICE, RICE, EGG)
    eat(either, RICE, RICE, EGG, allow_repeat=True)
    assert eat(either, RICE, RICE, EGG)["ids"] == two["ids"]
    for entry in two["ids"][:2]:
        drop(either, "food_entry", entry)
    assert eat(either, RICE, RICE, EGG)["duplicate"] is True  # the second log still holds both
    rows = ok(services.get_log(either, date=TODAY))["days"][0]["food"]["meals"]["lunch"]
    drop(either, "food_entry", next(r["id"] for r in rows if r["description"] == "Rice"))
    assert eat(either, RICE, RICE, EGG)["duplicate"] is False


IMPORTED = [
    ("bodyweight", {"weight": 80}, {"kg": 81}, lambda uid: services.log_bodyweight(uid, {"kg": 80}, "claude")),
    ("measurement", {"measurement_kind": "waist", "value": 84}, {"value": 85},
     lambda uid: services.log_measurement(uid, {"kind": "waist", "value": 84}, "claude")),
    ("cardio_entry", {"exercise": "Outdoor Run", "minutes": 30, "distance": 5}, {"minutes": 40},
     lambda uid: services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5}, "claude")),
    ("food_entry", {"entries": [{"description": "Rice", "kcal": 200, "meal": "lunch"}]}, {"kcal": 300},
     lambda uid: eat(uid, RICE))]


@pytest.mark.parametrize("kind, row, change, log", IMPORTED, ids=[one[0] for one in IMPORTED])
def test_an_imported_entry_changed_since_is_no_repeat_of_what_it_was(either, kind, row, change, log):
    """An import's entry keeps the key it came under, through an edit too. In the tables before the new stores a changed
    weigh-in, measurement or cardio entry is still the same log said twice (tests/test_import.py): only a meal is not."""
    sent = {"rows": [{"kind": kind, "date": TODAY, **row}], "weight_unit": "kg", "distance_unit": "km",
            "length_unit": "cm"}
    seen = ok(services.import_entries(either, {**sent, "dry_run": True}, "claude"))
    more = {"token": seen["token"]} if seen.get("token") else {}
    done = ok(services.import_entries(either, {**sent, **more, "dry_run": False}, "claude"))
    assert done["row_outcomes"]["written"] == 1, done
    model = entries.entry_kinds()[kind]
    with db.new_session() as s:
        entry = s.scalar(select(model.id).where(model.user_id == either))
    asked = ok(log(either))
    assert asked["duplicate"] is True  # as it was imported: the repeat is caught
    ok(entries.edit_entry(either, kind, entry, change, "web"))
    asked = ok(log(either))
    assert asked["duplicate"] is False


def test_a_repeat_is_still_a_repeat(either):
    logs = [lambda: services.log_bodyweight(either, {"kg": 80}, "claude"),
            lambda: services.log_measurement(either, {"kind": "waist", "value": 84}, "claude"),
            lambda: services.log_measurement(either, {"kind": "steps", "value": 5000}, "claude"),
            lambda: services.log_cardio(either, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5,
                                                 "speed_kmh": 10}, "claude"),
            lambda: services.log_cardio(either, {"exercise": "Outdoor Run", "minutes": 31, "distance_km": 5}, "claude"),
            lambda: eat(either, RICE, EGG)]
    for log in logs:
        first, second = ok(log()), ok(log())
        assert (first["duplicate"], second["duplicate"]) == (False, True)
        assert first.get("id", first.get("ids")) == second.get("id", second.get("ids"))


# ---------------------------------------------------------------- a day's total, and the moment of an amount

def measure(uid, value, kind="steps", **more):
    return ok(services.log_measurement(uid, {"kind": kind, "value": value, **more}, "claude"))


@pytest.mark.parametrize("kind, values", [("steps", (5000, 7500, 5000)), ("water_ml", (500, 750, 500)),
                                          ("waist", (90, 95, 90)), ("sleep_hours", (7, 8, 7))])
def test_a_total_put_back_is_written(either, kind, values):
    for value in values:
        out = measure(either, value, kind)
        assert out["duplicate"] is False
    again = measure(either, values[-1], kind)  # and sent again, that one is the repeat
    assert again["duplicate"] is True and again["id"] == out["id"]
    [held] = ok(services.get_log(either, date=TODAY))["days"][0]["measurements"]
    assert held["value"] == values[-1]


def test_a_total_after_an_amount_added_is_written(person):
    measure(person, 500, "water_ml")
    measure(person, 250, "water_ml", mode="increment")
    out = measure(person, 500, "water_ml")
    assert out["duplicate"] is False and out["day"]["value"] == 500


def test_an_amount_a_later_total_took_the_place_of_is_a_new_one(person):
    measure(person, 250, "water_ml", mode="increment")
    assert measure(person, 250, "water_ml", mode="increment")["duplicate"] is True
    measure(person, 1000, "water_ml")
    out = measure(person, 250, "water_ml", mode="increment")
    assert out["duplicate"] is False and out["day"]["value"] == 1250
    assert measure(person, 250, "water_ml", mode="increment")["duplicate"] is True


def test_a_timed_total_sent_again_behind_a_later_amount_is_a_repeat(person):
    at = f"{TODAY}T08:00:00+00:00"
    first = measure(person, 500, "water_ml", occurred_at=at)
    measure(person, 250, "water_ml", mode="increment", occurred_at=f"{TODAY}T10:00:00+00:00")
    again = measure(person, 500, "water_ml", occurred_at=at)
    assert again["duplicate"] is True and again["id"] == first["id"] and again["day"]["value"] == 750


MOMENTS = [f"{TODAY}T{t}" for t in ("08:00:00+00:00", "08:00:00Z", "13:30:00+05:30", "03:00:00-05:00",
                                    "08:00:00.000+00:00")]


@pytest.mark.parametrize("kind", ["water_ml", "steps"])
def test_one_moment_is_one_moment_in_any_offset(person, kind):
    first = measure(person, 250, kind, mode="increment", occurred_at=MOMENTS[0])
    for moment in MOMENTS:
        out = measure(person, 250, kind, mode="increment", occurred_at=moment)
        assert out["duplicate"] is True and out["id"] == first["id"] and out["day"]["value"] == 250, moment
    assert measure(person, 250, kind, mode="increment", occurred_at=f"{TODAY}T08:00:01Z")["day"]["value"] == 500


def test_an_edit_and_its_undo_keep_the_moment(person):
    first = measure(person, 250, "water_ml", mode="increment", occurred_at=MOMENTS[2])
    ok(entries.edit_entry(person, "measurement", first["id"], {"value": 300}, "claude"))
    for moment in MOMENTS:
        assert measure(person, 300, "water_ml", mode="increment", occurred_at=moment)["duplicate"] is True
    ok(entries.restore_entry(person, "measurement", first["id"], "claude", undo_edit=True))
    for moment in MOMENTS:
        assert measure(person, 250, "water_ml", mode="increment", occurred_at=moment)["duplicate"] is True


# ---------------------------------------------------------------- an edit with a blank date

def one_of_each(ask) -> dict:
    """{kind: (entry id, revision)}: one entry of every kind edit_entry changes, five days ago."""
    logs = {"lifts": {"parts": [{"movement": "Back Squat", "weight_kg": 60, "reps": 5}]},
            "cardio": {"parts": [{"movement": "Outdoor Run", "minutes": 30, "distance_km": 5}]},
            "bodyweight": {"details": {"kg": 80}}, "measurement": {"details": {"kind": "waist", "value": 84}},
            "food": {"details": {"entries": [RICE]}}}
    made = {}
    for kind, sent in logs.items():
        out = ok(ask("log", kind=kind, date=EARLIER, **sent))
        made[kind] = (out["id"], out["revision"]) if "id" in out else (out["ids"][0], out["entries"][0]["revision"])
    from app.services import context_activity
    climb = context_activity.record_climb(ask.uid, on=DAY - timedelta(days=5), scale="V", grade="V4", attempts=2,
                                          completed=True, key="climb-0001", approved=True)
    made["climb"] = (climb["id"], 1)
    said = ok(ask("log", kind="day", date=EARLIER, details={"about": "training", "state": "missed"}))
    made["day"] = (said["id"], 1)
    for kind, details in (("event", {"about": "ill", "word": "flu"}), ("number", {"about": "energy", "value": 7}),
                          ("taken", {"name": "Zorb pill", "count": 1})):
        made[kind] = (ok(ask("log", kind=kind, date=EARLIER, details=details))["id"], 1)
    return made


@pytest.mark.parametrize("blank", ["", "   "])
def test_an_edit_with_a_blank_date_is_refused_for_every_kind(ask, blank):
    more = {"lifts": {"notes": "x"}, "cardio": {"minutes": 40}, "bodyweight": {"kg": 81}, "measurement": {"value": 85},
            "food": {"kcal": 250}, "climb": {"attempts": 3}, "day": {"state": "rest"}, "event": {"word": "a cold"},
            "number": {"value": 6}, "taken": {"details": {"count": 2}}}
    made = one_of_each(ask)
    assert set(made) == set(more) == {k for k in reading.EDIT if k not in ("context", "thing", "exercise")}  # a thing and what a lift works are of no day
    before = json.dumps(day(ask, EARLIER), sort_keys=True)
    for kind, (entry, revision) in made.items():
        out = ask("edit_entry", kind=kind, entry_id=entry, revision=revision, date=blank, **more[kind])
        assert out["error"] == "invalid_date" and "date is empty." in out["message"], (kind, out)
        table = {"lifts": "lift_session", "cardio": "cardio_entry", "food": "food_entry"}.get(kind, kind)
        alone = entries.edit_entry(ask.uid, table, entry, {"date": blank}, "web")
        assert alone["error"] == "invalid_date", (kind, alone)
    assert json.dumps(day(ask, EARLIER), sort_keys=True) == before


# ---------------------------------------------------------------- a null is a field not sent

LOGS = {
    "lifts": {"parts": [{"movement": "Back Squat", "weight_kg": 60, "reps": 5}]},
    "cardio": {"parts": [{"movement": "Outdoor Run", "minutes": 30, "distance_km": 5}]},
    "bodyweight": {"details": {"kg": 80}},
    "measurement": {"details": {"kind": "waist", "value": 84}},
    "food": {"details": {"entries": [{**RICE, "protein_g": 4}]}},
    "context": {"details": {"text": "Left knee is sore", "kind": "limit", "about": ["body"], "lasts": "until changed"}}}


def shown(tools, function) -> dict:
    return tools[function]["inputSchema"]


def filled(schema, node, value, wide=()):
    """value with every other field its published schema names, sent as null, at every depth."""
    node = node or {}
    if "$ref" in node:
        node = schema["$defs"][node["$ref"].rsplit("/", 1)[-1]]
    options = [o for o in node.get("anyOf", [node]) if o.get("type") != "null"]
    for option in options:
        if "$ref" in option:
            option = schema["$defs"][option["$ref"].rsplit("/", 1)[-1]]
        if isinstance(value, dict) and "properties" in option:
            out = {name: filled(schema, option["properties"].get(name), one) for name, one in value.items()}
            return {**{name: None for name in option["properties"] if name not in wide}, **out}
        if isinstance(value, list) and "items" in option:
            return [filled(schema, option["items"], one) for one in value]
    return value


def record(ask, function, **sent):
    """What a call answers, less what tells one entry from another."""
    out = json.dumps(ask(function, **sent), sort_keys=True)
    return out


@pytest.mark.parametrize("kind", list(LOGS))
@pytest.mark.parametrize("how", ["plain", "item", "text"])
def test_log_with_every_other_field_null_is_log_without_them(ask, kind, how):
    choose(ask.uid, True, True)
    schema = shown(listed(ask.client, ask.token), "log")
    full = filled(schema, schema, {"kind": kind, **LOGS[kind]})
    assert None in full.values() and full["items"] is None
    for row in full.get("parts") or (full.get("details") or {}).get("entries") or ():
        assert None in row.values() or kind == "food"
    if how == "item":
        full = {**{name: None for name in full}, "items": [{k: v for k, v in full.items() if k not in ("items", "key")}]}
    if how == "text":
        full = {**full, **{name: json.dumps(full[name]) for name in ("parts", "details") if full[name] is not None}}
    out = ok(ask("log", **full))
    assert "error" not in json.dumps(out)
    held = json.dumps(day(ask))
    assert {"lifts": '"weight_kg": 60', "cardio": '"distance_km": 5', "bodyweight": '"kg": 80', "food": '"protein_g": 4',
            "measurement": '"value": 84', "context": '"days"'}[kind] in held or kind == "context", held


CHANGES = {"lifts": {"sets": [{"exercise": "Back Squat", "weight_kg": 65, "reps": 5}]}, "cardio": {"distance_km": 6},
           "bodyweight": {"kg": 81}, "measurement": {"value": 85}, "food": {"kcal": 250}, "climb": {"attempts": 3}}
OTHER_UNIT = {"lifts": {"sets": [{"exercise": "Back Squat", "weight_lb": 140, "reps": 5}]}, "cardio": {"distance_mi": 4},
              "bodyweight": {"lb": 178}}


@pytest.mark.parametrize("changes", [CHANGES, OTHER_UNIT], ids=["metric", "other"])
@pytest.mark.parametrize("item", [False, True])
def test_an_edit_with_every_other_field_null_is_the_edit(ask, changes, item):
    made = one_of_each(ask)
    schema = shown(listed(ask.client, ask.token), "edit_entry")
    for kind, change in changes.items():
        entry, revision = made[kind]
        full = filled(schema, schema, {"kind": kind, "entry_id": entry, "revision": revision, **change})
        assert full["distance"] is None and full["weight"] is None and full["date"] is None
        if item:
            full = {"key": None, "items": [{k: v for k, v in full.items() if k not in ("items", "key")}]}
        out = ok(ask("edit_entry", **full))
        assert "nothing changed" not in json.dumps(out)
        row = entries.get_entry(ask.uid, out.get("kind") or out["results"][0]["kind"], entry)["entry"]
        assert row["date"] == EARLIER, (kind, row)


def test_the_nulls_that_clear_still_do(ask):
    run = ok(ask("log", kind="cardio", parts=[{"movement": "Outdoor Run", "minutes": 30, "distance_km": 5}],
                 details={"avg_hr": 140}, notes="windy"))
    held = lambda: day(ask)["cardio"][0]  # noqa: E731
    ok(ask("edit_entry", kind="cardio", entry_id=run["id"], revision=held()["revision"], avg_hr=None))
    assert held()["avg_hr"] is None and held()["notes"] == "windy"
    ok(ask("edit_entry", kind="run", entry_id=run["id"], revision=held()["revision"], notes=None))
    assert not held()["notes"] and held()["distance_km"] == 5
    for null in ({"distance": None}, {"distance_km": None}, {"distance_mi": None},
                 {"distance": None, "distance_km": None, "distance_mi": None}):
        assert held()["distance_km"] == 5
        ok(ask("edit_entry", kind="cardio", entry_id=run["id"], revision=held()["revision"], **null))
        assert held()["distance_km"] is None, null
        ok(ask("restore_entry", kind="cardio", entry_id=run["id"], revision=held()["revision"], undo_edit=True))
    rice = ok(ask("log", kind="food", details={"entries": [{**RICE, "protein_g": 4, "portion": "a bowl"}]}))
    ok(ask("edit_entry", kind="food", entry_id=rice["ids"][0], revision=1, protein_g=None, portion=None))
    row = entries.get_entry(ask.uid, "food_entry", rice["ids"][0])["entry"]
    assert row["protein_g"] is None and row["portion"] is None and row["kcal"] == 200


def entries_note(memory, uid, note_id):
    with db.new_session() as s:
        return memory._owned(s, uid, note_id)


def test_the_nulls_that_clear_a_notes_fields_and_a_target_still_do(ask):
    choose(ask.uid, True, True)
    note = ok(ask("log", kind="note", details={"text": "Left knee is sore", "kind": "constraint", "subject": "body",
                                               "body_region": "knee", "lasts": "until changed"}))["note"]
    assert note["about"] == ["knee", "body"]
    ok(ask("edit_entry", kind="note", entry_id=note["id"], revision=note["revision"], body_region=None, date=None,
           notes=None, sets=None))
    from app.services import memory
    now = entries_note(memory, ask.uid, note["id"])
    assert (memory.names(now.about), now.text, now.revision) == (["word:body"], "Left knee is sore", note["revision"] + 1)
    ok(ask("update_settings", calorie_target_kcal=2000, protein_target_g=150))
    ok(ask("update_settings", calorie_target_kcal=None, time_zone=None))
    from app.models import User
    with db.new_session() as s:
        user = s.get(User, ask.uid)
        assert (user.calorie_target_kcal, user.protein_target_g, user.time_zone) == (None, 150, "UTC")


@pytest.mark.parametrize("function", ["get_log", "get_figures", "get_progress", "get_data", "import_entries", "find_food",
                                      "set_goal", "save_routine", "send_feedback", "list_exercises", "guide"])
def test_every_function_takes_its_other_fields_as_null(ask, function):
    ok(ask("log", kind="bodyweight", details={"kg": 80}))
    given = {"get_figures": {"show": ["weight"]}, "get_data": {"area": "weigh_ins"}, "find_food": {"query": "zzz"},
             "import_entries": {"rows": [{"kind": "bodyweight", "date": EARLIER, "weight": 80}], "weight_unit": "kg"},
             "set_goal": {"kind": "bodyweight", "target_value": 75, "target_date": "2027-02-01"},
             "save_routine": {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 5}]},
             "send_feedback": {"text": "hello"}, "guide": {"topic": "food"}}.get(function, {})
    schema = shown(listed(ask.client, ask.token), function)
    full = filled(schema, schema, given)
    out = ask(function, **full)
    assert "is not" not in str(out.get("message", "")) and "must be" not in str(out.get("message", "")), out
    if function != "find_food":
        ok(out)


def test_a_null_beside_a_value_is_refused_on_no_kind(ask):
    """The same thing by its other name, null: nothing was sent there."""
    for sent in ({"kind": "lifts", "parts": [{"movement": "Bench Press", "weight": None, "weight_kg": 60, "reps": 5}]},
                 {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 20, "distance": None, "distance_mi": 2}]},
                 {"kind": "bodyweight", "details": {"kg": 80, "lb": None, "weight": None}, "allow_repeat": None},
                 {"kind": "food", "calories": None, "details": {"entries": [{**RICE, "calories": None}]}}):
        ok(ask("log", **sent))


@pytest.mark.parametrize("sent", [
    {"kind": "bodyweight", "details": {"kg": 80}, "mood": {"a": None}},
    {"kind": "bodyweight", "details": {"kg": 80, "mood": {"a": None}}},
    {"kind": "lifts", "parts": [{"movement": "bench", "weight": 60, "reps": 5, "mood": {"a": None}}]},
    {"items": [{"kind": "bodyweight", "details": {"kg": 80}, "mood": {"a": None}}]}])
def test_a_field_spotter_does_not_know_is_not_emptied_of_its_nulls(ask, sent):
    out = ask("log", **sent)
    assert "error" in out and "mood' is not a field" in str(out)
    [day] = ok(services.get_log(ask.uid, date=TODAY))["days"]
    assert day["readings"] == [] and day["sessions"] == []
