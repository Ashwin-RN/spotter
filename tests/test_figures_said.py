"""The words of the figures are rules (the figures rebuild, pieces 1p and 1q): a workout with no details is spoken of under a
line of anything it may have held, a stretch with none has one count, a mark of a line has a figure or why it has none, a verb
goes by the thing's own row, and a sentence is written once by the one that knows what differs. Made-up records in the switched
stores. No network, no clock but the test's: today is Thursday 17 December 2026."""
import inspect
import re
from datetime import date, timedelta

import pytest

from app import charts, day_rules, db, finish, pieces, view_web
from app.models import User
from app.services import compare, goals, page_reads
from evals import judge
from tests.test_figures_compared import said, says  # noqa: F401 - said is a fixture
from tests.test_days_that_count import send, told as log_days  # noqa: F401 - send is a fixture
from tests.test_figures_weeks import by_class, heights, reads, strips
from tests.test_pages_text import parse
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_review import figures, opened  # noqa: F401 - figures is a fixture
from tests.test_rebirth_memory import DAY, person, site  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

FIRST = ago(83)
NARROW = ["running", "cardio", "climbs", "sets", "volume", "back squat", "area:thighs", "muscles", "progress"]
BROAD = ["workouts", "food", "sleep", "weight", "goals", "body", "days said"]


def day(week: int, n: int) -> date:
    """The nth day of a week of the 12, both counted from 0."""
    return FIRST + timedelta(days=7 * week + n)


def every_week(diary, weeks=range(12)):
    """A run, a squat session and a climb in each of these weeks, on 3 days of it, with food and sleep."""
    for week in weeks:
        diary.cardio(day(week, 0), "Outdoor Run", 60)
        diary.lift(day(week, 2), ("Back Squat", 100, 5), ("Back Squat", 100, 5))
        diary.climb(day(week, 4), "V4")
        diary.eat(day(week, 0), 2000)
        diary.measure(day(week, 0), "sleep_hours", 7)
        diary.weigh(day(week, 0), 80)
    diary.save()


def told(uid, *show, over="12w", on=None) -> list[str]:
    """Every sentence of an answer on a workout with no details."""
    return [x for held in says(uid, *show, over=over, on=on) for x in held if "no details" in x]


def uncounted(n: int) -> str:
    return f"Not counted: {n} {'workout' if n == 1 else 'workouts'} with no details."


# ================================================================ the workouts with no details

@pytest.mark.parametrize("show", NARROW)
def test_an_answer_says_how_many_workouts_of_its_days_have_no_details(diary, said, show):
    every_week(diary)
    said(training={day(week, 6): "trained" for week in (2, 4, 6, 8)})
    assert told(diary.uid, show) == [uncounted(4)]


@pytest.mark.parametrize("show", NARROW)
def test_it_says_so_with_none_of_the_thing_in_those_days_too(diary, said, show):
    every_week(diary, range(6))
    said(training={day(3, 6): "trained", day(9, 6): "trained", day(11, 2): "trained"})
    [held] = says(diary.uid, show, over="4w")
    assert re.search("none|no sets|nothing logged|last done on 1 Nov", held[0], re.I), held[0]
    assert told(diary.uid, show, over="4w") == [uncounted(2)]
    assert told(diary.uid, show, over=None, on=(day(6, 0), day(8, 6))) == []  # and nothing where those days hold none


@pytest.mark.parametrize("over, n", [("4w", 2), ("12w", 3), ("all", 4)])
@pytest.mark.parametrize("show", NARROW)
def test_it_says_so_of_a_thing_never_logged_at_all(diary, said, show, over, n):
    diary.weigh(day(1, 0), 80)
    diary.save()
    said(training={FIRST - timedelta(days=9): "trained", **{day(week, 6): "trained" for week in (3, 9, 10)}})
    [held] = says(diary.uid, show, over=over)
    assert re.search(r"\bno\b.* logged yet|nothing logged|none of it logged", held[0], re.I), held[0]
    assert held[1:] == [uncounted(n)]


def test_a_thing_never_logged_still_has_its_name_before_it(diary, said):
    diary.weigh(day(1, 0), 80)
    diary.save()
    said(training={day(9, 6): "trained"})
    assert says(diary.uid, "back squat")[0] == ["Back Squat: No sets of it logged yet.", uncounted(1)]


@pytest.mark.parametrize("show", BROAD)
def test_what_no_workout_holds_and_workouts_themselves_have_no_such_sentence(diary, said, show):
    diary.weigh(day(1, 0), 80)
    diary.save()
    said(training={day(week, 6): "trained" for week in (2, 4, 6, 8)})
    assert told(diary.uid, show) == []
    if show != "body":  # it shows the sets of each muscle, once there are any
        every_week(diary)
        assert told(diary.uid, show) == []


@pytest.mark.parametrize("show", ["food by running", "running by sleep", "sleep by back squat", "food by bests", "food by sets",
                                  "climbs against the time before", "running since the break"])
def test_a_comparison_with_a_thing_that_was_never_logged_says_it_once(diary, said, show):
    for week in range(12):
        diary.eat(day(week, 0), 2000)
        diary.measure(day(week, 0), "sleep_hours", 7)
    diary.save()
    said(training={day(week, 6): "trained" for week in (2, 4)})
    assert len(told(diary.uid, show)) == 1


@pytest.mark.parametrize("show", ["food by sleep", "food by workouts", "sleep by food", "food against the time before",
                                  "steps by sets"])  # no steps were ever logged, and that is all it says
def test_a_comparison_of_what_no_workout_holds_says_nothing_of_it(diary, said, show):
    every_week(diary)
    said(training={day(week, 6): "trained" for week in (2, 4)})
    assert told(diary.uid, show) == []


@pytest.mark.parametrize("show, called", [("running", "Running"), ("climbs", "Climbs"), ("back squat", "Back Squat")])
def test_a_day_of_one_is_not_known_whether_or_not_the_thing_was_ever_logged(diary, said, show, called):
    diary.weigh(day(1, 0), 80)
    diary.save()
    said(training={DAY: "trained"})
    day_of_it = {"running": "running 2026-12-11", "climbs": "climbs 2026-12-15", "back squat": "back squat 2026-12-13"}[show]
    unknown = [[f"{called}: not known on Thu 17 Dec, a day of training said with no details."]]
    assert says(diary.uid, show, on=(DAY, DAY)) == unknown and told(diary.uid, show, over=None, on=(ago(1), ago(1))) == []
    every_week(diary, range(4))
    assert says(diary.uid, show, on=(DAY, DAY)) == unknown
    assert len(told(diary.uid, "area:thighs", show, over=None, on=(DAY, DAY))) == 1
    every_week(diary, [11])
    assert told(diary.uid, day_of_it, over=None) == []  # that day alone was asked about, and it is known


def test_with_the_days_trained_unread_a_lift_is_still_answered(diary, monkeypatch):
    every_week(diary)

    def broken(*sent, **named):
        raise RuntimeError("the days trained cannot be read")
    monkeypatch.setattr(page_reads.days, "trained", broken)
    [held] = says(diary.uid, "back squat")
    assert held[0].startswith("Back Squat: its best has not changed since 27 Sep. ")  # how it went comes first, and its figures after it
    assert "Back Squat: estimated max 116.7 kg, no change, 12 sessions so far." in held[0]
    assert not any("could not be read" in x or "details" in x for x in held)


def test_what_may_have_been_done_on_a_day_of_no_known_kind_goes_by_the_row_of_the_thing(diary):
    trained = {DAY: frozenset(), ago(1): frozenset({"lift_session"}), ago(2): frozenset({"cardio_entry"})}
    with db.new_session() as s:
        user = s.get(User, diary.save().uid)
        unsure = {name: compare.unsure(name, trained, s, user, today=DAY) for name in (
            *(p.name for p in pieces.PIECES), "bests", "activity:run", "lift:back-squat", "calories")}
    vague = unsure["bests"]
    assert vague == {DAY}
    for piece in pieces.PIECES:
        assert unsure[piece.name] == (trained.keys() if piece.name == "effort-minutes" else  # nobody said an effort
                                      vague if pieces.in_sessions(piece) and piece.name != "workouts" else set())
    assert unsure["activity:run"] == unsure["lift:back-squat"] == vague
    assert unsure["calories"] == set()


def test_a_sentence_that_has_said_it_is_not_said_again(diary, said):
    every_week(diary, [week for week in range(12) if week not in (4, 8)])
    said(training={day(4, 6): "trained", day(8, 6): "trained"})
    [sentence] = told(diary.uid, "running")
    assert "60 min a week over 10 of 12 weeks, with training said with no details in the other 2" in sentence
    said(training={day(4, 6): "trained", day(8, 5): "trained", day(8, 6): "trained", day(9, 6): "trained"})
    sentence, note = told(diary.uid, "running")  # 3 of them in the 2 weeks the sentence speaks of, and 1 beside a run
    assert "no details in the other 2" in sentence and note == uncounted(1)


def test_each_is_spoken_of_once_in_an_answer(diary, said):
    every_week(diary)
    said(training={day(week, 6): "trained" for week in (2, 4, 6, 8)})
    assert told(diary.uid, "running", "back squat", "climbs") == told(diary.uid, "muscles", "area:thighs") == [uncounted(4)]
    assert told(diary.uid, "swimming", "running", "bench press") == [uncounted(4)]  # the first of them never logged
    for show in (["food by running"], ["climbs", "food by running"]):  # a sentence that says it is enough, wherever it stands
        compared = told(diary.uid, *show)
        assert len(compared) == 1 and "4 with training said with no details" in compared[0]


def test_a_comparison_of_two_times_has_said_it_too(diary, said):
    for week in range(12):
        diary.lift(day(week, 2), ("Back Squat", 100, 5))
        diary.cardio(day(week, 0), "Outdoor Run", 60) if week != 8 else None
    diary.save()
    said(training={day(8, 6): "trained", day(10, 6): "trained"})  # beside a squat both, and the first in a week with no run
    [sentence, note] = told(diary.uid, "running against the time before", "back squat", over="6w")
    assert "with training said with no details in 1 of 6 weeks" in sentence
    assert note == uncounted(1)


def test_the_days_it_counts_are_those_the_line_is_of(diary, said):
    diary.weigh(day(0, 0), 80)  # the record is older than its first squat
    every_week(diary, range(6, 12))
    said(training={day(2, 6): "trained", day(8, 6): "trained", DAY: "trained"})
    for show in ("back squat", "area:thighs"):
        assert told(diary.uid, show, over="all") == [uncounted(2)], show  # none before the first
    assert told(diary.uid, "back squat", over="12w") == [uncounted(3)]
    assert told(diary.uid, "back squat", over="2w") == [uncounted(1)]
    diary.climb(day(1, 0), "V4")
    diary.save()
    assert told(diary.uid, "back squat", "climbs", over="all") == [uncounted(3)]  # of all of them, in 1 sentence


def test_the_page_has_it_under_the_line(figures, said):
    d = Diary(figures.uid)
    every_week(d)
    said(training={day(week, 6): "trained" for week in (2, 4, 6, 8)})
    assert figures.page("show=lift:back-squat&over=12w").count(uncounted(4)) == 1
    assert "no details" not in figures.page("show=food&over=12w")


def test_the_page_has_it_with_the_sentence_where_no_line_is_drawn(figures, said):
    d = Diary(figures.uid)
    d.lift(day(10, 0), ("Bench Press", 60, 5))  # 1 session is a sentence and no line, and so is a run before these weeks
    d.cardio(ago(100), "Outdoor Run", 60)
    d.save()
    said(training={day(week, 6): "trained" for week in (2, 4, 6, 8)})
    for show in ("activity:run", "cardio", "climbs", "lift:back-squat", "lift:bench-press", "muscles", "area:thighs", "progress"):
        assert figures.page(f"show={show}&over=12w").count(uncounted(4)) == 1, show
    assert figures.page("show=activity:run,lift:back-squat&over=12w").count("no details") == 1
    page = parse(opened(figures.client, "/view?show=muscles&over=12w"))  # beside the figure, not in the fold-out of its words
    [drawn] = [n for n in page.find_all("div") if n.attrs.get("id") == "muscles"]
    assert "Not counted" in drawn.text() and not any("Not counted" in n.text() for n in page.find_all("details"))
    assert "no details" not in figures.page("show=food&over=12w")


def test_days_logged_as_trained_are_named_by_an_assistants_answer_and_the_page(send):
    """The whole way: 12 weekly runs, squats and climbs, and 4 other days logged as trained, through the app's own calls."""
    every_week(send.record)
    log_days(send, "trained", *((DAY - day(week, 6)).days for week in (2, 4, 6, 8)))
    more = uncounted(4)
    for show in (*NARROW, "swimming", "bench press"):
        assert send.said(show, over="12w")[0].count(more) == 1, show
    assert "60 min a week, " in send.said("running", over="12w")[0] and send.page("/view?show=cardio&over=12w").count(more) == 1
    assert "no details" not in send.said("food", over="12w")[0]


# ================================================================ a stretch with none, counted once

def test_a_break_is_counted_and_dated_as_the_hole_in_its_line_is(diary):
    for n in (*range(0, 24, 3), *range(61, 151, 3)):
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    stretch = "39 days, 18 Oct to 25 Nov"
    assert day_rules.between(ago(61), ago(21)) == (ago(60), ago(22)) and (ago(22) - ago(60)).days + 1 == 39
    [held] = says(diary.uid, "bench since the break")
    assert f"The break was {stretch}, with no Bench Press logged." in held[2]
    [held] = says(diary.uid, "bench", over="12w")
    assert f"Bench Press: no figure for {stretch}." in held


def test_a_record_with_no_break_says_what_one_takes_and_its_longest_stretch(diary):
    for n in (0, 1, 2, 12, 13):
        diary.weigh(ago(n), 80)
    diary.save()
    [[text, *_]] = says(diary.uid, "weight since the break")
    assert text == ("Weight: no break. That takes 21 days or more with none logged, and its longest was 9 days, 6 to 14 Dec.")


def test_a_record_of_every_day_has_no_stretch_to_name(diary):
    for n in range(5):
        diary.weigh(ago(n), 80)
    diary.save()
    [[text, *_]] = says(diary.uid, "weight since the break")
    assert text == "Weight: no break. That takes 21 days or more with none logged."


# ================================================================ a mark has a figure, or why it has none

def test_a_week_nobody_spoke_for_and_one_that_holds_only_trained_are_not_known(diary, said):
    every_week(diary, [week for week in range(12) if week not in (0, 4, 8, 11)])
    said(training={day(4, 6): "trained", **{day(8, n): "rest" for n in range(7)}})
    read = reads(diary.uid, "running")["activity:run"]
    [[label, marks]] = read.series
    assert label == "" and [m[0] for m in marks] == [day(week, 0) for week in range(12)]
    assert {m[0]: m[2] for m in marks if m[1] is None} == dict.fromkeys((day(0, 0), day(4, 0), day(11, 0)), pieces.NOT_KNOWN)
    assert marks[8][1] == 0
    root = strips(read)
    assert len(by_class(root, "strip-none")) == 3 and "Not known at 3 marks." in " ".join(root.itertext())
    assert [p.itertext() and " ".join("".join(p.itertext()).split()) for p in by_class(root, "strip-key")] == ["Not known"]


def test_1_figure_among_weeks_nobody_spoke_for_is_a_sentence_and_no_line(diary):
    diary.cardio(day(5, 0), "Outdoor Run", 60)
    diary.save()
    ask, _ = page_reads.asked(diary.uid, ["running"], "12w", None)
    _, lead, drawings = page_reads.read(diary.uid, ask, page=True)
    assert "1 session, 60 min" in lead and [d for d in drawings if d.picture] == []


def test_a_mark_with_nothing_logged_and_a_break_have_no_figure_and_no_hollow_mark(diary):
    for n in (*range(0, 30), *range(60, 400)):
        diary.measure(ago(n), "steps", 5000)
        diary.weigh(ago(n), 80 + n % 3 / 5)
    diary.save()
    for name in ("steps", "weight"):
        read = reads(diary.uid, name, over="1y")[name]
        [[label, marks]] = read.series
        gone = [m for m in marks if m[1] is None]
        assert label == "" and gone and {m[2] for m in gone} == {pieces.NO_FIGURE}, name
        assert all(ago(60) < m[0] < ago(29) for m in gone) and None not in (marks[0][1], marks[-1][1]), name
        root = strips(read, first=ago(364))
        assert len(by_class(root, "strip-run")) == 2, name
        assert not by_class(root, "strip-none") and not by_class(root, "strip-key"), name


@pytest.mark.parametrize("why, hollow", [(pieces.NOT_KNOWN, 1), (pieces.NO_FIGURE, 0)])
def test_a_picture_goes_by_what_the_mark_says_and_not_by_whose_line_it_is(why, hollow):
    for name in ("cardio", "food"):
        marks = tuple((FIRST + timedelta(days=7 * n), 10 + n, f"{10 + n} units") for n in range(5))
        marks = (*marks[:2], (marks[2][0], None, why), *marks[3:])
        root = strips(pieces.Read(pieces.piece(name), None, (), (("", marks),), None, None, "ready", "It"))
        assert len(by_class(root, "strip-none")) == hollow and len(by_class(root, "strip-run")) == 2
        assert ("Not known at 1 mark." if hollow else "1 gap with no figure.") in " ".join(root.itertext())


def test_the_grades_of_climbs_are_drawn_in_the_order_they_are_said(diary):
    for n in (60, 61, 70):
        diary.climb(ago(n), "V2")
    for n in (1, 2, 3, 4):
        diary.climb(ago(n), "V5")
    diary.save()
    [by_grade] = [x for x in says(diary.uid, "climbs")[0] if x.startswith("Completed of climbed, by grade.")]
    read = reads(diary.uid, "climbs")["climbs"]
    drawn = " ".join("".join(p.itertext()) for p in by_class(strips(read), "strip-name"))
    assert re.findall(r"V\d", by_grade) == [label for label, _ in read.series] == re.findall(r"V\d", drawn) == ["V5", "V2"]


def test_a_line_that_breaks_off_is_one_table_of_figures(figures):
    d = Diary(figures.uid)
    for n in (0, 2, 4, 6, 60, 62, 64):
        d.weigh(ago(n), 80)
    d.save()
    ask, _ = page_reads.asked(figures.uid, ["weight"], "12w", None)
    [[name, rows]] = view_web.view(figures.uid, ask)["lines"]
    assert name == "Weight" and [day for day, _ in rows] == [
        "Wed 14 Oct", "Fri 16 Oct", "Sun 18 Oct", "Fri 11 Dec", "Sun 13 Dec", "Tue 15 Dec", "Thu 17 Dec"]


# ================================================================ a lift's least change goes by the figure its line is of

def test_every_line_of_a_lift_says_which_figure_it_is_of(diary):
    for n in range(0, 80, 2):
        diary.lift(ago(n), ("Push-Up", 0, 20 + n % 3), ("Bench Press", 80 + n % 3, 5))
        diary.measure(ago(n), "sleep_hours", 6 + n % 5 / 2)
    diary.save()
    figure = {"lift:push-up": "most_reps", "lift:bench-press": "estimated_max"}
    for show in (["push up", "bench"], ["push up by sleep", "bench by sleep"], ["area:chest"], ["progress"]):
        held = {name: r for name, r in reads(diary.uid, *show).items() if name in figure and r.series}
        assert set(held) == set(figure), show
        assert {name: r.figure for name, r in held.items()} == figure and {r.small for r in held.values()} == {None}, show
    full, part = (max(ys) - min(ys) for ys in (heights(strips(held[name])) for name in figure))
    assert full == charts.STRIP_BOTTOM - charts.STRIP_TOP and part < full / 2  # 4 in 100 of a max matters, of reps nothing does


# ================================================================ a verb goes by the thing's own row

@pytest.mark.parametrize("name, verb", [("food", "leaves"), ("carbs", "leave"), ("fat", "leaves"), ("steps", "leave"),
                                        ("sleep", "leaves"), ("workouts", "leave"), ("activity:running", "leaves")])
def test_what_is_left_out_is_said_with_the_things_own_verb(name, verb):
    assert page_reads._leaves_out(name, "It", 2, True, "5 so far") == (
        f"It {verb} out 2 days of food that may not be whole.",
        f"It {verb} out today, which is not over yet: 5 so far so far.")


def test_an_answer_says_it_that_way(diary):
    for n in range(40):
        diary.eat(ago(n), 2000, protein=100)
        diary.measure(ago(n), "steps", 5000 + n)
    diary.save()
    for show, start in (("steps", "Steps leave"), ("protein", "Protein leaves"), ("steps by weekday", "Steps by weekday leave")):
        assert [x for x in says(diary.uid, show)[0] if x.startswith(f"{start} out today, which is not over yet")], show


# ================================================================ a sentence is written once

@pytest.mark.parametrize("way, bare, level", [
    ("under", ("under 80 kg", "80 kg or more"), ("under 80 kg", "at 80 kg or more")),
    ("over", ("over 80 kg", "80 kg or less"), ("over 80 kg", "at 80 kg or less")),
    ("from", ("80 kg or more", "under 80 kg"), ("at 80 kg or more", "under 80 kg")),
    ("upto", ("80 kg or less", "over 80 kg"), ("at 80 kg or less", "over 80 kg"))])
def test_the_two_sides_of_a_limit(way, bare, level):
    assert page_reads._sides(way, "80 kg") == bare and page_reads._sides(way, "80 kg", "at") == level


@pytest.mark.parametrize("why", ["nothing", "silent", "few", "bunched"])
def test_with_too_few_entries_there_is_no_day_and_no_figure(why):
    found = finish.Ahead(why, latest=DAY, entry_days=2, over=20)
    by_day, by_figure = finish.said(found, DAY), finish.said(found, DAY, what="figure")
    assert re.search(r"(give a|so no) day", by_day) and re.search(r"(give a|so no) figure", by_figure)
    assert by_figure == re.sub(r"(give a|so no) day", r"\1 figure", by_day)


def test_the_figure_by_a_day_is_what_cannot_be_given_yet(diary):
    for n in (0, 2):
        diary.weigh(ago(n), 80)
    diary.save()
    [[text, *_]] = says(diary.uid, "weight by 1 March 2027")
    assert "Too early to give a figure." in text and "give a day" not in text


# ================================================================ how far apart two figures are

@pytest.mark.parametrize("show, log, gap", [
    ("weight", lambda d, n, new: d.weigh(ago(n), 78.04 if new else 80.06), "2.1 kg lower than"),  # 78 and 80.1, as they are said
    ("sleep", lambda d, n, new: d.measure(ago(n), "sleep_hours", 7.5 if new else 6.25), "1 hour 15 minutes higher than"),
    ("steps", lambda d, n, new: d.measure(ago(n), "steps", 8000 if new else 9500), "1,500 steps lower than"),
    ("workouts", lambda d, n, new: d.lift(ago(n), ("Bench Press", 60, 5)) if new or n % 2 else None, "workouts a week more than"),
    ("running", lambda d, n, new: d.cardio(ago(n), "Outdoor Run", 30 if new else 45), "105 min a week less than"),
    ("bench", lambda d, n, new: d.lift(ago(n), ("Bench Press", 60, 5)), "the same as")])
def test_the_gap_is_that_of_the_two_as_they_are_said(diary, show, log, gap):
    for n in range(28):
        log(diary, n, n < 14)
    diary.save()
    held = " ".join(says(diary.uid, f"{show} against {ago(27)} to {ago(14)}", over="2w")[0])
    assert re.search(rf": [\d.]* ?{re.escape(gap)} from 20 Nov to 3 Dec\.", held), held


# ================================================================ what is left of the old rule for a goal's date

def test_a_goals_status_asks_for_what_it_reads_and_says_the_rule_it_goes_by():
    assert list(inspect.signature(finish.status).parameters) == ["found", "today", "by", "set_on", "arrives"]
    chance, of = finish.BEHIND
    assert f"behind (the chance to reach it by the date is under {chance} in {of}" in goals.GOALS_HOW
    assert not any(old in goals.GOALS_HOW for old in ("half the time left", "went away from the target", "but a measurement"))


@pytest.mark.parametrize("found", [finish.Ahead(why, latest=DAY, entry_days=2, over=20) for why in ("nothing", "silent", "few",
                                                                                                  "bunched", "away", "far")]
                         + [finish.Ahead(None, 1.0, 5.0, history=60, first=DAY, middle=DAY, last=last) for last in (None, DAY)])
def test_a_goal_not_reached_always_has_a_sentence(found):  # so goals.html has no words of its own for one without
    for state in ("on track", "behind", "not enough data"):
        assert finish.said(found, DAY, state)


# ================================================================ one reader of show

@pytest.mark.parametrize("text", ["weight 2026-11-01 to 2026-11-30 against 2026-10-01 to 2026-10-31",
                                  "outdoor run 2026-11-01 to 2026-11-30 vs 2026-10-01 to 2026-10-31", "bench since the break",
                                  "food against the time before", "bench by sleep under 6 hours", "back squat"])
def test_a_call_read_again_reads_as_the_app_does(diary, text):
    ask, unread = page_reads.asked(diary.uid, [text], None, None)
    assert judge.shown_names(text) == ([pieces.link_name(want) for want in ask.wants], unread) and len(ask.wants) == 1


def test_a_time_against_a_time_is_read_by_the_judge():
    [name] = judge.shown_names("weight 2026-11-01 to 2026-11-30 against 2026-10-01 to 2026-10-31")[0]
    assert name == "weight~on:2026-10-01.2026-10-31"
