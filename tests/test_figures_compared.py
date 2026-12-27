"""X by Y once a day with nothing logged is never taken for a day without (the figures rebuild, pieces 1c and 1d): the four
groups of days, what may be claimed and when, X some time after Y, and the picture of the days. Made-up records in the
switched stores, and made-up words for what a person said of a day. No network, no clock but the test's."""
import random
import re
import xml.etree.ElementTree as ET
from datetime import timedelta
from fractions import Fraction

import pytest

from app import chance, charts, db, pieces
from app.models import User
from app.services import compare, days, page_reads
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures

SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture
def said(monkeypatch):
    """What the person said of their days, as the store of it will give it: said(training={day: word}, food={day: word})."""
    held: dict = {}

    def read(s, user_id, first, last, today=None):
        return {subject: {d: word for d, word in told.items() if first <= d <= last} for subject, told in held.items()}
    monkeypatch.setattr(days, "said", read)
    return lambda **told: held.update(told)


def sides(uid, measure, by, first=ago(83), last=DAY):
    with db.new_session() as s:
        return compare.sides(s, s.get(User, uid), measure, by, first, last, today=DAY)


def counts(uid, measure, by, first=ago(83), last=DAY):
    """{group: (its days, those with a figure)}."""
    return {g["key"]: (g["days"], g["days_with"]) for g in sides(uid, measure, by, first, last)["groups"]}


def says(uid, *show, over=None, on=None):
    wanted, missed = page_reads.asked(uid, list(show), over, on)
    assert not missed, missed
    return [r["says"] for r in page_reads.answer(uid, wanted)["results"]]


def groups(uid, show, over=None):
    """The picture's rows."""
    wanted, _ = page_reads.asked(uid, [show], over, None)
    return [r for d in page_reads.read(uid, wanted, page=True)[2] for r in d.data if r.groups][0]


def alternating(diary, said, n=60, gap=300, rest="rest", kcal=2000):
    """Bench every second day with more food on it; the days between are said to be rest. A little wobble of its own."""
    for d in range(n):
        if d % 2 == 0:
            diary.lift(ago(d), ("Bench Press", 60, 5))
        diary.eat(ago(d), kcal + (gap if d % 2 == 0 else 0) + d % 5)
    diary.save()
    said(training={ago(d): rest for d in range(n) if d % 2})


# ================================================================ the four groups

def test_a_day_is_with_known_to_be_without_other_training_or_nobody_spoke_for(diary, said):
    diary.lift(ago(0), ("Bench Press", 60, 5))
    diary.cardio(ago(1), "Outdoor Run", 30)
    diary.climb(ago(2), "V4")
    for n in range(10):
        diary.eat(ago(n), 2000)
    diary.save()
    said(training={ago(3): "rest", ago(4): "missed", ago(5): "trained", ago(1): "rest"})
    week = ago(9)
    assert counts(diary.uid, "food", "workouts", week) == {
        "with": (2, 1), "without": (2, 2), "other": (2, 2), "unknown": (4, 4)}  # trained is a workout; a run on a rest day is other
    assert counts(diary.uid, "food", "lift:bench-press", week) == {
        "with": (1, 0), "without": (2, 2), "other": (2, 2), "unknown": (5, 5)}  # trained: not known whether it was the bench
    assert counts(diary.uid, "food", "activity:run", week) == {
        "with": (1, 1), "without": (2, 2), "other": (2, 1), "unknown": (5, 5)}  # trained: not known whether it was a run


def test_a_new_best_is_known_not_to_be_on_a_day_of_lifting_with_none(diary):
    for n, kg in ((9, 60), (6, 70), (3, 65)):
        diary.lift(ago(n), ("Bench Press", kg, 5))
    diary.cardio(ago(1), "Outdoor Run", 30)
    diary.eat(ago(6), 2000)
    diary.save()
    assert counts(diary.uid, "food", "bests", ago(9)) == {"with": (1, 1), "without": (2, 0), "other": (1, 0), "unknown": (6, 0)}


def test_every_day_is_in_one_group_and_its_words_say_all_four(diary, said):
    alternating(diary, said, 40)
    diary.cardio(ago(50), "Outdoor Run", 30)
    diary.save()
    [one] = says(diary.uid, "food by workouts")
    assert any("Food by workouts, of 84 days: 20 with it, 20 known to be without, 1 with other training, 43 nobody spoke for." in x
               for x in one)


# ================================================================ what the days are enough for

def test_a_clear_difference_is_said_with_no_cause(diary, said):
    alternating(diary, said)
    [one] = says(diary.uid, "food by workouts")
    assert one[0] == "Food: 2,302 kcal on 29 days with a workout, 2,002 kcal on 30 days without, 25 Sep to 17 Dec."
    assert "Food tends to be higher on days with a workout. The record does not say why." in one[1]
    [other] = says(diary.uid, "workouts by food")
    assert sum("tends to be" in x for x in other) == 1  # one claim, whichever way it is asked


def test_a_lower_one_and_none_at_all(diary, said):
    alternating(diary, said, gap=-300)
    assert "Food tends to be lower on days with a workout." in " ".join(says(diary.uid, "food by workouts")[0])
    assert "tends" not in " ".join(says(diary.uid, "food by weekend")[0])


def test_a_difference_too_small_to_matter_is_said_to_be_small(diary, said):
    """90 kcal apart on every day, so by the arithmetic it is clear; the least that matters is 100."""
    alternating(diary, said, gap=90)
    text = " ".join(says(diary.uid, "food by workouts")[0])
    assert "A clear difference, but a small one: 90 kcal, under the 100 kcal that counts." in text and "tends" not in text


@pytest.mark.parametrize("n, words, average", [(9, "too few days to average, which takes 5 a side: 4 days with a workout, 4 days without", False),
                                               (13, "Too few days to tell.", True), (21, "tends to be higher", True)])
def test_4_6_and_10_days_a_side(diary, said, n, words, average):
    """Today is one of the n, and on no side: its food is not over yet."""
    alternating(diary, said, n)
    [one] = says(diary.uid, "food by workouts")
    text = " ".join(one)
    assert words in text and (" kcal on " in one[0]) == average
    assert ("tends" in text) == (n == 21)
    assert all((g["value"] is not None) == average for g in groups(diary.uid, "food by workouts").groups)


def test_two_long_spells_are_too_few_to_tell(diary, said):
    """15 days of training, then 15 of rest: enough days, and one spell of each."""
    for d in range(30):
        if d < 15:
            diary.lift(ago(d), ("Bench Press", 60, 5))
        diary.eat(ago(d), 2300 if d < 15 else 2000)
    diary.save()
    said(training={ago(d): "rest" for d in range(15, 30)})
    text = " ".join(says(diary.uid, "food by workouts")[0])
    assert "Too few days to tell." in text and "tends" not in text


def test_with_no_rest_day_named_there_is_no_claim_and_what_would_settle_it(diary):
    for d in range(60):
        if d % 2 == 0:
            diary.lift(ago(d), ("Bench Press", 60, 5))
        diary.eat(ago(d), 2300 if d % 2 == 0 else 2000)
    diary.save()
    [one] = says(diary.uid, "food by workouts")
    assert one[0].startswith("Food: 2,300 kcal on 29 days with a workout, 2,000 kcal on 30 days with none logged, ")
    assert "Naming the rest days would settle it." in one[1] and "tends" not in " ".join(one)


def test_a_thing_with_no_least_change_has_no_claim(diary, said):
    for d in range(40):
        if d % 2 == 0:
            diary.lift(ago(d), ("Bench Press", 60, 5))
        diary.measure(ago(d), "water_ml", 3000 if d % 2 == 0 else 1000)
    diary.save()
    said(training={ago(d): "rest" for d in range(40) if d % 2})
    text = " ".join(says(diary.uid, "water by workouts")[0])
    assert "no least difference that matters" in text and "tends" not in text


def test_the_way_round_with_days_enough_carries_the_claim(diary):
    """No rest day is named, so the nights can not be set against the bench. The bench can, by its nights."""
    r = random.Random(2)
    for d in range(80):
        good = r.random() < .5
        diary.measure(ago(d), "sleep_hours", 8 if good else 6)
        if d % 2 == 0:
            diary.lift(ago(d), ("Bench Press", 80 if good else 70, 5))
    diary.save()
    for show in ("bench by sleep", "sleep by bench"):
        text = " ".join(says(diary.uid, show)[0])
        assert text.count("tends to be") == 1, text
        assert "Bench Press, estimated max tends to be higher on days after 8 hours of sleep or more." in text


def test_food_leaves_out_the_days_that_may_not_be_whole_and_says_how_many(diary, said):
    alternating(diary, said, 40)
    diary.eat(ago(41), 300)
    diary.save()
    said(food={ago(0): "part", ago(41): "part", ago(43): "nothing"})
    whole = sides(diary.uid, "food", "workouts")
    assert whole["left_out"] == 1 and whole["today"] is True and sum(g["days_with"] for g in whole["groups"]) == 40  # 39 logged and one of nothing eaten
    assert min(v for g in whole["groups"] for _, v in g["points"]) == 0
    assert "Food by workouts leaves out 1 day of food that may not be whole." in says(diary.uid, "food by workouts")[0]
    assert "Food leaves out 1 day of food that may not be whole." in says(diary.uid, "food")[0]
    assert "over 40 logged days" in says(diary.uid, "food")[0][0]
    other = says(diary.uid, "workouts by food")[0]
    assert sum("may not be whole" in x for x in other) == 1 and not any("no food logged" in x for x in other)


def test_a_weekday_of_under_5_days_has_no_average(diary):
    for n in range(28):
        diary.eat(ago(n), 2000)
    diary.save()
    assert "Monday: too few days to average, 4 days" in " ".join(says(diary.uid, "food by weekday")[0])
    assert {g["value"] for g in groups(diary.uid, "food by weekday").groups} == {None}
    for n in range(28, 35):
        diary.eat(ago(n), 2000)
    diary.save()
    assert "Monday: 2,000 kcal on 5 days" in " ".join(says(diary.uid, "food by weekday")[0])


# ================================================================ X some time after Y

@pytest.mark.parametrize("text, link", [
    ("food the day after a workout", "food~workouts:day-after"), ("food the day after bench", "food~lift:bench-press:day-after"),
    ("sleep two days after a run", "sleep~activity:run:two-days-after"), ("sleep 2 days after bench", "sleep~lift:bench-press:two-days-after"),
    ("bench at the next session after a run", "lift:bench-press~activity:run:next-session"),
    ("bench the day after sleep", "lift:bench-press~sleep:day-after"), ("food~workouts:day-after", "food~workouts:day-after")])
def test_it_is_read_in_words_and_in_a_link(diary, text, link):
    diary.lift(ago(1), ("Bench Press", 60, 5))
    diary.cardio(ago(2), "Outdoor Run", 30)
    diary.save()
    wanted, missed = page_reads.asked(diary.uid, [text])
    assert not missed and [pieces.link_name(w) for w in wanted.wants] == [link]
    assert pieces.read_link(pieces.query(wanted), DAY) == wanted


@pytest.mark.parametrize("text", ["food the day after monday", "food the day after food", "steps at the next session after bench",
                                  "food~weekend:day-after", "food~meal:day-after", "food~workouts:year-after"])
def test_what_has_no_day_after_is_refused(diary, text):
    diary.lift(ago(1), ("Bench Press", 60, 5))
    diary.save()
    out = page_reads.asked(diary.uid, [text])
    assert not any(w.by for w in out[0].wants) or text == "food the day after monday" and out[0].wants[0].by is None


@pytest.mark.parametrize("by, lag", [("workouts:day-after", 1), ("workouts:two-days-after", 2)])
def test_a_day_goes_by_what_was_so_many_days_before(diary, said, by, lag):
    diary.lift(ago(5), ("Bench Press", 60, 5))
    diary.lift(ago(9 + lag), ("Bench Press", 60, 5))  # before the period, for the first day of it
    for n in range(10):
        diary.eat(ago(n), 1000 + n)
    diary.save()
    said(training={ago(4): "rest"})
    held = {g["key"]: [d for d, _ in g["points"]] for g in sides(diary.uid, "food", by, ago(9))["groups"]}
    assert held["with"] == [ago(9), ago(5 - lag)] and held["without"] == [ago(4 - lag)]
    assert sum(g["days"] for g in sides(diary.uid, "food", by, ago(9))["groups"]) == 10


def test_a_number_some_days_before_is_set_against_the_day(diary):
    for n in range(10):
        diary.measure(ago(n), "sleep_hours", 8 if n % 2 else 6)
        diary.lift(ago(n), ("Bench Press", 60 + n % 2 * 10, 1))
    diary.save()
    same, after = (sides(diary.uid, "lift:bench-press", by, ago(9))["groups"] for by in ("sleep", "sleep:day-after"))
    assert [g["average"] for g in same] == [70, 60] and [g["average"] for g in after] == [60, 70]


def test_the_next_session_goes_by_all_since_the_one_before(diary, said):
    for n in (20, 15, 10, 5, 0):
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.cardio(ago(12), "Outdoor Run", 30)  # between the second and the third
    diary.cardio(ago(5), "Outdoor Run", 30)   # on the day of the fourth: before the fifth
    diary.save()
    by = "activity:run:next-session"
    assert counts(diary.uid, "lift:bench-press", by) == {"with": (2, 2), "without": (0, 0), "other": (0, 0), "unknown": (3, 3)}
    assert "of 5 days: 2 with it" in " ".join(says(diary.uid, "bench at the next session after a run")[0])


# ================================================================ the proof on food, with a fixed seed

@pytest.mark.parametrize("forgotten", [0, .1, .3, .5])
def test_the_gap_found_is_the_true_one_however_many_workouts_were_not_logged(diary, said, forgotten):
    """300 kcal more on each day trained, over 1,500 days: with 7 of 10 rest days named the gap is 285 to 315, and with none
    named there is no claim at all."""
    r, rest = random.Random(41), {}
    for d in range(1500):
        trained = r.random() < .45
        if trained and r.random() >= forgotten:
            diary.lift(ago(d), ("Bench Press", 60, 5))
        elif not trained and r.random() < .7:
            rest[ago(d)] = "rest"
        diary.eat(ago(d), round(2100 + 300 * trained + r.gauss(0, 120)))
    diary.save()
    said(training=rest)
    two = {g["key"]: g["average"] for g in sides(diary.uid, "food", "workouts", ago(1499))["groups"]}
    assert 285 <= two["with"] - two["without"] <= 315
    assert "Food tends to be higher on days with a workout." in " ".join(says(diary.uid, "food by workouts", over="all")[0])
    said(training={})
    text = " ".join(says(diary.uid, "food by workouts", over="all")[0])
    assert "No claim" in text and "tend" not in text and "clear difference" not in text


# ================================================================ the picture

def drawn(item, small=None):
    return ET.fromstring(f"<div>{charts.bars_svg(item, 'Food by workouts', small)}</div>".replace("\u00a0", " "))


def by_class(root, name):
    return [el for el in root.iter() if name in (el.get("class") or "").split()]


def rows_of(n, seed=1, spread=250, name="Days with a workout"):
    r = random.Random(seed)
    points = [(DAY - timedelta(days=d), v := round(2000 + r.gauss(0, spread)), f"{v:,} kcal") for d in range(n)]
    average = sum(p[1] for p in points) / n if n else None
    return {"key": name, "said": name, "value": average, "words": f"{average:,.0f} kcal" if n else "none", "days": n, "points": points}


@pytest.mark.parametrize("n", [1, 5, 84, 3650])
def test_no_two_dots_of_a_row_touch_at_phone_width_and_none_is_outside(n):
    """Dots are 5 px wide on a column of 288 px, where 1,000 of the drawing's units are 288 px."""
    name = "Romanian Deadlift With A Pause At The Top"[:40]
    root = drawn([rows_of(n, name=name), rows_of(max(1, n // 2), 2)])
    lists = by_class(root, "bar-dots")
    assert len(lists) == 2 and all(int(el.get("height")) <= 72 for el in lists)
    for svg in lists:
        height = int(svg.get("height"))
        at = [(float(x), float(y)) for x, y in re.findall(r"M([\d.]+) ([\d.]+)h", by_class(svg, "bar-dot")[0].get("d"))]
        px = sorted((round(x * .288, 2), y) for x, y in at)
        assert len(set(px)) == len(px)
        assert all(abs(a[0] - b[0]) >= 5 or abs(a[1] - b[1]) >= 5 for i, a in enumerate(px) for b in px[i + 1:i + 60])
        assert all(2.5 <= x <= 285.5 and 2.5 <= y <= height - 2.5 for x, y in px)
        assert not list(svg.iter(f"{SVG}text"))  # the words are HTML beside it, so a long name wraps
    assert by_class(root, "bar-name")[0].text == name
    note = by_class(root, "bar-note")[0].text
    assert ("One dot is one day" in note) == (n < 3650) and "lowest" in note or n == 1


def test_the_average_stands_where_its_figure_is_on_the_one_scale():
    def row(name, *values):
        return {"key": name, "said": name, "value": sum(values) / len(values), "words": "x", "days": len(values),
                "points": [(DAY, v, f"{v} kcal") for v in values]}
    root = drawn([row("a", 0, 100), row("b", 25, 25)])
    at = [float(re.match(r"M([\d.]+) ", el.get("d"))[1]) for el in by_class(root, "bar-average")]
    room = charts.STRIP_W - 2 * charts.STRIP_IN
    assert at == [pytest.approx(charts.STRIP_IN + share * room, abs=.01) for share in (.5, .25)]


def test_a_small_wobble_is_not_drawn_wide():
    points = [(DAY, 80 + n / 100, f"{80 + n / 100} kg") for n in range(11)]
    root = drawn([{"key": "a", "said": "a", "value": 80.05, "words": "80.05 kg", "days": 11, "points": points}], .4)
    xs = [float(x) for x in re.findall(r"M([\d.]+) ", by_class(root, "bar-dot")[0].get("d"))]
    assert max(xs) - min(xs) < 100


def test_the_page_draws_a_dot_a_day_and_the_answer_says_the_same_averages(diary, said):
    alternating(diary, said, 40)
    read = groups(diary.uid, "food by workouts")
    assert [len(g["points"]) for g in read.groups] == [19, 20] == [g["days"] for g in read.groups]
    assert all(g["text"] in says(diary.uid, "food by workouts")[0][0] for g in read.groups)
    assert [Fraction(sum(p[1] for p in g["points"]), n) for g, n in zip(read.groups, (19, 20))] == pytest.approx(
        [g["value"] for g in read.groups], abs=.5)


def test_the_least_changes_are_the_contracts():
    held = {"food": 100, "calories": 100, "protein": 10, "sleep": .5, "steps": 1000, "resting-heart-rate": 3, "waist": 1,
            "weight": .4, "lift:bench-press": 3.2, "volume": 8, "cardio": 8, "activity:run": 8}
    assert {name: float(chance.small(name, 80)) for name in held} == held
    assert [chance.small(name, 80) for name in ("carbs", "fat", "water", "workouts", "climbs", "bests", "sets")] == [None] * 7
    assert (chance.SHOWN, chance.JUDGED, chance.SPELLS, chance.SMALL_SETS, charts.LEAST_CHANGES) == (5, 10, 4, 2, 4)
