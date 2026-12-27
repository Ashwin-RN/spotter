"""The one list (app/pieces.py), the reader of an ask, the link's reader and writer, and the rule that joins pieces. All of
it is pure, so no test here writes a row.

Person stands in for what the reads know of one account: the lifts it logged, its own exercises and its goals. Its find
goes through rules.find_exercise, as get_progress does."""

import ast
import dataclasses
import itertools
import random
import re
from datetime import date, timedelta

import pytest

from app import exercises, links, pieces, rules
from app.config import ROOT
from app.mcp_schemas import LogDay
from app.pieces import Ask, NoLink, Read, Want

TODAY = date(2026, 12, 22)  # a Tuesday
SHARED = [m.name for m in exercises.MOVEMENTS]
SITE = "https://spotter.example.app"
OLD_LINKS = [line.split("\t") for line in
             (ROOT / "tests" / "fixtures" / "old_links.txt").read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]


class Person:
    """logged: the names logged. own: {name: (id, kind)}. goals: {id: (what it is about, as a link names it; label)}."""

    def __init__(self, logged=("Bench Press", "Back Squat"), own=None, goals=None):
        self.logged, self.own, self.goals = set(logged), own or {}, goals or {}
        self.asked = []

    def link_name(self, name):
        if name in self.own:
            number, kind = self.own[name]
            return f"{kind}:own:{number}"
        return pieces.exercise(name)

    def __call__(self, word):
        self.asked.append(word)
        if word.startswith("goal:"):
            what = word[5:]
            return [f"goal:{n}" for n, (about, label) in self.goals.items()
                    if what == about or what.casefold() == label.casefold()]
        rows = {n: rules.OwnExercise(i, n, "lift" if kind == "lift" else "cardio", None, None, False)
                for n, (i, kind) in self.own.items()}
        with rules.owning(rules.Own(user_id=1, rows=rows)):
            only, word, fits = rules.find_exercise(word, [*SHARED, *self.own])
        if only:
            return [self.link_name(only)]
        held = [n for n in fits if n in self.logged] or list(fits[:1])
        return [self.link_name(n) for n in held]


OWNER = Person(own={"Sandbag Walk": (41, "lift"), "Stroll by the River": (12, "activity"), "Waist": (43, "lift")},
               goals={7: ("lift:bench-press", "Bench 100 kg"), 8: ("weight", "75 kg"), 9: ("activity:outdoor-run", "5k run")})


def ask(*show, over=None, on=None, find=OWNER, today=TODAY):
    return pieces.named(list(show), over, on, find, today=today)


def names(*show, **more):
    """What an ask reads as, each name as the link writes it; every name must be read."""
    got, missed = ask(*show, **more)
    assert missed == [], (show, missed)
    return [pieces.link_name(w) for w in got.wants]


def missed(*show, **more):
    return ask(*show, **more)[1]


def opened(query, today=TODAY):
    return pieces.read_link(query, today)


def shown(query, today=TODAY):
    got = opened(query, today)
    return None if got is None else [pieces.link_name(w) for w in got.wants]


# ================================================================ the list

def test_every_piece_has_its_source_its_empty_sentence_and_its_place():
    assert len({p.name for p in pieces.PIECES}) == len(pieces.PIECES)
    for p in pieces.PIECES:
        assert re.fullmatch(r"[a-z]+(-[a-z]+)*", p.name), p
        assert p.about in ("person", "area", "lift", "activity", "goal", "day"), p
        assert p.along in ("time", "body", "groups", "nothing"), p
        assert p.daily in ("level", "amount", "happens", None), p
        assert len(p.source.split(" | ")) == 2 and all(p.source.split(" | ")), p
        assert p.empty.endswith(".") and p.empty[0].isupper(), p
        assert isinstance(p.edits, tuple), p
    held = {p.name for p in pieces.PIECES}
    assert {"food", "protein", "carbs", "fat", "workouts", "sets", "volume", "cardio", "activity", "climbs", "weight", "lift",
            "goal", "muscles", "area", "notes", "days-said", "sleep", "water", "steps", "resting-heart-rate", "effort-minutes",
            "hard-sets", *exercises.TAPE, "energy", "mood", "hunger", "sleep-quality", "test", "events"} == held
    # A measurement kind of Spotter's is a piece by being one: none is listed by hand.
    assert sum("measurements" in p.source.split(" | ")[0] for p in pieces.PIECES) == len(rules.MEASUREMENTS)


def test_every_key_of_a_day_in_the_log_belongs_to_a_piece():
    """get_log's day, its published keys and the three the switched stores add (log.get_log)."""
    days = " ".join(p.source.split(" | ")[0] for p in pieces.PIECES if p.source.startswith("get_log "))
    held = set(re.findall(r"[a-z_]+", days))
    assert {*LogDay.model_fields, "readings", "mean_kg", "climbs"} - {"date", "summary"} <= held


def test_no_name_is_in_two_lists():
    lists = [{p.name for p in pieces.PIECES}, set(pieces.READY), set(pieces.OLD), set(pieces.NOT_KEPT)]
    for one, other in itertools.combinations(lists, 2):
        assert not one & other
    assert all(sentence.startswith("Spotter ") and sentence.endswith(".") for sentence in pieces.NOT_KEPT.values())


def test_each_muscle_is_in_one_area_and_each_tape_in_one():
    held = [m for muscles in exercises.AREAS.values() for m in muscles]
    assert sorted(held) == sorted(exercises.MUSCLE_NAMES)
    assert list(exercises.AREAS) == ["chest", "shoulders", "back", "arms", "waist", "hips", "thighs", "calves", "neck"]
    assert set(exercises.TAPE) == {k for k, (unit, *_) in rules.MEASUREMENTS.items() if unit == "cm"}
    assert set(exercises.TAPE.values()) <= set(exercises.AREAS)
    assert exercises.WIDER == {"legs": ("hips", "thighs", "calves")}


@pytest.mark.parametrize("word, name", [
    ("weight", "weight"), ("body weight", "weight"), ("Bodyweight", "weight"), ("waist", "waist"), ("food", "food"),
    ("Calories", "food"), ("kcal", "food"), ("chest", "chest"), ("hips", "hips"), ("arm", "arm"), ("arms", "arm"),
    ("thigh", "thigh"), ("thighs", "thigh"), ("sleep", "sleep"), ("sleep_hours", "sleep"), ("water_ml", "water"),
    ("resting heart rate", "resting-heart-rate"), ("resting_hr", "resting-heart-rate"), ("steps", "steps"),
    ("goals", "goals"), ("goal", "goals"), ("weights", "workouts"), ("workout", "workouts"), ("climbing", "climbs"),
    ("notes", "notes"), ("muscles", "muscles"), ("Sets", "sets"), ("volume", "volume"), ("cardio", "cardio"),
])
def test_a_bare_name_is_the_narrow_thing(word, name):
    assert names(word) == [name]


@pytest.mark.parametrize("word, name", [
    ("body", "body"), ("measurements", "body"), ("body parts", "body"), ("day", "day"), ("today", "day"),
    ("progress", "progress"), ("trends", "trends"), ("chest area", "area:chest"), ("waist area", "area:waist"),
    ("arm area", "area:arms"), ("Arms area", "area:arms"), ("thigh area", "area:thighs"), ("legs", "area:legs"),
    ("leg area", "area:legs"), ("shoulders", "area:shoulders"), ("back", "area:back"), ("calves", "area:calves"),
    ("calf", "area:calves"), ("neck", "area:neck"), ("quads", "area:thighs"), ("abs", "area:waist"),
    ("lower back", "area:back"), ("lower_back area", "area:back"),
])
def test_a_wide_page_or_a_place_has_a_name_of_its_own(word, name):
    assert names(word) == [name]


def test_every_muscle_but_the_one_with_a_tape_is_its_area():
    for area, muscles in exercises.AREAS.items():
        for muscle in muscles:
            assert names(muscle) == (["chest"] if muscle == "chest" else [f"area:{area}"])
            assert names(f"{muscle} area") == [f"area:{area}"]


def test_no_word_of_the_list_is_also_a_lift_or_an_activity():
    """Every name, alias and plain word of the exercise list against every word this list reads. A word in both would hide
    one of the two: a clash is settled in the list, by the narrow first rule, and named here."""
    spoken = {pieces._key(t) for t in (*SHARED, *exercises.ALIASES, *exercises.WORDS)}
    assert spoken & set(pieces._words().meant) == set()


def test_every_lift_and_activity_is_read_by_its_own_name():
    for m in exercises.MOVEMENTS:
        want = f"{'lift' if m.kind == 'lift' else 'activity'}:{m.key.replace('_', '-')}"
        assert names(m.name) == [want] and names(want) == [want]


@pytest.mark.parametrize("word, name", [
    ("run", "activity:run"), ("running", "activity:run"), ("Runs", "activity:run"), ("walking", "activity:walk"),
    ("cycling", "activity:cycle"), ("bike", "activity:cycle"), ("swim", "activity:swim"),
    ("rowing", "activity:rowing-machine"), ("row", "lift:barbell-row"), ("spin", "activity:spin-class")])
def test_a_plain_word_for_an_activity(word, name):
    assert names(word) == [name]


def test_a_word_that_fits_several_lifts_is_each_of_them():
    both = Person(logged=("Bench Press", "Smith Bench Press"))
    assert names("bench", find=both) == ["lift:bench-press", "lift:smith-bench-press"]
    assert names("bench") == ["lift:bench-press"]
    assert names("bench by sleep", find=both) == ["lift:bench-press~sleep", "lift:smith-bench-press~sleep"]


def test_a_lift_of_the_persons_own_goes_by_its_id():
    assert names("Sandbag Walk") == ["lift:own:41"]
    assert names("lift:own:41") == ["lift:own:41"]
    assert names("waist") == ["waist"]  # the narrow thing, though a lift of their own has the name


@pytest.mark.parametrize("word", ["goal bench", "bench goal", "Bench press goal", "goal for bench", "goal bench 100 kg",
                                  "goal 7", "goal:7"])
def test_a_goal_by_what_it_is_about_or_by_its_label(word):
    assert names(word) == ["goal:7"]


def test_a_goal_the_person_does_not_have_is_not_every_goal():
    assert missed("goal deadlift")[0]["name"] == "goal deadlift"
    assert names("weight goal") == ["goal:8"]


# ---------------------------------------------------------------- a comparison

@pytest.mark.parametrize("text, name", [
    ("bench by sleep", "lift:bench-press~sleep"), ("food by weekday", "food~weekday"), ("food by bests", "food~bests"),
    ("water by workouts", "water~workouts"), ("food by food", "food~food"), ("volume by muscle", "volume~muscle"),
    ("food by meal", "food~meal"), ("food by meals", "food~meal"), ("sets by exercise", "sets~exercise"),
    ("cardio by activity", "cardio~activity"), ("bench by food", "lift:bench-press~food"),
    ("sleep by calories", "sleep~calories"), ("bench by calories", "lift:bench-press~calories"),
    ("sleep by running", "sleep~activity:run"), ("water by weekend", "water~weekend"), ("food by Sundays", "food~sunday"),
    ("steps by climbing", "steps~climbs"), ("weight by day of the week", "weight~weekday"),
    ("waist by weight", "waist~weight"), ("sleep by squat", "sleep~lift:back-squat"),
    ("sleep by Sandbag Walk", "sleep~lift:own:41"), ("workouts by sleep", "workouts~sleep"),
    # "day" and "days" after a side, for each kind of side
    ("sleep by run days", "sleep~activity:run"), ("protein by gym days", "protein~workouts"),
    ("food by sleep days", "food~sleep"), ("food by weekend days", "food~weekend"), ("food by Sunday day", "food~sunday"),
    ("food by best days", "food~bests"), ("sleep by bench days", "sleep~lift:bench-press"),
    ("food by weekday days", "food~weekday"), ("food by meal days", "food~meal"),
])
def test_a_comparison_is_read(text, name):
    assert names(text) == [name]


@pytest.mark.parametrize("name, by, kind", [
    ("food", "food", "group"), ("lift", "food", "number"), ("protein", "calories", "number"), ("volume", "muscle", "group"),
    ("lift", "sleep", "number"), ("water", "workouts", "days"), ("sleep", "activity:run", "days"), ("food", "cardio", "days"),
    ("food", "lift:bench-press", "days"), ("sleep", "climbs", "days"), ("food", "bests", "days"),
    ("food", "weekday", "weekday"), ("food", "sunday", "those days"), ("food", "weekend", "those days"),
    ("weight", "volume", "number"), ("cardio", "activity", "group"),
])
def test_how_the_days_are_told_apart(name, by, kind):
    assert pieces.grouping(name, by) == kind


@pytest.mark.parametrize("text", ["goal bench by sleep", "chest area by sleep", "body by sleep", "bench by muscle",
                                  "sleep by meal", "food by chest area", "food by goals", "food by week", "food by",
                                  "notes by sleep", "food by zzgleb"])
def test_what_has_no_number_a_day_is_on_neither_side(text):
    [miss] = missed(text)
    assert miss["name"] == text and miss["nearest"]


def test_a_name_that_begins_with_by_is_the_rest_of_the_one_before_it():
    assert names("sleep", "by running") == ["sleep~activity:run"]
    assert names("food", "sleep", "By run days", "waist") == ["food", "sleep~activity:run", "waist"]
    # After one that has a "by": the same measure, by the next.
    assert names("sleep by running", "by weekday") == ["sleep~activity:run", "sleep~weekday"]
    assert names("sleep", "by running", "by weekday") == ["sleep~activity:run", "sleep~weekday"]
    # A name with a "by" of its own is not a comparison.
    assert names("Stroll by the River", "by sleep") == ["activity:own:12~sleep"]
    # First in the list it has nothing before it.
    got, [miss] = ask("by running", "sleep")
    assert miss["name"] == "by running" and [w.name for w in got.wants] == ["sleep"]


def test_every_activitys_own_name_is_a_side():
    for m in exercises.MOVEMENTS:
        if m.kind == "cardio":
            for said in (m.name, m.name.lower(), *m.aliases):
                assert names(f"sleep by {said}") == [f"sleep~activity:{m.key.replace('_', '-')}"], said
                assert names("sleep", f"by {said} days") == [f"sleep~activity:{m.key.replace('_', '-')}"], said


# ---------------------------------------------------------------- the rest of an ask

def test_a_day_of_its_own_and_one_left_out():
    assert names("food today", "squat", "goals") == ["food:2026-12-22", "lift:back-squat", "goals"]
    assert names("bench yesterday") == ["lift:bench-press:2026-12-21"]
    assert names("today's food") == ["food:2026-12-22"]
    assert names("sleep on 2026-12-01") == ["sleep:2026-12-01"]
    assert names("day", "no food") == ["day", "-food"]
    assert names("day", "without cardio", "no goals") == ["day", "-cardio", "-goal"]
    assert ask("yesterday")[0].on == (date(2026, 12, 21),) * 2 and names("yesterday") == ["day"]
    assert missed("sleep on 2026-12-23")[0]["name"] == "sleep on 2026-12-23"  # still to come
    assert missed("goals today") and missed("volume today")  # no figure of one day
    assert missed("no food")  # out of what?


def test_several_in_one_name():
    assert names("waist and weight") == ["waist", "weight"]
    assert names("bench, squat") == ["lift:bench-press", "lift:back-squat"]
    assert names("Clean and Jerk")[0].startswith("lift:clean")  # whole first
    assert names("sleep by running and cardio") == ["sleep~activity:run", "sleep~cardio"]
    assert names("macros") == ["protein", "carbs", "fat"]
    assert missed("waist and zzgleb")[0]["name"] == "waist and zzgleb"
    assert names("waist", "Waist ", "WAIST") == ["waist"]


@pytest.mark.parametrize("word, less", [("soreness", "soreness"), ("HRV", "heart-rate-variability"), ("body fat", "body-fat"),
                                        ("sodium", "salt"), ("blood_pressure", "blood-pressure"), ("Pain", "pain")])
def test_what_spotter_does_not_keep(word, less):
    got, none = ask(word, "workouts")
    assert (got.less, [w.name for w in got.wants], none) == ((less,), ["workouts"], [])
    assert ask(word)[0] == Ask((), (), None, None, (less,), False, None, False)


def test_a_comparison_with_what_spotter_does_not_keep_still_shows_the_rest():
    for text in ("bench by pain", "pain by bench"):
        got, none = ask(text)
        assert (got.less, [pieces.link_name(w) for w in got.wants], none) == (("pain",), ["lift:bench-press"], [])


@pytest.mark.parametrize("junk", ["zzgleb", "", "   ", "?", "vo2", "slep", "squad", "area", "area:arse",
                                  "lift:zzgleb", "x" * 5000, "سكوات", "ѕleep", "food\x00", None, 7, True, [], ["food"],
                                  "tomorrow", "food tomorrow", "{}", "/view?show=body"])
def test_a_name_that_cannot_be_read_is_never_dropped_in_silence(junk):
    got, [miss] = ask(junk, "waist")
    assert [w.name for w in got.wants] == ["waist"]
    assert miss["field"] == "show" and len(miss["name"]) <= rules.QUOTE_MAX and miss["nearest"]
    alone, [miss] = ask(junk)
    assert alone.wants == () and alone.less == () and alone.questions == ()  # nothing to show, and never today
    with pytest.raises(NoLink):
        pieces.query(alone)


def test_a_near_spelling_is_offered_and_never_read():
    assert "sleep" in missed("slep")[0]["nearest"]
    assert "Back Squat" in missed("bak squat")[0]["nearest"]
    assert "sets by muscle" in missed("workouts by muscle")[0]["nearest"]
    assert any(n.startswith("sleep by ") for n in missed("sleep by runing")[0]["nearest"])
    assert missed("my waist")[0]["nearest"][0] == "waist"
    assert all(n.endswith("Press") for n in missed("press")[0]["nearest"])
    assert missed("vo2")[0]["nearest"] == ["measurements", "trends", "day"]


@pytest.mark.parametrize("said,means", [
    ("water intake", "water"), ("calorie intake", "food"), ("protein intake", "protein"), ("Food Intake", "food"),
    ("sleep amount", "sleep"), ("weight levels", "weight"), ("water intake by weekday", "water~weekday"),
    ("sleep level by run", "sleep~activity:run"), ("bench by water intake", "lift:bench-press~water"),
    ("water intake today", "water:2026-12-22"), ("no water intake", "-water"), ("water intake by day of week", "water~weekday"),
    ("sleep by day of the week", "sleep~weekday"), ("sleep by days of the week", "sleep~weekday"),
    ("sleep_hours", "sleep"), ("water_ml", "water"), ("resting_hr", "resting-heart-rate"), ("bodyweight", "weight"),
    ("water_ml by sleep_hours", "water~sleep"),
    # How much was eaten is the number, never one group a food.
    ("bench by calorie intake", "lift:bench-press~calories"), ("protein by calorie intake", "protein~calories"),
    ("water by food intake", "water~calories"), ("protein by food", "protein~food"), ("calorie", "food"),
    ("sleep by calorie", "sleep~calories")])
def test_a_word_that_adds_nothing_is_read_past(said, means):
    want = pieces._want(means)
    assert names(*(["day"] if want.out else []), said) == [*(["day"] if want.out else []), means]


def test_every_kind_the_list_of_measurements_has_is_a_name():
    for kind in rules.MEASUREMENTS:
        assert names(kind) == [rules.KIND_WORDS[kind].lower().replace(" ", "-")]


def test_a_level_of_what_is_not_kept_is_not_kept():
    assert ask("stress level", "sleep")[0].less == ("stress",)


@pytest.mark.parametrize("said", ["intake", "amount", "level", "run amount", "bench level", "body level", "workout level",
                                  "water intake intake"])
def test_a_word_that_adds_nothing_is_not_read_alone_or_after_what_is_not_measured(said):
    assert ask(said)[0].wants == () and missed(said)


@pytest.mark.parametrize("said,near", [
    ("water intake by weekday, compare weekends with weekdays", "water by weekday"),
    ("compare my sleep on days I run", "sleep by running"), ("volume vs muscle", "volume by muscle"), ("sets vs exercise", "sets by exercise"),
    ("compare water on Sundays", "water by sunday"), ("waist by waist", "waist by weekday"),
    ("sleep on run days vs rest days", "sleep by running"), ("sleep by runing", "sleep by running"),
    ("slep by run", "sleep by running"), ("water by month", "water by weekday"), ("vibes by sleep", "sleep by weekday")])
def test_the_nearest_of_a_comparison_are_comparisons(said, near):
    got, misses = ask(said)
    assert got.wants == () and near in misses[0]["nearest"], misses
    assert all(" by " in name for name in misses[0]["nearest"])


def test_the_first_offered_for_a_comparison_is_the_first_thing_said():
    said = missed("water intake by weekday, compare weekends with weekdays")[0]["nearest"]
    assert said[:2] == ["water by weekday", "water by weekend"]


@pytest.mark.parametrize("said, near, wants", [
    ("bench vs squat", ["Bench Press, Back Squat", "Bench Press by Back Squat"], ["lift:bench-press", "lift:back-squat"]),
    ("sleep versus running", ["sleep, running", "sleep by running"], ["sleep", "activity:run"]),
    ("Compare my sleep and my steps", ["sleep, steps", "sleep by steps"], ["sleep", "steps"]),
    ("sleep against calories", ["sleep, food", "sleep by calories"], ["sleep", "food"]),
    ("bench vs. squat vs sleep", ["Bench Press, Back Squat, sleep", "Bench Press by Back Squat", "Bench Press by sleep"],
     ["lift:bench-press", "lift:back-squat", "sleep"]),
    ("clean and jerk vs squat", ["Clean and Jerk, Back Squat", "Clean and Jerk by Back Squat"],
     ["lift:clean-and-jerk", "lift:back-squat"]),
    ("pain vs sleep", ["pain, sleep"], ["sleep"]),  # what is not kept is in no comparison
    ("body vs goals", ["body, goals"], ["body", "goals"]),  # neither has a number a day, so there is no comparison
    ("sandbag walk vs bench", ["sandbag walk, Bench Press", "sandbag walk by Bench Press"],
     ["lift:own:41", "lift:bench-press"]),
])
def test_two_things_set_against_each_other_are_offered_as_both(said, near, wants):
    got, [miss] = ask(said)
    assert got.wants == () and miss["nearest"] == near
    assert names(near[0]) == wants


@pytest.mark.parametrize("said, link", [
    ("waist by waist", "waist~waist"), ("weight by bodyweight", "weight~weight"), ("bench by bench", None),
    ("bench by bench press days", "lift:bench-press~lift:bench-press"), ("food by calories", "food~calories"),
    ("calories by calorie intake", None), ("run by running", "activity:run~activity:run"), ("workouts by gym", None),
    ("protein by protein", "protein~protein"),
    ("sandbag walk by sandbag walk", "lift:own:41~lift:own:41"), (["waist", "by waist"], None),
])
def test_a_measure_by_itself_says_nothing(said, link):
    got, misses = ask(*([said] if isinstance(said, str) else said))
    assert got.wants == () and len(misses) == 1 and misses[0]["nearest"]
    if link:
        assert opened(f"show={link}") is None and missed(link)
        got = opened(f"show=steps,{link}")
        assert [pieces.link_name(w) for w in got.wants] == ["steps"] and got.dropped
        with pytest.raises(NoLink):
            name, _, by = link.partition("~")
            pieces.link_name(dataclasses.replace(pieces._want(name), by=by))


def test_a_group_a_thing_holds_is_not_itself():
    assert names("food by food", "protein by food", "bench by food", "protein by calories") == [
        "food~food", "protein~food", "lift:bench-press~food", "protein~calories"]
    assert names("run by outdoor run") == ["activity:run~activity:outdoor-run"]


@pytest.mark.parametrize("said, near", [
    ("slep", "sleep"), ("bnech press", "Bench Press"), ("detlift", "Deadlift"), ("sqaut", "Back Squat"), ("protien", "protein"),
    ("waste", "waist"), ("calroies", "food"), ("my pull up max", "Pull-Up"), ("how is my bench", "Bench Press"),
    ("treadmill", "Treadmill Walk"), ("heart", "resting heart rate"), ("my progress so far", "progress")])
def test_a_near_name_is_found(said, near):
    [miss] = missed(said, find=lambda word: [])
    assert near in miss["nearest"]


@pytest.mark.parametrize("said", [
    "tomorrow", "last month", "am i getting stronger", "what should i do", "recovery", "morning", "exercise", "strength",
    "rest day", "how was today", "recently", "is it working", "the", "all of it", "my data", "statistics", "october", "1rm",
    "reps", "anything", "hello"])
def test_words_with_no_thing_in_them_find_no_lift(said):
    assert missed(said)[0]["nearest"] == ["measurements", "trends", "day"]


@pytest.mark.parametrize("said, link", [
    ("how am i doing", "trends"), ("how is it going", "trends"), ("everything", "trends"), ("am i on track", "trends"),
    ("what changed", "trends"), ("streak", "workouts~weeks-kept")])
def test_a_question_about_all_of_it_is_answered_and_finds_no_lift(said, link):
    assert names(said) == [link]


def test_one_slip_in_any_name_of_five_letters_or_more_still_finds_it():
    rng = random.Random(7)
    for word, shown in pieces._near_words(False).items():
        if len(word) >= 5:
            at = rng.randrange(1, len(word) - 1)
            for slip in (word[:at] + word[at + 1:], word[:at] + "q" + word[at:], word[:at] + "q" + word[at + 1:]):
                assert shown in pieces._close(slip, pieces._near_words(False)) or len(
                    pieces._close(slip, pieces._near_words(False))) == rules.CLOSE_SHOWN, (word, slip)


def test_near_names_are_for_the_first_three_misses():
    got, misses = ask("waist", *[f"slep {n}" for n in range(20)])
    assert [w.name for w in got.wants] == ["waist"] and len(misses) == 20
    assert all(m["nearest"] for m in misses[:3]) and not any(m["nearest"] for m in misses[3:])
    # An ask cut short says so first, and that line takes none of the three.
    misses = missed(*["slep"] * 40, over="rubbish")
    assert misses[0]["name"] == "10 more names" and [bool(m["nearest"]) for m in misses[:5]] == [False, True, True, True, False]
    assert misses[-1]["field"] == "over" and misses[-1]["nearest"] == list(pieces.PERIODS)


@pytest.mark.parametrize("shape", [" a by b,c", "sleep,water by run,", "goal ", "x,", " vs bench vs squat", "by "])
def test_a_long_text_is_not_looked_up_over_and_over(shape):
    seen = []
    pieces.named([(f"q{n} " + shape * 200)[:200] for n in range(30)], None, None, lambda w: seen.append(w) or [], today=TODAY)
    assert len(seen) == len(set(seen)) and len(seen) < 1000


def test_a_comma_parts_names_before_and_does():
    assert names("Clean and Jerk, squat") == ["lift:clean-and-jerk", "lift:back-squat"]
    assert names("bench, squat, and sleep") == ["lift:bench-press", "lift:back-squat", "sleep"]


def test_show_may_be_one_text_and_a_sentence_is_no_name():
    for sent in ("sleep by run", ["sleep by run"]):
        got, misses = pieces.named(sent, None, None, OWNER, today=TODAY)
        assert [pieces.link_name(w) for w in got.wants] == ["sleep~activity:run"] and misses == []
    got, misses = pieces.named("Do I sleep worse on the days I run?", None, None, OWNER, today=TODAY)
    assert got.wants == () and len(misses) == 1 and misses[0]["nearest"]


def test_every_nearest_name_is_one_the_reader_takes():
    for bad in ("slep", "bak squat", "workouts by muscle", "sleep by runing", "chst area", "zzgleb", "gol", "food by week",
                "runing", "by running", "waist and zzgleb", "goal zz", "press", "my waist", "hr",
                "food last week", "volume by weak", "how is my bench", "sleep by bad days",
                "compare sleep with my mood", "bench vs squat", "water intake by weekday, compare weekends with weekdays"):
        for near in missed(bad)[0]["nearest"]:
            assert names(near), (bad, near)


def test_no_name_at_all_asks_for_nothing():
    got, none = ask()
    assert got.wants == () and none == []
    with pytest.raises(NoLink):
        pieces.query(got)


def test_ten_names_and_eleven():
    words = ["food", "protein", "carbs", "fat", "workouts", "sets", "volume", "cardio", "climbs", "weight", "waist"]
    assert names(*words[:10]) == words[:10]
    got, [miss] = ask(*words)
    assert [w.name for w in got.wants] == words[:10] and miss["name"] == "waist"
    got, many = ask(*words[:10], *["zzgleb"] * 5000)
    assert len(got.wants) == 10 and len(many) == 21 and many[0]["name"] == "4980 more names"
    several = Person(logged=[m.name for m in exercises.MOVEMENTS])
    got, [miss] = ask(*words[:9], "row", find=several)  # five lifts, one place left
    assert len(got.wants) == 10 and miss["name"] == "row"


# ---------------------------------------------------------------- the time

@pytest.mark.parametrize("over, kept", [
    (None, None), ("12w", None), ("84 days", "miss"), ("1w", "1w"), ("4 weeks", "4w"), ("12 weeks", None), ("1 year", "1y"),
    ("year", "1y"), ("52w", "1y"), ("16w", "16w"), ("16 wk", "16w"), ("All", "all"), ("all time", "all"),
    ("2026-10-01", date(2026, 10, 1)), ("since 2026-10-01", date(2026, 10, 1)), (date(2026, 10, 1), date(2026, 10, 1)),
    ("2026-12-22", TODAY), ("2026-12-23", "miss"), ("0w", "miss"), ("1000w", "miss"), ("october", "miss"), ("2026-02-30", "miss"),
    ("١٦w", "miss"), (16, "miss"), ("", "miss"),
])
def test_the_period(over, kept):
    got, miss = ask("waist", over=over)
    if kept == "miss":
        assert got.over is None and [m["field"] for m in miss] == ["over"]
    else:
        assert (got.over, miss) == (kept, [])


def test_whose_period_counts():
    """The subject's own is the one of the first name; a ready page that is not first brings none."""
    assert pieces.READY == {"day": None, "body": "12w", "progress": "12w", "goals": None, "trends": "4w"}
    assert pieces.period(ask("trends", "waist")[0]) == "4w"
    assert pieces.period(ask("waist", "trends")[0]) == "12w"
    assert pieces.period(ask("goal bench", "sleep")[0]) is None  # since it was set: the reads know the day
    assert pieces.period(ask("day", "squat")[0]) is None
    assert pieces.period(ask("body", over="1y")[0]) == "1y"
    assert ask("trends", over="4w")[0].over is None and ask("trends", over="12w")[0].over == "12w"


def test_certain_days():
    assert ask("waist", on=(date(2026, 12, 1), date(2026, 12, 7)))[0].on == (date(2026, 12, 1), date(2026, 12, 7))
    for on in ((date(2026, 12, 7), date(2026, 12, 1)), (TODAY, TODAY + timedelta(days=1))):
        got, [miss] = ask("waist", on=on)
        assert got.on is None and miss["field"] == "on"
    got, [miss] = ask("waist", over="4w", on=(date(2026, 12, 1), TODAY))
    assert miss["field"] == "over" and got.on and got.over is None


@pytest.mark.parametrize("days, cut", [
    (1, ("day", 1)), (14, ("day", 1)), (60, ("day", 1)), (61, ("week", 1)), (84, ("week", 1)), (364, ("week", 1)),
    (420, ("week", 1)), (421, ("month", 1)), (1826, ("month", 1)), (1827, ("month", 2)), (6 * 365 + 2, ("month", 2))])
def test_the_grain_of_a_line(days, cut):
    assert pieces.grain(days) == cut


def test_a_line_never_has_more_than_60_marks():
    def after(first, months):
        year, month = divmod(first.year * 12 + first.month - 1 + months, 12)
        return date(year, month + 1, 1)
    for days in (*range(1, 500), *range(500, 9000, 13), 1825, 1826, 1827, 3652, 3653):
        unit, n = pieces.grain(days)
        if unit != "month":
            assert -(-days // {"day": 1, "week": 7}[unit]) <= pieces.MARKS
        else:  # months cut from the range's own first day, whatever year it is in
            for first in (date(2001, 3, 1), date(2002, 3, 1), date(2003, 3, 1), date(2004, 3, 1), date(2023, 1, 1)):
                assert after(first, n * pieces.MARKS) >= first + timedelta(days=days)
    for days in (0, -1):
        with pytest.raises(ValueError):
            pieces.grain(days)


# ================================================================ the link

@pytest.mark.parametrize("line", OLD_LINKS, ids=lambda line: line[0])
def test_every_link_ever_handed_out_opens(line):
    path, _, query = line[0].partition("?")
    got = opened(query)
    assert path == links.VIEW_PATH and got is not None and not got.dropped
    assert pieces.query(got) == line[-1].partition("?")[2]


def test_every_name_of_the_list_has_its_line():
    """So a renamed or dropped name fails here or above until it has a row in OLD, and a new one until it has a line."""
    held = {name for line in OLD_LINKS for part in line[0].partition("?")[2].split("&") if part.startswith("show=")
            for name in (n.split("~")[0].split(":")[0] for n in part[5:].split(","))}
    assert {p.name for p in pieces.PIECES} | set(pieces.READY) | set(pieces.OLD) <= held


def test_a_renamed_name_opens_what_it_is_now_and_a_dropped_one_is_said(monkeypatch):
    monkeypatch.setattr(pieces, "OLD", {**pieces.OLD, "sizes": "tapes", "tapes": "body", "mood": None, "round": "round",
                                        "lift:old-press": "lift:bench-press"})
    assert shown("show=sizes") == ["body"] and shown("show=sizes&over=1y") == ["body"]
    assert shown("show=lift:old-press~sizes,waist") == ["waist"]  # a page is no side
    assert shown("show=sleep~lift:old-press") == ["sleep~lift:bench-press"]
    assert opened("show=mood,waist").dropped and shown("show=mood,waist") == ["waist"]
    assert opened("show=mood") is None and opened("show=round") is None
    assert all(pieces.read_link(f"show={name}", TODAY) for name, now in pieces.OLD.items() if now and name != "round")


def test_no_exercise_key_a_link_holds_can_change_with_its_name():
    """A link holds a lift's key, which never changes once the lift is on the list, not its name."""
    for m in exercises.MOVEMENTS:
        assert pieces.exercise(m.name).endswith(":" + m.key.replace("_", "-"))
    assert pieces.exercise("Sandbag Walk") is None  # never a word the person made up


@pytest.mark.parametrize("query", [
    "show=", "show=,", "show=zzgleb", "show=today%27s", "show=-food", "show=lift", "show=goal", "show=area", "show=activity",
    "show=lift:own", "show=lift:own:0", "show=lift:own:x", "show=lift:own:2147483648", "show=goal:-1", "show=goal:01",
    "show=lift:outdoor-run", "show=activity:bench-press", "show=area:arse", "show=food:41",
    # marks in the wrong order, twice, or with nothing on one side
    "show=~sleep", "show=food~", "show=food~~sleep", "show=food~sleep~water", "show=--food", "show=:food", "show=food:",
    "show=lift::bench-press", "show=lift:bench-press:own:41", "show=food:2026-12-20~sleep", "show=food~sleep:2026-12-20",
    "show=-day", "show=day~sleep", "show=sleep~day", "show=sleep~area:chest", "show=goal:7~sleep", "show=sleep~meal",
    # percent signs, control characters, other scripts, other hosts, a script
    "show=%", "show=%ff", "show=food%00", "show=fo%0aod", "show=food%2520", "show=%D1%95leep", "show=ſleep",
    "show=goal:٧", "show=<script>alert(1)</script>", "show=//evil.example", "show=https://evil.example/body",
    "show=food tracker", "show=food+by+sleep", "show=" + "a" * 100_000, "show=" + "food~" * 100_000,
    # days
    "on=", "on=2026-02-30", "on=2026-12-23", "on=2026-12-22,2026-12-20", "on=2026-12-20,", "on=2026-12-20,2026-12-23",
    "on=20261220", "on=2026-W51-7", "on=yesterday", "on=2026-12-01,2026-12-02,2026-12-03", "show=body&on=zz",
    "show=food:2026-12-23", "show=food:2026-02-30",
    # one key, two answers
    "show=body&show=food", "on=2026-12-20&on=2026-12-21", "show=body&over=1y&over=4w",
    # a question with a fault
    "q=", "q=food,by", "q=food,by:", "q=food,eat:meal", "q=:food", "q=food,only:meal:zzgleb", "q=food,only:exercise:my-lift",
    "q=food,limit:x", "q=food,from:2026-02-30", "q=fo od", "less=zzgleb", "less=",
])
def test_a_link_nothing_can_be_read_in_is_never_today(query):
    assert opened(query) is None


@pytest.mark.parametrize("query, wants, dropped", [
    ("", ["day"], False), ("saved=food", ["day"], False), ("on=2026-12-20", ["day"], False),
    ("show=body", ["body"], False), ("show=body,zzgleb", ["body"], True), ("show=zzgleb,body", ["body"], True),
    ("show=food,,waist,", ["food", "waist"], False), ("show=food,food", ["food"], False),
    ("show=body&show=body", ["body"], False), ("SHOW=Body", ["body"], False),
    ("show=lift%3Abench-press%7Esleep", ["lift:bench-press~sleep"], False), ("show=waist%2Cweight", ["waist", "weight"], False),
    ("show=body&less=zzgleb", ["body"], True), ("show=body&scale=V", ["body"], False),
    ("show=body&utm_source=x&saved=1&deleted=food-12", ["body"], False), ("show=body&q=eat!", ["body"], True),
    ("show=climbs&scale=zz", ["climbs"], True), ("show=body&closed=1", ["body"], False),
])
def test_what_else_a_link_may_hold(query, wants, dropped):
    got = opened(query)
    assert ([pieces.link_name(w) for w in got.wants], got.dropped) == (wants, dropped)


def test_a_period_that_cannot_be_read_is_the_subjects_own():
    for over in ("zz", "", "0w", "2026-02-30", "2026-12-23", "1000w", "%ff"):
        got = opened(f"show=body&over={over}")
        assert got.over is None and pieces.period(got) == "12w"
    assert opened("show=body&over=12w") == opened("show=body")
    assert opened("show=body&over=4w&on=2026-12-20").over is None  # certain days are the days


def test_a_day_still_to_come_is_only_known_with_a_today():
    assert pieces.read_link("on=2026-12-23", None).on == (date(2026, 12, 23),) * 2


def test_a_word_not_kept_that_spotter_has_learned_since_opens_it():
    assert shown("less=steps") == ["steps"]


def test_eleven_names_in_a_link():
    ten = "food,protein,carbs,fat,workouts,sets,volume,cardio,climbs,weight"
    assert not opened(f"show={ten}").dropped
    got = opened(f"show={ten},waist")
    assert got.dropped and [w.name for w in got.wants] == ten.split(",")


def longest(extra):
    """An ask whose link is as long as LINK_MAX and extra characters more: six pairs of lifts, and one more that fits."""
    lifts = sorted((pieces.exercise(m.name) for m in exercises.MOVEMENTS if m.kind == "lift"), key=len)
    by_length = {len(n): n for n in lifts}
    for skip in range(1, 60):
        held = "show=" + ",".join(f"{lifts[-1 - n]}~{lifts[-skip - n]}" for n in range(6))
        left = by_length.get(pieces.LINK_MAX + extra - len("/view?" + held) - 1)
        if left and left not in held:
            return held + "," + left


@pytest.mark.parametrize("name", ["\u0441leep", "%D1%81leep", "wai\u017ft", "lift:bac\u212a-squat", "lift:bac%E2%84%AA-squat", "%E2%84%AA", "%ff", "%00"])
def test_a_name_in_another_script_is_left_out_and_the_rest_is_shown(name):
    got = opened(f"show=waist,{name}")
    assert [pieces.link_name(w) for w in got.wants] == ["waist"] and got.dropped
    assert opened(f"show={name}") is None


def test_a_link_of_480_characters_opens_and_one_of_481_does_not():
    at, over = longest(0), longest(1)
    assert at and over and len("/view?" + at) == 480 and len("/view?" + over) == 481
    assert pieces.query(opened(at)) == at
    assert opened(over) is None
    marks = "&saved=yes&deleted=lift_session-2147483647&zone=saved&keep=on&undo=1"
    assert opened(at + marks) == opened(at)  # the marks never count
    wants = tuple(pieces.read_link("show=" + name, TODAY).wants[0] for name in over[5:].split(","))
    with pytest.raises(NoLink):
        pieces.query(Ask(wants, (), None, None, (), False, None, False))


def test_a_link_and_an_ask_are_each_others_reverse():
    """1,000 asks made of everything there is, from fixed seeds: what is written is read back as the same ask, and is
    already as Spotter would write it."""
    picks = random.Random(7)
    things = [*(p.name for p in pieces.PIECES if p.name not in ("lift", "activity", "goal", "area")), "lift:bench-press",
              "lift:own:41", "activity:run", "activity:own:12", "goal:7", "area:legs", "area:chest"]
    sides = [t for t in things if ":" not in t] + ["weekday", "weekend", "sunday", "bests", "calories", "food", "meal", "muscle",
                                                  "activity:run", "lift:own:41"]
    seen = 0
    for _ in range(1000):
        show = [picks.choice([*pieces.READY, *things]) for _ in range(picks.randint(0, 4))]
        show += [f"{picks.choice(things)} by {picks.choice(sides)}" for _ in range(picks.randint(0, 2))]
        show += [f"{picks.choice(things)} 2026-12-{picks.randint(10, 22)}" for _ in range(picks.randint(0, 1))]
        show += picks.choice([[], ["no food"], ["pain"], [{"area": "food", "group_by": ["meal"]}]])
        picks.shuffle(show)
        over = picks.choice([None, "1w", "4w", "12w", "16w", "1y", "all", date(2026, 10, 1)])
        on = picks.choice([None, None, (TODAY, TODAY), (date(2026, 12, 1), date(2026, 12, 9))])
        got, _ = ask(*show, over=None if on else over, on=on)
        if not (got.wants or got.questions or got.less):
            continue
        text = pieces.query(got)
        assert opened(text) == got, (show, text)
        assert pieces.query(opened(text)) == text
        assert links.view(text) == SITE + "/view" + (f"?{text}" if text else "")
        seen += 1
    assert seen > 700


def test_every_form_of_junk_gives_nothing_back():
    """Whatever is sent, what is written from it is Spotter's own names, days and ids."""
    picks = random.Random(11)
    marks = ["show=", "on=", "over=", "less=", "q=", "scale=", "closed=", "&", ",", "~", ":", "-", "%", "%00", "%3C", "own:", "<",
             "//", "evil.example", "javascript:", "\n", "\x00", "é", "food", "body", "lift:", "bench-press", "41", "2026-12-20", "V",
             "Sandbag Walk", "sandbag-walk", "Mums dal"]
    opens = 0
    for _ in range(20_000):
        text = "".join(picks.choice(marks) for _ in range(picks.randint(1, 9)))
        got = opened(text)
        if got is None:
            continue
        written = pieces.query(got)
        assert re.fullmatch(r"[A-Za-z0-9=&,:~._-]*", written), text
        assert not re.search(r"evil|script|sandbag|mums|//", written), (text, written)
        assert opened(written) == dataclasses.replace(got, dropped=False), (text, written)
        opens += 1
    assert opens > 100


def test_no_word_the_person_made_up_is_ever_written():
    for want in (Want("lift", "Sandbag Walk", None, None, False), Want("lift", "sandbag-walk", None, None, False),
                 Want("Mums dal", None, None, None, False), Want("food", "Mums dal", None, None, False),
                 Want("food", None, "Sandbag Walk", None, False), Want("goal", "Bench 100 kg", None, None, False),
                 Want("lift", None, None, None, False)):
        with pytest.raises(NoLink):
            pieces.query(Ask((want,), (), None, None, (), False, None, False))
    for less, scale in ((("my knee",), None), ((), "Home wall")):
        with pytest.raises(NoLink):
            pieces.query(Ask((Want("climbs", None, None, None, False),), (), None, None, less, False, scale, False))
    text = pieces.query(ask("Sandbag Walk", "sleep by Sandbag Walk", "goal bench 100 kg")[0])
    assert text == "show=lift:own:41,sleep~lift:own:41,goal:7"


def test_a_view_link_takes_nothing_but_what_query_writes():
    assert links.view() == SITE + "/view" and links.view("show=body") == SITE + "/view?show=body"
    for bad in ("show=a b", "show=<b>", "x\n", "show=%41", "//evil.example", "show=é", None, "#x", "show=\"x\""):
        with pytest.raises(ValueError):
            links.view(bad)


# ---------------------------------------------------------------- a question of the assistant's own

def question(**fields):
    got, missed = ask(fields)
    assert missed == []
    return got


def test_a_question_is_written_and_read_back():
    sent = dict(area="lift_sets", group_by=["muscle"], totals={"sets": ["sum", "share"]}, filters={
        "exercise": "squat", "muscle": ["Lower back", "quadriceps"], "region": "full_body"}, from_date="2026-10-01",
        order="-sets_sum", limit=20, fields=None, cursor="")
    got = question(**sent)
    text = pieces.query(got)
    assert text == ("q=lift_sets,by:muscle,total:sets:sum:share,only:exercise:squat,only:muscle:lower-back:quadriceps,"
                    "only:region:full-body,from:2026-10-01,order:-sets_sum,limit:20")
    assert opened(text).questions == got.questions == ({
        "area": "lift_sets", "group_by": ["muscle"], "totals": {"sets": ["sum", "share"]}, "filters": {
            "exercise": ["squat"], "muscle": ["lower back", "quadriceps"], "region": ["full_body"]},
        "from_date": "2026-10-01", "order": "-sets_sum", "limit": 20},)


def test_a_filter_by_an_exercise_of_their_own_goes_by_its_id():
    got = question(area="lift_sets", filters={"exercise": ["Sandbag Walk", "Back Squat"]})
    assert got.questions[0]["filters"] == {"exercise": ["own:41", "Back Squat"]}
    assert pieces.query(got) == "q=lift_sets,only:exercise:own-41:back-squat"


@pytest.mark.parametrize("fields", [
    {"area": "food", "filters": {"food": "Mums dal"}}, {"area": "food", "filters": {"meal": "Mums dal"}},
    {"area": "lift_sets", "filters": {"exercise": "my secret lift"}}, {"area": "food", "cursor": "c1.abc"},
    {"area": "food", "limit": "ten"}, {"area": "food", "group_by": "a b"}, {"area": "food", "zz": 1},
    {"area": "food", "filters": {"estimated": "maybe"}}, {"area": "Mums dal"},
])
def test_a_question_a_link_cannot_say_has_none(fields):
    got = question(**fields)
    assert got.questions == (fields,)  # answered as it was sent
    with pytest.raises(NoLink):
        pieces.query(got)


def test_a_question_about_private_notes_is_the_notes_piece():
    for area in ("context", " Context "):
        got = question(area=area)
        assert got.questions == () and [w.name for w in got.wants] == ["notes"]


def test_an_object_that_names_no_area_is_not_read():
    for sent in ({}, {"show": "body"}, {"area": None}, {"area": 7}):
        got, [miss] = ask(sent, "waist")
        assert miss["nearest"] and got.questions == ()


# ================================================================ the joining

LINE = (("", ((date(2026, 10, 1), 1), (date(2026, 12, 1), 2))),)
DOT = (("", ((date(2026, 10, 1), 1),)),)


def read(name, says=None, *, said=None, of=None, series=LINE, groups=None, entries=None, state="ready"):
    """A made-up read of what a link's name asks; says left out: one sentence of its own."""
    piece, which = pieces.piece_of(name)
    return Read(piece, which, (f"{name} says.",) if says is None else says, series, groups, entries, state,
                said or {"lift:bench-press": "Bench Press", "lift:back-squat": "Back Squat", "goal:7": "Bench Press",
                         "lift:own:41": "Sandbag Walk"}.get(name, name.removeprefix("area:").split(":")[0].capitalize()), of)


def said(answer):
    """Every sentence a page prints, in order."""
    _, lead, drawings = answer
    return [*([lead] if lead else []), *(s for d in drawings for s in (*d.says, *(x for r in d.data for x in r.says)))]


def joined(*show, reads, **more):
    return pieces.compose(ask(*show, **more)[0], reads)


def page(answer):
    return [(d.id, d.heading, d.picture, [pieces.read_name(r) for r in d.data]) for d in answer[2]]


def test_one_thing_is_one_drawing_under_its_own_title():
    title, lead, [only] = joined("waist", reads=[read("waist")])
    assert (title, lead) == ("Waist", "waist says.")
    assert (only.id, only.heading, only.picture, only.state) == ("waist", None, "strips", "ready")


def test_things_about_one_thing_are_one_drawing():
    """The same thing: a bench goal and the bench are one chart, whichever was named first."""
    goal, bench = read("goal:7", of="lift:bench-press"), read("lift:bench-press")
    for show, reads in ((("goal bench", "bench"), [goal, bench]), (("bench", "goal bench"), [bench, goal])):
        got = joined(*show, reads=reads)
        assert got[0] == "Bench Press"
        assert page(got) == [("lift-bench-press", None, "strips", [pieces.read_name(r) for r in reads])]
        assert len({pieces.strip_of(r) for r in got[2][0].data}) == 1  # one strip


def test_an_areas_tape_sets_and_lifts_are_one_drawing_with_a_strip_each():
    reads = [read("area:thighs", series=None), read("thigh", of="area:thighs"), read("sets", of="area:thighs"),
             read("lift:back-squat", of="area:thighs")]
    got = joined("thigh area", reads=reads)
    assert got[0] == "Thighs" and page(got) == [("area-thighs", None, "strips", [
        "area:thighs", "thigh", "sets", "lift:back-squat"])]
    strips = [pieces.strip_of(r) for r in got[2][0].data if r.series]
    assert strips == ["thigh", "sets", "lift:back-squat"]


def test_things_that_share_time_are_on_one_time_line():
    """The same time, in every order they can be named."""
    for order in itertools.permutations(["waist", "weight", "lift:back-squat"]):
        got = joined(*order, reads=[read(n) for n in order])
        assert page(got) == [("time-line", None, "strips", list(order))]
        assert said(got) == [f"{n} says." for n in order]  # each once: the first is the lead
    assert joined("waist", "weight", "squat", reads=[read(n) for n in ("waist", "weight", "lift:back-squat")])[0] == (
        "Waist, with weight and Back Squat")


def test_ten_strips_are_all_drawn():
    ten = ["food", "protein", "carbs", "fat", "workouts", "sets", "volume", "cardio", "climbs", "weight"]
    [line] = joined(*ten, reads=[read(n) for n in ten])[2]
    assert [pieces.read_name(r) for r in line.data] == ten


def test_what_shares_nothing_follows_in_the_order_it_was_named():
    """Nothing shared."""
    reads = [read("food~meal", series=None, groups=(1, 2)), read("waist"), read("volume~muscle", series=None, groups=(1,)),
             read("weight")]
    got = joined("food by meal", "waist", "volume by muscle", "weight", reads=reads)
    assert page(got) == [("food-by-meal", None, "bars", ["food~meal"]), ("time-line", None, "strips", ["waist", "weight"]),
                         ("volume-by-muscle", None, "figure", ["volume~muscle"])]


def test_a_comparison_is_its_sentence_its_bars_and_its_two_halves():
    reads = [read("lift:bench-press~sleep", series=None, groups=(1, 2), said="Bench Press by sleep"),
             read("lift:bench-press"), read("sleep")]
    title, lead, drawings = got = joined("bench by sleep", reads=reads)
    assert (title, lead) == ("Bench Press by sleep", "lift:bench-press~sleep says.")
    assert page(got) == [("lift-bench-press-by-sleep", None, "bars", ["lift:bench-press~sleep"]),
                         ("time-line", None, "strips", ["lift:bench-press", "sleep"])]


def test_the_body_page():
    reads = [read("body", ("Waist down.",), series=None), read("muscles", series=None, groups=(1,)),
             read("area:chest", series=None), read("area:waist", series=None), read("weight"), read("waist", of="area:waist"),
             read("chest", of="area:chest")]
    title, lead, _ = got = joined("body", reads=reads)
    assert (title, lead) == ("Body", "Waist down.")
    assert page(got) == [("muscles", None, "figure", ["muscles"]), ("area-chest", "Chest", None, ["area:chest"]),
                         ("area-waist", "Waist", None, ["area:waist"]),
                         ("time-line", None, "strips", ["weight", "waist", "chest"])]


def test_a_day_is_one_drawing_and_one_left_out_is_not_there():
    on = (date(2026, 12, 20),) * 2
    reads = [read("day", ("1,840 kcal.",), series=None), read("food:2026-12-20", series=None, entries=(1,)),
             read("workouts:2026-12-20", series=None, entries=(1,)), read("goal:7", series=None, of="lift:bench-press")]
    got = joined("day", "no food", on=on, reads=reads)
    assert got[0] == "Sun 20 Dec 2026" and got[1] == "1,840 kcal."
    assert page(got) == [("day", None, "entries", ["workouts:2026-12-20"]), ("lift-bench-press", "Bench Press", None, ["goal:7"])]
    assert joined("day", "no goals", on=on, reads=reads)[2][-1].id == "day"
    assert joined("day", reads=reads)[0] == "Today"


def test_several_days_are_each_under_their_date():
    reads = [read(f"food:2026-12-{d}", series=None, entries=(1,)) for d in (22, 21)]
    got = joined("day", on=(date(2026, 12, 21), TODAY), reads=reads)
    assert got[0] == "21 to 22 Dec 2026"
    assert [(d.id, d.heading) for d in got[2]] == [("day-2026-12-22", "Tue 22 Dec 2026"), ("day-2026-12-21", "Mon 21 Dec 2026")]


def test_todays_food_beside_what_runs_over_time():
    reads = [read("food:2026-12-22", series=None, entries=(1,)), read("lift:back-squat"), read("goal:7", of="lift:bench-press")]
    got = joined("food today", "squat", "goals", reads=reads)
    assert got[0] == "Food, with Back Squat and goals"
    assert page(got) == [("day", "Tue 22 Dec 2026", "entries", ["food:2026-12-22"]),
                         ("time-line", None, "strips", ["lift:back-squat", "goal:7"])]


def test_a_thing_asked_for_by_name_is_drawn_though_the_page_leaves_it_out():
    reads = [read("day", series=None), read("food:2026-12-22", series=None, entries=(1,)), read("food")]
    got = joined("day", "no food", "food", reads=reads)
    assert ["food"] in [names for _, _, _, names in page(got)]
    assert not any("food:2026-12-22" in names for _, _, _, names in page(got))


def test_one_reading_is_a_sentence_and_no_line():
    got = joined("waist", "weight", "sleep", reads=[read("waist", series=DOT), read("weight"), read("sleep")])
    assert page(got) == [("time-line", None, "strips", ["weight", "sleep"])]
    assert said(got) == ["waist says.", "weight says.", "sleep says."]


def test_a_source_that_is_empty_or_failed_says_so_and_the_rest_is_drawn():
    got = joined("waist", "sleep", "weight", reads=[read("waist"), read("sleep", (), series=None, state="empty"),
                                                    read("weight", (), series=None, state="failed")])
    assert [(d.id, d.state, d.says) for d in got[2]] == [
        ("waist", "ready", ()), ("sleep", "empty", ("No sleep logged yet.",)), ("weight", "failed", (pieces.FAILED,))]


def test_what_was_not_kept_or_not_known_is_said_once_and_never_repeated():
    got = joined("soreness", "workouts", reads=[read("workouts")])
    assert got[0] == "Workouts" and got[2][0].says == ("Spotter keeps no soreness scores.",)
    assert joined("soreness", reads=[]) == ("Soreness", "Spotter keeps no soreness scores.", [])
    title, _, drawings = pieces.compose(opened("show=zzgleb,waist"), [read("waist")])
    assert title == "Waist" and drawings[0].says == ("Something else was asked for that Spotter does not show.",)


def test_nothing_logged_at_all():
    assert joined("body", reads=[]) == (
        "Body", "Nothing logged about this yet. Tell your assistant and it shows here.", [])


def test_every_sentence_and_every_read_is_on_the_page_once():
    """Whatever goes together: made-up pages from fixed seeds."""
    picks = random.Random(3)
    pool = ["food", "sleep", "weight", "waist", "lift:bench-press", "lift:back-squat", "goal:7", "area:waist", "food~meal",
            "volume~muscle", "muscles", "food:2026-12-22", "sleep:2026-12-21", "activity:run", "notes"]
    for _ in range(500):
        chosen = picks.sample(pool, picks.randint(1, 8))
        reads = [read(n, series=picks.choice([None, LINE, DOT]), groups=(1,) if "~" in n or n == "muscles" else None,
                      entries=(1,) if ":2026" in n else None, of={"goal:7": "lift:bench-press", "waist": "area:waist"}.get(n),
                      state=picks.choice(["ready", "ready", "empty", "failed"])) for n in chosen]
        got = pieces.compose(Ask(tuple(pieces.read_link(f"show={n}", TODAY).wants[0] for n in chosen), (), None, None, (),
                                 False, None, False), reads)
        assert sorted(said(got)) == sorted(f"{n} says." for n in chosen)
        held = [pieces.read_name(r) for d in got[2] for r in d.data]
        assert len(held) == len(set(held)) and {n for n, r in zip(chosen, reads) if r.series == LINE} <= set(held)
        assert len({d.id for d in got[2]}) == len(got[2])
        assert all(re.fullmatch(r"[a-z0-9-]+", d.id) for d in got[2])


def test_a_read_with_no_name_or_about_no_name_of_spotters_is_a_fault():
    for bad in (dataclasses.replace(read("waist"), said=" "), read("goal:7", of="Bench 100 kg"), read("goal:7", of="zzgleb")):
        with pytest.raises(ValueError):
            joined("waist", reads=[bad])


# ================================================================ it is pure, and one row is enough

def test_it_reads_no_database_no_request_and_no_clock():
    tree = ast.parse((ROOT / "app" / "pieces.py").read_text(encoding="utf-8"))
    held = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "app" for a in n.names}
    assert held == {"exercises", "formatting", "links", "rules", "shapes"}
    others = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert others <= {"app", "collections.abc", "dataclasses", "datetime", "difflib", "functools", "re", "urllib.parse"}
    assert not {"today", "now", "utcnow"} & {n.func.attr for n in ast.walk(tree)
                                             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}


def test_a_new_piece_is_one_row(monkeypatch):
    """A piece added next month: read, compared, linked and joined with nothing else changed."""
    row = pieces.Piece("focus", "person", "time", "get_log focus | get_data focus", "level", ("focus",), "No focus logged yet.")
    monkeypatch.setattr(pieces, "PIECES", (*pieces.PIECES, row))
    got = names("focus", "focus by sleep", "bench by focus", "focus yesterday", "no focus")
    assert got == ["focus", "focus~sleep", "lift:bench-press~focus", "focus:2026-12-21", "-focus"]
    text = pieces.query(ask("focus", "bench by focus")[0])
    assert text == "show=focus,lift:bench-press~focus" and shown(text) == ["focus", "lift:bench-press~focus"]
    assert joined("focus", reads=[read("focus")])[0] == "Focus"
    assert pieces.grouping("lift", "focus") == "number"
    monkeypatch.undo()
    assert opened("show=focus") is None
