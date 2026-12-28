"""Progress over 1Y and All: a point a week, the plain average of its weigh-ins (contract signed-in-look.md, decision 14), and the
amounts of a day on Goals (decision 17). Made-up weigh-ins, every figure worked out by hand from the lines above it."""
from datetime import timedelta

import pytest

from app import db, formatting, metrics, services
from app.models import User
from app.services import weight
from tests.signed_in import main, panel, row, text, weight_line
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
    weeks = [formatting.on_day(monday - timedelta(days=n), today) for n in (140, 133, 119, 7, 0)]
    assert [tuple(map(text, read[2:])) for read in line["reads"]] == [
        (f"Week of {weeks[0]}", "82.5 kg", "The average of 2 weigh-ins"), (f"Week of {weeks[1]}", "81.2 kg", "1 weigh-in"),
        (f"Week of {weeks[2]}", "80.5 kg", "The average of 2 weigh-ins"), (f"Week of {weeks[3]}", "79.4 kg", "1 weigh-in"),
        (f"Week of {weeks[4]}", "79.1 kg", "1 weigh-in")]
    first, last = formatting.on_day(on[0], today), formatting.on_day(today, today)
    [big] = [p for p in panel(page, "Body weight").find_all("p", "big")]
    assert text(big) == "79.06 kg" and f"Down 2.94 kg since {first}" in said and f"82 kg on {first} Today" in said
    assert f"From 82 kg on {first} to 79.06 kg on {last}. 7 weigh-ins in 5 weeks, each week's averaged, from {first} to {last}. " \
           f"Latest weigh-in 79.06 kg on {last}." in line["name"]
    assert "Each dot is the average of a week." in said and "Each dot is the last weigh-in" not in said


def parts(page) -> list[int]:
    """How many points each piece of the line joins."""
    [trail] = [d for d in main(page).find_all("div", "trail")]
    return [p.attrs["d"].count("L") + 1 for p in trail.find_all("path") if "ln" in p.classes]


def test_the_weekly_line_stops_where_the_record_breaks_off_and_not_at_one_empty_week(client, weighed):
    assert parts(client.get("/progress?weight=all").text) == [3, 2]


@pytest.mark.parametrize("on, joined", [
    (range(0, 364, 14), [26]),                                            # every 2 weeks for a year: every other week has none
    ([n for n in range(0, 140) if not 64 <= n < 71], [20]),               # each day, and one week off, Monday to Sunday
    ([n for n in range(0, 210) if not 70 <= n < 130], [12, 11]),          # each day, and 60 days off
], ids=["every 2 weeks", "1 week off", "2 months off"])
def test_a_person_who_weighs_now_and_then_has_one_line_and_a_long_break_makes_2(client, on, joined):
    sign_in(client)
    monday = metrics.week_start(today_of(only_user()))
    with db.session_scope() as s:
        for n in on:
            s.add(weight.new(s, s.query(User).one(), monday - timedelta(days=n), 80 + n % 3 / 10, "claude", f"d{n}"))
            s.flush()
    assert parts(client.get("/progress?weight=1y").text) == joined


def test_3_months_go_by_the_day_and_say_nothing_of_a_week(client, weighed):
    on, _, today = weighed
    page = client.get("/progress?weight=3m").text
    assert [tuple(map(text, read[2:])) for read in weight_line(page)["reads"]] == [
        (formatting.on_day(on[5], today), "79.4 kg"), (formatting.on_day(today, today), "79.06 kg")]
    assert "average of a week" not in page


def amounts(client) -> dict[str, str]:
    held = panel(client.get("/goals").text, "Daily targets")
    return dict(zip(map(text, held.find_all("dt")), map(text, held.find_all("dd")), strict=True))


def test_every_amount_of_a_day_is_on_goals_the_3_the_form_does_not_set_too(client):
    sign_in(client)
    uid = only_user().id
    assert panel(client.get("/goals").text, "Daily targets") is None
    for thing, value in (("food", 2200), ("protein", 150), ("steps", 10000), ("sleep", 7.5), ("water", 2000), ("workouts", 4)):
        ok(services.set_goal(uid, {"amount_of": thing, "target_value": value}, "claude"))
    assert amounts(client) == {"kcal": "2,200", "Protein": "150 g", "Steps": "10,000", "Sleep": "7.5 h", "Water": "2,000 ml"}
    assert "To set steps, sleep or water, tell your AI." in text(panel(client.get("/goals").text, "Daily targets"))
    ok(services.set_goal(uid, {"amount_of": "steps", "target_value": 12000}, "claude"))
    assert amounts(client)["Steps"] == "12,000"


def test_a_day_of_2_weigh_ins_is_the_later_one_on_the_line_in_its_row_and_in_the_large_figure(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    yesterday = today - timedelta(days=1)
    for day, kg in ((yesterday, 80), (yesterday, 80.6), (today, 81), (today, 82.4)):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": day.isoformat(), "mode": "reading"}, "claude"))
    then = formatting.on_day(yesterday, today)
    for path in ("/progress", f"/day/{today}"):
        page = client.get(path).text
        line, body = weight_line(page), panel(page, "Body weight")
        assert line["dots"] == [f"{then}: 80.6 kg", f"{formatting.on_day(today, today)}: 82.4 kg"]
        assert [text(p) for p in body.find_all("p", "big")] == ["82.4 kg"] and f"Up 1.8 kg since {then}" in text(body)
        assert "4 weigh-ins on 2 days, the later one of a day drawn, from" in line["name"]
    assert "Each dot is the last weigh-in of its day." in text(panel(client.get("/progress").text, "Body weight"))
    said = text(row(panel(client.get(f"/day/{today}").text, "Body weight"), "Weigh-in today"))
    assert said.startswith("Weigh-in today 82.4 kg You weighed in 2 times. 81 kg") and "81.7" not in said
