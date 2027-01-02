"""What leads an answer on how somebody is doing: what they work towards, in their own order, then what those are about, then the
rest by how much of it is logged (contract first-chat, B). The made-up record and the pinned clock of test_one_read; SQLite files
of the test's own; no network; in-process clients only."""

import logging

import pytest
from sqlalchemy import select, update

from app import db, pieces, services, wants as questions
from app.fitness_store import ActivityCardio, PlanGoal
from app.memory_store import PersonOrder
from app.models import Exercise, User
from app.services import account, bears_on, log, memory, page_reads, review, wants
from tests.test_one_read import TODAY, ago, ask, note, said, signed_in, site  # noqa: F401 - fixtures
from tests.test_rebirth_memory import ok, switched  # noqa: F401 - fixtures
from tests.test_setup_answers import mark
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

PARTS = {  # how the sentence of each part begins
    "food": "Calories ", "maintenance": "Maintenance", "body": "Body weight 80 kg, the latest weigh-in", "sessions": "1 lift session in",
    "weeks": "Weeks with a workout", "lifts": "Back Squat: estimated max", "muscles": "Sets by muscle",
    "cardio": "30 cardio minutes in"}


def goal(uid, target=120, days=180, **more) -> int:
    """A goal to reach: a squat unless told otherwise."""
    of = more or {"kind": "lift", "exercise": "Back Squat"}
    return ok(services.set_goal(uid, {"target_value": target, "target_date": ago(-days).isoformat(), **of}, "web"))["id"]


def weight(uid, target=78, days=90) -> int:
    return goal(uid, target, days, kind="bodyweight")


def behind(uid, ref: int, start: float, target: float) -> None:
    """Sets a goal 60 days back, with 30 to go, so that the line it should be on is far from where the record is."""
    with db.session_scope() as s:
        s.execute(update(PlanGoal).where(PlanGoal.id == ref, PlanGoal.user_id == uid).values(
            start_date=ago(60), start_value=start, target_value=target, target_date=ago(-30)))


def place(uid, *named) -> None:
    with db.session_scope() as s:
        s.query(PersonOrder).filter_by(user_id=uid).delete()
        s.add_all([PersonOrder(user_id=uid, place=n, kind=kind, ref_id=ref) for n, (kind, ref) in enumerate(named, 1)])


def whole(site, **more) -> str:
    """The review an assistant gets: all of it, where the summary may be cut."""
    out = ask(site, **{"show": ["trends"], **more})
    return next(row["says"][0] for row in out["results"] if row["show"] == "trends")


def in_order(text: str, *words) -> list[int]:
    at = [text.find(x) for x in words]
    assert -1 not in at, (words[at.index(-1)], text)
    return at


def follows(text: str, *words) -> bool:
    at = in_order(text, *words)
    return at == sorted(at)


def parts_of(text: str) -> list[str]:
    held = {name: text.find(words) for name, words in PARTS.items() if words in text}
    return sorted(held, key=held.get)


# ---------------------------------------------------------------- a part that could not be read

def fails(b):
    raise ValueError("Oats and the rest of it")


@pytest.mark.parametrize("fields, words", [(("limits",), "limits"), (("limits", "usual_meals"), "limits, usual meals")])
def test_a_part_that_could_not_be_read_is_named_first_and_nothing_else_of_it(site, monkeypatch, fields, words):
    note(site[1], "No meat", "limit", ["food"])
    before = ask(site)
    monkeypatch.setattr(bears_on, "PARTS", tuple(p._replace(read=fails) if p.field in fields else p for p in bears_on.PARTS))
    out = ask(site)
    assert next(iter(out)) == "note" and out["note"] == f"Could not be read this time: {words}. {before['note']}"
    assert {name: held for name, held in out.items() if name != "note"} == {
        name: held for name, held in before.items() if name not in (*fields, "note")}
    assert "ValueError" not in said(out) and "No meat" not in said(out)


def test_what_the_note_says_already_stays_after_it(site, monkeypatch):
    had = ask(site, show=["trends", "vo2 max of my cat"])["note"]
    monkeypatch.setattr(bears_on, "PARTS", tuple(p._replace(read=fails) if p.field == "limits" else p for p in bears_on.PARTS))
    assert ask(site, show=["trends", "vo2 max of my cat"])["note"] == f"Could not be read this time: limits. {had}"


def test_a_part_with_nothing_to_say_is_not_named(site):
    out = ask(site)
    assert not {"limits", "notes", "saved_workouts"} & {*out} and "Could not be read" not in out["note"]


def test_notes_that_cannot_be_read_do_not_fail_the_answer(site, monkeypatch, caplog):
    goal(site[1])
    before = ask(site)

    def broken(*sent):
        raise RuntimeError("my left knee")
    monkeypatch.setattr(memory, "told", broken)
    with caplog.at_level(logging.ERROR):
        out = ask(site)
    assert out["results"] == before["results"] and out["last_2_weeks"] == before["last_2_weeks"]
    assert out["note"].startswith("Could not be read this time: limits, notes, working towards, ") and "notes" in out["note"]
    assert "knee" not in said(out) + caplog.text


# ---------------------------------------------------------------- 1: the question that went

def test_what_matters_most_is_no_question_and_a_stored_answer_to_it_is_not_read(site):
    assert [q.name for q in questions.QUESTIONS] == ["next_step", "detail", "missed"]
    before = whole(site)
    with db.session_scope() as s:
        wants.keep(s, site[1], {"focus": "lift_heavier"})
    with db.new_session() as s:
        assert wants.of(s, site[1]).held == {} and wants.wishes(wants.of(s, site[1])) is None
    assert whole(site) == before
    assert "error" in account.update_settings(site[1], {"focus": "lose_weight"}, "claude")


def test_the_first_goal_offered_is_any_with_a_date_in_their_words(site):
    with db.session_scope() as s:
        wants.keep(s, site[1], dict.fromkeys((wants.TOWARDS, *questions.BY_NAME)))
    with db.new_session() as s:
        assert "any goal with a date, in their own words" in account.first_offer(s, site[1])


# ---------------------------------------------------------------- 2: one reader, one order

def test_the_order_is_theirs_then_the_nearest_end_then_the_newest_aim(site):
    uid = site[1]
    far, near = goal(uid, 120, 200), weight(uid, 78, 20)
    kept = ok(services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "aim": "hold", "low": 60}, "web"))["id"]
    old, new = note(uid, "Run 10 km", "aim", ["run"], 9), note(uid, "Sleep more", "aim", ["sleep"], 2)
    note(uid, "Bigger breakfast", "trying", ["breakfast"], 3)

    def read() -> list[tuple[str, int]]:
        with db.new_session() as s:
            m = page_reads._Moment(s, s.get(User, uid), page_reads.asked(uid, ["trends"])[0], TODAY)
            return [(one.kind, one.ref) for one in m.towards]
    assert read() == [("goal", near), ("goal", far), ("goal", kept), ("note", new), ("note", old)]
    place(uid, ("note", old), ("goal", kept))
    assert read() == [("note", old), ("goal", kept), ("goal", near), ("goal", far), ("note", new)]


def test_the_review_and_what_stands_beside_a_question_give_one_order(site):
    uid = site[1]
    squat, run, sleep = goal(uid), note(uid, "Run 10 km", "aim", ["run"], 9), note(uid, "Sleep more", "aim", ["sleep"], 2)
    for named in ((("note", run), ("goal", squat), ("note", sleep)), (("note", sleep), ("note", run), ("goal", squat))):
        place(uid, *named)
        words = [{run: "Run 10 km", squat: "Back Squat 120 kg", sleep: "Sleep more"}[ref] if kind == "note" else "Back Squat 120 kg"
                 for kind, ref in named]
        assert follows(whole(site), *words)
        assert follows(" ".join(ask(site, "What next?", show=["sleep"])["working_towards"]), *words)


# ---------------------------------------------------------------- 3 and 4: what a review starts with, and what follows

def test_a_review_starts_with_3_counts_the_rest_and_goes_on_with_what_they_are_about(site):
    uid = site[1]
    run, squat = note(uid, "Run 10 km without stopping", "aim", ["run"], 9), goal(uid)
    kids, sleep = note(uid, "Keep up with the kids", "aim", ["kids"], 8), note(uid, "Sleep more", "aim", ["sleep"], 7)
    lighter = weight(uid)
    place(uid, ("note", run), ("goal", squat), ("note", kids), ("note", sleep), ("goal", lighter))
    text = whole(site)
    assert text.startswith('"Run 10 km without stopping": ')
    assert follows(text, "Run 10 km", "Goal: Back Squat 120 kg", "Keep up with the kids", "2 more goals and aims are kept.", PARTS["cardio"])
    assert "Sleep more" not in text and "Body weight 78 kg" not in text
    assert parts_of(text)[:3] == ["cardio", "lifts", "body"]  # of all 5, and not of the 3 alone


def test_with_no_goal_and_no_aim_the_most_logged_comes_first(site):
    text = whole(site)
    assert text.startswith(PARTS["food"])  # 84 entries of food in 28 days, then a tie of 4 in the order of the table
    assert parts_of(text) == ["food", "maintenance", "body", "sessions", "cardio", "weeks", "lifts", "muscles"]
    with db.session_scope() as s:  # a hundred of them, all before the 28 days that count
        s.add_all([ActivityCardio(user_id=site[1], exercise_id=s.scalar(select(Exercise.id).where(Exercise.name == "Outdoor Walk")),
                                  date=ago(40 + n), minutes=1, logged_by="web", dedupe_key=f"walk {n}") for n in range(100)])
    assert parts_of(whole(site))[:4] == ["food", "maintenance", "body", "sessions"]
    for n in range(27):
        ok(services.log_cardio(site[1], {"date": ago(n).isoformat(), "exercise": "Outdoor Walk", "minutes": 1, "allow_repeat": True}, "web"))
    assert parts_of(whole(site).replace("57 cardio", "30 cardio").replace("37 cardio", "30 cardio"))[:4] == [
        "food", "maintenance", "cardio", "weeks"]


def test_a_day_said_to_be_a_training_day_is_no_entry(site):
    before = parts_of(whole(site))
    mark(site[1], "training", "trained", *range(1, 27))
    assert parts_of(whole(site)) == before


def test_the_takeaway_is_what_leads_and_the_parts_it_is_about(site):
    uid = site[1]
    with db.session_scope() as s:
        wants.keep(s, uid, {"detail": "takeaway"})
    assert parts_of(whole(site)) == ["food"]
    note(uid, "Run 10 km", "aim", ["run"], 9)
    text = whole(site)
    assert parts_of(text) == ["cardio"] and "There is also food, " in text
    goal(uid)
    assert parts_of(whole(site)) == ["lifts", "cardio"]


# ---------------------------------------------------------------- 5 and 6: what is said of each

def test_a_goal_with_nothing_logged_says_so_and_what_to_log(site):
    goal(site[1], 140, kind="lift", exercise="Deadlift", start_value=100)
    [first, _] = [whole(site).split(" it shows here.")[0], ""]
    assert first.startswith("Goal: Deadlift 140 kg by ")
    assert first.endswith(". Nothing is logged for it yet, so nobody can tell. Log Deadlift and")
    assert "not enough data" not in first


def test_a_time_goal_with_nothing_logged_names_the_distance_to_log(site):
    goal(site[1], 100, kind="cardio_best", exercise="Swimming", distance_km=2, start_value=120)
    assert "Log Swimming of 2 km or more and it shows here." in whole(site)


@pytest.mark.parametrize("text, about, words", [
    ("Run 10 km", ["run"], '"Run 10 km": run on 4 days in the last 28 days, last on Wed 23 Dec.'),
    ("Strong legs", ["squat", "run"], '"Strong legs": Back Squat and run on 8 days in the last 28 days, last on Wed 23 Dec.'),
    ("A proper breakfast", ["breakfast"], '"A proper breakfast": breakfast on 28 days in the last 28 days, last on Sun 27 Dec.'),
    ("Sleep more", ["sleep"], '"Sleep more": sleep on 28 days in the last 28 days, last on Sun 27 Dec.'),
    ("Swim across the lake", ["swim"], '"Swim across the lake": nothing is logged for it yet, so nobody can tell. Log swim and it shows here.'),
    ("Keep up with the kids", ["kids"], '"Keep up with the kids": nothing that Spotter logs is tied to it, so nobody can tell. Log '
                                        "what is done for it, such as walks or sleep, and name that in the aim."),
])
def test_an_aim_gets_their_words_and_what_the_log_holds_on_it(site, text, about, words):
    note(site[1], text, "aim", about, 3)
    assert whole(site).startswith(words)


def test_an_aim_last_logged_before_these_days_says_when(site):
    ok(services.log_cardio(site[1], {"date": ago(60).isoformat(), "exercise": "Badminton", "minutes": 45}, "web"))
    note(site[1], "Better at badminton", "aim", ["badminton"], 3)
    assert whole(site).startswith('"Better at badminton": no Badminton in the last 28 days, last on Wed 28 Oct.')


def test_a_smaller_waist_is_found_by_the_tape(site):
    ok(services.log_measurement(site[1], {"kind": "waist", "value": 88, "date": ago(2).isoformat()}, "web"))
    note(site[1], "A smaller waist", "aim", ["waist"], 3)
    days = whole(site).split('"A smaller waist": waist on ')[1]
    assert "last on Fri 25 Dec" in days


# ---------------------------------------------------------------- 7: one that is behind

@pytest.fixture
def short(site):
    """An aim, then a squat goal that is behind."""
    uid = site[1]
    ref, run = goal(uid), note(uid, "Run 10 km", "aim", ["run"], 9)
    behind(uid, ref, 90, 140)
    place(uid, ("note", run), ("goal", ref))
    return site


NAMED = "Goal: Back Squat 140 kg by Tue 26 Jan 2027."
LEFT = "99.2 kg now, from 90 kg: 40.8 kg to go by Tue 26 Jan 2027."  # nothing says "behind": it says what is left, and by when
STANDS = f"{NAMED} {LEFT}"
PACE = " a week from here."


@pytest.mark.parametrize("pick, has, lacks", [
    ("when_asked", [NAMED, "Left out until asked: "], ["behind", "plan line", " to go", PACE]),
    ("briefly", [NAMED, f"Short of target: Back Squat 140 kg, {LEFT}"], ["behind", "plan line", STANDS, PACE]),
    ("straight", [STANDS], ["behind", "plan line", "Short of target", PACE]),
    ("push", [STANDS, "It needs +"], ["behind", "plan line", "Short of target"]),
])
def test_one_that_is_behind_stays_in_its_place_and_comes_up_as_they_picked(short, pick, has, lacks):
    with db.session_scope() as s:
        wants.keep(s, short[1], {"missed": pick})
    for over in ({}, {"over": "this week"}, {"over": "this month"}):
        text = whole(short, **over)
        assert follows(text, "Run 10 km", *has), (over, text)
        assert not [x for x in lacks if x in text], (over, text)
        assert text.count("Back Squat 140 kg") == (2 if pick == "briefly" else 1)
    if pick in ("when_asked", "briefly"):
        assert has[1] in whole(short)[whole(short).index("Weeks with"):]  # the last of it


def test_a_target_that_is_no_goal_comes_after_what_they_work_towards(monkeypatch, short):
    monkeypatch.setattr(review, "BY_DAYS", {1: lambda s, user, today, by_day, held, name: review.Miss(
        name, "over target", f"{name} high", f"{name.capitalize()} is high.") if name == "food" else None})
    for pick, words in (("straight", ["Run 10 km", STANDS, "Food is high.", PARTS["cardio"]]),
                        ("briefly", ["Run 10 km", NAMED, PARTS["cardio"], "Short of target: Back Squat", "Over target: food high."])):
        with db.session_scope() as s:
            wants.keep(s, short[1], {"missed": pick})
        assert follows(whole(short), *words)


def test_a_goal_past_the_first_3_that_is_behind_is_still_told(short):
    uid = short[1]
    others = [note(uid, f"Aim {n}", "aim", ["sleep"], n) for n in (1, 2, 3)]
    place(uid, *(("note", ref) for ref in others))
    with db.session_scope() as s:
        wants.keep(s, uid, {"missed": "straight"})
    text = whole(short)
    assert follows(text, "Aim 1", "Aim 3", "2 more goals and aims are kept.", STANDS.removeprefix("Goal: "), PARTS["lifts"])


# ---------------------------------------------------------------- 8: a week, a month, the page

@pytest.mark.parametrize("over, words", [
    ("this week", "run on 1 day from 21 to 27 Dec, last on Wed 23 Dec."), ("7d", "run on 1 day in these 7 days, last on Wed 23 Dec."),
    ("last month", "run on 4 days from 1 to 30 Nov, last on Wed 25 Nov."), ("this month", "run on 4 days from 1 to 27 Dec, last on Wed 23 Dec.")])
def test_a_week_and_a_month_start_the_same_way(site, over, words):
    note(site[1], "Run 10 km", "aim", ["run"], 3)
    out = ask(site, over=over, show=["trends"])
    assert out["summary"] == out["results"][0]["says"][0] == f'"Run 10 km": {words}'
    assert out["results"][0]["says"][1].startswith("Cardio: ")
    assert "working_towards" not in out


@pytest.mark.parametrize("over", [None, "this week"])
def test_a_page_draws_in_the_order_its_words_have(site, over):
    uid = site[1]

    def drawn() -> list[str]:
        shown = page_reads.shown(uid, page_reads.asked(uid, ["trends"], over)[0])
        return [name for d in shown.drawings for r in d.data if (name := pieces.read_name(r)) != "trends"]
    assert drawn()[:2] == ["food", "weight"]
    run, squat = note(uid, "Run 10 km", "aim", ["run"], 3), goal(uid)
    place(uid, ("note", run), ("goal", squat))
    assert drawn()[:2] == ["cardio", "lift:back-squat"]
    lead = page_reads.shown(uid, page_reads.asked(uid, ["trends"], over)[0]).lead
    assert lead.startswith('"Run 10 km": run on ')


# ---------------------------------------------------------------- 9: a figure they never want to hear

def test_a_goal_about_a_figure_they_never_want_to_hear_is_in_none_of_it(site):
    uid = site[1]
    weight(uid)
    note(uid, "Run 10 km", "aim", ["run"], 3)
    assert "78 kg" in whole(site)
    note(uid, "Do not talk about my weight", "limit", ["weight"], 1, unsaid=["weight"])
    for more in ({}, {"over": "this week"}, {"show": ["cardio"]}):
        out = ask(site, **more)
        left = said({name: held for name, held in out.items() if name != "limits"})
        assert "78 kg" not in left and "Body weight" not in left and "Run 10 km" in left, more
    assert "78 kg" not in review.get_trends(uid)["summary"] and "more goal" not in review.get_trends(uid)["summary"]
    assert "78 kg" not in said(ok(log.get_log_page(uid))["standing"])


# ---------------------------------------------------------------- 10: beside the figures

def test_what_they_work_towards_stands_before_the_figures_and_repeats_nothing(site):
    uid = site[1]
    refs = [note(uid, f"Aim number {n}", "aim", ["run"], n) for n in range(1, 6)]
    out = ask(site)
    assert list(out)[:2] == ["working_towards", "results"]
    assert [x.split('"')[1] for x in out["working_towards"]] == ["Aim number 4", "Aim number 5"]
    assert all(f"Aim number {n}" in out["summary"] for n in (1, 2, 3))
    for shown in ("sleep", "squat"):  # about something, so no broad question, and its figures say nothing of them
        out = ask(site, show=[shown])
        assert list(out).index("working_towards") > list(out).index("results") and len(out["working_towards"]) == len(refs)


def test_words_that_are_cut_say_so():
    long = "Keep up with the kids on the big hill " * 6
    assert review.quoted("Keep  up\nwith the kids") == '"Keep up with the kids"'
    assert review.quoted(long).endswith('", cut short') and len(review.quoted(long)) < 175


def test_an_aim_too_long_for_the_review_stands_whole_beside_it(site):
    text = "Run 10 km " + "and then some more " * 20 + "by the river"
    note(site[1], text, "aim", ["run"], 3)
    out = ask(site)
    assert "by the river" not in out["summary"] and text in out["working_towards"][0]
