"""What the end review of the figures rebuild found in what is written (contracts figures-phase-2 and -3): each fault as the rule it
broke. What a file brings in is in test_end_review_import.py."""
import re

import pytest
from sqlalchemy import event, func, select

from app import db, details, pieces, rules, services, shape_store
from app.services import happened, page_reads, weight
from app.services import entries as change
from tests.test_day_people import ago
from tests.test_import_details import SQUAT, Cardio, entries
from tests.test_pieces_areas import Diary
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def measured(uid, word, value, unit="count", **more) -> dict:
    return happened.log(uid, "number", {"about": "test", "word": word, "value": value, "unit": unit, **more}, "claude")





def rows(uid) -> list:
    with db.new_session() as s:
        Fact = shape_store.DayFact
        return list(s.scalars(select(Fact).where(Fact.user_id == uid, Fact.deleted_at.is_(None)).order_by(Fact.id)))


def say(uid, about, word, **more) -> dict:
    return happened.log(uid, "event", {"about": about, "word": word, **more}, "claude")


# ================================================================ when two of a person's words are one

@pytest.mark.parametrize("one, other, same", [
    ("1.5 km", "15 km", False), ("1.5 km", "1,5 km", True), ("seat 4.5", "seat 45", False), ("Farmer's walk", "farmers walks", True),
    ("St. Mary", "st mary", True), (".", "/", False), ("half-marathon", "Half marathon", True)])
def test_a_point_between_two_digits_counts_and_no_other_mark_does(one, other, same):
    assert (rules.words_key(one) == rules.words_key(other)) is same
    assert (details.label_key(one) == details.label_key(other)) is same


def test_two_races_of_a_day_are_two_when_their_distances_are(person):  # noqa: F811
    first, second = ok(say(person, "race", "1.5 km")), ok(say(person, "race", "15 km"))
    assert not second["duplicate"] and first["id"] != second["id"] and ok(say(person, "race", "1,5 KM"))["duplicate"]


def test_two_ways_of_doing_a_test_are_two_lines(person):  # noqa: F811
    for method, value in (("1.5 kg", 10), ("15 kg", 20)):
        ok(measured(person, "arm hold", value, "s", method=method))
    with db.new_session() as s:
        user = s.get(happened.User, person)
        assert [float(value) for line in happened.lines(s, user, f"test:{rows(person)[0].id}", ago(0)) for value in
                line.days.values()] == [10, 20]


# ================================================================ a test's name, its size and its unit

@pytest.mark.parametrize("name", ["knee pain", "pain, knee", "pain: knee", "pain/knee", "(pain)", "bodyfat%", "period/day",
                                  "resting/blood pressure", "hrv(ms)", *pieces.NOT_KEPT, *pieces.NOT_KEPT_ALSO])
def test_a_name_spotter_does_not_keep_is_refused_whatever_mark_stands_beside_it(person, name):  # noqa: F811
    assert measured(person, name, 4)["error"] == "not_kept"
    hop = ok(measured(person, "hop", 4))["id"]
    assert change.edit_entry(person, "number", hop, {"word": name}, "claude")["error"] == "not_kept"
    assert [row.word for row in rows(person)] == ["hop"]


@pytest.mark.parametrize("name", ["sit-to-stand", "sit and reach (left)", "grip, right", "balance/eyes shut", "egg-and-spoon"])
def test_an_ordinary_name_with_a_mark_in_it_is_kept(person, name):  # noqa: F811
    assert ok(measured(person, name, 4))["entry"]["word"] == name


def test_a_new_spelling_of_a_name_is_let_in_by_the_same_rule(person):  # noqa: F811
    grip = ok(measured(person, "grip", 40, "kg"))["id"]
    assert change.edit_entry(person, "number", grip, {"word": "grip" + "-" * 35}, "claude")["error"] == "invalid_field"
    assert ok(change.edit_entry(person, "number", grip, {"word": "Grip"}, "claude"))["after"]["word"] == "Grip"


@pytest.mark.parametrize("value, unit", [(0.004, "kg"), (0.001, "km"), (-0.001, "cm")])
def test_a_figure_too_small_to_keep_is_refused_and_never_0(person, value, unit):  # noqa: F811
    out = measured(person, "pinch", value, unit)
    assert out["error"] == "invalid_field" and f"{rules.as_sent(value)} {unit} is too little" in out["message"] and not rows(person)
    assert ok(measured(person, "pinch", 0, "kg"))["entry"]["value"] == 0


@pytest.mark.parametrize("kept, moved", [((3, "km"), (1, "cm")), ((3, "mm"), (200_000, "cm"))])
def test_a_figure_that_does_not_fit_its_new_name_s_unit_stays_as_it_is(person, kept, moved):  # noqa: F811
    ok(measured(person, "reach", *kept))
    stretch = ok(measured(person, "stretch", *moved))["id"]
    out = change.edit_entry(person, "number", stretch, {"word": "reach"}, "claude")
    assert out["error"] == "invalid_field" and out["field"] == "word", out
    assert [(row.word, row.value, row.unit) for row in rows(person)][1] == ("stretch", *moved)


def test_the_same_figure_again_is_a_repeat_whatever_unit_the_first_is_kept_in(person):  # noqa: F811
    first = ok(measured(person, "grip", 1, "kg"))["id"]
    ok(services.delete_entry(person, "number", first, "web", revision=1))
    ok(measured(person, "grip", 5, "lb"))
    ok(services.restore_entry(person, "number", first, "web", revision=2))
    assert ok(measured(person, "grip", 5, "lb"))["duplicate"] and len(rows(person)) == 2


def test_a_unit_spotter_does_not_keep_is_never_offered_as_a_count(person):  # noqa: F811
    out = measured(person, "insulin", 10, "units")
    assert out["error"] == "not_kept" and out["fix"].startswith("Do not send it as a count or in another unit.")


@pytest.mark.parametrize("value, says", [("120/80", "/80 is none of these"), ("7/10", "a score of energy"), ("10/10", "a score of energy")])
def test_a_score_is_never_over_what_it_is_out_of(person, value, says):  # noqa: F811
    out = happened.log(person, "number", {"about": "test", "word": "morning reading", "value": value}, "claude")
    assert says in out["message"] and "Nothing was written." in out["message"] and not rows(person)


def test_an_event_that_is_there_twice_is_one_time_of_it(person):  # noqa: F811
    first = ok(say(person, "ill", "flu"))["id"]
    ok(services.delete_entry(person, "event", first, "web", revision=1))
    ok(say(person, "ill", "flu"))
    ok(services.restore_entry(person, "event", first, "web", revision=2))
    cold = ok(say(person, "ill", "cold"))["id"]

    def says():
        return page_reads.answer(person, page_reads.asked(person, ["events"])[0])["results"][0]["says"][0]
    assert says().startswith("Events: 2 ")
    ok(change.edit_entry(person, "event", cold, {"word": "flu"}, "web"))
    assert says().startswith("Events: 1 ")


# ================================================================ a word changed everywhere, and a set's own lift

def renamed(uid, was, now, label="technique") -> dict:
    return ok(change.edit_entry(uid, "label", None, {"label": label, "from": was, "to": now}, "claude"))


def test_a_word_changed_everywhere_is_changed_in_a_set_that_waits(person):  # noqa: F811
    def log(kg, on):
        return services.log_lifts(person, {"date": on.isoformat(), "sets": [
            {"exercise": SQUAT, "weight_kg": kg, "reps": 5, "details": {"technique": ["pausd"], "reps_left": 1}}]}, "claude")
    ok(log(100, ago(8)))
    [waits] = log(250, ago(1))["held"]
    renamed(person, "pausd", "paused")
    ok(weight.resolve(person, waits["log_if_yes"]["details"]["proposal"], "confirm", "claude", kind="lifts"))
    assert [details.load(x["details"]) for e in entries(person) for x in e["sets"]] == [{"reps_left": 1, "technique": ["paused"]}] * 2


def workouts(uid, how_many) -> None:
    held = Diary(uid)
    for n in range(how_many):
        for x in held.lift(ago(n * 3 + 1), ("Back Squat", 100, 5), ("Bench Press", 60, 5)).sets:
            x.details = details.dump({"technique": ["paused"]})
    held.save()


@pytest.fixture
def counted():
    """How many statements a piece of work runs."""
    engine, n = db.get_engine(), [0]

    def ran(*_):
        n[0] += 1

    def count(work) -> int:
        n[0] = 0
        event.listen(engine, "before_cursor_execute", ran)
        try:
            work()
        finally:
            event.remove(engine, "before_cursor_execute", ran)
        return n[0]
    return count


def test_a_word_is_changed_in_100_entries_with_the_statements_of_3(make_user, counted):
    few, many = make_user().id, make_user().id
    workouts(few, 3)
    workouts(many, 100)
    assert counted(lambda: renamed(many, "paused", "slow")) == counted(lambda: renamed(few, "paused", "slow"))
    assert {x["details"] for e in entries(many) for x in e["sets"]} == {'{"technique":["slow"]}'}


def test_an_entry_keeps_its_10_newest_versions_when_many_are_changed_at_once(person):  # noqa: F811
    workouts(person, 2)
    words = ["paused", *(f"way {n}" for n in range(12))]
    for was, now in zip(words, words[1:]):
        renamed(person, was, now)
    Kept = change.fitness_store.Revision
    with db.new_session() as s:
        assert [n for _, n in s.execute(select(Kept.entry_id, func.count()).where(Kept.user_id == person).group_by(Kept.entry_id))] == [10, 10]
        assert all('way 11' not in kept.before and 'paused' not in kept.before for kept in s.scalars(select(Kept)))


def test_a_set_of_a_lift_hidden_since_is_still_its_session_s_own(person):  # noqa: F811
    ok(services.exercises_own.create(person, "Zorbo Press", "reps"))
    entry = ok(services.log_lifts(person, {"date": ago(1).isoformat(), "sets": [
        {"exercise": "Zorbo Press", "weight_kg": 40, "reps": 8, "details": {"technique": ["pausd"]}}]}, "claude"))["id"]
    ok(services.exercises_own.hide(person, "Zorbo Press", "web"))
    renamed(person, "pausd", "paused")
    out = change.edit_entry(person, "lift_session", entry, {"set_details": [
        {"exercise": "Zorbo Press", "set_number": 1, "reps_left": 2}]}, "claude")
    assert ok(out)["changed"] == ["set_details"]
    assert [x["details"] for e in entries(person) for x in e["sets"]] == ['{"reps_left":2,"technique":["paused"]}']


# ================================================================ the page of an entry

def run_with(uid, **said) -> int:
    return ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 45, "distance_km": 5, "date": ago(3).isoformat(),
                                        "details": said}, "claude"))["id"]


def sent(client, run, **typed):
    at = f"/entries/cardio_entry/{run}/edit"
    form = dict(re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', client.get(at).text))
    return client.post(at, data={**form, "exercise": "Outdoor Run", "notes": "", **typed}, follow_redirects=False)


def test_the_time_moving_is_on_the_form_of_a_run_that_has_one_and_can_be_put_right(site):  # noqa: F811
    client, _, uid, _ = site
    run = run_with(uid, moving_min=40.5, effort=5)
    out = sent(client, run, minutes="35")
    assert out.status_code == 400 and "Time moving was not saved: give more than 0 and at most 600, and no more than the minutes" in out.text
    assert "Give the minutes, from 1 to 600." not in out.text and 'value="40.5"' in out.text

    def kept():
        [row] = [row for row in entries(uid, Cardio) if row["id"] == run]
        return row["minutes"], details.load(row["details"])
    assert kept() == (45, {"effort": 5, "moving_min": 40.5})
    assert sent(client, run, minutes="35", moving_min="33").status_code == 303 and kept() == (35, {"effort": 5, "moving_min": 33})
    assert sent(client, run, moving_min="").status_code == 303 and kept() == (35, {"effort": 5})
    assert "moving_min" not in client.get(f"/entries/cardio_entry/{run}/edit").text


def test_a_form_that_changes_nothing_of_it_writes_nothing(site):  # noqa: F811
    client, _, uid, _ = site
    run = run_with(uid, moving_min=40.5)
    assert sent(client, run).status_code == 303
    assert [row["revision"] for row in entries(uid, Cardio)] == [1]


# ================================================================ the time an answer takes

def test_effort_minutes_are_read_as_often_over_2_years_as_over_2_months(make_user, counted):
    def reads(how_long) -> int:
        uid = make_user().id
        held = Diary(uid)
        for n in range(1, how_long, 3):
            held.lift(ago(n), ("Back Squat", 100, 5)).details = details.dump({"effort": 5 + n % 4, "minutes": 40 + n % 20})
        held.save()
        ask, missed = page_reads.asked(uid, ["squat by effort minutes"])
        assert not missed
        with db.new_session() as s:
            assert s.get(happened.User, uid)
        return counted(lambda: page_reads.answer(uid, pieces.replace(ask, over="all")))
    assert reads(730) == reads(60)
