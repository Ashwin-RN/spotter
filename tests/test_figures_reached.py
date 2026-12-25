"""A day ahead is asked for, never reckoned (the figures rebuild, contract figures-phase-1, 1o): whatever gives an assistant a
pace, a rate or a trend says where the day comes from, where it picks its function and beside the rate. Made-up records in
the switched stores. No network, no clock but the test's."""
import re

import pytest

from app import agent_text, mcp_server, pieces
from app.services import page_reads, progress, trends
from tests.test_figures_compared import says
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, call, listed, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SENT = re.compile(r"(?:with show|such as) ((?:weight|squat) to \d+ kg)(?: or (squat to \d+ kg))?")
DAY_AHEAD = re.compile(r"between \w{3} \d+ \w{3}(?: \d{4})? and \w{3} \d+ \w{3}(?: \d{4})?")


def losing(diary, weeks=20):
    """A weight that comes down 0.4 kg a week from 88 kg, and a squat that goes up 1 kg a week to 120 kg."""
    for n in range(0, 7 * weeks, 3):
        diary.weigh(ago(n), round(80 + n * .4 / 7, 1))
        diary.lift(ago(n), ("Back Squat", round((105 - n / 7) * 2) / 2, 5))
    return diary.save()


def examples() -> dict[str, list[str]]:
    texts = {**agent_text.descriptions(), "get_figures": agent_text.FIGURES_DESCRIPTION, "trends how": trends.SPOKEN_HOW,
             "progress how": progress.AHEAD_HOW}
    return {name: [x for found in SENT.findall(text) for x in found if x] for name, text in texts.items() if SENT.search(text)}


def test_each_function_that_gives_a_pace_says_where_the_day_comes_from(site):
    client, token, _, _ = site
    said = {name: tool["description"] for name, tool in listed(client, token).items()}
    for name, lead in (("get_trends", "never from the rate"), ("get_progress", "never from the trend")):
        assert "get_figures" in said[name] and lead in said[name], name
    assert "may be reached comes from get_figures" in said["get_goals"]
    assert "when one may reach a figure, such as weight to 78 kg" in said["get_figures"][:200]  # where it is picked by


def test_every_call_they_name_gives_the_days_it_may_be_reached_between(diary):
    losing(diary)
    held = examples()
    assert set(held) == {"get_figures", "get_trends", "get_progress", "trends how", "progress how"}
    for name, shows in held.items():
        for show in shows:
            [told] = says(diary.uid, show)
            assert DAY_AHEAD.search(" ".join(told)), (name, show, told)


def test_the_answers_that_hold_a_rate_say_it_beside_the_rate(site):
    client, token, uid, _ = site
    losing(Diary(uid))
    out = call(client, token, "get_trends")
    assert out["bodyweight"]["rate_per_week"] < 0 and "The rate gives no day ahead" in out["how"]
    for sent in ({"exercise": "Back Squat"}, {}):
        out = call(client, token, "get_progress", **sent)
        assert "The trend gives no day ahead" in out["how"] and "get_figures" in out["how"], sent


def test_a_surface_with_no_get_figures_is_not_sent_to_it():
    assert "get_figures" not in trends.TRENDS_HOW + trends.SWITCHED_HOW + progress.HOW + mcp_server.GOALS_RULE


@pytest.mark.parametrize("show", ["weight to 78 kg", "squat to 140 kg"])
def test_with_too_little_logged_no_day_is_given(diary, show):
    diary.weigh(DAY, 80)
    diary.lift(DAY, ("Back Squat", 100, 5))
    diary.save()
    [told] = says(diary.uid, show)
    assert not DAY_AHEAD.search(" ".join(told)) and "Too early to give a day" in " ".join(told)


def test_the_first_instructions_are_as_they_were():
    assert len(agent_text.INSTRUCTIONS) <= 4_096 and " to 78 kg" not in agent_text.INSTRUCTIONS


def test_a_pace_beside_a_goal_has_its_day_from_the_goal(diary):
    losing(diary)
    wanted, missed = page_reads.asked(diary.uid, ["weight to 78 kg"], None, None)
    assert not missed and pieces.read_link(pieces.query(wanted), DAY) == wanted
