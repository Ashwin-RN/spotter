"""Progress over 1Y and All: a point a week, the plain average of its weigh-ins (contract signed-in-look.md, decision 14), and the
amounts of a day on Goals (decision 17). Made-up weigh-ins, every figure worked out by hand from the lines above it."""
from datetime import timedelta

import pytest

from app import formatting, metrics, services
from tests.signed_in import main, panel, text, weight_line
from tests.test_signed_in_look import ok
from tests.test_web import client, only_user, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures


@pytest.fixture
def weighed(client):
    """5 weeks with weigh-ins in them, by the Monday of each, with weeks of none before the 3rd and the 4th."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    monday = metrics.week_start(today)
    on = [monday - timedelta(days=n) for n in (140, 138, 133, 119, 118, 7)] + [today]
    for day, kg in zip(on, (82, 83, 81.2, 80, 81, 79.4, 79.06), strict=True):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": day.isoformat()}, "claude"))
    return on, monday, today


@pytest.mark.parametrize("frame", ["1y", "all"])
def test_a_long_time_is_drawn_by_the_week_and_every_figure_said_of_it_is_a_weigh_in(client, weighed, frame):
    on, monday, today = weighed
    page = client.get(f"/progress?weight={frame}").text
    line, said = weight_line(page), text(panel(page, "Body weight"))
    weeks = [formatting.day(monday - timedelta(days=n), today) for n in (140, 133, 119, 7, 0)]
    assert [tuple(map(text, read[2:])) for read in line["reads"]] == [
        (f"Week of {weeks[0]}", "82.5 kg", "The average of 2 weigh-ins"), (f"Week of {weeks[1]}", "81.2 kg", "1 weigh-in"),
        (f"Week of {weeks[2]}", "80.5 kg", "The average of 2 weigh-ins"), (f"Week of {weeks[3]}", "79.4 kg", "1 weigh-in"),
        (f"Week of {weeks[4]}", "79.1 kg", "1 weigh-in")]
    first, last = formatting.day(on[0], today), formatting.day(today, today)
    [big] = [p for p in panel(page, "Body weight").find_all("p", "big")]
    assert text(big) == "79.06 kg" and f"Down 2.94 kg since {first}" in said and f"{first}, 82 Today" in said
    assert f"From 82 kg on {first} to 79.06 kg on {last}. 7 weigh-ins in 5 weeks, each week's averaged, from {first} to {last}. " \
           f"Latest weigh-in 79.06 kg on {last}." in line["name"]
    assert "Average of each week" in said and "The line stops where a week has none." in said


def test_the_line_is_not_joined_across_a_week_with_no_weigh_in(client, weighed):
    [trail] = [d for d in main(client.get("/progress?weight=all").text).find_all("div", "trail")]
    runs = [p.attrs["d"].count("L") + 1 for p in trail.find_all("path") if "ln" in p.classes]
    assert runs == [2, 1, 2]


def test_3_months_go_by_the_day_and_say_nothing_of_a_week(client, weighed):
    on, _, today = weighed
    page = client.get("/progress?weight=3m").text
    assert [tuple(map(text, read[2:])) for read in weight_line(page)["reads"]] == [
        (formatting.day(on[5], today), "79.4 kg"), (formatting.day(today, today), "79.06 kg")]
    assert "Average of each week" not in page and "Dots are weigh-ins." in text(panel(page, "Body weight"))


def amounts(client) -> dict[str, str]:
    held = panel(client.get("/goals").text, "Every day")
    return dict(zip(map(text, held.find_all("dt")), map(text, held.find_all("dd")), strict=True))


def test_every_amount_of_a_day_is_on_goals_the_3_the_form_does_not_set_too(client):
    sign_in(client)
    uid = only_user().id
    assert panel(client.get("/goals").text, "Every day") is None
    for thing, value in (("food", 2200), ("protein", 150), ("steps", 10000), ("sleep", 7.5), ("water", 2000), ("workouts", 4)):
        ok(services.set_goal(uid, {"amount_of": thing, "target_value": value}, "claude"))
    assert amounts(client) == {"kcal": "2,200", "Protein": "150 g", "Steps": "10,000", "Sleep": "7.5 h", "Water": "2,000 ml"}
    assert "Steps, sleep and water: tell your AI." in text(panel(client.get("/goals").text, "Every day"))
    ok(services.set_goal(uid, {"amount_of": "steps", "target_value": 12000}, "claude"))
    assert amounts(client)["Steps"] == "12,000"
