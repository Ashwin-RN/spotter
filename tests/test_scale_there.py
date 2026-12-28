"""The day the scale first shows a goal's weight (services/meaning.py, _scale_there): said once, first, with what the goal itself
goes by. Synthetic data only; no network. The clock is Thursday 19 November 2026, noon UTC.

What the goal goes by is the goals service's own figure, so these tests read its name and its number from there and hold for
whichever it is: a 7-day average or a smoothed trend."""
from datetime import date

import pytest

from app import db, formatting, services
from app.models import User
from app.services import body, goals, meaning, memory
from tests.test_replies import TODAY, ago, change, clock, said, uid, weigh  # noqa: F401 - fixtures


def aim(uid, value, by="2027-03-31", **more):
    out = services.set_goal(uid, {"kind": "bodyweight", "target_value": value, "target_date": by, **more}, "web")
    assert "error" not in out, out
    return out["goal"]


def chosen(uid, on: str):
    """The goal was chosen on an earlier day."""
    with db.session_scope() as s:
        s.query(goals.Goal).filter_by(user_id=uid).one().start_date = date.fromisoformat(on)


def goes_by(uid) -> str:
    """The figure the goal goes by, as the service names and shows it: 7-day average is 76.6 kg."""
    with db.session_scope() as s:
        user = s.get(User, uid)
        [g] = goals.open_numbers(s, user, TODAY)
        points = body.series([(x.date, x.kg) for x in body.weigh_ins(s, uid, TODAY)], TODAY)
        now = meaning._Saved(s, user, TODAY, meaning.users.units_for(user), [], {}, ())
        assert g["status"] != "reached"
        return f"{meaning._basis(g, points, TODAY)} is {meaning._latest(now, g)}"


def there(uid, shows: str) -> str:
    return f"{shows}, for the first time since you chose it. Your {goes_by(uid)}, and the goal counts as reached once that gets there."


def losing(uid, *kgs):
    """Weigh-ins on the days before today, the last one yesterday, and a goal of 75 kg chosen before them all."""
    for n, kg in zip(range(len(kgs), 0, -1), kgs):
        weigh(uid, kg, n)()
    aim(uid, 75)
    chosen(uid, ago(len(kgs)))


@pytest.mark.parametrize("kg, shows", [(75, "The scale shows 75 kg, your goal weight"),
                                       (74.6, "The scale shows 74.6 kg, past your goal weight of 75 kg")])
def test_the_first_weigh_in_there_is_said_once_and_the_next_says_what_is_left(uid, kg, shows):
    losing(uid, 77, 76.5, 76)
    assert said(uid, weigh(uid, kg)) == [there(uid, shows)]
    [later] = said(uid, weigh(uid, 74.9))  # the same day: it takes the place of the one before
    assert "to go to your goal, Body weight 75 kg" in later and "first time" not in later and "behind" not in later


def test_a_goal_to_gain_is_the_same_the_other_way(uid):
    for n, kg in ((3, 71), (2, 71.5), (1, 72)):
        weigh(uid, kg, n)()
    aim(uid, 73)
    chosen(uid, ago(3))
    assert "to go" in said(uid, weigh(uid, 72.8))[0]
    assert said(uid, weigh(uid, 73.2)) == [there(uid, "The scale shows 73.2 kg, past your goal weight of 73 kg")]
    assert "to go" in said(uid, weigh(uid, 73.4))[0]


def test_in_pounds_the_figure_on_the_scale_is_at_the_target(uid):
    """165 lb is kept as 74.84274105 kg and a target of 165 lb may be kept rounded: the scale shows the same figure."""
    assert "error" not in services.update_settings(uid, {"weight_unit": "lb"}, "web")
    for n, kg in ((3, 78), (2, 77), (1, 76)):
        weigh(uid, kg, n)()
    aim(uid, 74.84)
    chosen(uid, ago(3))
    assert said(uid, weigh(uid, 165 * formatting.LB)) == [there(uid, "The scale shows 165 lb, your goal weight")]


def test_one_that_is_deleted_or_corrected_counts_no_more(uid):
    losing(uid, 78, 77, 76)
    typo = weigh(uid, 75)()["id"]
    assert "error" not in services.edit_entry(uid, "bodyweight", typo, {"kg": 76}, "claude")
    second = said(uid, weigh(uid, 74.8))
    assert second == [there(uid, "The scale shows 74.8 kg, past your goal weight of 75 kg")]
    last = body_ids(uid)[-1]
    assert "error" not in services.delete_entry(uid, "bodyweight", last, "web")
    assert "first time" in said(uid, weigh(uid, 74.9))[0]


def body_ids(uid) -> list[int]:
    with db.session_scope() as s:
        return sorted(row.id for row in body.weigh_ins(s, uid, TODAY))


def test_the_next_days_say_what_is_left(uid, monkeypatch):
    losing(uid, 78, 77, 76)
    assert "first time" in said(uid, weigh(uid, 75, 0))[0]
    from tests.test_replies import at
    at(monkeypatch, date(2026, 11, 20))
    [text] = said(uid, lambda: services.log_bodyweight(uid, {"kg": 74.8, "date": "2026-11-20"}, "claude"))
    assert "to go to your goal" in text and "first time" not in text


def test_a_correction_to_the_target_is_the_first_and_a_correction_of_one_there_is_not(uid):
    losing(uid, 78, 77, 76)
    entry = weigh(uid, 76)()["id"]
    edit = lambda **new: (lambda: services.edit_entry(uid, "bodyweight", entry, new, "claude"))  # noqa: E731
    first = said(uid, edit(kg=75))
    assert first == [there(uid, "The scale shows 75 kg, your goal weight")]
    assert not any("first time" in text for text in said(uid, edit(kg=74.9)))


def test_a_weigh_in_before_the_goal_was_chosen_is_no_first(uid):
    weigh(uid, 74, 60)(), weigh(uid, 77, 2)(), weigh(uid, 76.5, 1)()
    aim(uid, 75)
    assert "to go" in said(uid, weigh(uid, 74.5, 50))[0]  # an old one, logged late
    assert "first time since you chose it" in said(uid, weigh(uid, 75))[0]


def test_one_logged_late_names_its_day(uid):
    losing(uid, 78, 77, 76)
    assert said(uid, weigh(uid, 75, 1)) == [there(uid, "On Wed 18 Nov the scale showed 75 kg, your goal weight")]
    assert "to go" in said(uid, weigh(uid, 75))[0]


def test_a_goal_reached_by_its_own_figure_says_that_alone(uid):
    """With 1 weigh-in, whichever figure the goal goes by is that weigh-in."""
    weigh(uid, 76)()
    aim(uid, 75)
    assert said(uid, weigh(uid, 75)) == ["You have reached your goal, Body weight 75 kg."]


def test_it_comes_first_the_card_has_its_figures_and_a_weight_never_brought_up_stays_out(uid, monkeypatch):
    losing(uid, 78, 77, 76)
    out = weigh(uid, 75)()
    with db.session_scope() as s:
        [point] = meaning.points(s, s.get(User, uid), [out], TODAY)
    assert point.rank == meaning.SCALE_THERE < meaning.BEST
    assert (point.figures["scale"], point.figures["scale_on"], point.figures["target_value"]) == (75, TODAY, 75)
    assert point.figures["latest"] > 75
    monkeypatch.setattr(memory, "unsaid", lambda *_: frozenset({"weight"}))
    assert meaning.beside(uid, out) == {}


def test_what_is_left_never_shows_as_0_while_the_goal_is_not_reached(uid):
    losing(uid, 75.2, 75.03)
    with db.session_scope() as s:
        user = s.get(User, uid)
        now = meaning._Saved(s, user, TODAY, meaning.users.units_for(user), [], {}, ())
        [g] = goals.open_numbers(s, user, TODAY)
        text = meaning._to_go(now, "bodyweight", {**g, "latest": 75.04, "status": "on track"}, "trend").text
    assert text.startswith("0.04 kg to go") and text.endswith("from your trend of 75.04 kg.")
