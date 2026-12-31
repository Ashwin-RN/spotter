"""An assistant sends what a lift of a person's own works, changes it and takes it back: write_log, edit_entry and restore_entry, kind
exercise (app/services/own_works.py). Synthetic data only; no network; the clock is frozen."""
import pytest
from sqlalchemy import func, select

from app import db, exercises, rules
from app.fitness_store import ActivitySet
from app.models import Exercise
from app.services import common, exercises_own as own_ex
from tests.test_first_chat_gaps import lifts
from tests.test_mcp import registered_tools
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import send  # noqa: F401 - a fixture
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

FLY, ROW = "zorbo fly", "yorb row"
ALL_17 = ", ".join(exercises.MUSCLE_NAMES)
CHEST = {"name": FLY, "main": ["chest"], "also": ["shoulders"]}
WORKS_CHEST = "zorbo fly: Works chest, and shoulders at half."
SAME = "zorbo fly: nothing changed. Every value given is already stored."


def ask(name: str) -> str:
    return (f"Which muscles {name} works is not known. Work it out from the name or how they do it, and send it: kind exercise, details: "
            f"{{name, main, also}}, of {ALL_17}. Ask how it is done only when neither says.")


def works(uid, name=FLY) -> tuple:
    with db.new_session() as s:
        common.own(s, uid)
    held = rules.works(name)
    return dict(held.muscles), held.estimated, held.of


def row_of(uid, name=FLY) -> Exercise:
    with db.new_session() as s:
        return s.scalar(select(Exercise).where(Exercise.user_id == uid, Exercise.name == name))


@pytest.fixture
def fly(send):  # noqa: F811
    """A lift of their own, logged once: write sends what it works, edit changes that, undo takes it back."""
    ok(send(**lifts(FLY)))

    class Fly:
        uid, id = send.uid, row_of(send.uid).id

        def write(self, **details):
            return send(kind="exercise", details={**CHEST, **details})

        def edit(self, revision=None, **details):
            return send("edit_entry", kind="exercise", entry_id=self.id, revision=revision or self.revision, details=details)

        def undo(self, **more):
            return send("restore_entry", kind="exercise", entry_id=self.id, revision=self.revision, **{"undo_edit": True, **more})

        @property
        def revision(self) -> int:
            return row_of(self.uid).revision
    return Fly()


# ---------------------------------------------------------------- the question, once

def test_a_new_lift_is_asked_about_once_and_never_when_its_name_says_it(send):  # noqa: F811
    assert ok(send(**lifts(FLY)))["note"] == ask(FLY)
    assert "note" not in ok(send(**lifts(FLY)))  # there already
    assert "note" not in ok(send(**lifts("axle deadlift")))  # a kind of deadlift, by its name
    assert "note" not in ok(send(**lifts("bench press")))
    assert "is not known" not in str(ok(send(kind="cardio", parts=[{"movement": "padel", "minutes": 60}])))


def test_each_new_lift_of_a_call_is_asked_about(send):  # noqa: F811
    out = ok(send(items=[lifts(FLY), lifts("bench press"), lifts(ROW)]))
    assert [row.get("note") for row in out["results"]] == [ask(FLY), None, ask(ROW)]
    both = ok(send(kind="lifts", parts=[{"movement": name, "weight_kg": 20, "reps": 8} for name in ("wibble raise", "quell press thing")]))
    assert both["note"] == f"{ask('wibble raise')} {ask('quell press thing')}"


@pytest.mark.parametrize("lift_first", [True, False])
def test_a_lift_and_its_muscles_can_come_in_1_call_and_nothing_is_asked(send, lift_first):  # noqa: F811
    both = [lifts(FLY), {"kind": "exercise", "details": CHEST}]
    out = ok(send(items=both if lift_first else both[::-1]))
    assert not [row for row in out["results"] if "note" in row]
    assert works(send.uid) == ({"chest": 1, "shoulders": 0.5}, True, None)


def test_a_refused_log_asks_nothing_and_keeps_no_lift(send):  # noqa: F811
    out = send(**lifts(FLY, date="2199-01-01"))
    assert "error" in out and "Which muscles" not in str(out) and row_of(send.uid) is None


# ---------------------------------------------------------------- sending them

def test_the_muscles_come_in_1_more_call_that_logs_no_set(send, fly):  # noqa: F811
    def sets() -> int:
        with db.new_session() as s:
            return s.scalar(select(func.count()).select_from(ActivitySet).where(ActivitySet.user_id == send.uid))
    before = sets()
    out = ok(fly.write())
    assert out == {"kind": "exercise", "id": fly.id, "revision": 2, "changed": ["main", "also", "from"], "duplicate": False,
                   "summary": f"{WORKS_CHEST} Estimated by your AI.", "links": out["links"]}
    assert sets() == before and works(send.uid) == ({"chest": 1, "shoulders": 0.5}, True, None)

    again = ok(fly.write())
    assert (again["duplicate"], again["changed"], again["summary"], again["revision"]) == (True, [], SAME, 2)


def test_what_the_person_said_is_no_estimate(send, fly):  # noqa: F811
    assert ok(fly.write(**{"from": "said"}))["summary"] == WORKS_CHEST
    assert works(send.uid) == ({"chest": 1, "shoulders": 0.5}, False, None)


@pytest.mark.parametrize("sent, message, fix", [
    ({"main": ["pecs"]}, "'pecs' is not a muscle Spotter counts.", f"Nothing was saved. Use one of: {ALL_17}."),
    ({"main": None}, "main is missing: the muscles it works most.", "Nothing was saved. Send main with 1 or more."),
    ({"from": "guess"}, "from 'guess' is not said or estimate.",
     "Nothing was saved. Send from: said when the person told you, estimate when you worked it out."),
    ({"name": "bench press"}, "bench press is not one of the person's own exercises.",
     "Use a name or an id of their own, as list_exercises marks them."),
    ({"weight_kg": 12}, "exercise takes only which muscles a lift of theirs works.",
     "Nothing was saved. To log what they did: kind lifts or cardio, with parts."),
])
def test_what_cannot_be_kept_is_refused_with_what_to_send(send, fly, sent, message, fix):  # noqa: F811
    out = fly.write(**sent)
    assert (out["message"], out["fix"]) == (message, fix)
    assert works(send.uid) == ({}, False, None) and fly.revision == 1


def test_an_activity_has_no_muscles(send):  # noqa: F811
    ok(send(kind="cardio", parts=[{"movement": "padel", "minutes": 60}]))
    out = send(kind="exercise", details={"name": "padel", "main": ["calves"]})
    assert out["message"] == "padel is an activity: Spotter keeps no muscles of one."


def test_muscles_that_are_there_are_changed_by_the_call_it_names(send, fly):  # noqa: F811
    ok(fly.write())
    out = fly.write(main=["triceps"])
    assert out["message"] == f"zorbo fly (id {fly.id}) has its muscles already. Works chest, and shoulders at half. Estimated by your AI."
    assert out["fix"] == (f"Nothing was saved. To change them: edit_entry, kind exercise, entry_id {fly.id}, revision 2, "
                          "details with main, also and from.")
    assert ok(fly.edit(2, main=["triceps"], **{"from": "said"}))["changed"] and works(send.uid) == ({"triceps": 1}, False, None)


def test_an_estimate_that_would_not_count_is_refused(send, fly):  # noqa: F811
    """The person's link to a listed lift says what theirs works: an estimate beside it would come back by itself on the day the link
    is taken off."""
    ok(own_ex.link(send.uid, fly.id, "Bench Press"))
    held = fly.revision
    refused = ("What zorbo fly works is known: it is a kind of Bench Press.",
               "Nothing was saved. An estimate would not count. Send from: said if the person told you.")
    for out in (fly.write(), fly.edit(main=["calves"], **{"from": "estimate"})):
        assert (out["message"], out["fix"]) == refused
    assert fly.revision == held and works(send.uid)[2] == "Bench Press"
    assert ok(fly.write(**{"from": "said"}))["summary"] == WORKS_CHEST  # what they said is taken


# ---------------------------------------------------------------- changing them

def test_a_change_says_who_it_is_from(send, fly):  # noqa: F811
    ok(fly.write())
    out = fly.edit(main=["triceps"])
    assert (out["message"], out["fix"]) == (
        "from is missing.", "Nothing was saved. Send main and also as they are now to be, and from: said when the person told you, "
                            "estimate when you worked it out.")
    assert fly.revision == 2

    out = ok(fly.edit(main=["triceps"], also=["chest"], **{"from": "said"}))
    assert out["summary"] == "zorbo fly: Works triceps, and chest at half." and (out["id"], out["changed"]) == (fly.id, ["main", "also", "from"])
    assert (out["before"]["main"], out["after"]["main"], out["after"]["from"], out["after"]["revision"]) == (["chest"], ["triceps"], "said", 3)
    assert works(send.uid) == ({"triceps": 1, "chest": 0.5}, False, None)
    assert ok(fly.edit(main=["triceps"], also=["chest"], **{"from": "said"}))["summary"] == SAME and fly.revision == 3


def test_a_change_with_no_word_of_main_never_clears_it_and_an_empty_one_does(send, fly):  # noqa: F811
    ok(fly.write())
    for sent in ({}, {"also": ["triceps"]}, {"also": None}):
        assert fly.edit(**sent, **{"from": "said"})["message"] == "main is missing: the muscles it works most."
    assert "error" in fly.edit(main=["chest"], reps=8, **{"from": "said"}) and fly.revision == 2
    assert ok(fly.edit(main=None, **{"from": "said"}))["summary"] == "zorbo fly: Muscles not known."
    assert works(send.uid) == ({}, False, None)


def test_an_old_revision_changes_nothing(send, fly):  # noqa: F811
    ok(fly.write())
    for out in (fly.edit(1, main=["calves"], **{"from": "said"}), send(
            "restore_entry", kind="exercise", entry_id=fly.id, revision=1, undo_edit=True)):
        assert out["error"] == "stale_revision" and out["entry"]["main"] == ["chest"] and out["entry"]["revision"] == 2
    assert works(send.uid)[0] == {"chest": 1, "shoulders": 0.5}


def test_a_change_is_taken_back_once(send, fly):  # noqa: F811
    ok(fly.write())
    ok(fly.edit(main=["triceps"], **{"from": "said"}))
    out = ok(fly.undo())
    assert out["undone"] and out["summary"] == f"{WORKS_CHEST} Estimated by your AI."
    assert works(send.uid) == ({"chest": 1, "shoulders": 0.5}, True, None)
    held = fly.revision
    again = ok(fly.undo())
    assert (again["undone"], again["duplicate"], again["summary"]) == (
        False, True, "zorbo fly: the last edit was already undone, so nothing changed.")
    assert fly.revision == held


def test_several_changes_give_the_call_that_undoes_them(send, fly):  # noqa: F811
    out = ok(send(items=[lifts(ROW), {"kind": "exercise", "details": CHEST}]))
    assert [(one["kind"], one["entry_id"]) for one in out["undo"]] == [("exercise", fly.id)]
    ok(send("restore_entry", **out["undo"][0]))
    assert works(send.uid) == ({}, False, None)


def test_a_change_of_its_name_is_not_taken_back_here(send, fly):  # noqa: F811
    ok(own_ex.rename(send.uid, fly.id, "zorbo press thing"))
    out = send("restore_entry", kind="exercise", entry_id=fly.id, revision=2, undo_edit=True)
    assert out["message"] == "The last change of zorbo press thing was not to its muscles."


def test_a_lift_is_not_deleted_or_restored_here(send, fly):  # noqa: F811
    for out in (send("delete_entry", kind="exercise", entry_id=fly.id, revision=1), fly.undo(undo_edit=False)):
        assert out["message"] == "'exercise' is not a kind of entry."
    assert row_of(send.uid) is not None


def test_nobody_changes_what_another_person_s_lift_works(send, fly, make_user):  # noqa: F811
    other = make_user(time_zone="UTC").id
    theirs = ok(own_ex.create(other, FLY))["exercise"]["id"]
    ok(own_ex.set_muscles(other, theirs, ["chest"]))
    for function, more in (("edit_entry", {"details": {"main": ["calves"], "from": "said"}}), ("restore_entry", {"undo_edit": True})):
        assert send(function, kind="exercise", entry_id=theirs, revision=2, **more)["error"] == "not_found"
    assert works(other)[0] == {"chest": 1}


# ---------------------------------------------------------------- what an assistant is told

def test_the_functions_that_take_it_name_it_and_the_delete_function_does_not(client):  # noqa: F811
    """A delete refuses this kind, so its own words must not offer it."""
    said = {name: tool["inputSchema"]["properties"]["kind"]["description"] for name, tool in registered_tools(client).items()
            if name in ("log", "edit_entry", "restore_entry", "delete_entry")}
    assert " Or thing: to track one. Or exercise: the muscles of a new lift, when the answer asks. Or day, " in said["log"]
    assert " Or taken or thing. Or exercise. " in said["edit_entry"]
    assert " With undo_edit, goal, routine, program or exercise too: it undoes the last change. " in said["restore_entry"]
    assert "exercise" not in said["delete_entry"]


def test_the_guide_says_what_to_send(send):  # noqa: F811
    out = send("guide", topic="exercise")
    assert out["how"].endswith("The muscles a lift of their own works, when an answer asks for them. A lift of Spotter's list has its own. "
                               "edit_entry, kind exercise, takes main, also and from in details, as they are now to be.")
    sent = out["details"]["properties"]
    assert {name: one["description"] for name, one in sent.items()} == {
        "name": "The lift, as it was logged.", "main": "The muscles it works most.", "also": "The muscles that help.",
        "from": "said: the person told you. Left out: your estimate."}
    assert sent["main"]["items"]["enum"] == list(exercises.MUSCLE_NAMES) and sent["from"]["enum"] == ["said", "estimate"]
    [line] = [one for one in send("guide", topic="log")["kinds"] if one["kind"] == "exercise"]
    assert line["records"] == "Which muscles a lift of their own works."


# ---------------------------------------------------------------- the words, in pieces a page can mark

def test_the_words_come_in_pieces_that_say_which_muscle_is_main(send, fly):  # noqa: F811
    def said(name=FLY) -> dict:
        works(send.uid, name)
        out = own_ex.works_said(name)
        assert own_ex.works_words(name) == " ".join(filter(None, ("".join(words for words, _ in out["parts"]), out["estimate"])))
        return out
    assert said() == {"parts": [("Muscles not known.", None)], "estimate": None}
    ok(fly.write(main=["chest", "triceps"], also=["shoulders", "lats", "traps"]))
    assert said() == {"estimate": "Estimated by your AI.", "parts": [
        ("Works ", None), ("chest", 1), (" and ", None), ("triceps", 1), (", and ", None), ("shoulders", 0.5), (", ", None), ("lats", 0.5),
        (" and ", None), ("traps", 0.5), (" at half", None), (".", None)]}
    ok(own_ex.link(send.uid, fly.id, "Bench Press"))
    assert said() == {"parts": [("Works what Bench Press works.", None)], "estimate": None}
    assert ("chest", 1) in said("Bench Press")["parts"] and said("Bench Press")["estimate"] is None
