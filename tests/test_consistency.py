"""T7, the step 2 part: a figure on a page is the figure Claude reads, printed by the one formatter.

For each figure that is both on Progress and in get_trends (and get_progress), and both on Goals and in
get_goals, the page's text holds exactly show(value, quantity, page=True) of the result's number, inside
the figure's own element. Text inside an SVG chart and a label built in a service are compared with
page=False. The chart's description never widens.

Run on the real services, on the four-week account and on an edge account, so show on both sides holds
whatever precision a service field carries. An open goal card reads goal_charts, unrounded: its cells are held
to goal_charts' own fields, and its now figure to the one plan_line prints.
"""

from __future__ import annotations

import html
import re
from datetime import date

import pytest
from sqlalchemy import func, select

from app import db, fitness_store, links, services, users
from app.formatting import day, field, on_day, on_day_utc, show, widen
from app.models import User
from tests.live import Bodyweight, CardioEntry, FoodEntry, Goal, LiftSession, Measurement, Program, Routine, SavedFood
from app.services import lifts

from . import signed_in
from . import text_rules as tr
from .test_pages_text import edge_account, four_week_account
from .test_web import FIXED_NOW, client, only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

ACCOUNTS = {"four weeks": four_week_account, "edge": edge_account}
# A goal's figures take the goal unit's quantity (contract section C).
GOAL_QUANTITY = {"bodyweight": "bodyweight_derived", "lift": "estimated_max", "cardio_best": "goal_time"}


def text_of(markup: str) -> str:
    """The text a person reads in a piece of markup, one string."""
    return " ".join(p.text for p in tr.html_text(markup))


def holds(text: str, figure: str) -> bool:
    """The figure stands whole in the text: not the end of a longer number, not the start of one."""
    return re.search(rf"(?<![\d.,:+-]){re.escape(figure)}(?!\d|,\d|\.\d|:\d)", text) is not None


def facts(markup: str) -> dict[str, str]:
    """{dt text: dd text} of every dl in the markup."""
    return {text_of(dt): text_of(dd) for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", markup, re.S)}


def figure(text: str, value, quantity: str, page: bool = True, **kw) -> None:
    shown = show(value, quantity, page=page, **kw)
    assert holds(text, shown), (shown, text)


@pytest.fixture(params=sorted(ACCOUNTS))
def account(request, client):
    sign_in(client)
    user_id = only_user().id
    ACCOUNTS[request.param](user_id)
    return user_id


# ---------------------------------------------------------------- Progress and get_trends

def test_progress_holds_get_trends_figures(client, account):
    """The weigh-ins, the food, the training and the cardio of get_trends, each in the panel that names it, row by row and
    whole, so no figure stands under another's name. The two targets of a week are on Goals."""
    trends = services.get_trends(account)
    page, today = client.get("/progress").text, trends["today"]
    bw, cal, ses, car, m = (trends["bodyweight"], trends["calories"], trends["sessions"], trends["cardio"],
                            trends["maintenance"])
    assert bw is not None and cal is not None
    assert signed_in.rows(signed_in.panel(page, "Body weight")) == {"Weigh-ins": show(bw["weigh_ins_28d"], "count")}

    food = signed_in.panel(page, "Eaten a day")
    [big] = food.find_all("p", "big")
    averaged = cal["avg_7d"] is not None
    assert big.text().strip() == (show(cal["avg_7d"], "kcal", page=True) if averaged else "No average")
    [said] = [n for n in food.find_all("span", "note") if "data-read-note" in n.attrs]
    assert signed_in.text(said) == ("7-day average" if averaged else "Last 7 days")
    held = {"4-week average": show(cal["avg_28d"], "kcal")}
    held |= {"Calories to keep your weight": show(m["kcal"], "maintenance")} if m else {"Calories to keep your weight": "Not known yet"}
    assert signed_in.rows(food) == held
    counted = {name: f"{n} day{'' if n == 1 else 's'}" for name, n in (("Logged in 4 weeks", cal["days_logged_28d"]),
                                                                      ("Logged in 7 days", cal["days_logged_7d"]))}
    assert signed_in.facts(signed_in.row(food, "4-week average")) == {
        **counted, "From estimates": show(cal["estimated_share_pct_28d"], "percent"), "Left out": "today, which is not over yet"}
    aim = [signed_in.described(svg) for svg in food.find_all("svg") if svg.find_all("desc") and "target" in svg.text()]
    assert aim == ([] if cal["target_kcal"] is None else
                   [f"Your target. The dashed line is your target, {show(cal['target_kcal'], 'kcal')} a day."])
    assert [signed_in.text(t) for t in food.find_all("text", "goal-words")] == (
        [] if cal["target_kcal"] is None else [f"Target {show(cal['target_kcal'], 'kcal', unit=False)}"])
    if m:
        stands = signed_in.facts(signed_in.row(food, "Calories to keep your weight"))
        assert stands == {"Days counted": f"{on_day(m['from'], today)} to {on_day(m['to'], today)}", "Days with food": show(m["days_logged"], "count"),
                          "Eaten a day": show(m["intake_avg_kcal"], "kcal"), "Average weight moved": show(m["weight_change_kg"], "weight_change"), "Left out": "today, which is not over yet"}

    training, runs = signed_in.panel(page, "Last 28 days"), signed_in.panel(page, "Cardio in 28 days")
    assert signed_in.rows(training) == {"Lift sessions a week": show(ses["per_week_4w"], "count_avg"),
                                        "Cardio in 7 days": show(car["minutes_this_week"], "week_minutes")}
    week = signed_in.facts(signed_in.row(training, "Lift sessions a week"))
    assert week == {"In the last 7 days": f"{ses['this_week']} lift session{'' if ses['this_week'] == 1 else 's'}"}
    assert signed_in.text(runs.find_all("span", "note")[0]) == f"{show(car['minutes_per_week_4w'], 'week_minutes')} a week"

    aims = {"Lift sessions": (ses["this_week"], ses["target_per_week"], "count"),
            "Cardio": (car["minutes_this_week"], car["target_minutes"], "week_minutes")}
    targets = signed_in.panel(client.get("/goals").text, "Last 7 days")
    drawn = [signed_in.described(svg) for svg in targets.find_all("svg")] if targets else []
    assert drawn == [f"{name}, last 7 days. {show(now, quantity)} of {show(target, quantity)}"
                     for name, (now, target, quantity) in aims.items() if target]
    left = {name: show(max(target - now, 0), quantity) for name, (now, target, quantity) in aims.items() if target is not None}
    assert [signed_in.text(row) for row in (targets.find_all("div", "row") if targets else [])] == [
        f"{name} {'Done' if show(0, aims[name][2]) == more else f'{more} left'}" for name, more in left.items()]


def test_the_body_weight_figure_and_its_line_hold_the_latest_weigh_in(client, account):
    latest = services.get_trends(account)["bodyweight"]["series"][-1]
    page = client.get("/progress").text
    said, on = show(latest["kg"], "weigh_in"), on_day(latest["date"], services.get_trends(account)["today"])  # as entered
    card, line = signed_in.panel(page, "Body weight"), signed_in.weight_line(page)
    [big] = card.find_all("p", "big")
    assert signed_in.text(big) == said == signed_in.facts(card)["Latest"].removesuffix(f" on {on}")
    assert [plain(part) for part in line["reads"][-1][2:4]] == [on, said] and line["dots"][-1] == f"{on}: {said}"
    assert line["name"].endswith(f" Latest {said} on {on}.")
    [svg] = [svg for svg in card.find_all("svg") if signed_in.described(svg) == line["name"]]
    assert "\u00a0" not in signed_in.as_said(svg)


# Each account's weigh-ins of the last 28 days: the first, the latest, and what the panel says of the two.
WENT = {"four weeks": (79.9, 78.6, "Down 1.3 kg since"), "edge": (80, 80, "The same as on")}


@pytest.mark.parametrize("name", sorted(ACCOUNTS))
def test_the_change_of_the_weight_is_between_get_trends_own_first_and_latest_weigh_in(client, name):
    """The words beside the large figure and the figure at the line's start are weigh-ins of get_trends' series. Nothing is
    smoothed, and no weekly rate of the weight is on the page."""
    sign_in(client)
    account = only_user().id
    ACCOUNTS[name](account)
    trends, (first, latest, went) = services.get_trends(account), WENT[name]
    bw = trends["bodyweight"]
    assert (bw["series"][0]["kg"], bw["series"][-1]["kg"], bw["now"]) == (first, latest, latest) and "smoothed" not in bw
    held, on = signed_in.panel(client.get("/progress").text, "Body weight"), on_day(bw["series"][0]["date"], trends["today"])
    [beside] = [n for n in held.find_all("span", "note") if "data-read-note" in n.attrs]
    assert signed_in.text(beside) == f"{went} {on}"
    [ends] = [p for p in held.find_all("p") if "ends" in p.classes]
    assert [signed_in.text(end) for end in ends.elements()] == [f"{first} kg on {on}", "Today"]
    assert signed_in.weight_line(held)["name"].startswith(
        f"Body weight. From {first} kg on {on} to {latest} kg on {on_day(trends['today'], trends['today'])}. ")
    said = signed_in.text(held)
    assert "Weigh-ins" in said and "a week" not in said and "trend" not in said.casefold()


def test_the_lift_rows_hold_get_progress_figures(client, account):
    """Every lift's row, whole: its figure, then its facts once it is open, each term its own figure. A lift with no
    estimated max says which of the two reasons it is, told apart by lifts.history's reps_only, and never 0 kg."""
    result = services.get_progress(account)
    panel = signed_in.panel(client.get("/progress").text, "Lifts")
    shown = signed_in.rows(panel)
    assert result["lifts"] and set(shown) == {row["exercise"] for row in result["lifts"]}
    for row in result["lifts"]:
        name, opened = row["exercise"], signed_in.row(panel, row["exercise"])
        text, best = signed_in.text(opened), services.get_progress(account, name)["lift"]["best_set"]
        bare = reps_only(account).get(name)
        if row["current_estimated_max_kg"] is not None:
            assert shown[name] == show(row["current_estimated_max_kg"], "estimated_max")
        else:
            reason = "Needs added weight" if bare else "Needs a weighted set of 1 to 10 reps"
            assert not re.search(r"(?<![\d.,])0 kg", text)
            assert shown[name] == (f"{show(bare['reps'], 'reps')} rep{'' if bare['reps'] == 1 else 's'}" if bare else "")
        want = {}
        if best:  # read from lifts.history on the page and from get_progress here
            want["Best set"] = f"{show(best['weight_kg'], 'weight_kg')} \u00d7 {show(best['reps'], 'reps')}"
        if row["slope_per_week"] is not None:
            slope = show(row["slope_per_week"], "rate").lstrip("+-")
            want["Trend"] = "Level" if slope == "0" else f"{'Up' if row['slope_per_week'] > 0 else 'Down'} {slope} kg a week"
        want["Last trained"] = on_day(row["last_trained"], result["today"])
        if row["current_estimated_max_kg"] is None:
            want["Estimated max"] = reason
        assert signed_in.facts(opened) == want, name
        assert f"/progress/{links.slug(name)}" in [a.attrs.get("href") for a in opened.find_all("a")]


def reps_only(user_id: int) -> dict:
    """lifts.history's reps_only, the read the page's no-added-weight rows come from."""
    with db.new_session() as s:
        return lifts.history(s, user_id, users.today_for(s.get(User, user_id)))["reps_only"]


def plain(text: str) -> str:
    return text.replace("\u00a0", " ")


def test_the_cardio_rows_hold_get_cardio_figures(client, account):
    """Each Cardio row, by its activity's name, term by term: the last 28 days' minutes and sessions, the fastest pace as
    get_cardio gives it, and the last day, which opens. So sessions and time swapped, or a count matched inside a day,
    fail."""
    result = services.get_cardio(account)
    panel = signed_in.panel(client.get("/progress").text, "Cardio in 28 days")
    assert result["activities"]
    assert signed_in.rows(panel) == {a["exercise"]: show(a["minutes_28d"], "week_minutes") for a in result["activities"]}
    for a in result["activities"]:
        opened = signed_in.row(panel, a["exercise"])
        want = {"Logged": f"{a['sessions_28d']} session{'' if a['sessions_28d'] == 1 else 's'}",
                **({"Fastest pace ever": f"{a['fastest_pace']} per km"} if a["fastest_pace"] else {}),
                "Last done": on_day(a["last_date"], result["today"])}
        assert signed_in.facts(opened) == want, a["exercise"]
        assert [link.attrs["href"] for link in opened.find_all("a")] == [f"/day/{a['last_date']}"]


def lift_tile(page: str, variant: str) -> str:
    """A lift page's tile of that variant, its text as a person reads it."""
    return text_of(re.search(rf'<div class="tile tile-{variant}(?: is-empty)?">(.*?)</div>', page, re.S).group(1))


def lift_list(page: str, title_id: str) -> list[str]:
    """Each line of the lift page's card named by that h2 id, its text as a person reads it."""
    card = re.search(rf'aria-labelledby="{title_id}">(.*?)</section>', page, re.S).group(1)
    return [text_of(li) for li in re.findall(r"<li[^>]*>(.*?)</li>", card, re.S)]


@pytest.mark.parametrize("name", sorted(ACCOUNTS))
def test_a_lifts_page_holds_its_figures(client, monkeypatch, name):
    """Every lift's page, on both accounts at the fixed day: each tile, the chart card's figure, each best and each
    session, against get_progress with the lift and lifts.history's reps_only, each through its own filter, every day
    worded against get_progress' today. A lift with no estimated max says why, and never 0 kg."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    account = only_user().id
    ACCOUNTS[name](account)
    rows = services.get_progress(account)["lifts"]
    assert rows
    for row in rows:
        result = services.get_progress(account, row["exercise"])
        lift, today = result["lift"], result["today"]
        page = client.get(f"/progress/{links.slug(row['exercise'])}").text
        top, best, sessions = (lift_tile(page, v) for v in ("max", "best", "sessions"))
        bare = reps_only(account).get(row["exercise"])
        if lift["current_estimated_max_kg"] is not None:
            figure(top, lift["current_estimated_max_kg"], "estimated_max", unit=False)
            chart = text_of(re.search(r'<p class="figure">(.*?)</p>', page, re.S).group(1))
            figure(chart, lift["current_estimated_max_kg"], "estimated_max")
        else:  # the Lifts card's two reasons, told apart by reps_only
            assert top.endswith("Needs added weight" if bare else "Needs a weighted set of 1 to 10 reps")
            assert '<p class="figure">' not in page
        assert not re.search(r"(?<![\d.,])0\s?kg", text_of(page))
        if lift["best_set"]:
            b = lift["best_set"]
            figure(best, b["weight_kg"], "weight_kg", unit=False)
            assert holds(best, f"kg \u00d7 {show(b['reps'], 'reps')}") and holds(best, day(b["date"], today))
        elif bare:
            assert holds(best, f"{show(bare['reps'], 'reps')} reps") and holds(best, day(bare["date"], today))
        else:  # neither a best set nor reps_only: the empty tile says why
            assert best.endswith("No weighted set of 1 to 10 reps yet"), best
        figure(sessions, lift["sessions"], "count")
        assert holds(sessions, f"last trained {day(lift['last_trained'], today)}")
        want = []
        for p in reversed(lift["bests"]):
            q = "estimated_max" if p["kind"] == "estimated_max" else "weight_kg"
            wide = q == "estimated_max" and show(p["value"], q) == show(p["previous"], q)
            want.append(f"{day(p['date'], today)}: {lifts.BEST_LABELS[p['kind']]} {show(p['value'], q, page=True, widened=wide)}, "
                        f"up from {show(p['previous'], q, page=True, widened=wide)}")
        assert lift_list(page, "bests-title") == want
        assert lift_list(page, "sessions-title") == [
            f"{day(p['date'], today)}: estimated max {show(p['estimated_max_kg'], 'estimated_max', page=True)}"
            for p in reversed(lift["estimated_max_over_time"])]


# ---------------------------------------------------------------- Goals, get_goals and goal_charts

# What a goal's row says of it, where its status alone decides (signed-in-look.md), and the 2 that are drawn as going well.
VERDICTS = {"reached": "Reached", "not enough data": "Too early to say"}
WELL = ("reached", "on track")


def likely(g: dict, today: str) -> str:
    """The days a goal is likely reached on, from projected_range."""
    held = g["projected_range"]
    if not held:
        return "Not known yet"
    if held["to"] is None:
        return f"{on_day(held['from'], today)} at the soonest"
    ends = [on_day(held[end], today) for end in ("from", "to")]
    return ends[0] if ends[0] == ends[1] else f"By {ends[1]}" if held["from"] == today else " to ".join(ends)


def left_of(g: dict, q: str) -> str:
    """What stands under a goal's bar after its figure: the way still to go, and nothing once it is reached."""
    faster = " faster" if q == "goal_time" else ""  # a time is beaten
    return "" if g["status"] == "reached" else f" {show(abs(g['target_value'] - g['latest']), q)}{faster} to go."


def test_each_goal_holds_get_goals_figures(client, account):
    result = services.get_goals(account, True)
    today, zone = result["today"], only_user().time_zone
    page = client.get("/goals").text
    assert result["goals"]
    for g in result["goals"]:
        shown = signed_in.goal(page, g["goal_id"])
        held, q = dict(shown["facts"]), GOAL_QUANTITY.get(g["kind"]) or ("bpm" if g["unit"] == "bpm" else "cm")
        assert shown["name"] == f"{html.unescape(g['label'])} by {on_day(g['target_date'], today)}"
        assert held["Started at"] == f"{show(g['start_value'], q, page=True)} on {on_day(g['start_date'], today)}"
        if g["latest"] is None:
            assert (shown["small"], shown["verdict"]) == ("", "Nothing logged yet")
        else:  # get_goals' latest, rounded: the now figure prints it, or the widened plan_line's
            now = re.fullmatch(r"Now (\S+?(?:\u00a0\S+)?)\.( .* to go\.)?", shown["small"])[1]
            assert now == show(g["latest"], q, page=True) or holds(g["plan_line"], plain(now))
            assert shown["verdict"] == VERDICTS.get(g["status"], shown["verdict"]) and shown["well"] == (g["status"] in WELL)
            assert (g["status"] == "behind") == (shown["verdict"] == "")
        if g["vs_plan"] not in (None, "on the line"):  # Plan for today: the plan figure plan_line prints (rule 2)
            assert holds(g["plan_line"], plain(held["Plan for today"])), held["Plan for today"]
        else:
            assert "Plan for today" not in held or g["vs_plan"] is None
        pace = "time_pace" if g["kind"] == "cardio_best" else "rate"
        for name, value in (("Pace needed", g["needed_per_week"]), ("Pace so far", g["actual_per_week"])):
            if value is None:
                continue
            words = "" if pace == "time_pace" else f"\u00a0{g['unit']} a week"
            assert held[name] == show(value, pace, page=True) + words, (name, held[name])
        assert held.get("Likely date") == (None if g["status"] == "reached" else likely(g, today))
    closed = signed_in.panel(page, "Your goals").find_all("li")
    for g in result["closed"]:
        [item] = [li for li in closed if li.attrs.get("id") == f"goal-{g['goal_id']}"]
        assert signed_in.text(item).startswith(plain(html.unescape(g["label"])))
        if g["closed_at"]:
            [note] = item.find_all("span", "note")
            assert signed_in.text(note).split(" on ", 1)[1] == plain(on_day_utc(g["closed_at"], zone, today))


def verdict_of(g: dict) -> str:
    """The one verdict of a goal by its status. One that is neither reached nor on track has none, and
    is never called behind: how far there is to go stands under its bar."""
    if g["status"] == "reached":
        return "Reached"
    if g["latest"] is None:
        return "Nothing logged yet"
    if g["status"] == "on track":
        return "Ahead" if g["vs_plan"] == "ahead" else "On track"
    return VERDICTS.get(g["status"], "")


@pytest.mark.parametrize("name", sorted(ACCOUNTS))
def test_each_open_goal_holds_goal_charts_figures_term_by_term(client, monkeypatch, name):
    """Every open goal on both accounts at the fixed day, term by term, against goal_charts' own unrounded fields: each
    figure through show with page=True, the now and plan figures widened exactly when formatting.widen is (rule 2) and so
    the ones plan_line prints, and every day worded against goal_charts' today."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    account = only_user().id
    ACCOUNTS[name](account)
    result = services.goal_charts(account)
    today = result["today"]
    page = client.get("/goals").text
    assert result["goals"]
    for g in result["goals"]:
        shown = signed_in.goal(page, g["goal_id"])
        q = GOAL_QUANTITY.get(g["kind"]) or ("bpm" if g["unit"] == "bpm" else "cm")
        assert shown["verdict"] == verdict_of(g)
        assert shown["well"] == (g["status"] in WELL)
        wide = g["latest"] is not None and widen([g["latest"], g["should_be_today"]], q)
        start, by = show(g["start_value"], q, page=True), on_day(g["target_date"], today)
        assert shown["name"] == f"{html.unescape(g['label'])} by {by}"
        want = [("Started at", f"{start} on {on_day(g['start_date'], today)}")]
        if g["vs_plan"] != "on the line" and not g["line_ended"]:  # rule 3, and rule 2: the figure plan_line prints
            want.append(("Plan for today", show(g["should_be_today"], q, page=True, widened=wide)))
            assert not g["plan_line"] or holds(g["plan_line"], plain(want[-1][1]))
        pace = "time_pace" if g["kind"] == "cardio_best" else "rate"
        for fact, value, missing in (("Pace needed", g["needed_per_week"], "Not worked out yet"),
                                     ("Pace so far", g["actual_per_week"], "Not enough data yet")):
            words = "" if pace == "time_pace" else f"\u00a0{g['unit']} a week"
            want.append((fact, show(value, pace, page=True) + words if value is not None else missing))
        if g["status"] != "reached":
            want.append(("Likely date", likely(g, today)))
        assert [one for one in shown["facts"] if one[0] != "Measured by"] == want
        if g["latest"] is None:
            assert shown["small"] == "" and "Measured by" not in dict(shown["facts"])
            assert shown["way"]["says"].startswith(f"Nothing logged yet. From {start} to ")
            continue
        assert g["kind"] != "bodyweight" or dict(shown["facts"])["Measured by"] == "the latest weigh-in"
        now = show(g["latest"], q, page=True, widened=wide)
        assert shown["small"] == f"Now {now}.{left_of(g, q)}"
        assert holds(g["plan_line"], plain(now))
        assert shown["way"]["says"].startswith(f"Now {now}. It started at {start}. The goal is ")
        assert shown["way"]["mark"] == (not g["line_ended"])
        assert len(shown["notes"]) == (2 if g["status"] == "behind" and not g["line_ended"] else 1)


# ---------------------------------------------------------------- Foods and list_saved_foods (pass B15)

def saved_food_rows(page: str) -> tuple[list[str], list[list[str]]]:
    """Foods' Saved foods table: its headers, then each row's cells in order, each cell's text as a person reads it."""
    card = re.search(r'<section class="card saved-foods"[^>]*>(.*?)</section>', page, re.S).group(1)
    headers = [text_of(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", card, re.S)]
    body = re.search(r"<tbody>(.*?)</tbody>", card, re.S).group(1)
    return headers, [[text_of(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
                     for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S)]


def test_each_saved_food_row_holds_list_saved_foods_figures_cell_by_cell(client, account):
    """Every live saved food, in list_saved_foods' order, cell by cell under its header: the name,
    the serving as written, kcal_per_serving, times_logged as a count and grams_per_serving, each through show, a food
    with no grams an empty cell, and the Grams column only when some food has grams. So two columns swapped, a figure
    off the formatter, or a deleted food shown, fail."""
    live = [f for f in services.list_saved_foods(account)["foods"] if f["deleted_at"] is None]
    assert live
    weighed = any(f["grams_per_serving"] is not None for f in live)
    headers, rows = saved_food_rows(client.get("/foods").text)
    assert headers == ["Food", "Serving", "kcal", "Times logged"] + (["Grams (g)"] if weighed else []) + \
        ["Edit", "Delete"]
    want = []
    for f in live:
        cells = {"Food": f["name"], "Serving": f["serving_label"],
                 "kcal": show(f["kcal_per_serving"], "kcal_per_serving", page=True, unit=False),
                 "Times logged": show(f["times_logged"], "count", page=True),
                 "Grams (g)": "" if f["grams_per_serving"] is None else show(f["grams_per_serving"], "grams", page=True,
                                                                              unit=False),
                 "Edit": "Edit", "Delete": "Delete"}
        want.append([cells[h] for h in headers])
    assert rows == want


def test_the_edge_account_has_a_cardio_time_goal_and_a_closed_goal(client):
    sign_in(client)
    user_id = only_user().id
    edge_account(user_id)
    result = services.get_goals(user_id, True)
    assert any(g["kind"] == "cardio_best" for g in result["goals"]) and result["closed"]
    assert date.fromisoformat(result["today"])


# ---------------------------------------------------------------- Settings and Delete my account (pass B16)

# Each target's input and the quantity formatting.field takes it in (the contract's figure table, line 2124).
TARGET_FIELDS = (("calorie_target_kcal", "kcal"), ("target_sessions_per_week", "count"),
                 ("target_cardio_minutes_per_week", "week_minutes"))
# Delete my account's lines, by the one table's words, and the table each counts, deleted rows included.
DELETE_LINES = (("Lift sessions", LiftSession), ("Weigh-ins", Bodyweight), ("Measurements", Measurement),
                ("Food entries", FoodEntry), ("Cardio sessions", CardioEntry), ("Saved foods", SavedFood),
                ("Routines", Routine), ("Programs", Program),  # routines.md R14: Routines after Saved foods
                ("Goals", Goal))  # routines-and-programs.md R12: Programs after Routines, as web.DELETE_COUNTS
# Then what the stores keep beside the entries, each only when it holds a row (rebirth.md, What a switched entry has).
KEPT_LINES = (("Activity, food and plan revisions", fitness_store.revisions),
              ("Goal and program changes", fitness_store.changes))


def test_settings_holds_the_user_rows_own_values_figure_by_figure(client, account):
    """The name, the email, the zone, the 2 ids and what the assistant may do are the user row's, on Settings. The amounts are
    on Goals: each input is its stored value through formatting.field, empty when none is set, and the add-back box is the
    row's."""
    page, goals = client.get("/settings").text, client.get("/goals").text
    with db.session_scope() as s:
        user = s.get(User, account)
        row = {c.key: getattr(user, c.key) for c in User.__table__.columns}
    [who] = signed_in.main(page).find_all("div", "who")
    assert [signed_in.text(p) for p in who.find_all("p")] == [row["name"] or "No name given", row["email"] or "No email given"]
    assert signed_in.facts(signed_in.panel(page, "Your account")) == {"Sign-in id": row["subject"], "Account id": str(row["id"])}
    zone = row["time_zone"]
    assert signed_in.rows(signed_in.panel(page, "Units and time"))["Time zone"] == zone.split("/")[-1].replace("_", " ")
    assert re.findall(r'<option value="([^"]*)" selected>', page) == [zone]
    for name, quantity in TARGET_FIELDS:
        [tag] = re.findall(rf'<input id="{name}" name="{name}"[^>]*>', goals)
        value = re.search(r' value="([^"]*)"', tag)
        want = None if row[name] is None else field(row[name], quantity)
        assert (value.group(1) if value else None) == want, (name, tag)
        assert f'name="{name}"' not in page  # one place to set it
    assert bool(re.search(r'name="add_back_exercise_kcal" checked', goals)) == bool(row["add_back_exercise_kcal"])
    assert re.findall(r'name="claude_can" value="([a-z_]+)" checked', page) == [row["claude_can"]]


def test_delete_my_account_holds_each_count_line_by_line(client, account, make_user):
    """Each line of Delete my account is its table's count of the person's rows, deleted ones included, through show
    as a count, in the one table's words and order. Another person's rows are not counted."""
    spare_id = make_user().id
    assert "error" not in services.log_bodyweight(spare_id, {"kg": "90"}, "claude")
    lines = re.findall(r'<li class="entry-line"><span>([^<]+)</span><strong>([^<]+)</strong></li>',
                       client.get("/settings/delete").text)
    want = []
    with db.session_scope() as s:
        for label, model in DELETE_LINES:
            n = s.scalar(select(func.count()).select_from(model).where(model.user_id == account))
            want.append((label, show(n, "count", page=True)))
        for label, kept in KEPT_LINES:
            if n := s.scalar(select(func.count()).select_from(kept).where(kept.c.user_id == account)):
                want.append((label, show(n, "count", page=True)))
    assert lines == want and any(n != "0" for _, n in lines)
