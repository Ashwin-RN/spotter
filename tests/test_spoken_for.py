"""A figure of training is given with whether anybody spoke for its days, where it is made, and a chart of body weight that
is not there says why in every frame (docs/contracts/figures-phase-1.md, "Days" and section A). Made-up records in the
switched stores, read through the app's own MCP endpoint and pages. No network, no clock but the test's."""
import re
from datetime import date, datetime, timezone

import pytest

from app import db
from app.models import User
from app.services import body, progress, trends
from tests import signed_in
from tests.test_days_that_count import send, told  # noqa: F401 - a fixture among them
from tests.test_pieces_areas import ago, switched  # noqa: F401 - a fixture among them
from tests.test_rebirth_memory import DAY, site  # noqa: F401 - a fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SQUAT, RUN = "Back Squat", "Outdoor Run"
THIS_WEEK = "sessions.this_week"
WHY = "as no training is logged, or said for all 7 days"
PAGES = {"Progress": "/progress", "Today": f"/day/{DAY}"}


# ================================================================ a figure of training and its days

def _long_ago(send):
    for week in range(2, 520, 3):
        send.record.lift(ago(7 * week), (SQUAT, 60, 5))


def _twice_a_day(send):
    send.record.lift(ago(2), (SQUAT, 60, 5))
    send.record.lift(ago(2), (SQUAT, 60, 5))


# {the record: (what is logged and said, the count of the last 7 days, None when nobody can speak for it)}
RECORDS = {
    "nothing at all": (lambda send: None, None),
    "a weigh-in and food": (lambda send: (send.record.weigh(ago(2), 80), send.record.eat(ago(1), 500)), None),
    "ten years, and nothing for a week": (_long_ago, None),
    "rest said for 6 of the 7 days": (lambda send: told(send, "rest", *range(6)), None),
    "rest said for all 7": (lambda send: told(send, "rest", *range(7)), 0),
    "a run alone": (lambda send: send.record.cardio(ago(2), RUN, 30), 0),
    "a climb alone": (lambda send: send.record.climb(ago(2), "V4"), 0),
    "trained, with no details": (lambda send: told(send, "trained", 2), 1),
    "two workouts on one day": (_twice_a_day, 2),
}


def test_the_count_of_a_week_is_named_not_known_when_nobody_spoke_of_it_and_only_then(send):  # noqa: F811
    """One rule over every sort of record, one after another in one account: what is logged is taken out between them."""
    from app import fitness_store, shape_store, weight_store
    made = (fitness_store.ActivitySession, fitness_store.ActivityCardio, fitness_store.ActivityClimb, fitness_store.FoodLog,
            weight_store.Weight, shape_store.DayFact)
    for name, (logged, count) in RECORDS.items():
        with db.session_scope() as s:
            for model in made:
                for row in s.query(model).filter(model.user_id == send.uid):
                    row.deleted_at = datetime(2026, 12, 17, tzinfo=timezone.utc)
        logged(send)
        send.record.save()
        out = trends.get_trends(send.uid)
        assert (THIS_WEEK in out.get("not_known", [])) is (count is None), name
        assert out["sessions"]["this_week"] == (count or 0), name
        assert (f"Lift sessions of the last 7 days not known, {WHY}." in out["summary"]) is (count is None), name
        assert ("0 lift sessions" in out["summary"]) is (count == 0), name


def test_the_same_holds_where_the_day_is_another_and_the_weight_in_lb(send):  # noqa: F811
    send("update_settings", time_zone="Pacific/Auckland", weight_unit="lb", target_sessions_per_week=3)
    send.clock[0] = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)  # the 18th there
    send.record.weigh(ago(2), 80)
    send.record.save()
    out = send("get_trends")
    assert out["today"] == "2026-12-18" and THIS_WEEK in out["not_known"]
    assert f"Lift sessions of the last 7 days not known, {WHY}, target 3." in out["summary"]


def test_the_end_of_a_day_s_log_names_it_too(send):  # noqa: F811
    send.record.weigh(ago(2), 80)
    send.record.save()
    standing = send("get_log")["standing"]
    assert THIS_WEEK in standing["not_known"] and "0 lift sessions" not in standing["trend"]


# {what draws the count: the 0 it drew, what it says instead}
DRAWN = {"the tile": (r"\b0 lift sessions last 7 days", "Training: Lift sessions of the last 7 days not known"),
         "the sheet": (r"\b0 Lift sessions\b", "Last 7 days Not known Lift sessions"),
         "the table": (r"Lift sessions 0 Last 7 days", "Lift sessions Not known Last 7 days")}


@pytest.mark.parametrize("page, where", [(page, where) for page in PAGES for where in DRAWN
                                         if page == "Progress" or where != "the table"])
def test_no_page_draws_a_0_of_a_week_nobody_spoke_of(send, page, where):  # noqa: F811
    send.record.weigh(ago(2), 80)
    send.record.save()
    shown, (never, _) = send.page(PAGES[page]), DRAWN[where]
    assert re.search(never, shown) is None and "ift sessions" not in shown  # training never logged is not drawn


@pytest.mark.parametrize("page", PAGES)
def test_a_page_with_no_training_draws_none_of_it_and_says_how_to_log_it(send, site, page):  # noqa: F811
    """Training never logged is not drawn. A record with nothing in it says how it starts, and one with a weigh-in alone
    names on Today what is not logged."""
    def read():
        return signed_in.panels(site[0].get(PAGES[page]).text), send.page(PAGES[page])
    empty, starts = read()
    assert empty == {"Progress": [], "Today": ["More"]}[page]
    assert {"Progress": "Your weight, your lifts, your food and your cardio each get a graph here, from the first time you "
                        "log one.",
            "Today": "Your record starts here Send this to your AI."}[page] in starts
    send.record.weigh(ago(2), 80)
    send.record.save()
    drawn, says = read()
    assert drawn == {"Progress": ["Body weight"], "Today": ["Eaten today", "Body weight", "More"]}[page]
    assert "0 lift" not in starts + says and "0 min" not in starts + says
    if page == "Today":
        assert "Not logged today Food, lifts, cardio, a weigh-in and measurements. Tell your AI and it shows here." in says


# ================================================================ a chart that is not there

FRAMES = {"1w": (7, "the last 7 days"), "1m": (28, "the last 28 days"), "3m": (91, "the last 13 weeks"),
          "1y": (365, "the last year"), "all": (None, None)}


def reading(send, back, *kgs):
    """Weigh-ins of one day that are each a reading of its own: a second sent plain corrects the first."""
    for kg in kgs:
        send("log", kind="bodyweight", date=ago(back).isoformat(), details={"kg": kg})


def card(site, frame):
    return signed_in.panel(site[0].get(f"/progress?weight={frame}").text, "Body weight")


@pytest.mark.parametrize("frame, older", [("1w", False), ("3m", False), ("1y", False), ("all", False), ("1w", True)],
                         ids=lambda value: value if isinstance(value, str) else "older ones too" if value else "none older")
def test_a_frame_whose_weigh_ins_are_all_of_one_day_says_so(send, site, frame, older):  # noqa: F811
    """With older ones it is the shortest frame alone that holds one day: a longer one draws them. 1M said it already."""
    if older:
        reading(send, 40, 79)
    reading(send, 2, 80, 80.5, 81)
    shown, within = card(site, frame), FRAMES[frame][1]
    assert shown.find_all("svg") == [] and signed_in.rows(shown)["Weigh-ins"] == "3"
    says = f"3 weigh-ins{f' in {within}' if within else ''}, all on one day. The chart starts from the second day."
    assert says in [signed_in.text(p) for p in shown.find_all("p")]


def test_the_reason_is_the_chart_s_own_in_every_frame(send):  # noqa: F811
    """There is a chart exactly when the frame's weigh-ins are on 2 days or more, whatever the record. The frame gives how
    many there are and on how many days, and get_trends' own two counts, which Today and the sheet read, are the same."""
    logged = {}  # {days back: how many}
    for back, kgs in ((None, ()), (400, (82,)), (400, (82.5,)), (60, (81,)), (3, (80, 80.4)), (0, (79.5,))):
        if back is not None:
            reading(send, back, *kgs)
            logged[back] = logged.get(back, 0) + len(kgs)
        for days, _ in FRAMES.values():
            held = {n: count for n, count in logged.items() if days is None or n < days}
            out = progress.bodyweight_frame(send.uid, DAY, days)
            assert (out["weigh_ins"], out["days"]) == (sum(held.values()), len(held)), (logged, days)
            assert (out["bodyweight"] is None) is (len(held) < 2), (logged, days)
        month, weight = progress.bodyweight_frame(send.uid, DAY, 28), trends.get_trends(send.uid)["bodyweight"]
        if weight:
            assert (month["weigh_ins"], month["days"]) == (weight["weigh_ins_28d"], len(weight["series"]))


def test_the_chart_asks_its_reason_of_one_place(send, monkeypatch):  # noqa: F811
    reading(send, 9, 80)
    reading(send, 2, 81)
    with db.new_session() as s:
        weighed = body.weigh_ins(s, s.get(User, send.uid).id, DAY)
    assert progress.held_in(weighed, DAY) == {"weigh_ins": 2, "days": 2}
    assert progress.held_in(weighed, DAY, date(2026, 12, 11)) == {"weigh_ins": 1, "days": 1}
    assert progress.bodyweight_chart(weighed, [], DAY) is not None
    monkeypatch.setattr(progress, "CHART_DAYS", 3)
    assert progress.bodyweight_chart(weighed, [], DAY) is None
