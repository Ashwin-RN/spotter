"""Body weight now has one meaning wherever it is said: the latest weigh-in (docs/can-and-cant-switched.md). The pages, a goal's
row and get_trends' now all give it, and no page or goal gives the average of 7 days."""

import html
import re
from datetime import timedelta

import pytest

from app import services
from tests import signed_in
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SHAPES = {  # days back -> the day's weigh-ins; what now is, and the average of the last 7 days, which nothing says
    "one a day": ([(20, 83), (14, 82.5), (5, 82), (3, 81), (0, 79)], "79", "80.7"),
    "two on the last day": ([(2, 80), (1, 80.5), (0, 81), (0, 82)], "82", "80.7"),
    "one alone": ([(0, 80)], "80", "80"),
}


def text(page):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def weigh(uid, back, kg):
    out = services.log_bodyweight(uid, {"kg": kg, "date": (DAY - timedelta(days=back)).isoformat(),
                                        "mode": "reading"}, "web")
    if out.get("error") == "ask_first":  # more than 3% from the days before it: the person's yes
        out = services.log_bodyweight(uid, {"action": "confirm", "proposal": out["proposal"]}, "web")
    ok(out)


@pytest.mark.parametrize("shape", SHAPES)
def test_the_pages_and_the_goals_name_the_latest_weigh_in(site, shape):
    client, token, uid, _ = site
    readings, latest, average = SHAPES[shape]
    for back, kg in readings:
        weigh(uid, back, kg)
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 85,
                               "target_date": (DAY + timedelta(days=60)).isoformat()}, "web"))
    trends = call(client, token, "get_trends")
    assert f"{trends['bodyweight']['now']:g}" == latest
    assert (trends["bodyweight"]["now_on"], "smoothed" in trends["bodyweight"]) == (DAY.isoformat(), False)
    today = client.get("/today", follow_redirects=True).text
    # Today's row is of the day: its one weigh-in, or the last of them said as one, with each weigh-in once it is open.
    of_today = [kg for back, kg in readings if back == 0]
    row = signed_in.row(signed_in.panel(today, "Body weight"), "Weigh-in today")
    head = signed_in.rows(signed_in.panel(today, "Body weight"))
    assert head == {"Weigh-in today": f"{latest} kg"}
    if len(of_today) > 1:
        assert signed_in.text(row.find_all("p", "note")[0]) == f"The last of {len(of_today)}."
        assert [signed_in.text(one.find_all("p")[0]) for one in row.find_all("div", "one-of")] == [f"{kg} kg" for kg in of_today]
    progress = client.get("/progress").text
    said = signed_in.facts(signed_in.row(signed_in.panel(progress, "Body weight"), "Weigh-ins"))
    assert said["Latest, Thu 17 Dec"] == f"{latest} kg"
    goal = signed_in.row(signed_in.panel(client.get("/goals").text, "Your goals"), "Body weight 75 kg")
    assert signed_in.text(goal.find_all("small")[0]) == f"{latest} kg now, by Mon 15 Feb 2027"
    assert signed_in.facts(goal)["Now is"] == "the latest weigh-in"
    [held] = services.goal_charts(uid)["goals"]
    assert (held["now_basis"], held["latest"]) == ("latest_weigh_in", float(latest))
    for words in (*(signed_in.text(signed_in.panel(page, "Body weight")) for page in (today, progress)), signed_in.text(goal)):
        assert f"{latest} kg" in words and "average" not in words and (average == latest or f"{average} kg" not in words)


def test_a_latest_weigh_in_older_than_7_days_says_so(site):
    """It stands under its own day, and nothing is said of a weekly rate, which no page gives of a weight."""
    client, token, uid, _ = site
    weigh(uid, 12, 83)
    row = signed_in.row(signed_in.panel(client.get("/progress").text, "Body weight"), "Weigh-ins")
    assert signed_in.facts(row) == {f"{name}, Sat 5 Dec": "83 kg" for name in ("Latest", "Highest", "Lowest")}
    assert signed_in.text(row.find_all("p", "note")[0]) == "Of the last 28 days."
    today = signed_in.panel(client.get("/today", follow_redirects=True).text, "Body weight")
    assert signed_in.rows(today) == {}  # no weigh-in of today is said


def test_how_says_what_now_is(site):
    client, token, uid, _ = site
    weigh(uid, 0, 80)
    assert call(client, token, "get_trends")["how"].startswith("bodyweight.now is the latest weigh-in, and now_on its day. ")
