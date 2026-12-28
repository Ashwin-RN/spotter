"""A call that waits (contract figures-phase-1, 1p): it is kept as it was said, asked about once, and applied or dropped as
one. The record holds what was said and nothing else, before the answer, after a yes and after a no. Through the app's own
MCP endpoint and the day's page with every store switched. Synthetic data only; no network."""
import json
import random
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command

from app import db, fitness_store, services
from app.services import common, slips
from tests.test_asks import clock, eat  # noqa: F401 - fixture
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_rebirth_memory import ok, person, raw, site, switched  # noqa: F401 - fixtures
from tests.test_shapes_schema import _insert, _version, made  # noqa: F401 - fixture
from tests.test_slips import as_sets, edit, form, log, no, sets, squats, waiting, words, yes  # noqa: F401 - fixture
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

KEY = "the-same-call"


def sessions(uid) -> list[tuple]:
    """Every live session of the person, by day and then the order they were started: (its day, its notes, [(lift, set
    number, kg)] in the order of its sets)."""
    Session = fitness_store.ActivitySession
    with db.new_session() as s:
        rows = s.query(Session).filter(Session.user_id == uid, Session.deleted_at.is_(None)).order_by(Session.date, Session.id)
        return [(t.date.isoformat(), t.notes, [(x.exercise.name, x.set_number, x.weight_kg)
                                               for x in sorted(t.sets, key=lambda x: x.id)]) for t in rows]


def today(uid) -> list[tuple]:
    """The notes and sets of each session of the day."""
    return [(notes, rows) for on, notes, rows in sessions(uid) if on == ago(0)]


def squat(*numbered):
    return [("Back Squat", n, kg) for n, kg in numbered]


def at_once(*calls):
    """The calls sent in the same moment, and their answers."""
    with ThreadPoolExecutor(len(calls)) as pool:
        return [one.result() for one in [pool.submit(call) for call in calls]]


# ---------------------------------------------------------------- the same call sent again

def as_one(send):
    return dict(function="log", kind="lifts", parts=sets(171))


def beside_others(send):
    return dict(function="log", kind="lifts", parts=sets(70, 171, 72), notes="legs")


def one_item(send):
    return dict(function="log", items=[{"kind": "lifts", "parts": sets(171)}])


def two_items(send):
    return dict(function="log", items=[{"kind": "lifts", "parts": sets(171)}, {"kind": "lifts", "parts": sets(70, 180), "date": ago(1)},
                                       {"kind": "food", "details": {"entries": [{"description": "rice", "kcal": 300}]}}])


def an_edit(send):
    was = ok(log(send, sets(60, 65)))
    return dict(function="edit_entry", kind="lift_session", entry_id=was["id"], revision=was["session"]["revision"], sets=as_sets(60, 171))


def an_item_of_edits(send):
    was = ok(log(send, sets(60, 65)))
    return dict(function="edit_entry", items=[{"kind": "lift_session", "entry_id": was["id"], "revision": was["session"]["revision"],
                                               "sets": as_sets(60, 171)}])


SHAPES = pytest.mark.parametrize("shape", [as_one, beside_others, one_item, two_items, an_edit, an_item_of_edits])


# What the call sent once more says of the 171 kg: a lift's sets say the unit once, on the first of them.
SAID_AFTER = {shape: "60 kg \u00d7 5, 171 \u00d7 5" if shape is an_edit else "171 kg" for shape in SHAPES.args[1]}


@SHAPES
def test_the_same_call_sent_again_is_the_same_question_then_saved_and_writes_nothing_twice(squats, shape):
    sent = shape(squats)
    first, again = squats(**sent, key=KEY), squats(**sent, key=KEY)
    assert len(first["held"]) == 1 and again == first and waiting(squats.uid) == 1
    ok(yes(squats, first["held"][0]))
    record = sessions(squats.uid)
    assert 171 in [kg for *_, rows in record for *_, kg in rows]
    after = ok(squats(**sent, key=KEY))
    assert sessions(squats.uid) == record and waiting(squats.uid) == 0
    assert "held" not in after and SAID_AFTER[shape] in json.dumps(after, ensure_ascii=False) and "Not saved" not in json.dumps(after)
    assert not any(row.get("waiting") for row in after.get("results", ()))


@SHAPES
def test_the_same_call_sent_again_after_a_no_is_answered_as_not_saved(squats, shape):
    sent = shape(squats)
    first = squats(**sent, key=KEY)
    record = sessions(squats.uid)
    ok(no(squats, first["held"][0]))
    after = squats(**sent, key=KEY)
    assert sessions(squats.uid) == record and waiting(squats.uid) == 0
    assert "held" not in after and "Not saved" in json.dumps(after) and "until the person" not in json.dumps(after)


def test_a_true_second_set_of_that_weight_has_a_way_in_and_the_answer_says_it(squats):
    first, second = log(squats, sets(171), key="the-first-set"), log(squats, sets(171), key="the-second-set")
    assert second["held"][0]["log_if_yes"] == first["held"][0]["log_if_yes"] and waiting(squats.uid) == 1
    assert "after their yes" in second["held"][0]["note"]
    ok(yes(squats, first["held"][0]))
    ok(log(squats, sets(171), key="the-second-again"))
    assert today(squats.uid) == [("", squat((1, 171), (2, 171)))]


def test_the_answer_to_the_sets_leaves_a_weigh_in_of_the_same_call_waiting(squats):
    for n in range(1, 6):
        ok(squats("log", kind="bodyweight", date=ago(n), details={"kg": 80}))
    sent = dict(items=[{"kind": "lifts", "parts": sets(171)}, {"kind": "bodyweight", "details": {"kg": 95}}], key=KEY)
    first = ok(squats("log", **sent))
    ok(yes(squats, first["held"][0]))
    after = ok(squats("log", **sent))
    assert "held" not in after and after["proposal"] == first["proposal"]
    assert [row.get("waiting", False) for row in after["results"]] == [False, True]
    assert after["results"][1] == first["results"][1]
    ok(squats("log", kind="bodyweight", key="the-weigh-in", details={"action": "confirm", "proposal": after["proposal"]}))


def test_a_kept_answer_holds_no_question_of_the_day(send, clock):  # noqa: F811
    clock()
    said = dict(kind="food", details={"entries": [{"description": "rice", "kcal": 300}]}, key=KEY)
    first = ok(send("log", **said))
    assert first.pop("ask")["question"]
    assert ok(send("log", **said)) == first


def test_a_name_of_their_own_sent_again_with_a_set_that_waits_loses_no_question(send):
    own = dict(kind="lifts", details={"own": ["Barn Door Row"]})
    ok(send("log", **own, date=ago(3), parts=sets(20, lift="Barn Door Row")))
    out = send("log", **own, parts=sets(90, lift="Barn Door Row"))
    assert out["error"] == "ask_first" and waiting(send.uid) == 1
    ok(yes(send, out["held"][0]))
    assert today(send.uid) == [("", [("Barn Door Row", 1, 90)])]


# ---------------------------------------------------------------- one question a call

def test_one_question_names_every_weight_with_the_heaviest_of_its_lift_and_a_yes_saves_those_alone(squats):
    ok(log(squats, sets(50, lift="bench"), 5))
    out = ok(log(squats, [*sets(171, 70, 180), *sets(110, lift="bench")]))
    [held] = out["held"]
    assert "Back Squat 171 kg \u00d7 5, 180 \u00d7 5 and Bench Press 1 \u00d7 5 at 110 kg" in held["what"]  # a weight's unit once a lift
    for kg in ("171 kg", "180 kg", "110 kg"):
        assert kg in held["ask"], kg
    assert "71 kg" in held["why"] and "50 kg" in held["why"] and "Bench Press" in held["why"]
    assert today(squats.uid) == [("", squat((2, 70)))] and waiting(squats.uid) == 1
    ok(yes(squats, held))
    assert today(squats.uid) == [("", [*squat((1, 171), (2, 70), (3, 180)), ("Bench Press", 1, 110)])]


def test_a_call_of_several_entries_asks_one_question_and_its_yes_saves_each_in_its_own_session(squats):
    sent = two_items(squats)
    out = ok(squats(**sent))
    assert waiting(squats.uid) == 1 and "171 kg" in out["held"][0]["what"] and "180 kg" in out["held"][0]["what"]
    again = ok(squats(**sent))
    assert waiting(squats.uid) == 1 and again["held"][0]["log_if_yes"] == out["held"][0]["log_if_yes"]
    for n in (0, 1):
        [day] = ok(squats("get_log", date=ago(n)))["days"]
        assert [row["log_if_yes"] for row in day["held"]] == [out["held"][0]["log_if_yes"]]
    done = ok(yes(squats, out["held"][0]))
    assert [row["item"] for row in done["results"]] == [0, 1]
    assert today(squats.uid) == [("", squat((1, 171)))] and waiting(squats.uid) == 0


@pytest.mark.parametrize("had, sent, waits", [(6, 9, False), (6, 10, True), (2, 4, True), (71, 106.5, False), (71, 107, True)])
def test_over_one_and_a_half_times_is_the_whole_rule(send, had, sent, waits):
    ok(log(send, sets(had, lift="Lateral Raise"), 5))
    assert (log(send, sets(sent, lift="Lateral Raise")).get("error") == "ask_first") is waits


# ---------------------------------------------------------------- a set waits in one question

@pytest.fixture
def both(squats):
    """A person with a bench press of 80 kg too, whose 171 kg squat waits; .first is the question of it."""
    ok(log(squats, sets(80, lift="bench"), 5))
    squats.first = log(squats, sets(171), key="the-first-call")["held"][0]
    return squats


def with_a_bench(send, **more):
    """That squat said again, in one call with a bench press that must wait too: the one question of the call."""
    [held] = ok(send("log", items=[{"kind": "lifts", "parts": sets(171)}, {"kind": "lifts", "parts": sets(140, lift="bench")}],
                     **more))["held"]
    return held


SAVED = [("", [*squat((1, 171)), ("Bench Press", 1, 140)])]


def test_a_set_said_again_beside_a_new_one_waits_in_the_one_question_of_both(both):
    held = with_a_bench(both)
    assert "171 kg" in held["what"] and "140 kg" in held["what"] and "after their yes" in held["note"]
    [day] = ok(both("get_log", date=ago(0)))["days"]
    page = both.client.get(f"/day/{ago(0)}")
    assert waiting(both.uid) == 1 and [row["log_if_yes"] for row in day["held"]] == [held["log_if_yes"]]
    assert page.text.count("Yes, save it") == 1 and form(page)[1] == held["log_if_yes"]["details"]["proposal"]
    ok(yes(both, held))
    assert today(both.uid) == SAVED and yes(both, both.first)["error"] == "proposal_expired"
    assert today(both.uid) == SAVED and waiting(both.uid) == 0


@pytest.mark.parametrize("answer", [yes, no])
def test_an_answer_to_the_question_that_was_taken_in_writes_nothing_and_gives_the_one_that_holds_its_set(both, answer):
    held = with_a_bench(both)
    old = answer(both, both.first)
    assert old["error"] == "ask_first" and "part of a later one" in old["message"] and "140 kg" in old["fix"]
    assert old["held"][0]["log_if_yes"] == held["log_if_yes"] and today(both.uid) == [] and waiting(both.uid) == 1
    ok(yes(both, old["held"][0]))
    assert today(both.uid) == SAVED and waiting(both.uid) == 0
    ok(answer(both, both.first))  # its kept answer now says what became of the set
    assert today(both.uid) == SAVED


def test_the_first_call_sent_again_asks_the_question_of_both_and_then_says_it_is_saved(both):
    held = with_a_bench(both)
    again = log(both, sets(171), key="the-first-call")
    assert again["error"] == "ask_first" and again["held"][0]["log_if_yes"] == held["log_if_yes"] and waiting(both.uid) == 1
    ok(yes(both, again["held"][0]))
    after = ok(log(both, sets(171), key="the-first-call"))
    assert "held" not in after and "171 kg" in json.dumps(after, ensure_ascii=False) and today(both.uid) == SAVED


def test_the_page_drawn_before_says_the_set_still_waits(both):
    address, token = form(both.client.get(f"/day/{ago(0)}"))
    with_a_bench(both)
    late = post(both.client, address, proposal=token, action="confirm")
    assert late.status_code == 400 and "still waits" in words(late) and "answered already" not in words(late)
    assert today(both.uid) == [] and waiting(both.uid) == 1


def test_a_set_of_a_question_of_several_said_alone_is_still_in_that_question(both):
    held = with_a_bench(both)
    for parts in (sets(171), sets(140, lift="bench")):
        [again] = log(both, parts)["held"]
        assert again["log_if_yes"] == held["log_if_yes"] and "already waiting" in again["note"]
    assert waiting(both.uid) == 1


def test_two_that_wait_apart_and_are_said_together_are_one_question_from_then_on(both):
    log(both, sets(140, lift="bench"))
    assert waiting(both.uid) == 2
    held = with_a_bench(both)
    assert waiting(both.uid) == 1 and with_a_bench(both)["log_if_yes"] == held["log_if_yes"]
    done = ok(yes(both, held))
    assert today(both.uid) == SAVED and len(done["results"]) == 2


def test_the_same_set_in_two_entries_of_one_call_is_two_sets(squats):
    sent = {"items": [{"kind": "lifts", "parts": sets(171)}, {"kind": "lifts", "parts": sets(171)}]}
    first, again = ok(squats("log", **sent))["held"][0], ok(squats("log", **sent))["held"][0]
    assert again["log_if_yes"] == first["log_if_yes"] and waiting(squats.uid) == 1
    ok(yes(squats, first))
    assert today(squats.uid) == [("", squat((1, 171), (2, 171)))]


def test_an_edit_that_waits_said_again_beside_another_is_in_the_one_question_of_both(squats):
    first, second = ok(log(squats, sets(60))), ok(log(squats, sets(65), 1))

    def change(was, kg):
        return {"kind": "lift_session", "entry_id": was["id"], "revision": was["session"]["revision"], "sets": as_sets(kg)}
    [old] = edit(squats, first, as_sets(171))["held"]
    [held] = ok(squats("edit_entry", items=[change(first, 171), change(second, 180)]))["held"]
    assert waiting(squats.uid) == 1 and yes(squats, old)["held"][0]["log_if_yes"] == held["log_if_yes"]
    ok(yes(squats, held))
    assert [kg for *_, rows in sessions(squats.uid)[1:] for *_, kg in rows] == [180, 171] and waiting(squats.uid) == 0


# ---------------------------------------------------------------- a log: its number, its place, its session

def test_a_set_that_waits_keeps_the_number_and_the_place_it_was_said_in(squats):
    out = ok(log(squats, [*sets(70), *sets(40, lift="bench"), *sets(171, 72), *sets(42, lift="bench")]))
    others = [*squat((1, 70)), ("Bench Press", 1, 40), *squat((3, 72)), ("Bench Press", 2, 42)]
    assert today(squats.uid) == [("", others)]
    done = ok(yes(squats, out["held"][0]))
    assert done["id"] == out["id"]
    assert today(squats.uid) == [("", [*others[:2], *squat((2, 171)), *others[2:]])]
    ok(squats("restore_entry", kind="lift_session", entry_id=done["id"], undo_edit=True, revision=done["session"]["revision"]))
    assert today(squats.uid) == [("", others)]


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 2, 0)])
def test_the_order_the_questions_are_answered_in_changes_nothing(squats, order):
    asked = [log(squats, parts)["held"][0] for parts in (sets(171), sets(180, 60), sets(62, 190))]
    for n in order:
        ok(yes(squats, asked[n]))
    assert today(squats.uid) == [("", squat((1, 171), (2, 180), (3, 60), (4, 62), (5, 190)))]


def test_a_session_that_only_waits_is_one_session_whoever_adds_to_it_and_its_notes_are_there_once(squats):
    first = log(squats, sets(171), notes="legs")
    ok(log(squats, sets(60, lift="bench"), notes="then chest"))
    ok(yes(squats, first["held"][0]))
    [(notes, rows)] = today(squats.uid)
    assert rows == [*squat((1, 171)), ("Bench Press", 1, 60)] and sorted(notes.split("\n")) == ["legs", "then chest"]


def test_the_morning_that_waits_stays_apart_from_the_evening(squats):
    morning = log(squats, sets(171), notes="AM")
    ok(log(squats, sets(50, lift="bench"), notes="PM", details={"new_session": True}))
    ok(log(squats, sets(52, lift="bench")))
    ok(yes(squats, morning["held"][0]))
    assert today(squats.uid) == [("AM", squat((1, 171))), ("PM", [("Bench Press", 1, 50), ("Bench Press", 2, 52)])]


def test_a_new_session_asked_for_is_new_and_one_however_much_of_it_waits(squats):
    ok(log(squats, sets(60), notes="AM"))
    evening = log(squats, sets(171), notes="PM", details={"new_session": True})
    ok(log(squats, sets(72)))
    ok(yes(squats, evening["held"][0]))
    assert today(squats.uid) == [("AM", squat((1, 60))), ("PM", squat((1, 171), (2, 72)))]


def test_a_set_that_waits_never_lands_in_a_session_of_another_call(squats):
    first = log(squats, sets(171), notes="mine")
    ok(services.log_lifts(squats.uid, {"sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5}], "new_session": True}, "web"))
    ok(yes(squats, first["held"][0]))
    assert today(squats.uid) == [("mine", squat((1, 171))), ("", [("Bench Press", 1, 60)])]


def test_the_yes_follows_its_session_to_another_day(squats):
    out = ok(log(squats, sets(70, 171)))
    ok(squats("edit_entry", kind="lift_session", entry_id=out["id"], revision=out["session"]["revision"], date=ago(1)))
    assert "held" not in ok(squats("get_log", date=ago(0)))["days"][0]
    assert ok(yes(squats, out["held"][0]))["session"]["date"] == ago(1)
    assert today(squats.uid) == [] and sessions(squats.uid)[-1] == (ago(1), "", squat((1, 70), (2, 171)))


@pytest.mark.parametrize("parts", [(70, 171), (171,)])
def test_a_yes_whose_session_was_deleted_writes_nothing_and_makes_no_other(squats, parts):
    out = log(squats, sets(*parts), notes="legs")
    entry = out["id"] if "id" in out else ok(log(squats, sets(60)))["id"]
    ok(services.delete_entry(squats.uid, "lift_session", entry, "web"))
    late = yes(squats, out["held"][0])
    assert "error" in late and "deleted" in late["message"] and "again" in late["fix"]
    assert today(squats.uid) == [] and waiting(squats.uid) == 0


def test_a_set_sent_by_its_number_goes_on_waiting_and_its_number_is_taken(squats):
    was = ok(log(squats, sets(70)))

    def numbered(n, kg, **more):
        return squats("log", kind="lifts", details={"session_id": was["id"]},
                      parts=[{**sets(kg, lift="Back Squat")[0], "set_number": n}], **more)
    first, again = numbered(2, 171), numbered(2, 171)
    assert again["held"][0]["log_if_yes"] == first["held"][0]["log_if_yes"] and waiting(squats.uid) == 1
    ok(numbered(3, 72))
    assert ok(numbered(3, 72))["duplicate"] is True and today(squats.uid) == [("", squat((1, 70), (3, 72)))]
    ok(no(squats, first["held"][0]))
    ok(numbered(4, 74))
    assert today(squats.uid) == [("", squat((1, 70), (3, 72), (4, 74)))]


def test_the_right_set_sent_by_the_number_of_one_that_waits_is_saved_by_it(squats):
    was = ok(log(squats, sets(70)))
    wrong, right = ([{**sets(kg, lift="Back Squat")[0], "set_number": 2}] for kg in (171, 71))
    [held] = squats("log", kind="lifts", details={"session_id": was["id"]}, parts=wrong)["held"]
    ok(squats("log", kind="lifts", details={"session_id": was["id"]}, parts=right))
    ok(no(squats, held))
    assert today(squats.uid) == [("", squat((1, 70), (2, 71)))]


def test_a_gap_a_no_left_in_the_numbers_is_no_change_of_an_edit(squats):
    out = ok(log(squats, sets(70, 171, 72)))
    ok(no(squats, out["held"][0]))
    done = ok(edit(squats, out, as_sets(70, 72), notes="legs"))
    assert done["changed"] == ["notes"] and today(squats.uid) == [("legs", squat((1, 70), (3, 72)))]


@pytest.mark.parametrize("seed", range(12))
def test_every_yes_in_any_order_leaves_the_record_as_if_nothing_had_waited(squats, make_user, monkeypatch, seed):
    """Calls made at random, asked about and then answered yes at random moments, against the same calls with no question."""
    r = random.Random(seed)
    calls = [dict(parts=[*sets(*r.choices((60, 65, 171, 180), k=r.randint(1, 3))), *sets(*r.choices((40, 120), k=r.randint(0, 2)), lift="bench")],
                  **({"details": {"new_session": True}} if r.random() < .3 else {})) for _ in range(5)]
    ok(log(squats, sets(45, lift="bench"), 10))
    asked = []
    for call in calls:
        asked += log(squats, **call).get("held", ())
        if asked and r.random() < .3:
            ok(yes(squats, asked.pop(r.randrange(len(asked)))))
    for held in r.sample(asked, len(asked)):
        ok(yes(squats, held))
    answered = today(squats.uid)
    for entry in {row["id"] for row in ok(squats("get_log", date=ago(0)))["days"][0]["sessions"]}:
        ok(services.delete_entry(squats.uid, "lift_session", entry, "web"))
    monkeypatch.setattr(slips, "far", lambda kg, top: False)
    for call in calls:
        ok(log(squats, **call))
    assert answered == today(squats.uid)


# ---------------------------------------------------------------- an edit waits whole

@pytest.mark.parametrize("sent", [(171, 60, 65), (60, 171), (60, 171, 65), (62, 171, 70)])
def test_nothing_of_an_edit_is_written_until_the_yes_and_a_no_leaves_the_session_as_it_was(squats, sent):
    was = ok(log(squats, sets(60, 65, 70), notes="legs"))
    record = sessions(squats.uid)
    for answer in (no, yes):
        out = edit(squats, was, as_sets(*sent), notes="felt good", date=ago(1))
        assert out["error"] == "ask_first" and len(out["held"]) == 1 and sessions(squats.uid) == record
        ok(answer(squats, out["held"][0]))
        if answer is no:
            assert sessions(squats.uid) == record
    assert sessions(squats.uid)[1:] == [(ago(1), "felt good", squat(*enumerate(sent, 1)))]


def test_a_no_to_an_edit_says_how_to_put_the_right_number_in_that_same_set(squats):
    was = ok(log(squats, sets(60, 65)))
    [held] = edit(squats, was, as_sets(60, 171))["held"]
    assert "same set" in held["ask"] and "log the right" not in held["ask"]
    said = ok(no(squats, held))["summary"]
    assert "edit_entry" in said and str(was["id"]) in said and "same set" in said and "new set" not in said
    ok(edit(squats, was, as_sets(60, 71)))
    assert today(squats.uid) == [("", squat((1, 60), (2, 71)))]


def test_two_waiting_edits_of_one_set_are_never_two_sets(squats):
    was = ok(log(squats, sets(60)))
    [first], [second] = edit(squats, was, as_sets(171))["held"], edit(squats, was, as_sets(180))["held"]
    assert waiting(squats.uid) == 2
    done = ok(yes(squats, first))
    assert today(squats.uid) == [("", squat((1, 171)))]
    late = yes(squats, second)
    assert late["revision"] == done["after"]["revision"] and late["entry"]["sets"][0]["weight_kg"] == 171 and "again" in late["fix"]
    assert today(squats.uid) == [("", squat((1, 171)))] and waiting(squats.uid) == 0


def test_a_yes_to_an_edit_works_with_the_last_writes_of_the_hour(squats, monkeypatch):
    was = ok(log(squats, sets(60)))
    [held] = edit(squats, was, as_sets(171))["held"]
    monkeypatch.setattr(common, "WRITE_LIMIT", 3)
    assert log(squats, sets(61))["error"] == "too_many_writes"
    ok(yes(squats, held))
    assert today(squats.uid) == [("", squat((1, 171)))]


# ---------------------------------------------------------------- what the yes says, and the page's

def test_the_yes_says_what_a_log_would_of_a_day_marked_rest(squats):
    for n in (1, 2, 3):
        ok(squats("log", kind="day", date=ago(n), details={"state": "rest"}))
    said = ok(log(squats, sets(70), 3))["summary"].split("Thu 17 Dec")[-1]
    clash = said[said.index("was marked"):]
    one = log(squats, sets(171), 3)["held"][0]
    assert clash in ok(yes(squats, one))["summary"]
    both = ok(squats("log", items=[{"kind": "lifts", "parts": sets(300), "date": ago(n)} for n in (1, 2)]))
    assert ok(yes(squats, both["held"][0]))["summary"].count(clash) == 2


def test_the_page_and_the_assistant_give_one_answer(squats):
    was = ok(log(squats, sets(60)))
    edit(squats, was, as_sets(171))
    [second] = edit(squats, was, as_sets(180))["held"]
    page = squats.client.get(f"/day/{ago(0)}")
    assert page.text.count("Yes, save it") == 2 and "change to the session" in words(page)
    address, token = form(page)
    assert post(squats.client, address, proposal=token, action="confirm").status_code == 303
    assert today(squats.uid) == [("", squat((1, 171)))]
    late = post(squats.client, address, proposal=second["log_if_yes"]["details"]["proposal"], action="confirm")
    assert late.status_code == 409 and "still waits" not in words(late) and "changed" in words(late)
    assert today(squats.uid) == [("", squat((1, 171)))] and waiting(squats.uid) == 0


def test_the_lifts_guide_names_the_two_fields_of_an_answer(send):
    details = ok(send("guide", topic="lifts"))["details"]["properties"]
    for name in ("action", "proposal"):
        assert "waits" in details["action"]["description"] and details[name]["description"]
    [line] = [line for line in ok(send("guide", topic="log"))["kinds"] if line["kind"] == "lifts"]
    assert {"action", "proposal"} <= set(line["details"])


# ---------------------------------------------------------------- in the same moment

def test_one_yes_sent_twice_at_once_saves_once(squats):
    [held] = log(squats, sets(70, 171))["held"]
    call = held["log_if_yes"]
    out = at_once(*[lambda n=n: squats("log", **{**call, "key": f"{call['key']}-{n}"}) for n in range(4)])
    assert sorted("error" in one for one in out) == [False, True, True, True]
    assert today(squats.uid) == [("", squat((1, 70), (2, 171)))] and waiting(squats.uid) == 0


@pytest.mark.parametrize("go", range(3))
def test_a_yes_beside_a_no_is_one_of_the_two(squats, go):
    [held] = log(squats, sets(70, 171))["held"]
    said_yes, said_no = at_once(lambda: yes(squats, held), lambda: no(squats, held))
    assert ("error" in said_yes) != ("error" in said_no) and waiting(squats.uid) == 0
    assert today(squats.uid) == [("", squat((1, 70), (2, 171)) if "error" in said_no else squat((1, 70)))]


@pytest.mark.parametrize("go", range(3))
def test_a_yes_to_an_edit_beside_another_edit_is_one_of_the_two(squats, go):
    was = ok(log(squats, sets(60, 65)))
    [held] = edit(squats, was, as_sets(60, 171))["held"]
    said_yes, other = at_once(lambda: yes(squats, held), lambda: edit(squats, was, as_sets(62)))
    assert ("error" in said_yes) != ("error" in other) and waiting(squats.uid) == 0
    assert today(squats.uid) == [("", squat((1, 60), (2, 171)) if "error" in other else squat((1, 62)))]


@pytest.mark.parametrize("go", range(3))
def test_a_yes_to_a_log_beside_an_edit_of_its_session_loses_neither(squats, go):
    out = ok(log(squats, sets(70, 171)))
    said_yes, other = at_once(lambda: yes(squats, out["held"][0]), lambda: edit(squats, out, as_sets(72)))
    ok(said_yes)
    assert today(squats.uid) == [("", squat((1, 70), (2, 171)) if "error" in other else squat((1, 72), (2, 171)))]


# ---------------------------------------------------------------- the way down

def test_down_refuses_while_a_lift_waits_and_not_for_a_weigh_in(made):  # noqa: F811
    cfg, engine = made
    ends = {"lifts": "9999-01-01 00:00:00.000000", "weigh-in": "2026-12-24 08:05:00.000000"}
    with engine.begin() as c:
        for token, end in ends.items():
            _insert(c, "weight_proposal", user_id=1, token=token, channel="claude", evidence="e", authority="a", expires_at=end,
                    payload=json.dumps({"operation": "lifts", "parts": "171 kg"} if token == "lifts" else {"kg": 95}, separators=(",", ":")))
    with pytest.raises(RuntimeError) as refused:
        command.downgrade(cfg, "0035")
    assert "1 lift" in str(refused.value) and "171" not in str(refused.value) and _version(engine) == "0036"
    with engine.begin() as c:
        c.exec_driver_sql("DELETE FROM weight_proposal WHERE token = 'lifts'")
    command.downgrade(cfg, "0035")
    assert _version(engine) == "0035"
