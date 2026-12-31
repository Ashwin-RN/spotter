"""How the goals stand in one line, the wishes in a person's own words, a pair's weight, and the weight on a lift's own page
(contract signed-in-look.md, decisions 14, 18 and 19): on Goals, on Today and on /progress/{lift}."""
from datetime import timedelta

import pytest

from app import formatting, services, web
from app.services import body, glance
from tests.signed_in import facts, main, panel, row, text, weight_line
from tests.test_signed_in_look import ok
from tests.test_web import client, only_user, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures


def goal(status, latest=80.0):
    return {"status": status, "latest": latest}


ON, REACHED, EARLY, UNDATED, MORE = (goal(status) for status in ("on track", "reached", "not enough data", "no date", "behind"))
KEPT, OVER, UNKNOWN = ({"kept": kept} for kept in (True, False, None))


@pytest.mark.parametrize("goals, limits, said, rest", [
    ([ON, ON, MORE], [], "2 of 3 on track", ""),
    ([ON], [KEPT, OVER], "2 of 3 on track", ""),
    ([ON, REACHED], [], "2 of 2 on track", "1 is reached."),
    ([REACHED, REACHED], [], "2 of 2 reached", ""),
    ([ON, EARLY], [], "1 on track", "1 is too early to say."),
    ([ON, REACHED, EARLY, UNDATED, MORE], [], "2 on track", "1 is reached. 1 is too early to say. 1 has no date. 1 has more to go."),
    ([REACHED, UNDATED], [], "1 reached", "1 has no date."),
    ([EARLY, UNDATED], [UNKNOWN], "3 goals", "2 are too early to say. 1 has no date."),
    ([goal("behind", None)], [], "1 goal", "1 is too early to say."),
    ([MORE, MORE], [], "2 goals", ""),
], ids=["some", "a limit", "one reached", "all reached", "one too early", "each kind", "reached, no date", "none to judge",
        "nothing logged", "none on track"])
def test_one_line_says_how_the_goals_stand_and_no_goal_that_cannot_be_judged_reads_as_a_miss(goals, limits, said, rest):
    assert glance.standing(goals, limits) == (said, rest)


def test_with_no_goal_there_is_no_line():
    assert glance.standing([]) is None


@pytest.fixture
def person(client):
    sign_in(client)
    return only_user().id, today_of(only_user())


def test_goals_and_today_say_the_same_line(client, person):
    uid, today = person
    ok(services.log_bodyweight(uid, {"kg": 80}, "claude"))
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "target_date": (today + timedelta(days=90)).isoformat()}, "claude"))
    ok(services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "target_value": 100}, "claude"))
    goals = main(client.get("/goals").text)
    [big] = goals.find_all("p", "big")
    assert text(big) == "2 goals" and "1 is too early to say. 1 has no date." in text(goals)
    assert "2 goals" in text(panel(client.get("/today", follow_redirects=True).text, "Goals and more")) and "on track" not in text(goals)


def test_a_wish_is_quoted_as_it_was_said_and_nothing_counts_it(client, person):
    uid, _ = person
    ok(services.set_goal(uid, {"text": "Just want to feel <good> in a t shirt"}, "claude"))
    goals = main(client.get("/goals").text)
    [quoted] = goals.find_all("q")
    assert text(quoted) == "Just want to feel <good> in a t shirt" and "In your words" in text(goals)
    assert not [p for p in goals.find_all("p", "big")] and "No open goals" not in text(goals)
    assert panel(client.get("/today", follow_redirects=True).text, "Goals and more") is None


def test_a_pair_of_dumbbells_says_each_and_a_bar_does_not(client, person):
    uid, _ = person
    ok(services.log_lifts(uid, {"sets": [{"exercise": "Dumbbell Bench Press", "weight_kg": 24, "reps": 10},
                                         {"exercise": "Back Squat", "weight_kg": 60, "reps": 8}]}, "claude"))
    said = [text(s) for s in panel(client.get("/today", follow_redirects=True).text, "Lifts").find_all("summary", "lift")]
    assert "24 kg each" in said[0] and "60 kg" in said[1] and "each" not in said[1]


def test_two_weigh_ins_are_a_line_and_the_later_of_a_day_is_said_in_every_place(client, person):
    uid, today = person
    before = today - timedelta(days=2)
    for day, kg in ((before, 74.2), (today, 74.9), (today, 75.6)):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": day.isoformat(), "mode": "reading"}, "claude"))
    since = f"Up 1.4 kg since {formatting.on_day(before, today)}"
    for address in ("/today", "/progress"):
        page = client.get(address, follow_redirects=True).text
        weight = panel(page, "Body weight")
        assert since in text(weight) and text(weight.find_all("p", "big")[0]) == "75.6 kg", address
        [drawn] = [p for p in weight.find_all("path") if "ln" in p.classes]
        assert drawn.attrs["d"].count("L") == 1 and [text(read[3]) for read in weight_line(page)["reads"]] == ["74.2 kg", "75.6 kg"]
    assert "75.6 kg" in text(row(panel(client.get("/today", follow_redirects=True).text, "Body weight"), "Weigh-in today"))


@pytest.mark.parametrize("ago, kg, said", [
    ([90, 80, 0], [82, 81.3, 79.75], ("79.75 kg", "-1.55 kg")),  # the 80th day before is nearer to the 84th
    ([98, 0], [82, 80], ("80 kg", "-2 kg")),
    ([99, 60, 0], [82, 81, 80], ("80 kg", None)),                            # none within 2 weeks of that day
    ([84], [82], ("82 kg", None)),                                           # the only one is the latest: no change from itself
], ids=["the nearest", "2 weeks off", "none near", "one alone"])
def test_a_lifts_page_sets_the_latest_weigh_in_beside_the_one_nearest_12_weeks_ago(client, person, ago, kg, said):
    uid, today = person
    for days, reps in ((90, 5), (2, 8)):
        ok(services.log_lifts(uid, {"date": (today - timedelta(days=days)).isoformat(),
                                    "sets": [{"exercise": "Back Squat", "weight_kg": 70, "reps": reps}]}, "claude"))
    for days, weight in zip(ago, kg, strict=True):
        ok(services.log_bodyweight(uid, {"kg": weight, "date": (today - timedelta(days=days)).isoformat()}, "claude"))
    held = row(main(client.get("/progress/back-squat").text), "Your body weight")
    then = body.near([(today - timedelta(days=d), w) for d, w in zip(ago, kg, strict=True)], today, today - timedelta(days=84))
    now, change = said
    assert text(held.elements()[0]) == f"Your body weight {now}" and (then is None) == (change is None)
    assert facts(held) == ({f"Since {formatting.day(then[0], today)}": change} if then else {})
    assert ("No weigh-in near 12 weeks ago to set it beside." in text(held)) == (then is None)


def test_as_many_goals_have_a_tick_as_the_line_counts(client, person):
    """The tick is the sheet's, on every verdict that is not .open (decision 21): so the line's number is theirs."""
    uid, today = person
    ok(services.log_bodyweight(uid, {"kg": 80}, "claude"))
    ok(services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 90, "reps": 1}]}, "claude"))
    soon = (today + timedelta(days=60)).isoformat()
    for one in ({"kind": "lift", "exercise": "Back Squat", "target_value": 85, "target_date": soon}, {"kind": "bodyweight", "target_value": 75, "target_date": soon},
                {"kind": "lift", "exercise": "Bench Press", "target_value": 100}):
        ok(services.set_goal(uid, one, "claude"))
    page = main(client.get("/goals").text)
    ticked = [text(e) for row_ in page.find_all("details", "goal") for e in row_.find_all("em") if "open" not in e.classes]
    assert ticked == ["Reached"] and text(page.find_all("p", "big")[0]) == "1 reached"
    sheet = (web.HERE / "static" / "site" / "signed-in.css").read_text(encoding="utf-8")
    assert ".goal summary em:not(.open)::before" in sheet


def test_a_warm_up_is_drawn_as_no_working_set_and_is_never_the_best(client, person):
    uid, today = person
    ok(services.log_lifts(uid, {"date": (today - timedelta(days=3)).isoformat(), "sets": [{"exercise": "Back Squat", "weight_kg": 70, "reps": 5}]}, "claude"))
    ok(services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 20, "reps": 10, "details": {"warm_up": True}},
                                         {"exercise": "Back Squat", "weight_kg": 75, "reps": 5}]}, "claude"))
    [blocks] = panel(client.get("/today", follow_redirects=True).text, "Lifts").find_all("span", "blocks")
    assert [(text(i), i.classes) for i in blocks.find_all("i")] == [("10", ["warm"]), ("5", ["best"])]
