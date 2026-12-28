"""T3, the text part (stage 6, step 2): the words on every page a person reads, held to the page rules.

Every GET path in web.PAGES is rendered with fixture values for each parameter, signed in, and / signed
in and out, on three accounts: empty, four weeks (evals/four_weeks.py), and an edge case (a zero rate, over target, a day over
1,000 kcal, a cardio time goal, every measurement kind). The pages behind an address mark (?saved=,
?deleted=, ?notes=) are rendered too, since a bare GET never shows their text.

Each response is read with text_rules.html_text, and each piece checked with text_rules.check for its
surface: a "title" piece as a title, every other piece as a page. Text the person entered (names, notes,
descriptions, the sign-in id, the email, the zone name) is masked first: it is theirs, not the page's.

Two cases need care.
- The empty-figure rule includes a bare "0". A true count of zero is a real figure, so "0" passes only in
  a cell named in TRUE_ZEROS, and only as many times as the account's own data holds that zero.
- A zone name such as "America/New_York" on Settings is the person's own setting, not a code word: it is
  masked with the entered text.

Confirmations (the line after a write, class "ok") name their subject: a bare word such as "Deleted." fails.
Every number on a page has a comma from 1,000 and no trailing zero, so a figure that skipped the formatter fails.

Step 4 adds, on the same pages:
- Furniture, on every page now: the head's title is exactly the page's title from section L's table,
  "{Page} · Spotter", and the head carries the three favicon links.
- No visible text says Claude outside the landing's list of assistants (ul.assistants). A page that still
  says Claude carries one named skip in CLAUDE_SKIPS until its own pass rebuilds it.
- Structure (a Notes column, the Trends table's remark column, units in headers, estimate tags in their own
  slot, no column blank in every row): checked only on the routes in BUILT. Each step 4 pass adds its own
  route there when it rebuilds the page.
- The 404 and 500 pages (an unrouted path, a routed 404, a forced 500) and one render of the message
  template for each status section L lists, under the same text, furniture and Claude checks
  (ERROR_PAGES, render_error_page).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser

import pytest
from sqlalchemy import select

from app import db, formatting, rules, services, web
from app.models import User
from app.services import day_facts
from tests.live import Bodyweight, CardioEntry, FoodEntry, Goal, LiftSession, Measurement, Program, Routine, SavedFood, revision_of

from . import text_rules as tr
from .test_web import FIXED_NOW, client, only_user, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures


@dataclass(frozen=True)
class Skip:
    """A finding T3 lets through: on paths starting with `path`, of `rule`, matching `match`, and when `tag`
    is given, only in a piece inside that element."""
    path: str
    rule: str
    match: str
    why: str
    tag: str = ""


CONFIRMATION = "confirmation"  # this file's own rule: a confirmation names its subject

# What today's pages keep through step 2 (contract section C, "Step 2 does not reshape today's pages").
SKIPS = (
    # Not figures: the names in the one attribution line (rule 15), "2024 Adult Compendium" and "CC BY-NC-ND 4.0".
    Skip("", tr.THOUSANDS, "2024", "a year in the Compendium's name, web.ATTRIBUTION", tag="footer"),
    Skip("", tr.TRAILING_ZERO, "4.0", "the licence's version, web.ATTRIBUTION", tag="footer"),
    # The Not set up yet page names the setting the server's owner must fill in (web.problem), and
    # test_web.py holds that it does. Kept as it is in pass B2, for the lead to rule on. T3 renders it at
    # /sign-in, an address with no page of its own, so the skip excuses no other page.
    Skip("/sign-in", tr.CODE_WORD, "WORKOS_CLIENT_ID", "web.problem, the setting to fill in", tag="p"),
    Skip("/sign-in", tr.CODE_WORD, "WORKOS_API_KEY", "web.problem, the setting to fill in", tag="p"),
)
# Beyond the page surface's rules: every number on a page has a comma from 1,000 and no trailing zero
# (contract section C, "Every number, every quantity"). A raw figure from a service trips one of them.
NUMBER_RULES = ("thousands", "trailing_zero")
# Also kept through step 2, and not checked by this file's rules at all: units in headers, the estimate
# tag beside the day's total ("of which", day.html:78), remarks inside value cells ("(food minus cardio)",
# day.html:84) and the Notes columns. The Goals form's errors are its own words since pass B14, and its error
# renders are checked in tests/test_page_rules.py.

def counted(trends: dict) -> bool:
    """Whether anybody spoke for the last 7 days of training: with nobody, no page shows their count."""
    return "sessions.this_week" not in trends.get("not_known", ())


def glance_zeros(user_id: int, address: str, tag: str) -> int:
    """The 0s of training and weigh-ins get_trends and get_days hold for today, counted where they show as "0", not where they
    equal it: the week's lift sessions (tag p), each week's lift sessions and cardio and the weigh-ins (td), and each of the
    last 7 days logged at 0 kcal (text). A week nobody spoke for shows no figure, so it holds no zero (figures-phase-1.md,
    1e). None for a day before today. What a page shows of them, and where: zeros_held."""
    trends, grid = services.get_trends(user_id), services.get_days(user_id)
    if route_of(address) != "/progress" and address.split("?")[0].split("/")[2:3] != [trends["today"]]:
        return 0
    zero = lambda value, quantity: formatting.show(value, quantity, unit=False) == "0"  # noqa: E731
    if tag == "p":
        return int(counted(trends) and zero(trends["sessions"]["this_week"], "count"))
    if tag == "text":
        calories = trends["calories"]
        if not calories or calories["avg_7d"] is None:
            return 0
        return sum(d["kcal"] is not None and zero(d["kcal"], "kcal") for d in grid["days"][-7:])
    known = services.trends.training_weeks(user_id, date.fromisoformat(trends["today"]))["weeks"]
    weeks = sum((lifts and zero(w["lift_sessions"], "count")) + (cardio and zero(w["cardio_minutes"], "week_minutes"))
                for w, (lifts, cardio) in zip(grid["weeks"], known, strict=True))
    weight = trends["bodyweight"]
    return weeks + int(bool(weight) and zero(weight["weigh_ins_28d"], "count"))


def zeros_held(user_id: int, address: str) -> Counter:
    """The true zeros Progress and today's page show, each by its place, (panel, row, words), counted from the reads and never
    from the page. Progress: training, weigh-ins, cardio and food, each 0 in its own row, and the 4 weeks one by one by their
    last day. A week or a count nobody spoke for shows no figure, so it holds no zero (figures-phase-1.md, 1e). Today: the
    food's calories alone, since the count of training stands on Progress. Any other day holds what its own food does."""
    route, held = route_of(address), Counter()
    zero = lambda value, quantity: value is not None and formatting.show(value, quantity, unit=False) == "0"  # noqa: E731

    def hold(panel: str, row: str, words: str, value, quantity: str, known: bool = True) -> None:
        held[(panel, row, words)] += int(known and zero(value, quantity))

    if route == "/day/{date}":
        [day] = services.get_log(user_id, address.split("?")[0].split("/")[2])["days"]
        meals = (day.get("food") or {}).get("meals") or {}
        for name, foods in meals.items():
            if foods:
                hold("Eaten", name.capitalize(), "0 kcal", sum(f["kcal"] for f in foods), "kcal")
            for food in foods:
                hold("Eaten", name.capitalize(), "0 kcal", food["kcal"], "kcal")
        if any(meals.values()):
            hold("Eaten", "", "0 kcal", day["food"]["total_kcal"], "kcal")
        return +held
    if route != "/progress":
        return held
    trends, grid = services.get_trends(user_id), services.get_days(user_id)
    weight, food, lifts, cardio = (trends[name] for name in ("bodyweight", "calories", "sessions", "cardio"))
    said = lambda name: name not in trends.get("not_known", ())  # noqa: E731
    if weight:
        hold("Body weight", "Weigh-ins", "0", weight["weigh_ins_28d"], "count")
    if food:
        hold("Eaten a day", "", "0 kcal", food["avg_7d"], "kcal")
        hold("Eaten a day", "Last 4 weeks", "0 kcal", food["avg_28d"], "kcal")
        hold("Eaten a day", "Last 4 weeks", "0 days", food["days_logged_7d"], "count")
        hold("Eaten a day", "Last 4 weeks", "0%", food["estimated_share_pct_28d"], "percent")
        for day in grid["days"][-7:]:
            hold("Eaten a day", formatting.day(day["date"], trends["today"]), "0 kcal", day["kcal"], "kcal")
    if any(day["lift_sessions"] or day["cardio_entries"] or day.get("climbs") or day.get("no_details")
           for day in grid["days"][-28:]):
        month = "Last 28 days"
        hold(month, "", "0 lift sessions", grid["lift_sessions_28d"], "count")
        hold(month, "Lift sessions a week", "0", lifts["per_week_4w"], "count_avg", said("sessions.per_week_4w"))
        hold(month, "Lift sessions a week", "0 lift sessions", lifts["this_week"], "count", counted(trends))
        hold(month, "Cardio, last 7 days", "0 min", cardio["minutes_this_week"], "week_minutes", said("cardio.minutes_this_week"))
        known = services.trends.training_weeks(user_id, date.fromisoformat(trends["today"]))["weeks"]
        for week, (lifted, moved) in zip(grid["weeks"], known, strict=True):
            to = formatting.day(week["to"], trends["today"])
            hold(month, to, "0 lift sessions", week["lift_sessions"], "count", lifted)
            hold(month, to, "0 min cardio", week["cardio_minutes"], "week_minutes", moved)
    activities = services.get_cardio(user_id)["activities"]
    if activities:
        hold("Cardio, last 28 days", "", "0 min a week", cardio["minutes_per_week_4w"], "week_minutes",
             said("cardio.minutes_per_week_4w"))
    for one in activities:
        hold("Cardio, last 28 days", one["exercise"], "0 min", one["minutes_28d"], "week_minutes")
        hold("Cardio, last 28 days", one["exercise"], "0 sessions", one["sessions_28d"], "count")
    return +held


def zeros_drawn(markup: str) -> Counter:
    """Every 0 that stands as a figure on a page of panels, with or without its unit, by its place: (panel, row, words). A
    figure is a panel's large one, the note beside its name, a row's, a fact's, one of a list's line, and a drawn day's name
    for a reader who cannot see its bar. The row is the innermost: a week or a day of a list is one of its own."""
    out: Counter = Counter()
    words = lambda node: tr.squash(node.text().replace("\u00a0", " "))  # noqa: E731
    for panel in [n for n in parse(markup).find_all("section") if "panel" in n.classes]:
        named = [words(h) for h in panel.find_all("h2")][:1] or [panel.attrs.get("aria-label", "")]
        title = "Eaten" if named[0].startswith("Eaten today") else named[0]
        for node in panel.iter():
            inside = [a for a in node.ancestors() if a.tag == "details"]
            top = inside[0].find_all("summary")[0] if inside else None
            row = words((top.elements() or [top])[0]) if top else ""
            if node.tag == "a" and node.attrs.get("aria-label") and "data-kcal" in node.attrs:
                row, _, text = node.attrs["aria-label"].replace("\u00a0", " ").partition(": ")
            elif node.is_("p", "big") or node.is_("p", None) and not node.elements() or node.tag == "dd" \
                    or node.tag == "b" and node.parent.tag == "summary" or node.is_("span", "note") or node.tag == "td":
                text = words(node)
            elif node.tag == "span" and node.parent.tag == "li" and node is not node.parent.elements()[0]:
                text = words(node)
                row = row if node.parent.find_all("span", "entry-name") else words(node.parent.elements()[0])
            else:
                continue
            for part in text.split(", "):
                if re.fullmatch(r"0(?:%| .+)?", part):
                    out[(title, row, part)] += 1
    return out


def zero_findings(address: str, markup: str, user_id: int) -> list[str]:
    """Each place of the page that shows more zeros than the reads hold there: an invented figure, or one moved from the
    place it is true of."""
    held = zeros_held(user_id, address)
    return [f"{address}: {seen} zeros at {place}, but the data holds {held[place]} true zeros"
            for place, seen in zeros_drawn(markup).items() if seen > held[place]]


def foods_zeros(user_id: int, address: str, tag: str, column: str | None = None) -> int:
    """The true zeros Foods' Saved foods table shows, read from list_saved_foods: a live food's kcal (kcal_per_serving)
    and its Times logged (times_logged), each a td, counted where they show as "0". Grams are 1 or more, never 0.
    column: the one column's, "kcal" or "Times logged"; None, both."""
    if tag != "td":
        return 0
    zero = lambda value, quantity: formatting.show(value, quantity, unit=False) == "0"  # noqa: E731
    live = [f for f in services.list_saved_foods(user_id)["foods"] if f.get("deleted_at") is None]
    held = {"kcal": sum(zero(f["kcal_per_serving"], "kcal_per_serving") for f in live),
            "Times logged": sum(zero(f["times_logged"], "count") for f in live),
            # macros-and-asking.md: a macro a serving of 0 g is a true zero; one not logged is a blank cell, never 0.
            **{label: sum(f[field] is not None and zero(f[field], "grams") for f in live)
               for field, label in MACRO_ZERO_COLUMNS.items()}}
    return sum(held.values()) if column is None else held[column]


# Where a bare "0" is a true count the page reads from the data, and how many the account holds there: by
# route, the piece's tag and, on a route with places (ZERO_PLACES), the place it sits in, a function of the
# account and the address.
TRUE_ZEROS = {
    # Foods' Saved foods table, held cell by cell since pass B15: a zero only in a cell of its own column (kcal, Times
    # logged), counted from list_saved_foods column by column.
    ("/foods", "td", "saved-foods", "kcal"): lambda user_id, address: foods_zeros(user_id, address, "td", "kcal"),
    ("/foods", "td", "saved-foods", "Times logged"): lambda user_id, address: foods_zeros(user_id, address, "td",
                                                                                         "Times logged"),
    **{("/foods", "td", "saved-foods", label): (lambda user_id, address, label=label: foods_zeros(user_id, address,
                                                                                                 "td", label))
       for label in ("Protein (g)", "Carbs (g)", "Fat (g)")},
}


def _block(markup: str, opening: str, tag: str) -> tuple[int, int] | None:
    """The start and end offsets of the element the opening text starts, by counting its tag from there. None when
    the markup holds no such opening, or the element never closes."""
    start = markup.find(opening)
    if start < 0:
        return None
    depth = 0
    for m in re.finditer(rf"<{tag}\b|</{tag}\s*>", markup[start:]):
        depth += -1 if m.group(0).startswith("</") else 1
        if depth == 0:
            return start, start + m.end()
    return None


class _Rows(HTMLParser):
    """Each table row of a piece of markup, as its td cells: [line, attributes, text pieces] of each."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[list]] = []
        self.cell: list | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag == "td" and self.rows:
            self.cell = [self.getpos()[0], {k: (v or "") for k, v in attrs}, []]
            self.rows[-1].append(self.cell)

    def handle_endtag(self, tag):
        if tag in ("td", "tr"):
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell[2].append(data)


def _zero_cells(markup: str, opening: str, named) -> dict[int, list[str]] | None:
    """The cells of the card the opening text starts that hold a bare 0 where a true zero may sit, by line: on each
    line, the name of each such cell, in order. named(row) gives (cell, name) for each cell of a row that may hold
    one. None when the page has no such card, or it never closes."""
    span = _block(markup, opening, "section")
    if span is None:
        return None
    rows = _Rows()
    rows.feed(markup[span[0]:span[1]])
    rows.close()
    first = markup.count("\n", 0, span[0])
    out: dict[int, list[str]] = {}
    for row in rows.rows:
        for (line, _, text), name in named(row):
            if tr.squash("".join(text)) == "0":
                out.setdefault(first + line, []).append(name)
    return out


# The Saved foods columns whose cells may hold a true zero, by their headers.
FOODS_ZERO_COLUMNS = ("kcal", "Times logged")
# The macro columns a true 0 g a serving may sit in (macros-and-asking.md): (the food's field, the column's label).
MACRO_ZERO_COLUMNS = {"protein_g_per_serving": "Protein (g)", "carbs_g_per_serving": "Carbs (g)",
                      "fat_g_per_serving": "Fat (g)"}
SAVED_FOODS_CARD = '<section class="card saved-foods"'


def foods_cells(markup: str) -> dict[int, list[str]] | None:
    """Foods' Saved foods card's places for a true zero: a cell whose data-label is kcal or Times logged (the row
    table's own name for its column, shown above it when the table stacks) and which sits under that same header by
    its place in the row, where it holds a bare 0. A cell whose label and place disagree holds none. Its Food,
    Serving and Grams cells, its actions and its closing line hold none."""
    span = _block(markup, SAVED_FOODS_CARD, "section")
    card = markup[span[0]:span[1]] if span else ""
    headers = [tr.squash(re.sub(r"<[^>]+>", "", h)) for h in re.findall(r"<th\b[^>]*>(.*?)</th>", card, re.S)]

    def named(row):
        yield from ((cell, cell[1]["data-label"]) for n, cell in enumerate(row)
                    if cell[1].get("data-label") in (*FOODS_ZERO_COLUMNS, *MACRO_ZERO_COLUMNS.values())
                    and n < len(headers)
                    and headers[n] == cell[1]["data-label"])
    return _zero_cells(markup, SAVED_FOODS_CARD, named)


# Where a route's bare 0 may sit as a true zero, by place, each place with its own allowance: Foods' in its Saved foods card,
# cell by cell by column (foods_cells). Today and Progress say each 0 with its name or its unit, so a bare 0 there has no
# place and is an empty figure: their true zeros are held by zeros_held and zeros_drawn. A zero lost in one place, row or
# column never pays for a stray one in another.
ZERO_PLACES = {"/day/{date}": {}, "/progress": {}, "/foods": {"saved-foods": foods_cells}}


def _holds_line(span, line: int) -> bool:
    """Whether a place holds the line: a span (first, last) by its lines; cells ({line: names}) by a cell left on
    that line."""
    if span is None:
        return False
    if isinstance(span, dict):
        return bool(span.get(line))
    return span[0] <= line <= span[1]


def zero_place(route: str, line: int, places: dict) -> str | None:
    """The place a bare 0 on this line counts in: "" for a route with no places (anywhere on its page), else the
    name of the place that holds the line, else None (it counts nowhere). places: {route: {name: span or cells}}."""
    if route not in places:
        return ""
    return next((name for name, span in places[route].items() if _holds_line(span, line)), None)


def placed(route: str, line: int, places: dict) -> bool:
    """Whether a bare 0 on this line may count against an allowance of its route: anywhere, for a route with no
    place, else only inside one of its places' spans."""
    return zero_place(route, line, places) is not None


# ---------------------------------------------------------------- the three accounts

def _ok(result):
    assert "error" not in result and "errors" not in result, result
    return result


def empty_account(user_id: int) -> None:
    """A new account: no entries, no time zone."""
    with db.session_scope() as s:
        s.get(User, user_id).time_zone = None


def rest_days(user_id: int) -> None:
    """Each of the last 28 days said to be a rest day: the four weeks are spoken for, and each is a true 0."""
    today = today_of(only_user())
    for n in range(28):
        _ok(day_facts.log_day(user_id, {"state": "rest", "date": (today - timedelta(days=n)).isoformat()}, "claude"))


def rested_since_a_walk(user_id: int) -> None:
    """A walk 27 days ago, and each day since said to be a rest day: training was logged, each of the four weeks is spoken
    for, and all but that walk is a true 0."""
    today = today_of(only_user())
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    _ok(services.log_cardio(user_id, {"exercise": "Outdoor Walk", "minutes": 30, "date": ago(27)}, "claude"))
    for n in range(27):
        _ok(day_facts.log_day(user_id, {"state": "rest", "date": ago(n)}, "claude"))


def with_one_more(markup: str, panel: str, more: str) -> str:
    """The page with this markup put in right under a panel's name."""
    heads = re.findall(rf'<h2\b[^>]*>{panel}</h2>[^\n]*', markup)
    assert len(heads) == 1, (panel, heads)
    return markup.replace(heads[0], heads[0] + more)


def once(markup: str, old: str, new: str) -> str:
    assert markup.count(old) == 1 and old != new, old
    return markup.replace(old, new)


def four_week_account(user_id: int) -> None:
    from evals.four_weeks import four_weeks
    _ok(services.update_settings(user_id, {"time_zone": "Asia/Kolkata"}, "web"))
    _ok(four_weeks(user_id))


def edge_account(user_id: int) -> None:
    """A zero rate, over target, a day over 1,000 kcal, every measurement kind, every kind of goal (a
    cardio time among them), a closed goal, a cardio session over an hour and one with no estimate, a
    lift with no estimated max, a saved food never logged, and a zone name with an underscore."""
    _ok(services.update_settings(user_id, {"time_zone": "America/New_York", "calorie_target_kcal": 2000,
                                           "target_sessions_per_week": 0,
                                           "target_cardio_minutes_per_week": 150,
                                           "add_back_exercise_kcal": True}, "web"))
    with db.session_scope() as s:
        today = web.users.today_for(s.get(User, user_id))
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    # Cardio before any weigh-in: no calorie estimate.
    _ok(services.log_cardio(user_id, {"exercise": "Outdoor Walk", "minutes": 40, "date": ago(26)}, "claude"))
    for n in (21, 14, 10, 7, 3, 0):  # the same weight throughout: a rate of zero
        _ok(services.log_bodyweight(user_id, {"kg": 80, "date": ago(n)}, "claude"))
    for n, kg in ((12, 95), (5, 100), (0, 102.5)):
        _ok(services.log_lifts(user_id, {"date": ago(n), "notes": "Felt good",
                                         "sets": [{"exercise": "Back Squat", "weight_kg": kg, "reps": 5}] * 3},
                               "claude"))
    _ok(services.log_lifts(user_id, {"date": ago(2), "sets": [{"exercise": "Bench Press", "weight_kg": 40,
                                                              "reps": 15}]}, "claude"))
    for n, minutes in ((20, 31.5), (9, 30.25), (1, 29.4)):
        _ok(services.log_cardio(user_id, {"exercise": "Outdoor Run", "minutes": minutes, "distance_km": 5,
                                          "date": ago(n)}, "claude"))
    _ok(services.log_cardio(user_id, {"exercise": "Treadmill Run", "minutes": 75, "distance_km": 12.5,
                                      "machine_kcal": 1100, "notes": "Long one"}, "claude"))
    kinds = {"waist": 84.5, "hips": 98, "chest": 101.2, "arm": 35, "thigh": 56.75, "steps": 12345,
             "sleep_hours": 7.25, "resting_hr": 58, "water_ml": 2500}
    assert set(kinds) == set(web.MEASUREMENT_KINDS)
    for kind, value in kinds.items():
        _ok(services.log_measurement(user_id, {"kind": kind, "value": value}, "claude"))
        _ok(services.log_measurement(user_id, {"kind": kind, "value": value, "date": ago(15)}, "claude"))
    paneer = _ok(services.save_food(user_id, {"name": "Paneer tikka", "serving_label": "1 plate",
                                              "kcal_per_serving": 450, "grams_per_serving": 1250}, "web"))
    _ok(services.save_food(user_id, {"name": "Black coffee", "serving_label": "1 cup", "kcal_per_serving": 0},
                           "web"))
    _ok(services.log_food(user_id, {"entries": [
        {"description": "Biryani", "kcal": 1250, "meal": "lunch"},
        {"saved_food_id": paneer["id"], "servings": 1.5, "meal": "dinner"},
        {"description": "Lassi", "kcal": 300, "estimated": True, "portion": "1", "meal": "snack"}]}, "claude"))
    _ok(services.log_food(user_id, {"date": ago(1), "entries": [  # a day that is over, for the averages of food
        {"description": "Thali", "kcal": 1150, "meal": "lunch"}]}, "claude"))
    goals = (
        {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 27,
         "target_date": ago(-60)},
        {"kind": "bodyweight", "target_value": 75, "target_date": ago(-90)},
        {"kind": "lift", "exercise": "Back Squat", "target_value": 120, "target_date": ago(-70)},
        {"kind": "measurement", "measurement_kind": "waist", "target_value": 80, "target_date": ago(-80)},
        {"kind": "measurement", "measurement_kind": "resting_hr", "target_value": 52, "target_date": ago(-80)},
    )
    for goal in goals:
        _ok(services.set_goal(user_id, goal, "web"))
    closed = _ok(services.set_goal(user_id, {"kind": "measurement", "measurement_kind": "arm", "target_value": 38,
                                             "target_date": ago(-30)}, "web"))
    _ok(services.set_goal(user_id, {"goal_id": closed["id"], "status": "hit"}, "web"))


def far_days(user_id: int) -> None:
    """A day after today that holds an entry, and a day in another year. Logged on Pacific/Kiritimati
    (UTC+14), then the zone moves to Pacific/Pago_Pago (UTC-11): Kiritimati's today is always at least a day
    after Pago Pago's. The day page of a later day is a past day, titled by its date."""
    _ok(services.update_settings(user_id, {"time_zone": "Pacific/Kiritimati"}, "web"))
    _ok(services.log_measurement(user_id, {"kind": "steps", "value": 4321}, "claude"))
    _ok(services.update_settings(user_id, {"time_zone": "Pacific/Pago_Pago"}, "web"))
    with db.session_scope() as s:
        today = web.users.today_for(s.get(User, user_id))
    _ok(services.log_measurement(user_id, {"kind": "steps", "value": 1234,
                                           "date": (today - timedelta(days=366)).isoformat()}, "claude"))


def edge_and_far_days(user_id: int) -> None:
    """The edge account, then far_days: its zone ends on Pacific/Pago_Pago, a zone name with an underscore."""
    edge_account(user_id)
    far_days(user_id)


# The worst case for the food pages (contract macros-and-asking.md, P4): every macro at its cap and at 0, a macro not
# logged, a portion and a name at their longest with no space to break at, a saved meal of 30 foods, and the three
# daily goals at their edges, one of them far over. Each limit is the service's own (rules.NUMBERS, TEXT_LIMITS).
LONGEST = {k: "W" * n for k, n in rules.TEXT_LIMITS.items()}


def macros_account(user_id: int) -> None:
    """The food pages' worst case: the three goals at 2,500, 1 and 1,111 g; a saved food at every cap, one at 0 g, a
    meal of 30 foods with the longest names; and today a capped estimate with the longest portion, the meal, a 0 g
    entry and one with no macro."""
    top = {m: rules.NUMBERS[m][1] for m in rules.MACROS}  # 1,250, 1,250 and 555 g
    _ok(services.update_settings(user_id, {"time_zone": "Asia/Kolkata", "calorie_target_kcal": 800,
                                           "protein_target_g": 2500, "carbs_target_g": 1, "fat_target_g": 1111}, "web"))
    _ok(services.save_food(user_id, {"name": LONGEST["name"], "serving_label": LONGEST["serving_label"],
                                     "kcal_per_serving": 5000, "grams_per_serving": 5000,
                                     **{f"{m}_per_serving": v for m, v in top.items()}}, "web"))
    _ok(services.save_food(user_id, {"name": "Black coffee", "serving_label": "1 cup", "kcal_per_serving": 2,
                                     **{f"{m}_per_serving": 0 for m in rules.MACROS}}, "web"))
    items = [{"description": LONGEST["description"][:-2] + f"{n:02d}", "kcal": 166, "protein_g": 41.6,
              "carbs_g": 41.6, "fat_g": 18.5} for n in range(rules.MEAL_ITEMS[1])]
    meal = _ok(services.save_food(user_id, {"name": "Usual thali", "items": items}, "claude"))
    _ok(services.log_food(user_id, {"entries": [
        {"description": LONGEST["description"], "kcal": 5000, "estimated": True, "portion": LONGEST["portion"],
         **top, "meal": "lunch"},
        {"saved_food_id": meal["id"], "servings": 1, "meal": "dinner"},
        {"description": "Water", "kcal": 0, **dict.fromkeys(rules.MACROS, 0), "macros_estimated": False,
         "meal": "snack"},
        {"description": "Tea", "kcal": 40, "meal": "breakfast"}]}, "claude"))


# The sweeps' accounts. tests/test_consistency.py takes edge_account alone.
ACCOUNTS = {"empty": empty_account, "four weeks": four_week_account, "edge": edge_and_far_days,
            "macros": macros_account}


# ---------------------------------------------------------------- the addresses

def _ids(model, user_id: int) -> list[int]:
    with db.session_scope() as s:
        return list(s.scalars(select(model.id).where(model.user_id == user_id, model.deleted_at.is_(None))
                              .order_by(model.id)))


ENTRY_MODELS = (("bodyweight", Bodyweight), ("measurement", Measurement), ("lift_session", LiftSession),
                ("food_entry", FoodEntry), ("cardio_entry", CardioEntry))


ENTRY_ADDRESS = re.compile(r"/(?:entries/(\w+)|(foods|goals|routines/program|routines))/(\d+)/")
KIND_AT = {"foods": "saved_food", "goals": "goal", "routines": "routine", "routines/program": "program"}


def as_drawn(address: str) -> dict[str, str]:
    """What each form a page draws for one entry sends beside its fields: the entry's revision as it stands. {} at any
    other address, and for an entry that is not there."""
    found = ENTRY_ADDRESS.match(address)
    revision = revision_of(found[1] or KIND_AT[found[2]], int(found[3])) if found else None
    return {} if revision is None else {"revision": str(revision)}


def entry_dates(user_id: int) -> list[str]:
    """Every day that holds a live entry."""
    with db.session_scope() as s:
        return sorted({d.isoformat() for _, model in ENTRY_MODELS
                       for d in s.scalars(select(model.date).where(model.user_id == user_id,
                                                                    model.deleted_at.is_(None)))})


def get_paths(user_id: int) -> dict[str, list[str]]:
    """Every GET path in web.PAGES, with the addresses that fill in its parameters."""
    today = today_of(only_user())
    dates = sorted({today.isoformat(), (today - timedelta(days=1)).isoformat(),
                    (today - timedelta(days=40)).isoformat(), *entry_dates(user_id)})
    entries = []
    for kind, model in ENTRY_MODELS:
        entries += [f"/entries/{kind}/{i}/edit" for i in _ids(model, user_id)]
    lifts = {row["exercise"] for row in services.get_progress(user_id)["lifts"]} | {"Back Squat"}
    foods = _ids(SavedFood, user_id)
    meals = {f["id"] for f in services.list_saved_foods(user_id)["foods"] if f.get("items")}
    # The undo line for every kind, for one of its entries (or any id: the line names the kind, not the entry).
    undo = [f"/day/{today.isoformat()}?deleted={kind}:{next(iter(_ids(model, user_id)), 1)}"
            for kind, model in ENTRY_MODELS]
    # Each strip the day page has words for after a write (section L, the strips table), and the two marks
    # that only make it calm. One on a past day too.
    marks = ["saved=confirmed", "saved=unchanged", "saved=time_zone",
             *(f"{mark}={kind}" for mark in ("saved", "restored") for kind, _ in ENTRY_MODELS)]
    strips = [f"/day/{today.isoformat()}?{mark}" for mark in marks] + \
        [f"/day/{(today - timedelta(days=1)).isoformat()}?saved=bodyweight"]
    # The Today card's Add food lands with ?add=food, which sends the Food fold-out open.
    strips += [f"/day/{today.isoformat()}?add=food", f"/day/{(today - timedelta(days=1)).isoformat()}?add=food"]
    # The side cards' fold-outs open by their own marks, each alone and all three at once.
    strips += [f"/day/{today.isoformat()}?add={mark}" for mark in ("cardio", "weigh-in", "measurement")]
    strips += [f"/day/{(today - timedelta(days=1)).isoformat()}?add=cardio&add=weigh-in&add=measurement"]
    # Goals: each kind's Set a goal form by its segment's address, then each saved line and every goal note.
    goal_marks = [f"/goals?saved={s}" for s in web.GOAL_SAVED] + \
        ["/goals?saved=goal&notes=" + ",".join(code for code, _, _ in web.GOAL_NOTES)]
    return {
        # Settings: each card's saved line, and the mark that only makes it calm.
        "/settings": ["/settings", "/settings?saved=time_zone", "/settings?saved=claude_can",
                      "/settings?saved=targets", "/settings?saved=unchanged"],
        "/today": ["/today"],
        "/day/{date}": [f"/day/{d}" for d in dates] + undo + strips,
        # Foods: each strip it has words for, the mark that only makes it calm, and the old mark it no longer reads.
        "/foods": ["/foods", "/foods?saved=saved_food", "/foods?restored=saved_food", "/foods?saved=unchanged",
                   "/foods?saved=1"] + [f"/foods?deleted=saved_food:{i}" for i in foods[:1]],
        # A saved meal has no edit page (macros-and-asking.md): it is changed through the assistant, and Foods links
        # to none. tests/test_web.py holds the message its address answers with.
        "/foods/{food_id}/edit": [f"/foods/{i}/edit" for i in foods if i not in meals],
        # Routines (contract routines.md): each strip it has words for, and a mark it does not read.
        "/routines": ["/routines", "/routines?restored=routine", "/routines?restored=1"] +
                     [f"/routines?deleted=routine:{i}" for i in _ids(Routine, user_id)[:1]],
        "/entries/{kind}/{entry_id}/edit": entries,
        # 2026-12-15, the owner's yes (delete by link): the delete page for each entry kind's entries, two saved
        # foods, a routine and the program.
        "/entries/{kind}/{entry_id}/delete": [a.removesuffix("/edit") + "/delete" for a in entries] +
                                             [f"/entries/saved_food/{i}/delete" for i in foods[:2]] +
                                             [f"/entries/routine/{i}/delete" for i in _ids(Routine, user_id)[:1]] +
                                             [f"/entries/program/{i}/delete" for i in _ids(Program, user_id)[:1]],
        "/progress": ["/progress"],
        "/progress/{lift}": [f"/progress/{web.links.slug(name)}" for name in sorted(lifts)],
        "/goals": ["/goals"] + [f"/goals?kind={kind}" for kind, _ in web.GOAL_KINDS] + goal_marks,
        "/settings/delete": ["/settings/delete"],
        "/settings/stop-health": ["/settings/stop-health"],  # consent-and-policy.md, K4
    }


def test_every_get_page_has_fixture_addresses(client):
    """A GET page added to web.PAGES fails here until this file renders it."""
    sign_in(client)
    listed = {path for path, _, methods in web.PAGES if "GET" in methods}
    assert set(get_paths(only_user().id)) == listed


# ---------------------------------------------------------------- reading a page

def entered_text(user_id: int) -> list[str]:
    """Everything on a page that the person (or Claude for them) typed, or that names them."""
    with db.session_scope() as s:
        user = s.get(User, user_id)
        out = [user.name, user.email, user.subject, user.time_zone]
        out += list(s.scalars(select(FoodEntry.description).where(FoodEntry.user_id == user_id)))
        out += list(s.scalars(select(LiftSession.notes).where(LiftSession.user_id == user_id)))
        out += list(s.scalars(select(CardioEntry.notes).where(CardioEntry.user_id == user_id)))
        out += list(s.scalars(select(SavedFood.name).where(SavedFood.user_id == user_id)))
        out += list(s.scalars(select(SavedFood.serving_label).where(SavedFood.user_id == user_id)))
        out += list(s.scalars(select(Routine.name).where(Routine.user_id == user_id)))  # routines.md: their words
        out += list(s.scalars(select(Goal.text).where(Goal.user_id == user_id)))
    return [v for v in out if v]


_OK = re.compile(r'<(?:p|div) class="ok(?: [^"]*)?">\s*([^<]*)')


def confirmations(markup: str) -> list[str]:
    """The text of each confirmation line (class "ok"), up to its first tag."""
    return [tr.squash(m.group(1)) for m in _OK.finditer(markup)]


def skipped(path: str, rule: str, match: str, tag: str = "") -> bool:
    bare = path.split("?")[0]
    return any(rule == s.rule and match == s.match and (not s.tag or s.tag == tag)
               and (bare == s.path if s.path == "/" else bare.startswith(s.path)) for s in SKIPS)


def page_findings(path: str, markup: str, entered: list[str], user_id: int | None,
                  route: str | None = None) -> list[str]:
    """Every finding on one rendered page, after the skips and the true zeros. route: the page's route when
    the address is not its own, as for a form sent back with its error."""
    out = []
    zeros: dict[tuple, int] = {}
    places = {r: {name: where(markup) for name, where in spots.items()} for r, spots in ZERO_PLACES.items()}
    for piece in tr.html_text(markup):
        text = tr.mask_entered(piece.text, entered)
        surface = tr.TITLE if piece.kind == "title" else tr.PAGE
        for f in tr.check(text, surface, rules=tr.RULES[surface] + NUMBER_RULES):
            if skipped(path, f.rule, f.match, piece.tag):
                continue
            if f.rule == tr.EMPTY_FIGURE and f.match == "0":
                at = route or route_of(path)
                place = zero_place(at, piece.line, places)
                key = (at, piece.tag) + ((place,) if place else ())
                cells = places[at][place] if place else None
                if isinstance(cells, dict):  # held cell by cell: the zero takes its line's next cell, and its name
                    key += (cells[piece.line][0],)
                if place is not None and key in TRUE_ZEROS:
                    if isinstance(cells, dict):
                        cells[piece.line].pop(0)  # one zero a cell: another on this line counts nowhere
                    zeros[key] = zeros.get(key, 0) + 1
                    continue
            out.append(f"{path} line {piece.line} <{piece.tag}>: {f}")
    for key, seen in zeros.items():
        held = TRUE_ZEROS[key](user_id, path) if user_id is not None else 0
        if seen > held:
            where = f" in its {', '.join(key[2:])}" if len(key) > 2 else ""
            out.append(f"{path}: {seen} bare 0 in <{key[1]}>{where}, but the data holds {held} true zeros")
    for line in confirmations(markup):
        if len(re.findall(r"[A-Za-z]+", line)) < 2 and not skipped(path, CONFIRMATION, line):
            out.append(f"{path}: the confirmation {line!r} does not name its subject")
    return out


# ---------------------------------------------------------------- step 4: which pages are rebuilt

# The routes whose page a step 4 pass has rebuilt: "/" or a GET path template from web.PAGES, such as
# "/day/{date}". The structure checks below and the page rules in tests/test_page_rules.py run on these
# routes only. A pass adds its own route here when its page lands.
BUILT: frozenset[str] = frozenset({"/", "/day/{date}", "/entries/{kind}/{entry_id}/edit", "/progress",
                                   "/progress/{lift}", "/goals", "/foods", "/foods/{food_id}/edit", "/settings",
                                   "/settings/delete", "/hi", "/routines",
                                   "/settings/stop-health",  # consent-and-policy.md, K4
                                   "/entries/{kind}/{entry_id}/delete"})  # 2026-12-15, delete by link

ROUTES = ("/", *(path for path, _, methods in web.PAGES if "GET" in methods))


def route_of(address: str) -> str:
    """The route an address renders: "/day/2026-11-09?saved=x" gives "/day/{date}". An address no GET
    route matches comes back bare."""
    bare = address.split("?")[0].split("#")[0]
    for route in ROUTES:
        if re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", route), bare):
            return route
    return bare


# ---------------------------------------------------------------- a small tree of the page

@dataclass(eq=False)
class Node:
    """One element of a rendered page: its tag, attributes, parent and children (elements and text)."""
    tag: str
    attrs: dict
    parent: Node | None = None
    children: list = field(default_factory=list)

    @property
    def classes(self) -> list[str]:
        return (self.attrs.get("class") or "").split()

    def is_(self, tag: str = "", cls: str = "") -> bool:
        return (not tag or self.tag == tag) and (not cls or cls in self.classes)

    def iter(self):
        """Every element under this one, in document order."""
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.iter()

    def find_all(self, tag: str = "", cls: str = "") -> list[Node]:
        return [n for n in self.iter() if n.is_(tag, cls)]

    def elements(self) -> list[Node]:
        return [c for c in self.children if isinstance(c, Node)]

    def ancestors(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def inside(self, tag: str = "", cls: str = "") -> bool:
        return any(a.is_(tag, cls) for a in self.ancestors())

    def text(self) -> str:
        parts = []

        def walk(node):
            for child in node.children:
                if isinstance(child, str):
                    parts.append(child)
                else:
                    walk(child)
        walk(self)
        return tr.squash("".join(parts))


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document", {})
        self.open = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.open)
        self.open.children.append(node)
        if tag not in tr.VOID:
            self.open = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in tr.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        node = self.open
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:  # close it and every element left open inside it
            self.open = node.parent

    def handle_data(self, data):
        self.open.children.append(data)


def parse(markup: str) -> Node:
    tree = _Tree()
    tree.feed(markup)
    tree.close()
    return tree.root


from . import signed_in  # noqa: E402 - it reads Node and parse, above


def head_of(dom: Node) -> Node | None:
    return next(iter(dom.find_all("head")), None)


# ---------------------------------------------------------------- furniture: the title and the favicon

# Section L, Favicon and titles: the three links every page head carries, attribute for attribute.
FAVICON_LINKS = ({"rel": "icon", "href": "/static/favicon.svg", "type": "image/svg+xml"},
                 {"rel": "icon", "href": "/static/favicon.ico", "sizes": "32x32"},
                 {"rel": "apple-touch-icon", "href": "/static/apple-touch-icon.png"})
SEPARATOR = " · Spotter"
TITLE_SHAPE = re.compile(r"\S(?:.*\S)?" + re.escape(SEPARATOR))
LANDING = "A fitness log you keep by talking to your assistant"
# Section L's titles table, for the pages named by a fixed word.
NAMED = {"/": LANDING, "/progress": "Progress", "/goals": "Goals", "/foods": "Foods", "/settings": "Settings",
         "/settings/delete": "Delete my account", "/hi": "Hi there", "/routines": "Routines",
         "/settings/stop-health": "Stop keeping my health data"}  # consent-and-policy.md, K4
# The public pages, since 2026-12-27: each title is whole as it stands, written for a search engine and a shared link.
PUBLIC_TITLES = {"/": "Spotter: free AI fitness tracker for Claude and ChatGPT", "/hi": "Your first day with Spotter: what to say"}
PUBLIC_FRAME = 'href="/static/site/base.css?v='
EDIT_KINDS = {"bodyweight": "weigh-in", "measurement": "measurement", "lift_session": "lift session",
              "food_entry": "food entry", "cardio_entry": "cardio session"}


@dataclass
class Names:
    """What one account's titles are made of: its date, its lifts by slug, its saved foods by id."""
    today: date
    lifts: dict[str, str]
    foods: dict[str, str]


def names_of(user_id: int) -> Names:
    today = today_of(only_user())
    lifts = {row["exercise"] for row in services.get_progress(user_id)["lifts"]} | {"Back Squat"}
    foods = services.list_saved_foods(user_id)["foods"]
    return Names(today, {web.links.slug(n): n for n in lifts}, {str(f["id"]): f["name"] for f in foods})


def expected_title(address: str, dom: Node, names: Names | None, message: bool = False,
                   route: str | None = None) -> str:
    """Section L's title for the page at this address. Only a page drawn by the message template (a 404, a
    500, every message) takes its h1. A form sent back with its error keeps its page's title: `route` names
    that page when the address is the one the form was posted to."""
    route, parts = route or route_of(address), address.split("?")[0].split("/")
    if message:
        h1 = dom.find_all("h1")
        name = h1[0].text() if h1 else "a page with no h1"
    elif route in NAMED:
        name = NAMED[route]
    elif route == "/day/{date}":
        on = date.fromisoformat(parts[2])
        name = "Today" if on == names.today else formatting.day(on, names.today)
    elif route == "/progress/{lift}":
        name = names.lifts[parts[2]]
    elif route == "/entries/{kind}/{entry_id}/edit":
        name = "Edit " + EDIT_KINDS[parts[2]]
    elif route == "/foods/{food_id}/edit":
        name = "Edit " + names.foods[parts[2]]
    elif route == "/entries/{kind}/{entry_id}/delete":  # 2026-12-15, delete by link
        name = "Delete " + web.DELETE_PAGE_KINDS[parts[2]][0]
    else:
        raise AssertionError(f"no title is known for {route}: add it to expected_title")
    return name + SEPARATOR


def furniture_findings(address: str, markup: str, names: Names | None, dom: Node | None = None,
                       message: bool = False, route: str | None = None) -> list[str]:
    """The head's title is the page's own, "{Page} · Spotter", and the head carries the three favicon links."""
    dom = dom or parse(markup)
    head = head_of(dom)
    if head is None:
        return [f"{address}: no head"]
    out = []
    titles = [n for n in head.elements() if n.tag == "title"]
    if len(titles) != 1:
        out.append(f"{address}: {len(titles)} titles in the head")
    else:
        title, want = titles[0].text(), expected_title(address, dom, names, message, route)
        if PUBLIC_FRAME in markup and not message and address in PUBLIC_TITLES:
            if title != PUBLIC_TITLES[address]:
                out.append(f"{address}: the title is {title!r}, not {PUBLIC_TITLES[address]!r}")
        elif title != want or not TITLE_SHAPE.fullmatch(title) or tr.check_iso_dates(title):
            out.append(f"{address}: the title is {title!r}, not {want!r}")
    links = [n.attrs for n in head.elements() if n.tag == "link"]
    for link in FAVICON_LINKS:
        if link not in links:
            out.append(f"{address}: the head lacks the favicon link {link}")
    return out


# ---------------------------------------------------------------- "your assistant", never Claude

CLAUDE = re.compile(r"\bclaude\b", re.IGNORECASE)
_ASSISTANTS = re.compile(r'<ul\b[^>]*\bclass="(?:[^"]*\s)?assistants(?:\s[^"]*)?"[^>]*>')
_UL = re.compile(r"<ul\b|</ul\s*>")

# The sentences that still say Claude, by route, each until its page's own step 4 pass rebuilds it (a
# ruling of the lead's). A skip covers its exact sentences on its route and nothing else, so a new line that
# says Claude fails even on a skipped page. The pass deletes its sentences (and the route once it has none):
# test_no_claude_skip_outlives_its_page fails on a sentence no page says any more. A route in BUILT has none.
CLAUDE_SKIPS: dict[str, tuple[str, ...]] = {}
_SENTENCE = re.compile(r"(?<=[.?!])\s+")


def without_assistants(markup: str) -> str:
    """The page with the landing's list of assistants (ul.assistants, nested lists included) cut out."""
    start = _ASSISTANTS.search(markup)
    if start is None:
        return markup
    depth = 0
    for tag in _UL.finditer(markup, start.start()):
        depth += -1 if tag.group().startswith("</") else 1
        if depth == 0:
            return markup[:start.start()] + without_assistants(markup[tag.end():])
    return markup[:start.start()]


def claude_sentences(address: str, markup: str, route: str | None = None,
                     entered: list[str] | tuple = ()) -> list[tuple[str, str]]:
    """Every sentence of visible text that says Claude, with its element: page text, the title and read
    attributes. Only the landing's list of assistants may, and since 2026-12-27 the home page, which names every app and
    shows its steps. The person's own text (entered: their notes,
    descriptions, names, as page_findings is handed them) is masked first: it is theirs, not the page's."""
    if (route or route_of(address)) == "/" and PUBLIC_FRAME in markup:
        return []
    shown = without_assistants(markup) if (route or route_of(address)) == "/" else markup
    return [(p.tag, sentence) for p in tr.html_text(shown)
            for sentence in _SENTENCE.split(tr.mask_entered(p.text, entered)) if CLAUDE.search(sentence)]


def claude_hits(address: str, markup: str, route: str | None = None, entered: list[str] | tuple = ()) -> list[str]:
    return [f"{address} <{tag}>: says Claude: {sentence!r}"
            for tag, sentence in claude_sentences(address, markup, route, entered)]


def claude_findings(address: str, markup: str, seen: set[tuple[str, str]] | None = None,
                    route: str | None = None, entered: list[str] | tuple = ()) -> list[str]:
    """claude_hits, less the sentences CLAUDE_SKIPS lists for this route. `seen` collects (route, sentence)
    for each skipped sentence the page still says."""
    route = route or route_of(address)
    out = []
    for tag, sentence in claude_sentences(address, markup, route, entered):
        if sentence in CLAUDE_SKIPS.get(route, ()):
            if seen is not None:
                seen.add((route, sentence))
            continue
        out.append(f"{address} <{tag}>: says Claude: {sentence!r}")
    return out


# ---------------------------------------------------------------- structure (the routes in BUILT)

@dataclass
class Table:
    node: Node
    headers: list[str]
    rows: list[list[Node]]

    def column(self, header: str) -> int | None:
        return self.headers.index(header) if header in self.headers else None

    def headed(self) -> dict[Node, str]:
        """Each body cell and its column's header."""
        return {cell: self.headers[n] if n < len(self.headers) else ""
                for row in self.rows for n, cell in enumerate(row)}


def tables(dom: Node) -> list[Table]:
    """Each table: its column headers (the cells of its first all-th row) and its body rows. A colspan
    is not read: each cell is one column."""
    out = []
    for table in dom.find_all("table"):
        trs = [r for r in table.find_all("tr") if next(a for a in r.ancestors() if a.tag == "table") is table]
        heads = [r for r in trs if r.elements() and all(c.tag == "th" for c in r.elements())]
        headers = [c.text() for c in heads[0].elements()] if heads else []
        rows = [[c for c in r.elements() if c.tag in ("td", "th")] for r in trs if r not in heads]
        out.append(Table(table, headers, rows))
    return out


def _blank(cell: Node) -> bool:
    return not cell.text() and not cell.elements()


def blank_column_findings(dom: Node) -> list[str]:
    """A column blank in every row is not shown (section C, an empty figure)."""
    out = []
    for t in tables(dom):
        if not t.rows:
            continue
        for n, header in enumerate(t.headers):
            if all(n >= len(row) or _blank(row[n]) for row in t.rows):
                out.append(f"the column {header!r} is blank in every row")
    return out


def remark_findings(dom: Node) -> list[str]:
    """D20: the Trends card is a table with a Remark column, each of its cells a remark cell."""
    out = []
    for card in dom.find_all(cls="trends"):
        held = [t for t in tables(dom) if t.node is card or card in t.node.ancestors()]
        if not held:
            out.append("the Trends card holds no table")
        for t in held:
            n = t.column("Remark")
            if n is None:
                out.append(f"the Trends table has no Remark column: {t.headers}")
                continue
            for row in t.rows:
                if n >= len(row) or "remark" not in row[n].classes:
                    out.append(f"a Trends row's Remark cell is not a remark cell: {[c.text() for c in row]}")
    return out


_BRACKETED = re.compile(r"\(([^()]+)\)")
_BARE_FRACTION = re.compile(r"-?[\d,]*\d[.:]\d+")


def units_findings(dom: Node) -> list[str]:
    """Units in headers: a column whose header names its unit in brackets never repeats it in a cell, and a
    value cell holding a bare figure that is not a whole count has a unit in its header."""
    out = []
    for t in tables(dom):
        for row in t.rows:
            for n, cell in enumerate(row):
                header = t.headers[n] if n < len(t.headers) else ""
                unit = _BRACKETED.search(header)
                text = cell.text()
                if unit and re.search(r"\d\s*" + re.escape(unit.group(1)) + r"(?![\w/])", text):
                    out.append(f"the cell {text!r} repeats its header's unit {header!r}")
                if "num" in cell.classes and _BARE_FRACTION.fullmatch(text) and not unit:
                    out.append(f"the figure {text!r} has no unit in its cell or its header {header!r}")
    return out


ESTIMATE_TAGS = ("tag-estimate", "tag-claude_estimate")
# The classes of a value's slot, and the elements that hold a value: an estimate tag sits in none of them.
VALUE_SLOTS = ("num", "tile-value", "big", "giant", "entry-figures", "entry-big")
VALUE_TAGS = ("dd",)


def estimate_findings(dom: Node) -> list[str]:
    """An estimate is a tag in its own slot: the word "estimate", never inside a value, never in brackets,
    never "of which"."""
    out = []
    for tag in (n for n in dom.iter() if set(n.classes) & set(ESTIMATE_TAGS)):
        if tag.text() != "estimate":
            out.append(f"an estimate tag reads {tag.text()!r}")
        if any(set(a.classes) & set(VALUE_SLOTS) or a.tag in VALUE_TAGS for a in tag.ancestors()):
            out.append(f"an estimate tag sits inside a value: {tag.parent.text()!r}")
        siblings = tag.parent.children
        before = siblings[siblings.index(tag) - 1] if siblings.index(tag) else ""
        if isinstance(before, str) and before.rstrip().endswith("("):
            out.append(f"an estimate tag in brackets: {tag.parent.text()!r}")
    if re.search(r"\bof which\b", dom.text(), re.IGNORECASE):
        out.append('the page says "of which"')
    return out


FORM_TEXT = ("textarea", "option", "select", "script", "style")


def own_text(node: Node) -> str:
    """A block's own words: its text and its inline elements' text, not the blocks inside it."""
    parts = []

    def walk(n):
        for child in n.children:
            if isinstance(child, str):
                parts.append(child)
            elif child.tag in tr.INLINE:
                walk(child)
    walk(node)
    return tr.squash("".join(parts))


def notes_findings(dom: Node, notes: list[str]) -> list[str]:
    """A note sits in its own column or line: a cell under a Notes header, a dd after a Notes dt, or a line
    that holds only the label Notes and the note. A form field holding a note to edit is not a line."""
    out = []
    headed = {cell: header for t in tables(dom) for cell, header in t.headed().items()}
    blocks = [n for n in dom.iter() if n.tag not in tr.INLINE and n.tag not in FORM_TEXT
              and not any(a.tag in FORM_TEXT for a in n.ancestors())]
    for note in {tr.squash(n) for n in notes if n and n.strip()}:
        for node in (b for b in blocks if note in own_text(b)):
            if headed.get(node) == "Notes":
                continue
            if node.tag == "dd":
                terms = [e for e in node.parent.elements() if e.tag in ("dt", "dd")]
                dt = next((e for e in reversed(terms[:terms.index(node)]) if e.tag == "dt"), None)
                if dt is not None and dt.text() == "Notes":
                    continue
            if own_text(node).replace(note, "", 1).strip(" :") == "Notes":
                continue
            out.append(f"the note {note!r} is not in a Notes column or line: <{node.tag}> {own_text(node)[:60]!r}")
    return out


def structure_findings(address: str, markup: str, notes: list[str], dom: Node | None = None) -> list[str]:
    dom = dom or parse(markup)
    found = (blank_column_findings(dom) + remark_findings(dom) + units_findings(dom) + estimate_findings(dom)
             + notes_findings(dom, notes))
    return [f"{address}: {f}" for f in found]


def entered_notes(user_id: int) -> list[str]:
    """The notes a person gave their lift sessions and cardio sessions."""
    with db.session_scope() as s:
        out = list(s.scalars(select(LiftSession.notes).where(LiftSession.user_id == user_id)))
        out += list(s.scalars(select(CardioEntry.notes).where(CardioEntry.user_id == user_id)))
    return [n for n in out if n]


def step_4_findings(address: str, markup: str, names: Names | None, notes: list[str],
                    seen: set[tuple[str, str]] | None = None, message: bool = False,
                    route: str | None = None, entered: list[str] | tuple = ()) -> list[str]:
    """T3's step 4 checks on one page: furniture and Claude on every page, structure on the routes in BUILT.
    `message`: the page is the message template. `route`: the page a form was sent back to, when the
    address is the one it was posted to. `entered`: the person's own text, which the Claude check masks."""
    dom = parse(markup)
    out = (furniture_findings(address, markup, names, dom, message, route)
           + claude_findings(address, markup, seen, route, entered))
    if not message and (route or route_of(address)) in BUILT:
        out += structure_findings(address, markup, notes, dom)
    return out


# ---------------------------------------------------------------- the test

# The skipped sentences each route still says, by account, gathered as the sweep runs.
CLAUDE_SEEN: dict[str, set[tuple[str, str]]] = {}


def copied(markup: str) -> list[str]:
    """The lines a public page gives to copy: an address, a command, a file's lines. They are code, not words."""
    return [code.text() for code in parse(markup).find_all("code")]


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_every_page_passes_the_page_rules(client, account, monkeypatch):
    monkeypatch.setattr(web, "PAGE_LIMIT", 10_000)  # one sweep loads every page: more than the page limit allows
    seen: set[tuple[str, str]] = set()
    findings = []
    for address in ("/", "/hi"):
        out = client.get(address)
        assert out.status_code == 200
        findings += page_findings(address, out.text, copied(out.text), None) + step_4_findings(address, out.text, None, [], seen)
    sign_in(client)
    user_id = only_user().id
    ACCOUNTS[account](user_id)
    entered = entered_text(user_id)
    names, notes = names_of(user_id), entered_notes(user_id)
    rendered = 0
    for template, addresses in get_paths(user_id).items():
        for path in ["/", "/hi"] + addresses if template == "/settings" else addresses:
            r = client.get(path)
            if template == "/today":
                assert r.status_code == 303, path  # only redirects: no text of its own
                continue
            assert r.status_code == 200, (path, r.status_code)
            rendered += 1
            findings += page_findings(path, r.text, entered + (copied(r.text) if path == "/" else []), user_id)
            findings += step_4_findings(path, r.text, names, notes, seen, entered=entered)
    assert rendered >= 12
    if account == "edge":  # far_days: a day after today, and a day in another year
        days = [date.fromisoformat(a.split("/")[2]) for a in get_paths(user_id)["/day/{date}"] if "?" not in a]
        assert any(d > names.today for d in days) and any(d.year != names.today.year for d in days), days
    assert not findings, "\n".join(findings)
    CLAUDE_SEEN[account] = seen


def test_no_claude_skip_outlives_its_page():
    """Each sentence in CLAUDE_SKIPS is still said on its route, on at least one account: the pass that
    rebuilds a page deletes its sentences. Runs after the sweep above, on what it gathered: run the whole
    file, since alone it skips."""
    if set(CLAUDE_SEEN) != set(ACCOUNTS):
        pytest.skip("needs the sweep on all three accounts in the same run")
    still = set().union(*CLAUDE_SEEN.values())
    listed = {(route, s) for route, sentences in CLAUDE_SKIPS.items() for s in sentences}
    assert not listed - still, f"no page says these now: {sorted(listed - still)}"
    assert all(CLAUDE_SKIPS.values()), "a route with no sentence left: delete its line"


def test_no_rebuilt_route_keeps_a_claude_skip():
    assert not BUILT & set(CLAUDE_SKIPS), BUILT & set(CLAUDE_SKIPS)


def test_every_route_that_draws_a_page_is_rebuilt():
    # The one exception: /today draws no page, its GET only redirects (to sign-in, or to today's day page).
    assert set(ROUTES) - BUILT == {"/today"}, set(ROUTES) - BUILT


# Every field a form_message line can be drawn for (rev_b14 T-2): before, only "date", "kind" and none.
FORM_MESSAGE_FIELDS = frozenset({"date", "kind", "", *(f for fields in web.FIELDS_OF.values() for f in fields),
                                 *web.FIRST_FIELD.values()})


def test_no_error_line_the_day_edit_and_foods_pages_can_draw_says_claude():
    """The sweeps render each page's form errors from a sample of posts, so the Claude check reads only the lines
    those posts reach. Every line the day page's fold-outs, the edit pages and Foods' two forms draw under a field
    or at the top comes from FIELD_HELP, form_message (each of its branches here) or FOOD_ERROR_GENERAL: each is read
    here. Each Goals line is rendered and checked by tests/test_web_goals.py's row test."""
    drawn = [*web.FIELD_HELP.values(), web.FOOD_ERROR_GENERAL,
             *(web.form_message(kind, f, m) for kind in (*web.EDIT_FIELDS, "") for f in FORM_MESSAGE_FIELDS
               for m in (None, *web.rules.MEASUREMENTS))]
    assert [line for line in drawn if CLAUDE.search(line)] == []
    # Every field error_field can place a refusal on, so every branch form_message has or gains: the fields of
    # every kind (web.FIELDS_OF), the first fields, and the date, kind and no field, each kind and none.
    assert {"date", "kind", ""} <= FORM_MESSAGE_FIELDS
    assert {f for fields in web.FIELDS_OF.values() for f in fields} | set(web.FIRST_FIELD.values()) <= \
        FORM_MESSAGE_FIELDS


# ---------------------------------------------------------------- the checks themselves

def test_a_bare_zero_passes_only_as_a_true_count(client):
    sign_in(client)
    user_id = only_user().id
    _ok(services.save_food(user_id, {"name": "Black coffee", "serving_label": "1 cup", "kcal_per_serving": 5},
                           "web"))
    page = client.get("/foods").text
    assert '<td class="num" data-label="Times logged">0</td>' in page  # never logged: a true count
    assert page_findings("/foods", page, entered_text(user_id), user_id) == []
    # The same 0 where the data holds no zero is an invented figure.
    invented = page.replace('<td class="num" data-label="kcal">5</td>', '<td class="num" data-label="kcal">0</td>')
    assert invented != page
    assert any("true zeros" in f for f in page_findings("/foods", invented, entered_text(user_id), user_id))
    # And a bare 0 anywhere else is an empty figure.
    assert any("empty_figure" in f for f in page_findings("/progress", "<dl><dd>0</dd></dl>", [], user_id))


def test_the_zeros_of_training_pass_on_progress_only_and_only_as_many_as_the_data_holds(client):
    """A person with one walk 27 days ago whose other days nobody spoke for reads no 0 for a week nobody spoke of; said to be
    rest days, each week's count, the week's and the average read 0. Those zeros pass on Progress. One more 0 is an invented
    figure, and the same figures on today's page, which holds no count of training, are too."""
    sign_in(client)
    user_id = only_user().id
    today = f"/day/{today_of(only_user()).isoformat()}"
    page = client.get("/progress").text
    assert zeros_drawn(page) == zeros_held(user_id, "/progress") == Counter() and "The first line starts it" in page
    rested_since_a_walk(user_id)
    page = client.get("/progress").text
    drawn = zeros_drawn(page)
    weeks = [formatting.day(week["to"], today_of(only_user())) for week in services.get_days(user_id)["weeks"]]
    month = "Last 28 days"
    assert drawn == zeros_held(user_id, "/progress") == Counter({
        (month, "", "0 lift sessions"): 1, (month, "Lift sessions a week", "0"): 1,
        (month, "Lift sessions a week", "0 lift sessions"): 1, (month, "Cardio, last 7 days", "0 min"): 1,
        **{(month, to, "0 lift sessions"): 1 for to in weeks}, **{(month, to, "0 min cardio"): 1 for to in weeks[1:]}})
    assert zero_findings("/progress", page, user_id) == page_findings("/progress", page, [], user_id) == []
    day = client.get(today).text
    assert zeros_drawn(day) == Counter() and signed_in.panels(day)  # training's count stands on Progress alone
    assert zero_findings(today, page, user_id)
    for extra in (once(page, "0 lift sessions, 30\u00a0min cardio", "0 lift sessions, 0\u00a0min cardio"),
                  with_one_more(page, month, '<span class="note">0 lift sessions</span>')):
        [finding] = zero_findings("/progress", extra, user_id)
        assert "true zeros" in finding
    # A 0 with no unit that is no row's figure is an empty figure on either page.
    for address, markup, panel in (("/progress", page, month), (today, day, "Eaten today")):
        assert any("empty_figure" in f for f in page_findings(address, with_one_more(markup, panel, "<p>0</p>"), [], user_id))
    # Foods holds its zeros in its own card's columns: a 0 in a table outside it counts nowhere.
    assert page_findings("/foods?saved=1", '<table><tr><td>0</td></tr></table>', [], user_id)


def test_the_glance_zeros_count_what_shows_as_0_not_what_equals_0(client, monkeypatch):
    """A week of 0.4 cardio minutes shows "0" in its cell, so it is a zero the page shows. No form logs under
    a minute, so the read is stood in for here."""
    sign_in(client)
    user_id = only_user().id
    address = f"/day/{today_of(only_user()).isoformat()}"
    rest_days(user_id)
    real = services.get_days(user_id)
    weeks = [{**w, "lift_sessions": 1, "cardio_minutes": 0.4 if n == 0 else 5} for n, w in enumerate(real["weeks"])]
    monkeypatch.setattr(services, "get_days", lambda uid: {**real, "weeks": weeks})
    assert glance_zeros(user_id, address, "td") == 1


def test_a_zone_name_is_masked_and_a_bare_confirmation_fails(client):
    sign_in(client)
    user_id = only_user().id
    _ok(services.update_settings(user_id, {"time_zone": "America/New_York"}, "web"))
    page = client.get("/settings").text
    # The page says the zone as words, so it passes with nothing masked.
    assert signed_in.rows(signed_in.panel(page, "Units and time"))["Time zone"] == "New York"
    assert "New_York" not in signed_in.text(signed_in.main(page)) and '<option value="America/New_York" selected>' in page
    assert page_findings("/settings", page, entered_text(user_id), user_id) == []
    stored = page.replace("<em>New York</em>", "<em>America/New_York</em>")  # the name as it is kept: the person's own, masked
    assert stored != page and page_findings("/settings", stored, entered_text(user_id), user_id) == []
    assert any("New_York" in f for f in page_findings("/settings", stored, [], user_id))
    assert not any("New_York" in f for f in page_findings("/settings", page, [], user_id))
    bare = '<div class="ok undo">\n  Deleted.\n  <form></form></div>'
    assert any("does not name its subject" in f for f in page_findings("/day/x", bare, [], user_id))
    # Foods' bare "Saved." had a skip until pass B15: now it fails as any bare confirmation does.
    bare_saved = page_findings("/foods", '<p class="ok">Saved.</p>', [], user_id)
    assert any("does not name its subject" in f for f in bare_saved)
    assert page_findings("/foods", '<p class="ok">Saved food saved.</p>', [], user_id) == []


# ---------------------------------------------------------------- the step 4 checks themselves

HEAD = ('<!doctype html><html><head><title>{title}</title>'
        '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">'
        '<link rel="icon" href="/static/favicon.ico" sizes="32x32">'
        '<link rel="apple-touch-icon" href="/static/apple-touch-icon.png"></head>'
        '<body><main class="page"><h1>Not found</h1>{body}</main></body></html>')
NAMES = Names(date(2026, 11, 11), {"back-squat": "Back Squat"}, {"7": "Paneer tikka"})


def test_route_of_names_the_route_an_address_renders():
    assert route_of("/day/2026-11-09?saved=x") == "/day/{date}"
    assert route_of("/progress/back-squat") == "/progress/{lift}" and route_of("/progress") == "/progress"
    assert route_of("/settings/delete") == "/settings/delete" and route_of("/foods/3/edit") == "/foods/{food_id}/edit"
    assert route_of("/") == "/" and route_of("/nowhere") == "/nowhere"


@pytest.mark.parametrize("address, title", [
    ("/", "A fitness log you keep by talking to your assistant · Spotter"),
    ("/day/2026-11-11", "Today · Spotter"), ("/day/2026-11-09", "Mon 9 Nov · Spotter"),
    ("/day/2025-11-09", "Sun 9 Nov 2025 · Spotter"), ("/progress/back-squat", "Back Squat · Spotter"),
    ("/entries/bodyweight/3/edit", "Edit weigh-in · Spotter"), ("/foods/7/edit", "Edit Paneer tikka · Spotter"),
    ("/settings/delete", "Delete my account · Spotter"), ("/day/abc", "Not found · Spotter"),
])
def test_the_title_is_section_ls(address, title):
    message = address == "/day/abc"  # a 404: the message template, titled by its h1
    assert furniture_findings(address, HEAD.format(title=title, body=""), NAMES, message=message) == []


def test_a_form_sent_back_with_its_error_keeps_its_pages_title():
    page = HEAD.format(title="Today · Spotter", body="").replace("<h1>Not found</h1>", "<h1>Today, Wednesday</h1>")
    assert furniture_findings("/day/2026-11-11/weigh-in", page, NAMES, route="/day/{date}") == []
    assert furniture_findings("/settings/targets", page.replace("Today ·", "Settings ·"), NAMES,
                              route="/settings") == []
    assert furniture_findings("/day/2026-11-11/weigh-in", page.replace("<title>Today", "<title>Today, Wednesday"),
                              NAMES, route="/day/{date}")
    assert furniture_findings("/day/2026-11-11", page.replace("<title>Today", "<title>Not saved"), NAMES)


@pytest.mark.parametrize("address, title", [
    ("/progress", "Progress - Spotter"), ("/progress", "Progress ·Spotter"), ("/progress", "Progress"),
    ("/progress", "Goals · Spotter"), ("/day/2026-11-11", "Wed 11 Nov · Spotter"),
    ("/day/2026-11-09", "2026-11-09 · Spotter"), ("/foods/7/edit", "Paneer tikka · Spotter"),
])
def test_a_wrong_title_is_a_finding(address, title):
    assert furniture_findings(address, HEAD.format(title=title, body=""), NAMES)


def test_a_missing_favicon_link_or_a_second_title_is_a_finding():
    good = HEAD.format(title="Progress · Spotter", body="")
    assert furniture_findings("/progress", good, NAMES) == []
    for link in ('<link rel="icon" href="/static/favicon.ico" sizes="32x32">',
                 '<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">'):
        assert furniture_findings("/progress", good.replace(link, ""), NAMES)
    assert furniture_findings("/progress", good.replace("</head>", "<title>x</title></head>"), NAMES)
    # A chart's own title in the body is not the page's title.
    assert furniture_findings("/progress", good.replace("<h1>", "<svg><title>Weight</title></svg><h1>"), NAMES) == []


def test_claude_is_said_only_in_the_landings_list_of_assistants(monkeypatch):
    listed = ('<ul class="assistants"><li><a href="#">Claude apps</a></li>'
              '<li>Claude Code<ul><li>Run this once</li></ul><code>claude mcp add</code></li></ul>')
    assert claude_hits("/", f"<p>Tell your assistant.</p>{listed}<p>Any other client.</p>") == []
    assert claude_hits("/", f"<p>Ask Claude.</p>{listed}")
    assert claude_hits("/", f"{listed}<p>Ask Claude.</p>")
    assert claude_hits("/settings", listed)  # the list is the landing's only
    assert claude_hits("/goals", '<a aria-label="Ask Claude" href="/">x</a>')
    assert claude_hits("/goals", "<head><title>Claude · Spotter</title></head>")
    assert claude_hits("/goals", '<span class="tag tag-claude_estimate">estimate</span>') == []
    # A skip covers its own sentences on its own route, and nothing else. Since pass B18 no route keeps one, so the
    # case plants a skip of its own on a route other than the landing's, as the first such skip was.
    route, sentence = "/goals", "Ask Claude to set one."
    monkeypatch.setitem(CLAUDE_SKIPS, route, (sentence,))
    address = route + "?saved=goal"
    seen: set[tuple[str, str]] = set()
    assert claude_findings(address, f"<p>{sentence}</p>", seen) == [] and seen == {(route, sentence)}
    assert claude_findings(address, f"<p>{sentence} Ask Claude.</p>")  # a new sentence on a skipped page
    assert claude_findings("/privacy", f"<p>{sentence}</p>")  # the sentence on another route


def test_the_claude_check_leaves_out_the_persons_own_words_and_still_finds_the_pages(client):
    """rev_impb, the merged tree's section 9: a note or a description the person wrote that says Claude is theirs,
    not the page's, so the Claude check masks it as the other text rules do (entered_text). Unmasked it was a finding
    though the page was right. A sentence of the page's own that says Claude still fails beside it."""
    sign_in(client)
    uid = only_user().id
    on = today_of(only_user()).isoformat()
    session = _ok(services.log_lifts(uid, {"date": on, "notes": "Claude said rest a day",
                                           "sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude"))
    _ok(services.log_food(uid, {"entries": [{"description": "Lunch Claude picked", "kcal": 500, "meal": "lunch"}]},
                          "claude"))
    entered, names, notes = entered_text(uid), names_of(uid), entered_notes(uid)
    for address in (f"/day/{on}", f"/entries/lift_session/{session['id']}/edit"):
        page = client.get(address).text
        assert claude_hits(address, page), address  # the person's words, unmasked
        assert claude_findings(address, page, entered=entered) == [], address
        assert step_4_findings(address, page, names, notes, entered=entered) == [], address
        own = page.replace("<main", "<p>Ask Claude.</p><main", 1)
        assert claude_findings(address, own, entered=entered) == [f"{address} <p>: says Claude: 'Ask Claude.'"]
        assert step_4_findings(address, own, names, notes, entered=entered)
    # Masked whole, as the text rules mask: a page sentence that only holds the person's word inside it still fails.
    assert claude_findings("/goals", "<p>Ask Claude now.</p>", entered=["Claude said rest a day"])


def test_the_structure_checks_find_what_they_name():
    def found(body, notes=()):
        return structure_findings("/x", f"<main>{body}</main>", list(notes))

    table = ('<table><thead><tr><th>Date</th><th class="num">Time (min)</th><th>Notes</th></tr></thead>'
             '<tbody>{rows}</tbody></table>')
    good = table.format(rows='<tr><td>Mon</td><td class="num">31.5</td><td>Felt good</td></tr>'
                             '<tr><td>Tue</td><td class="num">30</td><td></td></tr>')
    assert found(good, ["Felt good"]) == []
    assert found(table.format(rows='<tr><td>Mon</td><td class="num">31.5</td><td></td></tr>'))  # blank Notes column
    assert found(table.format(rows='<tr><td>Mon</td><td class="num">31.5 min</td><td>x</td></tr>'))  # unit twice
    assert found('<table><tr><th>Lift</th><th class="num">Max</th></tr>'
                 '<tr><td>Squat</td><td class="num">102.5</td></tr></table>')  # a bare figure, no unit
    assert found('<table><tr><th>Lift</th><th class="num">Sessions</th></tr>'
                 '<tr><td>Squat</td><td class="num">3</td></tr></table>') == []  # a whole count needs none
    # Notes: a cell under Notes, a dd after a Notes dt, or a line of its own labelled Notes.
    assert found('<dl><dt>Notes</dt><dd>Felt good</dd></dl>', ["Felt good"]) == []
    assert found('<p class="notes"><span>Notes</span> Felt good</p>', ["Felt good"]) == []
    assert found('<textarea name="notes">Felt good</textarea>', ["Felt good"]) == []
    assert found('<p>Back Squat, 3 sets. Felt good</p>', ["Felt good"])
    assert found('<dl><dt>Date</dt><dd>Felt good</dd></dl>', ["Felt good"])
    # The Trends table and its Remark column.
    trends = ('<section class="card trends"><div class="table-wrap"><table><thead><tr><th>Quantity</th>'
              '<th class="num">Value</th><th>Remark</th></tr></thead><tbody>{rows}</tbody></table></div></section>')
    assert found(trends.format(rows='<tr><td>Weigh-ins</td><td class="num">28</td>'
                                    '<td class="remark">Last 28 days</td></tr>')) == []
    assert found(trends.format(rows='<tr><td>Weigh-ins</td><td class="num">28</td><td>Last 28 days</td></tr>'))
    assert found(trends.replace("<th>Remark</th>", "<th>Window</th>").format(
        rows='<tr><td>Weigh-ins</td><td class="num">28</td><td class="remark">Last 28 days</td></tr>'))
    assert found('<div class="card trends"><dl class="facts"><dt>Body weight</dt><dd>80 kg</dd></dl></div>')
    # Estimate tags.
    assert found('<p>2,510 kcal</p><span class="tag tag-estimate">estimate</span>') == []
    assert found('<p class="big">2,510 <span class="tag tag-estimate">estimate</span></p>')
    assert found('<p>2,510 kcal (<span class="tag tag-estimate">estimate</span>)</p>')
    assert found('<p><span class="tag tag-claude_estimate">about</span></p>')
    assert found('<p>2,000 kcal, of which 300 kcal estimated</p>')
    # Inside a dd, line two's figures or the large figure, a tag sits in the value too.
    assert found('<dl><dt>Calories (kcal)</dt><dd>138 <span class="tag tag-estimate">estimate</span></dd></dl>')
    assert found('<span class="entry-figures">700 kcal <span class="tag tag-claude_estimate">estimate</span></span>')
    assert found('<span class="entry-big">80 <span class="tag tag-estimate">estimate</span></span>')
    assert found('<dl><dt>Calories (kcal)</dt><dd>138</dd></dl><span class="entry-tags">'
                 '<span class="tag tag-estimate">estimate</span></span>') == []


# ---------------------------------------------------------------- step 4: the 404 and 500 pages, every message

@dataclass
class Rendered:
    """One error or message page as a person gets it, and the frame it is drawn in."""
    address: str
    response: object
    signed_in: bool
    web_ready: bool = True
    calm: bool = False  # a POST answered 400 is calm (section L, The calm page)
    user_id: int | None = None


# Section L's 404 and 500 pages, and one render of the message template for each status it lists:
# case -> (status, h1).
ERROR_PAGES = {
    "an unrouted path": (404, "Page not found"),
    "an unrouted post": (404, "Page not found"),
    "a routed 404": (404, "Page not found"),
    "a crash": (500, "Something went wrong"),
    "form expired": (403, "Form expired"),
    "too many changes": (429, "Too many changes"),
    "already back": (409, "Already back"),
    "not saved": (400, "Not saved"),
    "not changed": (400, "Not changed"),
    "not set up yet": (503, "Not set up yet"),
    "not set up yet, no database": (503, "Not set up yet"),
    "account deleted": (200, "Your account is deleted"),
    "sign-in failed": (400, "Sign-in failed"),
    "no new accounts today": (403, "No new accounts today"),
}


def render_error_page(case: str, web_client, seam, monkeypatch) -> Rendered:
    """Ask the app for one of ERROR_PAGES the way a person would reach it."""
    from .test_web import TOO_MANY, post

    def boom(*args, **kwargs):
        raise RuntimeError("zqwy boom")

    if case == "not set up yet":
        client = web_client(workos_client_id=None, workos_api_key=None)
        return Rendered("/sign-in", client.get("/sign-in"), False, web_ready=False)
    if case == "no new accounts today":
        return Rendered("/auth/callback", sign_in(web_client(signups_per_day=0)), False)
    if case == "sign-in failed":
        client = web_client()
        seam.fail = True
        return Rendered("/auth/callback", sign_in(client), False)
    client = web_client(raise_server_exceptions=False)
    if case == "an unrouted path":
        return Rendered("/zqwy-nowhere", client.get("/zqwy-nowhere"), False)
    if case == "an unrouted post":
        return Rendered("/zqwy-nowhere", client.post("/zqwy-nowhere", data={"x": "1"}), False)
    if case == "form expired":
        return Rendered("/sign-out", client.post("/sign-out"), False)
    sign_in(client)
    user_id = only_user().id
    _ok(services.update_settings(user_id, {"time_zone": "Asia/Kolkata"}, "web"))
    today = today_of(only_user())
    signed = lambda address, r, **kw: Rendered(address, r, True, user_id=user_id, **kw)  # noqa: E731
    if case == "a routed 404":
        return signed("/day/zqwy", client.get("/day/zqwy"))
    if case == "not set up yet, no database":
        from sqlalchemy.exc import OperationalError

        def down(*args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("unable to open"))

        monkeypatch.setattr(services, "get_progress", down)
        return signed("/progress", client.get("/progress"))
    if case == "a crash":  # the 500 page is drawn signed out
        monkeypatch.setattr(services, "get_progress", boom)
        return Rendered("/progress", client.get("/progress"), False, user_id=user_id)
    if case == "too many changes":
        monkeypatch.setattr(services, "log_bodyweight", lambda *args: dict(TOO_MANY))
        return signed(f"/day/{today}/weigh-in", post(client, f"/day/{today}/weigh-in", kg="80"))
    if case == "already back":
        weigh_in = _ok(services.log_bodyweight(user_id, {"kg": "80"}, "claude"))["id"]
        address = f"/entries/bodyweight/{weigh_in}/restore"
        return signed("/entries/bodyweight/1/restore", post(client, address, **as_drawn(address)))
    if case == "not saved":  # a weigh-in for a day after today, which has no page
        later = (today + timedelta(days=1)).isoformat()
        return signed(f"/day/{later}/weigh-in", post(client, f"/day/{later}/weigh-in", kg="80"), calm=True)
    if case == "not changed":
        goal = _ok(services.set_goal(user_id, {"kind": "bodyweight", "target_value": 70, "start_value": 80,
                                               "target_date": (today + timedelta(days=90)).isoformat()}, "web"))
        address = f"/goals/{goal['id']}/status"
        r = post(client, address, status="zqwy", **as_drawn(address))
        return signed("/goals/1/status", r, calm=True)
    if case == "account deleted":
        async def deleted(subject):
            return None

        monkeypatch.setattr(web.web_auth, "delete_identity", deleted)
        return Rendered("/settings/delete", post(client, "/settings/delete"), False, user_id=None)
    raise AssertionError(f"no way to reach {case}")


def error_page_findings(page: Rendered) -> list[str]:
    """T3 on an error or message page: the text rules, the furniture (its title is its h1) and Claude."""
    r = page.response
    entered = entered_text(page.user_id) if page.user_id is not None else []
    return (page_findings(page.address, r.text, entered, page.user_id)
            + furniture_findings(page.address, r.text, None, message=True)
            + claude_findings(page.address, r.text))


# Section L, "404 and 500 pages", as written there: the two designed pages and every message it names, by
# status and h1.
CONTRACT_STATUSES = {404, 500, 403, 429, 409, 400, 503, 200}
CONTRACT_PAGES = {(404, "Page not found"), (500, "Something went wrong"), (403, "Form expired"),
                  (429, "Too many changes"), (409, "Already back"), (400, "Not saved"), (400, "Not changed"),
                  (503, "Not set up yet"), (200, "Your account is deleted"), (400, "Sign-in failed"),
                  (403, "No new accounts today")}


def test_the_error_pages_cover_every_status_and_page_the_contract_lists():
    assert {status for status, _ in ERROR_PAGES.values()} == CONTRACT_STATUSES
    assert CONTRACT_PAGES <= set(ERROR_PAGES.values()), CONTRACT_PAGES - set(ERROR_PAGES.values())
    assert [h1 for status, h1 in ERROR_PAGES.values() if status == 409] == ["Already back"]


@pytest.mark.parametrize("case", sorted(ERROR_PAGES))
def test_each_error_and_message_page_passes_the_page_rules(case, web_client, seam, monkeypatch):
    page = render_error_page(case, web_client, seam, monkeypatch)
    status, h1 = ERROR_PAGES[case]
    assert page.response.status_code == status, (case, page.response.status_code, page.response.text[:300])
    assert [n.text() for n in parse(page.response.text).find_all("h1")] == [h1]
    findings = error_page_findings(page)
    assert not findings, "\n".join(findings)


def test_the_error_page_checks_find_a_wrong_title_and_claude():
    good = ('<!doctype html><html><head><title>Page not found · Spotter</title>'
            '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">'
            '<link rel="icon" href="/static/favicon.ico" sizes="32x32">'
            '<link rel="apple-touch-icon" href="/static/apple-touch-icon.png"></head>'
            '<body><main class="page"><div class="card"><h1 class="title">Page not found</h1>'
            '<p>There is nothing here.</p></div></main></body></html>')

    class R:
        status_code, text = 404, good

    assert error_page_findings(Rendered("/zqwy", R(), False)) == []
    R.text = good.replace("<title>Page not found", "<title>Not found")
    assert error_page_findings(Rendered("/zqwy", R(), False))
    R.text = good.replace("nothing here.", "nothing here. Ask Claude.")
    assert error_page_findings(Rendered("/zqwy", R(), False))
    # A message answered 200 still takes its h1 for its title, not its route's.
    R.status_code, R.text = 200, good
    assert error_page_findings(Rendered("/settings/delete", R(), False)) == []


def _log_kcal(user_id: int, days_back: int, kcal: int) -> None:
    today = today_of(only_user())
    _ok(services.log_food(user_id, {"date": (today - timedelta(days=days_back)).isoformat(),
                                    "entries": [{"description": "Black coffee", "kcal": kcal}]}, "claude"))


def test_a_0_kcal_days_bar_is_a_true_zero_counted_from_the_reads(client):
    """Progress names each of the last 7 days' bars with its figure, 0 kcal for a day logged at 0 and Nothing logged for one
    that was not, and the two look different: a day of 0 has a hair of a bar. Each 0 passes as often as get_days holds it."""
    sign_in(client)
    user_id = only_user().id
    today = today_of(only_user())
    named = lambda n: formatting.day(today - timedelta(days=n), today)  # noqa: E731

    def bars(page: str) -> dict[str, tuple[str, bool]]:
        """{a day: (its figure, whether its bar has any height)}"""
        links = [a for a in signed_in.panel(page, "Eaten a day").find_all("a") if "data-kcal" in a.attrs]
        assert [a.attrs["aria-label"] for a in links] == [f"{a.attrs['data-day']}: {a.attrs['data-kcal']}" for a in links]
        return {a.attrs["data-day"]: (a.attrs["data-kcal"].replace("\u00a0", " "),
                                      any(float(r.attrs["height"]) > 0 for r in a.find_all("rect"))) for a in links}

    _log_kcal(user_id, 10, 0)  # food in 28 days, none in 7
    assert set(bars(client.get("/progress").text).values()) == {("Nothing logged", False)}
    _log_kcal(user_id, 1, 0)  # yesterday
    page = client.get("/progress").text
    assert bars(page) == {named(n): ("0 kcal", True) if n == 1 else ("Nothing logged", False) for n in range(7)}
    assert zeros_drawn(page)[("Eaten a day", named(1), "0 kcal")] == 1
    assert zero_findings("/progress", page, user_id) == page_findings("/progress", page, [], user_id) == []
    one_more = once(page, f'aria-label="{named(2)}: Nothing logged"', f'aria-label="{named(2)}: 0 kcal"')
    [finding] = zero_findings("/progress", one_more, user_id)
    assert named(2) in finding and "true zeros" in finding
    for n in (0, *range(2, 7)):  # every one of the 7 days at 0 kcal: seven figures, seven true zeros
        _log_kcal(user_id, n, 0)
    page = client.get("/progress").text
    assert bars(page) == {named(n): ("0 kcal", True) for n in range(7)} and zero_findings("/progress", page, user_id) == []
    address = f"/day/{today.isoformat()}"
    page = client.get(address).text
    assert zeros_drawn(page) == zeros_held(user_id, address) != Counter() and page_findings(address, page, [], user_id) == []


def test_a_true_zero_lost_in_one_place_does_not_pay_for_a_stray_one_in_another(client):
    """The allowance is a place's, not the page's: a week's true zero that is gone and a stray 0 in another panel, another row
    or another week do not cancel out. A page with no panel holds none."""
    sign_in(client)
    user_id = only_user().id
    rested_since_a_walk(user_id)
    page = client.get("/progress").text
    assert zero_findings("/progress", page, user_id) == []
    first = formatting.day(services.get_days(user_id)["weeks"][0]["to"], today_of(only_user()))
    lost = once(page, "0 lift sessions, 30\u00a0min cardio", "1 lift session, 30\u00a0min cardio")
    assert zeros_drawn(page) - zeros_drawn(lost) == Counter({("Last 28 days", first, "0 lift sessions"): 1})
    assert zero_findings("/progress", lost, user_id) == []  # fewer than the data holds is no invented figure
    cardio = "Cardio, last 28 days"
    for moved, place in ((with_one_more(lost, cardio, '<span class="note">0 lift sessions</span>'), cardio),
                         (with_one_more(lost, "Last 28 days", '<span class="note">0 lift sessions</span>'), "Last 28 days"),
                         (once(lost, "<b>30\u00a0min</b>", "<b>0\u00a0min</b>"), "Outdoor Walk")):
        [finding] = zero_findings("/progress", moved, user_id)
        assert place in finding and "true zeros" in finding
    assert any("empty_figure" in f for f in page_findings("/progress", with_one_more(lost, cardio, "<p>0</p>"), [], user_id))
    # The page rules' own places. A route with none keeps its allowance anywhere on its page. Foods has its place since
    # pass B15: a 0 on a line with no Saved foods cell left counts nowhere.
    assert placed("/nowhere", 1, {"/foods": {"saved-foods": None}}) and not placed("/foods", 1, {"/foods": {"saved-foods": None}})
    assert not placed("/foods", 1, {"/foods": {"saved-foods": {}}})


def test_an_account_whose_figures_are_all_above_0_shows_no_zero(client):
    """The four-week account: sessions, weigh-ins, food on every day, cardio every week. Neither Today nor Progress shows a 0,
    and the allowance is 0 at every place, so one would fail."""
    sign_in(client)
    user_id = only_user().id
    ACCOUNTS["four weeks"](user_id)
    entered = entered_text(user_id)
    for address in (f"/day/{today_of(only_user()).isoformat()}", "/progress"):
        page = client.get(address).text
        assert zeros_drawn(page) == zeros_held(user_id, address) == Counter()
        assert page_findings(address, page, entered, user_id) == []
        figures = re.findall(r'<p class="big"[^>]*>[^<]+</p>|</span> ?<b>[^<]+<|<dd>[^<]+</dd>', page)
        assert len(figures) >= 8
        for figure in {*figures[:4], *figures[-4:]}:
            broken = page.replace(figure, re.sub(r">[^<>]+(</p>|<|</dd>)$", r">0\1", figure), 1)
            assert any("true zeros" in f for f in zero_findings(address, broken, user_id)), figure


def test_progress_holds_each_weeks_zeros_to_that_week(client):
    """The four weeks one by one, each by its last day with its lift sessions and its cardio: a week nobody spoke for says so
    and holds no 0, one spoken for holds its own. One more fails, and so does one moved from a week to another."""
    sign_in(client)
    user_id, today = only_user().id, today_of(only_user())
    _ok(services.log_cardio(user_id, {"exercise": "Outdoor Walk", "minutes": 30,
                                      "date": (today - timedelta(days=27)).isoformat()}, "claude"))

    def weeks(page: str) -> dict[str, str]:
        row = signed_in.row(signed_in.panel(page, "Last 28 days"), "Cardio, last 7 days")
        assert [h.text() for h in row.find_all("h3")] == ["Each week, up to its last day"]
        return {signed_in.text(li.elements()[0]): signed_in.text(li.elements()[1]) for li in row.find_all("li")}

    ends = [formatting.day(today - timedelta(days=n), today) for n in (0, 7, 14, 21)]
    page = client.get("/progress").text
    known = services.trends.training_weeks(user_id, today)["weeks"]
    assert [bool(cardio) for _, cardio in known] == [True, False, False, False]
    first = "0 lift sessions" if known[0][0] else "Lifts not known"
    assert weeks(page) == {**dict.fromkeys(ends[:3], "Lifts not known, cardio not known"), ends[3]: f"{first}, 30 min cardio"}
    assert zeros_drawn(page) == zeros_held(user_id, "/progress") and zero_findings("/progress", page, user_id) == []
    unsaid = once(page, page[page.index(f"<li><span>{ends[1]}<"):page.index(f"<li><span>{ends[2]}<")],
                  f"<li><span>{ends[1]}</span> <span>0 lift sessions, cardio not known</span></li>")
    [finding] = zero_findings("/progress", unsaid, user_id)  # nobody spoke for it: a 0 is invented
    assert ends[1] in finding and "holds 0 true zeros" in finding
    for n in range(27):
        _ok(day_facts.log_day(user_id, {"state": "rest", "date": (today - timedelta(days=n)).isoformat()}, "claude"))
    page = client.get("/progress").text
    assert weeks(page) == {**dict.fromkeys(ends[:3], "0 lift sessions, 0 min cardio"), ends[3]: "0 lift sessions, 30 min cardio"}
    assert zero_findings("/progress", page, user_id) == page_findings("/progress", page, [], user_id) == []
    extra = once(page, f"<li><span>{ends[1]}</span> <span>0 lift", f"<li><span>{ends[1]}</span> <span>0 lift sessions, 0 lift")
    [finding] = zero_findings("/progress", extra, user_id)
    assert ends[1] in finding and "holds 1 true zeros" in finding
    # Without its panel, the page holds none of them.
    start = page.index('<section class="panel of-lifts" aria-labelledby="days-title"')
    without = page[:start] + page[page.index("</section>", start) + len("</section>"):]
    assert signed_in.panel(without, "Last 28 days") is None and zeros_drawn(without) == Counter()


def test_progress_holds_each_panels_zeros_in_its_own_panel(client, monkeypatch):
    """The 0 of Weigh-ins is counted from get_trends and passes in the Body weight panel alone; an activity's time and sessions with
    none in 28 days from get_cardio, in Cardio alone. One more fails, a 0 moved from one panel to the other fails though the
    page's total is the same, and a 0 in Lifts fails."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    user_id = only_user().id
    _ok(services.log_bodyweight(user_id, {"kg": 80, "date": "2026-10-01"}, "claude"))
    _ok(services.log_cardio(user_id, {"exercise": "Outdoor Walk", "minutes": 30, "date": "2026-10-01"}, "claude"))
    _ok(services.log_lifts(user_id, {"date": "2026-10-01", "sets": [{"exercise": "Back Squat", "weight_kg": 60,
                                                                     "reps": 5}]}, "claude"))
    page = client.get("/progress").text
    assert signed_in.panels(page) == ["Body weight", "Lifts", "Cardio, last 28 days"]  # no training to draw a month of
    walk = ("Cardio, last 28 days", "Outdoor Walk")
    assert zeros_drawn(page) == zeros_held(user_id, "/progress") == Counter({
        ("Body weight", "Weigh-ins", "0"): 1, (*walk, "0 min"): 1, (*walk, "0 sessions"): 1})
    assert zero_findings("/progress", page, user_id) == page_findings("/progress", page, [], user_id) == []
    weigh_ins, minutes = "<span>Weigh-ins</span> <b>0</b>", "<span>Outdoor Walk</span> <b>0\u00a0min</b>"
    lift = re.search(r"<b>70\u00a0kg</b>", page).group(0)
    cases = {
        "one more in the walk's row": (once(page, "<dd>0 sessions</dd>", "<dd>0 sessions</dd><dt>x</dt><dd>0 sessions</dd>"), 1),
        "a second row of its name": (once(page, weigh_ins, weigh_ins + "<b>0</b>"), 1),
        "moved from Weigh-ins to Cardio": (once(once(page, weigh_ins, weigh_ins.replace(">0<", ">1<")), minutes,
                                                minutes.replace("0\u00a0min", "0")), 1),
        "in Lifts": (once(page, lift, "<b>0\u00a0kg</b>"), 1),
        "beside the name of Lifts": (with_one_more(page, "Lifts", '<span class="note">0</span>'), 1),
    }
    assert {name: len(zero_findings("/progress", markup, user_id)) for name, (markup, _) in cases.items()} == {
        name: found for name, (_, found) in cases.items()}
    assert any("empty_figure" in f for f in page_findings("/progress", with_one_more(page, "Lifts", "<p>0</p>"), [], user_id))


def test_progress_holds_each_true_zero_to_its_own_figure(client, monkeypatch):
    """Weigh-ins 0, lift sessions 0, Outdoor Walk's time and sessions 0 beside Outdoor Run's 20 and 1: each true zero is held
    to its own figure. One moved to another row, another fact, another activity or a panel's name fails, though the page's
    count is the same."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    user_id = only_user().id
    _ok(services.log_bodyweight(user_id, {"kg": 80, "date": "2026-10-01"}, "claude"))
    _ok(services.log_cardio(user_id, {"exercise": "Outdoor Walk", "minutes": 30, "date": "2026-10-01"}, "claude"))
    _ok(services.log_cardio(user_id, {"exercise": "Outdoor Run", "minutes": 20, "distance_km": 4,
                                      "date": "2026-11-09"}, "claude"))
    _ok(services.log_lifts(user_id, {"date": "2026-10-01", "sets": [{"exercise": "Back Squat", "weight_kg": 60,
                                                                     "reps": 5}]}, "claude"))
    page = client.get("/progress").text
    assert zero_findings("/progress", page, user_id) == page_findings("/progress", page, [], user_id) == []
    drawn, month = zeros_drawn(page), "Last 28 days"
    assert drawn == zeros_held(user_id, "/progress")
    for place in (("Body weight", "Weigh-ins", "0"), (month, "", "0 lift sessions"), (month, "Lift sessions a week", "0"),
                  (month, "Lift sessions a week", "0 lift sessions"), ("Cardio, last 28 days", "Outdoor Walk", "0 min"),
                  ("Cardio, last 28 days", "Outdoor Walk", "0 sessions")):
        assert drawn[place] == 1, place
    weigh, week = "<span>Weigh-ins</span> <b>0</b>", "<span>Lift sessions a week</span> <b>0</b>"
    walk, run = "<span>Outdoor Walk</span> <b>0\u00a0min</b>", "<span>Outdoor Run</span> <b>20\u00a0min</b>"
    lost = once(page, weigh, weigh.replace(">0<", ">1<"))  # a true zero drawn as 1
    still = once(page, walk, walk.replace(">0\u00a0min<", ">5\u00a0min<"))
    cases = {  # name: (the page, the place its finding must name)
        "into another row": (once(lost, "<b>70\u00a0kg</b>", "<b>0</b>"), "('Lifts', 'Back Squat', '0')"),
        "beside a panel's name": (with_one_more(lost, "Lifts", '<span class="note">0</span>'), "('Lifts', '', '0')"),
        "from the walk to the run": (once(still, run, run.replace(">20\u00a0min<", ">0\u00a0min<")), "'Outdoor Run', '0 min'"),
        "from the walk's sessions to the run's": (once(once(page, "<dd>0 sessions</dd>", "<dd>1 session </dd>"),
                                                       "<dd>1 session</dd>", "<dd>0 sessions</dd>"), "'Outdoor Run', '0 sessions'"),
        "into the walk's pace": (once(still, "<dd>5:00 per km</dd>", "<dd>0 min</dd>"), "'Outdoor Run', '0 min'"),
    }
    # Into a fact of its own row: no fact there reads a bare 0, so the page rules find it.
    fact = page_findings("/progress", once(lost, "<dd>80\u00a0kg</dd>", "<dd>0</dd>"), [], user_id)
    assert len(fact) == 1 and "empty_figure" in fact[0]
    for name, (markup, place) in cases.items():
        [finding] = zero_findings("/progress", markup, user_id)
        assert place in finding and "holds 0 true zeros" in finding, (name, finding)
    # From one row to another: lifts logged this week, Weigh-ins still 0, then the two swapped.
    _ok(services.log_lifts(user_id, {"date": "2026-11-09", "sets": [{"exercise": "Back Squat", "weight_kg": 60,
                                                                     "reps": 5}]}, "claude"))
    later = client.get("/progress").text
    assert zero_findings("/progress", later, user_id) == [] and week not in later
    lifted = re.search(r"<span>Lift sessions a week</span> <b>[^<]+</b>", later).group(0)
    swapped = once(once(later, weigh, weigh.replace(">0<", ">1<")), lifted, week)
    [finding] = zero_findings("/progress", swapped, user_id)
    assert "'Lift sessions a week', '0'" in finding and "holds 0 true zeros" in finding


def test_the_weekly_average_is_never_a_true_zero(client, monkeypatch):
    """T6 (rev_b9): one lift session today, a walk in each of the 3 weeks before and no weigh-in. The last 7 days read 1, and
    Lift sessions a week a fraction (0.3 here), which a whole count would show as 0. The average is held by what it shows, so
    a bare 0 there fails."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    user_id = only_user().id
    _ok(services.log_lifts(user_id, {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude"))
    for on in ("2026-11-01", "2026-10-25", "2026-10-18"):  # a week with other training is a 0 of lifting, and counts
        _ok(services.log_cardio(user_id, {"exercise": "Outdoor Walk", "minutes": 30, "date": on}, "claude"))
    sessions = services.get_trends(user_id)["sessions"]
    assert sessions["this_week"] == 1 and 0 < sessions["per_week_4w"] < 0.5
    assert formatting.show(sessions["per_week_4w"], "count") == "0"  # what a whole count would show
    page = client.get("/progress").text
    month, average = signed_in.panel(page, "Last 28 days"), formatting.show(sessions["per_week_4w"], "count_avg")
    assert signed_in.rows(month)["Lift sessions a week"] == average != "0"
    assert signed_in.facts(signed_in.row(month, "Lift sessions a week")) == {"Last 7 days": "1 lift session"}
    assert zero_findings("/progress", page, user_id) == page_findings("/progress", page, [], user_id) == []
    broken = once(page, f"<b>{average}</b>", "<b>0</b>")
    [finding] = zero_findings("/progress", broken, user_id)
    assert "'Lift sessions a week', '0'" in finding and "true zeros" in finding


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_every_zero_on_today_and_progress_is_a_true_one(client, account):
    """The two pages of figures, on each of the sweep's accounts: no place shows a 0 the reads do not hold there."""
    sign_in(client)
    user_id = only_user().id
    ACCOUNTS[account](user_id)
    for address in (f"/day/{today_of(only_user()).isoformat()}", "/progress"):
        page = client.get(address).text
        assert zero_findings(address, page, user_id) == [] and zeros_drawn(page) == zeros_held(user_id, address), address


def test_foods_holds_each_true_zero_to_its_own_column(client):
    """Foods' bare 0s (pass B15): a live food's kcal and its Times logged, counted from list_saved_foods column by
    column, pass only in a cell of their own column in the Saved foods card. Before, the allowance was the page's:
    ("/foods", "td") counted kcal and times logged together, anywhere on the page. A 0 moved into Serving, Grams or the
    Food cell fails, and so does one moved from one column to the other, though the page's count is the same. A 0
    outside the card fails, and a second row of a zero food is more than the read holds."""
    sign_in(client)
    user_id = only_user().id
    _ok(services.save_food(user_id, {"name": "Black coffee", "serving_label": "1 cup", "kcal_per_serving": 0}, "web"))
    roti = _ok(services.save_food(user_id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                                            "grams_per_serving": 40}, "web"))
    _ok(services.log_food(user_id, {"entries": [{"saved_food_id": roti["id"], "servings": 1}]}, "claude"))
    page = client.get("/foods").text
    assert page_findings("/foods", page, [], user_id) == []
    assert [foods_zeros(user_id, "/foods", "td", c) for c in FOODS_ZERO_COLUMNS] == [1, 1]
    assert foods_zeros(user_id, "/foods", "p") == 0
    assert sorted(n for names in foods_cells(page).values() for n in names) == ["Times logged", "kcal"]

    def once(markup: str, old: str, new: str) -> str:
        assert markup.count(old) == 1, old
        return markup.replace(old, new)

    lead, serving = '<td class="lead">', '<td data-label="Serving">'
    kcal, times, grams = ('<td class="num" data-label="kcal">', '<td class="num" data-label="Times logged">',
                          '<td class="num" data-label="Grams (g)">')
    coffee = f"{lead}Black coffee</td>{serving}1 cup</td>{kcal}0</td>{times}0</td>{grams}</td>"
    roti_row = f"{lead}Roti</td>{serving}1 roti</td>{kcal}120</td>{times}1</td>{grams}40</td>"
    assert page.count(coffee) == page.count(roti_row) == 1
    cases = {  # name: (the page, the words its finding must hold)
        "into Grams": (once(page, coffee, coffee.replace(f"{kcal}0</td>{times}0</td>{grams}</td>",
                                                         f"{kcal}5</td>{times}0</td>{grams}0</td>")), "empty_figure"),
        "into Serving": (once(page, coffee, coffee.replace(f"{serving}1 cup</td>{kcal}0</td>",
                                                           f"{serving}0</td>{kcal}5</td>")), "empty_figure"),
        "into the Food cell": (once(page, coffee, coffee.replace(f"{lead}Black coffee</td>{serving}1 cup</td>{kcal}0</td>",
                                                                 f"{lead}0</td>{serving}1 cup</td>{kcal}5</td>")),
                               "empty_figure"),
        "from kcal to Times logged": (once(once(page, coffee, coffee.replace(f"{kcal}0</td>", f"{kcal}5</td>")),
                                           roti_row, roti_row.replace(f"{times}1</td>", f"{times}0</td>")),
                                      "in its saved-foods, Times logged, but the data holds 1 true zeros"),
        "outside the card": (page.replace('<p class="lede">', '<p>0</p><p class="lede">'), "empty_figure"),
        "a second row": (once(page, coffee, coffee + "</tr><tr>" + coffee), "true zeros"),
        # Read by its label as well as its place (the batch after B15): a kcal 0 whose label names another column,
        # and a cell labelled kcal where the Serving column sits, hold none. By place alone both passed.
        "its label another column's": (once(page, coffee, coffee.replace(f"{kcal}0</td>",
                                                                         '<td class="num" data-label="Serving">0</td>')),
                                       "empty_figure"),
        "its label not its place": (once(page, coffee, coffee.replace(f"{serving}1 cup</td>{kcal}0</td>",
                                                                      f"{kcal}0</td>{serving}1 cup</td>")),
                                    "empty_figure"),
    }
    missed = {name: page_findings("/foods", markup, [], user_id) for name, (markup, said) in cases.items()
              if not any(said in f for f in page_findings("/foods", markup, [], user_id))}
    assert not missed, missed
    # A card that never closes holds no place: its two zeros fail.
    close = page.index("</section>", page.index(SAVED_FOODS_CARD)) + len("</section>")
    unclosed = page[:close - len("</section>")] + page[close:]
    assert foods_cells(unclosed) is None
    assert sum("empty_figure" in f for f in page_findings("/foods", unclosed, [], user_id)) == 2
    # A kcal that shows as 0 but is not 0 (rev_b15 M1, ruled in): counted as a true zero where it shows as "0", the
    # rule Today's glance and Progress hold. A 0.4 kcal food never logged shows two 0s, and the page passes.
    _ok(services.save_food(user_id, {"name": "Sugar pinch", "serving_label": "1 pinch", "kcal_per_serving": 0.4}, "web"))
    page = client.get("/foods").text
    assert f"{lead}Sugar pinch</td>{serving}1 pinch</td>{kcal}0</td>{times}0</td>" in page
    live = [f for f in services.list_saved_foods(user_id)["foods"] if f["deleted_at"] is None]
    assert sum(f["kcal_per_serving"] == 0 for f in live) == 1  # what equals 0
    assert [foods_zeros(user_id, "/foods", "td", c) for c in FOODS_ZERO_COLUMNS] == [2, 2]  # what shows as 0
    assert page_findings("/foods", page, [], user_id) == []


# ---------------------------------------------------------------- the landing's exchange (passes B17 and B18)

def _no_break_units(label: str) -> str:
    """A goal's label as a page says it: a no-break space between each number and its unit (section C)."""
    return re.sub(r"(\d) (kg|km|cm|bpm)\b", lambda m: m.group(1) + tr.NBSP + m.group(2), label)


def fixed_day_goals(make_user, monkeypatch) -> tuple[dict, dict]:
    """get_goals and goal_charts, the Goals page's read, for the four-week account (evals/four_weeks.py) on the
    fixed day of tests/test_four_weeks.py: the landing's example exchange and its picture are both of it."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    user = make_user()
    from evals.four_weeks import four_weeks
    assert "error" not in four_weeks(user.id)
    listed, charted = services.get_goals(user.id), services.goal_charts(user.id)
    assert listed["today"] == charted["today"] == "2026-11-10" and len(listed["goals"]) == 3
    return listed, charted


def test_the_landings_exchange_is_the_fixed_day_goals_line_by_line(client, make_user, monkeypatch):
    """The exchange is one constant (web.LANDING_EXCHANGE): get_goals for the four-week account on the fixed day of
    tests/test_four_weeks.py, said by the server's reply rules: one opening line, then three lines a goal, the label and
    date alone, the goal's plan_line as get_goals writes it, the projected date. Rebuilt here from get_goals, it must
    equal the constant character for character."""
    listed, _ = fixed_day_goals(make_user, monkeypatch)
    today = listed["today"]
    rebuilt = [{"label": _no_break_units(g["label"]), "by": formatting.day(g["target_date"], today),
                "plan_line": g["plan_line"], "ahead": g["projected_note"]}
               for g in listed["goals"]]
    held = web.LANDING_EXCHANGE["goals"]
    for want, got in zip(rebuilt, held, strict=True):
        for key in want:
            assert got[key] == want[key], (want["label"], key, got[key], want[key])
        assert set(got) == set(want)
    assert {k: v for k, v in web.LANDING_EXCHANGE.items() if k != "goals"} == {
        "you": "You", "assistant": "Your assistant", "question": "Am I on track for my goals?",
        "opening": "All three goals are on track by projection."}
    # The opening line holds only while every goal's status, the Goals page's By projection tag, is on track.
    assert [g["status"] for g in listed["goals"]] == ["on track"] * 3
    assert web.exchange_answer() == [["All three goals are on track by projection."]] + [
        [f"{g['label']} by {g['by']}.", g["plan_line"], g["ahead"]]
        for g in rebuilt]
    assert not re.search(r"[&<>\"']", "".join(map("".join, web.exchange_answer())))  # nothing an escape would change
