"""One way to change an entry: one opening for an edit, a delete and a restore, one move to the next revision, which says
when it was, what is sent beside another used or refused, a number refused in the unit it was sent in, and every change
by whoever asked for it.

Each rule is held for every kind that goes the same way. Every store switched; made-up data; no network; the clock is
frozen."""

import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from app import calllog, db, import_store, mcp_server, measure_store, memory_store, services, weight_store
from app.mcp_server import JwksTokenVerifier, UserinfoClient
from app.models import User
from app.services import consent, context_activity, import_file, import_parts, import_undo, imports, memory
from tests.conftest import claims, rpc, settings, sign
from tests.test_web import only_user, post, seam, sign_in, web_client  # noqa: F401 - fixtures among them

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
TODAY, ON, NEXT = "2026-12-17", "2026-12-10", "2026-12-11"
UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(db, "utcnow", lambda: now[0])
    import_parts._turns.clear()
    import_parts._settled_at = None
    yield now
    import_parts._turns.clear()
    import_parts._settled_at = None


@pytest.fixture
def uid(make_user):
    return make_user().id


@pytest.fixture
def send(http, make_user):
    """An assistant's calls, through the app's own MCP endpoint."""
    person = make_user("user_01CLAIMS")
    token = sign(claims(sub=person.subject), seed=False)

    def sent(function, **arguments):
        r = rpc(http, "tools/call", {"name": function, "arguments": arguments}, token=token)
        assert r.status_code == 200, r.text[-400:]
        return r.json()["result"]["structuredContent"]
    sent.uid = person.id
    return sent


@pytest.fixture
def page(web_client):  # noqa: F811
    """A signed-in person's browser: page.get, page.post and page.uid."""
    client = web_client()
    sign_in(client)
    client.uid = only_user().id
    client.send_form = lambda path, **data: post(client, path, **data)
    return client


def ok(out):
    assert "error" not in out and "errors" not in out, out
    return out


# ---------------------------------------------------------------- one entry of each kind

RUN = {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5, "date": ON}
ROUTINE = {"name": "Legs", "lifts": [{"exercise": "Back Squat", "sets": 3, "reps": 5}]}


def measured(kind, value, **more):
    return lambda uid: ok(services.log_measurement(uid, {"kind": kind, "value": value, "date": ON, **more}, "web"))["id"]


def climb(uid):
    return context_activity.record_climb(uid, on=date.fromisoformat(ON), scale="V scale", grade="V4", attempts=3,
                                         completed=True, key="climb-0001", approved=True)["id"]


def what_was_said(uid):
    from app.services import day_facts  # not in every version these steps are run on
    return ok(day_facts.log_day(uid, {"date": ON, "about": "training", "state": "rest"}, "web"))["id"]


def saved_food(uid, kcal=100):
    return ok(services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": kcal}, "web"))["id"]


def a_routine(uid, sets=3):
    return ok(services.save_routine(uid, {**ROUTINE, "lifts": [{**ROUTINE["lifts"][0], "sets": sets}]}, "web"))["id"]


def a_program(uid, weeks=4):
    if weeks == 4:
        a_routine(uid)
    return ok(services.save_program(uid, {"name": "Base", "start_on": "2026-12-14", "blocks": [
        {"weeks": weeks, "days": [{"weekday": "monday", "routine": "Legs"}]}]}, "web"))["id"]


def note(uid):
    with db.new_session() as s:
        revision = memory.choices(s, uid)["revision"]
    ok(memory.set_choices(uid, keep=True, share=True, revision=revision))
    return ok(memory.save(uid, {"text": "No overhead pressing.", "kind": "constraint", "subject": "body"}, "web"))["id"]


def edited(kind, **changes):
    return lambda uid, entry, revision: services.edit_entry(uid, kind, entry, {**changes, "revision": revision}, "web")


# {name: (kind, how one is made, how it is changed)}
KINDS = {
    "bodyweight": ("bodyweight", lambda uid: ok(services.log_bodyweight(uid, {"kg": 80, "date": ON}, "web"))["id"],
                   edited("bodyweight", kg=81)),
    "waist": ("measurement", measured("waist", 80), edited("measurement", value=81)),
    "steps": ("measurement", measured("steps", 9000), edited("measurement", value=9500)),
    "lift_session": ("lift_session", lambda uid: ok(services.log_lifts(uid, {"date": ON, "sets": [
        {"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "web"))["id"], edited("lift_session", notes="easy")),
    "food_entry": ("food_entry", lambda uid: ok(services.log_food(uid, {"date": ON, "entries": [
        {"description": "Rice", "kcal": 500, "meal": "lunch"}]}, "web"))["ids"][0], edited("food_entry", kcal=550)),
    "cardio_entry": ("cardio_entry", lambda uid: ok(services.log_cardio(uid, RUN, "web"))["id"],
                     edited("cardio_entry", notes="windy")),
    "climb": ("climb", climb, edited("climb", grade="V5")),
    "day": ("day", what_was_said, edited("day", state="missed")),
    "saved_food": ("saved_food", saved_food, lambda uid, entry, revision: saved_food(uid, 120) and {}),
    "routine": ("routine", a_routine, lambda uid, entry, revision: a_routine(uid, 4) and {}),
    "program": ("program", a_program, lambda uid, entry, revision: a_program(uid, 6) and {}),
    "note": ("context", note, edited("context", text="No pressing at all.")),
}


def model_of(kind):
    return memory_store.MemoryNote if kind == "context" else services.entries._readable()[kind]


def row_of(kind, entry):
    with db.new_session() as s:
        return s.get(model_of(kind), entry)


# ---------------------------------------------------------------- the import, as its page and a chat send it

def by_page(uid, *rows, file=False) -> int:
    data, why = import_file.posted(json.dumps({"rows": list(rows), "units": UNITS}))
    assert why is None, why
    batch = ok(import_file.stage(uid, data))["batch"]
    import_parts.run_until_idle()
    if file:
        ok(import_file.choose(uid, batch, import_file.view(uid, batch)["version"], "all", None, None, "file"))
        import_parts.run_until_idle()
    ok(import_file.confirm(uid, batch, import_file.view(uid, batch)["version"]))
    import_parts.run_until_idle()
    return batch


def by_chat(uid, monkeypatch, *rows, in_parts) -> int:
    """The rows through import_entries. in_parts: past the limit at the yes, so the runner writes them after it."""
    sent = {"rows": list(rows), **UNITS}
    token = ok(services.import_entries(uid, sent, "claude"))["token"]
    with monkeypatch.context() as m:
        if in_parts:
            m.setattr(imports, "IMPORT_LIMIT", 0)
        done = ok(services.import_entries(uid, {**sent, "dry_run": False, "token": token}, "claude"))
    assert bool(done.get("accepted")) == in_parts, done
    import_parts.run_until_idle()
    return done["batch"]["id"]


def undo(uid, batch) -> None:
    ok(import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"]))
    import_parts.run_until_idle()


def live(uid, kind) -> list:
    model = import_store.destinations()[kind]
    with db.new_session() as s:
        return list(s.scalars(select(model.id).where(model.user_id == uid, model.deleted_at.is_(None)).order_by(model.id)))


# ---------------------------------------------------------------- an undo of an import, and whose it is

WAIST = {"kind": "measurement", "measurement_kind": "waist"}


@pytest.mark.parametrize("in_parts", [False, True], ids=["at once", "in parts"])
def test_an_import_through_chat_never_takes_the_place_of_an_entry(uid, monkeypatch, in_parts):
    """rebirth.md: "A day of the same kind that Spotter
    holds with other content keeps Spotter's". Only the page has the choice, and its undo is the page's own."""
    held = measured("waist", 80)(uid)
    batch = by_chat(uid, monkeypatch, {**WAIST, "date": ON, "value": 82}, {**WAIST, "date": "2026-12-01", "value": 83},
                    in_parts=in_parts)
    with db.new_session() as s:
        assert set(s.scalars(select(import_store.Item.outcome).where(import_store.Item.batch_id == batch))) == {"written"}
    assert held in live(uid, "measurement") and len(live(uid, "measurement")) == 2


# {name: (kind, the file's row, a new entry of the day, a day of its own for the file's entry)}
HELD = {
    **{kind: ("measurement", {"kind": "measurement", "measurement_kind": kind, "value": second},
              measured(kind, first), measured(kind, third)) for kind, (first, second, third) in {
        "waist": (80, 82, 85), "hips": (90, 92, 95), "chest": (100, 102, 105), "arm": (30, 32, 35), "thigh": (50, 52, 55),
        "sleep_hours": (7, 8, 6), "resting_hr": (60, 62, 65), "steps": (9000, 9500, 9900), "water_ml": (900, 950, 990)}.items()},
    "bodyweight": ("bodyweight", {"kind": "bodyweight", "weight": 82}, KINDS["bodyweight"][1],
                   lambda uid: ok(services.log_bodyweight(uid, {"kg": 85, "date": ON}, "web"))["id"]),
    "lift_session": ("lift_session", {"kind": "lift_session", "sets": [{"exercise": "Back Squat", "weight": 90, "reps": 5}]},
                     KINDS["lift_session"][1], lambda uid: ok(services.log_lifts(uid, {"date": ON, "sets": [
                         {"exercise": "Bench Press", "weight_kg": 60, "reps": 5}]}, "web"))["id"]),
    "food_entry": ("food_entry", {"kind": "food_entry", "entries": [{"description": "Soup", "kcal": 300, "meal": "dinner"}]},
                   KINDS["food_entry"][1], lambda uid: ok(services.log_food(uid, {"date": ON, "entries": [
                       {"description": "Dal", "kcal": 200, "meal": "lunch"}]}, "web"))["ids"][0]),
    "cardio_entry": ("cardio_entry", {"kind": "cardio_entry", "exercise": "Outdoor Run", "minutes": 40},
                     KINDS["cardio_entry"][1], lambda uid: ok(services.log_cardio(
                         uid, {"exercise": "Outdoor Run", "minutes": 20, "date": ON}, "web"))["id"]),
}


@pytest.mark.parametrize("way", ["at once", "in parts"])
@pytest.mark.parametrize("name", HELD)
def test_an_undo_never_deletes_an_entry_logged_since(uid, monkeypatch, name, way):
    """edit-history.md, decision 7: "An undo never replaces another
    entry"."""
    if way == "in parts":
        monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    kind, row, before, since = HELD[name]
    first = before(uid)
    batch = by_page(uid, {**row, "date": ON}, file=True)
    [theirs] = live(uid, kind)
    assert theirs != first
    ok(services.edit_entry(uid, kind, theirs, {"date": NEXT, "revision": 1}, "web"))
    newer = since(uid)
    undo(uid, batch)
    assert {theirs, newer} <= set(live(uid, kind))
    if name in ("waist", "hips", "chest", "arm", "thigh", "sleep_hours", "resting_hr"):
        assert first not in live(uid, kind)


HISTORIES = {"bodyweight": (weight_store.history, {"kind": "bodyweight", "weight": 82}),
             "measurement": (measure_store.history, {**WAIST, "value": 82})}


@pytest.mark.parametrize("way", ["page, at once", "page, in parts", "chat, at once", "chat, in parts"])
@pytest.mark.parametrize("kind", HISTORIES)
def test_the_history_of_an_undo_on_the_page_says_web(uid, monkeypatch, kind, way):
    """edit-history.md, decision 1: a version holds "who (web or claude)". The other three imported kinds keep no version
    of a delete, so there is nothing of theirs to name."""
    history, row = HISTORIES[kind]
    if way == "page, in parts":
        monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    batch = by_page(uid, {**row, "date": ON}) if way.startswith("page") else \
        by_chat(uid, monkeypatch, {**row, "date": ON}, in_parts=way == "chat, in parts")
    undo(uid, batch)
    assert live(uid, kind) == []
    with db.new_session() as s:
        assert s.execute(select(history.c.action, history.c.actor).where(history.c.user_id == uid)).all() == [
            ("delete", "web")]


# ---------------------------------------------------------------- a number sent in two units

@pytest.mark.parametrize("empty", [None, ""], ids=["null", "blank"])
@pytest.mark.parametrize("name", ["bodyweight kg lb 81", "cardio_entry distance_km distance_mi 6",
                                  "cardio_entry speed_kmh speed_mph 11"])
def test_an_edit_is_the_same_in_whatever_order_its_fields_come(uid, name, empty):
    """entries._stored_units says of a null in lb: "beside a weight, which cannot be empty, it is nothing sent"."""
    kind, stored, other, value = name.split()
    said = []
    for on, order in ((ON, (stored, other)), (NEXT, (other, stored))):
        entry = ok(services.log_bodyweight(uid, {"kg": 80, "date": on}, "web") if kind == "bodyweight" else
                   services.log_cardio(uid, {**RUN, "date": on}, "web"))["id"]
        sent = {stored: float(value), other: empty}
        out = services.edit_entry(uid, kind, entry, {**{f: sent[f] for f in order}, "revision": 1}, "web")
        said.append((out.get("error"), out.get("message"), out.get("changed"), (out.get("after") or {}).get(stored)))
    assert said[0] == said[1]


def test_a_null_in_lb_beside_a_date_is_what_a_null_in_kg_is(uid):
    """As it should be, by the code's own words: "A null in lb or mi stands for the stored
    field's". A weight sent as nothing is missing in either unit."""
    entry = KINDS["bodyweight"][1](uid)
    said = [services.edit_entry(uid, "bodyweight", entry, {"date": NEXT, field: None, "revision": 1}, "web")
            for field in ("kg", "lb")]
    assert said[0] == said[1] and said[0]["message"] == "kg is missing."


def test_an_assistant_s_null_in_lb_is_a_field_not_sent(send):
    """What an assistant can send of such a call."""
    for on, changes in ((ON, {"date": "2026-12-09", "lb": None}), (NEXT, {"lb": None, "kg": 81})):
        entry = ok(services.log_bodyweight(send.uid, {"kg": 80, "date": on}, "web"))["id"]
        changed = [f for f, value in changes.items() if value is not None]
        assert ok(send("edit_entry", kind="bodyweight", entry_id=entry, revision=1, **changes))["changed"] == changed


# ---------------------------------------------------------------- when an entry last changed

@pytest.mark.parametrize("ticks", ["stands still", "is set back"])
@pytest.mark.parametrize("change", ["edit", "undo"])
@pytest.mark.parametrize("name", KINDS)
def test_the_time_an_entry_changed_never_goes_back(uid, clock, name, change, ticks):
    """switch.md: updated_at is "An entry's last change ... set again on any change of the row". The clock stands still, or the host sets it back a second."""
    kind, made, edit = KINDS[name]
    entry = made(uid)
    revision = 1
    if change == "undo":
        ok(edit(uid, entry, 1))
        revision = 2
    for delete in (True, False):
        turn = services.delete_entry if delete else services.restore_entry
        ok(turn(uid, kind, entry, "web", revision=revision))
        revision += 1
    before = row_of(kind, entry).updated_at
    if ticks == "is set back":
        clock[0] -= timedelta(seconds=1)
    ok(edit(uid, entry, revision) if change == "edit" else
       services.restore_entry(uid, kind, entry, "web", True, revision=revision))
    after = row_of(kind, entry)
    assert after.revision == revision + 1 and after.updated_at >= before


@pytest.mark.parametrize("change", ["delete", "restore"])
@pytest.mark.parametrize("name", KINDS)
def test_a_delete_and_a_restore_are_an_entry_s_last_change(uid, clock, name, change):
    """switch.md, as above, and its decision 8: "Any change to the entry, a delete and a restore among them"."""
    kind, made, _ = KINDS[name]
    entry = made(uid)
    for revision, turn in enumerate((services.delete_entry, services.restore_entry)[:1 if change == "delete" else 2], 1):
        clock[0] += timedelta(minutes=1)
        ok(turn(uid, kind, entry, "web", revision=revision))
    assert row_of(kind, entry).updated_at == clock[0]


@pytest.mark.parametrize("name", ["bodyweight", "waist", "lift_session", "food_entry", "cardio_entry"])
def test_a_form_drawn_before_a_change_in_the_same_moment_is_refused(uid, name):
    """A stale form is not taken for a new one. The revision every page sends refuses it."""
    kind, made, edit = KINDS[name]
    entry = made(uid)
    ok(services.delete_entry(uid, kind, entry, "web", revision=1))
    ok(services.restore_entry(uid, kind, entry, "web", revision=2))
    drawn = services.get_entry(uid, kind, entry)
    ok(edit(uid, entry, 3))
    out = services.edit_entry(uid, kind, entry, {"date": NEXT, "revision": 3}, "web", drawn["updated_at"])
    assert out["error"] == "stale_revision"


# ---------------------------------------------------------------- an account that may not write

def closed(uid, how) -> None:
    if how == "no consent":
        ok(consent.take_back(uid, "health"))
        return
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(status="suspended"))


SWITCHED = [name for name in KINDS if name != "note"]
CALLS = {"edit": lambda uid, name, entry: KINDS[name][2](uid, entry, 1),
         "delete": lambda uid, name, entry: services.delete_entry(uid, KINDS[name][0], entry, "web", revision=1),
         "restore": lambda uid, name, entry: services.restore_entry(uid, KINDS[name][0], entry, "web", revision=1),
         "undo": lambda uid, name, entry: services.restore_entry(uid, KINDS[name][0], entry, "web", True, revision=1),
         "delete with no revision": lambda uid, name, entry: services.entries.revision_asked(
             uid, "delete_entry", KINDS[name][0], entry, may_delete=lambda _: None)}
BY_ID = [(call, name) for call in CALLS for name in SWITCHED
         if call != "edit" or name not in ("saved_food", "routine", "program")]  # those three are changed by a save


@pytest.mark.parametrize("how", ["suspended", "no consent"])
@pytest.mark.parametrize("call, name", BY_ID)
def test_an_account_that_may_not_write_is_told_so_before_an_entry_is_looked_up(uid, how, call, name):
    """No approved text gives the order. This holds each function to edit_entry's and restore_entry's: the account's say
    first."""
    entry = KINDS[name][1](uid)
    closed(uid, how)
    said = [CALLS[call](uid, name, each) for each in (entry, 999)]
    assert [out.get("error") for out in said] == ["consent_required"] * 2


@pytest.mark.parametrize("how", ["suspended", "no consent"])
def test_no_assistant_is_told_which_ids_such_an_account_has(send, how):
    """consent-and-policy.md, "Gate": the call's door asks before anything else, so the order inside shows nowhere."""
    entry = KINDS["food_entry"][1](send.uid)
    closed(send.uid, how)
    said = [send(function, kind="food_entry", entry_id=each, revision=1) for each in (entry, 999)
            for function in ("delete_entry", "restore_entry")]
    assert said[0]["error"] in ("consent_required", "account_suspended") and all(out == said[0] for out in said)


@pytest.mark.parametrize("how", ["suspended", "no consent"])
def test_no_page_tells_which_ids_such_an_account_has(page, how):
    entry = KINDS["food_entry"][1](page.uid)
    closed(page.uid, how)
    said = [page.send_form(f"/entries/food_entry/{each}/delete", revision="1") for each in (entry, 999)]
    assert said[0].status_code == said[1].status_code != 404
    assert said[0].headers.get("location") == said[1].headers.get("location")


@pytest.mark.parametrize("how", ["suspended", "no consent"])
def test_the_limit_is_asked_before_the_account_and_the_account_before_the_entry(uid, monkeypatch, how):
    """The one order of the opening, of a delete, a restore and an edit alike: the lock, the write limit, the account's
    say, then the row."""
    from app.services import entries

    def said() -> list:
        return [out["error"] for out in (services.delete_entry(uid, "food_entry", 999, "web", revision=1),
                                         services.restore_entry(uid, "food_entry", 999, "web", revision=1),
                                         services.edit_entry(uid, "food_entry", 999, {"kcal": 5, "revision": 1}, "web"))]

    assert said() == ["not_found"] * 3
    closed(uid, how)
    assert said() == ["consent_required"] * 3
    monkeypatch.setattr(entries, "check_write_limit", lambda s, user_id: {"error": "too_many_writes"})
    assert said() == ["too_many_writes"] * 3


# ---------------------------------------------------------------- a measurement's unit, range and day

LENGTHS = {"waist": (80, 5), "hips": (90, 5), "chest": (100, 5), "arm": (30, 60), "thigh": (50, 80)}


@pytest.mark.parametrize("name, unit", [("waist", "stones"), ("waist", "in"), ("steps", "stones")])
def test_a_unit_is_used_or_refused_with_no_value_beside_it(uid, name, unit):
    """test_sent_fields.py: "A field an assistant sends is used, or the answer names it as it was sent"."""
    entry = KINDS[name][1](uid)
    out = services.edit_entry(uid, "measurement", entry, {"date": NEXT, "unit": unit, "revision": 1}, "web")
    assert out.get("error") == "invalid_field"


def test_the_order_of_two_wrong_fields_changes_nothing(uid):
    entry = KINDS["bodyweight"][1](uid)
    said = [services.edit_entry(uid, "bodyweight", entry, {**dict(order), "revision": 1}, "web")
            for order in ([("lb", 9_000), ("date", "x")], [("date", "x"), ("lb", 9_000)])]
    assert said[0] == said[1] and len(said[0]["errors"]) == 2


def test_an_assistant_s_edit_takes_no_unit(send):
    """rebirth.md: "`edit_entry` takes no unit for a body size". So no assistant can send such a call."""
    entry = KINDS["waist"][1](send.uid)
    out = send("edit_entry", kind="measurement", entry_id=entry, revision=1, date=NEXT, unit="stones")
    assert out["error"] == "invalid_field" and "unit" in out["message"]


def lb_refusals(uid):
    return {"a weigh-in in lb": (services.log_bodyweight(uid, {"lb": 10}, "claude"), "lb", "kg"),
            "a set in lb": (services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_lb": 9000, "reps": 5}]},
                                               "claude"), "lb", "kg"),
            "a distance in miles": (services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, "distance_mi": 9000},
                                                        "claude"), "mi", "km"),
            "a speed in mph": (services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, "speed_mph": 900},
                                                   "claude"), "mph", "km")}


@pytest.mark.parametrize("name", ["a weigh-in in lb", "a set in lb", "a distance in miles", "a speed in mph"])
def test_a_number_out_of_range_is_refused_in_the_unit_it_was_sent_in(uid, name):
    """units.md, "The range refusals": "In the unit sent, the range moved inward"."""
    out, unit, stored = lb_refusals(uid)[name]
    assert unit in out["message"] and stored not in out["message"] + out["fix"], out


@pytest.mark.parametrize("how", ["log", "log over chat", "edit", "import"])
@pytest.mark.parametrize("kind", LENGTHS)
def test_a_size_in_inches_out_of_range_is_refused_in_inches(send, how, kind):
    """The same rule. rules.call_unit has it for inches too: "A refusal of a number sent in the call's unit (lb, mi, in),
    said in that unit"."""
    uid = send.uid
    held, wrong = LENGTHS[kind]
    if how == "import":
        out = services.import_entries(uid, {"rows": [{"kind": "measurement", "measurement_kind": kind, "date": ON,
                                                      "value": wrong}], **UNITS, "length_unit": "in"}, "claude")["failed"][0]
        said = json.dumps(out)
    else:
        out = (services.log_measurement(uid, {"kind": kind, "value": wrong, "unit": "in"}, "claude") if how == "log" else
               send("log", kind="measurement", details={"kind": kind, "value": wrong, "unit": "in"}) if how != "edit" else
               services.edit_entry(uid, "measurement", measured(kind, held)(uid),
                                   {"value": wrong, "unit": "in", "revision": 1}, "web"))
        assert out["error"] == "invalid_field"
        said = out["message"] + out["fix"]
    assert f"{wrong} in " in said and "cm" not in said, said


PARTS = {"water_ml": 1, "steps": 10}


@pytest.fixture
def moved_west(uid, clock):
    """moved_west(kind) -> the ids of 3 entries dated the 20th, where it was that day, for a person whose day is now the
    19th. All 3 are today's: an amount of 15,000 ml, then 5,000 for the day so far, then 10,000 more."""
    def made(kind):
        clock[0] = datetime(2026, 12, 19, 13, tzinfo=timezone.utc)
        ok(services.update_settings(uid, {"time_zone": "Pacific/Auckland"}, "web"))
        ids = []
        for value, mode in ((15_000, "increment"), (5_000, "total"), (10_000, "increment")):
            ids.append(ok(services.log_measurement(uid, {"kind": kind, "value": value * PARTS[kind], "mode": mode,
                                                         "date": "2026-12-20"}, "web"))["id"])
        ok(services.update_settings(uid, {"time_zone": "America/New_York"}, "web"))
        return ids
    return made


def day_total(uid, kind):
    with db.new_session() as s:
        return [d.value for d in measure_store.days(s, uid, kinds=(kind,), today=date(2026, 12, 19))]


@pytest.mark.parametrize("which", [0, 1, 2], ids=["the first amount", "the day so far", "the second amount"])
@pytest.mark.parametrize("kind", PARTS)
def test_an_entry_dated_ahead_goes_onto_today_when_the_day_stays_as_it_is(uid, moved_west, kind, which):
    """stage-6.md: "An entry dated after today counts as today's". It leaves no day, so no day can lose it."""
    ids = moved_west(kind)
    assert day_total(uid, kind) == [15_000 * PARTS[kind]]
    ok(services.edit_entry(uid, "measurement", ids[which], {"date": "2026-12-19", "revision": 1}, "web"))
    assert day_total(uid, kind) == [15_000 * PARTS[kind]]


@pytest.mark.parametrize("kind", PARTS)
def test_an_entry_that_holds_an_amount_back_does_not_leave_its_day(uid, kind):
    """The same guard where it is right: the day it leaves would be past its limit."""
    ids = [measured(kind, value * PARTS[kind], mode=mode)(uid)
           for value, mode in ((10_000, "increment"), (5_000, "total"), (10_000, "increment"))]
    top = 20_000 * PARTS[kind]
    ok(services.log_measurement(uid, {"kind": kind, "value": 5 * PARTS[kind], "mode": "increment", "date": ON}, "web"))
    out = services.edit_entry(uid, "measurement", ids[1], {"date": NEXT, "revision": 1}, "web")
    assert out["error"] == "invalid_field" and f"{top:,}" in out["message"]
