"""The answers on weeks, climbs, labels and habits (contract figures-phase-2, 2h), each read from a record worked out by hand,
one just short of its least and one with nothing said. The details stand in the rows as their column keeps them. No network, no
clock but the test's: today is Thursday 17 December 2026, in the week of Monday the 14th."""
import random
import re
import time
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

import pytest
from sqlalchemy import delete

from app import charts, db, details, pieces, shape_store, shapes
from app.fitness_store import ActivityCardio, ActivityClimb
from app.models import User
from app.services import days, page_reads, reads_labels
from tests.test_pieces_answers import SAID, asked
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import DAY, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

LOAD, GRADE, NEVER = "workouts~load", "climbs~grade", "climbs~never-done"
LIFTS, MUSCLES = "workouts~days-since", "muscles~days-since"
RUNS_KEPT, BENCH_KEPT = "activity:run~weeks-kept", "lift:bench-press~weeks-kept"
EVERY = (LOAD, GRADE, NEVER, LIFTS, MUSCLES, RUNS_KEPT, BENCH_KEPT, "activity:run~gear", "cardio~route", "cardio~match",
         "cardio~result", "climbs~style", "climbs~climb", "workouts~gear", "sets~technique", "lift:bench-press~setup",
         "lift:bench-press~first-last", "lift:bench-press~first-last:from-100kg", "activity:run~first-last:from-10km",
         "workouts~first-last", "climbs~first-last", "food~first-last:over-3000kcal")


def answer(uid, link, over=None, on=None) -> dict:
    ask = pieces.read_link(f"show={link}", DAY)
    assert ask is not None and not ask.dropped, link
    return page_reads.answer(uid, replace(ask, over=over or ask.over, on=on))


def says(uid, link, **when) -> list[str]:
    [result] = answer(uid, link, **when)["results"]
    assert not any(pieces.FAILED in text for text in result["says"]), result
    return result["says"]


def kept(row, **said):
    row.details = details.dump(said)
    return row


def run(diary, n, km=5, minutes=30, activity="Outdoor Run", **said):
    return kept(diary._add(ActivityCardio(
        user_id=diary.uid, date=ago(n), exercise_id=diary.ids[activity], minutes=minutes, distance_km=km, notes="",
        logged_by="claude", dedupe_key="made up")), **said)


def lift(diary, n, *sets, **said):
    """A workout. A set: (lift, kg, reps) or (lift, kg, reps, {its details})."""
    session = diary.lift(ago(n), *(one[:3] for one in sets))
    for row, one in zip(session.sets, sets):
        kept(row, **(one[3] if len(one) > 3 else {}))
    return kept(session, **said)


def climb(diary, n, grade, attempts=1, done=True, scale="V", **said):
    return kept(diary.climb(ago(n), grade, scale, attempts, done), **said)


def say(uid, day, about, state):
    """What the person said of a day, in place of what they said of it before."""
    kind = shape_store.DayFact
    with db.session_scope() as s:
        s.execute(delete(kind).where(kind.user_id == uid, kind.on_date == day, kind.name == about))
        s.add(kind(user_id=uid, shape="day", name=about, on_date=day, word=state, notes="", logged_by="claude",
                   dedupe_key="made up", zone="UTC", revision=1, created_at=db.utcnow(), updated_at=db.utcnow()))


def rest(uid, *ns, word="rest"):
    for n in ns:
        say(uid, ago(n), "training", word)


# ================================================================ asked for in words

WORDS = {
    "training load": LOAD, "my weekly training load": LOAD, "training load by week": LOAD, "effort x minutes": LOAD,
    "how hard have I been training": LOAD, "climbs by grade": GRADE, "my hardest climbs": GRADE, "tries per send": GRADE,
    "climbs I tried and never did": NEVER, "my projects": NEVER, "climbs tried but not sent": NEVER,
    "running by gear": "activity:run~gear", "running by shoes": "activity:run~gear", "km in the blue shoes": "cardio~gear",
    "miles on my road bike": "cardio~gear", "how often on the river route": "cardio~route", "cardio by route": "cardio~route",
    "matches against Sam: won, lost": "cardio~match", "how often did I beat Sam": "cardio~match", "matches won": "cardio~result",
    "climbs by style": "climbs~style", "climbs by name": "climbs~climb", "bench by technique": "lift:bench-press~technique",
    "workouts by gear": "workouts~gear", "my setups": "sets~setup",
    "km by shoe": "cardio~gear", "kilometres by shoe": "cardio~gear", "distance by route": "cardio~route",
    "running km by shoe": "activity:run~gear", "which shoes have the most miles": "cardio~gear",
    "shoes with the most km": "cardio~gear", "which shoes do I use the most": "cardio~gear", "my most used shoes": "cardio~gear",
    "which shoes have I run the furthest in": "activity:run~gear", "how far have I run in each pair of shoes": "activity:run~gear",
    "which bike have I ridden the furthest": "activity:cycle~gear", "which route have I run the most": "activity:run~route",
    "which technique do I use the most": "sets~technique", "which style do I climb the most": "climbs~style",
    "first time I benched 100 kg": "lift:bench-press~first-last:from-100kg",
    "when was the last time I ran 10 km": "activity:run~first-last:from-10km", "last time I ran 10k": "activity:run~first-last:from-10km",
    "first time running over 2 hours": "activity:run~first-last:over-2h", "last time steps at 10,000 steps": "steps~first-last:from-10000steps",
    "when did I last bench": "lift:bench-press~first-last", "days since bench": "lift:bench-press~first-last",
    "how long since I ran": "activity:run~first-last", "when was my last workout": "workouts~first-last",
    "first time bench at 12 reps": "lift:bench-press~first-last:from-12reps",
    "days since each lift": LIFTS, "which lifts have I not done in a while": LIFTS, "neglected lifts": LIFTS,
    "what have I not trained lately": LIFTS, "days since every muscle": MUSCLES, "which muscles have I not trained": MUSCLES,
    "weeks kept up running": RUNS_KEPT, "have I kept up running": RUNS_KEPT, "how consistent am I with bench": BENCH_KEPT,
    "am I keeping up with my running": RUNS_KEPT, "consistency": "workouts~weeks-kept"}


@pytest.mark.parametrize("text, link", WORDS.items())
def test_each_is_asked_for_in_plain_words_and_its_link_reads_back(text, link):
    assert asked(text) == ([link], [])
    want = pieces._want(link)
    assert pieces.link_name(want) == link and pieces.grouping(want.name, want.by) in reads_labels.READERS
    assert pieces.answer(want.name, want.by).words.replace("{}", "") in pieces._said(want)


def test_a_weight_with_no_unit_is_in_the_persons_own():
    assert asked("first time I benched 100")[0] == ["lift:bench-press~first-last:from-100kg"]
    assert asked("first time bench 225", pounds=True)[0] == ["lift:bench-press~first-last:from-102.06kg"]
    assert asked("first time bench 225 lb")[0] == ["lift:bench-press~first-last:from-102.06kg"]


@pytest.mark.parametrize("link", [
    "food~gear", "climbs~gear", "cardio~style", "workouts~route", "volume~technique", "cardio~load", "cardio~grade",
    "workouts~never-done", "cardio~days-since", "food~weeks-kept", "cardio~gear:", "cardio~gear:812", "cardio~gear:climb-3",
    "cardio~gear:cardio-0", "sets~technique:set-3", "cardio~gear:blue-shoes", "lift:bench-press~first-last:from-100",
    "lift:bench-press~first-last:from-10km", "workouts~first-last:from-3kg", "goal:12~first-last", "cardio~reps-left",
    "climbs~grade:day-after"])
def test_a_link_that_is_no_answer_is_not_read(link):
    assert pieces._want(link) is None


@pytest.mark.parametrize("text", ["results", "load", "settings", "last week", "climb", "weeks"])
def test_a_word_that_could_be_of_anything_is_left_as_it_was(text):
    names, _ = asked(text)
    assert not any(pieces._want(name).by for name in names)


def test_one_more_kind_of_label_is_asked_for_by_its_row_alone(monkeypatch):
    row = shapes.Detail("weather", ("cardio_entry",), shapes.LABEL, "Weather", "what it was like out", "no weather said")
    monkeypatch.setattr(pieces, "ANSWERS", (*pieces.ANSWERS, pieces._by_label(row)))
    assert asked("running by weather") == (["activity:run~weather"], [])
    assert {row.name for row in shapes.DETAILS if row.kept == shapes.LABEL} == {
        link.partition("~")[2] for link in {*WORDS.values(), *SAID.values()}
        if pieces.grouping(pieces._want(link).name, pieces._want(link).by) == "by-label"}


# ================================================================ training a week

def weeks_of(diary, efforts, start=3, minutes=60):
    """Two runs a week, the latest whole week last: ago(4) is Sunday the 13th. efforts: one a week for both runs."""
    for back, effort in enumerate(reversed(efforts)):
        for n in (start + 7 * back + 2, start + 7 * back + 5):
            run(diary, n, 5, minutes, **({} if effort is None else {"effort": effort}))


def test_training_a_week_is_effort_times_minutes_of_workouts_and_cardio_added_up(diary):
    weeks_of(diary, [5, 5, 6, 7])  # 600, 600, 720, 840
    lift(diary, 6, ("Bench Press", 80, 5), effort=8, minutes=50)  # and 400 in the latest: 1,240
    run(diary, 1, 5, 30, effort=4)  # this week: 120
    text = says(diary.save().uid, LOAD, over="5w")
    assert text[:3] == [
        "Training a week, effort x minutes: 790 on average over 4 weeks, from 600 to 1,240, 9 Nov to 13 Dec.",
        "Both were said for 10 of 10, counting workouts and cardio entries.",
        "The latest whole week it is known for, 7 to 13 Dec, had 1,240."]
    assert "14 to 17 Dec is not a whole week yet: 120 so far." in text and "Not known: 9 to 15 Nov." in text


def test_3_weeks_are_one_short_and_the_weeks_that_lack_it_are_named(diary):
    weeks_of(diary, [5, None, 6, 7])
    assert says(diary.save().uid, LOAD, over="4w") == [
        "Training a week, effort x minutes: no figure yet. It takes 4 whole weeks with an effort and a length for 3 of 4 workouts "
        "and cardio entries, and there are 3.",
        "Both were said for 6 of 8, counting workouts and cardio entries.", "Not known: 23 to 29 Nov."]


def test_a_week_with_under_3_of_4_said_is_not_known_and_one_with_3_of_4_is(diary):
    weeks_of(diary, [5, 5, 5, 5])
    for n in (7, 9):
        run(diary, n)  # the latest week: 2 of 4
    run(diary, 14, effort=5, minutes=60)
    run(diary, 16)  # the week before: 3 of 4
    text = says(diary.save().uid, LOAD, over="4w")
    assert "there are 3." in text[0] and text[1].startswith("Both were said for 9 of 12") and text[2] == "Not known: 7 to 13 Dec."


def test_a_week_of_rest_that_was_said_is_a_0_and_one_nobody_spoke_for_is_a_hole(diary):
    weeks_of(diary, [6, 6, 6, None, 6])
    diary.rows = [row for row in diary.rows if row.details]
    uid = diary.save().uid
    [read] = _reads(uid, LOAD, "6w")
    marks = read.series[0][1]
    assert [(on.isoformat(), number) for on, number, _ in marks if number is None] == [("2026-11-30", None)]
    rest(uid, *range(11, 18))  # Monday 30 Nov to Sunday 6 Dec
    [read] = _reads(uid, LOAD, "6w")
    assert [number for _, number, _ in read.series[0][1]] == [720, 720, 720, 0, 720]
    assert "576 on average over 5 weeks, from 0 to 720" in read.says[0]


def test_a_workout_with_no_details_counts_as_one_that_lacks_it_and_climbs_are_left_out_and_said(diary):
    weeks_of(diary, [5, 5, 5, 5])
    climb(diary, 5, "V3")
    uid = diary.save().uid
    for n in (4, 6):
        say(uid, ago(n), "training", "trained")
    text = says(uid, LOAD, over="4w")
    assert "there are 3." in text[0]
    assert text[1:3] == ["Both were said for 8 of 10, counting workouts and cardio entries.",
                         "2 of the workouts were said with no details."]
    assert text[-1] == "Climbs on 1 day are not in it, since they have no effort."


def test_nothing_is_said_of_an_injury_or_of_this_week_against_the_last(diary):
    weeks_of(diary, [3, 4, 5, 6, 9, 10])
    text = " ".join(says(diary.save().uid, LOAD)).lower()
    assert not any(word in text for word in ("injur", "risk", "ratio", "acute", "should", "too much", "because"))


# ================================================================ climbs

def test_climbs_by_grade_hardest_first_with_a_share_from_10(diary):
    for n in range(10):  # 8 done of 10, 5 at the first try, 10 + 5 = 15 tries
        climb(diary, n + 1, "v3" if n % 2 else "V3", 1 if n < 5 else 2, n < 8, "V" if n % 3 else "V-scale")
    climb(diary, 2, "V10", 4, False)
    for n in range(9):
        climb(diary, 3, "V5", 2, n < 3)
    climb(diary, 3, "Red", 1)
    text = says(diary.save().uid, GRADE)
    assert text[0] == "Climbs by grade: 12 done of 21 climbed, 6 at the first try, 25 Sep to 17 Dec."
    assert "In no order Spotter knows, so last: Red." in text and "A grade gets a share from 10 climbs." in text
    assert text[-1] == (
        "V10: 0 of 1 done, 4 tries. V5: 3 of 9 done, 0 at the first try, 6 tries for each done, 18 in all. V3: 8 of 10 done, 80%, "
        "5 at the first try, 50%, 1.9 tries for each done, 15 in all. Red: 1 of 1 done, 1 at the first try, 1 try for each done, 1 in "
        "all.")


def test_two_scales_are_never_in_one_order_and_say_which_they_are(diary):
    for scale, grade in (("V", "V2"), ("Font", "6A"), ("V scale", "V4"), ("House", "blue")):
        climb(diary, 3, grade, scale=scale)
    [read] = _reads(diary.save().uid, GRADE)
    assert [row["said"] for row in read.groups] == ["6A (Font)", "V4 (V)", "V2 (V)", "blue (House)"]
    assert "The hardest grade is first in each scale." in read.rest


def test_climbs_with_a_name_and_none_done(diary):
    climb(diary, 40, "V5", 3, False, climb=["The Wave"])
    climb(diary, 10, "V5", 5, False, climb=["the wave"])
    climb(diary, 30, "V4", 2, False, climb=["Slab One"])
    climb(diary, 9, "V4", 1, True, climb=["slab-one"])
    climb(diary, 8, "V7", 1, False)
    uid = diary.save().uid
    assert says(uid, NEVER) == ["Climbs tried and never done: 1 climb with a name, the latest first.",
                                "A name was said for 4 of 5 climbs.", "the wave: 8 tries in 2 entries, 7 Nov to 7 Dec."]
    assert "Slab One: 2 tries in 1 entry, 17 Nov" in says(uid, NEVER, on=(ago(60), ago(20)))[-1]  # as it stood then


def test_with_no_name_said_there_is_no_climb_to_name(diary):
    climb(diary, 8, "V7", 1, False)
    assert says(diary.save().uid, NEVER) == ["Climbs tried and never done: none with a name.", "A name was said for 0 of 1 climb."]


# ================================================================ by the words said

def shoes(diary):
    run(diary, 30, 5, 30, gear=["Blue Pegasus"])
    run(diary, 20, 7.5, 45, gear=["blue-pegasus", "new laces"])
    run(diary, 10, 10, 60)
    run(diary, 5, None, 20, gear=["blue pegasus"])
    run(diary, 4, 3, 20, "Outdoor Walk", gear=["Boots"])
    return diary.save().uid


def test_km_and_minutes_by_the_shoes_with_those_of_none_in_a_row_of_their_own(diary):
    uid = shoes(diary)
    assert says(uid, "activity:run~gear") == [
        "Running by gear, said for 3 of 4 entries, 17 Nov to 17 Dec.",
        "blue pegasus: 12.5 km, 95 min, 3 entries, 1 of them with no distance, 17 Nov to 12 Dec. new laces: 7.5 km, 45 min, "
        "1 entry, 27 Nov. No gear said: 10 km, 60 min, 1 entry, 7 Dec."]
    assert "Boots: 3 km" in says(uid, "cardio~gear")[-1]
    assert says(uid, "activity:run~gear", over="1w")[-1] == "blue pegasus: 20 min, 1 entry, 12 Dec."


def test_the_words_of_one_entry_are_asked_for_by_its_id_and_never_by_the_word(diary):
    uid = shoes(diary)
    [side] = _named(uid, "gear:BLUE pegasus")
    out = answer(uid, f"activity:run~{side}")
    assert out["results"][0]["says"][-1].startswith("blue pegasus: 12.5 km") and ";" not in out["results"][0]["says"][-1]
    assert "egasus" not in out["links"]["view"] and re.search(r"gear:cardio-\d+$", out["links"]["view"])
    assert says(uid, f"activity:run~{side}", on=(ago(12), ago(8))) == [
        "Running by gear: none said yet, for 1 entry, 5 to 9 Dec."]
    assert says(uid, f"cardio~{_named(uid, 'gear:boots')[0]}", on=(ago(30), ago(8)))[-1] == "None of them has that gear."
    assert _named(uid, "gear:pegasus") == _named(uid, "gear:") == _named(uid, "colour:blue") == _named(uid, "effort:7") == []


def test_a_word_with_nothing_that_names_its_label_is_asked_for_when_the_record_has_it(diary):
    """Blue pegasus with no "shoes" after it, of what was done in them. A word nobody said is left as it was."""
    uid = shoes(diary)
    run(diary, 2, 4, 25, route=["River loop"])
    diary.save()

    def links(text):
        ask, missed = page_reads.asked(uid, [text])
        return [re.sub(r"[0-9]+$", "N", pieces.link_name(want)) for want in ask.wants], bool(missed)
    assert links("how many km are on my blue pegasus") == (["cardio~gear:cardio-N"], False)
    assert links("how far have I run in the blue pegasus") == (["activity:run~gear:cardio-N"], False)
    assert links("how far did I walk in the boots") == (["activity:walk~gear:cardio-N"], False)
    assert links("minutes at river loop") == (["cardio~route:cardio-N"], False)
    for text in ("how far have I run in the rain", "how many km are on my red pegasus", "miles on treadmill"):
        assert links(text) == ([], True)


def test_another_persons_entry_is_not_in_the_record(diary, make_user):
    theirs = Diary(make_user(time_zone="UTC").id)
    [side] = _named(shoes(theirs), "gear:blue pegasus")
    run(diary, 3, gear=["Mine"])
    uid = diary.save().uid
    assert says(uid, f"cardio~{side}") == ["This is not in the record."] and _named(uid, "gear:blue pegasus") == []


def test_past_30_words_the_others_are_counted_and_the_row_of_none_stays(diary):
    for n in range(40):
        run(diary, n + 1, n + 1, 30, gear=[f"shoe {n}"])
    run(diary, 2, 5)
    [read] = _reads(diary.save().uid, "activity:run~gear")
    assert len(read.groups) == 31 and read.groups[0]["said"] == "shoe 39" and read.groups[-1]["said"] == "No gear said"
    assert "10 more words not listed." in read.rest


def test_matches_by_who_they_were_against_with_won_and_lost(diary):
    for n, who, how in ((40, "Sam", "won"), (30, "sam", "won"), (20, "Sam", "lost"), (15, "Sam", None), (12, None, "drew"),
                        (10, "Kim", "lost")):
        run(diary, n, None, 60, "Rowing Machine", **({"match": [who]} if who else {}), **({"result": [how]} if how else {}))
    run(diary, 3)  # a run is no match
    uid = diary.save().uid
    assert says(uid, "cardio~match") == [
        "Cardio by match, said for 5 of 6 matches, 7 Nov to 17 Dec.",
        "Sam: 4 matches, 2 won, 1 lost, 1 with no result said, 7 Nov to 2 Dec. Kim: 1 match, 1 lost, 7 Dec. "
        "No match said: 1 match, 1 drew, 5 Dec."]
    assert "won: 2 matches, 7 to 17 Nov" in says(uid, "cardio~result")[-1] and "No result said: 1 match" in says(uid, "cardio~result")[-1]


def test_sets_count_by_their_share_and_climbs_say_how_many_were_done(diary):
    paused = {"technique": ["paused"]}
    lift(diary, 9, ("Bench Press", 40, 5, {"warm_up": True, **paused}), ("Bench Press", 80, 5, paused),
         ("Bench Press", 60, 5, {"side": "left", **paused}), ("Bench Press", 80, 5), ("Back Squat", 100, 5, paused))
    climb(diary, 8, "V3", style=["slab"])
    climb(diary, 7, "V3", 2, False, style=["Slabs"])
    uid = diary.save().uid
    assert says(uid, "lift:bench-press~technique") == [
        "Bench Press by technique, said for 1.5 of 2.5 sets, 8 to 17 Dec.", "1 warm-up left out.",
        "paused: 1.5 sets, 8 Dec. No technique said: 1 set, 8 Dec."]
    assert says(uid, "climbs~style")[-1] == "Slabs: 2 climbs, 1 done, 9 to 10 Dec."


def test_none_said_yet_says_of_how_many(diary):
    run(diary, 3)
    uid = diary.save().uid
    assert says(uid, "activity:run~gear") == ["Running by gear: none said yet, for 1 entry, 14 to 17 Dec."]
    assert says(uid, "cardio~match")[0].startswith("Cardio by match: none said")


# ================================================================ the first and the last time

def test_the_first_and_the_last_time_at_a_weight(diary):
    lift(diary, 400, ("Bench Press", 97.5, 5))
    lift(diary, 300, ("Bench Press", 100, 1), ("Bench Press", 90, 5))
    lift(diary, 60, ("Bench Press", 102.5, 2))
    lift(diary, 10, ("Bench Press", 95, 5))
    uid = diary.save().uid
    rest(uid, *(n for n in range(1, 60) if n not in (10, 20, 21, 30)))
    assert says(uid, "lift:bench-press~first-last:from-100kg") == [
        "Bench Press at 100 kg or more: the first time on 20 Feb, 1 \u00d7 1 at 100 kg, the last on 18 Oct, 1 \u00d7 2 at 102.5 kg, "
        "60 days ago. It was on 2 days in all.",
        "Nobody said what was done on 3 days of the 60 since.", "Nobody spoke for 17 Nov and 26 to 27 Nov."]
    assert says(uid, "lift:bench-press~first-last:from-140kg")[-1] == "The most is 1 \u00d7 2 at 102.5 kg on 18 Oct."
    assert says(uid, "lift:bench-press~first-last:under-96kg")[0].startswith("Bench Press under 96 kg: the first time on 20 Feb")
    assert says(uid, "lift:bench-press~first-last", on=(ago(500), ago(100)))[0] == (
        "Bench Press: the first time on 12 Nov 2025, the last on 20 Feb, 200 days before 8 Sep. It was on 2 days in all.")


def test_a_weight_said_in_lb_is_met_by_an_entry_that_reads_the_same(diary):
    lift(diary, 5, ("Bench Press", 102.05, 5))
    with db.session_scope() as s:
        s.get(User, diary.uid).weight_unit = "lb"
    text = says(diary.save().uid, "lift:bench-press~first-last:from-102.06kg")[0]
    assert text == "Bench Press at 225 lb or more: on one day, 12 Dec, 1 \u00d7 5 at 225 lb, 5 days ago."


def test_a_distance_a_time_and_a_figure_of_the_day(diary):
    run(diary, 90, 10.2, 60)
    run(diary, 20, 21.1, 130)
    run(diary, 5, 5, 30)
    diary.eat(ago(9), 3200)
    diary.eat(DAY, 3100)
    uid = diary.save().uid
    assert "the first time on 18 Sep, 10.2 km in 60 min, the last on 27 Nov, 21.1 km in 130 min" in says(
        uid, "activity:run~first-last:from-10km")[0]
    assert says(uid, "activity:run~first-last:over-2h")[0] == (
        "Running over 120 min: on one day, 27 Nov, 21.1 km in 130 min, 20 days ago.")
    assert "the last on 17 Dec, 3,100 kcal so far, today" in says(uid, "food~first-last:from-3000kcal")[0]  # over it is over it


def test_a_day_of_food_that_may_not_be_whole_is_never_under_a_limit(diary):
    diary.eat(ago(9), 900)
    uid = diary.save().uid
    say(uid, ago(9), "food", "part")
    assert "none in all there is" in says(uid, "food~first-last:under-1500kcal")[0]


# ================================================================ days since, weeks kept up

def test_the_days_since_each_lift_and_muscle_longest_first_with_the_days_nobody_spoke_for(diary):
    for n in (50, 45, 40):
        lift(diary, n, ("Deadlift", 120, 5))
    for n in (30, 20, 10):
        lift(diary, n, ("Bench Press", 80, 5))
    lift(diary, 30, ("Back Squat", 100, 5))
    lift(diary, 20, ("Back Squat", 100, 5))
    uid = diary.save().uid
    rest(uid, *(n for n in range(1, 40) if n not in (30, 20, 10, 25, 8, 7)))
    assert _reads(uid, LIFTS)[0].rest[:2] == (
        "1 lift done on fewer than 3 days is not listed.",
        "Not known is a day nobody spoke for, on which it may have been done: 22 Nov and 9 to 10 Dec.")
    text = says(uid, LIFTS)
    assert "Deadlift: 40 days, last on 7 Nov, 3 of them not known. Bench Press: 10 days, last on 7 Dec, 2 of them not known." in text
    [muscles] = [x for x in text if "Chest: 10 days" in x]
    assert "Lower back: 20 days" in muscles  # the squat of the 27th worked it too
    assert muscles in says(uid, MUSCLES)
    [read] = _reads(uid, MUSCLES)
    assert "Lower back" in [row["said"] for row in read.groups] and pieces._picture(read) == "bars"  # days, not sets: no body


def test_a_lift_done_twice_is_one_short(diary):
    for n in (9, 5):
        lift(diary, n, ("Bench Press", 80, 5))
    assert says(diary.save().uid, LIFTS)[:2] == [
        "Days since each lift: none was done on 3 days yet.", "1 lift done on fewer than 3 days is not listed."]


def test_the_weeks_kept_up_of_the_last_12_and_the_first_12(diary):
    """20 whole weeks of runs, the 3rd, 14th and 17th without one. In the 14th rest was said of every day, in the 17th of 5."""
    monday = ago(3)
    for week in range(20):
        if week not in (2, 13, 16):
            diary.cardio(monday - timedelta(weeks=20 - week) + timedelta(days=2), "Outdoor Run", 30, 5)
    uid = diary.save().uid
    for week, some in ((13, range(7)), (16, (0, 1, 2, 5, 6))):
        for n in some:
            say(uid, monday - timedelta(weeks=20 - week) + timedelta(days=n), "training", "rest")
    assert says(uid, RUNS_KEPT) == [
        "Running, weeks kept up: 10 of the last 12 weeks, 21 Sep to 13 Dec, and 11 of the first 12 weeks, 27 Jul to 18 Oct.",
        "Of the last 12, 1 without it and 1 not known.", "Of the first 12, none without it and 1 not known.",
        "Weeks with running, Monday to Sunday: 17 in a row since Mon 27 Jul, 10 of the last 12.",
        "Of the last 12, nobody spoke for 2 days of the week not known: 19 to 20 Nov.",
        "Of the first 12, nobody spoke for 7 days of the week not known: 10 to 16 Aug."]


def test_11_weeks_are_one_short_of_a_first_and_a_last_12(diary):
    for week in range(1, 12):
        run(diary, 3 + 7 * week - 2)
    uid = diary.save().uid
    assert says(uid, RUNS_KEPT) == [
        "Running, weeks kept up: 11 of the last 11 weeks, 28 Sep to 13 Dec.",
        "That is all there is: the first 12 weeks are set beside the last from 12 weeks on.",
        "Weeks with running, Monday to Sunday: 11 in a row since Mon 28 Sep, 11 of 11 weeks since the first."]
    run(diary, 3 + 7 * 12 - 2)
    diary.save()
    assert says(uid, RUNS_KEPT) == [  # the same 12, once
        "Running, weeks kept up: 12 of the last 12 weeks, 21 Sep to 13 Dec.",
        "Weeks with running, Monday to Sunday: 12 in a row since Mon 21 Sep, 12 of the last 12."]


def test_a_week_of_other_training_is_a_week_without_and_its_silent_days_are_named(diary):
    """By the one rule of a figure a week (figures-phase-1, 1e). With nothing logged it takes a word for each day."""
    for n in (10, 17, 31):  # weeks of 7 Dec, 30 Nov and 16 Nov
        run(diary, n)
    lift(diary, 23, ("Bench Press", 80, 5))  # 24 Nov
    uid = diary.save().uid
    assert says(uid, RUNS_KEPT) == [
        "Running, weeks kept up: 3 of the last 4 weeks, 16 Nov to 13 Dec.",
        "That is all there is: the first 12 weeks are set beside the last from 12 weeks on.",
        "Weeks with running, Monday to Sunday: 3 in a row since Mon 16 Nov, 3 of 4 weeks since the first.",
        "Of the last 4, nobody spoke for 6 days of the week without it: 23 Nov and 25 to 29 Nov."]
    rest(uid, 24, 22, 21, 20, 19)
    say(uid, ago(18), "training", "trained")  # with nothing said of what: it may have been a run
    assert says(uid, RUNS_KEPT)[1] == "Of the last 4, none without it and 1 not known."
    assert "nobody spoke for 1 day of the week not known: 29 Nov." in says(uid, RUNS_KEPT)[4]
    say(uid, ago(18), "training", "rest")
    assert len(says(uid, RUNS_KEPT)) == 3  # now each day of it is known


# ================================================================ what is true of them all

def _reads(uid, link, over=None) -> list[pieces.Read]:
    ask = pieces.read_link(f"show={link}" + (f"&over={over}" if over else ""), DAY)
    with db.new_session() as s:
        user = s.get(User, uid)
        m = page_reads._Moment(s, user, ask, DAY)
        return reads_labels.READERS[pieces.grouping(ask.wants[0].name, ask.wants[0].by)](m, ask.wants[0])


def _named(uid, text) -> list[str]:
    with db.new_session() as s:
        return reads_labels.named(s, uid, text, DAY)


def fill(diary, days_=84, *, skip=lambda n: False, forget=0.0, told=True, said=.5, part=False, seed="k8b"):
    """A life with some of everything. Half of the sets, workouts, runs and climbs have details. part: of a weekend's food only
    some is logged, and the person says so."""
    r = random.Random(seed)
    for n in range(days_ - 1, -1, -1):
        plan, half, forgot = r.random(), r.random() < said, r.random() < forget
        if skip(n):
            continue
        if plan > .8:
            if told:
                rest(diary.uid, n)
            continue
        if forgot:
            continue
        if plan < .35:
            lift(diary, n, ("Bench Press", 80 + (days_ - n) * 30 / days_, 5, {"warm_up": True} if half else {}),
                 ("Bench Press", 90, 5, {"technique": ["paused"], "setup": ["pin 4"]} if half else {}), ("Back Squat", 100, 5),
                 **({"effort": 7, "minutes": 50, "gear": ["belt"]} if half else {}))
        elif plan < .6:
            run(diary, n, 5 + r.randint(0, 6), 40, **({"effort": 5, "gear": ["Blue shoes"], "route": ["river loop"],
                                                       "match": ["Sam"], "result": ["won"]} if half else {}))
        elif plan < .7:
            climb(diary, n, f"V{r.randint(2, 6)}", r.randint(1, 4), r.random() < .6)
            climb(diary, n, "V7", 2, False, **({"climb": ["The Wave"], "style": ["slab"]} if half else {}))
        some = part and ago(n).weekday() >= 5
        diary.eat(ago(n), (2500 + r.randint(0, 900)) / (2 if some else 1))
        if some:
            say(diary.uid, ago(n), "food", "part")
    return diary.save().uid


PEOPLE = {
    "logs everything": {}, "forgets a third of workouts": {"forget": 1 / 3, "skip": lambda n: n < 4}, "never says what kind of day": {"told": False},
    "half-logs weekends": {"part": True}, "stops for 2 weeks": {"skip": lambda n: 28 <= n < 42},
    "stops for 5 months and returns": {"days_": 330, "skip": lambda n: 30 <= n < 180}, "has 1 entry": {"days_": 0},
    "uses lb": {}, "crosses time zones": {}, "imported everything": {"days_": 400, "told": False}, "logs nothing": {"days_": 0}}


@pytest.mark.parametrize("who", PEOPLE)
def test_each_of_the_people_is_answered_in_plain_words_with_its_counts(diary, who):
    if who == "uses lb":
        with db.session_scope() as s:
            s.get(User, diary.uid).weight_unit, s.get(User, diary.uid).distance_unit = "lb", "mi"
    if who == "has 1 entry":
        lift(diary, 0, ("Bench Press", 60, 5))
    uid = fill(diary, **PEOPLE[who])
    if who == "crosses time zones":
        with db.session_scope() as s:
            s.get(User, uid).time_zone = "Pacific/Kiritimati"
    for link in EVERY:
        text = says(uid, link)
        whole = " ".join(text)
        assert text and "\u2014" not in whole and not re.search(r"\b(?:None(?! of it)|nan|because|should|\d+\.\d{3,})\b|  | ,|\(\)", whole), text
        if who == "uses lb":
            assert not re.search(r"\d (?:kg|km)\b", whole), text
        if who == "logs nothing":
            assert len(text) <= 2 and "yet" in whole, (link, text)
        if link == LOAD and who not in ("logs nothing",):
            assert re.search(r"Both were said for [\d,]+ of [\d,]+", whole), text
        if "~gear" in link and who not in ("logs nothing", "has 1 entry"):
            assert re.search(r"said for [\d,]+ of [\d,]+ (?:entries|workouts)", whole), text
    if who == "forgets a third of workouts":
        assert "not known" in " ".join(says(uid, LIFTS)) and re.search(r"nobody spoke for \d+ days? of the weeks? (?:not known|without it)", " ".join(says(uid, BENCH_KEPT)))


def test_every_answer_is_drawn_with_the_figures_its_words_have(diary):
    uid = fill(diary, said=1)
    for link in EVERY:
        for read in _reads(uid, link):
            assert read.said and all(row["said"] and row["text"].startswith(row["said"]) or link.endswith("weeks-kept")
                                     for row in read.groups or ()), link
            drawn = str(charts.bars_svg(read.groups, read.said, read.small)) if read.groups else ""
            assert drawn.count("<li>") == len(read.groups or ())
        _, _, drawings = page_reads.read(uid, pieces.read_link(f"show={link}", DAY), page=True)
        assert drawings is not None and all(drawing.state == "ready" for drawing in drawings), link
    assert _reads(uid, LOAD)[0].series and _reads(uid, LOAD)[0].small


def test_each_opens_as_a_page_with_a_word_shown_as_it_was_written_and_never_run(site):
    client, _, uid, _ = site
    diary = Diary(uid)
    fill(diary, said=1)
    run(diary, 2, gear=["<b>Red</b>"])
    diary.save()
    for link in EVERY:
        page = page_of(client, f"/view?show={link}")
        assert pieces.FAILED not in page and "<b>Red</b>" not in page, link
    page = page_of(client, "/view?show=activity:run~gear")
    assert "&lt;b&gt;Red&lt;/b&gt;" in page and "Blue shoes" in page and "bar-rows" in page
    assert "strip" in page_of(client, f"/view?show={LOAD}")


def test_an_entry_dated_after_the_persons_day_is_todays(diary):
    """Logged on the 18th in Kiritimati by a person whose day is the 17th now."""
    run(diary, -1, 10, 60, gear=["Blue"])
    lift(diary, -1, ("Bench Press", 100, 5))
    uid = diary.save().uid
    for link in ("activity:run~first-last:from-10km", "lift:bench-press~first-last", "activity:run~gear"):
        assert "17 Dec" in " ".join(says(uid, link)) and "18 Dec" not in " ".join(says(uid, link))


def test_a_period_that_ended_is_read_as_it_stood(diary):
    for n in (100, 80, 60, 5):
        lift(diary, n, ("Bench Press", 80, 5), gear=["belt" if n > 50 else "new belt"])
        run(diary, n, 5, 30, gear=["Old" if n > 50 else "New"])
    uid = diary.save().uid
    then = (ago(120), ago(50))
    assert "Days since each lift, as of 28 Oct" in says(uid, LIFTS, on=then)[0]
    assert "Bench Press: 10 days, last on 18 Oct" in " ".join(says(uid, LIFTS, on=then))
    assert "New" not in " ".join(says(uid, "activity:run~gear", on=then))
    assert "18 Oct" in says(uid, "activity:run~first-last", on=then)[0]


def test_a_deleted_entry_is_in_none_of_them(diary):
    for n in (12, 8, 4):
        run(diary, n, gear=["Blue"])
        climb(diary, n, "V3", climb=["Wave"])
        lift(diary, n, ("Bench Press", 80, 5))
    for row in diary.rows:
        row.deleted_at = db.utcnow()
    uid = diary.save().uid
    assert all("yet" in " ".join(says(uid, link)) for link in EVERY) and _named(uid, "gear:Blue") == []


def test_a_person_of_10_years_is_answered_in_under_1_second(diary):
    uid = fill(diary, 3650, told=False)
    rest(uid, 1)
    took = Counter()
    for link in EVERY:
        began = time.perf_counter()
        out = answer(uid, link, over="all")
        took[link] = round(time.perf_counter() - began, 3)
        assert len(str(out)) < page_reads.MAX_BYTES
    print(took.most_common(4))
    assert max(took.values()) < 1, took.most_common(4)


def test_silence_is_told_by_the_days_as_services_days_has_them(diary):
    lift(diary, 6, ("Bench Press", 80, 5))
    uid = diary.save().uid
    rest(uid, 5)
    say(uid, ago(4), "training", "trained")
    with db.new_session() as s:
        m = page_reads._Moment(s, s.get(User, uid), pieces.read_link(f"show={LIFTS}", DAY), DAY)
        assert reads_labels._silent(m, "activity:run", ago(6), DAY) == [ago(4), ago(3), ago(2), ago(1)]  # nor today, not over
        assert reads_labels._silent(m, "workouts", ago(6), DAY) == [ago(3), ago(2), ago(1)]
        assert days.unsure(m.trained) == {ago(4)}


# ================================================================ once the finder and the figure a day are joined

def test_a_word_is_asked_for_and_the_answer_is_of_it_alone(diary):
    uid = shoes(diary)
    ask, missed = page_reads.asked(uid, ["km in the blue pegasus shoes", "how often did I beat Sam"])
    assert not missed and re.fullmatch(r"cardio~gear:cardio-\d+", pieces.link_name(ask.wants[0]))
    assert pieces.link_name(ask.wants[1]) == "cardio~match"  # nobody of that name, so all there are
    [first, _] = page_reads.answer(uid, ask)["results"]
    assert first["says"][-1].startswith("blue pegasus: 12.5 km") and "Boots" not in first["says"][-1]


def test_effort_minutes_go_by_day_and_a_day_that_lacks_one_has_none(diary):
    for n in range(1, 31):
        run(diary, n, 5, 60, **({"effort": 6 if n % 2 else 4} if n != 7 else {}))
        diary.measure(ago(n), "sleep_hours", 8 if n % 2 else 6)
    run(diary, 9)  # beside one with both
    uid = diary.save().uid
    ask, missed = page_reads.asked(uid, ["effort minutes by sleep"])
    assert not missed
    text = " ".join(page_reads.answer(uid, ask)["results"][0]["says"])
    assert "360 effort minutes" in text and "240 effort minutes" in text and "on 13" in text, text
