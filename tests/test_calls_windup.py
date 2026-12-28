"""The end of a day's log (Stage 10, contract 1, T7): get_log's standing, and the goal nearest to being reached, on
made-up records in the switched stores. No network, no clock but the test's."""
import json
from datetime import timedelta

import pytest

from app import db, import_store, users
from app.models import User
from app.services import goals, log, trends
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures


def standing(uid, **sent):
    return ok(log.get_log_page(uid, climbs=True, **sent)).get("standing")


def a_day(diary):
    """Training, food, weigh-ins and a run over 3 weeks, targets for the week, and 3 goals."""
    for n in (0, 2, 9, 16):
        diary.lift(ago(n), ("Bench Press", 80 - n / 2, 5), ("Back Squat", 100 - n, 5))
    for n in range(0, 21, 3):
        diary.weigh(ago(n), 80 + n / 10)
        diary.eat(ago(n), 1800 + n)
    diary.cardio(ago(1), "Outdoor Run", 30, 5)
    diary.measure(ago(1), "waist", 84)
    diary.save()
    with db.session_scope() as s:
        user = s.get(User, diary.uid)
        user.target_sessions_per_week, user.target_cardio_minutes_per_week = 3, 90
    later = (DAY + timedelta(days=60)).isoformat()
    for data in ({"kind": "lift", "exercise": "Bench Press", "target_value": 110},
                 {"kind": "bodyweight", "target_value": 76}, {"kind": "measurement", "measurement_kind": "waist",
                                                               "target_value": 80}):
        ok(goals.set_goal(diary.uid, {**data, "target_date": later}, "claude"))


def test_standing_is_get_trends_and_get_goals_own_figures(diary):
    a_day(diary)
    got = standing(diary.uid)
    now, aims = ok(trends.get_trends(diary.uid)), ok(goals.get_goals(diary.uid))
    assert list(got) == ["as_of", "sessions", "cardio", "trend", "goals", "nearest"]
    assert got["as_of"] == now["today"] == DAY.isoformat()
    # The review has every sentence of the summary of the figures, once, and adds its main lifts, the sets by muscle, what else is
    # logged and the targets of last week. What the goals are about leads, then what is logged most (first-chat.md, B3 and B8).
    lifts = ("Back Squat: estimated max now 116.7 kg, 4 sessions, best on Thu 17 Dec. Bench Press: estimated max now 93.3 kg, "
             "4 sessions, best on Thu 17 Dec.")
    muscles = ("Sets by muscle, 20 Nov to 17 Dec: chest 4, quadriceps 4, calves 2, glutes 2, hamstrings 2, lower back 2, shoulders 2, "
               "triceps 2. None for abdominals, abductors, adductors, biceps, forearms, lats, middle back, neck and traps.")
    last = ("There is also waist, when asked. Short of target: workouts last week, 1 of 3 logged, and cardio last week, "
            "0 of 90 min logged.")
    starts = ("Body weight", "Calories", "2 lift sessions", "30 cardio minutes", "Weeks with a workout", "Maintenance")
    at = [now["summary"].index(words) for words in starts]
    assert at == sorted(at) and at[0] == 0
    weight, food, sessions, cardio, weeks, maintenance = (
        now["summary"][a:b].strip() for a, b in zip(at, [*at[1:], None]))
    trend = " ".join((lifts, weight, food, maintenance, sessions, weeks, muscles, cardio, last))
    assert (got["sessions"], got["cardio"], got["trend"]) == (now["sessions"], now["cardio"], trend)
    assert got["sessions"]["this_week"] == 2 and got["cardio"]["minutes_this_week"] == 30
    assert got["goals"] == [{k: g[k] for k in ("goal_id", "label", "plan_line", "status")} for g in aims["goals"]]
    assert len(got["goals"]) == 3 and got["nearest"] in [{"goal_id": g["goal_id"], "line": g["plan_line"]}
                                                         for g in aims["goals"]]
    assert len(json.dumps(got, separators=(",", ":"))) < 2_000


def test_an_account_with_no_targets_no_goals_and_nothing_logged(diary):
    got = standing(diary.uid)
    assert (got["goals"], got["nearest"]) == ([], None)
    assert got["sessions"] == {"this_week": 0, "target_per_week": None, "per_week_4w": 0}
    assert got["trend"] == trends.get_trends(diary.uid)["summary"]


def test_only_a_page_that_ends_today_has_it(diary):
    a_day(diary)
    today = DAY.isoformat()
    with_it = [{}, {"days": 7}, {"date": today}, {"date": today, "days": 14}]
    assert [standing(diary.uid, **sent) for sent in with_it] == [standing(diary.uid)] * 4
    assert standing(diary.uid) is not None
    older = log.get_log_page(diary.uid)["before"]
    for sent in ({"date": ago(1).isoformat()}, {"date": ago(1).isoformat(), "days": 14}, {"before": older}):
        assert "standing" not in ok(log.get_log_page(diary.uid, **sent))


def test_get_log_itself_never_says_where_a_day_stands(diary):
    a_day(diary)
    assert "standing" in log.get_log_page(diary.uid) and "standing" not in log.get_log(diary.uid)


def test_one_person_never_sees_another(diary, make_user):
    a_day(diary)
    other = make_user(time_zone="UTC").id
    assert standing(other)["goals"] == [] and standing(other)["sessions"]["this_week"] == 0


def test_one_today_for_the_whole_answer(diary, monkeypatch):
    """Midnight passes after the first look at the clock: the answer is the one a still clock gives."""
    a_day(diary)
    still, real, asked = log.get_log_page(diary.uid), users.today_for, []

    def moving(user, at=None):
        asked.append(1)
        return real(user, at) + timedelta(days=len(asked) > 1)
    monkeypatch.setattr(users, "today_for", moving)
    assert log.get_log_page(diary.uid) == still and len(asked) == 1


def test_each_source_is_as_it_was_with_no_day_and_no_session_given(diary):
    a_day(diary)
    from app.services import data, progress
    asks = {"trends": lambda **k: trends.get_trends(diary.uid, **k), "goals": lambda **k: goals.get_goals(diary.uid, **k),
            "log": lambda **k: log.get_log(diary.uid, days=14, **k), "all lifts": lambda **k: progress.get_progress(diary.uid, **k),
            "one lift": lambda **k: progress.get_progress(diary.uid, "Bench Press", **k),
            "data": lambda **k: data.get_data(diary.uid, {"area": "lift_sets", "group_by": ["muscle"]}, **k)}
    with db.new_session() as s:
        for name, ask in asks.items():
            assert ask(today=DAY, session=s) == ask(), name
            assert ask(today=ago(1), session=s) != ask(), name  # the day given is the day used


# ================================================================ the goal nearest to being reached

def goal(goal_id, start, latest, target, status="on track", line="its line", by="2027-01-31"):
    return {"goal_id": goal_id, "start_value": start, "latest": latest, "target_value": target, "target_date": by,
            "status": status, "plan_line": line, "label": f"Goal {goal_id}"}


def order(*numbers):
    return [g["goal_id"] for g in goals.by_nearness(list(numbers))]


def test_the_largest_share_wins_up_down_and_for_a_time():
    up, down, a_time = goal(1, 100, 105, 110), goal(2, 84, 81, 80), goal(3, 30, 29, 25)  # a half, three quarters, a fifth
    assert order(up, down, a_time) == [2, 1, 3]
    assert goals.nearest([up, down, a_time]) == {"goal_id": 2, "line": "its line"}


def test_shares_are_compared_unrounded_and_a_tie_goes_to_the_earlier_date_then_the_lower_id():
    assert order(goal(1, 0, 33.33, 100), goal(2, 0, 33.34, 100)) == [2, 1]
    assert order(goal(3, 0, 1, 3), goal(2, 60, 70, 90), goal(1, 9, 6, 0, by="2027-02-28")) == [2, 3, 1]


def test_a_goal_gone_the_wrong_way_still_comes_before_one_with_no_share():
    assert order(goal(1, 100, None, 110), goal(2, 100, 100, None), goal(3, 100, 95, 110), goal(4, 80, 80, 80)) == [3, 1, 2, 4]


def test_a_reached_goal_comes_last_and_is_the_nearest_only_when_all_are():
    done, bare = goal(1, 100, 111, 110, "reached", "reached line"), goal(2, 100, None, 110, "not enough data", None)
    assert order(done, bare) == [2, 1]
    assert goals.nearest([done, bare]) == {"goal_id": 2, "line": "Goal 2: not enough data."}
    assert goals.nearest([done]) == {"goal_id": 1, "line": "reached line"} and goals.nearest([]) is None


@pytest.mark.parametrize("n", [100])
def test_many_goals_of_the_same_things(diary, n):
    diary.lift(ago(1), ("Bench Press", 80, 5))
    diary.save()
    for i in range(n):
        ok(goals.set_goal(diary.uid, {"kind": "lift", "exercise": "Bench Press", "target_value": 101 + i,
                                      "target_date": (DAY + timedelta(days=60)).isoformat()}, "claude"))
    got = standing(diary.uid)
    assert len(got["goals"]) == n and got["nearest"]["goal_id"] == got["goals"][0]["goal_id"]
