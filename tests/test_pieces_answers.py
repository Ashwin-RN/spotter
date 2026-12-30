"""An answer of its own about one thing (contract figures-phase-3, S): one row in pieces.ANSWERS with how people ask for it,
one reader in page_reads.readers(), and nothing else to change. The words, the link and the answer of each row. Made-up record
in the stores the site uses. No network, no clock but the test's: today is Thursday 17 December 2026."""
import re
from dataclasses import replace
from datetime import date

import pytest

from app import agent_text, pieces, times
from app.services import page_reads
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_reads_worked import eat, pulse, run, weigh
from tests.test_spells import happened
from tests.test_rebirth_memory import person  # noqa: F401 - a fixture

TODAY = date(2026, 12, 17)
THINGS = {"bench": ["lift:bench-press"], "running": ["activity:run"], "my rowing": ["activity:own:41"],
          "spell:flu": ["event-41"], "spell:race": ["event-9", "event-3"], "spell:goa": ["event-8"],
          "spell:program": ["program-2026-09-01", "program-2026-05-01"]}

# What is said, and the link it is.
SAID = {
    "steps usual range": "steps~usual-range", "my usual range of steps": "steps~usual-range",
    "my normal resting heart rate": "resting-heart-rate~usual-range", "is my sleep normal for me": "sleep~usual-range",
    "calories to lose half a kilo a week": "food~rate:-0.5", "how much to eat to gain 0.25 kg per week": "food~rate:0.25",
    "calories to lose 2 lb a week": "food~rate:-0.91", "eat to lose 1 kg of weight each week": "food~rate:-1",
    "weekend against the week": "food~weekend-and-week", "food weekend vs week": "food~weekend-and-week",
    "weekend overeating": "food~weekend-and-week",
    "protein per kilo": "protein~per-kilo", "carbs per lb of body weight": "carbs~per-kilo",
    "protein per kg at breakfast": "protein~per-kilo:breakfast", "protein at lunch per kilo": "protein~per-kilo:lunch",
    "bench times body weight": "lift:bench-press~per-kilo", "bench for my size": "lift:bench-press~per-kilo",
    "metres per heartbeat": "activity:run~per-beat", "distance per beat of running": "activity:run~per-beat",
    "running efficiency": "activity:run~per-beat",
    "training load": "workouts~load", "climbs by grade": "climbs~grade", "climbs I tried and never did": "climbs~never-done",
    "running by gear": "activity:run~gear", "first time I benched 100 kg": "lift:bench-press~first-last:from-100kg",
    "what should I lift today": "workouts~due", "days since each lift": "workouts~days-since", "weeks kept up running": "activity:run~weeks-kept",
    "10k time": "activity:run~race:10", "race time over 10 km": "activity:run~race:10", "marathon time": "activity:run~race:42.2",
    "running half marathon time": "activity:run~race:21.1", "how fast could I run 5 miles": "activity:run~race:8.05",
    "bench since my flu": "lift:bench-press~around:event-41", "sleep before and after the race": "sleep~around:event-9",
    "what did the flu do to my steps": "steps~around:event-41", "sleep 2 weeks around the flu": "sleep~around:event-41:14d",
    "sleep around every race": "sleep~each:event-9", "food every time I had the flu": "food~each:event-41",
    "bench on this program against the last one": "lift:bench-press~beside:program-2026-09-01.program-2026-05-01",
    "weight before the race vs goa": "weight~beside:event-9.event-8",
    "why has my bench stalled": "lift:bench-press~level", "how long has my weight been the same": "weight~level",
    "what did my two weeks off do to my bench": "lift:bench-press~off:14d", "did my time off hurt my bench": "lift:bench-press~off",
    "sleep before I stop training": "sleep~quiet", "food before the record goes quiet": "food~quiet",
    "bench since my last break": "lift:bench-press~break", "food before and after a holiday": "food~break",
    "bench set by set": "lift:bench-press~inside", "bench left against right": "lift:bench-press~left-right",
    "bench stronger, or closer to failure": "lift:bench-press~reps-left", "bench by rest over 2 minutes": "lift:bench-press~rest:over-120",
    "bench by start over 18": "lift:bench-press~start:over-18", "at what time of day do I train": "workouts~start",
    "what fits in 45 minutes": "workouts~length:45", "hard sets for chest": "sets~near-failure:chest",
    "next weight for bench for 8 reps": "lift:bench-press~next:8", "maintenance calories": "food~maintenance",
    "personal records": "progress~best-list", "record": "progress~best-list", "my best": "progress~best-list",
    "bench personal records": "lift:bench-press~best-list", "how much to eat": "food~to-eat"}


def asked(text: str, pounds: bool = False) -> tuple[list[str], list[dict]]:
    ask, missed = times.asked([text], None, None, lambda on: lambda word: THINGS.get(word, []), today=TODAY, pounds=pounds)
    return [pieces.link_name(w) for w in ask.wants], missed


@pytest.mark.parametrize("text, link", SAID.items())
def test_an_answer_is_asked_for_in_plain_words_and_its_link_reads_back(text, link):
    assert asked(text) == ([link], [])
    want = pieces._want(link)
    row = pieces.answer(want.name, want.by)
    assert row.name == pieces.grouping(want.name, want.by) and pieces.link_name(want) == link
    assert row.words.replace("{}", "") in pieces._said(want)  # it has a name when its source could not be read


def test_every_answer_has_its_reader_and_every_reader_its_answer():
    assert {row.name for row in pieces.ANSWERS} == set(page_reads.readers())
    wants = [pieces._want(link) for link in SAID.values()]
    assert {pieces.grouping(w.name, w.by) for w in wants} == {row.name for row in pieces.ANSWERS if row.asked}  # each has a line


def test_a_rate_with_no_unit_is_in_the_persons_own():
    assert asked("calories to lose 1 a week")[0] == ["food~rate:-1"]
    assert asked("calories to lose 1 a week", pounds=True)[0] == ["food~rate:-0.45"]


@pytest.mark.parametrize("text, needs", [
    ("calories to lose weight", "Say how fast"), ("calories for a cut", "Say how fast"), ("race time", "Say the distance"),
    ("running race prediction", "Say the distance"), ("bench since the wedding", "No event, program or target"),
    ("sleep around every wedding", "No event"), ("bench on this diet against the last one", "No event")])
def test_what_lacks_its_number_is_told_what_to_say(text, needs):
    names, [miss] = asked(text)
    assert names == [] and miss["why"].startswith(needs)


@pytest.mark.parametrize("text", [
    "food per kilo", "steps per kilo", "bench usual range", "protein at breakfast usual range", "bench 10k time",
    "calories to lose 0 kg a week", "race time over 0 km", "goals per kilo", "nonsense per kilo", "protein weekend vs week"])
def test_an_answer_is_given_only_of_the_things_it_is_about(text):
    names, missed = asked(text)
    assert names == [] and missed


@pytest.mark.parametrize("link", [
    "food~rate:0", "food~rate:-0", "food~rate:0.50", "food~rate:1000", "sleep~rate:-0.5", "activity:run~race:0",
    "lift:bench-press~race:10", "food~per-kilo", "protein~per-kilo:brunch", "workouts~usual-range", "goal:12~usual-range",
    "food~sleep:usual-range", "food~usual-range:day-after", "food~around:flu", "food~around:event-41:0d", "goal:12~level",
    "food~beside:event-1", "food~beside:event-1.event-2.event-3.event-4", "food~each:", "food~quiet:day-after"])
def test_a_link_that_is_no_answer_is_not_read(link):
    assert pieces._want(link) is None


def test_each_answer_is_given_to_an_assistant_with_a_link_that_opens_it(diary):
    """The way from words to sentences, for one row of each."""
    eat(diary, range(1, 40))
    weigh(diary, range(1, 40))
    pulse(diary)
    for n in (2, 5, 9, 30, 33, 37):
        run(diary, ago(n), 30, 5, 150)
    diary.lift(ago(3), ("Bench Press", 100, 5))
    uid = diary.save().uid
    for text, start in {
            "my normal resting heart rate": "Resting heart rate, usual range: ", "calories to lose half a kilo a week": "Calories to lose ",
            "weekend against the week": "Food, weekend against the week: ", "protein per kilo": "Protein per kg of body weight: 2 g",
            "bench press times body weight": "Bench Press by body weight: ", "metres per heartbeat": "Running, metres per heartbeat: ",
            "10k time": "Running, race time over 10 km: about "}.items():
        ask, missed = page_reads.asked(uid, [text])
        assert not missed, (text, missed)
        out = page_reads.answer(uid, ask)
        [result] = out["results"]
        assert result["says"][0].startswith(start), (text, result)
        query = out["links"]["view"].partition("?")[2]
        assert pieces.read_link(query, TODAY).wants == ask.wants


def test_what_was_going_on_is_asked_by_its_name_and_answered_over_the_whole_record(diary):
    """From the words through the person's own record to the sentences: an event, all of its kind, a time off, a level."""
    for n in [*range(1, 30), *range(45, 80)]:
        diary.measure(ago(n), "resting_hr", 55)
    for n in (*range(2, 30, 3), *range(47, 80, 3)):
        diary.lift(ago(n), ("Bench Press", 100, 5))
    uid = diary.save().uid
    flu = happened(uid, "ill", "flu", ago(20), ago(18))
    happened(uid, "ill", "cold", ago(60), ago(58))
    for text, by, start in [
            ("resting heart rate since my flu", f"around:event-{flu}", "Resting heart rate around flu, "),
            ("resting heart rate every time I was ill", "each:event-ill", "Resting heart rate around every illness: "),
            ("what did my two weeks off do to my resting heart rate", "off:14d", "Resting heart rate around no training logged, "),
            ("why has bench press stalled", "level", "Bench Press, "),
            ("resting heart rate before I stop training", "quiet", "Resting heart rate before the record goes quiet: ")]:
        ask, missed = page_reads.asked(uid, [text])
        assert not missed and [w.by for w in ask.wants] == [by], (text, missed)
        assert pieces.period(ask) == "all"
        [result] = page_reads.answer(uid, ask)["results"]
        assert result["says"][0].startswith(start), result


def test_the_examples_of_what_went_on_that_an_assistant_reads_can_be_asked(diary):
    """agent_text.SHOW_WORDS, its last examples, each as it stands there; and one that leaves out what is measured."""
    diary.lift(ago(2), ("Bench Press", 100, 5))
    uid = diary.save().uid
    flu = happened(uid, "ill", "flu", ago(20), ago(18))
    was, now = happened(uid, "block", "build", ago(200), ago(150)), happened(uid, "block", "build", ago(40), ago(5))
    held = agent_text.SHOW_WORDS.partition("What went on then: ")[2].partition(". For any other")[0]
    examples = [text for part in held.split(". Or ") for text in part.split(", ")]
    asked = {}
    for text in examples:
        ask, missed = page_reads.asked(uid, [text])
        assert not missed and len(ask.wants) == 1, (text, missed)
        asked[text] = ask.wants[0].by
    assert list(asked.values()) == [f"around:event-{flu}", f"beside:event-{now}.event-{was}", "usual-range", "per-kilo", "race:10",
                                    "rate:-0.5", "weekend-and-week"]
    _, [miss] = page_reads.asked(uid, ["this build against the last"])
    assert miss["why"] == "It needs what is measured before it, such as bench in this build against the last."


def test_a_name_of_somebody_elses_record_names_nothing(diary, make_user):
    theirs = happened(make_user(time_zone="UTC").id, "ill", "flu", ago(20), ago(18))
    ask, [miss] = page_reads.asked(diary.uid, ["sleep since my flu"])
    assert not ask.wants and miss["why"].startswith("No event")
    [result] = page_reads.answer(diary.uid, pieces.read_link(f"show=sleep~around:event-{theirs}", TODAY))["results"]
    assert result["says"] == ["This is not in the record."]


def test_a_reader_that_fails_leaves_its_name_and_the_other_answers(diary, monkeypatch):
    eat(diary, range(1, 40))
    uid = diary.save().uid

    def fails(m, want):
        raise RuntimeError("made up")
    monkeypatch.setitem(page_reads.readers(), "weekend-and-week", fails)
    ask, _ = page_reads.asked(uid, ["weekend against the week", "food"])
    first, second = page_reads.answer(uid, ask)["results"]
    assert first["show"] == "food~weekend-and-week" and pieces.FAILED in first["says"][0]
    assert second["says"] and pieces.FAILED not in second["says"][0]


def test_a_new_row_is_asked_linked_and_answered_with_nothing_else_changed(diary, monkeypatch):
    """The seam itself: what the next answers do."""
    row = pieces.Answer("double", lambda name, by: name == "food" and by == "double", "{}, doubled",
                        (re.compile(r"twice (?P<of>.+)"),), "double", over="4w")
    monkeypatch.setattr(pieces, "ANSWERS", (*pieces.ANSWERS, row))

    def double(m, want):
        name = pieces.link_name(replace(want, by=None))
        return [page_reads._read(m, pieces.link_name(want), (f"Doubled, {m.days} days: {2 * sum(m.figures(name).values())}.",),
                                 said=row.words.format("Food"))]
    monkeypatch.setitem(page_reads.readers(), "double", double)
    eat(diary, [1, 2], kcal=1000)
    uid = diary.save().uid
    ask, missed = page_reads.asked(uid, ["twice food"])
    assert not missed and pieces.period(ask) == "4w" and pieces.query(ask) == "show=food~double"
    assert page_reads.answer(uid, ask)["results"] == [
        {"show": "food~double", "says": ["Doubled, 28 days: 4000."]}]
