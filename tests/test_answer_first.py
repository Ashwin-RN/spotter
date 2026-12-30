"""An answer of its own is short, and what stands beside it is kept apart (contract figures-phase-3, 3e to 3g, and
figures-phase-2, 2h): on a page the
one is over the picture and the other folded under it, and an assistant gets both, the answer first. Every reader is held to
it, on the 12 made-up people. Made-up records in the switched stores. No network, no clock but the test's."""
import re
from datetime import datetime, timezone
from html import unescape

import pytest

from app import details, pieces, view_web
from app.services import page_reads
from tests.test_day_people import PEOPLE, nothing, steady
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures
from tests.test_spells import happened

SENTENCES, LETTERS = 3, 200  # an answer without its title, which a page has as its heading
OF = ("weight", "food", "sleep", "sets", "lift:back-squat")
SQUAT = "lift:back-squat"
# What asks for each reader. One that is added has no row here, and this file says so.
ASKED = {
    "usual-range": [f"{name}~usual-range" for name in OF[:3]], "rate": ["food~rate:-0.5", "food~rate:0.25", "food~rate:-3"],
    "weekend-and-week": ["food~weekend-and-week"], "per-kilo": ["protein~per-kilo", "protein~per-kilo:lunch", "lift:back-squat~per-kilo"],
    "per-beat": ["activity:run~per-beat"], "race": ["activity:run~race:10", "activity:run~race:42.2", "activity:run~race:3"],
    "around": [f"{name}~around:{{{of}}}" for name in OF for of in ("flu", "cut", "nights", "ahead")],
    "each": [f"{name}~each:{{{of}}}" for name in OF for of in ("flu", "cut", "match", "ahead")],
    "beside": [f"{name}~beside:{of}" for name in OF for of in ("{cut}.{old}", "{cut}.{old}.{bulk}", "{match}.{leeds}")],
    "level": [f"{name}~level" for name in ("weight", "waist", "lift:back-squat", "food")],
    "off": [f"{name}~{by}" for name in OF for by in ("off", "off:14d")], "quiet": [f"{name}~quiet" for name in OF],
    "times": [f"{name}~{by}" for name in OF for by in ("before", "on:2026-08-01.2026-08-31", "on:2026-12-16.2026-12-16")],
    "break": [f"{name}~break" for name in OF],
    "ahead": ["weight~at:70", "weight~to-2027-03-01", f"{SQUAT}~at:200", f"{SQUAT}~to-2027-03-01"],
    "load": ["workouts~load"], "grade": ["climbs~grade"], "never-done": ["climbs~never-done"], "days-since": ["workouts~days-since"],
    "due": ["workouts~due"],
    "by-label": ["activity:run~gear", "cardio~match", "cardio~result", "climbs~style", "workouts~gear", f"{SQUAT}~technique"],
    "first-last": [f"{SQUAT}~first-last", f"{SQUAT}~first-last:from-60kg", f"{SQUAT}~first-last:over-900kg", "workouts~first-last",
                   "sets~first-last", "activity:run~first-last:from-5km", "climbs~first-last", "food~first-last:over-2000kcal"],
    "weeks-kept": ["activity:run~weeks-kept", f"{SQUAT}~weeks-kept", "workouts~weeks-kept"],
    "inside": [f"{SQUAT}~inside"], "left-right": [f"{SQUAT}~left-right"], "reps-left": [f"{SQUAT}~reps-left"],
    "rest": [f"{SQUAT}~{by}" for by in ("rest", "rest:over-120", "rest:under-61")],
    "start": [f"{SQUAT}~{by}" for by in ("start", "start:over-12", "start:over-18:30")], "start-hours": ["workouts~start"],
    "length": ["workouts~length", "workouts~length:45"], "near-failure": ["sets~near-failure", "sets~near-failure:chest"],
    "next": [f"{SQUAT}~next", f"{SQUAT}~next:5"], "maintenance": ["food~maintenance"], "best-list": [f"{SQUAT}~best-list"], "to-eat": ["food~to-eat"]}


def lived(diary):
    """What happened to every one of them, and a run, a night and a tape now and then."""
    uid = diary.uid
    for n in range(0, 140):
        diary.measure(ago(n), "sleep_hours", 7 + n % 3 / 2)
        diary.measure(ago(n), "waist", 80 + n % 2) if n % 7 == 0 else None
        diary.cardio(ago(n), "Outdoor Run", 30, 5.5) if n % 9 == 0 else None
    diary.save()

    def event(name, word, first, last):
        return f"event-{happened(uid, name, word, ago(first), None if last is None else ago(last))}"
    [event("race", "Match", n, n) for n in range(8, 408, 10)]
    [event("ill", "flu", n, n - 4) for n in (190, 120)]
    return {"flu": event("ill", "flu", 34, 30), "cut": event("block", "cut", 45, 20), "old": event("block", "cut", 100, 70),
            "bulk": event("block", "lean bulk", 160, 130), "nights": event("routine", "night shifts", 24, None),
            "match": event("race", "Match", 7, 7), "leeds": event("race", "Leeds", 90, 90), "ahead": event("race", "York", -30, -30)}


def answers(uid, name):
    ask = pieces.read_link(f"show={name}", DAY)
    assert ask is not None and pieces.query(ask) == f"show={name}", name
    return ask, page_reads._open(uid, lambda s, user, today: page_reads._gather(page_reads._Moment(s, user, ask, today), False))


def test_every_reader_of_these_modules_is_asked():
    assert set(ASKED) == set(page_reads.readers())


@pytest.mark.parametrize("who", PEOPLE, ids=lambda who: who.__name__)
def test_every_answer_is_at_most_3_short_sentences_and_loses_nothing(diary, who):
    who(diary)
    steady(diary) if who is not nothing else diary.save()
    of = lived(diary) if who is not nothing else dict.fromkeys(
        ("flu", "cut", "old", "bulk", "nights", "match", "leeds", "ahead"), f"event-{happened(diary.uid, 'ill', 'flu', ago(34), ago(30))}")
    seen = 0
    for name in (row.format(**of) for rows in ASKED.values() for row in rows):
        if pieces.read_link(f"show={name}", DAY) is None or len({*re.findall(r"event-\d+", name)}) < name.count("event-"):
            continue  # the same spell twice is no link
        ask, [(_, _, [read, *halves])] = answers(diary.uid, name)
        said = view_web._unnamed(read.said, " ".join(read.says))
        assert said and len(re.findall(r"\.(?= |$)", said)) <= SENTENCES and len(said) <= LETTERS, (name, len(said), said)
        whole = page_reads.lines(read, DAY, points=False)
        assert whole[:len(read.says)] == read.says and whole[len(read.says):] == read.rest, name  # and no row has more to say
        assert len({*whole}) == len(whole) and not [half for half in halves if half.says or half.rest], name
        assert sum(x.startswith("Also in those days") for x in whole) <= 1, name
        seen += 1
    assert seen > 40 or who is nothing


def test_a_page_has_the_answer_over_the_picture_and_the_rest_folded_under_it(site):
    client, diary = site[0], Diary(site[2])
    for n in range(1, 100):
        diary.weigh(ago(n), 80 if n > 34 else 82)
    diary.save()
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    happened(diary.uid, "block", "cut", ago(40), ago(20))
    show = f"weight~around:event-{flu}"
    ask, [(_, _, [read])] = answers(diary.uid, show)
    page = unescape(client.get(f"/view?show={show}").text).replace("\u00a0", " ")
    lead, picture, fold = page.index('<p class="lead">'), page.index("<svg", page.index('<p class="lead">')), page.index(
        "<summary>More about this answer</summary>")
    assert lead < picture < fold and page.count("More about") == 1
    over = page[lead:picture]
    assert "13 to 17 Nov: 2 kg higher after than before." in over and read.says[-1] in over
    assert read.rest and all(x in page[fold:] and x not in over for x in read.rest)


def test_two_answers_on_a_page_say_whose_each_fold_is(site):
    client, diary = site[0], Diary(site[2])
    for n in range(1, 60):
        diary.weigh(ago(n), 80 + n % 3), diary.eat(ago(n), 2000 + n)
    diary.save()
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    page = unescape(client.get(f"/view?show=weight~around:event-{flu},food~around:event-{flu}").text)
    for name in ("weight", "food"):
        assert all(x.replace(" ", "") in page.replace("\u00a0", "").replace(" ", "") for x in answers(
            diary.uid, f"{name}~around:event-{flu}")[1][0][2][0].rest)


# ---------------------------------------------------------------- the details and labels, on a record that has them

def detailed(diary, n):
    """Half a year of squats, runs and climbs with something said of most, and a week in 4 of which nobody spoke."""
    for back in range(n, 0, -1):
        if back // 7 % 4 == 3:
            continue
        if back % 2:
            row = diary.lift(ago(back), *[("Back Squat", 60 + (n - back) // 7 * 2.5 + (2.5 if back % 4 == 1 else 0), 5 + at % 3)
                                          for at in range(6)], ("Bench Press", 80, 5))
            for at, one in enumerate(row.sets[:6]):
                one.details = details.dump([
                    {"warm_up": True}, {"side": "left", "reps_left": 2, "rest_s": 60}, {"side": "right", "reps_left": 1, "rest_s": 180},
                    {"side": "left", "rest_s": 60, "technique": ["paused"]}, {"side": "right", "rest_s": 180}, {}][at])
            row.details = details.dump({"effort": 7, "minutes": 40 + back % 9, "gear": ["belt"]})
            row.zone, row.occurred_at = "UTC", datetime(2026, 12, 1, 18 if back % 4 == 1 else 7, tzinfo=timezone.utc)
        if back % 3 == 0:
            diary.cardio(ago(back), "Outdoor Run", 30, 5 + back % 5)
            diary.rows[-1].details = details.dump({"effort": 6, "gear": ["blue shoes" if back % 2 else "old shoes"]})
        if back % 5 == 0:
            diary.climb(ago(back), f"V{back % 7}", "V", 1 + back % 3, back % 3 == 0)
            diary.rows[-1].details = details.dump({"climb": [f"Line {back}"], "style": ["slab"]})
        diary.eat(ago(back), 1900 + back % 5 * 100)
        diary.weigh(ago(back), 80 - (n - back) / 60)
    return diary.save().uid


NEW = ("times", "break", "ahead", "load", "grade", "never-done", "days-since", "by-label", "first-last", "weeks-kept", "inside",
       "left-right", "reps-left", "rest", "start", "start-hours", "length", "near-failure", "next")


@pytest.mark.parametrize("days", [3, 25, 180])
def test_the_answer_is_short_where_much_is_said_and_every_row_has_its_line_in_the_rest(diary, days):
    uid = detailed(diary, days)
    for name in (name for reader in NEW for name in ASKED[reader]):
        ask, [(_, _, [read, *halves])] = answers(uid, name)
        said = view_web._unnamed(read.said, " ".join(read.says))
        assert said and len(re.findall(r"[.?](?= |$)", said)) <= SENTENCES and len(said) <= LETTERS, (name, len(said), said)
        whole = page_reads.lines(read, DAY, points=False)
        assert whole == (*read.says, *read.rest) and len({*whole}) == len(whole), name
        assert not [half for half in halves if half.says or half.rest], name
        assert all(row["text"] in " ".join(whole) for row in read.groups or ()), name


def test_how_many_are_not_known_stands_first_and_which_in_the_rest(diary):
    for n in (10, 17, 31):  # weeks of 7 Dec, 30 Nov and 16 Nov
        diary.cardio(ago(n), "Outdoor Run", 30, 5)
    uid = diary.save().uid
    [(_, _, [kept])] = answers(uid, "activity:run~weeks-kept")[1]
    assert kept.says[1] == "Of the last 4, none without it and 1 not known."
    assert kept.rest == ("Weeks with running, Monday to Sunday: 3 in a row since Mon 16 Nov, 3 of 4 weeks since the first.",
                         "Of the last 4, nobody spoke for 7 days of the week not known: 23 to 29 Nov.")
    [(_, _, [last])] = answers(uid, "activity:run~first-last")[1]
    assert last.says[1:] == ("Nobody said what was done on 9 days of the 10 since.",)
    assert last.rest == ("Nobody spoke for 8 to 16 Dec.",)


def test_the_days_since_each_muscle_are_rows_beside_those_of_each_lift(diary):
    uid = detailed(diary, 25)
    [(_, _, [muscles])] = answers(uid, "muscles~days-since")[1]
    assert {"Quadriceps", "Chest"} <= {row["said"] for row in muscles.groups}
    [(_, _, [lifts, worked])] = answers(uid, "workouts~days-since")[1]
    assert not {"Quadriceps", "Chest"} & {row["said"] for row in lifts.groups} and worked.groups == muscles.groups


def test_two_sides_are_told_by_the_claim_and_the_figure_of_each_is_in_the_rest(diary):
    [(_, _, [read])] = answers(detailed(diary, 180), f"{SQUAT}~start:over-12")[1]
    assert read.says[0].startswith("Back Squat by when the workout began: ") and "begun at 12:00 or earlier" not in read.says[0]
    assert re.match(r"Back Squat, estimated max: [\d.]+ kg on \d+ workouts begun after 12:00, and [\d.]+ kg on", read.rest[0])


def test_a_time_against_another_says_how_far_apart_first_and_each_figure_in_the_rest(diary):
    for n in range(1, 47):
        diary.eat(ago(n), 2000 if n < 17 else 2500)
    uid = diary.save().uid
    read = answers(uid, "food~on:2026-11-01.2026-11-30&over=2026-12-01")[1][0][2][0]
    assert read.says == ("Food against 1 to 30 Nov: 500 kcal lower than from 1 to 30 Nov.", page_reads.ONE_SPELL)
    assert read.rest == ("Food: 2,000 kcal on 16 of 17 days from 1 to 17 Dec, 2,500 kcal on 30 days from 1 to 30 Nov.",)


def test_first_is_as_much_as_fits_in_the_order_it_is_needed():
    assert page_reads._first("Bench", ["Bench: one.", "", "Two. Three.", "Four."]) == (["Bench: one.", "Two. Three."], ["Four."])
    assert page_reads._first("Bench", ["Bench: one.", "Two. Three. Four.", "Five."]) == (["Bench: one."], ["Two. Three. Four.", "Five."])
    long = "x" * 195 + "."
    assert page_reads._first("Bench", ["Bench: one.", long, "Two."]) == (["Bench: one."], [long, "Two."])


# ---------------------------------------------------------------- spells that start on one day

def test_spells_of_one_day_have_the_same_weeks_and_that_is_what_is_said(diary):
    for n in range(1, 120):
        diary.weigh(ago(n), 80 if n > 50 else 78)
    uid = diary.save().uid
    cut, nights, old = (f"event-{happened(uid, name, word, ago(first), ago(last))}" for name, word, first, last in (
        ("block", "cut", 40, 10), ("routine", "night shifts", 40, 12), ("block", "bulk", 110, 80)))
    [(_, _, [two])] = answers(uid, f"weight~beside:{cut}.{nights}")[1]
    assert two.says[0] == ("Weight side by side: Block: cut and Routine: night shifts have the same weeks, from 7 Nov, so the record "
                           "can not tell them apart.")
    assert not any("A change counts" in text for text in two.says)
    [(_, _, [three])] = answers(uid, f"weight~beside:{cut}.{nights}.{old}")[1]
    assert three.says[0] == "Weight side by side: 2 kg lower from 7 Nov than from 29 Aug."
    assert three.rest[0] == (
        "Block: cut and Routine: night shifts have the same weeks, from 7 Nov, so the record can not tell them apart.")
