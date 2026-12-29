"""What the page and an answer say of an ask (Stage 10, the page contract, T3, T4 and T5), on made-up records in the
switched stores. No network, no clock but the test's."""
import itertools
import json
import re
from datetime import timedelta

import pytest

from app import charts, db, exercises, fitness_store, pieces, rules, users
from app.models import User
from app.services import goals, lifts, log, page_reads, progress, review, trends
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, NOW, ok, person  # noqa: F401 - fixtures


def ask(uid, *show, over=None, on=None):
    out, missed = page_reads.asked(uid, list(show), over, on)
    assert missed == [], missed
    return out


def set_goal(uid, days=60, **data):
    return ok(goals.set_goal(uid, {**data, "target_date": (DAY + timedelta(days=days)).isoformat()}, "claude"))["goal"]["id"]


def full(diary):
    """12 weeks and more of everything there is, with goals and targets."""
    diary.mine("Sandbag Walk", "distance and time")
    for n in range(0, 140, 3):
        up = (140 - n) / 10
        diary.lift(ago(n), ("Bench Press", 70 + up, 5), ("Bench Press", 70 + up, 5), ("Back Squat", 100 + up, 5),
                   ("Pull-Up", 0, 5 + n % 4), ("Plank", 0, None, 60 + n % 7))
        diary.eat(ago(n), 1500 + n, "Dal", "lunch", 30)
        diary.eat(ago(n), 300 + n, "Roti", "dinner")
        diary.weigh(ago(n), 80 + n / 50)
        diary.measure(ago(n), "sleep_hours", 6 + (n % 5) / 2)
        diary.measure(ago(n), "steps", 5000 + 10 * n)
    diary.lift(ago(2), ("Sandbag Walk", 20, None, 60, 50), ("Deadlift", 120, 5), ("Overhead Press", 50, 5))
    for n, kind, value in ((1, "waist", 84), (79, "waist", 86), (150, "waist", 90), (5, "chest", 102), (70, "chest", 101),
                           (30, "hips", 97), (2, "thigh", 58), (60, "thigh", 58), (3, "resting_hr", 58), (50, "resting_hr", 61)):
        diary.measure(ago(n), kind, value)
    for n in range(0, 60, 7):
        diary.cardio(ago(n), "Outdoor Run", 30 + n / 10, 5)
        diary.cardio(ago(n + 1), "Outdoor Cycling", 60)
        diary.climb(ago(n), "V4", completed=n % 2 == 0)
        diary.climb(ago(n), "V5", completed=False)
    diary.save()
    with db.session_scope() as s:
        user = s.get(User, diary.uid)
        user.target_sessions_per_week, user.target_cardio_minutes_per_week, user.calorie_target_kcal = 3, 90, 2200
    set_goal(diary.uid, kind="lift", exercise="Bench Press", target_value=120)
    set_goal(diary.uid, kind="bodyweight", target_value=76)
    set_goal(diary.uid, kind="measurement", measurement_kind="waist", target_value=80)
    set_goal(diary.uid, kind="cardio_best", exercise="Outdoor Run", distance_km=5, target_value=25)


QUESTIONS = ({"area": "food", "group_by": ["meal"], "totals": {"kcal": ["sum"]}},
             {"area": "food", "group_by": ["week"], "totals": {"kcal": ["sum"]}},
             {"area": "lift_sets", "group_by": ["muscle"], "totals": {"sets": ["sum"]}},
             {"area": "cardio", "fields": ["date", "activity", "minutes"]})
ASKS = (["body"], ["thigh area"], ["legs"], ["neck"], ["day"], ["bench"], ["squat", "bench"], ["goal bench"], ["goal weight"],
        ["goal waist"], ["goal running"], ["goals"], ["progress"], ["trends"], ["muscles"], ["weight"], ["waist"], ["hips"],
        ["resting heart rate"], ["sleep"], ["steps"], ["water"], ["food"], ["protein"], ["workouts"], ["sets"], ["volume"],
        ["cardio"], ["running"], ["climbs"], ["Sandbag Walk"], ["bench by sleep"], ["bench by food"], ["food by weekday"],
        ["food by sunday"], ["steps by weekend"], ["volume by muscle"], ["food by food"], ["cardio by activity"],
        ["workouts by sleep"], ["sleep by cardio"], ["food by bests"], ["weight by steps"], ["water by sleep"],
        ["sleep by water"], ["food today", "squat", "goals"], ["day", "no food"], ["body", "waist"], ["soreness", "workouts"],
        ["notes"], *([q] for q in QUESTIONS), ["sleep", *QUESTIONS[:2]])


def said(out) -> str:
    return " ".join(x for r in out["results"] for x in r["says"])


def printed(drawings, lead, *, points):
    """Every text a page prints: its lead, and each drawing's sentences, bars, entries and points."""
    yield lead
    for d in drawings:
        yield from d.says
        for r in d.data:
            yield from r.says
            yield from (g["text"] for g in r.groups or ())
            yield from (g["words"] for g in r.groups or () if g.get("words"))
            for e in r.entries or ():
                yield from (e["heading"] or "", e["text"])
            if points and pieces._runs(r):
                yield from (p[2] for _, held in r.series for p in held if p[1] is not None)


NUMBER = re.compile(r"[0-9][0-9,.:]*[0-9]|[0-9]")


def check(uid, wanted):
    """An ask's page and its answer hold the same sentences and figures. Gives both."""
    out, (title, lead, drawings) = ok(page_reads.answer(uid, wanted)), page_reads.read(uid, wanted, page=False)
    held = " ".join((said(out), out.get("note", ""), *(r["show"] for r in out["results"])))
    ready = any(w.name in pieces.READY for w in wanted.wants)
    for text in printed(drawings, lead, points=not ready):
        assert all(part in held for part in re.split(r"(?<=\.) ", text)), (wanted, text)
        assert set(NUMBER.findall(text)) <= set(NUMBER.findall(held)), (wanted, text)
    assert "failed" not in {d.state for d in drawings} and title.strip()
    assert len(json.dumps(out, ensure_ascii=False).encode()) <= page_reads.MAX_BYTES + 2_000  # with its spaces
    return out, title, lead, drawings


# ================================================================ T3: the answer holds what the page prints

@pytest.mark.parametrize("unit", ["kg", "lb"])
def test_every_sentence_and_figure_of_a_page_is_in_its_answer(diary, unit):
    full(diary)
    with db.session_scope() as s:
        user = s.get(User, diary.uid)
        user.weight_unit, user.distance_unit = unit, "km" if unit == "kg" else "mi"
    for show in ASKS:
        for over in (None, "all", "1w"):
            out, *_ = check(diary.uid, ask(diary.uid, *show, over=over))
            text = said(out)
            assert not re.search(r"\b(because|lagging|caused|due to)\b|None (kg|kcal)|\bnan\b", text), (show, text)
            if unit == "lb":
                assert not re.search(r"[0-9] (kg|km)\b", text), (show, text)
            if show != ["notes"]:
                assert out["links"]["view"].partition("/view")[2] is not None
    for on in ((ago(2), ago(2)), (ago(13), DAY), (ago(14), DAY), (ago(80), ago(50))):
        for show in (["day"], ["body"], ["bench"], ["food"], ["trends"], ["weight"], ["goals"], ["sleep", "running"]):
            check(diary.uid, ask(diary.uid, *show, on=on))


def test_the_pages_figures_are_the_other_reads_own(diary):
    full(diary)
    uid = diary.uid
    day = log.get_log(uid)["days"][0]["food"]
    assert f"{day['total_kcal']:,} kcal so far, {day['remaining_kcal']:,} kcal left." in said(page_reads.answer(uid, ask(uid, "day")))
    text = said(page_reads.answer(uid, ask(uid, "goals")))
    assert all(g["plan_line"] in text for g in goals.get_goals(uid)["goals"])
    out, whole = page_reads.answer(uid, ask(uid, "trends")), review.get_trends(uid)["summary"]
    assert whole in said(out) and whole.startswith(out["summary"])  # whole in its result; its summary is as much as fits
    moved = progress.get_progress(uid, "Bench Press")["lift"]["moved"][0]
    assert f"estimated max from {moved['twelve_weeks_ago']:g} kg to {moved['now']:g} kg" in said(page_reads.answer(uid, ask(uid, "bench")))


def test_an_answer_no_link_can_say_in_full_has_none_and_says_so(diary):
    full(diary)
    held = {"area": "food", "filters": {"food": ["Dal"]}, "group_by": ["meal"], "totals": {"kcal": ["sum"]}}
    out = page_reads.answer(diary.uid, ask(diary.uid, held))
    if "food" in held["filters"]:
        assert "links" not in out and "No link can show this in full." in out["note"]
    assert "/view?show=body" in page_reads.answer(diary.uid, ask(diary.uid, "body"))["links"]["view"]


def test_private_notes_are_on_the_page_and_never_in_an_answer(diary):
    from tests.test_rebirth_memory import choose, save
    lines = set()
    for keep, share in ((None, None), (True, True), (True, False)):
        if keep is not None:
            choose(diary.uid, keep, share)
        if keep and share:
            save(diary.uid)
        for show in (["notes"], [{"area": "context"}], [{"area": "Context", "filters": {"kind": "constraint"}}]):
            out = page_reads.answer(diary.uid, ask(diary.uid, *show))
            lines.add(json.dumps(out["results"][0]["says"]))
    assert lines == {json.dumps(["Read notes with get_data, area context."])}
    _, _, [drawing] = page_reads.read(diary.uid, ask(diary.uid, "notes"), page=True)
    assert len(drawing.data[0].entries) == 1 and "shoulder" in drawing.data[0].entries[0]["text"].lower()
    _, _, hidden = page_reads.read(diary.uid, ask(diary.uid, "notes"), page=False)
    assert "shoulder" not in repr(hidden).lower()


# ================================================================ T4: the joining, on a record

def drawn(uid, *show, over=None, on=None):
    title, lead, drawings = page_reads.read(uid, ask(uid, *show, over=over, on=on), page=True)
    return title, lead, {d.id: [pieces.read_name(r) for r in d.data] for d in drawings}


def test_the_same_thing_is_one_drawing_and_the_same_time_one_line(diary):
    full(diary)
    uid = diary.uid
    goal = f"goal:{next(g['goal_id'] for g in goals.get_goals(uid)['goals'] if g['kind'] == 'lift')}"
    title, lead, held = drawn(uid, "bench")
    assert title == "Bench Press" and list(held) == ["lift-bench-press"] and held["lift-bench-press"] == ["lift:bench-press", goal]
    title, lead, held = drawn(uid, "goal bench", over="12w")
    assert title == "Bench Press" and lead.startswith("Bench Press 120 kg by ") and sorted(next(iter(held.values()))) == sorted(
        [goal, "lift:bench-press"]) and len(held) == 1
    _, _, held = drawn(uid, "waist", "weight", over="12w")
    names = [n for n in held["time-line"] if not n.startswith("goal")]
    assert names == ["waist", "weight"]
    assert all(n.startswith("goal:") for d, reads in held.items() if d != "time-line" for n in reads)
    _, lead, held = drawn(uid, "hips", "goals", "sleep")  # one reading, sentences, a line: nothing shared
    assert lead.startswith("Hips 97 cm on ") and "hips" not in held and held["sleep"] == ["sleep"]
    _, lead, held = drawn(uid, "sleep", "hips")
    assert lead.startswith("Sleep: ") and held["hips"] == ["hips"]


def test_ten_things_are_ten_strips_and_the_first_gives_the_title(diary):
    full(diary)
    ten = ["sleep", "steps", "food", "protein", "workouts", "sets", "volume", "cardio", "weight", "waist"]
    title, _, held = drawn(diary.uid, *ten)
    assert title == "Sleep, with steps, food, protein and 6 more"
    assert [n for n in held["time-line"] if not n.startswith("goal")] == ten
    for order in itertools.permutations(["food", "squat", "sleep"]):
        title, _, held = drawn(diary.uid, *order)
        words = {"food": "Food", "squat": "Back Squat", "sleep": "Sleep"}
        assert title.startswith(words[order[0]] + ", with ")
        assert held["time-line"] == [{"squat": "lift:back-squat"}.get(n, n) for n in order]


def test_a_thing_left_out_is_on_neither_and_one_day_stands_beside_a_period(diary):
    full(diary)
    out, _, _, drawings = check(diary.uid, ask(diary.uid, "day", "no food"))
    names = [pieces.read_name(r) for d in drawings for r in d.data]
    assert not any(n.startswith("food") for n in names) and any(n.startswith("workouts") for n in names)
    assert "Dal" not in said(out) and "kcal" not in said(out)
    out, title, _, drawings = check(diary.uid, ask(diary.uid, "food today", "squat"))
    assert title == "Food, with Back Squat"
    assert out["results"][0]["says"][1].startswith("Lunch: Dal, 1,500 kcal") and "in these 12 weeks" in out["results"][1]["says"][0]


@pytest.mark.parametrize("show, gone", [
    (("day", "no workouts"), "workout|Bench Press:"), (("day", "no goals"), "left, from|by Mon"), (("day", "no weight"), "Weight"),
    (("body", "no weight"), "Weight"), (("body", "no waist"), "84 cm"), (("body", "no bench"), "Bench"),
    (("trends", "no food"), "kcal|Calories"), (("progress", "no bench"), "Bench|7 lifts|143 sets"),
    (("bench", "no goals"), "left, from"), (("goals", "no goal waist"), "Waist|4 open")])
def test_what_is_left_out_is_in_no_sentence_either(diary, show, gone):
    full(diary)
    held = said(page_reads.answer(diary.uid, ask(diary.uid, show[0])))
    assert re.search(gone, held)
    left = said(check(diary.uid, ask(diary.uid, *show))[0])
    assert left and not re.search(gone, left)


def test_the_first_names_own_period_counts_for_all(diary):
    full(diary)
    def span(*show, **more):
        out = page_reads.answer(diary.uid, ask(diary.uid, *show, **more))
        return (DAY - page_reads.date.fromisoformat(out["from"])).days + 1
    assert (span("trends", "sleep"), span("sleep", "trends"), span("body"), span("sleep", over="16w"), span("sleep", over="1y"),
            span("day"), span("day", "sleep")) == (28, 84, 84, 112, 364, 1, 84)


def test_a_goal_first_goes_back_to_the_day_it_was_set_or_twelve_weeks_whichever_is_longer(diary):
    full(diary)
    uid = diary.uid
    held = {g["kind"]: g["goal_id"] for g in goals.get_goals(uid)["goals"]}
    def spans():
        out = []
        for show, more in ((f"goal:{held['measurement']}", {}), ("goals", {}), (f"goal:{held['measurement']}", {"over": "4w"}),
                           ("goals", {"on": (ago(2), DAY)})):
            answer = page_reads.answer(uid, pieces.read_link(f"show={show}", DAY)) if not more else page_reads.answer(
                uid, ask(uid, "goal waist" if show != "goals" else show, **more))
            out.append((DAY - page_reads.date.fromisoformat(answer["from"])).days + 1)
        return out
    assert spans() == [84, 84, 28, 3]  # set today
    text = said(page_reads.answer(uid, ask(uid, "goal waist")))
    assert "Waist 84 cm on 16 Dec, down 2 cm since 29 Sep." in text and "none on" not in text
    _, _, drawings = page_reads.read(uid, ask(uid, "goal waist"), page=True)
    [plan] = [points for d in drawings for r in d.data for label, points in r.series or () if label == "plan"]
    assert [p[0] for p in plan] == [DAY]  # the plan begins on the day the goal was set
    with db.session_scope() as s:
        s.get(fitness_store.PlanGoal, held["measurement"]).start_date = ago(150)
    assert spans() == [151, 151, 28, 3]


def test_what_is_left_of_a_time_is_a_time(diary):
    full(diary)
    assert "5:00 left, from 30:00 now." in said(page_reads.answer(diary.uid, ask(diary.uid, "goal running")))


def test_a_best_set_is_said_in_reps_and_one_is_one(diary):
    diary.lift(ago(3), ("Bench Press", 84, 5), ("Back Squat", 100, 1), ("Pull-Up", 0, 1), ("Plank", 0, None, 1))
    diary.save()
    def best(show):
        return next(x for x in page_reads.answer(diary.uid, ask(diary.uid, show))["results"][0]["says"] if "Best set ever" in x)
    assert [best(x) for x in ("bench", "squat", "Pull-Up", "Plank")] == [
        f"Best set ever: {x} on 14 Dec." for x in ("5 reps at 84 kg", "1 rep at 100 kg", "1 rep", "1 s")]


def moment(uid):
    s = db.new_session()
    return page_reads._Moment(s, s.get(User, uid), ask(uid, "sleep"), DAY)


def test_a_name_inside_a_sentence_keeps_its_capital_when_it_is_a_name(diary):
    own = {f"lift:own:{diary.mine('My Odd Lift')}": "My Odd Lift",
           f"activity:own:{diary.mine('Garden Work', kind='cardio')}": "Garden Work"}
    m = moment(diary.uid)
    try:
        for row in exercises.BY_KEY.values():
            assert m.inside(m.link(row.name)) == row.name
        for name, said_ in own.items():
            assert m.inside(name) == said_
        for name in pieces.CATEGORIES:
            assert m.inside(f"activity:{name}") == m.said(f"activity:{name}").lower()
        for piece in pieces.PIECES:
            if piece.name not in ("lift", "activity", "goal", "area"):
                assert m.inside(piece.name) == m.said(piece.name).lower()
        assert m.inside("lift:own:99999") == "an exercise of your own"
    finally:
        m.s.close()


def test_every_comparison_names_a_thing_as_it_is_written(diary):
    """With the side logged and with it never logged: titles, sentences and bars."""
    mine = f"lift:own:{diary.mine('My Odd Lift')}"
    for n in (1, 4, 9):
        diary.lift(ago(n), ("Bench Press", 60 + n, 5), ("My Odd Lift", 20 + n, 5))
        diary.cardio(ago(n), "Outdoor Run", 30)
        diary.eat(ago(n), 2000 + n)
    diary.save()
    names, seen = ("Bench Press", "My Odd Lift", "Outdoor Run"), 0
    things = ("lift:bench-press", mine, "activity:outdoor-run", "activity:run", "food", "sleep", "resting-heart-rate", "weight")
    for a in things:
        for b in (*things, "weekend", "sunday", "bests", "workouts"):
            if a == b or not pieces._by(a, b):
                continue
            link = pieces.read_link(f"show={a}~{b}", DAY)
            title, lead, drawings = page_reads.read(diary.uid, link, page=True)
            text = " | ".join([title, lead, *(x for d in drawings for x in d.says), *(
                g["said"] + " " + g["text"] for d in drawings for r in d.data for g in r.groups or ())])
            seen += 1
            for name in names:
                assert name[:1].lower() + name[1:] not in text, (a, b, text)
            for word in ("Sleep", "Resting heart rate", "Running", "Food", "Weight"):
                assert not re.search(rf"[a-z,] {word}\b", text.replace(f"by {word}", "") if word == "Running" else text), (a, b, text)
    assert seen > 40


@pytest.mark.parametrize("text, many, said_", [
    ("1", "sets", "1 set"), ("0.5", "sets", "0.5 sets"), ("0", "days", "0 days"), ("1", "more lifts", "1 more lift"),
    ("1", "entries", "1 entry"), ("2", "entries", "2 entries"), ("1", "Sundays", "1 Sunday"), ("1", "logged days", "1 logged day"),
    ("1,001", "reps", "1,001 reps"), ("1", "steps", "1 step"), ("1", "weekend days", "1 weekend day")])
def test_one_of_a_thing_is_said_as_one(text, many, said_):
    assert page_reads._noun(text, many) == said_


def test_a_record_of_one_of_everything_says_one(diary):
    diary.lift(DAY, ("Bench Press", 60, 1))
    diary.cardio(DAY, "Outdoor Run", 1, 1)
    diary.climb(DAY, "V4")
    diary.eat(DAY, 1)
    diary.weigh(DAY, 80)
    for kind, value in (("steps", 1), ("sleep_hours", 1), ("waist", 84)):
        diary.measure(DAY, kind, value)
    diary.save()
    for show in ("day", "body", "progress", "goals", "bench", "running", "climbs", "food", "steps", "sleep", "workouts", "sets",
                 "volume", "bench by sleep", "steps by weekend", "workouts by sleep", "food by weekday", "sets by muscle"):
        text = said(page_reads.answer(diary.uid, ask(diary.uid, show)))
        assert not re.search(r"(?<![0-9.,:/])1 (?!s\b)((more|open|logged|other|weekend) )?[a-z]+s\b(?! (logged|with|of))", text), (show, text)


# ================================================================ the drawings, from the Reads as they are

def plain(markup) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", str(markup)).replace("\u00a0", " ").replace("&#39;", "'").split())


def printed_as(markup, kind) -> list[str]:
    """The text of each element of a class or a tag, in order."""
    return [plain(x) for x in re.findall(rf'<(?:p|span|svg)[^>]*class="{kind}"[^>]*>(.*?)</(?:p|svg)>', str(markup), re.S)]


@pytest.mark.parametrize("unit", ["kg", "lb"])
def test_the_drawings_print_the_figures_of_the_reads(diary, unit):
    full(diary)
    with db.session_scope() as s:
        user = s.get(User, diary.uid)
        user.weight_unit, user.distance_unit = unit, "km" if unit == "kg" else "mi"
    drawn_ = {"strips": 0, "bars": 0, "figure": 0}
    for show in ASKS:
        wanted = ask(diary.uid, *show)
        out = page_reads.answer(diary.uid, wanted)
        first, last = (page_reads.date.fromisoformat(out[k]) for k in ("from", "to"))
        _, _, drawings = page_reads.read(diary.uid, wanted, page=True)
        for d in drawings:
            if d.picture == "strips":
                svg = charts.strips_svg(d.data, first, last, DAY)
                points = [p for r in d.data for _, held in r.series or () for p in held if p[1] is not None and first <= p[0] <= last]
                assert points and "<path" in svg or "<circle" in svg, show
                assert printed_as(svg, "strip-says") == [x.replace("\u00a0", " ") for r in _by_strip(d.data) for x in r.says], show
                texts = {p[2] for p in points}
                for name in printed_as(svg, "strip-name"):
                    assert not re.search("[0-9]", name) or any(name.endswith(x) for x in texts), (show, name)
                for keys in re.findall(r'<svg class="strip-keys".*?</svg>', str(svg), re.S):
                    for key in re.findall(r"<text[^>]*>(.*?)</text>", keys):
                        assert any(plain(key) in x for x in texts), (show, key)
            elif d.picture == "bars":
                groups = [g for r in d.data for g in r.groups or ()]
                svg = str(charts.bars_svg(groups, d.heading or "Bars"))
                assert [plain(x) for x in re.findall(r"<b>(.*?)</b>", svg)] == [g.get("words") or f"{g['value']:g} {g['unit']}"
                                                                               for g in groups], show
                assert [plain(x) for x in re.findall(r'class="bar-name">(.*?)</span>', svg)] == [g["said"] for g in groups], show
            elif d.picture == "figure":
                for r in (r for r in d.data if r.groups):
                    held = charts.body_figure(r.groups, r.said)["muscles"]
                    assert set(held) == set(exercises.MUSCLE_NAMES)
                    for g in r.groups:
                        want = "none" if not g["value"] else g.get("words") or page_reads._noun(
                            page_reads.formatting.show(float(g["value"]), "count_avg"), g["unit"])
                        assert held[g["muscle"]]["said"] == f"{g['said']}: {want}", show
                        assert held[g["muscle"]]["shade"] == g["step"] or g["unit"] != "sets", show
            if d.picture in drawn_:
                drawn_[d.picture] += 1
    assert all(n >= 3 for n in drawn_.values()), drawn_


def _by_strip(reads):
    """The Reads as strips_svg goes through them: each strip's together, in the order the strips are first named."""
    held = {}
    for r in reads:
        held.setdefault(pieces.strip_of(r), []).append(r)
    return [r for rs in held.values() for r in rs]


def test_the_note_says_what_was_not_read_what_is_not_kept_and_how_to_compare(diary):
    full(diary)
    uid = diary.uid
    held, missed = page_reads.asked(uid, ["sleep", "zzgrblx"])
    note = page_reads.answer(uid, held, missed)["note"]
    assert note.startswith("Not read: zzgrblx. Nearest: ")
    held, missed = page_reads.asked(uid, ["zzgrblx"])
    assert not held.wants and missed
    assert page_reads.answer(uid, ask(uid, "soreness", "workouts"))["note"] == "Spotter keeps no soreness scores."
    for show, sent in ((["sleep", "cardio"], "sleep by cardio"), (["cardio", "sleep"], "cardio by sleep"),
                       (["bench", "sleep"], "Bench Press by sleep"), (["goals", "goal bench"], None),
                       (["muscles", "goal bench"], None), (["bench by sleep", "food"], None), (["sleep"], None),
                       (["muscles", "sleep", "running"], "sleep by running"), (["food", "water"], None),
                       (["food", "water", "sleep"], "food by sleep")):
        note = page_reads.answer(uid, ask(uid, *show)).get("note")
        assert note == (sent and f"To compare them, send {sent}."), show
        if sent:
            assert ask(uid, sent).wants[0].by  # and what it says to send is read


# ================================================================ T5: the day

def day(uid, **on):
    out, title, lead, drawings = check(uid, ask(uid, "day", **on))
    return out["results"][0]["says"], lead, [pieces.read_name(r).partition(":")[0] for d in drawings for r in d.data]


def test_a_day_holds_what_was_logged_and_nothing_else(diary, make_user):
    def one(fill):
        other = Diary(make_user(time_zone="UTC").id)
        fill(other)
        return day(other.save().uid)
    says, lead, names = one(lambda d: d.lift(DAY, ("Back Squat", 80, 5), ("Back Squat", 80, 5), ("Back Squat", 80, 5)))
    assert lead == "Back Squat done: 1 workout this week." and says[1] == "Back Squat: 3 \u00d7 5 at 80 kg."
    assert names == ["workouts"]
    says, lead, names = one(lambda d: (d.eat(DAY, 300), d.eat(DAY, 200, "Roti", "dinner")))
    assert lead == "500 kcal so far." and names == ["food"] and says[1:] == [
        "Food: 500 kcal so far.", "Lunch: Dal, 300 kcal.", "Dinner: Roti, 200 kcal."]
    says, lead, names = one(lambda d: d.climb(DAY, "V4", attempts=3))
    assert names == ["climbs"] and says[-1] == "Climbs: V4, completed, 3 attempts."
    says, lead, names = one(lambda d: None)
    assert (says, lead, names) == ([pieces.NOTHING], pieces.NOTHING, [])


@pytest.mark.parametrize("days, there", [(1, True), (28, True), (29, False)])
def test_no_food_today_is_said_when_there_was_some_in_the_28_days_before(diary, days, there):
    diary.eat(ago(days), 500)
    diary.lift(DAY, ("Back Squat", 80, 5))
    diary.save()
    says, _, _ = day(diary.uid)
    assert ("No food logged yet." in says) is there


def test_everything_at_once_in_its_order_and_a_past_day_without_a_goal(diary):
    full(diary)
    diary.lift(DAY, ("Deadlift", 90, 5), notes="Felt slow")
    diary.save()
    says, lead, names = day(diary.uid)
    assert names == ["food", "workouts", "cardio", "climbs", "weight", "steps", "sleep", "goal"]
    assert "Workout note: Felt slow." in says and "4 of 3 workouts this week" in lead
    says, lead, names = day(diary.uid, on=(ago(3), ago(3)))
    assert "goal" not in names and "this week" not in lead and "Bench Press, Back Squat, Pull-Up and 1 more done." in lead
    says, lead, names = day(diary.uid, on=(ago(4), ago(4)))
    assert lead == "Nothing logged for Sun 13 Dec."


def test_the_days_goal_is_the_one_get_log_names(diary):
    full(diary)
    nearest = log.get_log_page(diary.uid, climbs=True)["standing"]["nearest"]
    assert day(diary.uid)[0][-1] == nearest["line"]


def test_fourteen_days_are_drawn_each_on_its_own_and_fifteen_along_time(diary):
    full(diary)
    for days, dated in ((14, True), (15, False)):
        _, _, _, drawings = check(diary.uid, ask(diary.uid, "day", on=(ago(days - 1), DAY)))
        assert all(bool(pieces._day_of(r)) is dated for d in drawings for r in d.data), days
        assert sum(pieces._runs(r) for d in drawings for r in d.data) <= pieces.PICKED


MIDNIGHT = (["day"], ["body"], ["trends"], ["goals"], ["progress"], ["bench"], ["bench by sleep"], ["food today", "squat"],
            ["running"], ["muscles"], ["chest area"], [QUESTIONS[0]])


def test_midnight_passes_between_two_sources(diary, monkeypatch):
    full(diary)
    asks = [ask(diary.uid, *show) for show in MIDNIGHT]
    still = [(page_reads.answer(diary.uid, a), page_reads.read(diary.uid, a, page=True)) for a in asks]
    real, looks = users.today_for, []

    def moving(user, at=None):
        looks.append(1)
        return real(user, at) + timedelta(days=len(looks) > 1)
    monkeypatch.setattr(users, "today_for", moving)
    for show, a, (words, page) in zip(MIDNIGHT, asks, still):
        looks.clear()
        assert page_reads.answer(diary.uid, a) == words, show
        looks.clear()
        assert page_reads.read(diary.uid, a, page=True) == page, show


def test_an_entry_logged_between_two_sources_is_in_neither(diary, monkeypatch):
    full(diary)
    with db.get_engine().connect() as c:
        c.exec_driver_sql("PRAGMA journal_mode=WAL")
    wanted = ask(diary.uid, "day", "food", "trends")
    try:
        still, real, logged = page_reads.answer(diary.uid, wanted), log.get_log, []

        def meanwhile(*args, **kwargs):
            out = real(*args, **kwargs)
            if not logged:
                logged.append(1)
                late = Diary(diary.uid)
                late.eat(DAY, 999, "Late")
                late.save()
            return out
        monkeypatch.setattr(log, "get_log", meanwhile)
        assert page_reads.answer(diary.uid, wanted) == still and logged
        assert "Late" in said(page_reads.answer(diary.uid, wanted))
    finally:
        db.dispose()
        with db.get_engine().connect() as c:
            c.exec_driver_sql("PRAGMA journal_mode=DELETE")


def test_one_source_that_fails_is_said_and_the_rest_are_there(diary, monkeypatch):
    full(diary)
    wanted = ask(diary.uid, "weight", "sleep")

    def broken(*args, **kwargs):
        raise RuntimeError("a source")
    monkeypatch.setattr(page_reads, "_weight_words", broken)
    _, _, drawings = page_reads.read(diary.uid, wanted, page=True)
    assert [d.state for d in drawings] == ["failed", "ready"] and drawings[0].says == ()
    out = page_reads.answer(diary.uid, wanted)
    assert out["results"][0]["says"] == [pieces.FAILED] and out["results"][1]["says"][0].startswith("Sleep: ")


# ================================================================ weight, a thin record, other people

@pytest.mark.parametrize("days, words", [
    (6, "Weight 80.4 kg on 11 Dec. One weigh-in in these 12 weeks, so no change to show."),
    (7, "Weight 80.4 kg on 10 Dec, the last weigh-in."), (8, "Weight 80.4 kg on 9 Dec, the last weigh-in."),
    (90, "Weight: none in these 12 weeks. The last was 80.4 kg on 18 Sep.")])
def test_a_weights_words_come_from_what_it_was_worked_out_from(diary, days, words):
    diary.weigh(ago(days), 80.4)
    diary.save()
    assert page_reads.answer(diary.uid, ask(diary.uid, "weight"))["results"][0]["says"] == [words]


def test_weight_now_is_the_latest_weigh_in_against_the_first_of_the_period_and_never_an_average(diary):
    for n, kg in ((83, 82), (80, 81), (76, 70), (3, 80), (1, 80.4)):
        diary.weigh(ago(n), kg)
    diary.save()
    assert said(page_reads.answer(diary.uid, ask(diary.uid, "weight"))).startswith(
        "Weight 80.4 kg on 16 Dec, the latest weigh-in: down 1.6 kg since 82 kg on 25 Sep.")
    assert said(page_reads.answer(diary.uid, ask(diary.uid, "weight", over="1w"))).startswith(
        "Weight 80.4 kg on 16 Dec, the latest weigh-in: up 0.4 kg since 80 kg on 14 Dec.")


def test_a_tape_with_none_one_and_two_readings(diary):
    diary.measure(ago(76), "waist", 84.01)
    diary.measure(ago(2), "waist", 84.04)
    diary.measure(ago(76), "hips", 97)
    diary.measure(ago(136), "arm", 36)
    diary.save()
    def of(name):
        return page_reads.answer(diary.uid, ask(diary.uid, name))["results"][0]["says"][0]
    assert of("waist") == "Waist 84 cm on 15 Dec, no change since 2 Oct."
    assert of("hips") == "Hips 97 cm on 2 Oct. One measurement so far, so no change to show."
    assert of("arm") == "Arm: none in these 12 weeks. The last was 36 cm on 3 Aug."
    assert of("thigh") == "No thigh logged yet."


def test_the_body_with_only_lifts_only_tape_and_only_weight(diary, make_user):
    def body(fill):
        other = Diary(make_user(time_zone="UTC").id)
        fill(other)
        return said(check(other.save().uid, ask(other.uid, "body"))[0])
    text = body(lambda d: d.lift(ago(3), *[("Back Squat", 80, 5)] * 3))
    assert "Thighs: 3 sets. Back Squat, estimated max 93.3 kg, first logged on 14 Dec." in text
    assert "No sets logged for chest, shoulders, arms and waist. One set can" in text and "neck" not in text.partition("No sets logged for")[2]
    text = body(lambda d: d.measure(ago(3), "waist", 84))
    assert "Waist: no sets. 84 cm on 14 Dec. One measurement so far, so no change to show." in text and "had the most" not in text
    assert "80.4 kg" in body(lambda d: d.weigh(ago(3), 80.4))
    assert body(lambda d: None) == pieces.NOTHING


def test_an_answer_never_judges_a_body_or_gives_a_cause(diary):
    full(diary)
    for show in ("body", "progress", "thigh area", "bench by sleep", "food by bests"):
        text = said(page_reads.answer(diary.uid, ask(diary.uid, show))).lower()
        assert not re.search(r"\b(under|behind|lagging|weak|poor|good|bad|because|should|well done)\b", text), show


def test_a_goal_or_an_exercise_of_another_person_is_not_shown(diary, make_user):
    other = Diary(make_user(time_zone="UTC").id)
    full(other)
    theirs = goals.get_goals(other.uid)["goals"][0]["goal_id"]
    own = other.mine("Secret Lift")
    other.lift(ago(1), ("Secret Lift", 60, 5))
    other.save()
    for show in (f"goal:{theirs}", f"lift:own:{own}", "body", "day", "goals", "trends", "progress", "climbs", "weight", "food",
                 f"food~lift:own:{own}"):
        link = pieces.read_link(f"show={show}", DAY)
        text = json.dumps(page_reads.answer(diary.uid, link)) + repr(page_reads.read(diary.uid, link, page=True))
        assert not re.search(r"Secret|Dal|Roti|V4|[0-9] kg|[0-9] kcal|Bench", text), (show, text)


def test_a_name_is_found_as_get_progress_finds_it(diary):
    mine = diary.mine("Odd Squat")
    diary.lift(ago(1), ("Bench Press", 60, 5), ("Incline Bench Press", 50, 5), ("Odd Squat", 40, 5))
    diary.save()
    goal = set_goal(diary.uid, kind="lift", exercise="Bench Press", target_value=100)
    names = lambda *show: [pieces.link_name(w) for w in ask(diary.uid, *show).wants]  # noqa: E731
    assert names("odd squat") == [f"lift:own:{mine}"] and names("goal bench press") == [f"goal:{goal}"]
    held = names("bench")
    assert held[0].startswith("lift:") and set(held) <= {"lift:bench-press", "lift:incline-bench-press"}
    assert "Odd Squat: estimated max 46.7 kg" in said(page_reads.answer(diary.uid, ask(diary.uid, "odd squat")))


# ================================================================ what pick gives, and the sizes

def test_pick_is_a_rule_run_on_the_record(diary):
    def picked(*show):
        with db.new_session() as s:
            return [(p.name, w) for p, w in page_reads.pick(s, s.get(User, diary.uid), ask(diary.uid, *show), today=DAY)]
    assert [picked(name) for name in ("body", "day", "trends", "goals", "progress")] == [[]] * 5
    full(diary)
    body = picked("body")
    assert [w for name, w in body if name == "area"] == ["chest", "shoulders", "back", "arms", "waist", "hips", "thighs", "calves"]
    lines = [name for name, w in body if name not in ("area", "muscles", "sets")]
    assert lines[:3] == ["weight", "waist", "chest"] and len(lines) <= pieces.PICKED
    # What their goals are about first, the lift's, the weight's and the run's, as they were set; then by how much is logged in 28
    # days, food before the workouts and the sets by muscle that go with them (first-chat.md, B3 and B8).
    assert [name for name, _ in picked("trends")] == ["lift", "lift", "lift", "weight", "cardio", "food", "workouts", "muscles"]
    assert picked("progress")[0] == ("lift", "bench-press")


def test_sixty_entries_are_sixty_dots_and_sixty_one_are_marks(diary):
    for n in range(60):
        diary.measure(ago(n + 20), "sleep_hours", 7 + n % 2)
    diary.save()
    def points():
        _, _, drawings = page_reads.read(diary.uid, ask(diary.uid, "sleep"), page=True)
        return drawings[0].data[0].series[0][1]
    assert len(points()) == 60 and points()[0][0] == ago(79) and points()[0][2] == "8 hours"
    diary.measure(ago(1), "sleep_hours", 7)
    diary.save()
    held = points()
    assert len(held) == 12 and held[0][0] == ago(83) and held[-2] == (ago(13), None, pieces.NO_FIGURE)  # weeks from the period's first day


@pytest.mark.parametrize("days, unit, most", [(60, "day", 60), (61, "week", 9), (420, "week", 60), (421, "month", 14), (2192, "month", 60)])
def test_a_line_never_has_more_than_sixty_marks(diary, days, unit, most):
    for n in range(0, days, max(1, days // 200)):
        if n != days - 1:
            diary.eat(ago(n), 2000)
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.eat(ago(days - 1), 2000)
    diary.save()
    wanted = ask(diary.uid, "food", "sets", over=ago(days - 1).isoformat())
    _, _, drawings = page_reads.read(diary.uid, wanted, page=True)
    lines = {pieces.read_name(r): r.series[0][1] for d in drawings for r in d.data}
    assert len(lines["food"]) <= most and len(lines["food"]) > most // 2 and lines["food"][0][0] == ago(days - 1)
    assert {p[1] for p in lines["food"]} == {2000}
    assert len(lines["sets"]) <= pieces.MARKS and sum(p[1] for p in lines["sets"]) == len(range(0, days, max(1, days // 200)))


def test_what_a_drawing_takes_is_whole(diary):
    """A mark is a day, a number and its words, or a day and why it has none; a bar has a name, a number and its words or its
    unit."""
    full(diary)
    for show in ASKS:
        for over in (None, "all"):
            _, _, drawings = page_reads.read(diary.uid, ask(diary.uid, *show, over=over), page=True)
            for r in (r for d in drawings for r in d.data):
                for label, points in r.series or ():
                    assert all(len(p) == 3 and p[2] for p in points), (show, r.said)
                    assert all(p[2] in (pieces.NOT_KNOWN, pieces.NO_FIGURE) for p in points if p[1] is None), (show, r.said)
                    assert pieces.NO_FIGURE not in [p[2] for p in points[:1] + points[-1:]], (show, r.said)
                    assert [p[0] for p in points] == sorted({p[0] for p in points})
                    assert r.piece.name != "goal" or label in ("", "plan")
                for g in r.groups or ():
                    assert g["said"] and ("value" in g) and (g.get("words") or g.get("unit")), (show, g)
                    assert r.piece.along != "body" or g["unit"] == "sets"


def test_a_week_with_nothing_done_is_none_and_one_with_nothing_logged_is_a_gap(diary):
    for n in (83, 80, 40, 1):
        diary.eat(ago(n), 2000)
        diary.lift(ago(n), ("Bench Press", 60, 5))
        diary.measure(ago(n), "waist", 84)
    for n in range(61):  # more entries than a line has marks, 40 days of them in the middle
        diary.measure(ago(20 + n), "steps", 5000) if n != 30 else None
    diary.save()
    def points(name, over="12w"):
        _, _, drawings = page_reads.read(diary.uid, ask(diary.uid, name, over=over), page=True)
        return drawings[0].data[0].series[0][1]
    assert [p[1] for p in points("sets")] == [2, None, None, None, None, None, 1, None, None, None, None, 1]
    assert len(points("food")) == 4 and len(points("waist")) == 4  # each its own dot
    for n in range(61):
        diary.eat(ago(400 + n), 1000)
        diary.measure(ago(400 + n), "waist", 90)
    diary.save()
    food, waist = points("food", "all"), points("waist", "all")
    assert {p[2] for p in food if p[1] is None} == {pieces.NO_FIGURE}
    assert [p[2] for p in waist if p[1] is None] == [pieces.NO_FIGURE] * 3  # where it breaks off: a month with none has no mark


@pytest.mark.parametrize("over", ["12w", "4w", "1y"])
def test_a_page_never_says_two_weights_for_one_day(diary, over):
    for n in range(0, 380, 2):
        diary.weigh(ago(n + 1), 80 + n % 5 / 2)
        diary.weigh(ago(n + 1), 81 + n % 5 / 2)
    diary.save()
    def last(*show):
        _, lead, drawings = page_reads.read(diary.uid, ask(diary.uid, *show, over=over), page=True)
        return lead, next(r.series[0][1] for d in drawings for r in d.data if r.piece.name == "weight" and r.series)
    for show in ("weight", "body"):
        lead, points = last(show)
        assert "Weight 81 kg on 16 Dec, the latest weigh-in" in lead and len(points) <= pieces.MARKS
        assert points[-1] == ((ago(3), 81, "81 kg, the average of its week") if over == "1y" else (ago(1), 81, "81 kg"))
    _, lead, drawings = page_reads.read(diary.uid, ask(diary.uid, "trends"), page=True)
    line = next(r.series[0][1] for d in drawings for r in d.data if r.piece.name == "weight")
    assert line[-1] == (ago(1), 81, "81 kg") and "Body weight 81 kg, the latest weigh-in" in lead


def test_an_old_last_weigh_in_ends_its_line(diary):
    for n, kg in ((40, 82), (12, 81), (10, 80.4)):
        diary.weigh(ago(n), kg)
    diary.save()
    _, lead, drawings = page_reads.read(diary.uid, ask(diary.uid, "weight"), page=True)
    assert lead == "Weight 80.4 kg on 7 Dec, the last weigh-in." and drawings[0].data[0].series[0][1][-1] == (
        ago(10), 80.4, "80.4 kg")


def test_a_day_of_sixty_sets_and_thirty_foods_of_the_longest_names(diary):
    names = [e for e in ("Bench Press", "Back Squat", "Deadlift", "Overhead Press", "Pull-Up", "Barbell Row")]
    diary.lift(DAY, *[(name, 40 + n, 5) for name in names for n in range(10)], notes="n" * 2000)
    for n in range(30):
        diary.eat(DAY, 100 + n, f"{n:02d}" + "f" * 198)
    diary.save()
    out, _, _, _ = check(diary.uid, ask(diary.uid, "day"))
    assert sum(x.startswith("Lunch: ") for x in out["results"][0]["says"]) == 30 and "n" * 2000 in said(out)


def test_ten_lifts_of_the_longest_names_and_a_period_of_everything_fit(diary):
    names = [f"{n} ".ljust(64, "x") for n in range(10)]
    ids = [diary.mine(name) for name in names]
    for n in range(0, 80, 2):
        diary.lift(ago(n), *[(name, 40 + n, 5) for name in names])
    diary.save()
    out, title, _, drawings = check(diary.uid, ask(diary.uid, *[f"lift:own:{i}" for i in ids]))
    assert len(out["results"]) == 10 and all(r["says"][0].startswith(name) for r, name in zip(out["results"], names))
    assert len(drawings[0].data) == 10


def test_what_does_not_fit_says_so_and_the_rest_still_answers(diary):
    for n in range(14):
        for k in range(12):
            diary.eat(ago(n), 100, f"{n:02d} {k:02d} " + "f" * 190)
    diary.measure(DAY, "sleep_hours", 7)
    diary.save()
    out = page_reads.answer(diary.uid, ask(diary.uid, "day", "sleep", on=(ago(13), DAY)))
    assert len(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode()) <= page_reads.MAX_BYTES
    assert "does not fit" in out["results"][0]["says"][-1] and out["results"][1]["says"][0].startswith("Sleep: 7 hours")


def test_a_hundred_goals_and_a_thousand_and_one_climbs(diary):
    diary.lift(ago(1), ("Bench Press", 80, 5))
    for n in range(1001):
        diary.climb(ago(n % 700), f"V{n % 7}", completed=n % 2 == 0)
    diary.save()
    for n in range(100):
        set_goal(diary.uid, kind="lift", exercise="Bench Press", target_value=101 + n)
    out, _, _, drawings = check(diary.uid, ask(diary.uid, "goals"))
    assert "100 open goals" in out["summary"]
    assert sum(bool(r.series) for d in drawings for r in d.data) <= pieces.PICKED
    out, _, _, _ = check(diary.uid, ask(diary.uid, "climbs", over="all"))
    assert out["summary"].startswith("Climbs: 501 completed of 1001") or out["summary"].startswith("Climbs: 501 completed of 1,001")


def test_rows_of_a_question_stop_at_a_hundred_and_say_how_many_more(diary):
    for n in range(140):
        diary.eat(ago(n % 80), 100 + n)
    diary.save()
    out, _, _, drawings = check(diary.uid, ask(diary.uid, {"area": "food", "fields": ["date", "kcal"]}))
    assert len(drawings[0].data[0].entries) == 100 and "100 rows here and 40 more." in said(out)


def test_a_question_get_data_refuses_says_why_and_the_rest_answers(diary):
    full(diary)
    out = page_reads.answer(diary.uid, ask(diary.uid, {"area": "food", "group_by": ["nothing"]}, "sleep"))
    assert "nothing" in out["results"][-1]["says"][0] or "nothing" in out["results"][0]["says"][0]
    assert any(r["says"][0].startswith("Sleep: ") for r in out["results"])


def test_a_question_about_an_exercise_of_their_own_is_put_back_by_its_name(diary):
    mine = diary.mine("Odd Squat")
    diary.lift(ago(1), ("Odd Squat", 50, 5), ("Back Squat", 80, 5))
    diary.save()
    wanted = ask(diary.uid, {"area": "lift_sets", "filters": {"exercise": ["odd squat"]}, "fields": ["exercise", "reps"]})
    assert wanted.questions[0]["filters"] == {"exercise": [f"own:{mine}"]}
    out = page_reads.answer(diary.uid, wanted)
    assert "Odd Squat" in said(out) and "Back Squat" not in said(out) and "Odd" not in out["links"]["view"]
