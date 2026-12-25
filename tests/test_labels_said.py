"""The words of a label (contract figures-phase-2, 2d): when two are one, the ones held before that an answer lists beside a
new one, and one word changed in every entry, on the real functions and through the published call. Synthetic data only; no
network."""
import csv
import io
import json
from datetime import date, timedelta

import pytest
from sqlalchemy import event, select

from app import db, details, fitness_store, services, shapes
from app.models import CallLog
from app.services import labels
from tests.conftest import rpc
from tests.live import CardioEntry, Climb, EntryVersion, LiftSession, LiftSet
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

FREE = [row for row in shapes.DETAILS if row.kept == shapes.LABEL and not row.states]
KINDS = {"set": "lift_session", "lift_session": "lift_session", "cardio_entry": "cardio_entry", "climb": "climb"}
MODELS = {"lift_session": LiftSession, "cardio_entry": CardioEntry, "climb": Climb}


@pytest.fixture
def uid(make_user):
    return make_user(weight_unit="kg", distance_unit="km").id


def today(uid) -> date:
    from app import users
    from app.models import User
    with db.new_session() as s:
        return users.today_for(s.get(User, uid))


def lifted(uid, *sets, ago=0, by="web", **more) -> dict:
    """A workout of its own: a set for each dict of details given."""
    rows = [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5, **({"details": said} if said else {})} for said in sets]
    return ok(services.log_lifts(uid, {"date": (today(uid) - timedelta(days=ago)).isoformat(), "new_session": True,
                                       "sets": rows, **more}, by))


def ran(uid, ago=0, by="web", minutes=30, **said) -> dict:
    return ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": minutes, "allow_repeat": True, "details": said,
                                        "date": (today(uid) - timedelta(days=ago)).isoformat()}, by))


def climbed(uid, **said) -> dict:
    now = db.utcnow()
    with db.session_scope() as s:
        row = Climb(user_id=uid, date=today(uid), scale="V", grade="V4", attempts=2, completed=False, details=details.dump(said),
                    logged_by="web", dedupe_key=f"climb-{now.isoformat()}")
        s.add(row)
        s.flush()
        return {"id": row.id, "summary": ""}


def with_said(uid, level, said) -> dict:
    """An entry whose set, or whose whole, has this said of it."""
    if level == "set":
        return lifted(uid, said)
    if level == "lift_session":
        return lifted(uid, None, details=said)
    return ran(uid, **said) if level == "cardio_entry" else climbed(uid, **said)


def edited(uid, entry, changes, kind="cardio_entry", by="web") -> dict:
    return ok(services.edit_entry(uid, kind, entry, changes, by))


def renamed(uid, label, was, now, by="web") -> dict:
    return services.edit_entry(uid, "label", None, {"label": label, "from": was, "to": now}, by)


def words(entry, name, level="cardio_entry") -> list:
    with db.new_session() as s:
        if level == "set":
            return [details.load(x.details).get(name) for x in s.scalars(
                select(LiftSet).where(LiftSet.session_id == entry).order_by(LiftSet.id))]
        return details.load(s.get(MODELS[KINDS[level]], entry).details).get(name)


def stands(entry, kind="cardio_entry") -> tuple:
    """(the revision, how many versions are kept) of an entry."""
    with db.new_session() as s:
        return s.get(MODELS[kind], entry).revision, len(s.scalars(select(EntryVersion.id).where(
            EntryVersion.kind == kind, EntryVersion.entry_id == entry)).all())


def reads_of_words(work) -> int:
    """How many statements look for the words of a label while work runs."""
    seen, engine = [], db.get_engine()

    def saw(_connection, _cursor, statement, *_):
        if "details LIKE" in statement:
            seen.append(statement)
    event.listen(engine, "before_cursor_execute", saw)
    try:
        work()
    finally:
        event.remove(engine, "before_cursor_execute", saw)
    return len(seen)


# ---------------------------------------------------------------- when two words are one

ONE = [("Pegasus", "pegasus"), ("blue Pegasus", "Blue-Pegasus"), ("blue  pegasus", "BLUE PEGASUS"), ("road bike", "road bikes"),
       ("close grip", "close-grip"), ("Close Grip", "closegrip"), ("crimp", "crimps"), ("river loop", "River Loop"),
       ("seat 4", "Seat 4"), ("no touch", "no-touch"), ("overhang", "Overhangs"), ("pin 12", "pin  12"),
       ("blue band", "blue bands"), ("league", "League"), ("The Nose", "the nose")]
TWO = [("Pegasus", "blue Pegasus"), ("seat 4", "seat 5"), ("pin 1", "pin 12"), ("blue band", "red band"), ("slab", "slap"),
       ("road bike", "race bike"), ("Sam", "Pam"), ("river loop", "river path"), ("doubles", "singles"), ("paused", "pause"),
       ("close grip", "wide grip"), ("no touch", "touch"), ("Pegasus 39", "Pegasus 40"), ("league", "cup"),
       ("new chain", "chain")]


@pytest.mark.parametrize("a, b, one", [(*pair, True) for pair in ONE] + [(*pair, False) for pair in TWO])
def test_thirty_pairs_of_words_half_one_and_half_two(uid, a, b, one):
    assert (len(ONE), len(TWO)) == (15, 15)
    ran(uid, gear=[a])
    out = ran(uid, gear=[b])
    assert out["summary"].endswith(f"New gear: {b}. Held before: {a}.") != one
    assert ("error" in renamed(uid, "gear", b, "other")) is False
    with db.new_session() as s:  # the word is in both entries, or in the one that was given it
        assert sum(details.load(x) == {"gear": ["other"]} for x in s.scalars(
            select(CardioEntry.details).where(CardioEntry.user_id == uid))) == 1 + one


# ---------------------------------------------------------------- the words held before a new one

@pytest.mark.parametrize("row, level", [(row, level) for row in FREE for level in row.of], ids=lambda x: getattr(x, "name", x))
def test_a_new_word_of_every_kind_lists_those_held_and_a_held_one_nothing(uid, row, level):
    first = with_said(uid, level, {row.name: ["blue Pegasus"]})
    assert "Held before" not in first["summary"]
    with_said(uid, level, {row.name: ["road bike"]})
    third = with_said(uid, level, {row.name: ["ROAD BIKES"]})
    assert "Held before" not in third["summary"]
    kind, said = KINDS[level], {row.name: ["Pegasus"]}
    change = {"set_details": [{"exercise": "Bench Press", "set_number": 1, **said}]} if level == "set" else {"details": said}
    out = edited(uid, third["id"], change, kind)
    ends = f"New {row.label.lower()}: Pegasus. Held before: ROAD BIKES, blue Pegasus."
    assert out["summary"].endswith(ends) and out["summary"].count("Held before") == 1
    again = edited(uid, first["id"], change, kind)
    assert "Held before" not in again["summary"] and again["changed"]
    if level != "climb":  # log takes no climb
        ends = f"New {row.label.lower()}: Zoom. Held before: Pegasus, road bike."
        assert with_said(uid, level, {row.name: ["Zoom", "pegasus"]})["summary"].endswith(ends)


def test_a_whole_list_of_sets_and_an_add_to_a_session_say_it_too(uid):
    lifted(uid, {"technique": ["paused"]}, ago=1)
    entry = lifted(uid, None)["id"]
    out = ok(services.log_lifts(uid, {"sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5, "details": {
        "technique": ["close grip"], "setup": ["pin 12"]}}]}, "web"))
    assert out["id"] == entry and out["summary"].endswith("New technique: close grip. Held before: paused.")
    sets = [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5, "details": {"technique": ["tempo"], "setup": ["seat 4"]}}]
    out = edited(uid, entry, {"sets": sets}, "lift_session")
    assert out["summary"].endswith(
        "New technique: tempo. Held before: close grip, paused. New setup: seat 4. Held before: pin 12.")


def test_at_most_5_the_last_used_first_whatever_was_logged_last(uid):
    for n, word in enumerate(("one", "two", "three", "four", "five", "six")):
        ran(uid, ago=n, gear=[word])
    lifted(uid, None, ago=2, details={"gear": ["belt"]})  # a workout's gear is gear
    out = ran(uid, gear=["seven"])
    assert out["summary"].endswith("New gear: seven. Held before: one, two, belt, three, four.")


def test_a_deleted_entrys_word_is_not_held_and_neither_is_another_persons(uid, make_user):
    other = make_user().id
    ran(other, gear=["their shoes"])
    gone = ran(uid, gear=["old shoes"])["id"]
    ok(services.delete_entry(uid, "cardio_entry", gone))
    assert "Held before" not in ran(uid, gear=["Pegasus"])["summary"]
    assert ran(uid, gear=["Zoom"])["summary"].endswith("New gear: Zoom. Held before: Pegasus.")


def test_a_kind_with_a_closed_list_says_nothing_and_a_log_with_no_label_reads_nothing(uid):
    ran(uid, result="won", gear=["Pegasus"])
    said = []
    assert reads_of_words(lambda: said.append(ran(uid, result="lost"))) == 0
    assert "Held before" not in said[0]["summary"]
    assert reads_of_words(lambda: lifted(uid, {"reps_left": 2}, None, details={"effort": 7})) == 0
    assert reads_of_words(lambda: ran(uid, minutes=31)) == 0
    entry = said[0]["id"]
    assert reads_of_words(lambda: edited(uid, entry, {"minutes": 40})) == 0
    # one statement for both kinds of what is said of a set, and for the workout's
    assert reads_of_words(lambda: lifted(uid, {"technique": ["paused"], "setup": ["seat 4"]}, details={"gear": ["belt"]})) == 1


def test_an_edit_that_leaves_the_words_reads_nothing_and_a_repeat_says_nothing(uid):
    ran(uid, gear=["road bike"])
    entry = ran(uid, gear=["Pegasus"])["id"]
    assert reads_of_words(lambda: edited(uid, entry, {"details": {"effort": 7, "gear": ["Pegasus"]}})) == 0
    data = {"exercise": "Outdoor Run", "minutes": 44, "details": {"gear": ["Zoom"]}}
    assert "Held before" in ok(services.log_cardio(uid, data, "web"))["summary"]
    again = ok(services.log_cardio(uid, data, "web"))
    assert again["duplicate"] and "Held before" not in again["summary"] and "new_words" not in again


def test_through_the_published_calls_one_entry_and_several_say_it_once(site):
    client, token, *_ = site
    run = {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30}]}
    ok(call(client, token, "log", **run, details={"gear": ["road bike"]}))
    one = ok(call(client, token, "log", **{**run, "parts": [{"movement": "Outdoor Run", "minutes": 31}]},
                  details={"gear": ["Pegasus"]}))
    assert one["summary"].endswith("New gear: Pegasus. Held before: road bike.") and "new_words" not in one
    squat = {"movement": "Back Squat", "weight_kg": 100, "reps": 5}
    out = ok(call(client, token, "log", items=[
        {**run, "parts": [{"movement": "Outdoor Run", "minutes": 32}], "details": {"gear": ["Zoom"]}},
        {**run, "parts": [{"movement": "Outdoor Run", "minutes": 33}], "details": {"gear": ["zoom"]}},
        {"kind": "lifts", "parts": [squat], "details": {"gear": ["belt"]}}]))
    said = [row["summary"] for row in out["results"]]
    assert said[0].endswith("New gear: Zoom. Held before: Pegasus, road bike.") and "Held before" not in said[1]
    assert said[2].endswith("New gear: belt. Held before: zoom, Pegasus, road bike.") and said[2].count("New gear") == 1
    change = {"kind": "cardio_entry", "entry_id": one["id"], "revision": one["revision"]}
    alone = ok(call(client, token, "edit_entry", **change, details={"gear": ["Vomero"]}))
    assert alone["summary"].endswith("Held before: belt, zoom, Pegasus, road bike.") and "new_words" not in alone
    both = ok(call(client, token, "edit_entry", items=[{**change, "revision": alone["revision"], "details": {"gear": ["Kayano"]}}]))
    assert both["results"][0]["summary"].count("New gear: Kayano. Held before: belt, zoom, Vomero, road bike.") == 1


def test_an_answer_of_several_too_long_to_send_still_ends_with_the_words(site):
    client, token, uid, _ = site
    ran(uid, gear=["road bike"])
    many = [{"movement": name, "weight_kg": 60 + n, "reps": 5, "technique": ["slow on the way down"]} for n, name in enumerate((
        "Bench Press", "Back Squat", "Deadlift", "Barbell Row", "Overhead Press", "Front Squat", "Romanian Deadlift",
        "Lat Pulldown", "Leg Press", "Leg Extension", "Incline Bench Press", "Hip Thrust"))]
    out = ok(call(client, token, "log", items=[{"kind": "lifts", "parts": many, "details": {"gear": ["belt"]}}]))
    said = out["results"][0]["summary"]
    assert said.startswith("12 sets of 12 lifts on ") and said.endswith("New gear: belt. Held before: road bike.")


# ---------------------------------------------------------------- one word changed everywhere

@pytest.mark.parametrize("row, level", [(row, level) for row in FREE for level in row.of], ids=lambda x: getattr(x, "name", x))
def test_every_live_entry_gets_the_new_word_with_a_version_and_a_revision_and_an_undo_gives_it_back(uid, row, level):
    kind = KINDS[level]
    mine = [with_said(uid, level, {row.name: [word]})["id"] for word in ("Pegasus", "pegasus")]
    kept = with_said(uid, level, {row.name: ["blue Pegasus 2"]})["id"]
    gone = with_said(uid, level, {row.name: ["Pegasus"]})["id"]
    ok(services.delete_entry(uid, kind, gone))
    before = {entry: stands(entry, kind) for entry in (*mine, kept, gone)}
    out = ok(renamed(uid, row.name, "PEGASUS", "blue Pegasus"))
    assert out["summary"] == f"{row.label} changed from PEGASUS to blue Pegasus in 2 entries."
    new = [["blue Pegasus"]] if level == "set" else ["blue Pegasus"]
    for entry in mine:
        revision, versions = before[entry]
        assert words(entry, row.name, level) == new and stands(entry, kind) == (revision + 1, versions + 1)
    assert all(stands(entry, kind) == before[entry] for entry in (kept, gone))
    ok(services.restore_entry(uid, kind, mine[0], "web", undo_edit=True))
    assert words(mine[0], row.name, level) == ([["Pegasus"]] if level == "set" else ["Pegasus"])
    assert words(mine[1], row.name, level) == new


def test_one_word_goes_through_workouts_and_cardio_and_only_the_sets_that_have_it(uid):
    workout = lifted(uid, {"technique": ["paused"], "reps_left": 2}, None, {"technique": ["tempo", "Paused"]},
                     details={"gear": ["belt"], "effort": 7})["id"]
    run = ran(uid, gear=["belt"], effort=5)["id"]
    assert ok(renamed(uid, "gear", "belt", "lever belt"))["summary"].endswith("in 2 entries.")
    assert words(workout, "gear", "lift_session") == words(run, "gear") == ["lever belt"]
    assert words(workout, "effort", "lift_session") == 7 and words(run, "effort") == 5
    assert ok(renamed(uid, "technique", "paused", "long pause"))["summary"].endswith("in 1 entry.")
    assert words(workout, "technique", "set") == [["long pause"], None, ["tempo", "long pause"]]
    assert words(workout, "reps_left", "set") == [2, None, None]


def test_an_entry_that_would_hold_the_new_word_twice_holds_it_once_in_its_new_spelling(uid):
    entry = ran(uid, gear=["Pegasus", "orange socks", "Blue-pegasus"])["id"]
    ok(renamed(uid, "gear", "Pegasus", "blue Pegasus"))
    assert words(entry, "gear") == ["blue Pegasus", "orange socks"]


def test_a_spelling_is_changed_and_one_that_stands_so_already_is_no_change(uid):
    first, second = ran(uid, gear=["pegasus"])["id"], ran(uid, gear=["Pegasus"])["id"]
    assert ok(renamed(uid, "gear", "pegasus", "Pegasus"))["summary"].endswith("in 1 entry.")
    assert words(first, "gear") == words(second, "gear") == ["Pegasus"] and stands(second) == (1, 0)
    out = ok(renamed(uid, "gear", "pegasus", "Pegasus"))
    assert "nothing changed" in out["summary"] and out["results"][0]["changed"] is False
    assert stands(first)[0] == 2


def test_nothing_else_of_an_entry_moves_with_its_word(uid):
    ok(services.log_bodyweight(uid, {"kg": 80}, "web"))
    entry = ran(uid, gear=["Pegasus"], effort=5)["id"]
    ok(services.log_bodyweight(uid, {"kg": 81, "mode": "reading"}, "web"))
    was = ok(services.get_entry(uid, "cardio_entry", entry))["entry"]
    ok(renamed(uid, "gear", "Pegasus", "Zoom"))
    now = ok(services.get_entry(uid, "cardio_entry", entry))["entry"]
    apart = {name for name in was if was[name] != now[name]}
    assert apart == {"details", "revision", "updated_at"} and now["details"] == {"effort": 5, "gear": ["Zoom"]}
    assert was["estimate"]["kcal"] > 0


def test_another_persons_entries_are_never_read_or_changed(uid, make_user):
    other = make_user().id
    theirs = ran(other, gear=["Pegasus"])["id"]
    out = renamed(uid, "gear", "Pegasus", "blue Pegasus")
    assert out["error"] == "not_found" and "No gear is held yet" in out["fix"]
    ran(uid, gear=["Pegasus"])
    assert ok(renamed(uid, "gear", "Pegasus", "blue Pegasus"))["summary"].endswith("in 1 entry.")
    assert words(theirs, "gear") == ["Pegasus"] and stands(theirs) == (1, 0)


def test_a_word_nobody_said_names_the_5_nearest_and_changes_nothing(uid):
    held = ["blue Pegasus", "Pegasus 39", "road bike", "belt", "chalk", "straps", "Vomero"]
    entries = [ran(uid, gear=[word])["id"] for word in held]
    out = renamed(uid, "gear", "pegasuss trail", "Zoom")
    assert out["error"] == "not_found" and "pegasuss trail" in out["message"]
    named = [word for word in held if word in out["fix"]]
    assert len(named) == 5 and out["fix"].startswith("The nearest held: Pegasus 39, blue Pegasus, ")
    assert all(stands(entry) == (1, 0) for entry in entries)


@pytest.mark.parametrize("sent, says", [
    ({"label": "colour", "from": "a", "to": "b"}, ", ".join(row.name for row in shapes.DETAILS if row.kept == shapes.LABEL)),
    ({"label": "effort", "from": "7", "to": "8"}, "Use one of: technique"),
    ({"label": "gear", "from": "a"}, "to is missing"), ({"label": "gear", "from": " ", "to": "b"}, "from is missing"),
    ({"label": "gear", "from": "a", "to": "b" * 65}, "to: "), ({"label": "gear", "from": ["a"], "to": "b"}, "from is not one"),
    ({"label": "gear", "from": "a", "to": "b", "date": "2026-12-01"}, "'date' does not go"), (None, "label is missing"),
    ({"label": "result", "from": "won", "to": "nearly"}, "won or lost or drew")])
def test_what_does_not_read_is_refused_by_its_name(uid, sent, says):
    ran(uid, gear=["a"], result="won")
    out = services.edit_entry(uid, "label", None, sent, "web")
    assert "error" in out and says in f"{out['message']} {out['fix']}", out


def test_all_of_them_or_none(uid, monkeypatch):
    entries = [ran(uid, gear=["Pegasus"])["id"] for _ in range(3)]
    from app.services import entries as service
    real, seen = service._edit, []

    def third_refused(*given, **more):
        seen.append(given)
        return {"error": "invalid_field", "message": "No.", "fix": "No."} if len(seen) == 3 else real(*given, **more)
    monkeypatch.setattr(service, "_edit", third_refused)
    assert renamed(uid, "gear", "Pegasus", "Zoom")["error"] == "invalid_field"
    assert [words(entry, "gear") for entry in entries] == [["Pegasus"]] * 3 and stands(entries[0]) == (1, 0)


def test_it_is_one_write_under_the_limit_of_writes(uid, monkeypatch):
    from app.services import entries as service
    entry = ran(uid, gear=["Pegasus"])["id"]
    asked = []
    monkeypatch.setattr(service, "check_write_limit", lambda s, user_id: asked.append(user_id) or {
        "error": "too_many_writes", "message": "Too many.", "fix": "Wait."})
    assert renamed(uid, "gear", "Pegasus", "Zoom")["error"] == "too_many_writes"
    assert asked == [uid] and words(entry, "gear") == ["Pegasus"]


# ---------------------------------------------------------------- through the published call, and where a word never goes

def test_the_published_call_changes_a_word_and_names_what_does_not_go_with_it(site):
    client, token, uid, _ = site
    entry = ran(uid, gear=["Pegasus"])["id"]
    sent = {"kind": "label", "details": {"label": "gear", "from": "Pegasus", "to": "blue Pegasus"}}
    for more in ({"entry_id": entry}, {"revision": 1}, {"notes": "new"}):
        out = call(client, token, "edit_entry", **sent, **more)
        assert out["error"] == "invalid_field" and next(iter(more)) in out["message"], out
    out = call(client, token, "edit_entry", items=[sent])
    assert out["error"] == "unknown_kind" and "a call of its own" in out["fix"]
    assert words(entry, "gear") == ["Pegasus"]
    nulls = {name: None for name in ("entry_id", "revision", "date", "kg", "sets", "items", "notes")}
    out = ok(call(client, token, "edit_entry", **sent, **nulls, key="one-word-0001"))
    assert out["summary"] == "Gear changed from Pegasus to blue Pegasus in 1 entry."
    assert out == ok(call(client, token, "edit_entry", **sent, **nulls, key="one-word-0001"))
    assert words(entry, "gear") == ["blue Pegasus"] and stands(entry) == (2, 1)


def test_the_words_are_in_no_row_of_the_call_log_no_link_and_no_line_of_the_servers_log(site, caplog, monkeypatch):
    client, token, uid, _ = site
    ran(uid, gear=["old markword"])
    run = {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 33}], "details": {"gear": ["new markword"]}}
    answers = [ok(call(client, token, "log", **run))]
    assert "Held before: old markword." in answers[0]["summary"]
    sent = {"label": "gear", "from": "old markword", "to": "third markword"}
    answers += [call(client, token, "edit_entry", kind="label", details=one) for one in (
        sent, sent, {**sent, "label": "markword"}, {"label": "gear", "from": "third markword", "to": "markword " * 9})]
    assert [("error" in out) for out in answers] == [False, False, True, True, True]
    from app.services import entries as service
    monkeypatch.setattr(service, "_edit", lambda *_: 1 / 0)
    failed = rpc(client, "tools/call", {"name": "edit_entry", "arguments": {"kind": "label", "details": {
        "label": "gear", "from": "third markword", "to": "old markword"}}}, token=token).json()["result"]["structuredContent"]
    assert failed["error"] == "internal_error"
    assert not any("markword" in json.dumps(out.get("links")) for out in answers) and "markword" not in caplog.text
    with db.new_session() as s:
        rows = s.scalars(select(CallLog)).all()
        assert len(rows) >= 6 and not any("markword" in str(getattr(row, c.key)) for row in rows for c in CallLog.__table__.columns)


def test_the_word_is_the_persons_in_their_export(uid):
    ran(uid, gear=["Pegasus"])
    ok(renamed(uid, "gear", "Pegasus", "blue Pegasus"))
    [row] = csv.DictReader(io.StringIO(services.export_data(uid)["files"]["cardio_entries.csv"]))
    assert "blue Pegasus" in row["gear"]


EDIT_BEFORE = 25_751  # edit_entry as compact JSON before this, in characters


def test_the_words_an_assistant_reads_grow_by_at_most_350_characters(site):
    client, token, uid, _ = site
    tool = listed(client, token)["edit_entry"]
    assert len(json.dumps(tool, separators=(",", ":"), ensure_ascii=False)) - EDIT_BEFORE <= 350
    words = tool["inputSchema"]["properties"]["details"]["description"]
    assert "send kind label" in words
    shown = json.loads(words[words.index("{"):words.index("}") + 1])  # the call it shows is one that works
    ran(uid, gear=[shown["from"]])
    assert ok(call(client, token, "edit_entry", kind="label", details=shown))["summary"].endswith("in 1 entry.")


def test_the_levels_a_label_can_be_of_are_each_read():
    assert {level for row in labels.LABELS.values() for level in row.of} <= set(labels.HELD_IN)
    assert set(labels.HELD_IN) == {level for level in shapes.LEVELS if level != "goal"}
    assert fitness_store.ActivityClimb.public_kind in labels.HELD_IN
