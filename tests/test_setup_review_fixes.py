"""What a review of the first-time set-up found (contract first-time-set-up.md, section G): a next weight where the sides differ,
Skip all beside an answer from a chat, the day of an answer, additions left out everywhere by one rule, a review that keeps its
warnings and says what it is not, and a page and an answer that lose nothing that was asked for. Made-up records in the switched
stores, on Thu 17 Dec 2026. No network, no clock but the test's."""
import random
import re
from datetime import datetime, timedelta, timezone
from html import unescape

import pytest

from app import db, details, lifting, links, pieces, rules, services, web
from app.models import User
from app.services import common, data, due, fields, happened, log as log_service, page_reads, progress, review, wants
from app.shapes import EVENT, NUMBER
from tests.test_consent_web import web_client as web_client_with_policy  # noqa: F401
from tests.test_day_people import say
from tests.test_figures_targets import sets as set_targets  # noqa: F401 - a fixture
from tests.test_index import plans
from tests.test_lifting import UP, SAME, day, sets, short
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_review import MISSED, aims_to, chat, eats, full as full_of, keep, page, said_in  # noqa: F401
from tests.test_setup_pages import NAMES, answer, held, only_user, post, sign_in
from tests.test_web import NO_WEB, client, seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def sets_of(set_targets):  # noqa: F811
    return set_targets


@pytest.fixture
def full(diary, set_targets):  # noqa: F811
    return full_of.__wrapped__(diary, set_targets) if hasattr(full_of, "__wrapped__") else full_of(diary, set_targets)


def summary(uid) -> str:
    return ok(review.get_trends(uid))["summary"]


# ================================================================ 1. a next weight where the sides differ

BEFORE, LAST = day(0), day(3)


def after(one, two, aim=8, steps=()):
    return lifting.next_weight([(BEFORE, sets(one)), (LAST, sets(two))], aim, steps, LAST)


def test_a_weight_counts_when_every_side_lifted_it():
    found = after("30x9L 20x6R", "30x9L 20x6R")
    assert (found.rule, found.weight_kg, found.lacks) == (SAME, 20, (short(BEFORE, 2, 6), short(LAST, 2, 6)))
    assert found.lighter == ((BEFORE, "right"), (LAST, "right"))
    found = after("30x9L 20x9R", "30x9L 20x9R")
    assert (found.rule, found.weight_kg) == (UP, 22.5) and {x.details["side"] for _, _, x in found.read} == {"right"}
    # The stronger side's lighter sets after are read no more than any lighter set is.
    assert after("30x9L 20x3L 20x9R", "30x9L 20x3L 20x9R").weight_kg == 22.5
    # Another side in each workout, and sets with no side said as one more.
    found = after("20x9L 30x9R", "30x9L 20x9R")
    assert (found.weight_kg, found.lighter) == (22.5, ((BEFORE, "left"), (LAST, "right")))
    assert after("30x9 20x9L", "30x9 20x9L").lighter == ((BEFORE, "left"), (LAST, "left"))
    assert after("20x9 30x9L", "20x9 30x9L").lighter == ((BEFORE, None), (LAST, None))
    # A side that lifted nothing for reps: no weight counts. Its warm-ups alone name no side of the work.
    assert after("30x9L 0x9R", "30x9L 0x9R").stop == lifting.NO_WEIGHT
    assert after("30x9L w20x9R", "30x9L w20x9R").weight_kg == 32.5
    assert lifting.steps_used([(BEFORE, sets("30x9L 20x9R")), (LAST, sets("35x9L 22.5x9R"))]) == [2.5]


def test_with_no_side_or_equal_sides_a_weight_counts_as_it_did():
    """What the rule goes by in a workout, against the rule before: its heaviest weight, and every set at it."""
    r = random.Random(7)
    for _ in range(3000):
        one = [f"{'w' * (r.random() < .2)}{r.choice((0, 40, 60, 60, 62.5, 80))}x{r.randint(1, 13)}" for _ in range(r.randint(1, 5))]
        for held in (sets(" ".join(one)), sets(" ".join(f"{x}{side}" for x in one for side in "LR"))):
            working = [(n, x) for n, x in enumerate(held, 1) if not x.details.get("warm_up") and x.weight_kg > 0]
            top = max((x.weight_kg for _, x in working), default=None)
            assert lifting._top(held) == top and lifting._at_top(held) == [(n, x) for n, x in working if x.weight_kg == top]
            found = lifting.next_weight([(BEFORE, held), (LAST, held)], 8, [], LAST)
            assert found.lighter == ()


def sided(diary, n, *rows, lift="Bench Press"):  # noqa: F811
    session = diary.lift(ago(n), *[(lift, kg, reps) for kg, reps, _ in rows])
    for row, (_, _, side) in zip(session.sets, rows):
        row.details = details.dump({"side": side} if side else {})


def test_the_words_say_which_side_a_next_weight_goes_by(diary):  # noqa: F811
    uid = diary.uid
    for n in (5, 2):
        sided(diary, n, (30, 9, "left"), (20, 9, "right"))
    diary.save()
    told = chat(uid, "next weight for Bench Press for 8 reps")["results"][0]["says"]
    assert "says 22.5 kg next" in told[0]
    assert "It goes by the side that lifted less: right on 12 Dec and on 15 Dec." in told
    ok(services.save_routine(uid, {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 2, "reps": 8}]}, "claude"))
    with db.new_session() as s:
        m = page_reads._Moment(s, s.get(User, uid), due.NO_ASK, DAY)
        assert due._short(m, "Bench Press", 8) == "22.5 kg, a large step of over 10%, by the side that lifted less: right"
        assert due._short(m, "Bench Press", 9).endswith("), by the side that lifted less: right")
    for n in (1, 0):
        sided(diary, n, (30, 9, "left"), (0, 9, "right"))
    diary.save()
    assert "with no weight that each side lifted for reps." in chat(uid, "next weight for Bench Press for 8 reps")["results"][0]["says"][0]


# ================================================================ 2 and 3. Skip all, and the day of an answer

def test_skip_all_leaves_an_answer_given_in_a_chat_meanwhile(client, monkeypatch):  # noqa: F811
    sign_in(client)
    uid, read = only_user().id, web.held_wants

    def then_a_chat(user_id):
        out = read(user_id)
        answer(next_step="always", detail=None)
        return out
    monkeypatch.setattr(web, "held_wants", then_a_chat)
    assert post(client, "/start", skip="all", missed="push").status_code == 303
    assert held(uid) == {**dict.fromkeys(NAMES), "next_step": "always"}


def test_skip_all_with_every_question_asked_changes_nothing(client):  # noqa: F811
    sign_in(client)
    uid = answer(**dict.fromkeys(NAMES))
    answer(missed="push")
    assert post(client, "/start", skip="all").headers["location"].endswith("?saved=unchanged")
    assert held(uid)["missed"] == "push"


def test_the_day_of_an_answer_is_that_of_its_last_change(person, monkeypatch):  # noqa: F811
    now = [datetime(2026, 12, 1, 9, tzinfo=timezone.utc)]
    monkeypatch.setattr(db, "utcnow", lambda: now[0])

    def kept(**values):
        now[0] += timedelta(days=1)
        with db.session_scope() as s:
            wants.keep(s, person, values)
        with db.new_session() as s:
            return {name: row.at.day for name, row in wants._rows(s, person).items()}
    assert kept(detail="takeaway", missed=None) == {"detail": 2, "missed": 2}
    assert kept(detail="takeaway", missed=None) == {"detail": 2, "missed": 2}
    assert kept(detail="key_numbers", missed="push") == {"detail": 4, "missed": 4}
    assert kept(detail="key_numbers", missed=None) == {"detail": 4, "missed": 5}


# ================================================================ 4. the goals that come along in get_data

@pytest.mark.parametrize("way", MISSED)
def test_a_goal_that_comes_along_in_get_data_goes_by_the_rule_of_every_addition(full, way):
    keep(full, missed=way)
    for sent in ({"area": "lift_sets"}, {"area": "lift_sets", "to_date": ago(1).isoformat()}, {"area": "days"}):
        lines = {goal["label"]: goal["plan_line"] for goal in ok(services.get_data(full, sent))["goals"]}
        assert "Bench Press 107 kg" in lines and ("Back Squat 200 kg" in lines) == (way != "when_asked"), sent
        if way != "when_asked":
            assert ("It needs +" in lines["Back Squat 200 kg"]) == (way == "push"), sent


def test_a_goal_left_out_takes_no_place_and_is_in_no_count(full, monkeypatch):
    monkeypatch.setattr(data, "GOALS_MOST", 1)
    keep(full, missed="when_asked")
    out = ok(services.get_data(full, {"area": "lift_sets"}))
    assert [goal["label"] for goal in out["goals"]] == ["Bench Press 107 kg"] and "more open goal" not in out.get("note", "")
    keep(full, missed="briefly")
    assert "1 more open goal: get_figures, with show goals, has them all." in ok(
        services.get_data(full, {"area": "lift_sets"}))["note"]


# ================================================================ 5 and 6. this week

def test_this_week_on_the_day_page_begins_on_monday(diary, sets_of):  # noqa: F811
    sets_of(diary.uid, 60, workouts=4)
    for n in (6, 5, 4, 2, 0):  # Friday, Saturday and Sunday, then Tuesday and today
        diary.lift(ago(n), ("Bench Press", 80, 5))
    diary.save()
    assert "Bench Press done: 2 of 4 workouts this week." in chat(diary.uid, "day")["results"][0]["says"][0]
    say(diary.uid, "trained", 1)
    assert "3 of 4 workouts this week." in page(diary.uid, "day")["lead"]


@pytest.mark.parametrize("last_week, missed", [((6,), True), ((6, 5, 4), False)])
def test_a_weekly_target_the_review_calls_missed_is_on_no_day_page_of_who_wants_it_when_asked(diary, sets_of, last_week, missed):  # noqa: F811
    sets_of(diary.uid, 60, workouts=3)
    for n in (*last_week, 0):
        diary.lift(ago(n), ("Bench Press", 80, 5))
    diary.save()
    for way in MISSED:
        keep(diary.uid, missed=way)
        wanted = "1 workout this week." if missed and way == "when_asked" else "1 of 3 workouts this week."
        assert wanted in page(diary.uid, "day")["lead"], way


@pytest.mark.parametrize("today, words", [
    (lambda d: say(d.uid, "trained", 0), ""), (lambda d: None, ""),
    (lambda d: (d.cardio(ago(0), "Outdoor Run", 20), d.save()), " This week: 20 so far, 70 min to go by Sunday."),
    (lambda d: say(d.uid, "rest", 0, 1, 2, 3), " This week: 0 so far, 90 min to go by Sunday.")])
def test_what_is_left_of_a_week_is_said_only_of_a_week_that_is_known(diary, sets_of, today, words):  # noqa: F811
    sets_of(diary.uid, 60, cardio=90)
    diary.cardio(ago(6), "Outdoor Run", 30)
    diary.save()
    today(diary)
    keep(diary.uid, missed="push")
    said = summary(diary.uid)
    assert said.startswith(f"Cardio last week: 30 of 90 min logged.{words} ") and said.count(" This week: ") == bool(words), said


# ================================================================ 7 and 8. several things asked for together

@pytest.mark.parametrize("first, then", [("what should I lift today", "trends"), ("trends", "what should I lift today"),
                                         ("trends", "day"), ("trends", "goals"), ("trends", None)])
def test_a_review_beside_something_else_loses_neither(full, first, then):
    show = [x for x in (first, then) if x]
    ask, unread = page_reads.asked(full, show)
    assert not unread
    held, whole = page_reads.shown(full, ask), summary(full)
    printed = " ".join([*(held.paragraphs or [held.lead]), *(s for d in held.drawings for r in d.data for s in r.says),
                        *(s for d in held.drawings for s in d.says)])
    for name in show:
        alone = page_reads.shown(full, page_reads.asked(full, [name])[0])
        assert alone.lead in printed, name
    assert whole in printed and bool(held.paragraphs) == (first == "trends")


def test_the_page_prints_both_answers(site, web_client, diary):  # noqa: F811
    client, _, uid, _ = site
    own = Diary(uid)
    own.lift(ago(2), ("Bench Press", 60, 8))
    own.save()
    ask, _ = page_reads.asked(uid, ["what should I lift today", "trends"])
    got = client.get(links.VIEW_PATH + "?" + pieces.query(ask))
    assert got.status_code == 200
    text = " ".join(re.sub(r"<[^>]+>", " ", unescape(got.text.split("<main")[1])).split())
    assert page_reads.shown(uid, ask).lead.replace("\u00a0", " ") in text.replace("\u00a0", " ") and "No weigh-ins yet" in text


@pytest.mark.parametrize("room", range(1_200, 4_000, 200))
def test_what_a_review_must_keep_is_kept_for_it_however_late_it_comes(full, monkeypatch, room):
    keep(full, missed="push")
    with db.new_session() as s:
        whole = review.build(s, s.get(User, full), DAY, wants.of(s, full))
    must = [line.text for line in whole.lines if line.sort in review.KEPT]
    assert len(must) > 4
    monkeypatch.setattr(page_reads, "MAX_BYTES", page_reads.KEEP_FREE + room)
    out = chat(full, "what should I lift today", "next weight for Bench Press for 8 reps", "next weight for Back Squat for 8 reps", "trends")
    told = " ".join(out["results"][-1]["says"])
    assert out["results"][-1]["show"] == "trends" and [text for text in must if text not in told] == []


# ================================================================ 9 and 10. what stays when a part or a goal is left out

@pytest.mark.parametrize("about", [None, "Bench Press", "sets", "weight", "food", "cardio"])
def test_a_warning_stays_where_its_figure_stays_and_goes_where_it_goes(diary, about):  # noqa: F811
    diary.lift(ago(2), ("Bench Press", 80, 5))
    for n in range(0, 28, 3):
        diary.weigh(ago(n), 80)
    for n in range(1, 21):
        diary.eat(ago(n), 2000)
    diary.save()
    say(diary.uid, "part", 3, about="food")
    averages, food = "The weekly averages of training leave out 3 weeks of the last 4", "Left out: Mon 14 Dec"
    if about:  # what a review starts with goes by what they work towards
        aims_to(diary.uid, "My aim", about)
    keep(diary.uid, detail="full")
    assert averages in summary(diary.uid) and food in summary(diary.uid)
    keep(diary.uid, detail="takeaway")
    out = ok(review.get_trends(diary.uid))
    assert out["sessions"]["per_week_4w"] == 1 and averages in out["summary"]  # the figure is there: so is what it lacks
    assert out["maintenance"] is None and food not in out["summary"]
    assert chat(diary.uid, "trends")["results"][0]["says"][0] == out["summary"] == page(diary.uid, "trends")["lead"]
    with db.new_session() as s:
        whole = review.build(s, s.get(User, diary.uid), DAY, wants.of(s, diary.uid))
    least = whole.within(lambda text: False)  # a warning that stands alone holds no sentence of another part back
    assert averages in least and least.startswith("The weekly averages")


def test_a_lifts_status_is_that_of_the_first_goal_that_is_left(diary):  # noqa: F811
    for n in range(0, 60, 3):
        diary.lift(ago(n), ("Bench Press", 80, 5), ("Back Squat", 100, 5))
    diary.save()
    goal = {"exercise_id": diary.ids["Bench Press"], "start_date": ago(40)}
    plans(diary.uid, goals=[{**goal, "start_value": 93, "target_value": 200, "target_date": ago(-20)},
                            {**goal, "start_value": 80, "target_value": 90, "target_date": ago(-60)}])
    for way in MISSED:
        keep(diary.uid, missed=way)
        out = review.told(diary.uid, progress.review(diary.uid))
        status = {row["exercise"]: row["goal_status"] for row in out["lifts"]}
        lift = review.told(diary.uid, progress.review(diary.uid, "Bench Press"))["lift"]
        assert status == {"Bench Press": lift["goal"]["status"], "Back Squat": None}
        assert (status["Bench Press"] == "behind") == (way != "when_asked"), way


# ================================================================ 11 to 13

@pytest.mark.parametrize("sent", [
    {"area": "days", "fields": ["date", "lift_sessions"], "totals": {"kcal": ["sum"]}},
    {"area": "days", "fields": ["date", "kcal"], "totals": {"kcal": ["sum"]}},
    {"area": "days", "fields": ["date"], "totals": {"kcal": ["max"]}},
    {"area": "food", "totals": {"kcal": ["sum"]}}, {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}}])
def test_the_totals_of_a_single_day_are_that_days_figures(diary, sent):  # noqa: F811
    for n in (4, 3):
        diary.eat(ago(n), 900)
    diary.save()
    say(diary.uid, "part", 3, about="food")
    one = {"from_date": ago(3).isoformat(), "to_date": ago(3).isoformat()}
    said = "Food may not be whole, so its figure is only what was logged: 14 Dec ("
    assert ok(services.get_data(diary.uid, {**sent, **one}))["note"].count(said) == 1
    assert "may not be whole" not in ok(services.get_data(diary.uid, {**sent, "from_date": ago(4).isoformat(),
                                                                      "to_date": ago(4).isoformat()})).get("note", "")


def test_a_count_of_no_workouts_says_what_is_not_in_it(diary):  # noqa: F811
    for n in (400, 30, 5, 4, 2):
        diary.cardio(ago(n), "Outdoor Run", 30)
    diary.climb(ago(2), "V4")
    diary.save()
    said = ["No workouts logged yet.", "Not counted: 5 cardio entries and 1 climb."]
    assert chat(diary.uid, "workouts")["results"][0]["says"] == said
    shown = page_reads.shown(diary.uid, page_reads.asked(diary.uid, ["workouts"])[0])
    assert shown.lead == " ".join(said)
    assert chat(diary.uid, "workouts", on=(ago(2), ago(2)))["results"][0]["says"] == said
    diary.lift(ago(9), ("Bench Press", 80, 5))
    diary.save()
    assert chat(diary.uid, "workouts", on=(ago(2), ago(2)))["results"][0]["says"] == [
        "Workouts: none on Tue 15 Dec.", "Not counted: 1 cardio entry and 1 climb."]


def test_nothing_at_all_logged_has_nothing_that_is_not_counted(diary):  # noqa: F811
    assert chat(diary.uid, "workouts")["results"][0]["says"] == ["No workouts logged yet."]


@pytest.mark.parametrize("more", [{}, {"mode": "correction"}, {"mode": "total", "proposal": ""}])
def test_an_action_with_no_proposal_is_refused_by_its_own_name_in_a_batch_too(site, more):  # noqa: F811
    client, token, *_ = site
    sent = [{"kind": "bodyweight", "details": {"kg": 80}}, {"kind": "bodyweight", "details": {"kg": 79.6, "action": "confirm", **more}}]
    out = call(client, token, "log", items=sent)
    [problem] = out["errors"]
    assert (problem["item"], problem["error"]) == (1, "invalid_confirmation") and "leave details.action out" in problem["fix"]
    assert "mode" not in problem["message"]


# ================================================================ 14. what the review is not

def number(uid, about, n, value=6, **more):
    ok(happened.log(uid, NUMBER, {"about": about, "value": value, "date": ago(n).isoformat(), **more}, "claude"))


def also(uid) -> str | None:
    found = re.search(r"There is also (.*?), when asked\.", summary(uid))
    return found and found[1]


def test_a_review_names_what_else_is_logged_that_it_says_nothing_about(diary):  # noqa: F811
    diary.weigh(ago(1), 80), diary.eat(ago(1), 2000), diary.lift(ago(1), ("Bench Press", 80, 5)), diary.cardio(ago(1), "Outdoor Run", 30)
    for n in (1, 2, 3):
        diary.measure(ago(n), "sleep_hours", 7)
    diary.measure(ago(28), "hips", 90)  # a day too old
    diary.save()
    say(diary.uid, "rest", 2), say(diary.uid, "all", 1, about="food")  # what is said of a day is what its parts rest on
    assert also(diary.uid) == "sleep"
    for n in (4, 5):
        diary.measure(ago(n), "waist", 90)
    diary.climb(ago(27), "V4")
    diary.save()
    number(diary.uid, "energy", 3), number(diary.uid, "energy", 2)
    assert also(diary.uid) == "sleep, energy, waist and climbs"
    number(diary.uid, "test", 3, 40, word="Grip", unit="kg")
    ok(happened.log(diary.uid, EVENT, {"about": "ill", "word": "flu", "date": ago(3).isoformat()}, "claude"))
    ok(happened.log(diary.uid, EVENT, {"about": "race", "date": ago(-30).isoformat()}, "claude"))
    assert also(diary.uid) == "sleep, energy, waist, Grip, climbs and events"
    number(diary.uid, "mood", 3), number(diary.uid, "hunger", 3)
    left = {None: "food, workouts, cardio, weeks in a row, maintenance calories, main lifts, sets by muscle, ",
            "Bench Press": "body weight, food, workouts, cardio, weeks in a row, maintenance calories, sets by muscle, "}
    for about in left:
        if about:
            aims_to(diary.uid, "My aim", about)
        for detail in ("full", "key_numbers", "takeaway"):
            keep(diary.uid, detail=detail)
            parts = left[about] if detail == "takeaway" else ""
            assert also(diary.uid) == f"{parts}sleep, energy, waist, Grip, climbs, events and 2 others"
            told = summary(diary.uid)
            assert chat(diary.uid, "trends")["results"][0]["says"][0] == told == page(diary.uid, "trends")["lead"]
            assert told in " ".join(page(diary.uid, "trends")["paragraphs"])
    for name in ("sleep", "energy", "waist", "Grip", "climbs", "events"):  # each is a name that can be asked for
        assert not page_reads.asked(diary.uid, [name])[1], name


def test_every_area_of_entries_is_in_a_part_or_is_named():
    spoken = {area for part in review.PARTS.values() for area in part.areas}
    assert spoken <= set(fields.SUMMARY_AREAS) and set(fields.SUMMARY_AREAS) - spoken == {"climbs", "measurements", "events", "numbers"}


def test_what_else_is_logged_is_the_first_to_be_cut(full):
    number(full, "energy", 3)
    keep(full, missed="briefly")
    with db.new_session() as s:
        whole = review.build(s, s.get(User, full), DAY, wants.of(s, full))
    assert "There is also energy, when asked." in whole.summary
    size = len(whole.summary)
    assert whole.within(lambda text: len(text) < size) == whole.summary.replace("There is also energy, when asked. ", "")


def test_a_days_log_says_it_as_the_review_does(diary):  # noqa: F811
    diary.weigh(ago(1), 80), diary.measure(ago(1), "waist", 90)
    diary.save()
    assert ok(log_service.get_log_page(diary.uid))["standing"]["trend"] == summary(diary.uid)


# ================================================================ 15. a next weight goes by one current run of its own workouts

HEAVY, LIGHT = "100x5 100x6", "60x12 60x13"


def heavy_then_light(*heavy, weeks=26):
    held = [(day(n), sets(HEAVY)) for n in heavy] + [(day(7 * n), sets(LIGHT)) for n in range(1, weeks + 1)]
    return sorted(held, key=lambda w: w[0]), day(7 * weeks)


@pytest.mark.parametrize("heavy, weight", [
    ((0, 3), None), ((0, 3, 6, 10, 181), None), ((0, 3, 6, 10, 178, 181), 102.5), ((160, 181), 102.5), ((170, 175), 102.5)])
def test_the_workouts_a_next_weight_goes_by_have_no_break_between_them_or_since(heavy, weight):
    held, today = heavy_then_light(*heavy)
    theirs = lifting.done_for(held, 5, [12])
    assert [d for d, _ in theirs] == [day(n) for n in heavy]
    found = lifting.next_weight(held, 5, [], today, theirs=theirs)
    assert found.weight_kg == weight and found.stop == (None if weight else lifting.FEW)
    assert lifting.next_weight(held, 12, [], today, theirs=lifting.done_for(held, 12, [5])).weight_kg == 62.5


# ================================================================ 16. a lift of one's own

def test_a_lift_of_ones_own_counts_as_what_it_is_a_kind_of_for_its_person_alone(person, make_user):  # noqa: F811
    uid, other = person, make_user().id
    for user_id, linked in ((uid, "Back Squat"), (other, "Bench Press")):
        own = Diary(user_id)
        own.mine("SSB Squat", linked=linked)
        own.lift(ago(2), ("SSB Squat", 100, 5), ("SSB Squat", 100, 5))
        own.save()
        keep(user_id, detail="full")
    for first, then in ((uid, other), (other, uid), (None, uid)):
        rules.OWN.set(rules.NO_ONE)
        if first:
            with db.new_session() as s:
                common.own(s, first)
        said = summary(then)
        assert ("thighs 2" in said or "quadriceps 2" in said) == (then == uid) and ("chest 2" in said) == (then == other), said
        assert "Sets by muscle" in said


# ================================================================ 17 and 10. one judgment of a target

def test_a_target_that_exercise_adds_to_is_not_missed_where_the_day_allows_more(diary, sets_of):  # noqa: F811
    sets_of(diary.uid, 60, food=2000)
    eats(diary, *range(1, 7), kcal=2300, burned=500)
    for add in (True, False):
        ok(services.update_settings(diary.uid, {"add_back_exercise_kcal": add}, "web"))
        keep(diary.uid, missed="when_asked")
        assert ok(review.get_trends(diary.uid))["calories"]["target_kcal"] == (2000 if add else None)
        keep(diary.uid, missed="straight")
        assert ("Food in the last 7 days" in summary(diary.uid)) == (not add)


@pytest.mark.parametrize("minutes", [20, 90])
def test_the_target_beside_a_week_of_cardio_goes_by_the_review(diary, sets_of, minutes):  # noqa: F811
    sets_of(diary.uid, 60, cardio=60)
    for n in (1, 8, 15, 22):
        diary.cardio(ago(n), "Outdoor Run", minutes)
    diary.save()
    for way in MISSED:
        keep(diary.uid, missed=way)
        out = review.told(diary.uid, progress.review(diary.uid, "Outdoor Run"))["cardio"]["week"]
        assert out == {"minutes": minutes, "target_minutes": None if minutes < 60 and way == "when_asked" else 60}
        assert out["target_minutes"] == ok(review.get_trends(diary.uid))["cardio"]["target_minutes"]


# ================================================================ 8, 12, 18 and 19, wider

@pytest.mark.parametrize("room", [100, 300, 600, 900])
def test_what_a_review_must_keep_stands_with_no_room_for_it(full, monkeypatch, room):
    keep(full, missed="push")
    with db.new_session() as s:
        whole = review.build(s, s.get(User, full), DAY, wants.of(s, full))
    monkeypatch.setattr(page_reads, "MAX_BYTES", page_reads.KEEP_FREE + room)
    [out] = chat(full, "trends")["results"]
    assert [line.text for line in whole.lines if line.sort in review.KEPT and line.text not in out["says"][0]] == []


@pytest.mark.parametrize("show", ["workouts", "workouts against the time before", "workouts by sleep", "workouts by weekday",
                                  "workouts by month", "workouts by start", "workouts by length"])
def test_none_ever_says_what_is_not_counted_whatever_was_asked(diary, show):  # noqa: F811
    diary.cardio(ago(30), "Outdoor Run", 30)
    diary.climb(ago(2), "V4")
    diary.save()
    for more in ({}, {"over": "spring"}, {"over": "4w"}):
        ask, unread = page_reads.asked(diary.uid, [show], **more)
        if not ask.wants:
            assert unread
            continue
        says = [x for r in page_reads.answer(diary.uid, ask)["results"] for x in r["says"]]
        assert "Not counted: 1 cardio entry and 1 climb." in says, (show, more, says)


def test_that_the_last_day_is_not_known_stands_with_the_first_and_the_likely_one(diary):  # noqa: F811
    r, level = random.Random(0), 95.0
    for n in range(120, -1, -2):
        level -= .06 + r.gauss(0, .25)
        diary.weigh(ago(n), round(level + r.gauss(0, .3), 1))
        diary.lift(ago(n), ("Bench Press", round(80 + (120 - n) * .05 + r.gauss(0, 2.2), 1), 1))
    diary.save()
    out = chat(diary.uid, "weight to 88 kg")
    said = out["results"][0]["says"][0]
    assert "How late it can be is not clear yet." in said and "How late it can be is not clear yet." in out["summary"], out
    shown = page_reads.shown(diary.uid, page_reads.asked(diary.uid, ["weight to 88 kg"])[0])
    first = " ".join([shown.lead, *(s for d in shown.drawings for s in d.says), *(s for d in shown.drawings for x in d.data for s in x.says)])
    assert "How late it can be is not clear yet." in first


def test_with_no_workout_ever_an_aim_to_train_says_so_first_and_the_weeks_say_nothing(diary):  # noqa: F811
    diary.weigh(ago(1), 80)
    diary.save()
    for first in ("Body weight 80 kg now", '"Train every week": '):
        for detail in ("full", "key_numbers", "takeaway"):
            keep(diary.uid, detail=detail)
            told = summary(diary.uid)
            assert told.startswith(first) and "weeks in a row" not in told and "week with a workout" not in told, told
        if first.startswith("Body"):
            aims_to(diary.uid, "Train every week", "workouts")


# ================================================================ 20 and 21. a day that is not known in full

FOOD = "Food may not be whole, so its figure is only what was logged: "


@pytest.mark.parametrize("sent, days", [
    ({"group_by": ["week"], "totals": {"kcal": ["sum"]}}, "10 Dec, 14 Dec"), ({"totals": {"kcal": ["sum"]}}, "10 Dec, 14 Dec"),
    ({"group_by": ["month"], "totals": {"kcal": ["max"], "protein_g": ["per_day"]}}, "10 Dec, 14 Dec"),
    ({"group_by": ["day"], "totals": {"kcal": ["per_day"]}}, None), ({"totals": {"kcal": ["per_day"]}}, None),
    ({"group_by": ["week"], "totals": {"kcal": ["per_day"]}}, None),
    ({"group_by": ["meal"], "totals": {"kcal": ["share"]}}, "10 Dec, 14 Dec")])
def test_a_figure_is_marked_exactly_when_a_day_of_food_not_whole_is_in_it(diary, sent, days):  # noqa: F811
    for n in range(1, 12):
        diary.eat(ago(n), 2000, protein=100)
    diary.save()
    say(diary.uid, "part", 3, 7, about="food")
    note = ok(services.get_data(diary.uid, {"area": "food", **sent})).get("note", "")
    assert (f"{FOOD}{days} (only part logged)." in note) if days else "so its figure" not in note, note


TRAINED = ("9 days of training were said with no details, so what they held is in no figure here: 27 Nov, 28 Nov, 29 Nov, 30 Nov, "
           "1 Dec, 2 Dec, 3 Dec, 4 Dec, 5 Dec.")


@pytest.mark.parametrize("sent, marked", [
    ({"area": "days", "fields": ["date", "lift_sessions"]}, True), ({"area": "days"}, True),
    ({"area": "days", "group_by": ["week"], "totals": {"lift_sessions": ["sum"]}}, True),
    ({"area": "days", "group_by": ["week"], "totals": {"cardio_minutes": ["avg"]}}, True),
    ({"area": "days", "group_by": ["week"], "totals": {"kcal": ["sum"]}}, False), ({"area": "days", "fields": ["date", "kcal"]}, False),
    ({"area": "days", "fields": ["date", "lift_sessions"], "filters": {"lift_sessions": {"from": 1}}}, False),
    ({"area": "lift_sessions", "group_by": ["week"], "totals": {"sessions": ["count"]}}, True), ({"area": "lift_sessions"}, True),
    ({"area": "lift_sets", "group_by": ["week"], "totals": {"sets": ["sum"]}}, True), ({"area": "cardio"}, True),
    ({"area": "climbs"}, True), ({"area": "food"}, False), ({"area": "weigh_ins"}, False)])
def test_a_figure_is_marked_exactly_when_training_with_no_details_is_in_it(diary, sent, marked):  # noqa: F811
    diary.lift(ago(2), ("Bench Press", 80, 5))
    diary.cardio(ago(4), "Outdoor Run", 30)
    diary.save()
    say(diary.uid, "trained", 4, *range(12, 21))  # of day 4 a run is logged, so it is known
    out = ok(services.get_data(diary.uid, sent))
    assert (TRAINED in out.get("note", "")) == marked and ("no details" in out.get("note", "")) == marked, out.get("note")


def test_many_days_are_named_in_short(diary):  # noqa: F811
    say(diary.uid, "trained", *range(1, 15))
    note = ok(services.get_data(diary.uid, {"area": "days"}))["note"]
    assert "14 days of training were said with no details" in note and "7 Dec, " in note and note.count(" Dec") == 10
    assert "and 4 days before those" in note and "3 Dec" not in note.replace("13 Dec", "")
    one = ok(services.get_data(diary.uid, {"area": "days", "from_date": ago(1).isoformat(), "to_date": ago(1).isoformat()}))["note"]
    assert "1 day of training was said with no details, so what it held is in no figure here: 16 Dec." in one


# ================================================================ what a second review found in these fixes

def test_a_review_with_nothing_it_must_keep_is_never_cut_to_nothing(diary, monkeypatch):  # noqa: F811
    for n in range(0, 28, 2):
        diary.weigh(ago(n), 80)
        diary.lift(ago(n), ("Bench Press", 80, 5), ("Back Squat", 100, 5))
    diary.save()
    with db.new_session() as s:
        whole = review.build(s, s.get(User, diary.uid), DAY, wants.of(s, diary.uid))
    assert not [line for line in whole.lines if line.sort in review.KEPT] and len(whole.lines) > 3
    assert whole.within(lambda text: False) == whole.lines[0].text
    for room in range(300, 1500, 100):
        monkeypatch.setattr(page_reads, "MAX_BYTES", page_reads.KEEP_FREE + room)
        says = chat(diary.uid, "next weight for Bench Press for 8 reps", "trends")["results"][-1]["says"]
        assert says[0].startswith(whole.lines[0].text) and all(says), (room, says)


@pytest.mark.parametrize("this_week, there", [(90, True), (40, False)])
def test_the_weekly_minutes_beside_a_run_are_judged_by_themselves(diary, this_week, there):  # noqa: F811
    for n, minutes in ((22, 10), (15, 10), (8, 60), (1, this_week)):  # the average of the 4 weeks is under the target either way
        diary.cardio(ago(n), "Outdoor Run", minutes)
    diary.save()
    ok(services.update_settings(diary.uid, {"target_cardio_minutes_per_week": 60}, "web"))
    keep(diary.uid, missed="when_asked")
    week = review.told(diary.uid, progress.review(diary.uid, "Outdoor Run"))["cardio"]["week"]
    assert week == {"minutes": this_week, "target_minutes": 60 if there else None}


def test_the_last_workout_named_where_no_weight_is_given_is_one_with_work_in_it(diary):  # noqa: F811
    sided(diary, 6, (30, 9, "left"), (30, 9, "right"))
    sided(diary, 3, (30, 9, "left"), (0, 9, "right"))
    diary.lift(ago(1), ("Bench Press", 20, 5)).sets[0].details = details.dump({"warm_up": True})
    diary.save()
    said = chat(diary.uid, "next weight for Bench Press for 8 reps")["results"][0]["says"][0]
    assert "on 14 Dec, with no weight that each side lifted for reps." in said, said


@pytest.mark.parametrize("one, two, rule, weight, lack", [
    ("30x9L 20x6R", "30x9L", None, None, None), ("30x9L", "30x9R", None, None, None),  # a side that lifted nothing that day
    ("30x9L 30x9R", "0x9L 0x9R", None, None, None),
    ("30x9L", "30x9L 30x9R", SAME, 30, lifting.ONE_SIDE), ("20x9L 20x9R", "30x9L 30x9R", SAME, 30, lifting.ONCE),
    ("30x9L", "30x9L", UP, 32.5, None),  # one side alone, both times
    ("30x9", "30x9L 30x9R", UP, 32.5, None), ("30x9L 20x9R", "20x9", UP, 22.5, None),  # no side said is both sides
    ("20x5 30x9L 30x9R", "20x5 30x9L 30x9R", UP, 32.5, None),  # a lighter set of both hands beside each hand's own
    ("30x9L 30x9R 40x9", "30x9L 30x9R 40x9", UP, 32.5, None), ("30x9L 30x9R 30x6", "30x9L 30x9R", SAME, 30, lifting.SHORT)])
def test_a_weight_counts_when_each_side_that_either_workout_names_lifted_it(one, two, rule, weight, lack):
    found = after(one, two)
    assert (found.rule, found.weight_kg) == (rule, weight), found
    assert (found.stop, found.day) == ((lifting.NO_WEIGHT, LAST) if rule is None else (None, None))
    assert [x.what for x in found.lacks] == ([lack] if lack else [])


def test_the_words_of_a_workout_of_one_side_alone(diary):  # noqa: F811
    sided(diary, 6, (30, 9, "left"))
    sided(diary, 3, (30, 9, "left"), (30, 9, "right"))
    diary.save()
    said = chat(diary.uid, "next weight for Bench Press for 8 reps")["results"][0]["says"][0]
    assert "says 30 kg again: the workout on 11 Dec has no weight that each side lifted for reps." in said, said
    sided(diary, 1, (30, 9, "right"))
    diary.save()
    said = chat(diary.uid, "next weight for Bench Press for 8 reps")["results"][0]["says"][0]
    assert "The last workout of it was on 16 Dec, with no weight that each side lifted for reps." in said, said


@pytest.mark.parametrize("heavy, weight", [
    ((0, 181), None), ((0, 3, 181), None), ((0, 28), None), ((0, 28, 56), 102.5), ((0, 28, 56, 84, 181), None), ((0, 21), 102.5)])
@pytest.mark.parametrize("light", [True, False])
def test_a_silence_is_held_to_what_was_usual_before_it(heavy, weight, light):
    """With 2 or 3 workouts for an aim, a gap of half a year was itself the usual one, so it was no break."""
    held = heavy_then_light(*heavy)[0] if light else [(day(n), sets(HEAVY)) for n in heavy]
    today = day(heavy[-1])
    found = lifting.next_weight(held, 5, [], today, theirs=lifting.done_for(held, 5, [12]))
    assert found.weight_kg == weight, found
    assert found.stop == (None if weight else lifting.FEW if light else lifting.BREAK)


def test_a_days_own_average_is_its_sum_so_the_days_left_out_are_named(diary):  # noqa: F811
    for n in range(1, 12):
        diary.eat(ago(n), 2000, protein=100)
    diary.save()
    say(diary.uid, "part", 3, 7, about="food")
    asked = {"area": "food", "totals": {"kcal": ["per_day"]}}
    for by in ({"group_by": ["day"]}, {"group_by": ["week"]}, {}):
        note = ok(services.get_data(diary.uid, {**asked, **by}))["note"]
        assert "leave out 2 days of food that may not be whole. They are 10 Dec, 14 Dec." in note, note
    one = ok(services.get_data(diary.uid, {**asked, "from_date": ago(3).isoformat(), "to_date": ago(1).isoformat()}))["note"]
    assert "leave out 1 day of food that may not be whole. It is 14 Dec." in one, one
