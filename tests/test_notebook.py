"""The notebook: what a person says of themselves kept as they said it, with what it is about and how long it holds, saved in
the message it was said in and taken back in one step (docs/contracts/notebook.md). Synthetic data only; SQLite files of the
test's own, on a clock of the test's own; no network; in-process clients only."""
import json
import re
from datetime import timedelta

import pytest

from app import agent_text, config, db, fitness_store, memory_store, services
from app.services import entries, exercises_own, happened, memory
from tests.conftest import settings
from tests.test_rebirth_activity_surfaces import call, page_of
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures among them
    DAY, choose, count, notes, ok, person, raw, site, switched, versions,
)
from tests.test_usda import KEY, banana, fake
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

pytestmark = pytest.mark.usefixtures("older_entries")  # 2026-12-28, undo that: what is deleted here is no fresh log

PAGE = "/settings/context"
PINCHED = "Left shoulder pinched on the last set."


def day(ahead: int) -> str:
    return (DAY + timedelta(days=ahead)).isoformat()


def said(text=PINCHED, about="bench, left shoulder", lasts="until changed", **more) -> dict:
    return {"kind": "context", "details": {"text": text, "about": about, "lasts": lasts, **more}}


def bench(kg=70) -> dict:
    return {"kind": "lifts", "parts": [{"movement": "bench press", "weight_kg": kg, "reps": 5}] * 3}


@pytest.fixture
def talk(site):
    """talk(function, **arguments): one call through MCP, on an account that keeps its notes and shares them."""
    client, token, uid, clock = site
    choose(uid, True, True)

    def send(function, **arguments):
        return call(client, token, function, **arguments)
    send.uid, send.clock, send.client, send.token = uid, clock, client, token
    return send


@pytest.fixture
def shared(person):
    choose(person, True, True)
    return person


def save(uid, text, about, lasts="until changed", by="claude", **more) -> dict:
    out = memory.save(uid, {"text": text, "about": about, "lasts": lasts, **more}, by)
    assert "error" not in out, out
    return out["note"]


def found(uid, **filters) -> list[str]:
    return [n["text"] for n in ok(memory.read(uid, {"area": "context", "filters": filters}))["relevant"]]


def sessions(uid) -> int:
    return count(fitness_store.ActivitySession.__table__, uid)


# ---------------------------------------------------------------- saving with the entries of the same message

def test_a_workout_and_the_note_said_with_it_are_one_call_and_two_rows(talk):
    out = ok(talk("log", items=[bench(), said()], key="one-message-1"))
    assert [row["kind"] for row in out["results"]] == ["lift_session", "context"]
    assert (sessions(talk.uid), notes(talk.uid)) == (1, 1)
    again = ok(talk("log", items=[bench(), said()], key="one-message-1"))  # one key covers the message
    assert again["results"] == out["results"] and (sessions(talk.uid), notes(talk.uid)) == (1, 1)


@pytest.mark.parametrize("items, at_fault", [
    ([bench(), said(lasts="for ever")], [1]),
    ([bench(kg=-4), said()], [0]),
    ([bench(kg=-4), said(about=["x" * 65])], [0, 1]),
])
def test_a_fault_in_one_item_a_note_or_an_entry_writes_nothing_and_names_each(talk, items, at_fault):
    out = talk("log", items=items)
    assert [e["item"] for e in out["errors"]] == at_fault, out
    assert (sessions(talk.uid), notes(talk.uid)) == (0, 0)


@pytest.mark.parametrize("wrong", [
    {"date": "tomorrow"}, {"date": "someday"}, {"notes": "A second text."}, {"details": "no fields"}])
def test_with_notes_off_nothing_of_a_note_is_judged_and_with_them_on_its_faults_refuse_the_call(talk, wrong):
    items = [bench(), {**said(), **wrong}]
    refused = talk("log", items=items)
    assert {e["item"] for e in refused["errors"]} == {1} and "items[1]: items[1]" not in json.dumps(refused)
    assert (sessions(talk.uid), notes(talk.uid)) == (0, 0)
    choose(talk.uid, False, False)
    out = ok(talk("log", items=items))
    assert out["results"][1]["message"] == memory.NOTES_OFF and (sessions(talk.uid), notes(talk.uid)) == (1, 0)


def test_a_refused_entry_is_named_with_the_note_beside_it_only_where_notes_are_on(talk):
    items = [{**bench(), "date": "someday"}, {**said(), "date": "tomorrow"}]
    assert {e["item"] for e in talk("log", items=items)["errors"]} == {0, 1}
    choose(talk.uid, False, False)
    assert {e["item"] for e in talk("log", items=items)["errors"]} == {0}


def test_a_note_saved_beside_a_weigh_in_that_waits_is_said_to_be_saved(talk):
    ok(talk("log", kind="bodyweight", details={"kg": 80}))
    waits = {"kind": "bodyweight", "details": {"kg": 95}}
    out = ok(talk("log", items=[waits, said()]))
    assert notes(talk.uid) == 1 and "Nothing is written yet" not in json.dumps(out) and "1 note saved." in out["summary"]
    choose(talk.uid, False, False)
    assert talk("log", items=[waits, said()])["summary"].startswith("Nothing is written yet.")


@pytest.mark.parametrize("wrong", [{"lasts": "soon"}, {"lasts": None}, {"about": "right shoulder"}, {"supersedes": 999}])
def test_no_food_is_looked_up_outside_for_a_call_a_note_refuses(talk, monkeypatch, wrong):
    config.use_settings(settings(database_url=config.get_settings().database_url, usda_api_key=KEY))
    asked = fake(monkeypatch, banana(shape="detail"))  # stands in for the food database
    refused = talk("log", items=[{"kind": "food", "parts": [{"usda_fdc_id": 173944, "grams": 100}]}, said(**wrong)])
    assert {e["item"] for e in refused["errors"]} == {1} and not asked.requests


def test_a_side_the_text_does_not_say_is_refused(talk):
    refused = talk("log", items=[bench(), said("It pinched.", "left shoulder")])
    assert "has a side that text does not say" in refused["message"] and (sessions(talk.uid), notes(talk.uid)) == (0, 0)
    note = save(talk.uid, "It pinched on the left.", "left shoulder")
    assert note["about"] == ["shoulders"]


def test_a_food_looked_up_outside_is_logged_beside_a_note(talk, monkeypatch):
    config.use_settings(settings(database_url=config.get_settings().database_url, usda_api_key=KEY))
    fake(monkeypatch, banana(shape="detail"))  # stands in for the food database: nothing leaves this process
    out = ok(talk("log", items=[{"kind": "food", "parts": [{"usda_fdc_id": 173944, "grams": 100}]},
                                said("No milk.", "food")]))
    assert [row["kind"] for row in out["results"]] == ["food_entry", "context"]


def test_with_notes_off_the_workout_is_kept_and_the_note_is_said_to_be_off(talk):
    choose(talk.uid, False, False)
    out = ok(talk("log", items=[bench(), said()]))
    assert (sessions(talk.uid), notes(talk.uid)) == (1, 0)
    assert out["results"][1] == {"item": 1, "kind": "context", "saved": False, "message": memory.NOTES_OFF}
    assert PINCHED not in json.dumps(out)


def test_with_sharing_off_the_item_answers_the_same_whatever_is_stored(talk):
    choose(talk.uid, True, False)
    first = ok(talk("log", items=[bench(), said()]))["results"][1]
    second = ok(talk("log", items=[bench(75), said("I fly on Tuesday.", "Dubai", "passing")]))["results"][1]
    assert first == second == {"item": 1, "kind": "context", **memory.saved_privately()}
    assert notes(talk.uid) == 2


# ---------------------------------------------------------------- what a note is about

@pytest.mark.parametrize("about, names", [
    ("bench, shoulder", ["bench", "shoulder", "bench press"]),
    (["bench", "shoulder"], ["bench", "shoulder", "shoulders"]),
    ("travel, Dubai", ["travel", "Dubai", "DUBAI"]),
])
def test_a_note_is_found_again_by_each_name_it_was_given(shared, about, names):
    save(shared, "One.", about)
    save(shared, "Another.", "calves")
    for name in names:
        assert found(shared, about=name) == ["One."], name


def test_a_persons_own_word_is_kept_folded_shown_and_searched_like_any_name(shared):
    note = save(shared, "Back on Friday.", ["  Work   Trip ", "bench"])
    assert note["about"] == ["work trip", "Bench Press"]
    assert found(shared, about="WORK trips") == ["Back on Friday."]
    none = entries.drop_about(shared, "Lisbon")
    assert "work trip" in none["note"] and "Bench Press" in none["note"]


MEET = [("bench", "bench press", True), ("bench", "dumbbell bench press", True), ("bench", "chest", True),
        ("bench", "shoulder", True), ("shoulder", "left shoulder", True), ("bench", "squat", False), ("run", "run", True),
        ("run", "swim", False), ("sleep", "sleep", True), ("sleep", "food", False), ("Dubai", "dubai", True),
        ("flight", "flights", True), ("Dubai", "Lisbon", False), ("shoulder", "calves", False)]


@pytest.mark.parametrize("one, other, meet", MEET)
def test_a_read_the_notes_a_save_names_and_a_drop_find_the_same(shared, one, other, meet):
    old = save(shared, "The left one was said before.", one)
    assert found(shared, about=other) == (["The left one was said before."] if meet else [])
    out = memory.save(shared, {"text": "The left one, said now.", "about": other, "lasts": "passing"}, "claude")
    assert (f"entry_id {old['id']}," in out["summary"]) is meet
    ok(memory.delete(shared, out["id"], revision=1))
    out = entries.drop_about(shared, other)  # the same thing is dropped, what is near it listed (E2, E3)
    assert (out["deleted"] or [m["entry_id"] for m in out["matches"]] == [old["id"]]) is meet


@pytest.mark.parametrize("about, code", [([], "missing_field"), (["x" * 65], "invalid_field"),
                                         ([f"word {n}" for n in range(13)], "invalid_field")])
def test_a_new_note_says_what_it_is_about_in_1_to_12_names_of_64_characters(shared, about, code):
    out = memory.save(shared, {"text": "A thing.", "about": about, "lasts": "passing"}, "claude")
    assert out["error"] == code and notes(shared) == 0


@pytest.mark.parametrize("left_out", ["about", "lasts"])
def test_an_assistant_that_leaves_out_what_a_note_must_say_is_told_which_and_nothing_is_kept(talk, left_out):
    sent = said()["details"]
    out = talk("log", kind="context", details={k: v for k, v in sent.items() if k != left_out})
    assert (out["error"], out["field"]) == ("missing_field", left_out) and notes(talk.uid) == 0


def test_the_older_names_and_kinds_are_read_and_a_refusal_names_the_new_ones(talk):
    old = ok(talk("log", kind="context", details={"text": "No pressing.", "kind": "constraint", "exercise": "bench press",
                                                  "body_region": "shoulders", "subject": "training", "lasts": "until changed"}))
    assert old["note"]["kind"] == "limit" and set(old["note"]["about"]) == {"Bench Press", "shoulders", "workouts"}
    assert found(talk.uid, exercise="bench press") == found(talk.uid, body_region="shoulders") == ["No pressing."]
    moved = ok(talk("edit_entry", kind="context", entry_id=old["id"], revision=1, body_region="chest", note_kind="intention"))
    assert moved["after"]["kind"] == "aim" and set(moved["after"]["about"]) == {"Bench Press", "chest", "workouts"}
    for before, now in (("constraint", "limit"), ("intention", "aim"), ("preference", "fact")):
        assert save(talk.uid, f"Said as {before}.", "food", kind=before)["kind"] == now
    refused = memory.save(talk.uid, {"text": "A thing.", "about": "food", "lasts": "passing", "kind": "hope"}, "claude")
    assert "limit, aim, trying, fact" in refused["fix"] and "constraint" not in json.dumps(refused)


# ---------------------------------------------------------------- how long it lasts

@pytest.mark.parametrize("lasts, last", [("passing", 13), (day(5), 5), ("until changed", None)])
def test_a_note_goes_along_through_its_last_day_and_is_still_found_after(switched, shared, lasts, last):
    _, clock = switched
    save(shared, "It holds a while.", "Dubai", lasts)
    ends = last if last is not None else 400
    clock[0] += timedelta(days=ends)
    assert found(shared) == ["It holds a while."]
    clock[0] += timedelta(days=1)
    assert found(shared) == ([] if last is not None else ["It holds a while."])
    assert found(shared, about="Dubai") == found(shared, history=True) == ["It holds a while."]
    dated = ok(memory.read(shared, {"area": "context", "from_date": day(0), "to_date": day(0)}))
    assert [n["text"] for n in dated["relevant"]] == ["It holds a while."]


def test_the_answer_says_what_the_note_will_do_and_until_when(shared):
    for lasts, says in (("passing", day(13)), (day(5), day(5)), ("until changed", "until they change it")):
        out = memory.save(shared, {"text": f"It is {lasts}.", "about": "Dubai", "lasts": lasts}, "claude")
        assert says in out["summary"] and agent_text.NOTE_TELL in out["summary"]


# ---------------------------------------------------------------- what was said before

def test_a_save_names_up_to_5_earlier_notes_the_nearest_first_then_the_newest(shared):
    near = [save(shared, f"Of the bench, {n}.", "bench", "passing" if n % 2 else "until changed")["id"] for n in range(3)]
    far = [save(shared, f"Of the chest, {n}.", "chest")["id"] for n in range(4)]
    save(shared, "Of the calves.", "calves")
    out = memory.save(shared, {"text": "Bench again.", "about": "bench", "lasts": "passing"}, "claude")
    assert [int(n) for n in re.findall(r"entry_id (\d+)", out["summary"])] == [*reversed(near), *reversed(far)][:5]
    assert "Of the bench, 2." in out["summary"] and "state resolved" in out["summary"]


def test_an_aim_names_the_other_aims_whatever_they_are_about(shared):
    aim = save(shared, "A first pull-up.", "pull-up", kind="aim")
    save(shared, "Trains at lunch.", "workouts", kind="fact")
    out = memory.save(shared, {"text": "Lose weight.", "about": "wedding", "lasts": "until changed", "kind": "aim"}, "claude")
    assert re.findall(r"entry_id (\d+)", out["summary"]) == [str(aim["id"])]


# ---------------------------------------------------------------- taken back

@pytest.mark.parametrize("in_chat", [False, True])
def test_one_match_is_dropped_by_the_one_call_wherever_deletes_are_confirmed_and_comes_back(talk, in_chat):
    ok(services.set_delete_in_chat(talk.uid, in_chat))
    note = save(talk.uid, "Flying to Dubai Tuesday.", "travel, Dubai")
    save(talk.uid, "No milk.", "food")
    out = ok(talk("delete_entry", about="Dubai"))
    assert (out["deleted"], out["kind"], out["id"]) == (True, "context", note["id"])
    assert "restore_entry" in out["note"] and "confirm" not in out and "links" not in out
    assert found(talk.uid, about="Dubai") == []
    ok(talk("restore_entry", kind="context", entry_id=note["id"], revision=out["revision"]))
    assert found(talk.uid, about="Dubai") == ["Flying to Dubai Tuesday."]


def test_several_matches_are_listed_and_none_is_dropped(talk):
    one = save(talk.uid, "No bench.", "bench, shoulder")
    other = save(talk.uid, "Shoulder is sore.", "shoulder")
    save(talk.uid, "No dips.", "dip")
    out = ok(talk("delete_entry", kind="context", about="shoulder"))
    assert out["deleted"] is False and notes(talk.uid) == 3 and len(found(talk.uid)) == 3
    assert out["matches"] == [{"kind": "context", "entry_id": n["id"], "revision": 1, "date": day(0), "words": n["text"]}
                              for n in (one, other)]


@pytest.mark.parametrize("about, asked", [
    ("travel, Lisbon", ["travel", "Dubai"]), ("bench", "shoulder"), ("squat", "lower back"),
    ("dumbbell bench press", "bench"), ("shoulder", ["shoulder", "bench"])])
def test_what_is_near_the_names_sent_is_listed_and_never_dropped(talk, about, asked):
    note = save(talk.uid, "The one note there is.", about)
    out = ok(talk("delete_entry", about=asked))
    assert out["deleted"] is False and len(found(talk.uid)) == 1
    assert [m["entry_id"] for m in out["matches"]] == [note["id"]] and out["note"] == entries.NEAR_NOTE


def test_an_event_goes_only_when_it_is_about_every_name_sent(talk):
    event = ok(happened.log(talk.uid, "event", {"about": "trip", "word": "Lisbon", "date": day(9)}, "claude"))
    out = ok(talk("delete_entry", about=["travel", "Dubai"]))
    assert (out["deleted"], [m["entry_id"] for m in out["matches"]]) == (False, [event["id"]])
    assert ok(talk("delete_entry", about=["travel", "Lisbon"]))["deleted"] is True


def test_the_one_that_is_the_same_goes_though_others_are_near(talk):
    note = save(talk.uid, "Shoulder is sore.", "shoulder")
    save(talk.uid, "A 100 kg bench by June.", "bench", kind="aim")
    out = ok(talk("delete_entry", about="shoulders"))
    assert (out["deleted"], out["id"]) == (True, note["id"]) and found(talk.uid) == ["A 100 kg bench by June."]


def test_a_note_past_its_end_is_not_one_to_drop(talk):
    save(talk.uid, "Flying to Dubai.", "Dubai", day(3))
    talk.clock[0] += timedelta(days=4)
    out = ok(talk("delete_entry", about="Dubai"))
    assert out["deleted"] is False and out["matches"] == []


@pytest.mark.parametrize("name", ["trip", "travel", "Lisbon"])
def test_an_event_is_met_by_its_kind_the_kinds_other_names_and_the_words_said_of_it(talk, name):
    event = ok(happened.log(talk.uid, "event", {"about": "trip", "word": "Lisbon", "date": day(0)}, "claude"))
    out = ok(talk("delete_entry", about=name))
    assert (out["deleted"], out["kind"], out["id"]) == (True, "event", event["id"])


def test_a_note_and_an_event_of_one_name_are_both_listed(talk):
    ok(happened.log(talk.uid, "event", {"about": "trip", "word": "Lisbon", "date": day(0)}, "claude"))
    save(talk.uid, "Only a hotel gym.", "Lisbon")
    out = ok(talk("delete_entry", about="Lisbon"))
    assert out["deleted"] is False and {m["kind"] for m in out["matches"]} == {"context", "event"}


def test_by_its_id_a_note_or_an_event_goes_at_once_with_its_revision_and_a_workout_as_before(talk):
    note = save(talk.uid, "No milk.", "food")
    event = ok(happened.log(talk.uid, "event", {"about": "ill", "word": "flu", "date": day(0)}, "claude"))
    for kind, entry in (("context", note["id"]), ("event", event["id"])):
        assert talk("delete_entry", kind=kind, entry_id=entry)["error"] == "missing_field"
        assert talk("delete_entry", kind=kind, entry_id=entry, revision=9)["error"] == "stale_revision"
        assert ok(talk("delete_entry", kind=kind, entry_id=entry, revision=1))["deleted"] is True
    lift = ok(talk("log", **bench()))
    shown = ok(talk("delete_entry", kind="lift_session", entry_id=lift["id"], revision=1))
    assert shown["dry_run"] is True and "delete" in shown["links"]


def test_about_is_for_a_note_or_an_event_and_goes_with_no_id(talk):
    note = save(talk.uid, "No milk.", "food")
    for wrong in (dict(kind="lift_session", about="food"), dict(kind="context", entry_id=note["id"], revision=1, about="food")):
        assert talk("delete_entry", **wrong)["error"] == "invalid_field"
    assert found(talk.uid) == ["No milk."]


def test_with_notes_not_shared_a_drop_says_nothing_of_them(talk):
    save(talk.uid, "Flying to Dubai.", "Dubai")
    choose(talk.uid, True, False)
    assert talk("delete_entry", kind="context", about="Dubai") == memory.not_allowed()
    out = raw(talk.client, talk.token, "delete_entry", about="Dubai")
    assert "Flying" not in out and "dubai" not in out.lower() and json.loads(out)["matches"] == []


@pytest.mark.parametrize("keep", [True, False])
def test_a_drop_that_may_not_look_at_notes_says_so_the_same_whatever_is_stored(talk, keep):
    choose(talk.uid, keep, False)
    empty = raw(talk.client, talk.token, "delete_entry", about="Dubai")
    assert json.loads(empty)["note"] == f"{entries.NO_EVENT_NOTE} {entries.NOT_LOOKED_NOTE}"
    choose(talk.uid, True, True)
    save(talk.uid, "Flying to Dubai.", "Dubai")
    choose(talk.uid, keep, False)
    assert raw(talk.client, talk.token, "delete_entry", about="Dubai") == empty


# ---------------------------------------------------------------- the choices and the person's page

def test_notes_off_erases_nothing_and_on_again_they_go_along_again(talk):
    save(talk.uid, "No milk.", "food")
    before = count(memory_store.revisions, talk.uid), memory.own_notes(talk.uid)
    choose(talk.uid, False, False)
    assert talk("get_data", area="context") == memory.not_allowed()
    assert "No milk." in page_of(talk.client, PAGE)
    assert (count(memory_store.revisions, talk.uid), memory.own_notes(talk.uid)) == before
    choose(talk.uid, True, True)
    assert found(talk.uid) == ["No milk."]


@pytest.mark.parametrize("on", [True, False])
def test_erase_all_my_notes_asks_once_more_and_leaves_no_note_and_no_version(talk, on):
    note = save(talk.uid, "No milk.", "food")
    ok(memory.edit(talk.uid, note["id"], {"text": "No milk at all.", "revision": 1}))
    choose(talk.uid, on, on)
    assert f'href="{PAGE}?erase=1"' in page_of(talk.client, PAGE)
    asked = page_of(talk.client, PAGE + "?erase=1")
    assert 'name="action" value="erase"' in asked and (notes(talk.uid), versions(talk.uid)) == (1, 1)
    assert post(talk.client, PAGE, action="erase").status_code == 303
    assert (notes(talk.uid), versions(talk.uid)) == (0, 0)
    with db.new_session() as s:
        assert memory.choices(s, talk.uid)["keep"] is on


def test_the_page_saves_and_changes_what_a_note_is_about_and_how_long_it_lasts(talk):
    assert post(talk.client, PAGE, action="add", text="Off to Dubai.", about="travel, Dubai", lasts="day",
                until=day(5)).status_code == 303
    [note] = memory.own_notes(talk.uid)["active"]
    assert (note["about"], note["lasts"]) == (["travel", "dubai"], day(5))
    page = page_of(talk.client, PAGE)
    assert 'value="travel, dubai"' in page and "travel, dubai</dd>" in page
    sent = {"action": "edit", "id": note["id"], "revision": 1, "text": note["text"], "about": "Dubai", "lasts": "passing",
            "until": "", "kind": note["kind"], "date": day(0), "for_date": ""}
    assert post(talk.client, PAGE, **sent).status_code == 303
    [note] = memory.own_notes(talk.uid)["active"]
    assert (note["about"], note["lasts"], note["revision"]) == (["dubai"], "passing", 2)


def test_the_download_names_what_a_note_is_about_and_how_long_it_lasts(talk):
    save(talk.uid, "No bench.", "bench, Dubai")
    out = services.export_data(talk.uid, notes=True)["files"]["context.json"]
    [note] = json.loads(out)["notes"]
    assert (note["about"], note["lasts"]) == (["Bench Press", "dubai"], "until changed")
    assert "Bench Press, dubai" in talk.client.get(PAGE + "?view=markdown").text


def test_a_note_beside_an_entry_is_saved_through_that_saves_own_session(talk, monkeypatch):
    inside, new = [], db.new_session
    monkeypatch.setattr(db, "new_session", lambda: inside.append(db.transaction.get() is not None) or new())
    out = talk("log", items=[{"kind": "climb", "details": {"scale": "V", "grade": "V3", "completed": True}},
                             said("No crimps.", "climbing")])
    assert [row["kind"] for row in ok(out)["results"]] == ["climb", "context"] and inside and not any(inside)


# ---------------------------------------------------------------- what was kept before

def test_a_version_kept_in_the_older_form_is_put_back_in_the_new_one(shared):
    note = save(shared, "New words.", "food")
    before = {"text": "Old words.", "kind": "constraint", "exercise": "bench_press", "family": "bench_press",
              "body_region": "shoulders", "subject": None, "effective_on": day(0), "for_date": None, "until": None,
              "state": "active", "ended_on": None, "superseded_by": None}
    ok(memory.edit(shared, note["id"], {"text": "Newer words.", "revision": 1}))
    with db.session_scope() as s:
        s.execute(memory_store.revisions.update().values(snapshot=json.dumps(before)))
    ok(memory.restore(shared, note["id"], undo_edit=True, revision=2))
    out = memory.own_note(shared, note["id"])
    assert (out["text"], out["kind"], out["about"], out["lasts"]) == (
        "Old words.", "limit", ["Bench Press", "shoulders"], "until changed")


def test_a_note_about_an_exercise_of_ones_own_keeps_it_there_and_follows_it_when_it_becomes_another(shared):
    ok(exercises_own.create(shared, "Garage Sled", "reps"))
    note = save(shared, "Heavy on the knee.", "Garage Sled, Dubai")
    assert note["about"] == ["Garage Sled", "dubai"] and found(shared, about="Garage Sled") == ["Heavy on the knee."]
    assert ok(exercises_own.hide(shared, "Garage Sled"))["exercise"].get("hidden") is True  # only hidden: a note names it
    ok(exercises_own.merge_into(shared, "Garage Sled", "Bench Press"))
    now = memory.own_note(shared, note["id"])
    assert (now["about"], now["revision"]) == (["Bench Press", "dubai"], 2)
