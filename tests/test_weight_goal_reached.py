"""What a weigh-in says of a weight goal (services/meaning.py, _weigh_in): it is reached the day the scale first shows the target
or past it, and until then what is left is counted from the latest weigh-in, never from an average. Synthetic data only; no
network. The clock is Thursday 19 November 2026, noon UTC."""
from datetime import date

import pytest

from app import db, formatting, services
from app.models import User
from app.services import body, goals, meaning, memory
from tests.test_replies import TODAY, ago, at, clock, said, uid, weigh  # noqa: F401 - fixtures

SET_FOR = ", set for Wed 31 Mar 2027."


def aim(uid, value, on: str):
    """An open goal by 31 March, chosen on an earlier day."""
    out = services.set_goal(uid, {"kind": "bodyweight", "target_value": value, "target_date": "2027-03-31"}, "web")
    assert "error" not in out, out
    with db.session_scope() as s:
        s.query(goals.Goal).filter_by(user_id=uid).one().start_date = date.fromisoformat(on)


def before(uid, target, *kgs):
    """Weigh-ins on the days before today, the last one yesterday, and a goal chosen before them all."""
    for n, kg in zip(range(len(kgs), 0, -1), kgs):
        weigh(uid, kg, n)()
    aim(uid, target, ago(len(kgs)))


def left(gap: str, goal: str = "75 kg") -> str:
    return f"{gap} to go to your goal, Body weight {goal} by Wed 31 Mar 2027."


@pytest.mark.parametrize("target, days, close, close_says, kg, says", [
    (75, (77, 76.5, 76), 75.8, left("0.8 kg"), 75, "75 kg: you reached your goal"),
    (75, (77, 76.5, 76), 75.04, left("0.04 kg"), 74.6, "74.6 kg: you reached your goal of 75 kg"),
    (73, (71, 71.5, 72), 72.8, left("0.2 kg", "73 kg"), 73.2, "73.2 kg: you reached your goal of 73 kg"),  # to gain
], ids=["at it", "past it", "to gain"])
def test_what_is_left_is_from_the_weigh_in_and_the_first_one_there_reached_it(uid, target, days, close, close_says, kg, says):
    before(uid, target, *days)
    assert said(uid, weigh(uid, close)) == [close_says]
    assert said(uid, weigh(uid, kg)) == [f"{says}{SET_FOR}"]


def test_in_pounds_the_figure_on_the_scale_is_the_target(uid):
    """165 lb is kept as 74.84274105 kg, and a target of 165 lb may be kept rounded: the scale shows the same figure."""
    assert "error" not in services.update_settings(uid, {"weight_unit": "lb"}, "web")
    before(uid, 74.84, 77, 76.5, 76)
    assert said(uid, weigh(uid, 166 * formatting.LB)) == [left("1 lb", "165 lb")]
    assert said(uid, weigh(uid, 165 * formatting.LB)) == [f"165 lb: you reached your goal{SET_FOR}"]


def test_it_is_news_once(uid, monkeypatch):
    before(uid, 75, 77, 76.5, 76)
    assert said(uid, weigh(uid, 75)) == [f"75 kg: you reached your goal{SET_FOR}"]
    already = ["You reached your goal of 75 kg on Thu 19 Nov."]
    assert said(uid, weigh(uid, 74.9)) == already  # a second one of the day takes the place of the first
    for day, kg in ((20, 74.8), (21, 75.3), (22, 76)):  # reached stays reached, on a day the scale is back above it too
        at(monkeypatch, date(2026, 11, day))
        assert said(uid, lambda: services.log_bodyweight(uid, {"kg": kg, "date": f"2026-11-{day}"}, "claude")) == already


def test_one_corrected_away_from_the_target_or_deleted_counts_no_more(uid):
    before(uid, 75, 77, 76.5, 76)
    typo = weigh(uid, 75)()["id"]
    assert said(uid, lambda: services.edit_entry(uid, "bodyweight", typo, {"kg": 76}, "claude")) == [left("1 kg")]
    assert said(uid, weigh(uid, 74.8)) == [f"74.8 kg: you reached your goal of 75 kg{SET_FOR}"]
    with db.session_scope() as s:
        last = body.weigh_ins(s, uid, TODAY)[-1].id
    assert "error" not in services.delete_entry(uid, "bodyweight", last, "web")
    assert said(uid, weigh(uid, 74.9)) == [f"74.9 kg: you reached your goal of 75 kg{SET_FOR}"]


def test_a_correction_to_the_target_reaches_it_and_a_correction_of_one_there_is_no_news(uid):
    before(uid, 75, 77, 76.5, 76)
    entry = weigh(uid, 76)()["id"]
    edit = lambda kg: (lambda: services.edit_entry(uid, "bodyweight", entry, {"kg": kg}, "claude"))  # noqa: E731
    assert said(uid, edit(75)) == [f"75 kg: you reached your goal{SET_FOR}"]
    assert said(uid, edit(74.9)) == ["You reached your goal of 75 kg on Thu 19 Nov."]


def test_a_weigh_in_before_the_goal_was_chosen_reached_nothing(uid):
    weigh(uid, 74, 60)(), weigh(uid, 77, 2)(), weigh(uid, 76.5, 1)()
    aim(uid, 75, ago(0))
    assert said(uid, weigh(uid, 74.5, 50)) == [left("1.5 kg")]  # an old one logged late: the latest is still 76.5
    assert said(uid, weigh(uid, 75)) == [f"75 kg: you reached your goal{SET_FOR}"]


def test_one_logged_late_names_its_day(uid):
    before(uid, 75, 77, 76.5, 76)
    assert said(uid, weigh(uid, 75, 1)) == [f"75 kg on Wed 18 Nov: you reached your goal{SET_FOR}"]


def test_the_card_has_its_figures_and_a_weight_never_brought_up_stays_out(uid, monkeypatch):
    before(uid, 75, 77, 76.5, 76)
    out = weigh(uid, 74.8)()
    with db.session_scope() as s:
        [point] = meaning.points(s, s.get(User, uid), [out], TODAY)
    figures = {name: point.figures[name] for name in ("reached_with", "reached_on", "news", "latest", "target_value", "status")}
    assert point.rank == meaning.REACHED and figures == {
        "reached_with": 74.8, "reached_on": TODAY, "news": True, "latest": 74.8, "target_value": 75, "status": "reached"}
    monkeypatch.setattr(memory, "unsaid", lambda *_: frozenset({"weight"}))
    assert meaning.beside(uid, out) == {}  # its sentence has no word for weight in it: what it is about has
