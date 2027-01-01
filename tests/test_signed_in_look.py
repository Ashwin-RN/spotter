"""Today, Progress, Goals and Settings in the signed-in look (contract signed-in-look.md): the frame of the 4 pages, the
figures their rows stand on, and the forms that moved or were split. Made-up data, no network."""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import db, drawn, formatting, services, signed_in_web, wants, web
from app.models import User
from app.services import consent, day_facts, glance, happened, lifts
from app.services import goals as goal_rules
from app.services import progress as progress_data
from evals.four_weeks import four_weeks
from tests import test_web_account as account
from tests import signed_in
from tests.live import Goal
from tests.signed_in import described, facts, text, weight_line
from tests.test_pages_text import parse
from tests.test_time_frames import DAYS, TODAY, person, weigh  # noqa: F401 - person is a fixture
from tests.test_units_pages import KG_OR_KM, LB_MI, set_units
from tests.test_web import NB, client, only_user, pinned, post, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures

ON = date(2026, 12, 28)
SUBJECT = "user_01WEB"  # the stand-in sign-in's identity


def ok(result: dict) -> dict:
    assert "error" not in result, result
    return result


@pytest.fixture
def full(client):
    """A person with 4 weeks of entries, 3 goals and every daily and weekly amount."""
    sign_in(client)
    uid = only_user().id
    ok(four_weeks(uid))
    ok(services.update_settings(uid, {"calorie_target_kcal": 2400, "protein_target_g": 120, "target_sessions_per_week": 3,
                                      "target_cardio_minutes_per_week": 90}, "web"))
    return client


def pages() -> list[str]:
    return [f"/day/{today_of(only_user()).isoformat()}", "/progress", "/goals", "/settings"]


def main_of(page: str):
    [main] = parse(page).find_all("main")
    return main


# ---------------------------------------------------------------- a set and what was said of it

def test_what_was_said_of_one_set_stands_under_that_set_alone(client):
    sign_in(client)
    ok(services.log_lifts(only_user().id, {"sets": [
        {"exercise": "Bench Press", "weight_kg": 40, "reps": 10, "details": {"warm_up": True}},
        {"exercise": "Bench Press", "weight_kg": 80, "reps": 8},
        {"exercise": "Bench Press", "weight_kg": 80, "reps": 7,
         "details": {"reps_left": 1, "rest_s": 180, "technique": "<b>paused</b>", "setup": "seat 4"}}]}, "claude"))
    [sets] = [d for d in main_of(client.get(pages()[0]).text).find_all("dl", "facts") if "Set 1" in d.text()]
    assert [(text(dd), [text(s) for s in dd.find_all("small")]) for dd in sets.find_all("dd")] == [
        ("40 kg × 10, warm-up", ["warm-up"]), ("80 kg × 8", []),
        ("80 kg × 7, 1 rep left, 3 min rest, <b>paused</b>, seat 4", ["1 rep left, 3 min rest, <b>paused</b>, seat 4"])]


def lift_row(client, *sets):
    sign_in(client)
    ok(services.log_lifts(only_user().id, {"sets": [{"exercise": "Bench Press", **one} for one in sets]}, "claude"))
    [row] = [d for d in main_of(client.get(pages()[0]).text).find_all("details") if d.find_all("summary", "lift")]
    [blocks], [facts_] = row.find_all("span", "blocks"), row.find_all("dl", "facts")
    return blocks, [(t.classes, text(t), text(d)) for t, d in zip(facts_.find_all("dt"), facts_.find_all("dd"), strict=True)]


def test_a_drop_set_is_one_joined_block_that_steps_down_and_3_sets_read_as_3(client):
    going_on = {"details": {"same_set": True}}
    blocks, said = lift_row(client, {"weight_kg": 80, "reps": 8}, {"weight_kg": 80, "reps": 8},
                            {"weight_kg": 80, "reps": 8, "details": {"technique": ["drop set"]}},
                            {"weight_kg": 60, "reps": 6, **going_on}, {"weight_kg": 40, "reps": 8, **going_on},
                            {"weight_kg": 80, "reps": 5})
    held = [one for one in blocks.elements() if one.classes != ["sr"]]
    assert [(one.tag, one.classes, text(one)) for one in held if one.tag == "i"] == [("i", [], "8"), ("i", [], "8"), ("i", [], "5")]
    [steps] = [one for one in held if one.tag != "i"]
    assert held.index(steps) == 2 and steps.classes == ["steps"] and steps.attrs["aria-hidden"] == "true"
    assert [(part.classes, text(part)) for part in steps.elements()] == [(["h10"], "8"), (["h8"], "6"), (["h5"], "8")]
    assert [text(one) for one in blocks.find_all("span", "sr")][1:] == ["Set 3, drop set: 80 kg × 8, then 60 × 6, then 40 × 8"]
    assert said == [([], "Set 1", "80 kg × 8"), ([], "Set 2", "80 kg × 8"), ([], "Set 3, drop set", "80 kg × 8"),
                    (["then"], "then", "60 kg × 6"), (["then"], "then", "40 kg × 8"), ([], "Set 4", "80 kg × 5")]


def test_a_rest_pause_is_joined_and_level_and_each_part_keeps_what_was_said_of_it(client):
    blocks, said = lift_row(client, {"weight_kg": 80, "reps": 8, "details": {"technique": ["rest-pause"]}},
                            {"weight_kg": 80, "reps": 3, "details": {"same_set": True, "rest_s": 15}})
    [steps] = blocks.find_all("span", "steps")
    assert [(part.classes, text(part)) for part in steps.elements()] == [(["h10"], "8"), (["h10"], "3")]
    assert said == [([], "Set 1, rest-pause", "80 kg × 8"), (["then"], "then", "80 kg × 3, 15 s rest")]


def test_every_height_a_part_can_have_is_in_the_sheet_and_lower_than_the_one_before():
    sheet = Path(web.HERE, "static/site/signed-in.css").read_text(encoding="utf-8")
    high = [float(re.search(rf"\.steps \.h{n} {{ height: ([\d.]+)rem", sheet).group(1)) for n in (9, 8, 7, 6, 5)]
    assert high == sorted(high, reverse=True) and len(set(high)) == 5
    assert high[0] < float(re.search(r"\.blocks i {[^}]* height: ([\d.]+)rem", sheet).group(1))
    parts = [{"weight_kg": kg, "reps": 5, "words": f"{kg} kg × 5"} for kg in (100, 90, 74, 51, 20, 0)]
    assert [p["high"] for p in signed_in_web._set({"text": "Set 1: x", "parts": parts})["parts"]] == [10, 9, 7, 5, 5, 5]


def test_goals_with_no_date_stand_in_a_group_of_their_own_with_no_plan_and_no_day(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())

    def weigh(kg, ago):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": (today - timedelta(days=ago)).isoformat()}, "claude"))

    def aim(**more) -> int:
        return ok(services.set_goal(uid, more, "claude"))["id"]

    weigh(80, 0)
    aimed, waits = aim(kind="bodyweight", target_value=72), aim(kind="measurement", measurement_kind="hips", target_value=90)
    page = client.get("/goals").text
    said, standing = text(signed_in.panel(page, "Your goals")), client.get("/today", follow_redirects=True).text
    assert said.startswith("Your goals 2 goals 2 have no date. ") and "on track" not in said  # none has a date: none is judged
    assert signed_in.rows(signed_in.panel(standing, "Goals and more"))["Goals"] == "2 goals" and "on track" not in standing
    held = signed_in.goal(page, aimed)
    assert (held["verdict"], held["small"]) == ("", "Now 80\u00a0kg. 8 kg to go.") and held["way"]["mark"] is False
    assert held["path"] is None and not {t for t, _ in held["facts"]} & {"Plan for today", "Pace needed", "Pace so far", "Likely date"}
    held = signed_in.goal(page, waits)
    assert (held["verdict"], held["small"], held["way"], held["path"]) == ("Nothing logged yet", "", None, None)
    assert [t for t, _ in held["facts"]] == ["Set on"] and held["notes"] == ["No start yet: it counts from the first hips measurement."]
    dated = aim(kind="bodyweight", target_value=75, target_date=(today + timedelta(days=60)).isoformat())
    lists = [(ul.attrs.get("aria-label") or ul.attrs.get("aria-labelledby"), [d.attrs["id"] for d in ul.find_all("details")])
             for ul in signed_in.panel(client.get("/goals").text, "Your goals").find_all("ul") if ul.classes == ["list"]]
    assert lists == [("Open goals", [f"goal-{dated}"]), ("undated-title", [f"goal-{aimed}", f"goal-{waits}"])]


def test_the_path_of_a_goal_with_no_date_ends_today_with_its_target_as_a_level_line(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    made = ok(services.set_goal(uid, {"kind": "measurement", "measurement_kind": "waist", "target_value": 80}, "claude"))["id"]
    with db.new_session() as s:  # set 9 days ago, so what was measured since is its path
        s.query(Goal).filter_by(id=made).one().start_date = today - timedelta(days=9)
        s.commit()
    for ago, cm in ((8, 90), (4, 88), (0, 87)):
        ok(services.log_measurement(uid, {"kind": "waist", "value": cm, "date": (today - timedelta(days=ago)).isoformat()}, "claude"))
    held = signed_in.goal(client.get("/goals").text, made)
    assert (held["verdict"], held["small"].replace("\u00a0", " ")) == ("", "Now 87 cm. 7 cm to go.")
    assert held["ends"] == [formatting.on_day(today - timedelta(days=8), today), "Today"]
    assert [figure for _, figure in held["path"]["reads"]] == ["90\u00a0cm", "88\u00a0cm", "87\u00a0cm"]
    assert held["path"]["plan"] is False and held["path"]["words"] == ["80\u00a0cm"]


# ---------------------------------------------------------------- the frame

def test_an_open_page_knows_where_today_is_so_its_tab_takes_one_trip(full):
    """The tab still leads to /today with scripts off. The script goes to the day itself, the same one /today names."""
    sent = full.get("/today", follow_redirects=False).headers["location"]
    for path in pages():
        page = full.get(path).text
        assert re.findall(r'data-today="([^"]+)" data-today-lasts="(\d+)"', page)[0][0] in sent, path
        assert '<a class="tab tab-today" href="/today"' in page, path


@pytest.mark.parametrize("zone, at, day, left", [
    ("Asia/Kolkata", datetime(2026, 12, 28, 18, 29, 59, tzinfo=timezone.utc), "2026-12-28", 1),
    ("Asia/Kolkata", datetime(2026, 12, 28, 18, 30, tzinfo=timezone.utc), "2026-12-29", 24 * 3600),
    ("America/New_York", datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc), "2026-11-01", 25 * 3600),  # the clocks go back
])
def test_today_lasts_until_the_persons_own_midnight(monkeypatch, zone, at, day, left):
    monkeypatch.setattr(db, "utcnow", lambda: at)
    assert web.today_is(User(time_zone=zone)) == (web.links.page("day", date=date.fromisoformat(day)), left)


def test_the_4_pages_are_dark_in_the_sites_type_and_load_nothing_else(full):
    for path in pages():
        page = full.get(path).text
        assert re.findall(r'<meta name="color-scheme" content="([^"]+)">', page) == ["dark"], path
        assert re.findall(r'<link rel="stylesheet" href="([^"?]+)\?v=[0-9a-f]{12}">', page) == ["/static/site/signed-in.css"], path
        assert re.findall(r'<script src="([^"?]+)\?v=[0-9a-f]{12}" defer></script>', page) == [
            "/static/site/page.js", "/static/site/tabs.js"], path
        assert page.count("<script") == 2 and "style=" not in page and "/static/style.css" not in page, path


def test_every_drawing_has_a_name_and_a_description(full):
    for path in pages():
        for svg in parse(full.get(path).text).find_all("svg"):
            assert svg.attrs.get("role") == "img" and all(described(svg).split(". ", 1)), (path, svg.attrs)


def test_no_figure_is_called_behind(full):
    for path in pages()[:3]:  # Settings has a choice about the figures behind an answer
        assert "behind" not in main_of(full.get(path).text).text().casefold(), path


def test_today_and_progress_each_work_the_lift_history_out_once(full, monkeypatch):
    calls, real = [], lifts.history
    monkeypatch.setattr(lifts, "history", lambda *a, **k: calls.append(1) or real(*a, **k))
    for path in pages()[:3]:
        calls.clear()
        assert full.get(path).status_code == 200 and calls == [1], path


# ---------------------------------------------------------------- the figures

def test_a_meals_figures_are_the_sum_of_its_entries():
    food = {"meals": {"lunch": [{"kcal": 180, "protein_g": 9.0}, {"kcal": 290, "protein_g": None}], "breakfast": [{"kcal": 380}],
                      "dinner": []}}
    held = glance.meals(food)
    assert [(m.name, m.kcal) for m in held] == [("breakfast", 380), ("lunch", 470)]
    assert held[0].grams["protein_g"] is None and held[1].grams["protein_g"] == 9.0
    assert glance.meals(None) == []


def test_a_sessions_sets_stand_by_lift_with_the_heaviest_weight():
    sets = [{"exercise": "Bench Press", "weight_kg": 60}, {"exercise": "Pull-Up", "weight_kg": None},
            {"exercise": "Bench Press", "weight_kg": 70}]
    bench, pull = glance.lifts_done(sets)
    assert (bench.exercise, len(bench.sets), bench.heaviest, bench.even) == ("Bench Press", 2, 70, False)
    assert (pull.exercise, pull.heaviest, pull.even) == ("Pull-Up", None, True)


REPS = {"kind": "reps", "unit": "reps", "target_value": 10.0, "latest": 6.0}


@pytest.mark.parametrize("more, said", [
    ({"status": "reached"}, "Reached"),
    ({"status": "on track", "vs_plan": "ahead"}, "Ahead"),
    ({"status": "on track", "vs_plan": "behind"}, "On track"),
    ({"status": "behind"}, ""),
    ({"status": "not enough data"}, "Too early to say"),
    ({"status": "not enough data", "latest": None}, "Nothing logged yet"),
    ({"status": "behind", "latest_grade": "V4"}, ""),
])
def test_a_goal_has_one_verdict(more, said):
    assert glance.verdict({**REPS, **more}).replace("\u00a0", " ") == said


@pytest.mark.parametrize("more, said", [
    ({"status": "behind"}, "4 reps to go"), ({"status": "no date"}, "4 reps to go"), ({"status": "on track"}, "4 reps to go"),
    ({"status": "reached"}, ""), ({"status": "behind", "latest_grade": "V4"}, "Not there yet"), ({"status": "no date", "latest": None}, "")])
def test_what_is_left_of_a_goal_is_said_until_it_is_reached(more, said):
    """A grade has no amount between two, so none is said of one."""
    assert (glance.left({**REPS, **more}) or "").replace("\u00a0", " ") == said


def test_the_count_on_track_takes_the_limits_that_are_kept():
    """"of" how many is said only where every goal can be judged: a limit nobody knows of yet is no miss."""
    goals = [{"status": s, "latest": 80.0} for s in ("on track", "reached", "behind", "not enough data")]
    kept, broken, unknown = ({"kept": k} for k in (True, False, None))
    assert glance.standing(goals[:3], [kept, broken]) == ("3 of 5 on track", "1 is reached.")
    assert glance.standing(goals, [kept, broken, unknown]) == (
        "3 on track", "1 is reached. 2 are too early to say. 2 have more to go.")


def test_a_goal_with_no_date_is_on_no_track_until_it_is_reached():
    assert glance.verdict({**REPS, "status": "no date"}) == ""
    goals = [{"status": s, "latest": 80.0} for s in ("on track", "no date", "behind", "reached")]
    assert glance.standing(goals) == ("2 on track", "1 is reached. 1 has no date. 1 has more to go.")
    assert glance.standing(goals[1:2]) == ("1 goal", "1 has no date.")


def test_what_is_left_is_never_under_0():
    assert glance.to_go(84, 90) == 6 and glance.to_go(100, 90) == 0


def test_how_far_the_weight_went_is_between_the_two_printed_figures():
    points = [{"date": "2026-12-01", "kg": 79.944}, {"date": "2026-12-10", "kg": 81}, {"date": "2026-12-28", "kg": 79.156}]
    assert glance.moved(points, ON) == "Down 0.78\u00a0kg since 1 Dec"  # 79.94 to 79.16, as printed
    assert glance.moved(points[:1], ON) is None
    assert glance.moved([points[0], {**points[2], "kg": 79.941}], ON) == "The same as on 1 Dec"
    assert (glance.rate(-0.24), glance.rate(0.0)) == ("Down 0.24\u00a0kg a week", "Level")


def test_a_bar_past_its_goal_draws_what_is_over_apart():
    under, over = str(drawn.bar(60, 120, (), "a", "b")), str(drawn.bar(130, 120, (), "a", "b"))
    assert 'class="over"' not in under and 'class="over"' in over
    assert drawn.bar(60, 0, (), "a", "b") == "" and drawn.dial(60, 0, [], "a", "b") == ""


def test_a_goals_bar_stands_at_its_start_when_it_went_the_wrong_way():
    assert 'width="0%"' in str(drawn.way(80, 81, 75, 79, "a", "b"))
    assert 'width="20%"' in str(drawn.way(80, 79, 75, 79, "a", "b"))


def test_a_label_is_escaped_in_every_drawing():
    for svg in (drawn.bar(1, 2, (), "<b>", "<b>"), drawn.dial(1, 2, [1], "<b>", "<b>"), drawn.way(1, 2, 3, 2, "<b>", "<b>")):
        assert "<b>" not in svg and "&lt;b&gt;" in svg


def test_a_label_is_escaped_on_a_line_too():
    """A goal's own words stand on its line: its name, its target, the words beside it and what a finger reads."""
    points = [(ON - timedelta(days=n), 80 + n) for n in (2, 1, 0)]
    for more in ({"levels": ((81, "<b>"),)}, {"plan": ((ON, 80), (ON + timedelta(days=9), 78)), "target": "<b>"}):
        svg = str(drawn.water(points, "w", "<b>", "<b>", lambda figure: "<b>", today=ON, dots=("<b>",) * 3, notes=("<b>",) * 3, **more))
        assert "<b>" not in svg and svg.count("&lt;b&gt;") == 12  # 2 for its name, 3 dots, 3 figures and 3 notes read, 1 beside the line


@pytest.mark.parametrize("day, kind", [
    ({"lift_sessions": 1, "cardio_entries": 1}, "lift"), ({"cardio_entries": 1}, "cardio"),
    ({"cardio_entries": 1, "climbs": 1}, "both"), ({"climbs": 1}, "climb"), ({"no_details": 1}, "said"), ({}, "none")])
def test_a_days_block_says_what_the_day_holds(day, kind):
    assert signed_in_web.day_kind(day) == kind
    [block] = signed_in_web.day_blocks([{**day, "date": "2026-12-28"}], ON)
    assert block["words"] == f"Mon 28 Dec, today: {signed_in_web.KIND_WORDS[kind]}"


# ---------------------------------------------------------------- the pages say the services' figures

def test_today_says_what_get_log_and_get_goals_say(full):
    uid, today = only_user().id, today_of(only_user())
    log, held = ok(services.get_log(uid, today.isoformat())), ok(services.get_goals(uid))
    said = main_of(full.get(f"/day/{today}").text).text().replace("\u00a0", " ")
    food = log["days"][0]["food"]
    assert f"{food['total_kcal']:,} kcal" in said and f"{food['remaining_kcal']:,} kcal left" in said
    standing = glance.standing(held["goals"], held.get("limits") or [])
    assert signed_in.rows(signed_in.panel(full.get(f"/day/{today}").text, "Goals and more"))["Goals"] == standing.said
    assert "on track" in standing.said


def test_goals_says_each_goals_label_verdict_and_figure(full):
    charted = ok(services.goal_charts(only_user().id))
    page = parse(full.get("/goals").text)
    for goal in charted["goals"]:
        [row] = [d for d in page.find_all("details", "goal") if d.attrs["id"] == f"goal-{goal['goal_id']}"]
        [summary] = row.find_all("summary")
        assert goal["label"] in summary.text() and glance.verdict(goal) in summary.text()
        assert {b.text() for b in row.find_all("button")} == {"I reached it", "Drop it"}


def test_progress_counts_a_workout_with_no_details_apart(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    ok(day_facts.log_day(uid, {"state": "trained", "date": today.isoformat()}, "claude"))
    assert "1 workout" in (said := main_of(client.get("/progress").text).text()) and "0 lift sessions" not in said and "Of them, no details 1" in said


# ---------------------------------------------------------------- the forms that moved or were split

def test_the_amounts_are_set_on_goals_and_settings_leads_there(full):
    [form] = [f for f in parse(full.get("/goals").text).find_all("form") if f.attrs["action"].startswith("/settings/targets")]
    assert {i.attrs["name"]: i.attrs.get("value") for i in form.find_all("input")}["calorie_target_kcal"] == "2400"
    settings = full.get("/settings").text
    assert "calorie_target_kcal" not in settings and 'href="/goals#targets"' in settings
    saved = post(full, "/settings/targets", calorie_target_kcal="2300", protein_target_g="")
    assert saved.status_code == 303 and "/goals?saved=targets" in saved.headers["location"]
    assert only_user().calorie_target_kcal == 2300 and only_user().protein_target_g is None


def test_a_refused_amount_comes_back_on_goals_open_as_typed(full):
    refused = post(full, "/settings/targets", calorie_target_kcal="2,300", protein_target_g="120")
    assert refused.status_code == 400 and only_user().calorie_target_kcal == 2400
    [row] = [d for d in parse(refused.text).find_all("details") if d.attrs.get("id") == "targets"]
    [box] = [i for i in row.find_all("input") if i.attrs["name"] == "calorie_target_kcal"]
    assert "open" in row.attrs and box.attrs["value"] == "2,300" and box.attrs["aria-invalid"] == "true"


def test_saving_one_answer_leaves_the_others_as_they_are(full):
    uid = only_user().id
    first, second = wants.QUESTIONS[0], wants.QUESTIONS[1]
    ok(services.update_settings(uid, {first.name: first.choices[0].value, second.name: second.choices[0].value}, "web"))
    sent = post(full, "/settings", card="answers", asks=second.name, **{second.name: second.choices[1].value})
    assert sent.status_code == 303
    page = parse(full.get("/settings").text)
    chosen = {i.attrs["name"]: i.attrs["value"] for i in page.find_all("input") if "checked" in i.attrs and i.attrs["type"] == "radio"}
    assert (chosen[first.name], chosen[second.name]) == (first.choices[0].value, second.choices[1].value)


def test_saving_one_unit_leaves_the_other_as_it_is(full):
    ok(services.update_settings(only_user().id, {"weight_unit": "lb", "distance_unit": "mi"}, "web"))
    [form] = [f for f in parse(full.get("/settings").text).find_all("form")
              if any(i.attrs.get("name") == "weight_unit" and i.attrs["type"] == "radio" for i in f.find_all("input"))]
    hidden = {i.attrs["name"]: i.attrs["value"] for i in form.find_all("input") if i.attrs["type"] == "hidden"}
    assert hidden["distance_unit"] == "mi"
    assert post(full, "/settings", **{**hidden, "weight_unit": "kg"}).status_code == 303
    assert (only_user().weight_unit, only_user().distance_unit) == ("kg", "mi")


def test_a_new_account_gets_one_line_to_send_and_no_empty_figure(client):
    sign_in(client)
    today, progress, goals, _ = (main_of(client.get(path).text) for path in pages())
    assert "Set up Spotter with me, and use it for my diet and exercise in all our chats." in today.text() and "Hey, help me set a goal in Spotter." in goals.text()
    for main in (today, progress, goals):
        assert not main.find_all("p", "big") and not [s for s in main.find_all("svg") if s.attrs.get("role") == "img"]


def test_every_row_that_opens_works_with_no_script(full):
    """A row is a details, so it opens by itself, and each figure the script shows is already written in the page."""
    for path in pages():
        for details in main_of(full.get(path).text).find_all("details"):
            assert details.elements()[0].tag == "summary", path
    days = [a.attrs["href"] for a in main_of(full.get("/progress").text).find_all("a") if "data-kcal" in a.attrs]
    today = today_of(only_user())
    assert days == [f"/day/{today - timedelta(days=n)}" for n in range(6, -1, -1)]


# ---------------------------------------------------------------- a read that fails, and midnight between two reads

NO_ACCOUNT = {"error": "no_account", "message": "x", "fix": "y"}


@pytest.mark.parametrize("read, path, gone, stays", [
    ("get_trends", "today", "Body weight", "Breakfast"), ("get_days", "today", "Body weight", "Breakfast"),
    ("get_goals", "today", "on track", "Breakfast"), ("get_trends", "progress", "Eaten a day", "Back Squat"),
    ("get_days", "progress", "Last 28 days", "Eaten a day"), ("get_cardio", "progress", "Outdoor Run", "Back Squat")])
def test_a_read_that_fails_leaves_out_its_own_part_and_the_page_answers(full, monkeypatch, read, path, gone, stays):
    address = pages()[0] if path == "today" else "/progress"
    before = main_of(full.get(address).text).text()
    assert gone in before and stays in before
    monkeypatch.setattr(services, read, lambda *a, **k: NO_ACCOUNT)
    r = full.get(address)
    said = main_of(r.text).text()
    assert r.status_code == 200 and gone not in said and stays in said


def test_a_failed_empty_read_is_not_a_new_account(client, monkeypatch):
    sign_in(client)
    [today, *_] = pages()
    first = "Set up Spotter with me, and use it for my diet and exercise in all our chats."
    assert first in client.get(today).text
    monkeypatch.setattr(services, "account_empty", lambda *a: NO_ACCOUNT)
    r = client.get(today)
    assert r.status_code == 200 and first not in r.text


def test_cardio_read_after_midnight_is_never_drawn_under_the_pages_day(client, monkeypatch):
    """get_cardio is read once more when its day is not the page's; still another day, its part is left out."""
    sign_in(client)
    uid, clock = only_user().id, {"now": db.utcnow()}
    ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 20}, "claude"))
    monkeypatch.setattr(db, "utcnow", lambda: clock["now"])
    real, now, later = services.get_cardio, clock["now"], clock["now"] + timedelta(days=1)
    for at, reads, is_drawn in (([now], 1, True), ([later, now], 2, True), ([later, later], 2, False)):
        seen = []

        def cardio(user_id, *args, at=at, seen=seen):
            clock["now"] = at[min(len(seen), len(at) - 1)]
            seen.append(1)
            out = real(user_id, *args)
            clock["now"] = now
            return out

        monkeypatch.setattr(services, "get_cardio", cardio)
        said = main_of(client.get("/progress").text).text()
        assert len(seen) == reads and ("Outdoor Run" in said) == is_drawn, at


def test_a_refused_weigh_in_keeps_the_page_and_what_was_typed(full):
    [today, *_] = pages()
    r = post(full, f"{today}/weigh-in", kg="abc<b>")
    said = main_of(r.text).text()
    assert r.status_code == 400 and "Body weight" in said and "Breakfast" in said
    assert 'value="abc&lt;b&gt;"' in r.text and "abc<b>" not in r.text


def test_a_day_that_is_not_today_has_neither_the_trend_nor_the_goals(full):
    """A day before today, and one after it, which has a page only when a change of time zone left an entry there."""
    uid = only_user().id
    ok(services.update_settings(uid, {"time_zone": "Pacific/Kiritimati"}, "web"))  # UTC+14
    later = today_of(only_user())
    ok(services.log_bodyweight(uid, {"kg": 79}, "claude"))
    ok(services.update_settings(uid, {"time_zone": "Pacific/Pago_Pago"}, "web"))  # UTC-11
    today = today_of(only_user())
    assert later > today
    for day, held in ((today - timedelta(days=2), "Breakfast"), (later, "79 kg")):
        r = full.get(f"/day/{day}")
        said = main_of(r.text).text().replace("\u00a0", " ")
        assert r.status_code == 200 and held in said and "Body weight" not in said and "on track" not in said, day
        assert signed_in.panel(r.text, "Goals and more") is None and "Goals" not in signed_in.rows(r.text), day


# ---------------------------------------------------------------- Settings: every refusal, and what was agreed to

def the_row(page: str, name: str):
    """The one row, a details, that is open and holds this id or this heading."""
    [row] = [d for d in parse(page).find_all("details") if d.attrs.get("id") == name or
             d.elements()[0].elements()[0].text() == name]
    return row


def refused(row, line: str, field: str) -> None:
    """The row came back open, with the page's own line, tied to each control of the field."""
    assert "open" in row.attrs
    [said] = row.find_all("p", "error")
    assert html.unescape(said.text()) == line
    controls = [n for tag in ("input", "select") for n in row.find_all(tag) if n.attrs.get("name") == field]
    assert controls and all((n.attrs.get("aria-invalid"), n.attrs.get("aria-describedby")) == ("true", said.attrs["id"])
                            for n in controls)


@pytest.mark.parametrize("data", [row[1] for row in account.ZONE_ROWS], ids=[row[0] for row in account.ZONE_ROWS])
def test_each_zone_refusal_comes_back_in_its_own_row(client, data):
    sign_in(client, zone=None)
    r = post(client, "/settings", **data)
    assert r.status_code == 400 and only_user().time_zone is None and "<b>Mars" not in r.text
    refused(the_row(r.text, "Time zone"), account.ZONE_EMPTY if data == {"time_zone": ""} else account.ZONE_LINE, "time_zone")


@pytest.mark.parametrize("data", [row[1] for row in account.SWITCH_ROWS], ids=[row[0] for row in account.SWITCH_ROWS])
def test_each_switch_refusal_comes_back_in_its_own_row_with_the_stored_choice(client, data):
    sign_in(client)
    r = post(client, "/settings/claude-can", **data)
    assert r.status_code == 400 and only_user().claude_can == "log_delete" and "<b>read" not in r.text
    row = the_row(r.text, "Allowed to")
    refused(row, account.SWITCH_LINE, "claude_can")
    assert [i.attrs["value"] for i in row.find_all("input") if "checked" in i.attrs] == ["log_delete"]


@pytest.mark.parametrize("data, lines", [row[1:] for row in account.TARGET_ROWS], ids=[row[0] for row in account.TARGET_ROWS])
def test_each_amount_refused_says_its_line_under_its_field_and_keeps_what_was_typed(client, data, lines):
    sign_in(client)
    r = post(client, "/settings/targets", **data)
    assert r.status_code == 400 and only_user().calorie_target_kcal is None and "<b>x</b>" not in r.text
    row = the_row(r.text, "targets")
    assert "open" in row.attrs
    assert {p.attrs["id"].removesuffix("-error"): html.unescape(p.text()) for p in row.find_all("p", "error")} == lines
    for field in web.TARGET_FIELDS:
        [box] = [i for i in row.find_all("input") if i.attrs.get("name") == field]
        assert box.attrs.get("value", "") == data.get(field, "") and ("aria-invalid" in box.attrs) == (field in lines)
    [check] = [i for i in row.find_all("input") if i.attrs.get("type") == "checkbox"]
    assert ("checked" in check.attrs) == ("add_back_exercise_kcal" in data)


def test_a_reload_of_a_refused_post_goes_to_where_its_form_is(client):
    sign_in(client)
    for address, home in (("/settings/targets", "/goals#targets"), ("/settings/claude-can", "/settings#assistant")):
        r = client.get(address)
        assert r.status_code == 303 and r.headers["location"].endswith(home)
        page = client.get(home).text
        assert f'id="{home.partition("#")[2]}"' in page


@pytest.mark.parametrize("boxes, given, ways", [
    (("terms", "health", "assistant"), 3, {"stop-health", "stop-assistant"}), (("terms", "health"), 2, {"stop-health", "consent"}),
    (("terms",), 1, {"consent"})])
def test_what_was_agreed_to_has_its_day_and_its_way_back(client, make_user, boxes, given, ways):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, boxes)
    sign_in(client, agree=False)
    page = client.get("/settings").text
    main = main_of(page)
    rows = {n: [d for d in main.find_all("details") if d.elements()[0].elements()[0].text() == n]
            for n in ("Terms", "Your health data", "Sending to your assistant")}
    day = formatting.on_day(today_of(only_user()), today_of(only_user()))
    assert all(len(held) == 1 for held in rows.values())
    assert sum(day in held[0].elements()[0].text() for held in rows.values()) == given
    assert {way for way in ("stop-health", "stop-assistant", "consent")
            if re.search(rf'(?:href|action)="/(?:settings/)?{way}[#"]', page)} == ways
    logging_off = "health" not in boxes
    assert page.count(web.LOGGING_OFF) == logging_off
    assert ('href="/foods"' in page) != logging_off
    for stays in ("/settings/export", "/settings/delete", "/sign-out"):  # a person's own ways out, whatever they agreed to
        assert stays in page, stays


def test_taking_back_the_third_box_says_so_in_its_own_row(client):
    sign_in(client)
    page = client.get("/settings").text
    [form] = [f for f in parse(page).find_all("form") if f.attrs["action"].startswith("/settings/stop-assistant")]
    [key] = [i.attrs["value"] for i in form.find_all("input") if i.attrs["name"] == "key"]
    r = post(client, "/settings/stop-assistant", key=key)
    shown = main_of(client.get(r.headers["location"]).text).text()
    assert "Sending to your assistant stopped. It can no longer read or log for you." in shown


@pytest.mark.parametrize("lift, one, said", [
    ("Plank", {"weight_kg": 0, "time_s": 90}, "90 s"), ("Farmer's Carry", {"weight_kg": 36, "distance_m": 40}, "36 kg"),
    ("Assisted Pull-Up", {"weight_kg": -20, "reps": 8}, "20 kg"), ("Band Pull-Apart", {"reps": 20}, "20"),
    ("Pull-Up", {"weight_kg": 0, "reps": 6}, "6 reps")])
def test_a_lift_with_no_estimated_max_says_its_own_best_on_progress(client, lift, one, said):
    sign_in(client)
    ok(services.log_lifts(only_user().id, {"sets": [{"exercise": lift, **one}]}, "claude"))
    [row] = [d for d in main_of(client.get("/progress").text).find_all("details")
             if d.elements()[0].elements()[0].text() == lift]
    assert said in row.elements()[0].text().replace("\u00a0", " ")


def test_what_was_going_on_is_marked_on_the_weight_line_and_said_in_words(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    for n in (26, 14, 2):
        ok(services.log_bodyweight(uid, {"kg": 80, "date": ago(n)}, "claude"))
    assert "mark-says" not in client.get("/progress").text and "mark-band" not in client.get("/progress").text
    for word, first, last in (("flu", 14, 10), ("old trip", 400, 390)):  # the second is over before the line starts
        ok(happened.log(uid, "event", {"about": "ill", "word": word, "date": ago(first), "until": ago(last)}, "claude"))
    page = client.get("/progress").text
    [said] = [e for e in main_of(page).find_all("ul") if "mark-says" in e.classes]
    assert "flu" in said.text() and "old trip" not in page and "mark-band" in page


def test_a_week_nobody_spoke_of_is_not_known_and_never_drawn_as_0(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    ok(services.update_settings(uid, {"target_sessions_per_week": 3, "target_cardio_minutes_per_week": 90}, "web"))
    ok(services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 40, "date": (today - timedelta(days=10)).isoformat()}, "claude"))
    goals, progress = (" ".join(main_of(client.get(path).text).text().split()) for path in ("/goals", "/progress"))
    assert goals.count("Not known") == 2 and "3 left" not in goals and "90 min left" not in goals
    assert "No training is logged in these 7 days." in progress
    ok(services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 30}, "claude"))
    goals, progress = (" ".join(main_of(client.get(path).text).text().split()) for path in ("/goals", "/progress"))
    assert "Not known" not in goals and "60 min left" in goals.replace("\u00a0", " ") and "No training is logged" not in progress


def test_an_average_says_which_days_and_workouts_it_leaves_out(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    for n in range(6):
        ok(services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 2000}], "date": ago(n)}, "claude"))
    ok(day_facts.log_day(uid, {"about": "food", "state": "part", "date": ago(3)}, "claude"))
    ok(services.log_lifts(uid, {"date": ago(2), "sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5}]}, "claude"))
    ok(day_facts.log_day(uid, {"about": "training", "state": "trained", "date": ago(4)}, "claude"))
    said = " ".join(main_of(client.get("/progress").text).text().split())
    assert "Left out 1 day that may not be whole and today, which is not over yet" in said
    assert "No details in 4 weeks 1" in said and "The weekly averages of training leave out 3 weeks of the last 4" in said


# ---------------------------------------------------------------- panels, areas and the fonts

STATIC = Path(web.__file__).parent / "static"


def test_every_kind_of_goal_is_of_an_area_the_sheet_colours():
    sheet = (STATIC / "site" / "signed-in.css").read_text(encoding="utf-8")
    assert set(signed_in_web.AREAS) == set(goal_rules.KINDS)
    for area in {*signed_in_web.AREAS.values(), "food"}:
        assert re.search(rf"\.of-{area} {{ --hue: var\(--{area}\); }}", sheet) and re.search(rf"--{area}: #[0-9a-f]{{6}};", sheet), area


def test_a_question_added_to_the_table_is_a_row_named_for_what_it_asks():
    tone = wants.Question("tone", "How should it sound?", "The words.", (wants.Choice("plain", "Plain", "Short words.", "They like plain words."),), "plain")
    assert web.answer_row(tone) == ("How should it sound?", {})
    assert {web.answer_row(q)[0] for q in wants.QUESTIONS} == {name for name, _ in web.ANSWER_ROWS.values()}


def test_lifts_drawn_together_share_one_scale():
    widest = drawn.reach([[100, 110], [50, 60], [], [80]])
    rises = [float(re.search(r"L\S+ (\S+)\"/>", drawn.spark(line, widest, "a", "b", str))[1]) for line in ([100, 110], [50, 60])]
    assert widest == pytest.approx(.2) and [round(23 - at, 2) for at in rises] == [10, 20]
    assert drawn.spark([80], widest, "a", "b", str) == "" and "NaN" not in drawn.spark([0, 0], 0, "a", "b", str)


@pytest.mark.parametrize("sheet", ["site/base.css", "site/home.css", "site/pages.css", "site/app-pages.css", "site/signed-in.css"])
def test_a_sheet_names_no_font_but_the_sites_two(sheet):
    text = (STATIC / sheet).read_text(encoding="utf-8")
    named = {name for value in re.findall(r"(?:font(?:-family)?|--font):([^;}]*)", text) for name in re.findall(r'"([^"]+)"', value)}
    assert named - {"Segoe UI", "Helvetica Neue"} <= {"DM Sans", "Bebas Neue"} and "monospace" not in text


# ---------------------------------------------------------------- what the pages before them said, and these must

def test_progress_says_the_cardio_of_the_last_7_days_and_each_of_the_4_weeks(full):
    held = ok(services.get_days(only_user().id))["weeks"]
    said = main_of(full.get("/progress").text).text()
    minutes = ok(services.get_trends(only_user().id))["cardio"]["minutes_this_week"]
    assert re.search(rf"Cardio in 7 days {signed_in_web.show(minutes, 'week_minutes')}", said)
    for one in held:
        lifted = one["lift_sessions"]
        assert f"{lifted} lift session{'' if lifted == 1 else 's'} {signed_in_web.show(one['cardio_minutes'], 'week_minutes')} of cardio" in said


@pytest.mark.parametrize("read", ["get_trends", "get_days", "get_cardio"])
def test_a_read_that_fails_is_said_and_never_taken_for_an_empty_record(client, monkeypatch, read):
    sign_in(client)
    ok(services.log_bodyweight(only_user().id, {"kg": 80}, "web"))
    unread = "Some of your figures could not be read."
    assert unread not in client.get("/progress").text
    monkeypatch.setattr(services, read, lambda *a, **k: NO_ACCOUNT)
    page = client.get("/progress").text
    assert unread in page and "Your progress shows here" not in page
    # Today reads the last 7 days and the trend: a cardio list that fails takes nothing from it.
    assert (unread in client.get(pages()[0]).text) is (read != "get_cardio")


def test_no_two_words_run_together_on_the_4_pages(full):
    """Read without the page's look, as a screen reader or a copy has it, a name never touches its figure (Breakfast40 kcal)."""
    from tests.test_web import run_together  # noqa: PLC0415
    for path in pages():
        assert run_together(main_of(full.get(path).text)) == [], path


def test_a_macro_says_what_was_eaten_beside_what_is_left_and_its_goal_before_any_is_logged():
    food = {"total_kcal": 500, "target_kcal": 2000, "macros": {"protein": {"g": 92, "target_g": 150, "left_g": 58},
                                                               "carbs": {"g": None, "target_g": 80, "left_g": None}}}
    eaten = signed_in_web.macro(food, "protein_g", [])
    assert (eaten["of"], eaten["number"], eaten["after"]) == ("92 of 150\xa0g", "58\xa0g", "left")
    none = signed_in_web.macro(food, "carbs_g", [])
    assert (none["of"], none["after"]) == ("Target 80\xa0g", "Not logged")


def test_a_day_of_0_kcal_has_a_hair_of_a_bar_and_a_day_with_nothing_logged_has_none():
    [nothing, zero, some], _ = drawn.days([(kcal, "Mon", "a") for kcal in (None, 0, 900)], None)
    assert ['height="0"' in str(bar) for bar in (nothing, zero, some)] == [True, False, False]


def test_a_goal_with_nothing_logged_says_its_start_and_one_past_its_date_says_so(client):
    sign_in(client)
    uid = only_user().id
    today = today_of(only_user())
    ok(services.set_goal(uid, {"kind": "measurement", "measurement_kind": "waist", "target_value": 80, "start_value": 88,
                               "target_date": (today + timedelta(days=60)).isoformat()}, "web"))
    said = main_of(client.get("/goals").text).text().replace("\xa0", " ")
    assert "Nothing logged yet" in said and "Started at 88 cm" in said
    [held] = ok(services.goal_charts(uid))["goals"]
    late = signed_in_web.goal({**held, "line_ended": True}, today, None, web.goal_words(held))
    assert late["when"] == signed_in_web.PAST


def test_a_source_keeps_its_capitals_on_today():
    source = (Path(web.__file__).parent / "templates/day.html").read_text(encoding="utf-8")
    assert "|capitalize }}.{% if note" not in source and web.SOURCE_WORDS["usda"] == "USDA"


def test_what_the_assistant_may_do_is_said_in_few_words():
    assert all(len(line.split()) <= 36 for line in web.CLAUDE_CAN_LINES.values())
    assert all(len(line.split()) <= 14 for question in wants.QUESTIONS for line in (question.changes, *(c.does for c in question.choices)))


def test_no_button_has_a_text_weight_or_size_of_its_own():
    """One text for every button: the words around it. A size of its own is how one comes to stick out."""
    sheet = re.sub(r"/\*.*?\*/", "", (web.HERE / "static/site/signed-in.css").read_text(encoding="utf-8"), flags=re.S)
    for rule in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet):
        if re.search(r"\.(primary|secondary|action|link)\b|\.copy button", rule[0]) and not rule[0].strip().startswith("@"):
            assert "font-weight" not in rule[1] and "font-size" not in rule[1], rule[0]


# ---------------------------------------------------------------- each weigh-in on the weight line

@pytest.mark.parametrize("which", [0, 1], ids=["today", "progress"])
def test_each_weigh_in_is_a_dot_with_its_day_and_figure_and_the_latest_is_the_one_large_figure(client, which):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    on = lambda n: formatting.on_day(today - timedelta(days=n), today)  # noqa: E731
    for back, kg in ((9, 80), (7, 81), (5, 79.5), (3, 80.5), (0, 80), (0, 82)):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": (today - timedelta(days=back)).isoformat(), "mode": "reading"}, "claude"))
    page = client.get(pages()[which]).text
    line = weight_line(page)
    assert line["dots"] == [f"{on(9)}: 80 kg", f"{on(7)}: 81 kg", f"{on(5)}: 79.5 kg", f"{on(3)}: 80.5 kg",
                            f"{on(0)}: 82 kg"]
    assert [": ".join(map(text, read[2:])) for read in line["reads"]] == line["dots"] and line["lined"]
    assert line["name"] == (f"Body weight. From 80 kg on {on(9)} to 82 kg on {on(0)}. 6 weigh-ins on 5 days, "
                            f"the later one of a day drawn, from {on(9)} to {on(0)}. Latest weigh-in 82 kg on {on(0)}.")
    [big] = [p for p in main_of(page).find_all("p") if "data-read-figure" in p.attrs and "kg" in p.text()]
    assert big.text() == "82\u00a0kg" == line["reads"][-1][3]
    assert f"Up 2 kg since {on(9)}" in text(signed_in.panel(page, "Body weight"))


def test_the_weigh_ins_are_dots_on_a_line_from_the_2nd_day(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    for n in range(1, 7):
        ok(services.log_bodyweight(uid, {"kg": 80 + n / 10, "date": (today - timedelta(days=8 - n)).isoformat()}, "claude"))
        page = client.get("/progress").text
        if n == 1:  # one alone is no line and no dot: the panel says when there is one
            assert not [c for c in main_of(page).find_all("circle") if "weighed" in c.classes]
            assert "One weigh-in in the last 28 days. The chart starts from the second one." in text(main_of(page))
            continue
        line, said = weight_line(page), text(main_of(page))
        assert (len(line["dots"]), line["lined"]) == (n, True) and "joined by a line" not in said


def test_how_far_the_weight_went_is_between_the_two_weigh_ins_as_logged():
    points = [{"date": "2026-12-01", "kg": 79.95, "smoothed": 70}, {"date": "2026-12-28", "kg": 79.15, "smoothed": 70}]
    assert glance.moved(points, ON) == "Down 0.8\u00a0kg since 1 Dec"  # a number and its unit never part
    assert glance.moved(points[:1], ON) is None
    assert glance.moved([points[0], {**points[1], "kg": 79.95}], ON) == "The same as on 1 Dec"


@pytest.mark.parametrize("which", [0, 1], ids=["today", "progress"])
def test_the_weight_line_goes_through_the_weigh_ins_and_nothing_on_it_is_smoothed(client, which):
    """The owner's, 28 December 2026: the data itself. Each day's dot stands on the line, at what was weighed."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    kgs = ((9, 80), (7, 81.25), (5, 79.5), (3, 80.5), (0, 80.85))
    for back, kg in kgs:
        ok(services.log_bodyweight(uid, {"kg": kg, "date": (today - timedelta(days=back)).isoformat()}, "claude"))
    page = client.get(pages()[which]).text
    line = weight_line(page)
    assert line["lined"] and [text(read[3]) for read in line["reads"]] == ["80 kg", "81.25 kg", "79.5 kg", "80.5 kg", "80.85 kg"]
    [trail] = [d for d in main_of(page).find_all("div", "trail") if "weighed" in str([c.classes for c in d.find_all("circle")])]
    dots = [c for c in trail.find_all("circle") if "weighed" in c.classes]
    [path] = [p for p in trail.find_all("path") if "ln" in p.classes]
    joints = [tuple(map(float, xy.split())) for xy in path.attrs["d"].lstrip("M").split("L")]
    for dot, read, (across, down) in zip(dots, line["reads"], joints, strict=True):
        assert float(dot.attrs["cy"]) == pytest.approx(down, abs=.11) == pytest.approx(read[1], abs=.11)
        assert float(dot.attrs["cx"].rstrip("%")) == pytest.approx(across / 3, abs=.11)
    downs = [down for _, down in joints]
    assert min(downs) == downs[1] and max(downs) == downs[2]  # the heaviest is the highest, the lightest the lowest
    [big] = [p for p in main_of(page).find_all("p") if "data-read-figure" in p.attrs and "kg" in p.text()]
    assert text(big) == "80.85 kg"
    said = text(main_of(page))
    assert "Body weight" in said and "Up 0.85 kg since" in said
    assert "trend" not in said.casefold() and "average" not in text([s for s in main_of(page).find_all("section")
                                                                     if s.attrs.get("aria-labelledby") in ("weight-title", "body-weight-title")][0])


def test_a_day_of_several_weigh_ins_is_the_later_one_and_so_is_the_large_figure(client):
    """Whichever is the heavier: a day has one weight, the one logged last."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    for back, kg in ((2, 80), (1, 81), (1, 79.4), (0, 80), (0, 82)):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": (today - timedelta(days=back)).isoformat(), "mode": "reading"}, "claude"))
    page = client.get("/progress").text
    assert [[text(said) for said in read[3:]] for read in weight_line(page)["reads"]] == [["80 kg"], ["79.4 kg"], ["82 kg"]]
    [big] = [p for p in main_of(page).find_all("p") if "data-read-figure" in p.attrs and "kg" in p.text()]
    assert text(big) == "82 kg" and "Each dot is the last weigh-in of its day." in text(signed_in.panel(page, "Body weight"))


def test_a_goal_behind_its_plan_says_what_is_left_and_why(client):
    """Never the word behind (contract, decision 2), and never silent: the row says how far there is to go and is not counted
    as on track, and opened it says why, with the pace needed beside the pace so far."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    for n in range(60, -1, -2):
        ok(services.log_bodyweight(uid, {"kg": 80 + n % 3 / 10, "date": (today - timedelta(days=n)).isoformat()}, "claude"))
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 74, "start_value": 80,
                               "target_date": (today + timedelta(days=42)).isoformat()}, "web"))
    with db.session_scope() as s:
        s.query(goal_rules.Goal).filter_by(user_id=uid).one().start_date = today - timedelta(days=42)
    [held] = services.goal_charts(uid)["goals"]
    assert held["status"] == "behind"
    page = client.get("/goals").text
    [goal] = [d for d in main_of(page).find_all("details") if d.attrs.get("id") == f"goal-{held['goal_id']}"]
    said = text(goal)
    assert said.startswith(f"Body weight 74 kg by {formatting.on_day(today + timedelta(days=42), today)} ") and "Now 80 kg. 6 kg to go." in said
    assert text(signed_in.panel(page, "Your goals")).startswith("Your goals 1 goal ")
    assert "This pace does not get there by this date. You can change the date." in said and facts(goal)["Likely date"] == "Not known yet"
    assert "Ask your AI how to get there." in said and "behind" not in said.casefold()
    assert facts(goal)["Plan for today"] == "77 kg" and {"Pace needed", "Pace so far"} <= set(facts(goal))
    assert signed_in.rows(signed_in.panel(client.get(pages()[0]).text, "Goals and more"))["Goals"] == "1 goal"
    assert "on track" not in text(main_of(page))


def test_what_stands_in_a_stretched_box_is_styled_by_a_class_of_its_own(full):
    """A shape drawn through <use> is out of reach of a rule that names the drawing around it (.spark path): it would be
    there and not be seen. So each shape in a symbol has a class, its own or its group's inside the symbol, or is only drawn
    again by one that has."""
    seen, sheet = 0, (STATIC / "site" / "signed-in.css").read_text(encoding="utf-8")
    for path in pages():
        for box in main_of(full.get(path).text).find_all("symbol"):
            for shape in [n for n in box.iter() if n.tag in ("path", "rect", "line", "use")]:
                held = [shape, *(a for a in shape.ancestors() if a.inside("symbol"))]
                assert shape.inside("clippath") or any(n.classes for n in held), (path, shape.attrs)
                seen += 1
            alone = [c for n in box.iter() for c in n.classes]
            assert all(re.search(rf"(?:^|[,}}])\s*(?:\.[\w-]+)*\.{re.escape(c)}\b[^{{}}]*{{", sheet, re.M) for c in alone), (path, alone)
    assert seen > 9


# ---------------------------------------------------------------- the large figure, the line and the words

@pytest.fixture
def weighed(person):
    """Weigh-ins whose latest is not today's and has two decimals: 80.25 kg two days back, the 1W frame holding two."""
    for n, kg in ((200, "82.5"), (40, "81"), (5, "80.6"), (2, "80.25")):
        weigh(person, n, kg)
    return person


@pytest.mark.parametrize("units", [None, LB_MI], ids=["kg", "lb"])
@pytest.mark.parametrize("key", list(DAYS))
def test_the_big_figure_the_read_out_and_the_desc_agree(client, weighed, key, units):
    """On every frame the large figure, the line's last read and its Latest in words are one weigh-in: the frame's
    latest, as entered, with its date (decisions 8, 8a and 11; signed-in-look.md, 14). A year and All go through each week's
    average, so there the line's last read is that week's, and the figure and the words stay the weigh-in's."""
    if units:
        set_units(weighed, "lb", "mi")
    page = client.get("/progress" if key == "1m" else f"/progress?weight={key}").text
    latest = progress_data.bodyweight_frame(weighed, TODAY, DAYS[key])["weight"]["latest"]
    assert (latest["kg"], latest["date"]) == (80.25, "2026-11-08")
    card, line = signed_in.panel(page, "Body weight"), signed_in.weight_line(page)
    [big] = card.find_all("p", "big")
    value, when = big.text().strip(), formatting.on_day(latest["date"], TODAY)
    assert when == "8 Nov" and value == formatting.show(latest["kg"], "weigh_in", page=True, units=units)
    said = value.replace(NB, " ")  # text inside an SVG keeps a plain space
    assert said == ("80.25 kg" if units is None else formatting.show(80.25, "weigh_in", units=LB_MI))
    if key in ("1y", "all"):  # each week's average is a point: 80.6 and 80.25 kg in the week of 2 Nov
        week = "80.4 kg" if units is None else "177.3 lb"
        assert [x.replace(NB, " ") for x in line["reads"][-1][2:]] == ["Week of 2 Nov", week, "The average of 2 weigh-ins"]
        assert line["dots"][-1].replace(NB, " ") == f"Week of 2 Nov: {week}, average of 2"
        assert line["name"].replace(NB, " ").endswith(f" Latest weigh-in {said} on {when}.")
    else:
        assert line["reads"][-1][2:] == [when, value]
        assert line["dots"][-1].replace(NB, " ") == f"{when}: {said}"
        assert line["name"].replace(NB, " ").endswith(f" Latest {said} on {when}.")
    assert signed_in.facts(card)["Latest"] == f"{said} on {when}"
    if units:
        assert said.endswith(" lb") and not KG_OR_KM.search(card.text() + line["name"] + str(line["reads"]))
