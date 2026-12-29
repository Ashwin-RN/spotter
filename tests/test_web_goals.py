"""Stage 5 on the web: the Goals page and its form, and the Trends card on Progress.

The page tests replace get_goals, goal_charts, get_trends and set_goal with the contract's result shapes, so
they test the pages whatever the services do. A few run the real services end to end.
"""

import html
import json
import re
from datetime import date, timedelta

import pytest
from markupsafe import escape

from app import charts, db, formatting, mcp_schemas, rules, services, signed_in_web, web
from app.models import CallLog
from tests.live import Goal, LiftSession, revision_of
from app.services import context_activity, goals as goal_rules

from . import signed_in
from .test_web import (  # noqa: F401 - fixtures
    FIXED_NOW, SITE, TABS_CSP, TOO_MANY, FakeSeam, calls, client, only_user, post, rows,
    seam, session_of, sign_in, today_of, web_client,
)


# When a goal may be reached, in the shapes goal_charts gives: a range of days with its sentence (numbers), no day and why,
# too few entries, whose sentence is the goal's note too, and reached, which has no day ahead.
BETWEEN = "Going by the entries so far it is most likely reached between Sun 20 Dec and Wed 20 Jan 2027."
NO_DAY = {"projected_date": None, "projected_range": None,
          "projected_note": "Going by the entries so far no day can be given: it is not moving towards the target."}
LIKELY, NOT_LIKELY = "You are likely to reach it by this date.", "You are not likely to reach it by this date."
EARLY, REACHED_IT = "It is too early to say when you will reach it.", "You reached this target."
TOO_FEW = {**NO_DAY, "status": "not enough data",
           **dict.fromkeys(("note", "projected_note"), "A projection needs 4 points in the last 6 weeks.")}
REACHED = {**NO_DAY, "status": "reached", "projected_note": None}


def numbers(goal_id: int, **values) -> dict:
    """One goal-numbers row, the contract's shape, as goal_charts gives it: with the plan line's five fields, path,
    now_basis, line_ended and fit."""
    base = {"goal_id": goal_id, "label": "Back Squat 100 kg", "kind": "lift", "exercise": "Back Squat",
            "measurement_kind": None, "distance_km": None, "unit": "kg", "start_value": 80.0,
            "start_date": "2026-11-01", "direction": "up", "target_value": 100.0, "target_date": "2027-02-02",
            "latest": 85.0, "status": "on track", "needed_per_week": 1.25, "actual_per_week": 2.5,
            "projected_date": "2027-01-04", "projection": None, "note": None,
            "projected_range": {"from": "2026-12-20", "to": "2027-01-20", "days_of_history": 42}, "projected_note": BETWEEN,
            "should_be_today": 82.0, "ahead_by": 3.0, "days_ahead": 14, "vs_plan": "ahead",
            "plan_line": "85 kg now against 82 kg on the plan line today: 3 kg ahead.",
            "path": {"plan": [], "actual": []}, "now_basis": "best_28d", "line_ended": False,
            "fit": {"today": 84.5, "per_day": 15.5 / 55}}
    return {**base, **values}


NOTHING_LOGGED = {"latest": None, "ahead_by": None, "days_ahead": None, "vs_plan": None, "plan_line": None,
                  "now_basis": None, "fit": None}
FOUR = [
    numbers(1),
    numbers(2, label="Body weight 75 kg", kind="bodyweight", exercise=None, start_value=80.4, latest=79.6,
            direction="down", target_value=75.0, needed_per_week=-0.42, actual_per_week=-0.3, status="behind",
            should_be_today=79.0, ahead_by=-0.6, days_ahead=-5, vs_plan="behind", **NO_DAY,
            plan_line="79.6 kg now, from 80.4 kg: 4.6 kg to go by Tue 2 Feb 2027.", now_basis="latest_weigh_in",
            fit={"today": 79.5, "per_day": -0.3 / 7}),
    numbers(3, label="Waist 80 cm", kind="measurement", exercise=None, measurement_kind="waist", unit="cm",
            start_value=88.0, direction="down", target_value=80.0, needed_per_week=None,
            actual_per_week=None, should_be_today=87.2, **TOO_FEW, **NOTHING_LOGGED),
    numbers(4, label="Outdoor Run 5 km in 27:00", kind="cardio_best", exercise="Outdoor Run", distance_km=5.0,
            unit="min", start_value=31.0, latest=29.5, direction="down", target_value=27.0, needed_per_week=-0.5,
            actual_per_week=-0.75, should_be_today=30.2, **REACHED,
            ahead_by=0.7, days_ahead=9, plan_line="29:30 now against 30:12 on the plan line today: 42 seconds ahead.",
            now_basis="latest", fit={"today": 29.25, "per_day": -2.25 / 21}),
]
CLOSED = [{"goal_id": 9, "label": "Bench Press 80 kg", "kind": "lift", "status": "hit",
           "closed_at": "2026-11-05T10:00:00+00:00", "target_value": 80.0, "target_date": "2026-12-01"},
          {"goal_id": 10, "label": "Waist 85 cm", "kind": "measurement", "status": "dropped",
           "closed_at": "2026-11-06T10:00:00+00:00", "target_value": 85.0, "target_date": "2026-12-01"}]


def goals_result(goals=(), closed=()) -> dict:
    return {"today": "2026-11-10", "goals": [{k: v for k, v in g.items() if k != "fit"} for g in goals],
            "closed": list(closed),
            "how": "", "summary": "", "links": {"goals": SITE + "/goals"}}


def charts_result(goals=(), closed=()) -> dict:
    """The open goals with plan line, path, now_basis, line_ended and fit. The closed goals come in the same read."""
    return {"today": "2026-11-10", "goals": list(goals), "closed": list(closed)}


@pytest.fixture
def fake_goals(monkeypatch):
    """fake_goals(goals, closed): goal_charts answers with these, the page's one read (hardening D6), and its calls are
    recorded. get_goals answers with them too, on the same date, for a test that reads it itself."""
    seen = []

    def install(goals=(), closed=()):
        result, charted = goals_result(goals, closed), charts_result(goals, closed)
        monkeypatch.setattr(services, "get_goals", lambda *args: result, raising=False)
        monkeypatch.setattr(services, "goal_charts", lambda *args: seen.append(args) or charted, raising=False)
        return seen

    return install


def set_status(client, goal_id, status: str):
    """Hit, Drop or Reopen as Goals draws them: the status with the goal's revision as it stands, 1 for a goal no row holds."""
    return post(client, f"/goals/{goal_id}/status", status=status, revision=revision_of("goal", int(goal_id)) or 1)


@pytest.fixture
def signed(client):
    sign_in(client)
    return client


SET_GOAL_H2 = '<h2 id="set-goal-title">Set a goal</h2>'
def without_keys(forms: list[dict]) -> list[dict]:
    """Forms as signed_in.sends gives them, each one's key looked at and left out: it is new at each render."""
    assert all(re.fullmatch(r"[\w-]{22}", form["key"]) for form in forms)
    return [{name: value for name, value in form.items() if name != "key"} for form in forms]


def goal_forms(goal_id: int, token: str, *pressed, **more) -> list[dict]:
    """What a goal's buttons send, each (its words, the status it sets)."""
    return [{"button": words, "to": f"post /goals/{goal_id}/status", "csrf_token": token, "status": status, **more}
            for words, status in pressed]


# ---------------------------------------------------------------- the page

def test_goals_with_none_leads_to_the_body_weight_form(signed, fake_goals):
    """With no goal the page draws no form and says no count of any: its one link leads to Body weight's, with its token and
    its kind in hidden fields (the one-kind form, contract line 1667; the old every-field form is gone)."""
    seen = fake_goals()
    r = signed.get("/goals")
    assert r.status_code == 200 and signed_in.panels(r.text) == ["Targets"]
    assert "What are you after?" in r.text and "on track" not in r.text and "Closed goals" not in r.text
    assert [args[0] for args in seen] == [only_user().id]  # one read, goal_charts, the closed goals with it (D6)
    assert 'id="set-goal"' not in r.text
    [link] = [a for a in signed_in.main(r.text).find_all("a") if a.text() == "Add one here"]
    assert link.attrs["href"] == "/goals?kind=bodyweight#set-goal"
    page = signed.get(link.attrs["href"]).text
    form = form_parts(page)
    assert form["hidden"][:2] == [("csrf_token", session_of(signed)["csrf"]), ("kind", "bodyweight")]
    assert [name for name, _ in form["hidden"]] == ["csrf_token", "kind", "key"]  # the form's key, its last field
    assert form["fields"] == FORM_FIELDS["bodyweight"]
    assert '<input id="goal-date" name="target_date" type="date" autocomplete="off" aria-describedby="goal-date-hint">' in page


def test_goals_shows_every_kind_with_its_numbers_and_buttons(signed, fake_goals):
    fake_goals(FOUR, CLOSED)
    page = signed.get("/goals").text
    token = session_of(signed)["csrf"]
    said = {
        1: {"name": "Back Squat 100 kg by 2 Feb", "verdict": "Ahead", "well": True,
            "small": f"Now 85{NB}kg. 15 kg to go.",
            "way": {"says": f"Now 85{NB}kg. It started at 80{NB}kg. The goal is 100{NB}kg.", "mark": True},
            "facts": [("Measured by", "the best estimated max in 28 days"), ("Started at", f"80{NB}kg on 1 Nov"),
                      ("Plan for today", f"82{NB}kg"), ("Pace needed", f"+1.25{NB}kg a week"), ("Pace so far", f"+2.5{NB}kg a week"),
                      ("Likely date", "20 Dec to 20 Jan")],
            "notes": [LIKELY]},
        2: {"name": "Body weight 75 kg by 2 Feb", "verdict": "", "well": False,
            "small": f"Now 79.6{NB}kg. 4.6 kg to go.",
            "way": {"says": f"Now 79.6{NB}kg. It started at 80.4{NB}kg. The goal is 75{NB}kg.", "mark": True},
            "facts": [("Measured by", "the latest weigh-in"), ("Started at", f"80.4{NB}kg on 1 Nov"),
                      ("Plan for today", f"79{NB}kg"), ("Pace needed", f"-0.42{NB}kg a week"), ("Pace so far", f"-0.3{NB}kg a week"),
                      ("Likely date", "Not known yet")],
            "notes": [NOT_LIKELY, ASK]},
        3: {"name": "Waist 80 cm by 2 Feb", "verdict": "Nothing logged yet", "well": False, "small": "",
            "way": {"says": f"Nothing logged yet. From 88{NB}cm to 80{NB}cm.", "mark": True},
            "facts": [("Started at", f"88{NB}cm on 1 Nov"), ("Plan for today", f"87.2{NB}cm"),
                      ("Pace needed", "Not worked out yet"), ("Pace so far", "Not enough data yet"), ("Likely date", "Not known yet")],
            "notes": [EARLY]},
        4: {"name": "Outdoor Run 5 km in 27:00 by 2 Feb", "verdict": "Reached", "well": True, "small": "Now 29:30.",
            "way": {"says": "Now 29:30. It started at 31:00. The goal is 27:00.", "mark": True},
            "facts": [("Measured by", f"the latest 5{NB}km time"), ("Started at", "31:00 on 1 Nov"), ("Plan for today", "30:12"),
                      ("Pace needed", f"-30{NB}seconds a week"), ("Pace so far", f"-45{NB}seconds a week")],
            "notes": [REACHED_IT]},
    }
    shown = {goal_id: signed_in.goal(page, goal_id) for goal_id in said}
    for goal_id, goal in shown.items():
        assert without_keys(goal.pop("forms")) == goal_forms(goal_id, token, ("I reached it", "hit"), ("Drop it", "dropped"))
        assert (goal.pop("path"), goal.pop("ends")) == (None, [])  # a stand-in read with no plan draws no path
    # One is too early to judge, so no "of 4": the line under it names the others.
    assert signed_in.text(signed_in.panel(page, "Your goals")).startswith(
        "Your goals 2 on track 1 is reached. 1 is too early to say. 1 has more to go. Back Squat 100 kg by 2 Feb Ahead Plan ")
    assert closed_rows(page) == [
        ("goal-9", "Bench Press 80 kg", "Reached on 5 Nov", goal_forms(9, token, ("Reopen", "open"))),
        ("goal-10", "Waist 85 cm", "Dropped on 6 Nov", goal_forms(10, token, ("Reopen", "open")))]
    assert page.index('aria-label="Open goals"') < page.index("Closed goals") < page.index("Add one here")
    assert shown == said


def test_goals_with_many(signed, fake_goals):
    fake_goals([numbers(n, label=f"Lift {n} 100 kg") for n in range(1, 41)])
    page = signed.get("/goals").text
    assert all(f"Lift {n} 100 kg" in page for n in range(1, 41))
    assert page.count('name="status" value="hit"') == 40 and page.count('name="status" value="dropped"') == 40


def test_goals_text_is_escaped(signed, fake_goals):
    fake_goals([numbers(1, label="<script>x</script>", path=PATH, status="not enough data",
                        **dict.fromkeys(("note", "projected_note"), "<b>n</b>"))])
    page = signed.get("/goals").text
    assert "<script>x" not in page and "<b>n" not in page and "&lt;script&gt;x" in page and "&amp;lt;" not in page
    goal = signed_in.goal(page, 1)
    assert (goal["name"], goal["notes"]) == ("<script>x</script> by 2 Feb", [EARLY])  # read back as it was typed
    assert goal["path"]["name"].startswith("<script>x</script>. From ")


def test_goals_page_needs_sign_in_and_has_the_sites_2_scripts(client, fake_goals):
    fake_goals(FOUR, CLOSED)
    r = client.get("/goals")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    sign_in(client)
    services.update_settings(only_user().id, {"time_zone": "Asia/Kolkata"}, "web")
    r = client.get("/goals")
    assert r.headers["content-security-policy"] == TABS_CSP and r.text.count("<script") == 2
    assert re.findall(r'<script src="([^"?]+)\?v=[0-9a-f]{12}" defer></script>', r.text) == [
        "/static/site/page.js", "/static/site/tabs.js"]
    assert re.search(r"<[^>]+\son[a-z]+\s*=", r.text, re.I) is None and "style=" not in r.text
    assert '<a class="tab tab-goals" href="/goals" aria-current="page">Goals</a>' in r.text  # in the navigation


def test_the_goals_page_never_reads_get_goals(signed, monkeypatch):
    """Hardening D6: goal_charts is the page's one read, the closed goals with it, so a get_goals failure is never
    seen (it was a 404 page while the page read both)."""
    monkeypatch.setattr(services, "get_goals", lambda *a: {"error": "no_account", "message": "x", "fix": "y"},
                        raising=False)
    r = signed.get("/goals")
    assert r.status_code == 200 and "There is nothing here." not in r.text


# ---------------------------------------------------------------- the new-goal form

@pytest.fixture
def capture_set_goal(monkeypatch):
    """set_goal records what it is sent and answers `answer` (a success by default)."""
    sent = []
    state = {"answer": {"kind": "goal", "id": 1, "goal": {}, "progress": None, "warnings": [], "links": {}}}

    def fake(*args):
        sent.append(args)
        return state["answer"]

    monkeypatch.setattr(services, "set_goal", fake)
    return sent, state


@pytest.mark.parametrize("form, data", [
    ({"kind": "lift", "exercise": "Back Squat", "measurement_kind": "", "distance_km": "", "target_value": "100",
      "target_date": "2027-03-31", "start_value": "", "text": ""},
     {"kind": "lift", "exercise": "Back Squat", "target_value": "100", "target_date": "2027-03-31"}),
    ({"kind": "bodyweight", "exercise": "", "measurement_kind": "", "distance_km": "", "target_value": "75",
      "target_date": "2027-03-31", "start_value": "80.5", "text": "for the wedding"},
     {"kind": "bodyweight", "target_value": "75", "target_date": "2027-03-31", "start_value": "80.5",
      "text": "for the wedding"}),
    ({"kind": "measurement", "exercise": "", "measurement_kind": "waist", "distance_km": "", "target_value": "80",
      "target_date": "2027-03-31", "start_value": "", "text": ""},
     {"kind": "measurement", "measurement_kind": "waist", "target_value": "80", "target_date": "2027-03-31"}),
    ({"kind": "cardio_best", "exercise": "Outdoor Run", "measurement_kind": "", "distance_km": "5",
      "target_value": "28", "target_date": "2027-03-31", "start_value": "", "text": ""},
     {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": "5", "target_value": "28",
      "target_date": "2027-03-31"}),
], ids=["lift", "bodyweight", "measurement", "cardio_best"])
def test_the_form_sends_what_was_filled_in_to_set_goal(signed, capture_set_goal, fake_goals, form, data):
    sent, _ = capture_set_goal
    fake_goals()
    r = post(signed, "/goals", **form)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=goal#top"
    assert sent == [(only_user().id, data, "web")]
    assert calls(only_user().id) == [("set_goal", True, None)]
    assert '<p class="ok">Goal set.</p>' in signed.get(r.headers["location"]).text


def test_the_form_cannot_send_a_goal_id_or_a_status(signed, capture_set_goal):
    sent, _ = capture_set_goal
    post(signed, "/goals", kind="lift", exercise="Back Squat", target_value="100", target_date="2027-03-31",
         goal_id="5", status="hit", user_id="99")
    assert sent[0][1] == {"kind": "lift", "exercise": "Back Squat", "target_value": "100", "target_date": "2027-03-31"}


# ---------------------------------------------------------------- Set a goal: one kind at a time (pass B14)

def form_parts(page: str) -> dict:
    """The Set a goal card as a person meets it: the segments (href, words, current), the form's hidden fields, its
    fields in order (label, tag, name), the top error's lines, each field's error, hint and value, the grey line."""
    from .test_pages_text import parse  # noqa: PLC0415

    [aside] = parse(page).find_all("aside", "set-goal")
    [nav] = aside.find_all("nav", "segments")
    [form] = aside.find_all("form")
    labels = {label.attrs.get("for"): label.text() for label in form.find_all("label")}
    controls = [c for c in form.iter() if c.tag in ("input", "select", "textarea")]
    shown = [c for c in controls if c.attrs.get("type") != "hidden"]
    errors = {p.attrs.get("id"): p.text() for p in form.find_all("p", "error")}

    def value(c):
        if c.tag == "textarea":
            return "".join(t for t in c.children if isinstance(t, str)) or None
        if c.tag == "select":
            return next((o.attrs.get("value") for o in c.find_all("option") if "selected" in o.attrs), None)
        return c.attrs.get("value")

    return {
        "form": (form.attrs.get("method"), form.attrs.get("action"), form.classes),
        "segments": [(a.attrs.get("href"), a.text(), a.attrs.get("aria-current")) for a in nav.find_all("a")],
        "hidden": [(c.attrs.get("name"), c.attrs.get("value")) for c in controls if c.attrs.get("type") == "hidden"],
        "fields": [(labels.get(c.attrs.get("id")), c.tag, c.attrs.get("name")) for c in shown],
        "top": [p.text() for d in form.find_all("div", "error") for p in d.find_all("p")],
        "errors": {c.attrs["name"]: errors.get(f"{c.attrs['id']}-error") for c in shown},
        "invalid": {c.attrs["name"] for c in shown if c.attrs.get("aria-invalid") == "true"},
        "described": {c.attrs["name"]: c.attrs.get("aria-describedby") for c in shown},
        "hints": {p.attrs.get("id"): p.text() for p in form.find_all("p", "hint")},
        "grey": [p.text() for p in form.find_all("p", "small")],
        "values": {c.attrs["name"]: value(c) for c in shown},
        "options": {c.attrs["name"]: [(o.attrs.get("value"), o.text()) for o in c.find_all("option")]
                    for c in shown if c.tag == "select"},
        "buttons": [(b.classes, b.text()) for b in form.find_all("button")],
    }


BY, NOTES = ("Date to reach it by", "input", "target_date"), ("Notes", "textarea", "text")
# Each kind's fields, in order (contract lines 1669 to 1674).
FORM_FIELDS = {
    "bodyweight": [("Target weight (kg)", "input", "target_value"), BY, NOTES],
    "lift": [("Lift", "select", "exercise"), ("Target estimated max (kg)", "input", "target_value"), BY, NOTES],
    "cardio_best": [("Activity", "select", "exercise"), ("Distance (km)", "input", "distance_km"),
                    ("Target time (min)", "input", "target_value"), BY, NOTES],
    "measurement": [("Measurement", "select", "measurement_kind"), ("Target", "input", "target_value"), BY, NOTES],
}
START_LABELS = {"bodyweight": "Where you are now (kg)", "lift": "Where you are now (kg)",
                "cardio_best": "Where you are now (min)", "measurement": "Where you are now"}
SEGMENTS = [("bodyweight", "Body weight"), ("lift", "Lift"), ("cardio_best", "Cardio time"),
            ("measurement", "Measurement"), ("reps", "Reps"), ("distance", "Distance"), ("climb", "Climb"),
            ("times_weight", "Times body weight")]
GREY = "Your goal starts from your last weigh-in."
HINT = "In minutes. 27.5 is 27:30."
NO_DATE = "Leave it empty for no date"
# The Measurement choices, each named by web.kind_with_unit: its word, then its unit in brackets.
MEASURE_CHOICES = [("waist", "Waist (cm)"), ("hips", "Hips (cm)"), ("chest", "Chest (cm)"), ("arm", "Arm (cm)"),
                   ("thigh", "Thigh (cm)"), ("resting_hr", "Resting heart rate (bpm)")]


@pytest.mark.parametrize("address, kind", [
    ("/goals?kind=bodyweight", "bodyweight"), ("/goals?kind=lift", "lift"),
    ("/goals?kind=cardio_best", "cardio_best"), ("/goals?kind=measurement", "measurement"),
    ("/goals?kind=", "bodyweight"), ("/goals?kind=nope", "bodyweight"), ("/goals?kind=Lift", "bodyweight"),
    ("/goals?kind=sessions", "bodyweight"), ("/goals?kind=steps", "bodyweight"),
    ("/goals?kind=%3Cb%3E", "bodyweight"), ("/goals?saved=goal&kind=measurement", "measurement"),
])
def test_the_kinds_are_links_and_the_one_the_address_names_is_current(signed, fake_goals, address, kind):
    """A link for each kind in nav.segments, each to /goals?kind={kind}#set-goal, the current one aria-current="true". An
    empty kind, or one the page does not know, is Body weight; an address that names none draws no form
    (test_goals_with_none_leads_to_the_body_weight_form). The form is the current kind's: its fields and none of another's."""
    fake_goals()
    r = signed.get(address)
    assert r.status_code == 200
    form = form_parts(r.text)
    assert form["segments"] == [(f"/goals?kind={k}#set-goal", words, "true" if k == kind else None)
                                for k, words in SEGMENTS]
    assert ("kind", kind) in form["hidden"] and form["fields"] == FORM_FIELDS[kind]
    assert form["buttons"] == [(["primary"], "Set goal")] and form["top"] == [] and not form["invalid"]
    [nav] = [n for n in signed_in.main(r.text).find_all("nav") if "segments" in n.classes]
    assert nav.attrs["aria-label"] == "Kind of goal"
    assert "<b>" not in "".join(str(value) for _, value in form["hidden"]) and "&lt;b&gt;" not in r.text


@pytest.mark.parametrize("kind", list(FORM_FIELDS))
def test_each_kinds_form_holds_its_fields_in_order_its_empty_choice_and_its_own_lines(signed, fake_goals, kind):
    """Each list's empty choice names its own kind (contract line 1676). The grey line is Body weight's, the hint
    Cardio time's, tied to its input. Where you are now is not drawn on a fresh form."""
    fake_goals()
    form = form_parts(signed.get(f"/goals?kind={kind}").text)
    assert form["fields"] == FORM_FIELDS[kind]
    others = {f for k, fields in FORM_FIELDS.items() if k != kind for _, _, f in fields} - \
        {f for _, _, f in FORM_FIELDS[kind]}
    assert not others & set(form["values"]) and "start_value" not in form["values"]
    # Only the lifts set_goal takes: no hold, carry, sled, band or assisted lift (exercise-list.md, note (bo)).
    lifts = [(e["name"], e["name"]) for e in services.all_exercises("lift")["exercises"]
             if rules.takes_lift_goal(e["name"])]
    names = {n for n, _ in lifts}
    assert {"Back Squat", "Pull-Up", "Dumbbell Bench Press", "Goblet Squat"} <= names
    assert not names & {"Plank", "Farmer's Carry", "Sled Push", "Band Pull-Apart", "Assisted Pull-Up", "Assisted Dip"}
    cardio = [(e["name"], e["name"]) for e in services.all_exercises("cardio")["exercises"]]
    empty = {"lift": ("exercise", [("", "No lift"), *lifts]),
             "cardio_best": ("exercise", [("", "No activity"), *cardio]),
             "measurement": ("measurement_kind", [("", "No measurement"), *MEASURE_CHOICES])}
    assert form["options"] == ({empty[kind][0]: empty[kind][1]} if kind in empty else {})
    assert form["grey"] == ([GREY] if kind == "bodyweight" else [])
    assert form["hints"] == ({"goal-target-hint": HINT} if kind == "cardio_best" else {}) | {"goal-date-hint": NO_DATE}
    assert form["described"]["target_value"] == ("goal-target-hint" if kind == "cardio_best" else None)
    assert "No lift or activity" not in str(form)


def test_the_measurement_choices_are_kind_with_unit_of_each_kind(signed, fake_goals):
    fake_goals()
    form = form_parts(signed.get("/goals?kind=measurement").text)
    assert form["options"]["measurement_kind"][1:] == MEASURE_CHOICES
    assert MEASURE_CHOICES == [(k, web.kind_with_unit(k)) for k in web.GOAL_MEASUREMENTS]


@pytest.fixture
def real_set_goal(monkeypatch):
    """set_goal as it is, each answer recorded: every refusal a test reads is set_goal's own."""
    seen, real = [], services.set_goal

    def spy(*args):
        seen.append(real(*args))
        return seen[-1]

    monkeypatch.setattr(services, "set_goal", spy)
    return seen


def problems(result: dict) -> list[dict]:
    return [e for e in result.get("errors") or [] if isinstance(e, dict)] or [result]


def services_words_shown(page: str, result: dict) -> list[str]:
    """Each message and fix of a refusal that the page shows, escaped or not: none is the answer."""
    said = [result.get("message"), result.get("fix")] + [e.get(k) for e in problems(result) for k in ("message", "fix")]
    return [w for w in said if w and (w in page or html.escape(w) in page)]


def day_after(days: int) -> str:
    return (today_of(only_user()) + timedelta(days=days)).isoformat()


def filled(data: dict) -> dict:
    """A form to post, its BY a day 60 after the person's own today, its TODAY their today, and its FAR the day after
    the latest a goal takes (inputs.md D15)."""
    far = (rules.goal_latest(today_of(only_user())) + timedelta(days=1)).isoformat()
    days = {"BY": day_after(60), "TODAY": day_after(0), "FAR": far}
    return {k: days.get(v, v) for k, v in data.items()}


# Every row of the Set a goal form's error table (web.GOAL_ERROR_WORDS), each driven by a real set_goal refusal
# posted through the form on a new account, nothing logged: (id, the form posted, the refusal's (code, field), the
# form's kind, where the line lands (a field, or "top"), the page's line).
FORM_LIFT = {"kind": "lift", "exercise": "Back Squat", "target_value": "140", "target_date": "BY"}
FORM_RUN = {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": "5", "target_value": "27", "target_date": "BY"}
FORM_WAIST = {"kind": "measurement", "measurement_kind": "waist", "target_value": "80", "target_date": "BY"}
FORM_REPS = {"kind": "reps", "exercise": "Back Squat", "at_weight": "80", "target_value": "10", "target_date": "BY"}
FORM_FAR = {"kind": "distance", "exercise": "Outdoor Run", "distance_km": "10", "target_date": "BY"}
FORM_CLIMB = {"kind": "climb", "scale": "V", "grade": "V6", "target_date": "BY"}
FORM_TIMES = {"kind": "times_weight", "exercise": "Back Squat", "target_value": "2", "target_date": "BY"}
FORM_WEIGHT = {"kind": "bodyweight", "target_value": "75", "target_date": "BY"}
KIND_LINE = ("Choose a kind of goal above: Body weight, Lift, Cardio time, Measurement, Reps, Distance, Climb or Times body "
             "weight.")
# The wrong-way lines (lane B's rewording, rev_b14 M1): true with the start inside its range and at its end.
WRONG_WAY = {"lift": "A lift goal aims above your estimated max now, and this target is not above it.",
             "cardio_best": "A cardio time goal aims below your time now, and this target is not below it."}
# set_goal's own ends: a 5 km time's least is 5 minutes, 60 km/h (inputs.md D16; was TARGETS' 1, any distance)
LIFT_TOP, TIME_LEAST = goal_rules.TARGETS["lift"][1], goal_rules.time_limits(5)[0]
ERROR_ROWS = [
    ("kind missing", {"target_value": "75", "target_date": "BY"}, ("missing_field", "kind"), "bodyweight", "top",
     KIND_LINE),
    ("kind unknown", {**FORM_WEIGHT, "kind": "x"}, ("invalid_field", "kind"), "bodyweight", "top", KIND_LINE),
    ("lift with no lift", {**FORM_LIFT, "exercise": ""}, ("missing_field", "exercise"), "lift", "exercise",
     "Choose a lift from the list."),
    ("lift unknown", {**FORM_LIFT, "exercise": "Squaty"}, ("unknown_exercise", "exercise"), "lift", "exercise",
     "Choose a lift from the list."),
    ("lift given an activity", {**FORM_LIFT, "exercise": "Outdoor Run"}, ("invalid_field", "exercise"), "lift",
     "exercise", "Choose a lift from the list."),
    ("cardio with no activity", {**FORM_RUN, "exercise": ""}, ("missing_field", "exercise"), "cardio_best", "exercise",
     "Choose an activity from the list."),
    ("cardio unknown", {**FORM_RUN, "exercise": "Moonwalk"}, ("unknown_exercise", "exercise"), "cardio_best", "exercise",
     "Choose an activity from the list."),
    ("cardio given a lift", {**FORM_RUN, "exercise": "Back Squat"}, ("invalid_field", "exercise"), "cardio_best",
     "exercise", "Choose an activity from the list."),
    ("no distance", {**FORM_RUN, "distance_km": ""}, ("missing_field", "distance_km"), "cardio_best", "distance_km",
     "Give the distance the time is for, in km."),
    ("distance too far", {**FORM_RUN, "distance_km": "900"}, ("invalid_field", "distance_km"), "cardio_best",
     "distance_km", "Give the distance in km, from 0.1 to 300."),
    ("distance not a number", {**FORM_RUN, "distance_km": "five"}, ("invalid_field", "distance_km"), "cardio_best",
     "distance_km", "Give the distance in km, from 0.1 to 300."),
    # units.md R15: the form draws distance_mi with distances in miles (tests/test_units_pages.py places it under that
    # field). On this kg and km form, which draws distance_km, a distance_mi sent goes at the top.
    ("distance in miles too far", {**{k: v for k, v in FORM_RUN.items() if k != "distance_km"}, "distance_mi": "900"},
     ("invalid_field", "distance_mi"), "cardio_best", "top", "Give the distance in miles, from 0.07 to 186.41."),
    ("no measurement", {**FORM_WAIST, "measurement_kind": ""}, ("missing_field", "measurement_kind"), "measurement",
     "measurement_kind", "Choose a measurement from the list."),
    ("measurement unknown", {**FORM_WAIST, "measurement_kind": "wrist"}, ("invalid_kind", "measurement_kind"),
     "measurement", "measurement_kind", "Choose a measurement from the list."),
    # A daily amount is kept as one, so only its figure is refused, by the range of the thing it is of.
    ("sleep out of range", {**FORM_WAIST, "measurement_kind": "sleep_hours"}, ("invalid_field", "target_value"),
     "measurement", "target_value", "Give a target for your sleep in h, from 0 to 24."),
    ("water out of range", {**FORM_WAIST, "measurement_kind": "water_ml", "target_value": "20001"},
     ("invalid_field", "target_value"), "measurement", "target_value",
     "Give a target for your water in ml, from 0 to 20,000, as a whole number."),
    ("steps out of range", {**FORM_WAIST, "measurement_kind": "steps", "target_value": "200001"},
     ("invalid_field", "target_value"), "measurement", "target_value",
     "Give a target for your steps in steps, from 0 to 200,000, as a whole number."),
    ("weight with no target", {**FORM_WEIGHT, "target_value": ""}, ("missing_field", "target_value"), "bodyweight",
     "target_value", "Give the weight you aim for, in kg."),
    ("lift with no target", {**FORM_LIFT, "target_value": ""}, ("missing_field", "target_value"), "lift", "target_value",
     "Give the estimated max you aim for, in kg."),
    ("cardio with no target", {**FORM_RUN, "target_value": ""}, ("missing_field", "target_value"), "cardio_best",
     "target_value", "Give the time you aim for, in minutes."),
    ("measurement with no target", {**FORM_WAIST, "target_value": ""}, ("missing_field", "target_value"), "measurement",
     "target_value", "Give a target for your waist, in cm."),
    ("weight out of range", {**FORM_WEIGHT, "target_value": "900"}, ("invalid_field", "target_value"), "bodyweight",
     "target_value", "Give the weight you aim for in kg, from 20 to 400."),
    ("lift not a number", {**FORM_LIFT, "target_value": "lots"}, ("invalid_field", "target_value"), "lift",
     "target_value", "Give the estimated max you aim for in kg, more than 0 and at most 666.67."),
    ("cardio out of range", {**FORM_RUN, "target_value": "700"}, ("invalid_field", "target_value"), "cardio_best",
     "target_value", "Give the time you aim for in minutes, from 5 to 600."),  # inputs.md D16: 5 km
    ("waist out of range", {**FORM_WAIST, "target_value": "20"}, ("invalid_field", "target_value"), "measurement",
     "target_value", "Give a target for your waist in cm, from 30 to 300."),
    ("heart rate not whole", {**FORM_WAIST, "measurement_kind": "resting_hr", "target_value": "52.5"},
     ("invalid_field", "target_value"), "measurement", "target_value",
     "Give a target for your resting heart rate in bpm, from 20 to 250, as a whole number."),
    ("lift below the start", {**FORM_LIFT, "target_value": "90", "start_value": "100"}, ("wrong_direction", "target_value"),
     "lift", "target_value", WRONG_WAY["lift"]),
    # The start at the top of the lift's range: no higher target can be set, and the line asks for none.
    ("lift at the top of its range", {**FORM_LIFT, "target_value": "600", "start_value": str(LIFT_TOP)},
     ("wrong_direction", "target_value"), "lift", "target_value", WRONG_WAY["lift"]),
    ("cardio slower than the start", {**FORM_RUN, "target_value": "35", "start_value": "30"},
     ("wrong_direction", "target_value"), "cardio_best", "target_value", WRONG_WAY["cardio_best"]),
    # The start at the bottom of a cardio time's range: no faster time can be set, and the line asks for none.
    ("cardio at the bottom of its range", {**FORM_RUN, "target_value": str(TIME_LEAST), "start_value": str(TIME_LEAST)},
     ("wrong_direction", "target_value"), "cardio_best", "target_value", WRONG_WAY["cardio_best"]),
    ("weight at the start", {**FORM_WEIGHT, "target_value": "80", "start_value": "80"}, ("target_is_start", "target_value"),
     "bodyweight", "target_value", "That target is where you are now: give one above or below it."),
    ("waist at the start", {**FORM_WAIST, "target_value": "88", "start_value": "88"}, ("target_is_start", "target_value"),
     "measurement", "target_value", "That target is where you are now: give one above or below it."),
    ("not a date", {**FORM_LIFT, "target_date": "31/12/2027"}, ("invalid_date", "target_date"), "lift", "target_date",
     "That is not a day: choose one after today."),
    ("today", {**FORM_RUN, "target_date": "TODAY"}, ("date_not_in_future", "target_date"), "cardio_best", "target_date",
     "Choose a day after today."),
    ("too far", {**FORM_WEIGHT, "target_date": "FAR"}, ("date_too_far", "target_date"), "bodyweight", "target_date",
     "Choose a day at most 5 years from today."),  # inputs.md D15
    ("weight start not a number", {**FORM_WEIGHT, "start_value": "eighty"}, ("invalid_field", "start_value"), "bodyweight",
     "start_value", "Give your weight now in kg, from 20 to 400."),
    ("lift start out of range", {**FORM_LIFT, "start_value": "0"}, ("invalid_field", "start_value"), "lift",
     "start_value", "Give your estimated max now in kg, more than 0 and at most 666.67."),
    ("cardio start out of range", {**FORM_RUN, "start_value": "0.5"}, ("invalid_field", "start_value"), "cardio_best",
     "start_value", "Give your time now in minutes, from 5 to 600."),  # inputs.md D16: 5 km
    ("arm start out of range", {**FORM_WAIST, "measurement_kind": "arm", "target_value": "38", "start_value": "5"},
     ("invalid_field", "start_value"), "measurement", "start_value",
     "Give your arm measurement now, in cm, from 10 to 100."),
    ("heart rate start not whole", {**FORM_WAIST, "measurement_kind": "resting_hr", "target_value": "52",
                                    "start_value": "60.5"},
     ("invalid_field", "start_value"), "measurement", "start_value",
     "Give your resting heart rate measurement now, in bpm, from 20 to 250, as a whole number."),
    ("notes too long", {**FORM_WEIGHT, "text": "x" * 2001}, ("invalid_field", "text"), "bodyweight", "text",
     "Keep the notes to 2,000 characters or fewer, in plain text."),
    ("notes with a control character", {**FORM_LIFT, "text": "a\x01b"}, ("invalid_field", "text"), "lift", "text",
     "Keep the notes to 2,000 characters or fewer, in plain text."),
    # The four kinds of contract figures-phase-2, 2j.
    ("reps with no exercise", {**FORM_REPS, "exercise": ""},
     ("missing_field", "exercise"), "reps", "exercise",
     "Choose a lift from the list."),
    ("reps of an exercise unknown", {**FORM_REPS, "exercise": "Moonwalk"},
     ("unknown_exercise", "exercise"), "reps", "exercise",
     "Choose a lift from the list."),
    ("reps of the other sort of exercise", {**FORM_REPS, "exercise": "Outdoor Run"},
     ("invalid_field", "exercise"), "reps", "exercise",
     "Choose a lift from the list."),
    ("times weight with no exercise", {**FORM_TIMES, "exercise": ""},
     ("missing_field", "exercise"), "times_weight", "exercise",
     "Choose a lift from the list."),
    ("times weight of an exercise unknown", {**FORM_TIMES, "exercise": "Moonwalk"},
     ("unknown_exercise", "exercise"), "times_weight", "exercise",
     "Choose a lift from the list."),
    ("times weight of the other sort of exercise", {**FORM_TIMES, "exercise": "Outdoor Run"},
     ("invalid_field", "exercise"), "times_weight", "exercise",
     "Choose a lift from the list."),
    ("distance with no exercise", {**FORM_FAR, "exercise": ""},
     ("missing_field", "exercise"), "distance", "exercise",
     "Choose an activity from the list."),
    ("distance of an exercise unknown", {**FORM_FAR, "exercise": "Moonwalk"},
     ("unknown_exercise", "exercise"), "distance", "exercise",
     "Choose an activity from the list."),
    ("distance of the other sort of exercise", {**FORM_FAR, "exercise": "Back Squat"},
     ("invalid_field", "exercise"), "distance", "exercise",
     "Choose an activity from the list."),
    ("reps with no target", {**FORM_REPS, "target_value": ""},
     ("missing_field", "target_value"), "reps", "target_value",
     "Give reps as a whole number, 1 to 100."),
    ("reps not whole", {**FORM_REPS, "target_value": "8.5"},
     ("invalid_field", "target_value"), "reps", "target_value",
     "Give reps as a whole number, 1 to 100."),
    ("reps start out of range", {**FORM_REPS, "start_value": "900"},
     ("invalid_field", "start_value"), "reps", "start_value",
     "Give reps as a whole number, 1 to 100."),
    ("reps under the start", {**FORM_REPS, "start_value": "12"},
     ("wrong_direction", "target_value"), "reps", "target_value",
     "A reps goal aims above the most you do now, and this target is not above it."),
    ("reps with no weight", {**FORM_REPS, "at_weight": ""},
     ("missing_field", "at_weight"), "reps", "at_weight",
     "Give the weight the reps are at."),
    ("reps at no weight there is", {**FORM_REPS, "at_weight": "5000"},
     ("invalid_field", "at_weight"), "reps", "at_weight",
     "Give a weight this lift takes, or leave it empty for a lift done with none added."),
    ("times with no target", {**FORM_TIMES, "target_value": ""},
     ("missing_field", "target_value"), "times_weight", "target_value",
     "Give how many times your body weight, more than 0 and at most 10."),
    ("times out of range", {**FORM_TIMES, "target_value": "40"},
     ("invalid_field", "target_value"), "times_weight", "target_value",
     "Give how many times your body weight, more than 0 and at most 10."),
    ("times start out of range", {**FORM_TIMES, "start_value": "40"},
     ("invalid_field", "start_value"), "times_weight", "start_value",
     "Give how many times your body weight, more than 0 and at most 10."),
    ("times under the start", {**FORM_TIMES, "start_value": "3"},
     ("wrong_direction", "target_value"), "times_weight", "target_value",
     "This goal aims above where you are now, and this target is not above it."),
    ("a run of no distance", {**FORM_FAR, "distance_km": ""},
     ("missing_field", "distance_km"), "distance", "distance_km",
     "Give the distance you aim for, in km."),
    ("a run start out of range", {**FORM_FAR, "start_value": "900"},
     ("invalid_field", "start_value"), "distance", "start_value",
     "Give the longest you can go now, as a distance."),
    ("a run under the start", {**FORM_FAR, "start_value": "30"},
     ("wrong_direction", "target_value"), "distance", "top",
     "A distance goal aims above your longest session now, and this target is not above it."),
    ("climb with no scale", {**FORM_CLIMB, "scale": ""},
     ("missing_field", "scale"), "climb", "scale",
     "Choose a scale from the list."),
    ("climb in a scale unknown", {**FORM_CLIMB, "scale": "Moon"},
     ("invalid_field", "scale"), "climb", "scale",
     "Choose a scale from the list."),
    ("climb with no grade", {**FORM_CLIMB, "grade": ""},
     ("missing_field", "grade"), "climb", "grade",
     "Give the grade you aim for, such as V6 or 6c+."),
    ("climb of a grade that is none", {**FORM_CLIMB, "grade": "9z"},
     ("invalid_field", "grade"), "climb", "grade",
     "That is not a grade of this scale: give it as the scale writes it."),
]
FREE_TEXT = ("text",)  # the form's one free-text field, drawn back as a textarea's text
FIELD_IDS = {"exercise": "goal-exercise", "measurement_kind": "goal-measurement", "distance_km": "goal-distance",
             "target_value": "goal-target", "target_date": "goal-date", "start_value": "goal-start",
             "text": "goal-text", "at_weight": "goal-weight", "scale": "goal-scale", "grade": "goal-grade"}


@pytest.mark.parametrize("data, key, kind, where, line", [row[1:] for row in ERROR_ROWS],
                         ids=[row[0] for row in ERROR_ROWS])
def test_each_refusal_shows_the_pages_own_line_under_its_field(signed, real_set_goal, data, key, kind, where, line):
    """A real set_goal refusal, placed by its error code and its field: the page's own line under that field, tied
    to its input, or at the top of the form when the form draws no such field. None of the service's words show.
    The form comes back with the posted kind and what was typed. The refused post is logged as a set_goal call
    with its code. Every rule a page keeps, the check that it never says Claude among them, reads this render: so
    every line of the table is read by them, not only the sweeps' sample."""
    from .test_pages_text import entered_notes, entered_text, names_of, page_findings, step_4_findings  # noqa: PLC0415

    r = post(signed, "/goals", **filled(data))
    assert r.status_code == 400
    [result] = real_set_goal
    assert [(e["error"], e.get("field")) for e in problems(result)] == [key]
    uid = only_user().id
    assert calls(uid) == [("set_goal", False, key[0])]
    # What the person typed as free text is theirs, as entered_text is: the notes, the one field the page shows back
    # as text (a textarea). A select's value, a figure and a date are never masked (rev_b14 T-3): before, every
    # posted value was, short ones like "0" and list values like "waist" among them.
    typed = [v for f, v in filled(data).items() if f in FREE_TEXT and v]
    assert set(typed) <= {v for v in filled(data).values() if v}  # never more than before: nothing caught passes
    assert page_findings("/goals", r.text, entered_text(uid) + typed, uid, route="/goals") == []
    assert step_4_findings("/goals", r.text, names_of(uid), entered_notes(uid), route="/goals") == []
    form = form_parts(r.text)
    assert ("kind", kind) in form["hidden"]
    assert [words for _, words, current in form["segments"] if current] == [dict(SEGMENTS)[kind]]
    if where == "top":
        assert form["top"] == [line] and not any(form["errors"].values()) and not form["invalid"]
    else:
        assert form["errors"][where] == line and form["top"] == []
        assert form["invalid"] == {where} and {f for f, e in form["errors"].items() if e} == {where}
        assert f"{FIELD_IDS[where]}-error" in form["described"][where].split()
    assert services_words_shown(r.text, result) == []
    choices = {f: {v for v, _ in o} for f, o in form["options"].items()}
    kept = {f: v for f, v in filled(data).items() if f in form["values"]}
    assert {f: form["values"][f] for f in kept} == \
        {f: v if v and (f not in choices or v in choices[f]) else None for f, v in kept.items()}
    assert rows(Goal, only_user().id) == []


def test_the_rows_drive_every_line_of_the_table_and_no_other():
    """Each (code, field) of web.GOAL_ERROR_WORDS, and each kind of a line that differs by kind, is driven by a row
    above: no line goes unproved, and no row lands on a line the table lacks."""
    driven = {(key, kind) for _, _, key, kind, _, _ in ERROR_ROWS}
    logged_first = {("too_many_goals", None)}  # it has a test of its own
    assert {key for key, _ in driven} | logged_first == set(web.GOAL_ERROR_WORDS)
    by_kind = {(key, kind) for key, words in web.GOAL_ERROR_WORDS.items() if isinstance(words, dict) for kind in words}
    assert {(key, kind) for key, kind in driven if isinstance(web.GOAL_ERROR_WORDS[key], dict)} == by_kind


def test_a_grade_done_already_is_set_and_stands_as_reached(signed, real_set_goal):
    """It is no refusal: the goal is kept, and its row says that it is reached and the grade that did it."""
    uid = only_user().id
    context_activity.record_climb(uid, on=today_of(only_user()), scale="V", grade="V7", attempts=1, completed=True, key="climb-0001",
                                  approved=True)
    r = post(signed, "/goals", **filled(FORM_CLIMB))
    assert (r.status_code, r.headers["location"]) == (303, SITE + "/goals?saved=goal#top")
    assert "error" not in real_set_goal[0]
    page, today = signed.get("/goals").text, today_of(only_user())
    goal = signed_in.goal(page, real_set_goal[0]["id"])
    by = formatting.on_day(today + timedelta(days=60), today)
    assert (goal["name"], goal["verdict"], goal["well"], goal["small"]) == (f"Climb V6 by {by}", "Reached", True, "Now V7.")
    assert goal["notes"] == [REACHED_IT]
    assert signed_in.text(signed_in.panel(page, "Your goals")).startswith("Your goals 1 of 1 reached ")


# Each measurement the form's list offers: (its kind, a target inside its range, the line of a start out of range). The line names
# it as a measurement, one form for every kind (rev_b14 R3 V1: "No hips is logged yet", "where your hips is now").
MEASUREMENT_START_LINES = {
    "waist": ("80", "Give your waist measurement now, in cm, from 30 to 300."),
    "hips": ("95", "Give your hips measurement now, in cm, from 30 to 300."),
    "chest": ("100", "Give your chest measurement now, in cm, from 30 to 300."),
    "arm": ("38", "Give your arm measurement now, in cm, from 10 to 100."),
    "thigh": ("60", "Give your thigh measurement now, in cm, from 20 to 150."),
    "resting_hr": ("52", "Give your resting heart rate measurement now, in bpm, from 20 to 250, as a whole number."),
}


@pytest.mark.parametrize("what", sorted(MEASUREMENT_START_LINES))
def test_each_measurements_start_lines_name_it_as_a_measurement(signed, real_set_goal, what):
    """Where you are now's line for every measurement the form offers, a real set_goal refusal posted through the form."""
    assert sorted(MEASUREMENT_START_LINES) == sorted(web.GOAL_MEASUREMENTS)
    target, line = MEASUREMENT_START_LINES[what]
    r = post(signed, "/goals", **filled({**FORM_WAIST, "measurement_kind": what, "target_value": target, "start_value": "5"}))
    assert r.status_code == 400
    [result] = real_set_goal
    assert [(e["error"], e.get("field")) for e in problems(result)] == [("invalid_field", "start_value")], what
    parts = form_parts(r.text)
    assert parts["errors"]["start_value"] == line and parts["top"] == [], what
    assert services_words_shown(r.text, result) == []


@pytest.mark.parametrize("sent, of, value, panel, said", [
    ({**FORM_WAIST, "measurement_kind": "sleep_hours", "target_value": "8"}, "sleep", 8, "Daily targets", "Sleep 8 h"),
    ({**FORM_WAIST, "measurement_kind": "water_ml", "target_value": "2000"}, "water", 2000, "Daily targets", "Water 2,000 ml"),
    ({**FORM_WAIST, "measurement_kind": "steps", "target_value": "9000"}, "steps", 9000, "Daily targets", "Steps 9,000"),
    ({**FORM_WEIGHT, "kind": "sessions", "target_value": "4"}, "workouts", 4, "Last 7 days", "Lift sessions Target 4"),
], ids=["sleep", "water", "steps", "workouts"])
def test_an_amount_of_a_day_or_a_week_sent_through_the_form_is_kept_as_one_and_is_no_goal(
        signed, real_set_goal, sent, of, value, panel, said):
    """One way in: nothing is refused for being an amount. It has no date, which the page says, and it stands with the other
    amounts and in no row of the goals."""
    r = post(signed, "/goals", **filled(sent))
    [result] = real_set_goal
    assert r.status_code == 303 and "error" not in result and "goal" not in result
    assert (result["amount"]["of"], result["amount"]["value"], result["amount"]["was"]) == (of, value, None)
    page = signed.get(r.headers["location"]).text
    assert re.findall(r'<p class="notice goal-note">(.*?)</p>', page) == ["Fields this kind of goal does not use were left out."]
    assert said in signed_in.text(signed_in.panel(page, panel))
    assert not signed_in.main(page).find_all("details", "goal") and "No open goals." in signed_in.text(signed_in.main(page))
    assert services.goal_charts(only_user().id)["goals"] == []


def test_three_problems_at_once_each_go_under_their_own_field(signed, real_set_goal):
    r = post(signed, "/goals", **filled({**FORM_LIFT, "exercise": "", "target_value": "lots", "target_date": "TODAY"}))
    [result] = real_set_goal
    assert [(e["error"], e["field"]) for e in problems(result)] == [
        ("missing_field", "exercise"), ("invalid_field", "target_value"), ("date_not_in_future", "target_date")]
    form = form_parts(r.text)
    assert {f: e for f, e in form["errors"].items() if e} == {
        "exercise": "Choose a lift from the list.",
        "target_value": "Give the estimated max you aim for in kg, more than 0 and at most 666.67.",
        "target_date": "Choose a day after today."}
    assert form["invalid"] == {"exercise", "target_value", "target_date"} and form["top"] == []
    assert services_words_shown(r.text, result) == []


def test_a_refusal_the_table_does_not_know_shows_one_general_line_at_the_top(signed, monkeypatch):
    """Real set_goal refusals the form cannot reach, made by handing set_goal what the form never sends: invalid_by,
    which names no field, and a status on a new goal, a field the table has no line for. Each shows the one general
    line at the top and nothing of the service's. Beside a known problem, that one keeps its own line."""
    real, seen = services.set_goal, []
    for change, known in (({"by": "api"}, None), ({"status": "won"}, None),
                          ({"status": "hit", "target_value": "lots"}, "target_value")):
        def odd(user_id, data, by, change=change):
            seen.append(real(user_id, {**data, **{k: v for k, v in change.items() if k != "by"}},
                             change.get("by", by)))
            return seen[-1]

        monkeypatch.setattr(services, "set_goal", odd)
        r = post(signed, "/goals", **filled(FORM_LIFT))
        result = seen[-1]
        assert r.status_code == 400 and result.get("error"), result
        assert any(web.goal_error_words(e, "lift") is None for e in problems(result)), result
        form = form_parts(r.text)
        assert form["top"] == [web.GOAL_ERROR_GENERAL] == ["That goal was not set. Check each field and try again."]
        assert {f for f, e in form["errors"].items() if e} == ({known} if known else set())
        assert services_words_shown(r.text, result) == []
    assert [[(e["error"], e.get("field")) for e in problems(r)] for r in seen] == [
        [("invalid_by", None)], [("invalid_field", "status")],
        [("invalid_field", "status"), ("invalid_field", "target_value")]]


# Every refusal set_goal can build, read from app/services/goals.py: (function, how it is built, the field it names).
# A rules.error call, or a dict literal with an "error" key, gives its code. "<_at>" wraps a refusal built
# elsewhere, "<dict>" is a dict literal that sets the field of one. "<name>" is a call to a function of app outside
# goals.py that can build a refusal: its codes are read from its own source, through every function of app it calls
# (OUTSIDE_CODES). A call whose refusal is unpacked into _, or cut off by [0], drops it, so it is no site. A field
# passed through a name is read for each value the name can take, each its own site: a for loop's tuple, a
# parameter's argument at every call, a name set from a call of goals.py. Each is answered by the table's lines
# (their keys) or by why the form never reaches it. A refusal set_goal gains makes the read differ from this table,
# so it cannot go unseen: give it a line in web.GOAL_ERROR_WORDS, or say here why the form never reaches it. Which
# kinds can reach a line is not in the source: the sweep test
# test_each_kinds_form_through_real_set_goal_meets_no_refusal_without_a_line drives the service for that.
NOT_FROM_THE_FORM = "not from the form"
NO_GOAL_ID = NOT_FROM_THE_FORM + ": the form sends no goal_id"
NO_AIM = NOT_FROM_THE_FORM + ": the form sends no aim, low or high"  # figures-phase-3.md, 3h
SERVICE_REFUSALS = {
    ("too_many_goals", "too_many_goals", None): [("too_many_goals", None)],
    ("_value", "<in_range>", None): [("invalid_field", "target_value"), ("invalid_field", "start_value")],
    ("_value", "<_at>", "target_value"): [("invalid_field", "target_value")],
    ("_value", "<_at>", "start_value"): [("invalid_field", "start_value")],
    ("_value", "invalid_field", "target_value"): [("invalid_field", "target_value")],
    ("_value", "invalid_field", "start_value"): [("invalid_field", "start_value")],
    ("_future_date", "invalid_date", "target_date"): [("invalid_date", "target_date")],
    ("_future_date", "date_not_in_future", "target_date"): [("date_not_in_future", "target_date")],
    ("_future_date", "date_too_far", "target_date"): [("date_too_far", "target_date")],  # inputs.md D15
    ("_kind_error", "invalid_field", "kind"): [("invalid_field", "kind")],
    ("_kind_error", "missing_field", "kind"): [("missing_field", "kind")],
    ("_measurement_kind", "missing_field", "measurement_kind"): [("missing_field", "measurement_kind")],
    ("_measurement_kind", "invalid_kind", "measurement_kind"): [("invalid_kind", "measurement_kind")],
    ("_wrong_kind", "invalid_field", "exercise"): [("invalid_field", "exercise")],
    # exercise-list.md R10: a hold, a carry or a sled, and since its note of 2026-11-20 a band or an assisted lift,
    # refused for a lift goal, answered by the same line.
    ("_lift", "invalid_field", "exercise"): [("invalid_field", "exercise")],
    ("_lift", "<_at>", "exercise"): [("unknown_exercise", "exercise")],
    ("_lift", "<unknown_exercise>", None): [("unknown_exercise", "exercise")],
    # exercise-list.md note (bp): a plain word with two or more of its lifts logged. The picker sends a listed name.
    ("_lift", "<goal_lift>", None): NOT_FROM_THE_FORM + ": the lift picker sends a listed name, never a plain word",
    ("_identity", "<match_cardio>", None): [("missing_field", "exercise"), ("unknown_exercise", "exercise")],
    ("_identity", "<dict>", "exercise"): [("missing_field", "exercise")],  # match_cardio's missing_field, renamed
    ("_identity", "missing_field", "exercise"): [("missing_field", "exercise")],
    ("_identity", "<_at>", "exercise"): [("unknown_exercise", "exercise")],
    ("_distance", "<in_range>", None): [("invalid_field", "distance_km")],
    ("_distance", "missing_field", "distance_km"): [("missing_field", "distance_km")],
    ("_distance", "<_at>", "distance_km"): [("invalid_field", "distance_km")],
    # Units (units.md R12, R15): the form draws distance_km or distance_mi, by the person's units, and weight_unit lb as
    # a hidden field with weights in lb. Both of a pair, or another unit, it never sends.
    ("_distance", "<one_of>", None): NOT_FROM_THE_FORM + ": the form draws distance_km or distance_mi, never both",
    ("_distance", "<_at>", "distance_mi"): [("invalid_field", "distance_mi")],
    ("_weight_unit", "invalid_unit", "weight_unit"): NOT_FROM_THE_FORM + ": the form's hidden weight_unit is lb alone",
    ("_weight_of", "missing_field", "at_weight"): [("missing_field", "at_weight")],
    ("_weight_of", "invalid_field", "at_weight"): [("invalid_field", "at_weight")],
    ("_weight_of", "<in_range>", None): [("invalid_field", "at_weight")],
    ("_weight_of", "<_at>", "at_weight"): [("invalid_field", "at_weight")],
    ("_grade_of", "missing_field", "scale"): [("missing_field", "scale")],
    ("_grade_of", "missing_field", "grade"): [("missing_field", "grade")],
    ("_grade_of", "invalid_field", "scale"): [("invalid_field", "scale")],
    ("_grade_of", "invalid_field", "grade"): [("invalid_field", "grade")],
    ("set_goal", "cannot_change_kind", "<?>"): NO_GOAL_ID,  # at_weight, scale or grade
    ("_wrong_way", "wrong_direction", "target_value"): [("wrong_direction", "target_value")],
    # An amount of a day or a week: its value out of range, or none given.
    ("set_goal", "<amount>", None): [("invalid_field", "target_value"), ("missing_field", "target_value")],
    ("set_goal", "<amount_of>", None): NOT_FROM_THE_FORM + ": the form sends no amount_of",
    ("set_goal", "<words>", None): NOT_FROM_THE_FORM + ": the form always sends a kind, so its notes are a goal's",
    ("set_goal", "<check_data>", None): NOT_FROM_THE_FORM + ": the web always sends an object",
    ("set_goal", "<check_by>", None): NOT_FROM_THE_FORM + ": the web always sends by web",
    ("set_goal", "<check_write_limit>", None): NOT_FROM_THE_FORM + ": the too many writes page answers it",
    ("set_goal", "<no_account>", None): NOT_FROM_THE_FORM + ": the page needs a signed-in person",
    ("set_goal", "<text>", None): [("invalid_field", "text")],
    ("set_goal", "<_at>", "text"): [("invalid_field", "text")],
    ("set_goal", "invalid_field", "status"): NOT_FROM_THE_FORM + ": the form sends no status",
    ("set_goal", "<not_found>", None): NO_GOAL_ID,
    ("set_goal", "nothing_to_change", None): NO_GOAL_ID,
    ("set_goal", "cannot_change_kind", "kind"): NO_GOAL_ID,
    ("set_goal", "cannot_change_kind", "amount_of"): NO_GOAL_ID,
    ("set_goal", "cannot_change_kind", "exercise"): NO_GOAL_ID,
    ("set_goal", "cannot_change_kind", "measurement_kind"): NO_GOAL_ID,
    ("set_goal", "cannot_change_kind", "distance_km"): NO_GOAL_ID,
    ("set_goal", "cannot_change_kind", "distance_mi"): NO_GOAL_ID,
    ("set_goal", "missing_field", "target_value"): [("missing_field", "target_value")],
    ("set_goal", "target_is_start", "target_value"): [("target_is_start", "target_value")],
    ("_aim", "invalid_field", "aim"): NO_AIM,
    ("_way", "invalid_field", "direction"): NOT_FROM_THE_FORM + ": the form sends no direction",
    ("_value", "<_at>", "<?>"): NO_AIM,  # low or high, as is each "<?>" here
    ("_value", "invalid_field", "<?>"): NO_AIM,
    ("_limits_sent", "invalid_field", "<?>"): NO_AIM,
    ("_limits_sent", "missing_field", "<?>"): NO_AIM,
    ("_limits_sent", "invalid_field", "low"): NO_AIM,
    ("_limits_sent", "<dict>", "<?>"): NO_AIM,
    ("_ask_limit", "ask_limit", "<?>"): NO_AIM,
    ("_ask_limit", "missing_field", "<?>"): NO_AIM,
    ("get_goals", "<no_account>", None): NOT_FROM_THE_FORM + ": get_goals, not set_goal",
    ("goal_charts", "<no_account>", None): NOT_FROM_THE_FORM + ": goal_charts, not set_goal",
}
# How many times each is built, where more than once: a second copy of one is a new refusal too.
SERVICE_REFUSAL_COUNTS = {("set_goal", "<amount>", None): 2,  # one named by its thing, and one by its goal_id
                          ("_distance", "<_at>", "distance_km"): 2,  # units.md R6: one_of's both, and the range
                          ("_wrong_way", "wrong_direction", "target_value"): 2,
                          ("set_goal", "invalid_field", "status"): 3,  # and hit, of a goal with limits
                          ("_limits_sent", "invalid_field", "<?>"): 3,
                          ("_lift", "invalid_field", "exercise"): 2}  # R10, and a band or help (2026-11-20)
# The codes each function of app outside goals.py that set_goal's module calls can build, read from its source.
OUTSIDE_CODES = {"check_by": {"invalid_by"}, "check_data": {"invalid_field"}, "check_write_limit": {"too_many_writes"},
                 "in_range": {"invalid_field"}, "match_cardio": {"missing_field", "unknown_exercise"},
                 "no_account": {"no_account"}, "not_found": {"not_found"}, "text": {"invalid_field"},
                 "unknown_exercise": {"unknown_exercise"}, "match_kind": {"invalid_kind"},
                 "one_of": {"invalid_field", "missing_field"},  # units.md R6: the pair's check
                 "goal_lift": {"pick_lift"},  # exercise-list.md note (bp)
                 "amount": {"invalid_field", "missing_field"}, "amount_of": {"invalid_field"},
                 "words": {"invalid_date", "invalid_field", "missing_field", "no_account", "not_allowed", "not_found",
                           "time_zone_not_set", "too_many_writes"}}  # a note's own, as it is saved


def _named(node):
    import ast  # noqa: PLC0415

    if node is None:
        return None
    return node.value if isinstance(node, ast.Constant) else f"<{node.id}>" if isinstance(node, ast.Name) else "<?>"


def _resolve(node, scope: dict):
    """What a called name or dotted name is in a module's scope, or None."""
    import ast  # noqa: PLC0415

    if isinstance(node, ast.Name):
        return scope.get(node.id)
    if isinstance(node, ast.Attribute):
        owner = _resolve(node.value, scope)
        return getattr(owner, node.attr, None) if owner is not None else None
    return None


def codes_built(fn, seen: set | None = None) -> set:
    """Every error code a function of app can build, read from its source: each rules.error call's code, each dict
    literal's or dict() call's "error", and those of every function of app it calls."""
    import ast  # noqa: PLC0415
    import inspect  # noqa: PLC0415
    import textwrap  # noqa: PLC0415

    seen = set() if seen is None else seen
    if fn in seen:
        return set()
    seen.add(fn)
    out = set()
    for node in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(fn)))):
        if isinstance(node, ast.Dict):
            out |= {_named(v) for k, v in zip(node.keys, node.values)
                    if isinstance(k, ast.Constant) and k.value == "error"}
        elif isinstance(node, ast.Call):
            target = _resolve(node.func, fn.__globals__)
            if target is rules.error:
                out.add(_named(node.args[0]) if node.args else "<?>")
            elif target is dict:
                out |= {_named(k.value) for k in node.keywords if k.arg == "error"}
            elif inspect.isfunction(target) and target.__module__.startswith("app."):
                out |= codes_built(target, seen)
    return out


def service_refusals() -> tuple[dict[tuple, int], dict[str, set]]:
    """Each refusal app/services/goals.py builds, named as SERVICE_REFUSALS names it, and how many times; and the
    codes each outside function it calls can build, by "<name>"."""
    import ast  # noqa: PLC0415
    import inspect  # noqa: PLC0415
    from collections import Counter  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    tree = ast.parse((Path(__file__).parents[1] / "app" / "services" / "goals.py").read_text(encoding="utf-8"))
    scope = vars(goal_rules)
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}

    def dropped(call) -> bool:
        """The refusal a call gives is thrown away: `hit, _ = f(...)` or `f(...)[0]`."""
        up = parents.get(call)
        if isinstance(up, ast.Subscript) and up.value is call:
            return isinstance(up.slice, ast.Constant) and up.slice.value == 0
        return isinstance(up, ast.Assign) and up.value is call and len(up.targets) == 1 and \
            isinstance(up.targets[0], ast.Tuple) and isinstance(up.targets[0].elts[-1], ast.Name) and \
            up.targets[0].elts[-1].id == "_"

    def values(node, fn) -> list:
        """The values a field can take: a constant as it is; a name, each value a for loop's tuple, the
        parameter's argument at every call, or a call of goals.py it is set from gives it; else "<?>"."""
        if not isinstance(node, ast.Name):
            return [_named(node)]
        name, out = node.id, []
        for loop in (n for n in ast.walk(fn) if isinstance(n, ast.For) and isinstance(n.target, ast.Tuple)):
            slots = [e.id if isinstance(e, ast.Name) else None for e in loop.target.elts]
            if name in slots:
                at = slots.index(name)
                items = loop.iter.elts if isinstance(loop.iter, (ast.Tuple, ast.List)) else [None]
                out += [_named(i.elts[at]) if isinstance(i, ast.Tuple) else "<?>" for i in items]
        params = [a.arg for a in fn.args.args]
        if name in params:
            at = params.index(name)
            calls_of = (n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == fn.name)
            for call in calls_of:
                given = call.args[at] if at < len(call.args) else \
                    next((k.value for k in call.keywords if k.arg == name), None)
                out.append(given.value if isinstance(given, ast.Constant) else "<?>")
        for assign in (n for n in ast.walk(fn) if isinstance(n, ast.Assign)):
            if not any(isinstance(t, ast.Name) and t.id == name for t in assign.targets):
                continue
            made = assign.value
            if isinstance(made, ast.Constant) and made.value is None:
                continue
            maker = functions.get(getattr(made.func, "id", None)) if isinstance(made, ast.Call) else None
            if maker is None:
                out.append("<?>")
                continue
            for ret in (r for r in ast.walk(maker) if isinstance(r, ast.Return)):
                if not (isinstance(ret.value, ast.Constant) and ret.value.value is None):
                    out.append(ret.value.value if isinstance(ret.value, ast.Constant) else "<?>")
        return sorted(set(out), key=str) or ["<?>"]

    # Each function's nodes, and the module's own: every node outside every function, so a refusal built at module
    # level (a constant, a table of builders) is read too. A module-level field is read as it is written.
    inside = {n for fn in functions.values() for n in ast.walk(fn)}
    owners = [(fn.name, fn, list(ast.walk(fn))) for fn in functions.values()] + \
        [("<module>", None, [n for n in ast.walk(tree) if n not in inside])]
    found, outside = Counter(), {}
    for owner, fn, nodes in owners:
        def field_values(node, fn=fn):
            return values(node, fn) if fn is not None else [_named(node)]

        for call in (n for n in nodes if isinstance(n, ast.Call)):
            if not isinstance(call.func, (ast.Name, ast.Attribute)):
                # A callee no name gives, such as a table's entry or a call's result: what it builds cannot be read,
                # so it is a site of its own, "<?>", which no key answers.
                found[(owner, "<?>", None)] += 1
                continue
            target = _resolve(call.func, scope)
            name = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)
            if target is rules.error:
                field = next((k.value for k in call.keywords if k.arg == "field"), None)
                for value in field_values(field) if field is not None else [None]:
                    found[(owner, _named(call.args[0]) if call.args else "<?>", value)] += 1
            elif name == "_at":
                for value in field_values(call.args[1]):
                    found[(owner, "<_at>", value)] += 1
            elif inspect.isfunction(target) and target.__module__.startswith("app.") and \
                    target.__module__ != goal_rules.__name__ and not dropped(call):
                codes = codes_built(target)
                if codes:
                    outside[f"<{target.__name__}>"] = codes
                    found[(owner, f"<{target.__name__}>", None)] += 1
        if owner == "_at":  # the field setter itself: every call of it is read above
            continue
        for d in (n for n in nodes if isinstance(n, ast.Dict)):
            keys = {k.value: v for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant)}
            if "error" in keys or "field" in keys:
                code = _named(keys["error"]) if "error" in keys else "<dict>"
                for value in field_values(keys["field"]) if "field" in keys else [None]:
                    found[(owner, code, value)] += 1
    return dict(found), outside


def test_every_refusal_set_goal_builds_has_a_line_or_a_reason():
    """A refusal set_goal gains fails here until the table gives it a line or this test says why the form never
    reaches it: a new code from a function it calls, a refusal built as a dict literal, a new value of a field passed
    through a name, a refusal built at module level, a builder called through a table or a call's result (rev_b14
    T-1: "<module>" and "<?>" sites, which no key answers). Every line a refusal is answered by is in the table, and is about that refusal: its code and
    field, the field _at or a dict literal sets, or each code an outside function can build."""
    found, outside = service_refusals()
    assert found == {key: SERVICE_REFUSAL_COUNTS.get(key, 1) for key in SERVICE_REFUSALS}
    assert outside == {f"<{name}>": codes for name, codes in OUTSIDE_CODES.items() if name != "match_kind"}
    for site, answer in SERVICE_REFUSALS.items():
        if isinstance(answer, str):
            assert answer.startswith(NOT_FROM_THE_FORM), site
            continue
        assert answer and all(key in web.GOAL_ERROR_WORDS for key in answer), site
        _, built, field = site
        if built in outside:  # each code the function can build, and no other
            assert {code for code, _ in answer} == outside[built], site
        elif built in ("<_at>", "<dict>"):  # the field set here
            assert {f for _, f in answer} == {field}, site
        else:  # rules.error, or a dict literal with its code: that code and field
            assert answer == [(built, field)], site


def test_the_reader_reads_a_bare_error_call_and_skips_only_a_dropped_refusal():
    """in_range calls error imported bare from rules, and its code is read. match_kind can build a refusal, but
    goals.py drops it in both its calls (`hit, _ =` and `[0]`), so it is no site."""
    from app.services import common  # noqa: PLC0415

    assert codes_built(rules.match_kind) == OUTSIDE_CODES["match_kind"]
    assert codes_built(common.in_range) == {"invalid_field"}  # in_range calls error, imported bare from rules
    found, _ = service_refusals()
    assert not [key for key in found if key[1] == "<match_kind>"]


FORMS = {"bodyweight": FORM_WEIGHT, "lift": FORM_LIFT, "cardio_best": FORM_RUN, "measurement": FORM_WAIST, "reps": FORM_REPS,
         "distance": FORM_FAR, "climb": FORM_CLIMB, "times_weight": FORM_TIMES}


def test_the_goals_page_names_each_kind_an_assistant_can_set_and_no_other():
    """The kinds are the code's own list, goal_rules.KINDS_NOW: what set_goal takes, and what its description names."""
    named = [kind for kind, _ in web.GOAL_KINDS]
    assert sorted(named) == sorted(goal_rules.KINDS_NOW)
    assert sorted(re.findall(r"[a-z_]+", mcp_schemas.GOAL_KINDS_TEXT.replace(" or ", " "))) == sorted(named)


@pytest.mark.parametrize("by", ["BY", ""], ids=["dated", "no date"])
@pytest.mark.parametrize("kind", list(FORMS))
def test_a_goal_is_set_with_nothing_logged_and_with_the_date_left_empty(signed, kind, by):
    """Neither a start nor a day is asked for. With nothing logged the goal has no start, and its
    row says so: only a climb and reps start from 0 (Kind.empty)."""
    assert set(FORMS) == {k for k, _ in web.GOAL_KINDS}
    r = post(signed, "/goals", **filled({**FORMS[kind], "target_date": by}))
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=goal#top"
    drawn = services.goal_charts(only_user().id)
    [goal] = drawn["goals" if by else "undated"]
    assert goal["kind"] == kind and (goal["target_date"] is None) is (by == "")
    from_0 = kind in ("climb", "reps")
    assert goal["start_value"] == (0 if from_0 else None)
    page = signed.get(r.headers["location"]).text
    assert ('id="undated-title">With no date<' in page) is (by == "")
    [row] = [d for d in signed_in.main(page).find_all("details") if "goal" in d.classes]
    assert from_0 or "No start yet: it counts from the first" in row.text()


def test_where_you_are_now_is_never_asked_for_and_shows_only_when_typed(signed, real_set_goal):
    """Not on a fresh form, nor after a refusal about another field with none typed. Typed, it shows before the target with
    what was typed: with its own line when it is refused, and with none when another field is."""
    for kind in FORM_FIELDS:
        assert "start_value" not in form_parts(signed.get(f"/goals?kind={kind}").text)["values"], kind
    for kind, data in (("bodyweight", FORM_WEIGHT), ("lift", FORM_LIFT), ("cardio_best", FORM_RUN), ("measurement", FORM_WAIST)):
        form = form_parts(post(signed, "/goals", **filled({**data, "target_value": "lots"})).text)
        assert "start_value" not in form["values"] and form["errors"]["target_value"], kind
        form = form_parts(post(signed, "/goals", **filled({**data, "start_value": "eighty"})).text)
        start = (START_LABELS[kind], "input", "start_value")
        assert form["fields"] == FORM_FIELDS[kind][:-3] + [start] + FORM_FIELDS[kind][-3:], kind
        assert form["errors"]["start_value"] and form["values"]["start_value"] == "eighty"
        assert form["described"]["start_value"] == ("goal-start-error goal-start-hint" if kind == "cardio_best"
                                                     else "goal-start-error") and form["invalid"] == {"start_value"}
    form = form_parts(post(signed, "/goals", **filled({**FORM_WEIGHT, "target_value": "lots", "start_value": "80"})).text)
    assert form["values"]["start_value"] == "80" and form["errors"]["start_value"] is None
    assert form["fields"][0] == ("Where you are now (kg)", "input", "start_value")
    assert [(r["error"], r["field"]) for r in real_set_goal] == [
        ("invalid_field", "target_value"), ("invalid_field", "start_value")] * 4 + [("invalid_field", "target_value")]


@pytest.mark.parametrize("data", [
    {"kind": "bodyweight", "target_value": "lots", "target_date": "BY", "text": "for the wedding"},
    {"kind": "lift", "exercise": "Bench Press", "target_value": "lots", "target_date": "BY", "text": "by spring"},
    {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": "5", "target_value": "lots",
     "target_date": "BY", "text": "a 5 km race"},
    {"kind": "measurement", "measurement_kind": "resting_hr", "target_value": "lots", "target_date": "BY",
     "text": "calmer"},
], ids=lambda d: d["kind"])
def test_after_a_refusal_the_posted_kind_is_current_and_what_was_typed_stays(signed, real_set_goal, data):
    r = post(signed, "/goals", **filled(data))
    assert r.status_code == 400 and real_set_goal[0]["field"] == "target_value"
    form = form_parts(r.text)
    assert [s for s in form["segments"] if s[2]] == [(f"/goals?kind={data['kind']}#set-goal",
                                                      dict(SEGMENTS)[data["kind"]], "true")]
    assert ("kind", data["kind"]) in form["hidden"] and form["fields"] == FORM_FIELDS[data["kind"]]
    assert form["values"] == {k: v for k, v in filled(data).items() if k != "kind"}
    assert "Goal set." not in r.text and 'class="ok' not in r.text


@pytest.mark.parametrize("data", [
    {"kind": "bodyweight", "target_value": "75", "target_date": "BY", "text": "for the wedding"},
    {"kind": "lift", "exercise": "Back Squat", "target_value": "140", "target_date": "BY", "text": ""},
    {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": "5", "target_value": "27",
     "target_date": "BY", "text": ""},
    {"kind": "measurement", "measurement_kind": "waist", "target_value": "80", "target_date": "BY", "text": ""},
], ids=lambda d: d["kind"])
def test_a_goal_of_each_kind_set_from_its_own_form_ends_on_goals_with_goal_set(signed, data):
    """Each kind's own fields, with something logged to start from: the goal is set and the page says Goal set."""
    uid = only_user().id
    services.log_bodyweight(uid, {"kg": 80}, "claude")
    services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "claude")
    services.log_measurement(uid, {"kind": "waist", "value": "88"}, "claude")
    services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 31, "distance_km": 5}, "claude")
    form = form_parts(signed.get(f"/goals?kind={data['kind']}").text)
    assert {f for _, _, f in form["fields"]} == set(data) - {"kind"}
    r = post(signed, "/goals", **filled(data))
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=goal#top"
    assert '<p class="ok">Goal set.</p>' in signed.get(r.headers["location"]).text
    [goal] = rows(Goal, uid)
    assert (goal.kind, goal.status) == (data["kind"], "open")


def test_a_body_weight_goal_with_nothing_logged_is_set_and_starts_from_a_number_that_was_typed(signed):
    r = post(signed, "/goals", **filled({**FORM_WEIGHT, "start_value": "80"}))
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=goal#top"
    [goal] = rows(Goal, only_user().id)
    assert (goal.start_value, goal.target_value, goal.direction) == (80, 75, "down")


def test_a_two_line_note_is_stored_with_lf(signed, real_set_goal):
    """The post reads through web.posted_form, as the edit pages do: a browser's CRLF is stored as LF. A refusal
    keeps the note's lines as LF too."""
    r = post(signed, "/goals", **filled({**FORM_WEIGHT, "start_value": "80", "text": "first line\r\nsecond line"}))
    assert r.status_code == 303
    [goal] = rows(Goal, only_user().id)
    assert goal.text == "first line\nsecond line"
    r = post(signed, "/goals", **filled({**FORM_WEIGHT, "target_value": "lots", "text": "one\r\ntwo\rthree"}))
    assert r.status_code == 400 and form_parts(r.text)["values"]["text"] == "one\ntwo\nthree"


def test_a_hint_and_an_error_on_one_field_are_both_tied_to_it(signed, real_set_goal):
    r = post(signed, "/goals", **filled({**FORM_RUN, "target_value": "700"}))
    form = form_parts(r.text)
    assert form["described"]["target_value"] == "goal-target-error goal-target-hint"
    assert form["hints"] == {"goal-target-hint": HINT, "goal-date-hint": NO_DATE} and form["invalid"] == {"target_value"}
    assert '<div class="field has-error">\n  <label for="goal-target">Target time (min)</label>' in \
        r.text.replace("\r\n", "\n")


def test_cardio_times_where_you_are_now_has_the_targets_hint_tied_to_it_with_its_error(signed, real_set_goal):
    """Cardio time's start field carries the target's hint (lane B's ruling, A4), tied to its input, and with an
    error under it both are tied. No other kind's start field has a hint."""
    form = form_parts(post(signed, "/goals", **filled({**FORM_RUN, "start_value": "0.5"})).text)
    assert form["errors"]["start_value"] == "Give your time now in minutes, from 5 to 600."  # inputs.md D16: 5 km
    assert form["described"]["start_value"] == "goal-start-error goal-start-hint"
    assert form["hints"] == {"goal-start-hint": HINT, "goal-target-hint": HINT, "goal-date-hint": NO_DATE} and form["invalid"] == {"start_value"}
    form = form_parts(post(signed, "/goals", **filled({**FORM_RUN, "start_value": "30", "target_value": "lots"})).text)
    assert form["described"] == {**form["described"], "start_value": "goal-start-hint",
                                 "target_value": "goal-target-error goal-target-hint"}
    for data in (FORM_WEIGHT, FORM_LIFT, FORM_WAIST):
        form = form_parts(post(signed, "/goals", **filled({**data, "start_value": "eighty"})).text)
        assert form["errors"]["start_value"] and form["described"]["start_value"] == "goal-start-error", data["kind"]
        assert "goal-start-hint" not in form["hints"], data["kind"]
    assert [r["error"] for r in real_set_goal] == ["invalid_field"] * 5


def test_the_grey_line_shows_only_while_where_you_are_now_is_not_shown(signed, real_set_goal):
    """Body weight's grey line says the goal starts from the latest weigh-in. Beside a start that was
    typed, the goal starts from the number given, so the line is not drawn (rev_b14 M2, the lead's ruling A3)."""
    fresh = form_parts(signed.get("/goals?kind=bodyweight").text)
    assert fresh["grey"] == [GREY] and "start_value" not in fresh["values"]
    other = form_parts(post(signed, "/goals", **filled({**FORM_WEIGHT, "target_value": "lots"})).text)
    assert other["grey"] == [GREY] and "start_value" not in other["values"]
    asked = form_parts(post(signed, "/goals", **filled({**FORM_WEIGHT, "start_value": "eighty"})).text)
    assert asked["errors"]["start_value"] == "Give your weight now in kg, from 20 to 400."
    assert asked["grey"] == []
    typed = form_parts(post(signed, "/goals",
                            **filled({**FORM_WEIGHT, "target_value": "lots", "start_value": "80"})).text)
    assert typed["values"]["start_value"] == "80" and typed["grey"] == []
    assert [(r["error"], r["field"]) for r in real_set_goal] == [
        ("invalid_field", "target_value"), ("invalid_field", "start_value"), ("invalid_field", "target_value")]


@pytest.mark.parametrize("measurement", ["", "wrist"], ids=["none chosen", "one the page does not know"])
def test_a_measurement_with_no_target_and_none_known_chosen_asks_for_the_target_alone(signed, real_set_goal,
                                                                                    measurement):
    """With no measurement the page knows, the target's line names none: "Give the target you aim for."
    (web.GOAL_ERROR_UNNAMED), beside the measurement's own line."""
    r = post(signed, "/goals", **filled({"kind": "measurement", "measurement_kind": measurement, "target_date": "BY"}))
    [result] = real_set_goal
    assert {(e["error"], e["field"]) for e in problems(result)} == {
        ("missing_field" if not measurement else "invalid_kind", "measurement_kind"), ("missing_field", "target_value")}
    form = form_parts(r.text)
    assert {f: e for f, e in form["errors"].items() if e} == {"measurement_kind": "Choose a measurement from the list.",
                                                            "target_value": "Give the target you aim for."}
    assert web.GOAL_ERROR_UNNAMED == {("missing_field", "target_value"): "Give the target you aim for."}
    assert form["top"] == [] and services_words_shown(r.text, result) == []


def test_the_form_posts_to_its_card_and_a_set_goal_lands_at_the_top_with_no_autofocus(signed, real_set_goal):
    """A refused post comes back to /goals#set-goal, the form's action, so the window lands on the form. Every
    redirect that answers the post ends in #top, the id body carries, so the page after "Goal set." lands at its
    top with the strip in view and does not take on the post's #set-goal. Nothing on the page carries autofocus:
    with a fragment in the address a browser skips it. The status forms carry no fragment, and neither do their
    redirects. The form is drawn when a kind is asked for, and on a refusal, alone."""
    from .test_pages_text import parse  # noqa: PLC0415

    def autofocused(page: str) -> list:
        return [n.tag for n in parse(page).iter() if "autofocus" in n.attrs]

    for kind in FORM_FIELDS:
        page = signed.get(f"/goals?kind={kind}").text
        assert form_parts(page)["form"] == ("post", "/goals#set-goal", ["goal-form"]) and autofocused(page) == []
    for data in (FORM_WEIGHT, FORM_LIFT, FORM_RUN, FORM_WAIST, {"target_date": "BY"}):
        r = post(signed, "/goals", **filled({**data, "target_value": "lots"}))
        assert r.status_code == 400 and form_parts(r.text)["form"][1] == "/goals#set-goal" and autofocused(r.text) == []
        assert 'id="set-goal"' in r.text
    r = post(signed, "/goals", **filled({**FORM_WEIGHT, "start_value": "80"}))
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=goal#top"
    page = signed.get(r.headers["location"]).text
    [body] = parse(page).find_all("body")
    assert body.attrs.get("id") == "top"
    assert [n.tag for n in parse(page).iter() if n.attrs.get("id") == "top"] == ["body"]  # the one id="top"
    assert '<p class="ok">Goal set.</p>' in page and autofocused(page) == []
    # A second for the same thing, with its note. Another target: the very same goal again is not set twice
    # (idempotency.md decision 12).
    again = post(signed, "/goals", **filled({**FORM_WEIGHT, "target_value": "74", "start_value": "80"}))
    assert again.headers["location"] == SITE + "/goals?saved=goal&notes=duplicate#top"
    first, second = [g.id for g in rows(Goal, only_user().id)]
    r = set_status(signed, first, "dropped")
    assert r.headers["location"] == SITE + "/goals?saved=dropped"
    changes = [f"/goals/{n}/status" for n in (first, second, second)]
    for address, drawn in (("/goals", changes), ("/goals?kind=lift", ["/goals#set-goal", *changes])):
        actions = re.findall(r'<form method="post" action="(/goals[^"]*)"', signed.get(address).text)
        assert sorted(actions) == sorted(drawn), address


def test_a_goal_post_with_no_person_behind_it_goes_to_sign_in_at_the_top(signed, capture_set_goal, monkeypatch):
    """The form's other redirect: a post whose person is gone (the token still good) goes to sign in, and it too
    ends in #top. A GET's sign-in redirect is as it was."""
    sent, _ = capture_set_goal

    async def nobody(request):
        return None

    monkeypatch.setattr(web, "current_user", nobody)
    r = post(signed, "/goals", **FORM_WEIGHT)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in#top" and sent == []
    r = signed.get("/goals")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"


MARKUP = '<b>x</b> & "q" \'a\''


@pytest.mark.parametrize("data", [
    {"kind": "bodyweight", "target_value": MARKUP, "target_date": MARKUP, "start_value": MARKUP, "text": MARKUP},
    {"kind": "lift", "exercise": MARKUP, "target_value": MARKUP, "target_date": MARKUP, "text": MARKUP},
    {"kind": "cardio_best", "exercise": MARKUP, "distance_km": MARKUP, "target_value": MARKUP,
     "target_date": MARKUP, "text": MARKUP + "\r\nline two"},
    {"kind": "measurement", "measurement_kind": MARKUP, "target_value": MARKUP, "target_date": MARKUP,
     "start_value": MARKUP, "text": MARKUP},
    {"kind": MARKUP, "target_value": MARKUP, "target_date": MARKUP, "text": MARKUP},
], ids=["bodyweight", "lift", "cardio", "measurement", "kind"])
def test_markup_typed_into_every_field_comes_back_as_typed_escaped_once(signed, real_set_goal, data):
    """rev_b14 T7, the reviewer's probe kept: markup typed into each field of each kind, and as the kind, is refused
    and comes back escaped once. Each field keeps what was typed (a choice that is not on its list keeps none)."""
    r = post(signed, "/goals", **data)
    assert r.status_code == 400 and real_set_goal[-1].get("error")
    once = str(escape(MARKUP))  # as the page escapes it
    assert "<b>x</b>" not in r.text and str(escape(once)) not in r.text and once in r.text
    form = form_parts(r.text)
    assert ("kind", web.goal_kind(data["kind"])) in form["hidden"]
    typed = {f: v.replace("\r\n", "\n") for f, v in data.items() if f != "kind"}
    assert {f: form["values"][f] for f in typed} == {f: None if f in form["options"] else v for f, v in typed.items()}


def sweep_posts() -> list[dict]:
    """Each kind's form as a person, or a hand, can fill it on an account with nothing logged: every field empty,
    not a number, each range's ends and past them, the other kind's names, and a start typed with the target above,
    below and at it, the start inside its range and at its ends. Every range is the service's own."""
    w_lo, w_hi = rules.BODYWEIGHT_KG
    l_lo, l_hi = goal_rules.TARGETS["lift"]
    t_lo, t_hi = goal_rules.TARGETS["cardio_best"]
    d_lo, d_hi = goal_rules.DISTANCE_KM
    s = str
    lift, run = {"kind": "lift", "exercise": "Back Squat"}, {"kind": "cardio_best", "exercise": "Outdoor Run",
                                                             "distance_km": "5"}
    out = [{"kind": "bodyweight", "target_date": ""}, {"kind": "bodyweight", "target_value": "lots"},
           {"kind": "bodyweight", "target_value": s(w_lo - 1)}, {"kind": "bodyweight", "target_value": s(w_hi + 1)},
           {"kind": "bodyweight", "target_value": "lots", "start_value": "eighty"}]
    out += [{"kind": "bodyweight", "start_value": s(start), "target_value": s(target)}
            for start, target in ((80, 75), (80, 85), (80, 80), (w_lo, w_lo), (w_hi, w_hi), (w_lo, w_hi), (w_hi, w_lo))]
    out += [{"kind": "lift", "target_date": ""}, {**lift, "exercise": "Outdoor Run"}, {**lift, "exercise": "Moonwalk"},
            {**lift, "target_value": s(l_lo)}, {**lift, "target_value": s(l_hi + 1)}, {**lift, "start_value": s(l_lo)}]
    out += [{**lift, "start_value": s(start), "target_value": s(target)}
            for start, target in ((100, 120), (100, 90), (100, 100), (l_hi, 600), (l_hi, l_hi), (1, l_hi))]
    out += [{"kind": "cardio_best", "target_date": ""}, {**run, "exercise": "Back Squat"},
            {**run, "exercise": "Moonwalk"}, {**run, "distance_km": s(d_lo / 2)}, {**run, "distance_km": s(d_hi + 1)},
            {**run, "distance_km": s(d_lo), "target_value": "lots"}, {**run, "target_value": s(t_lo / 2)},
            {**run, "target_value": s(t_hi + 1)}, {**run, "start_value": s(t_hi + 1)}]
    out += [{**run, "start_value": s(start), "target_value": s(target)}
            for start, target in ((30, 25), (30, 35), (30, 30), (t_lo, 5), (t_lo, t_lo), (t_hi, t_lo))]
    out += [{"kind": "measurement", "target_date": ""}, {"kind": "measurement", "measurement_kind": "wrist"},
            *({"kind": "measurement", "measurement_kind": daily, "target_value": value}
              for daily in goal_rules.DAILY_AMOUNTS for value in ("5", "", "lots", "-1", "300000"))]
    for kind in goal_rules.GOAL_MEASUREMENTS:
        _, lo, hi, whole = rules.MEASUREMENTS[kind]
        given = {"kind": "measurement", "measurement_kind": kind}
        out += [{**given}, {**given, "target_value": s(lo - 1)}, {**given, "target_value": s(lo + 0.5)},
                {**given, "start_value": s(lo), "target_value": s(hi)},
                {**given, "start_value": s(hi), "target_value": s(hi)},
                {**given, "start_value": s(hi), "target_value": s(lo)},
                {**given, "start_value": s(hi + 1), "target_value": s(lo)}]
    return out


def test_each_kinds_form_through_real_set_goal_meets_no_refusal_without_a_line(signed, real_set_goal):
    """rev_b14 T1 and T4, by the service itself: which kinds can reach which refusal is not in the source. Every
    refusal set_goal gives a sweep of each kind's form has the page's own line for that kind, and so the general line
    never shows. The sweep reaches what it is for: the wrong way for a lift and a cardio time, inside the range and
    at its end; a target at the start for a body weight and a measurement; a body weight goal set either way; and an
    amount of a day, kept as one."""
    reached, set_ = set(), []
    for data in sweep_posts():
        real_set_goal.clear()
        r = post(signed, "/goals", **filled({"target_date": "BY", **data}))
        [result] = real_set_goal
        if r.status_code == 303:
            set_.append((data["kind"], result["amount"]["of"] if "amount" in result else result["goal"]["direction"]))
            continue
        assert r.status_code == 400, (data, r.status_code)
        kind = web.goal_kind(data["kind"])
        for e in problems(result):
            reached.add((kind, e["error"], e.get("field")))
            assert web.goal_error_words(e, kind, data.get("measurement_kind") or "") is not None, (data, e)
        assert web.GOAL_ERROR_GENERAL not in form_parts(r.text)["top"], data
    assert {("lift", "wrong_direction", "target_value"), ("cardio_best", "wrong_direction", "target_value"),
            ("bodyweight", "target_is_start", "target_value"), ("measurement", "target_is_start", "target_value"),
            ("measurement", "invalid_field", "target_value"), ("cardio_best", "invalid_field", "distance_km"),
            ("lift", "invalid_field", "exercise"), ("cardio_best", "unknown_exercise", "exercise")} <= reached
    assert {("bodyweight", "up"), ("bodyweight", "down"), ("measurement", "up"), ("measurement", "down"),
            *(("measurement", daily) for daily in ("steps", "sleep", "water"))} <= set(set_)
    assert ("measurement", "missing_field", "target_value") in reached


def test_a_real_goal_set_from_the_form(signed):
    tomorrow = (today_of(only_user()) + timedelta(days=60)).isoformat()
    r = post(signed, "/goals", kind="bodyweight", target_value="75", target_date=tomorrow, start_value="80")
    assert r.status_code == 303
    [goal] = rows(Goal, only_user().id)
    assert (goal.kind, goal.target_value, goal.start_value, goal.direction, goal.status) == \
        ("bodyweight", 75, 80, "down", "open")


def test_a_goal_of_every_kind_through_the_form_shows_on_the_page(signed):
    uid = only_user().id
    today = today_of(only_user())
    services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 80, "reps": 5}]}, "claude")
    services.log_measurement(uid, {"kind": "waist", "value": "88"}, "claude")
    services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 31, "distance_km": 5}, "claude")
    by = (today + timedelta(days=60)).isoformat()
    for form in ({"kind": "lift", "exercise": "Back Squat", "target_value": "100"},
                 {"kind": "bodyweight", "target_value": "75", "start_value": "80"},
                 {"kind": "measurement", "measurement_kind": "waist", "target_value": "80"},
                 {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": "5", "target_value": "28"}):
        assert post(signed, "/goals", target_date=by, **form).status_code == 303, form
    page = signed.get("/goals").text
    for label in ("Back Squat 100 kg", "Body weight 75 kg", "Waist 80 cm", "Outdoor Run 5 km in 28:00"):
        assert f"<strong>{label} by {formatting.on_day(by, today)}</strong>" in page, label
    assert page.count('name="status" value="hit"') == 4


# ---------------------------------------------------------------- Hit, Drop, Reopen

@pytest.mark.parametrize("status, saved", [("hit", "Goal marked as hit."), ("dropped", "Goal dropped."),
                                           ("open", "Goal reopened.")])
def test_the_status_buttons_go_through_set_goal(signed, capture_set_goal, fake_goals, status, saved):
    sent, _ = capture_set_goal
    fake_goals()
    r = set_status(signed, 7, status)
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/goals?saved={status}"
    assert sent == [(only_user().id, {"goal_id": "7", "status": status, "revision": 1}, "web")]
    assert calls(only_user().id) == [("set_goal", True, None)]
    assert f'<p class="ok">{saved}</p>' in signed.get(r.headers["location"]).text


def test_drop_then_reopen_a_real_goal(signed):
    uid = only_user().id
    made = services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                   "target_date": (today_of(only_user()) + timedelta(days=30)).isoformat()}, "claude")
    assert set_status(signed, made["id"], "dropped").status_code == 303
    [goal] = rows(Goal, uid)
    assert goal.status == "dropped" and goal.closed_at is not None
    assert set_status(signed, made["id"], "open").status_code == 303
    [goal] = rows(Goal, uid)
    assert goal.status == "open" and goal.closed_at is None


def test_someone_elses_goal_is_a_404_and_untouched(signed, make_user):
    other = make_user()
    theirs = services.set_goal(other.id, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                          "target_date": (today_of(other) + timedelta(days=365)).isoformat()}, "claude")
    for path in (f"/goals/{theirs['id']}/status", "/goals/abc/status", "/goals/99999/status"):
        r = post(signed, path, status="hit")
        assert r.status_code == 404 and "There is nothing here." in r.text
    assert [g.status for g in rows(Goal, other.id)] == ["open"]


def test_a_bad_status_is_refused_plainly(signed):
    uid = only_user().id
    made = services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                   "target_date": day_after(365)}, "claude")  # inputs.md D15: was 2099-01-01
    r = set_status(signed, made["id"], "won")
    assert r.status_code == 400 and "That goal was not changed." in r.text and "GOAL_STATUSES" not in r.text
    assert [g.status for g in rows(Goal, uid)] == ["open"]


# ---------------------------------------------------------------- the write limit and CSRF

@pytest.mark.parametrize("path, data", [
    ("/goals", {"kind": "lift", "exercise": "Back Squat", "target_value": "100", "target_date": "2027-01-01"}),
    ("/goals/1/status", {"status": "hit", "revision": "1"}),
], ids=["new goal", "status"])
def test_a_goal_write_over_the_limit_is_a_429(signed, monkeypatch, path, data):
    monkeypatch.setattr(services, "set_goal", lambda *args: dict(TOO_MANY))
    r = post(signed, path, **data)
    assert r.status_code == 429 and "Try again in 3 minutes." in r.text and "nothing was saved" in r.text
    assert calls(only_user().id)[-1] == ("set_goal", False, "too_many_writes")


@pytest.mark.parametrize("path", ["/goals", "/goals/1/status"])
def test_goal_forms_need_the_csrf_token(signed, capture_set_goal, path):
    sent, _ = capture_set_goal
    for data in ({"status": "hit", "kind": "lift"}, {"status": "hit", "kind": "lift", "csrf_token": "wrong"}):
        assert signed.post(path, data=data).status_code == 403
    assert sent == [] and calls(only_user().id) == []


def test_signed_out_goal_posts_are_refused(client, capture_set_goal):
    sent, _ = capture_set_goal
    assert client.post("/goals/1/status", data={"status": "hit", "csrf_token": "x"}).status_code == 403
    assert sent == []


# ================================================================ Progress: the Trends card

TRENDS = {
    "today": "2026-11-10",
    "bodyweight": {"now": 79.4, "now_on": "2026-11-09", "rate_per_week": -0.31,
                   "rate_window": {"from": "2026-10-13", "to": "2026-11-09", "days": 27}, "weigh_ins_28d": 25,
                   "series": [{"date": "2026-10-20", "kg": 80.1}, {"date": "2026-11-09", "kg": 79.4}]},
    "calories": {"avg_7d": 2150, "days_logged_7d": 6, "avg_28d": 2210, "days_logged_28d": 1,
                 "estimated_share_pct_28d": 12.5, "target_kcal": 2200},
    "sessions": {"this_week": 3, "target_per_week": 4, "per_week_4w": 2.8},
    "cardio": {"minutes_this_week": 95, "target_minutes": 150, "minutes_per_week_4w": 87.5},
    "maintenance": {"kcal": 2480, "intake_avg_kcal": 2210, "weight_change_kg": -0.74, "days_logged": 18,
                    "window_days": 21, "from": "2026-10-21", "to": "2026-11-10"},
    "maintenance_note": None, "how": "", "summary": "", "links": {},
}
EMPTY_TRENDS = {**TRENDS, "bodyweight": None, "calories": None, "maintenance": None,
                "sessions": {"this_week": 0, "target_per_week": None, "per_week_4w": 0},
                "cardio": {"minutes_this_week": 0, "target_minutes": None, "minutes_per_week_4w": 0},
                "maintenance_note": "Needs food logged on 14 more of the last 21 days."}


def trends_page(client, monkeypatch, trends) -> str:
    """Progress on the fixed day with get_trends stood in for, for a person whose one entry is a lift 21 days before: so
    there is training to draw, and every figure of the last 28 days is the stand-in's."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    if not rows(LiftSession, only_user().id):
        assert "error" not in services.log_lifts(only_user().id, {"date": "2026-10-20", "sets": [
            {"exercise": "Back Squat", "weight_kg": 80, "reps": 5}]}, "claude")
    monkeypatch.setattr(services, "get_trends", lambda *args: trends, raising=False)
    return client.get("/progress").text


NB = " "


# What the estimate that keeps the weight stands on, in TRENDS.
KEEPS = {"Days counted": "21 Oct to 10 Nov", "Days with food": "18", "Eaten a day": "2,210 kcal", "Average weight moved": "-0.74 kg"}


def test_the_trends_show_every_number(signed, monkeypatch):
    """Every figure of get_trends on Progress, through show, each in the panel of what it is of, in the panels' order. The one
    left for Goals, how it stands against a week's targets, is there. The weight's rate a week is on no page."""
    page = trends_page(signed, monkeypatch, TRENDS)
    assert signed_in.panels(page) == ["Body weight", "Eaten a day", "Lifts", "Last 28 days"]
    weight, food, days = (signed_in.panel(page, name) for name in ("Body weight", "Eaten a day", "Last 28 days"))
    assert signed_in.text(weight.find_all("p", "big")[0]) == "79.4 kg"  # the latest weigh-in
    assert signed_in.rows(weight) == {"Weigh-ins": "25"}
    assert signed_in.facts(weight) == {"Latest": "79.4 kg"}
    assert "a week" not in signed_in.text(weight) and "0.31" not in page
    assert signed_in.text(food.find_all("p", "big")[0]) == "2,150 kcal"
    assert signed_in.text(food.find_all("span", "note")[0]) == "7-day average"
    [aim] = food.find_all("svg", "aim")  # the goal's dashed line, said to a screen reader and named beside it
    assert signed_in.described(aim) == "Your target. The dashed line is your target, 2,200 kcal a day."
    assert "Target 2,200" in signed_in.text(food)
    assert signed_in.rows(food) == {"4-week average": "2,210 kcal", "Calories to keep your weight": "2,480 kcal"}
    # A percent is whole.
    assert signed_in.facts(food) == {"Logged in 4 weeks": "1 day", "Logged in 7 days": "6 days", "From estimates": "13%",
                                     **KEEPS}
    assert signed_in.rows(days) == {"Lift sessions a week": "2.8", "Cardio in 7 days": "95 min"}
    assert signed_in.facts(days) == {"In the last 7 days": "3 lift sessions"}
    assert "This is the average of the last 4 weeks." in signed_in.text(days)
    # The 4-week average of cardio stands over the activities, so it is drawn once there is one.
    assert "error" not in services.log_cardio(only_user().id, {
        "exercise": "Outdoor Walk", "minutes": 30, "date": "2026-10-20"}, "claude")
    cardio = signed_in.panel(trends_page(signed, monkeypatch, TRENDS), "Cardio in 28 days")
    assert signed_in.text(cardio.find_all("span", "note")[0]) == "88 min a week"
    week = signed_in.panel(signed.get("/goals").text, "Last 7 days")
    assert [signed_in.text(one) for one in week.find_all("div", "row")] == ["Lift sessions 1 left", "Cardio 55 min left"]


def test_the_trends_without_the_numbers(signed, monkeypatch):
    """No weigh-ins, no food in 28 days: neither has a panel, a figure or a 0. Training always shows a number."""
    page = trends_page(signed, monkeypatch, EMPTY_TRENDS)
    assert signed_in.panels(page) == ["Lifts", "Last 28 days"]
    assert not {"kcal", "Weigh-ins", "Calories to keep your weight"} & set(re.findall("kcal|Weigh-ins|Calories to keep your weight", page))
    days = signed_in.panel(page, "Last 28 days")
    assert signed_in.rows(days) == {"Lift sessions a week": "0", "Cardio in 7 days": "0 min"}
    assert signed_in.facts(days) == {"In the last 7 days": "0 lift sessions"}
    # With a weigh-in there is a panel to say what the missing estimate needs.
    weighed = trends_page(signed, monkeypatch, {**EMPTY_TRENDS, "bodyweight": TRENDS["bodyweight"]})
    weight = signed_in.panel(weighed, "Body weight")
    assert signed_in.rows(weight) == {"Weigh-ins": "25", "Calories to keep your weight": "Not known yet"}
    [needs] = signed_in.row(weight, "Calories to keep your weight").find_all("p")
    assert signed_in.text(needs) == "Needs food logged on 14 more of the last 21 days."


def test_the_trends_without_a_rate_or_a_week_of_food(signed, monkeypatch):
    trends = {**TRENDS, "bodyweight": {**TRENDS["bodyweight"], "rate_per_week": None, "rate_window": None},
              "calories": {**TRENDS["calories"], "avg_7d": None, "days_logged_7d": 0},
              "maintenance": None, "maintenance_note": "Needs weigh-ins in the last 7 days and around 21 days ago.",
              "note": "The weekly rate needs a weigh-in from 14 to 42 days ago."}
    page = trends_page(signed, monkeypatch, trends)
    weight, food = (signed_in.panel(page, name) for name in ("Body weight", "Eaten a day"))
    # No page gives the weight's rate, so none says what one needs.
    assert signed_in.facts(weight) == {"Latest": "79.4 kg"} and "weekly rate" not in page
    assert signed_in.text(signed_in.row(weight, "Weigh-ins")) == "Weigh-ins 25 Latest 79.4 kg"
    assert signed_in.text(food.find_all("p", "big")[0]) == "No average"
    assert "No food logged in the last 7 days." in signed_in.text(food)
    assert signed_in.rows(food) == {"4-week average": "2,210 kcal", "Calories to keep your weight": "Not known yet"}
    assert signed_in.facts(food) == {"Logged in 4 weeks": "1 day", "Logged in 7 days": "0 days", "From estimates": "13%"}
    held = signed_in.text(signed_in.row(food, "Calories to keep your weight"))
    assert "Needs weigh-ins in the last 7 days and around 21 days ago." in held
    assert "sample data" not in page


def test_a_trends_failure_leaves_the_rest_of_progress(signed, monkeypatch):
    """The failure is said, nothing of that read is drawn, and it is not taken for a record with nothing in it."""
    page = trends_page(signed, monkeypatch, {"error": "no_account", "message": "x", "fix": "y"})
    assert signed_in.panels(page) == ["Lifts"] and "Back Squat" in signed_in.rows(signed_in.panel(page, "Lifts"))
    assert "Some of your figures could not be read. Load the page again to see them." in signed_in.text(signed_in.main(page))
    assert "The first line starts it" not in page


def test_the_progress_chart_draws_its_reads_points_and_the_large_figure_is_the_latest_weigh_in(signed, monkeypatch):
    """The line is what the read says of each day. The figure printed large is the latest weigh-in, and never read off the end of
    the line: the stand-in's ends at 85.4, so a page that printed the line's figure fails."""
    uid = only_user().id
    today = today_of(only_user())
    for days_ago, kg in ((4, 80.0), (3, 80.5), (2, 80.0), (1, 81.0), (0, 79.0)):
        services.log_bodyweight(uid, {"kg": kg, "date": (today - timedelta(days=days_ago)).isoformat()}, "claude")
    line = signed_in.weight_line(signed.get("/progress").text)
    assert line["lined"] and [read[3:] for read in line["reads"]] == [[f"{kg}{NB}kg"] for kg in ("80", "80.5", "80", "81", "79")]
    real = web.progress_data.bodyweight_chart
    stood_in = (84.6, 84.8, 85.0, 85.2, 85.4)

    def with_others(*args):
        chart = real(*args)
        chart["points"] = [{**p, "kg": kg} for p, kg in zip(chart["points"], stood_in, strict=True)]
        return chart

    monkeypatch.setattr(web.progress_data, "bodyweight_chart", with_others)
    page = signed.get("/progress").text
    assert [read[3:] for read in signed_in.weight_line(page)["reads"]] == [[f"{kg:g}{NB}kg"] for kg in stood_in]
    weight = signed_in.panel(page, "Body weight")
    assert signed_in.text(weight.find_all("p", "big")[0]) == "79 kg"
    assert f"Down 1 kg since {formatting.on_day(today - timedelta(days=4), today)}" in signed_in.text(weight)
    assert "average" not in signed_in.text(weight) and "trend" not in signed_in.text(weight).casefold()


def test_the_real_trends(signed):
    """A weigh-in every 2 days, up 0.02 kg a day. The 28 days hold 14 of them, from 79.48 kg 26 days ago to 80 kg today."""
    uid = only_user().id
    today = today_of(only_user())
    for days_ago in range(0, 30, 2):
        services.log_bodyweight(uid, {"kg": 80 - days_ago * 0.02, "date": (today - timedelta(days=days_ago))
                                      .isoformat()}, "claude")
    trends = services.get_trends(uid)["bodyweight"]
    assert (trends["now"], trends["weigh_ins_28d"], trends["rate_per_week"]) == (80, 14, 0.14)  # 7 days of 0.02 kg
    page = signed.get("/progress").text
    weight, first = signed_in.panel(page, "Body weight"), formatting.on_day(today - timedelta(days=26), today)
    assert signed_in.text(weight.find_all("p", "big")[0]) == "80 kg" and f"Up 0.52 kg since {first}" in signed_in.text(weight)
    now = formatting.on_day(today, today)
    assert signed_in.facts(weight) == {"Latest": f"80 kg on {now}", "Highest": f"80 kg on {now}", "Lowest": f"79.48 kg on {first}"}
    assert "a week" not in signed_in.text(weight)
    assert signed_in.rows(weight)["Weigh-ins"] == "14" and signed_in.weight_line(page)["lined"]


# ================================================================ review fixes

def test_no_goal_carries_a_sample_tag_open_or_closed(signed, fake_goals):
    """Decision 1: a goal's row holds its label, its verdict, its way and its small line alone, and a closed goal's its
    status and its day, even when a stray is_sample key arrives."""
    fake_goals([numbers(1, is_sample=True), numbers(2, label="Body weight 75 kg")],
               [{**CLOSED[0], "is_sample": True}, CLOSED[1]])
    page = signed.get("/goals").text
    [goal] = [d for d in signed_in.main(page).find_all("details", "goal") if d.attrs["id"] == "goal-1"]
    assert [(n.tag, n.classes) for n in goal.elements()[0].elements()] == [
        ("strong", []), ("em", []), ("svg", ["way"]), ("small", [])]
    assert [said for _, _, said, _ in closed_rows(page)] == ["Reached on 5 Nov", "Dropped on 6 Nov"]
    assert "sample" not in page.casefold()


@pytest.mark.parametrize("warnings, shown", [
    (["There is already an open goal Back Squat 90 kg by 2027-01-01 (open) (id 3). Both are kept; if the new one "
      "replaces it, mark goal 3 dropped."], ["You already had an open goal like this one. Both are kept"]),
    (["start_value was ignored: the goal starts from the logged 80 kg (the 7-day average)."],
     ["The goal starts from what you have logged, not from the number you typed"]),
    (["exercise 'Back Squat' was ignored: only a lift or cardio_best goal has an exercise.",
      "distance_km '5' was ignored: only a cardio_best goal has one."],
     ["Fields this kind of goal does not use were left out."]),
    (["start_value was ignored: x.", "There is already an open goal y."],
     ["You already had an open goal", "The goal starts from what you have logged"]),
    ([], []),
], ids=["duplicate", "start", "ignored fields", "two", "none"])
def test_a_saved_goals_warnings_show_in_the_pages_own_words(signed, capture_set_goal, fake_goals, warnings, shown):
    _, state = capture_set_goal
    state["answer"] = {**state["answer"], "warnings": warnings}
    fake_goals()
    r = post(signed, "/goals", kind="lift", exercise="Back Squat", target_value="100", target_date="2027-03-31")
    assert r.status_code == 303 and r.headers["location"].startswith(SITE + "/goals?saved=goal")
    assert r.headers["location"].endswith("#top") and r.headers["location"].count("#") == 1
    page = signed.get(r.headers["location"]).text
    notes = re.findall(r'<p class="notice goal-note">(.*?)</p>', page)
    assert len(notes) == len(shown) and all(n.startswith(s) for n, s in zip(notes, shown))
    assert "start_value" not in page.split(SET_GOAL_H2)[0] and "mark goal 3" not in page


def test_a_reopened_goal_with_a_past_date_says_so(signed, capture_set_goal, fake_goals):
    _, state = capture_set_goal
    state["answer"] = {**state["answer"], "warnings": [
        "Reopened, but its target date 2026-01-01 has passed: give a new target_date, or the projection has nothing "
        "to aim at."]}
    fake_goals()
    r = set_status(signed, 4, "open")
    assert r.headers["location"] == SITE + "/goals?saved=open&notes=past_date"
    page = signed.get(r.headers["location"]).text
    assert "Goal reopened." in page and "Its date has passed, so there is nothing to aim at" in page
    assert "target_date" not in page.split(SET_GOAL_H2)[0]


@pytest.mark.parametrize("notes", ["<b>x</b>", "duplicate,<script>", "x" * 100, "start,start"])
def test_a_forged_notes_address_shows_only_known_notes(signed, fake_goals, notes):
    fake_goals()
    page = signed.get("/goals", params={"saved": "goal", "notes": notes}).text
    found = re.findall(r'<p class="notice goal-note">(.*?)</p>', page)
    assert "<b>x" not in page and "<script>" not in page
    assert found == {"start,start": [web.GOAL_NOTE_TEXT["start"]],
                     "duplicate,<script>": [web.GOAL_NOTE_TEXT["duplicate"]]}.get(notes, [])
    assert re.findall(r'class="notice goal-note"', signed.get("/goals", params={"notes": "start"}).text) == []


def test_a_field_of_only_spaces_is_left_out(signed, capture_set_goal):
    sent, _ = capture_set_goal
    post(signed, "/goals", kind="bodyweight", exercise="   ", measurement_kind=" ", distance_km="  ",
         target_value=" 75 ", target_date="2027-03-31", start_value="   ", text="  ")
    assert sent[0][1] == {"kind": "bodyweight", "target_value": "75", "target_date": "2027-03-31"}


@pytest.mark.parametrize("rate, shown", [(0, "Level"), (0.0, "Level"), (0.004, "Level"), (-0.004, "Level"),
                                         (1.5, "Up 1.5 kg a week"), (-0.25, "Down 0.25 kg a week")])
def test_a_lifts_weekly_rate_says_its_way_and_zero_has_none(signed, monkeypatch, rate, shown):
    """The one weekly rate on Progress is a lift's: the weight has none."""
    real = web.every_lift

    def with_rate(*args):
        result, points = real(*args)
        return {**result, "lifts": [{**one, "slope_per_week": rate} for one in result["lifts"]]}, points

    monkeypatch.setattr(web, "every_lift", with_rate)
    page = trends_page(signed, monkeypatch, TRENDS)
    assert signed_in.facts(signed_in.row(signed_in.panel(page, "Lifts"), "Back Squat"))["Trend"] == shown
    assert "a week" not in signed_in.text(signed_in.panel(page, "Body weight"))


def test_the_estimate_share_row_shows_0_percent_when_none_is_estimated(signed, monkeypatch):
    """4-week average says From estimates whatever the share: none estimated is 0%, a figure with its unit, not a
    line left out."""
    food = signed_in.panel(trends_page(signed, monkeypatch, {
        **TRENDS, "calories": {**TRENDS["calories"], "estimated_share_pct_28d": 0}}), "Eaten a day")
    assert signed_in.facts(food) == {"Logged in 4 weeks": "1 day", "Logged in 7 days": "6 days", "From estimates": "0%",
                                     **KEEPS}
    assert signed_in.text(food.find_all("p", "big")[0]) == "2,150 kcal"


def test_now_is_named_the_latest_weigh_in_without_one_in_the_last_7_days(signed, monkeypatch):
    old = {**TRENDS, "bodyweight": {**TRENDS["bodyweight"], "now": 80.1,
                                    "now_on": "2026-10-20", "series": [{"date": "2026-10-20", "kg": 80.1}]}}
    weight = signed_in.panel(trends_page(signed, monkeypatch, old), "Body weight")
    assert signed_in.facts(weight) == {"Latest": "80.1 kg"} and signed_in.text(weight.find_all("p", "big")[0]) == "80.1 kg"
    assert "7-day average" not in signed_in.text(weight)


# ================================================================ Goals A (pass B12): each open goal as its own card

def one_goal(signed, fake_goals, **values) -> dict:
    """The row of one faked goal_charts goal: numbers(1) with these values."""
    fake_goals([numbers(1, **values)])
    return signed_in.goal(signed.get("/goals").text, 1)


WEIGHT = {"label": "Body weight 75 kg", "kind": "bodyweight", "exercise": None, "start_value": 80.4, "latest": 79.6,
          "direction": "down", "target_value": 75.0}
RUN = {"label": "Outdoor Run 5 km in 27:00", "kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5.0,
       "unit": "min", "start_value": 31.0, "latest": 29.5, "direction": "down", "target_value": 27.0,
       "should_be_today": 29.8, "plan_line": "29:30 now against 29:48 on the plan line today: 18 seconds ahead."}
WAIST = {"label": "Waist 80 cm", "kind": "measurement", "exercise": None, "measurement_kind": "waist", "unit": "cm",
         "start_value": 88.0, "latest": 86.5, "should_be_today": 87.0, "direction": "down", "target_value": 80.0}
HEART = {**WAIST, "label": "Resting heart rate 52 bpm", "measurement_kind": "resting_hr", "unit": "bpm",
         "start_value": 58.0, "latest": 57.0, "should_be_today": 57.6, "target_value": 52.0}


@pytest.mark.parametrize("values, basis, now, words", [
    (WEIGHT, "latest_weigh_in", f"Now 79.6{NB}kg. 4.6 kg to go.", "the latest weigh-in"),
    ({}, "best_28d", f"Now 85{NB}kg. 15 kg to go.", "the best estimated max in 28 days"),
    ({}, "latest", f"Now 85{NB}kg. 15 kg to go.", "the latest session's estimated max"),
    (RUN, "best_28d", "Now 29:30. 2:30 faster to go.", f"the best 5{NB}km time in 28 days"),
    (RUN, "latest", "Now 29:30. 2:30 faster to go.", f"the latest 5{NB}km time"),
    ({**RUN, "distance_km": 10.55}, "latest", "Now 29:30. 2:30 faster to go.", f"the latest 10.55{NB}km time"),
    (WAIST, "latest", f"Now 86.5{NB}cm. 6.5 cm to go.", "the latest waist"),
    (HEART, "latest", f"Now 57{NB}bpm. 5 bpm to go.", "the latest resting heart rate"),
], ids=["weight-latest", "lift-best", "lift-latest", "run-best", "run-latest", "run-10.55",
        "waist", "resting-hr"])
def test_the_now_figure_says_what_it_is_by_its_now_basis(signed, fake_goals, values, basis, now, words):
    """Section L's now table, each kind and now_basis: the figure in the goal's unit on its row with what is left of the way,
    then what it is in full inside."""
    goal = one_goal(signed, fake_goals, **{**values, "now_basis": basis})
    assert (goal["small"], goal["facts"][0]) == (now, ("Measured by", words))


@pytest.mark.parametrize("vs_plan, ended, verdict", [
    ("ahead", False, "Ahead"), ("on the line", False, "On track"), ("behind", False, "On track"),
    ("ahead", True, "Ahead"), ("on the line", True, "On track"), ("behind", True, "On track"),
])
def test_a_goal_on_track_is_ahead_or_on_track_and_never_behind_its_plan(signed, fake_goals, vs_plan, ended, verdict):
    """One verdict a goal (signed-in-look.md, decision 2), whatever its plan says of today, and one short of it has none: how
    far there is to go stands under its bar. The plan's own sentence, which says behind, is not on the page."""
    line = "a sentence the service wrote, as it wrote it."
    for status, said in (("on track", verdict), ("behind", "")):
        fake_goals([numbers(1, status=status, vs_plan=vs_plan, line_ended=ended, plan_line=line, days_ahead=None)])
        page = signed.get("/goals").text
        goal = signed_in.goal(page, 1)
        assert (goal["verdict"], goal["well"], goal["small"]) == (said, status == "on track", f"Now 85{NB}kg. 15 kg to go.")
        assert line not in page and "ehind" not in signed_in.text(signed_in.main(page))


@pytest.mark.parametrize("vs_plan, days", [
    ("ahead", 1), ("behind", -1), ("ahead", 34), ("behind", -2), ("ahead", 1234), ("ahead", 0), ("behind", 0), ("ahead", None),
    ("behind", None),
])
def test_the_days_a_goal_is_ahead_or_short_are_not_said(signed, fake_goals, vs_plan, days):
    """The days between a goal and its plan went with the plan line. What today's plan is stays, and is the same whatever
    the days are."""
    goal, plain = (one_goal(signed, fake_goals, vs_plan=vs_plan, days_ahead=n) for n in (days, None))
    assert {**goal, "forms": without_keys(goal["forms"])} == {**plain, "forms": without_keys(plain["forms"])}
    assert goal["verdict"] == ("Ahead" if vs_plan == "ahead" else "On track")
    assert ("Plan for today", f"82{NB}kg") in goal["facts"]


def test_on_the_plan_line_a_goal_shows_the_figure_and_no_plan_beside_it(signed, fake_goals):
    """Rule 3: the now figure and On track, and no Plan for today, which would say the same figure twice."""
    goal = one_goal(signed, fake_goals, latest=82.0, should_be_today=82.0, ahead_by=0.0, days_ahead=0,
                    vs_plan="on the line", plan_line="On the plan line today, at 82 kg.")
    assert (goal["verdict"], goal["small"]) == ("On track", f"Now 82{NB}kg. 18 kg to go.")
    assert goal["way"] == {"says": f"Now 82{NB}kg. It started at 80{NB}kg. The goal is 100{NB}kg.", "mark": True}
    assert [term for term, _ in goal["facts"]] == ["Measured by", "Started at", "Pace needed", "Pace so far", "Likely date"]


def test_a_goal_with_nothing_logged_says_so_and_shows_no_figure_for_now(signed, fake_goals):
    goal = one_goal(signed, fake_goals, **TOO_FEW, **NOTHING_LOGGED)
    assert (goal["verdict"], goal["well"], goal["small"]) == ("Nothing logged yet", False, "")
    assert goal["way"]["says"] == f"Nothing logged yet. From 80{NB}kg to 100{NB}kg." and goal["path"] is None
    assert "Measured by" not in dict(goal["facts"]) and goal["facts"][0] == ("Started at", f"80{NB}kg on 1 Nov")
    assert goal["notes"] == [EARLY] and goal["name"].endswith(" by 2 Feb")


ASK = "Ask your AI how to get there."  # the lead's ruling (pass B13)


@pytest.mark.parametrize("status, verdict, well, means", [
    ("reached", "Reached", True, REACHED_IT),
    ("on track", "On track", True, LIKELY),
    ("behind", "", False, NOT_LIKELY),
    ("not enough data", "Too early to say", False, EARLY),
])
def test_a_goal_says_its_verdict_once_and_what_it_means(signed, fake_goals, status, verdict, well, means):
    """Each of the four statuses with its verdict and its meaning, a short line of the page's own. The sentence the service
    writes for an assistant is not on the page. Only one short of its target adds the line to
    ask, after the facts, and it names no figure of its own."""
    more = {"not enough data": TOO_FEW, "reached": REACHED}.get(status, {"projected_note": None})
    fake_goals([numbers(1, **{"vs_plan": "behind", "status": status, **more})])
    page = signed.get("/goals").text
    goal = signed_in.goal(page, 1)
    assert (goal["verdict"], goal["well"]) == (verdict, well)
    assert goal["notes"] == [means, *([ASK] if status == "behind" else [])]
    assert signed_in.text(signed_in.panel(page, "Your goals")).count(verdict or "15 kg to go") == 1  # said once
    if status == "behind":
        assert parts_of(page, 1)[-4:] == ["note", "note", "form", "form"]
        assert not re.search(r"\d", ASK) and "Back Squat" not in ASK


def test_the_sentences_written_for_an_assistant_are_not_on_the_page(signed, fake_goals):
    """The service's note and its forecast are what an assistant says. The page has a line and a likely date of its own."""
    for values, said in (({"status": "on track"}, LIKELY), (TOO_FEW, EARLY)):
        goal = one_goal(signed, fake_goals, **{**values, "note": "A note the service gave.", "projected_note": "Its forecast."})
        assert "A note the service gave." not in str(goal) and "Its forecast." not in str(goal) and goal["notes"] == [said]


def test_the_now_figure_prints_what_plan_line_prints_widened_when_it_is(signed, fake_goals):
    """Rule 2: through show with page=True, widened exactly when formatting.widen([latest, should_be_today]) is. A body weight
    is a weigh-in, shown as it was logged whether the plan's figure beside it is widened or not."""
    wide = one_goal(signed, fake_goals, **{**WEIGHT, "latest": 79.01, "should_be_today": 78.9566})
    assert now_of(wide) == f"79.01{NB}kg"
    plain = one_goal(signed, fake_goals, **{**WEIGHT, "latest": 79.01, "should_be_today": 78.5})
    assert now_of(plain) == f"79.01{NB}kg"
    assert [dict(goal["facts"])["Plan for today"] for goal in (wide, plain)] == [f"78.96{NB}kg", f"78.5{NB}kg"]
    run = one_goal(signed, fake_goals, **{**RUN, "latest": 29.5 + 0.4 / 60, "should_be_today": 29.5 - 0.4 / 60})
    assert now_of(run) == "29:30.4"  # the two print 29:30, 0.8 s apart: tenths of a second
    assert formatting.widen([79.01, 78.9566], "bodyweight_derived")
    assert not formatting.widen([79.01, 78.5], "bodyweight_derived")


def test_the_row_holds_the_label_and_its_date_in_strong_and_then_the_figure(signed, fake_goals):
    fake_goals([numbers(1), numbers(2)])
    page = signed.get("/goals").text
    goal = signed_in.goal(page, 1)
    assert goal["name"] == "Back Squat 100 kg by 2 Feb" and goal["small"].startswith("Now ")
    assert [form["button"] for form in goal["forms"]] == ["I reached it", "Drop it"]
    # A stand-in read with no plan draws no path (numbers' path is empty): the row runs on without it.
    assert parts_of(page, 1) == ["name", "verdict", "way", "small", "facts", "note", "form", "form"]


def goals_page_state(state: str, monkeypatch) -> int:
    """One Goals state on the fixed day for the signed-in person, and their id. "four weeks" and "edge" are the
    sweeps' accounts; "nothing logged" a body weight goal from a given start; "line ended" a goal ten days past its date;
    "no goals" a new account."""
    from .test_pages_text import edge_account, four_week_account  # noqa: PLC0415

    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    uid = only_user().id
    if state == "four weeks":
        four_week_account(uid)
    elif state == "edge":
        edge_account(uid)
    elif state == "nothing logged":
        services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                "target_date": "2027-01-05"}, "claude")
    elif state == "line ended":
        services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                "target_date": "2026-11-13"}, "claude")
        services.log_bodyweight(uid, {"kg": 79, "date": "2026-11-10"}, "claude")
        later = FIXED_NOW + timedelta(days=10)
        monkeypatch.setattr(db, "utcnow", lambda: later)
    return uid


GOAL_STATES = ("four weeks", "edge", "nothing logged", "line ended", "no goals")


@pytest.mark.parametrize("state", GOAL_STATES)
def test_each_card_on_the_page_is_its_goal_charts_goal(signed, monkeypatch, state):
    """Goal by goal, on the fixed day: each row's parts against goal_charts' own fields, every day worded against
    goal_charts' today, the figures through show. The open goals are goal_charts', in its order."""
    uid = goals_page_state(state, monkeypatch)
    charted = services.goal_charts(uid)
    page, today = signed.get("/goals").text, charted["today"]
    found = [d.attrs["id"] for d in signed_in.main(page).find_all("details", "goal")]
    assert found == [f"goal-{g['goal_id']}" for g in charted["goals"]]
    assert bool(found) == (state != "no goals")
    for g in charted["goals"]:
        goal, q, by = signed_in.goal(page, g["goal_id"]), web.goal_quantity(g), formatting.on_day(g["target_date"], today)
        assert goal["name"] == f"{g['label']} by {by}"
        assert (goal["verdict"], goal["well"]) == (verdict_of(g), g["status"] in ("on track", "reached"))
        assert goal["notes"] == [signed_in_web.PAST if g["line_ended"] and g["status"] != "reached" else web.goal_words(g)["means"],
                                 *([ASK] if g["status"] == "behind" and not g["line_ended"] else [])]
        assert goal["facts"] == fact_rows(g, today)
        start, target = (formatting.show(g[field], q, page=True) for field in ("start_value", "target_value"))
        if g["latest"] is None:
            assert goal["small"] == "" and goal["way"]["says"] == f"Nothing logged yet. From {start} to {target}."
            continue
        wide = formatting.widen([g["latest"], g["should_be_today"]], q)
        now = formatting.show(g["latest"], q, page=True, widened=wide)
        left = formatting.show(abs(g["target_value"] - g["latest"]), q) + (" faster" if q == "goal_time" else "")
        assert goal["small"] == f"Now {now}.{'' if g['status'] == 'reached' else f' {left} to go.'}"
        assert goal["way"] == {"says": f"Now {now}. It started at {start}. The goal is {target}.", "mark": not g["line_ended"]}


@pytest.mark.parametrize("state", ["four weeks", "edge", "line ended"])
def test_rule_2_on_the_real_page_the_now_figure_is_plan_lines(signed, monkeypatch, state):
    """Each real goal, on the four-week account, the edge account (every kind, on the line) and past its
    date: the now figure, its no-break space made plain, is the figure plan_line gives for now."""
    goals_page_state(state, monkeypatch)
    page = signed.get("/goals").text
    goals = services.goal_charts(only_user().id)["goals"]
    assert goals
    for g in goals:
        now = now_of(signed_in.goal(page, g["goal_id"])).replace(NB, " ")
        said = re.match(r"(?:On the plan line today, at )?(.+?)(?: now against | now, at the target\.| now, from |\.$)",
                        g["plan_line"]).group(1)
        assert now == said, (now, g["plan_line"])
    if state == "four weeks":
        assert now_of(signed_in.goal(page, 1)) == f"78.6{NB}kg"  # the last weigh-in of the 28
    if state == "edge":
        assert {g["kind"] for g in goals} == {"bodyweight", "lift", "cardio_best", "measurement"}


def test_a_goal_on_track_and_short_of_todays_plan_says_one_verdict(signed, monkeypatch):
    """Section E1's case on the fixed day, with a second weigh-in today of 79.3 kg: short of the plan line today, and on track
    by projection. One verdict, never behind (signed-in-look.md, decision 2), with the plan's figure for today in the goal."""
    from .test_pages_text import parse, tr  # noqa: PLC0415 - test_pages_text imports test_web

    uid = goals_page_state("four weeks", monkeypatch)
    assert "error" not in services.log_bodyweight(uid, {"kg": 79.3, "date": "2026-11-10", "mode": "reading"}, "claude")
    [held] = [g for g in services.goal_charts(uid)["goals"] if g["goal_id"] == 1]
    assert (held["status"], held["vs_plan"]) == ("on track", "behind")
    [goal] = [d for d in parse(signed.get("/goals").text).find_all("details", "goal") if d.attrs["id"] == "goal-1"]
    said = tr.squash(goal.text()).replace(NB, " ")
    assert said.startswith("Body weight 77 kg by 5 Jan On track") and "ehind" not in said and "Now 79.3 kg. 2.3 kg to go." in said
    # 79.9 kg less 27 of the plan's 83 days of 2.9 kg is 78.957 kg.
    assert signed_in.facts(goal)["Plan for today"] == "79 kg"


def test_a_goal_past_its_date_says_the_target_and_no_days(signed, monkeypatch):
    goals_page_state("line ended", monkeypatch)
    [g] = services.goal_charts(only_user().id)["goals"]
    assert g["line_ended"] is True and g["days_ahead"] is None
    goal = signed_in.goal(signed.get("/goals").text, g["goal_id"])
    assert (goal["verdict"], goal["well"]) == ("", False)
    assert goal["way"] == {"says": f"Now 79{NB}kg. It started at 80{NB}kg. The goal is 75{NB}kg.", "mark": False}  # no plan of today
    assert (goal["name"], goal["small"]) == ("Body weight 75 kg by 13 Nov", f"Now 79{NB}kg. 4 kg to go.")
    assert goal["facts"][0] == ("Measured by", "the latest weigh-in")
    # Nothing is left to be done by that date, so it does not say to ask.
    assert goal["notes"] == ["The date has passed. You did not reach this target."]


@pytest.mark.parametrize("first, again", [("dropped", "dropped"), ("hit", "hit"), (None, "open")],
                         ids=["dropped twice", "hit twice", "open goal reopened"])
def test_a_status_set_to_what_it_already_is_writes_nothing_and_says_nothing(client, first, again):
    """The second post changes nothing: no set_goal call, the address marked unchanged, the page calm with no saved
    words. The first post, when there is one, still says its words."""
    sign_in(client, zone=None)
    uid = only_user().id
    made = services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                   "target_date": (today_of(only_user()) + timedelta(days=30)).isoformat()}, "claude")
    if first:
        r = set_status(client, made["id"], first)
        assert r.headers["location"] == SITE + f"/goals?saved={first}"
        assert f'<p class="ok">{web.GOAL_SAVED[first]}</p>' in client.get(r.headers["location"]).text
    before = [g.closed_at for g in rows(Goal, uid)]
    writes = len(calls(uid))
    r = set_status(client, made["id"], again)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=unchanged"
    assert len(calls(uid)) == writes and [g.closed_at for g in rows(Goal, uid)] == before
    assert [g.status for g in rows(Goal, uid)] == [again]
    page = client.get(r.headers["location"]).text
    assert 'class="ok' not in page and '<body class="calm" data-time-zone="missing" id="top">' in page


def test_a_status_that_changes_still_goes_through_set_goal(signed):
    uid = only_user().id
    made = services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                   "target_date": (today_of(only_user()) + timedelta(days=30)).isoformat()}, "claude")
    for status in ("hit", "open", "dropped", "hit"):
        r = set_status(signed, made["id"], status)
        assert r.headers["location"] == SITE + f"/goals?saved={status}", status
    assert calls(uid) == [("set_goal", True, None)] * 4


def test_the_page_runs_head_strips_goals_closed_the_amounts_then_set_a_goal(signed, monkeypatch):
    """The markup order: the page's name, the saved line, each goal note, then the board: Your goals with the open ones and
    the closed ones in it, the daily and weekly amounts, and Set a goal last, an aside named by its h2, when it is asked for."""
    uid = goals_page_state("four weeks", monkeypatch)
    services.set_goal(uid, {"goal_id": 3, "status": "dropped"}, "claude")
    shape = lambda n: (n.tag, n.classes, n.attrs.get("id"), n.attrs.get("aria-labelledby"))  # noqa: E731
    for asked in ("", "&kind=lift"):
        page = signed.get(f"/goals?saved=goal&notes=duplicate,start{asked}").text
        *strips, board = signed_in.main(page).elements()
        assert [shape(n) for n in strips] == [
            ("header", ["head", "plain"], None, None), ("p", ["ok"], None, None),
            ("p", ["notice", "goal-note"], None, None), ("p", ["notice", "goal-note"], None, None)]
        assert [(n.tag, n.text()) for n in strips[0].elements()] == [("h1", "Goals")]
        assert signed_in.panels(page) == ["Your goals", "Targets"]
        goals, amounts, *form = board.elements()
        assert shape(goals) == ("section", ["panel", "whole"], None, "goals-title")
        assert goals.elements()[0].attrs["id"] == "goals-title"
        [held] = goals.find_all("ul", "list")
        assert held.attrs.get("aria-label") == "Open goals"
        assert [li.elements()[0].attrs["id"] for li in held.elements()] == ["goal-1", "goal-2"]
        assert [goal_id for goal_id, *_ in closed_rows(page)] == ["goal-3"]
        assert page.index('id="goal-2"') < page.index("Closed goals") < page.index('id="targets"')
        aside = ("aside", ["panel", "whole", "set-goal"], "set-goal", "set-goal-title")
        assert [shape(n) for n in form] == ([aside] if asked else [])
        heads = [n.elements()[0] for n in form]
        assert [(h.tag, h.attrs["id"]) for h in heads] == ([("h2", "set-goal-title")] if asked else [])


def test_the_page_reads_goal_charts_once_and_its_date_is_the_pages(signed, monkeypatch):
    """Hardening D6: one read, goal_charts, the open goals and the closed ones on its one date. get_goals is never
    read, so the two can no longer name two dates across the person's midnight."""
    got, charted = [], []

    def charts(*args):
        charted.append(args)
        return {**charts_result([numbers(1, target_date="2029-02-02")], CLOSED), "today": "2028-01-01"}

    monkeypatch.setattr(services, "get_goals", lambda *a: got.append(a) or {**goals_result(closed=CLOSED),
                                                                             "today": "2026-12-31"})
    monkeypatch.setattr(services, "goal_charts", charts)
    page = signed.get("/goals").text
    assert got == [] and len(charted) == 1 and signed_in.goal(page, 1)["name"].endswith(" by 2 Feb 2029")
    # A closed day worded against goal_charts' date, over a year on.
    assert [said for _, _, said, _ in closed_rows(page)] == ["Reached on 5 Nov 2026", "Dropped on 6 Nov 2026"]


def test_a_goal_charts_failure_is_a_404_page(signed, monkeypatch):
    monkeypatch.setattr(services, "goal_charts", lambda *a: {"error": "no_account", "message": "x", "fix": "y"},
                        raising=False)
    r = signed.get("/goals")
    assert r.status_code == 404 and "There is nothing here." in r.text


# ================================================================ Goals B (pass B13): the chart, the facts, closed

# A stand-in read's path: the plan from start to target through today, the actual line ending at today below the
# goal's latest (85), so the ring at today shows latest, not the series' last value.
PATH = {"plan": [{"date": "2026-11-01", "value": 80.0}, {"date": "2026-11-10", "value": 82.0},
                 {"date": "2027-02-02", "value": 100.0}],
        "actual": [{"date": "2026-11-01", "value": 80.0}, {"date": "2026-11-05", "value": 83.0},
                   {"date": "2026-11-10", "value": 84.0}]}
LEGEND = {"plan": (["key", "line", "plan"], "Plan line"), "line": (["key", "line"], "Actual"),
          "dot": (["key", "dot-key"], "Actual"), "projection": (["key", "line", "projection"], "Projection"),
          "today": (["key", "line", "today"], "Today")}


def fact_rows(g: dict, today: str) -> list[tuple[str, str]]:
    """The facts a goal holds once it is open, worked out here from goal_charts' own fields. Plan for today prints what
    plan_line prints (rule 2), and is left out on the line (rule 3) and once the date is past; each missing fact has its own
    words, and one with nothing logged has no figure for now."""
    q = web.goal_quantity(g)
    wide = g["latest"] is not None and formatting.widen([g["latest"], g["should_be_today"]], q)

    def pace(value, missing):
        if value is None:
            return missing
        if g["kind"] == "cardio_best":
            return formatting.show(value, "time_pace", page=True)
        return f"{formatting.show(value, 'rate', page=True)}{NB}{g['unit']} a week"

    now = web.goal_words(g)["now"]
    out = [("Measured by", now.removeprefix("now, "))] if now else []
    start = formatting.show(g["start_value"], q, page=True)
    out.append(("Started at", f"{start} on {formatting.on_day(g['start_date'], today)}"))
    if g["vs_plan"] != "on the line" and not g["line_ended"]:
        out.append(("Plan for today", formatting.show(g["should_be_today"], q, page=True, widened=wide)))
    return out + [("Pace needed", pace(g["needed_per_week"], "Not worked out yet")),
                  ("Pace so far", pace(g["actual_per_week"], "Not enough data yet")),
                  *([] if g["line_ended"] or g["status"] == "reached" else [("Likely date", likely_of(g, today))])]


def likely_of(g: dict, today: str) -> str:
    """The days a goal is likely reached on, from the range goal_charts gives, worked out here."""
    if not g["projected_range"]:
        return "Not known yet"
    first, last = (one and formatting.on_day(one, today) for one in (g["projected_range"]["from"], g["projected_range"]["to"]))
    return f"{first} at the soonest" if last is None else first if first == last else f"By {last}" if g["projected_range"]["from"] == today else f"{first} to {last}"


def now_of(goal: dict) -> str:
    """The figure a goal stands at on its row, without what it is called."""
    return re.match(rf"Now (\S+?(?:{NB}\S+)?)\.(?: |$)", goal["small"]).group(1)


def verdict_of(g: dict) -> str:
    """A goal's one verdict (signed-in-look.md, decision 2), from goal_charts' own fields."""
    if g["latest"] is None:
        return "Nothing logged yet"
    return {"reached": "Reached", "on track": "Ahead" if g["vs_plan"] == "ahead" else "On track", "behind": "",
            "not enough data": "Too early to say"}[g["status"]]


def parts_of(page: str, goal_id: int) -> list[str]:
    """What a goal's row holds, closed and then open, in the order a person meets it."""
    [held] = [d for d in signed_in.main(page).find_all("details", "goal") if d.attrs["id"] == f"goal-{goal_id}"]
    kinds = {("strong", ""): "name", ("em", ""): "verdict", ("svg", "way"): "way", ("small", ""): "small",
             ("div", "trail"): "path", ("dl", "facts"): "facts", ("form", ""): "form"}
    return ["note" if n.classes == ["note"] else next(said for kind, said in kinds.items() if n.is_(*kind))
            for n in held.iter() if n.classes == ["note"] or any(n.is_(*kind) for kind in kinds)]


def drawing_marks(page: str, goal_id: int) -> dict:
    """Where a goal's path puts its marks, all across in % and down in px: the 2 ends of its plan, the dot at its target, the
    dot it ends on, and each day a finger reads."""
    [held] = [d for d in signed_in.main(page).find_all("details", "goal") if d.attrs["id"] == f"goal-{goal_id}"]
    [trail] = held.find_all("div", "trail")
    [plan] = trail.find_all("path", "plan")
    x1, y1, x2, y2 = map(float, re.fullmatch(r"M(\S+) (\S+)L(\S+) (\S+)", plan.attrs["d"]).groups())
    dots = {cls: [(float(c.attrs["cx"].rstrip("%")), float(c.attrs["cy"])) for c in trail.find_all("circle", cls)]
            for cls in ("dot", "sun")}
    return {"plan": [(x1 / 3, y1), (x2 / 3, y2)], "target": dots["dot"], "last": dots["sun"],  # the plan's box is 300 wide
            "days": [(x, y) for x, y, *_ in json.loads(trail.attrs["data-points"])]}


@pytest.mark.parametrize("state", ["four weeks", "edge", "nothing logged", "line ended"])
def test_each_goal_chart_is_its_read_drawn_on_the_pages_today(signed, monkeypatch, state):
    """Each real goal on the fixed day: its path reads the days and figures of the read's path.actual and no others, the
    figures unwidened, its last dot stands on the last of them, its plan runs from the start to the dot at the target, whose
    words are the target's, and its name and its 2 ends say from which day to which. With no day to draw there is none."""
    uid = goals_page_state(state, monkeypatch)
    charted = services.goal_charts(uid)
    today, page = charted["today"], signed.get("/goals").text
    assert charted["goals"]
    for g in charted["goals"]:
        q, goal, actual = web.goal_quantity(g), signed_in.goal(page, g["goal_id"]), g["path"]["actual"]
        if not actual:
            assert (goal["path"], goal["ends"]) == (None, []) and goal["way"] is not None
            continue
        ends = [formatting.on_day(g[field], today) for field in ("start_date", "target_date")]
        assert goal["path"] == {
            "name": f"{g['label']}. From {ends[0]} to {ends[1]}, with the plan as a dashed line.", "plan": True,
            "reads": [(formatting.on_day(p["date"], today), formatting.show(p["value"], q, page=True)) for p in actual],
            "words": [formatting.show(g["target_value"], q, page=True)]}
        assert goal["ends"] == ends
        assert actual[-1]["value"] == pytest.approx(g["latest"], abs=0.005)  # the last day drawn is where it stands
        drawn = drawing_marks(page, g["goal_id"])
        [(first_x, first_y), (last_x, last_y)] = drawn["plan"]
        assert (first_x, last_x) == (0, 100) and drawn["target"] == [(100, last_y)]
        assert (last_y > first_y) == (g["direction"] == "down")  # down the page is a lower figure
        [last] = drawn["last"]
        assert last == pytest.approx(drawn["days"][-1], abs=0.1)
        across = [(date.fromisoformat(p["date"]) - date.fromisoformat(g["start_date"])).days for p in actual]
        whole = (date.fromisoformat(g["target_date"]) - date.fromisoformat(g["start_date"])).days
        assert [x for x, _ in drawn["days"]] == pytest.approx([100 * n / whole for n in across], abs=0.05)


def test_the_four_week_charts_on_the_fixed_day(signed, monkeypatch):
    """The three goals of the four weeks: each a line of its days, and the body weight goal in full, by hand. It goes from 79.9
    kg to 78.6, its last weigh-in. The plan is 2.9 kg over 83 days: 78.957 kg on day 27, so it is ahead, and 1.6 kg over the
    8 weeks left is 0.2 a week."""
    goals_page_state("four weeks", monkeypatch)
    page = signed.get("/goals").text
    assert [len(signed_in.goal(page, goal_id)["path"]["reads"]) for goal_id in (1, 2, 3)] == [28, 6, 4]
    weight = signed_in.goal(page, 1)
    assert weight["path"].pop("reads")[-1] == ("10 Nov", f"78.6{NB}kg") and len(weight.pop("forms")) == 2
    assert weight == {
        "name": "Body weight 77 kg by 5 Jan", "verdict": "Ahead", "well": True,
        "small": f"Now 78.6{NB}kg. 1.6 kg to go.",
        "way": {"says": f"Now 78.6{NB}kg. It started at 79.9{NB}kg. The goal is 77{NB}kg.", "mark": True},
        "facts": [("Measured by", "the latest weigh-in"), ("Started at", f"79.9{NB}kg on 14 Oct"), ("Plan for today", f"79{NB}kg"),
                  ("Pace needed", f"-0.2{NB}kg a week"), ("Pace so far", f"-0.29{NB}kg a week"), ("Likely date", "13 Dec at the soonest")],
        "notes": ["You can still reach it by this date."],
        "path": {"name": "Body weight 77 kg. From 14 Oct to 5 Jan, with the plan as a dashed line.", "plan": True, "words": [f"77{NB}kg"]},
        "ends": ["14 Oct", "5 Jan"]}


def test_a_goal_set_today_draws_its_plan_and_one_dot_or_no_path(signed, monkeypatch):
    """The edge account's goals set today: one point at most in path.actual. One is a dot with its plan beside it, none is no
    path, and each still draws its way to the target, where it stands at its start."""
    uid = goals_page_state("edge", monkeypatch)
    page = signed.get("/goals").text
    single = [g for g in services.goal_charts(uid)["goals"] if not g["projection"]]
    assert len(single) >= 3
    for g in single:
        actual, goal = g["path"]["actual"], signed_in.goal(page, g["goal_id"])
        assert len(actual) <= 1 and g["latest"] is not None and g["projected_date"] is None
        now = formatting.show(g["latest"], web.goal_quantity(g), page=True)
        assert goal["way"]["says"].startswith(f"Now {now}. It started at {now}. The goal is ") and goal["way"]["mark"]
        assert (goal["path"] is None) == (not actual)
        if actual:
            assert [figure for _, figure in goal["path"]["reads"]] == [now] and goal["path"]["plan"]
            marks = drawing_marks(page, g["goal_id"])
            assert marks["last"] == [pytest.approx(marks["plan"][0])]  # on its first day, where its plan begins


def test_a_goal_with_nothing_logged_draws_its_way_and_no_path(signed, monkeypatch):
    uid = goals_page_state("nothing logged", monkeypatch)
    [g] = services.goal_charts(uid)["goals"]
    page = signed.get("/goals").text
    goal = signed_in.goal(page, g["goal_id"])
    assert (goal["path"], goal["ends"]) == (None, [])
    assert goal["way"] == {"says": f"Nothing logged yet. From 80{NB}kg to 75{NB}kg.", "mark": True}
    [way] = signed_in.panel(page, "Your goals").find_all("svg", "way")
    assert [r.attrs["width"] for r in way.find_all("rect", "eaten")] == ["0%"]  # none of the way is drawn as gone


def test_a_day_it_may_be_reached_is_a_fact_and_drawn_on_no_path(signed, fake_goals):
    """No range of days: the likely date is not known yet. A range with no last day: it says its first. Neither
    is on the drawing, which is the same for both and ends on the target's date."""
    soonest = "The soonest is Sun 10 Jan 2027."
    fake_goals([numbers(1, path=PATH, projection=None, status="behind", fit=None, **NO_DAY),
                numbers(2, path=PATH, projected_date=None, projection={"projected": 95.0}, status="behind",
                        fit={"today": 84.5, "per_day": 0.125}, projected_note=soonest,
                        projected_range={"from": "2027-01-10", "to": None, "days_of_history": 42})])
    page = signed.get("/goals").text
    none, to_date = (signed_in.goal(page, goal_id) for goal_id in (1, 2))
    assert none["path"] == to_date["path"] == {
        "name": "Back Squat 100 kg. From 1 Nov to 2 Feb, with the plan as a dashed line.", "plan": True, "words": [f"100{NB}kg"],
        "reads": [("1 Nov", f"80{NB}kg"), ("5 Nov", f"83{NB}kg"), ("10 Nov", f"84{NB}kg")]}
    assert none["ends"] == to_date["ends"] == ["1 Nov", "2 Feb"]
    assert drawing_marks(page, 1) == drawing_marks(page, 2)
    assert none["notes"] == to_date["notes"] == [NOT_LIKELY, ASK] and soonest not in page
    assert [dict(goal["facts"])["Likely date"] for goal in (none, to_date)] == ["Not known yet", "10 Jan at the soonest"] and "most likely reached" not in page


def test_a_projected_date_far_past_the_target_is_said_in_full_and_the_path_ends_at_the_target(signed, fake_goals):
    """A projected date years past the target: the likely date keeps the real days, each with its year, and the drawing still ends on the target's."""
    said = "Going by the entries so far it is most likely reached on Fri 1 Jun 2029."
    far = {"path": PATH, "projected_date": "2029-06-01", "status": "behind", "fit": {"today": 84.5, "per_day": 0.05},
           "projected_range": {"from": "2028-01-01", "to": "2031-01-01", "days_of_history": 42}, "projected_note": said}
    fake_goals([numbers(1, **far), numbers(2, path=PATH)])
    page = signed.get("/goals").text
    goal = signed_in.goal(page, 1)
    assert goal["facts"][-1] == ("Likely date", "1 Jan 2028 to 1 Jan 2031") and goal["notes"] == [NOT_LIKELY, ASK] and goal["ends"] == ["1 Nov", "2 Feb"]
    marks = drawing_marks(page, 1)
    assert marks == drawing_marks(page, 2) and marks["plan"][1][0] == 100 and marks["days"][-1][0] < 100


def test_the_plans_mark_is_named_where_it_stands_and_only_where_a_goal_draws_it(signed, fake_goals):
    """The word Plan stands under the dashed mark of each bar that has one, and each drawing is named for a reader who cannot
    see it."""
    fake_goals([numbers(1, path=PATH), numbers(2, path=PATH, line_ended=True)])
    page = signed.get("/goals").text
    ways = [n for n in signed_in.panel(page, "Your goals").find_all("svg") if n.classes == ["way"]]
    assert [signed_in.goal(page, n)["way"]["mark"] for n in (1, 2)] == [True, False]
    assert [[t.text() for t in way.find_all("text")] for way in ways] == [["Plan"], []]
    drawings = [n for n in signed_in.panel(page, "Your goals").find_all("svg") if n.attrs.get("aria-hidden") != "true"
                and not n.inside("svg")]
    assert [n.classes for n in drawings] == [["way"], ["water"]] * 2
    assert all(n.attrs["role"] == "img" and all(signed_in.as_said(n, part) for part in ("title", "desc")) for n in drawings)


def test_a_stand_in_read_with_no_plan_draws_no_chart_and_no_legend():
    assert web.goal_chart(numbers(1), "2026-11-10") == {"svg": "", "legend": []}
    assert web.goal_chart(numbers(1, path=PATH), "2026-11-10")["legend"] == [
        (" ".join(LEGEND[k][0]), LEGEND[k][1]) for k in ("plan", "line", "projection", "today")]


def test_the_chart_takes_the_pages_one_today(signed, monkeypatch):
    """The path is drawn on goal_charts' today, the page's one date: the page reads no other (hardening D6)."""
    goal, reads = numbers(1, path=PATH), []
    for today in ("2026-11-10", "2028-01-01"):
        monkeypatch.setattr(services, "goal_charts", lambda *a, today=today: {**charts_result([goal]), "today": today})
        reads.append(signed_in.goal(signed.get("/goals").text, 1))
    assert [day for day, _ in reads[0]["path"]["reads"]] == ["1 Nov", "5 Nov", "10 Nov"]
    assert [day for day, _ in reads[1]["path"]["reads"]] == ["1 Nov 2026", "5 Nov 2026", "10 Nov 2026"]
    assert [one["ends"] for one in reads] == [["1 Nov", "2 Feb"], ["1 Nov 2026", "2 Feb"]]


FACT_STATES = {
    "lift": {}, "behind no date": {"status": "behind", **NO_DAY},
    "nothing worked out": {"needed_per_week": None, "actual_per_week": None, **TOO_FEW},
    "reached": REACHED, "reached in one session": {
        **REACHED, "projected_note": "Reached on Mon 9 Nov, in one session: an estimated max of 100 kg."},
    "weight widened": {**WEIGHT, "latest": 79.01, "should_be_today": 78.9566, "vs_plan": "behind",
                       "needed_per_week": -0.25, "actual_per_week": -0.29},
    "weight plain": {**WEIGHT, "latest": 79.01, "should_be_today": 78.5, "vs_plan": "behind"},
    "run widened": {**RUN, "latest": 29.5 + 0.4 / 60, "should_be_today": 29.5 - 0.4 / 60, "needed_per_week": -0.31,
                    "actual_per_week": -0.5},
    "waist": {**WAIST, "vs_plan": "behind"}, "heart": {**HEART, "vs_plan": "ahead"},
    "on the line": {"latest": 82.0, "should_be_today": 82.0, "ahead_by": 0.0, "days_ahead": 0,
                    "vs_plan": "on the line"},
    "nothing logged": {**TOO_FEW, **NOTHING_LOGGED},
}


@pytest.mark.parametrize("state", sorted(FACT_STATES))
def test_each_fact_is_its_reads_field_cell_by_cell(signed, fake_goals, state):
    """The facts, term by term, against the read's own fields: what now is, the start with its day, Plan for today
    (rule 2's figure, left out on the line), the paces a week, when it is likely reached, and each missing
    fact's words. Under them, what the goal's standing means."""
    values = FACT_STATES[state]
    goal = one_goal(signed, fake_goals, **values)
    held = numbers(1, **values)
    assert goal["facts"] == fact_rows(held, "2026-11-10")
    assert goal["notes"][0] == web.goal_words(held)["means"]


def test_the_facts_words_for_each_missing_fact_and_a_reached_goal(signed, fake_goals):
    goal = one_goal(signed, fake_goals, **FACT_STATES["nothing worked out"])
    assert goal["facts"][-3:] == [("Pace needed", "Not worked out yet"), ("Pace so far", "Not enough data yet"), ("Likely date", "Not known yet")]
    assert goal["notes"] == [EARLY]
    for state in ("reached", "reached in one session"):
        goal = one_goal(signed, fake_goals, **FACT_STATES[state])
        assert (goal["verdict"], goal["notes"]) == ("Reached", [REACHED_IT]) and "Likely date" not in dict(goal["facts"])
    goal = one_goal(signed, fake_goals)
    assert goal["facts"][1] == ("Started at", f"80{NB}kg on 1 Nov")
    assert goal["notes"] == [LIKELY] and goal["facts"][-1] == ("Likely date", "20 Dec to 20 Jan")


def test_plan_for_today_prints_the_figure_plan_line_prints_widened_and_not(signed, fake_goals):
    """Rule 2: Plan for today is the plan figure plan_line prints, widened when it would read the same as the figure for now."""
    for state, plan, now in (("weight widened", f"78.96{NB}kg", f"79.01{NB}kg"), ("weight plain", f"78.5{NB}kg", f"79.01{NB}kg"),
                             ("run widened", "29:29.6", "29:30.4")):
        goal = one_goal(signed, fake_goals, **FACT_STATES[state])
        assert (dict(goal["facts"])["Plan for today"], now_of(goal)) == (plan, now), state


@pytest.mark.parametrize("state", ["four weeks", "edge", "line ended"])
def test_plan_for_today_on_the_real_page_is_the_plan_figure_plan_line_says(signed, monkeypatch, state):
    """Each real goal off its plan: Plan for today, its no-break space made plain, is the plan figure in plan_line. On the
    line there is none (rule 3), and none once the date is past: plan_line then says how far there was to go and the date, and
    the way to it says the target."""
    uid = goals_page_state(state, monkeypatch)
    page = signed.get("/goals").text
    goals = services.goal_charts(uid)["goals"]
    for g in goals:
        goal = signed_in.goal(page, g["goal_id"])
        plan = dict(goal["facts"]).get("Plan for today")
        if g["vs_plan"] == "on the line":
            assert plan is None and len(goal["facts"]) == 5
            continue
        if g["line_ended"]:
            assert g["plan_line"] == "79 kg now, from 80 kg: 4 kg to go. The date was Fri 13 Nov."
            assert plan is None and goal["way"]["says"].replace(NB, " ").endswith("The goal is 75 kg.")
            continue
        said = re.search(r" now against (?:the target of )?(.+?)(?: on the plan line today)?: ", g["plan_line"]).group(1)
        assert plan.replace(NB, " ") == said, (goal["facts"], g["plan_line"])
    if state == "four weeks":
        assert dict(signed_in.goal(page, 1)["facts"])["Plan for today"] == f"79{NB}kg"
    if state == "edge":
        assert {g["vs_plan"] for g in goals} == {"on the line"}


def test_rule_3_leaves_out_plan_for_today_on_the_line_only(signed, fake_goals):
    terms = lambda goal: [term for term, _ in goal["facts"]]  # noqa: E731
    assert terms(one_goal(signed, fake_goals, **FACT_STATES["on the line"])) == ["Measured by", "Started at", "Pace needed", "Pace so far", "Likely date"]
    for vs_plan in ("ahead", "behind"):
        assert terms(one_goal(signed, fake_goals, vs_plan=vs_plan)) == [
            "Measured by", "Started at", "Plan for today", "Pace needed", "Pace so far", "Likely date"], vs_plan


def test_a_passed_target_date_leaves_the_target_and_no_plan_for_today(signed, monkeypatch):
    """Ten days past the date: should_be_today is the target, which the row says already, so there is no plan for today and
    no mark for one, and Needed has nothing to work out."""
    uid = goals_page_state("line ended", monkeypatch)
    [g] = services.goal_charts(uid)["goals"]
    assert g["line_ended"] and g["should_be_today"] == g["target_value"] == 75
    goal = signed_in.goal(signed.get("/goals").text, g["goal_id"])
    assert goal["facts"] == [("Measured by", "the latest weigh-in"), ("Started at", f"80{NB}kg on 10 Nov"),
                             ("Pace needed", "Not worked out yet"), ("Pace so far", "Not enough data yet")]
    assert goal["way"] == {"says": f"Now 79{NB}kg. It started at 80{NB}kg. The goal is 75{NB}kg.", "mark": False}


@pytest.mark.parametrize("state", GOAL_STATES)
def test_the_line_to_ask_holds_no_label_and_no_figure_in_every_state_that_shows_it(signed, monkeypatch, state):
    """Wherever a goal is short of its target by projection, the one line, last under the facts, in the lead's words: no
    label and no figure. Nowhere else."""
    uid = goals_page_state(state, monkeypatch)
    if state == "edge":  # its body weight stands still: a weigh-in 27 days ago too, and the goal set 28 days ago
        assert "error" not in services.log_bodyweight(uid, {"kg": 80, "date": "2026-10-14"}, "claude")
        with db.session_scope() as s:
            s.query(Goal).filter_by(user_id=uid, kind="bodyweight").one().start_date = FIXED_NOW.date() - timedelta(days=28)
    page = signed.get("/goals").text
    goals = services.goal_charts(uid)["goals"]
    for g in goals:
        notes = signed_in.goal(page, g["goal_id"])["notes"]
        if g["status"] != "behind" or g["line_ended"]:  # nothing is left to be done by a date that is past
            assert ASK not in notes and len(notes) == 1
            continue
        assert notes[1:] == [ASK] and parts_of(page, g["goal_id"])[-4:] == ["note", "note", "form", "form"]
        assert g["label"] not in ASK and not re.search(r"\d", ASK)
        assert "gap" not in ASK and "track" not in ASK
    assert any(g["status"] == "behind" for g in goals) == (state in ("edge", "line ended"))
    assert page.count(ASK) == sum(g["status"] == "behind" and not g["line_ended"] for g in goals)


def test_a_goal_runs_its_row_path_facts_the_line_to_ask_and_actions(signed, fake_goals):
    fake_goals([numbers(1, path=PATH), numbers(2, path=PATH, status="behind")])
    page = signed.get("/goals").text
    parts = ["name", "verdict", "way", "small", "path", "facts", "note"]
    assert parts_of(page, 1) == [*parts, "form", "form"]
    assert parts_of(page, 2) == [*(part for part in parts if part != "verdict"), "note", "form", "form"]
    assert signed_in.goal(page, 2)["notes"] == [NOT_LIKELY, ASK]


def closed_rows(page: str) -> list[tuple]:
    """The closed goals as a person reads them, in the one row that opens on them: (the id, the label, what became of it and
    when, what its button sends)."""
    held = signed_in.row(signed_in.panel(page, "Your goals"), "Closed goals")
    items = held.find_all("li")
    assert signed_in.rows(signed_in.panel(page, "Your goals"))["Closed goals"] == str(len(items))
    out = []
    for li in items:
        name, said, actions = li.elements()
        sent = without_keys([signed_in.sends(form) for form in actions.find_all("form")])
        out.append((li.attrs["id"], name.text(), said.text(), sent))
    return out


def test_closed_goals_each_say_their_label_what_became_of_it_the_day_in_the_persons_zone_and_reopen(signed, fake_goals):
    """Each closed goal: its label, Reached or Dropped, the day it was closed in the person's own zone through on_day_utc
    (either side of their midnight), and Reopen, which sends its revision."""
    services.update_settings(only_user().id, {"time_zone": "Asia/Kolkata"}, "web")
    closed = [{**CLOSED[0], "closed_at": "2026-11-05T18:29:00+00:00", "revision": 3},   # 23:59 on Thu 5 Nov in India
              {**CLOSED[1], "closed_at": "2026-11-05T18:31:00+00:00"}]  # 00:01 on Fri 6 Nov
    fake_goals([numbers(1)], closed)
    page, token = signed.get("/goals").text, session_of(signed)["csrf"]
    assert closed_rows(page) == [
        ("goal-9", "Bench Press 80 kg", "Reached on 5 Nov", goal_forms(9, token, ("Reopen", "open"), revision="3")),
        ("goal-10", "Waist 85 cm", "Dropped on 6 Nov", goal_forms(10, token, ("Reopen", "open")))]


def test_a_closed_goal_without_a_closing_time_says_no_day(signed, fake_goals):
    fake_goals([], [{**CLOSED[0], "closed_at": None}])
    [(_, name, said, _)] = closed_rows(signed.get("/goals").text)
    assert (name, said) == ("Bench Press 80 kg", "Reached")


def test_no_goals_is_one_invitation_that_points_to_the_assistant_and_the_form(signed, fake_goals):
    from .test_pages_text import CLAUDE_SKIPS  # noqa: PLC0415

    fake_goals()
    page = signed.get("/goals").text
    [hello] = signed_in.main(page).find_all("section", "hello")
    assert signed_in.text(hello.find_all("h2")[0]) == "What are you after?"
    assert signed_in.text(hello.find_all("p", "lead")[0]) == (
        "Tell your AI in your own words. It sets the goal with you.")
    assert [c.text() for c in hello.find_all("code")] == ["Hey, help me set a goal in Spotter."]
    assert [(a.text(), a.attrs["href"]) for a in hello.find_all("a")] == [
        ("Add one here", "/goals?kind=bodyweight#set-goal")]
    assert signed_in.panel(page, "Your goals") is None and "Claude" not in page.split("<main")[1]
    assert "/goals" not in CLAUDE_SKIPS


def test_no_open_goals_beside_closed_goals_says_so_over_the_closed_ones(signed, fake_goals):
    """rev_b13: with closed goals and none open, Your goals says that none is open, then holds the closed ones, both rows,
    then how to set a new one. It counts none on track."""
    fake_goals([], CLOSED)
    page = signed.get("/goals").text
    goals = signed_in.panel(page, "Your goals")
    assert [(n.tag, n.classes) for n in goals.elements()] == [
        ("h2", []), ("p", ["note"]), ("div", ["list"]), ("div", ["new-goal"])]
    assert goals.elements()[1].text() == "No open goals." and "on track" not in goals.text()
    assert [goal_id for goal_id, *_ in closed_rows(page)] == ["goal-9", "goal-10"]
    assert goals.elements()[3].text() == "Want a new goal? Tell your AI. Add one here"
    assert not signed_in.main(page).find_all("section", "hello")


def test_a_closed_goals_label_and_a_paths_name_are_escaped_through_the_page(signed, fake_goals):
    """rev_b13: markup in a closed goal's label, and in an open goal's label where its path's name says it, reaches
    the page escaped, once."""
    fake_goals([numbers(1, label="<script>x</script>", path=PATH)], [{**CLOSED[0], "label": "<script>y</script>"}])
    page = signed.get("/goals").text
    assert "<script>x" not in page and "<script>y" not in page and "&amp;lt;" not in page
    [(_, name, _, _)] = closed_rows(page)
    assert name == "<script>y</script>" and page.count("&lt;script&gt;y&lt;/script&gt;") == 1  # read back as it was typed
    assert "<title>&lt;script&gt;x&lt;/script&gt;</title><desc>From " in page


def test_a_reopen_among_several_goals_reads_that_goal_alone(signed):
    """An open goal 12 beside a dropped goal 1: Reopen on goal 1 writes and says so; Reopen on goal 12 writes nothing.
    The status read is the one goal by its id (get_entry), its id parsed as set_goal parses it."""
    uid = only_user().id
    by = (today_of(only_user()) + timedelta(days=30)).isoformat()
    first = services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80, "target_date": by},
                              "claude")["id"]
    for n in range(11):  # each its own target: the same goal again is not set twice (idempotency.md decision 12)
        made = services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "target_value": 140 + n,
                                       "start_value": 100, "target_date": by}, "claude")["id"]
    services.set_goal(uid, {"goal_id": first, "status": "dropped"}, "claude")
    assert (first, made) == (1, 12)
    writes = len(calls(uid))
    r = set_status(signed, first, "open")
    assert r.headers["location"] == SITE + "/goals?saved=open" and len(calls(uid)) == writes + 1
    assert [g.status for g in rows(Goal, uid) if g.id == first] == ["open"]
    r = set_status(signed, made, "open")
    assert r.headers["location"] == SITE + "/goals?saved=unchanged" and len(calls(uid)) == writes + 1
    r = set_status(signed, f"0{first}", "open")
    assert r.headers["location"] == SITE + "/goals?saved=unchanged" and len(calls(uid)) == writes + 1


def test_another_persons_goal_is_never_read_as_unchanged(signed, make_user):
    """Their goal is open and the post says open: the read finds no goal of this person's by that id, so the post
    goes to set_goal, which answers not found. Their goal stays as it was."""
    me = only_user().id
    other = make_user()
    theirs = services.set_goal(other.id, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                          "target_date": (today_of(other) + timedelta(days=365)).isoformat()}, "claude")["id"]
    for status in ("open", "dropped"):
        r = set_status(signed, theirs, status)
        assert r.status_code == 404 and "There is nothing here." in r.text, status
    assert [g.status for g in rows(Goal, other.id)] == ["open"]
    assert [c[0] for c in calls(me)] == ["set_goal", "set_goal"]


def test_at_the_write_limit_a_status_that_changes_nothing_lands_as_unchanged(signed):
    """Ruled: nothing is written, so the post lands as unchanged, not refused. A status that changes is refused."""
    uid = only_user().id
    made = services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80,
                                   "target_date": (today_of(only_user()) + timedelta(days=30)).isoformat()},
                             "claude")["id"]
    with db.session_scope() as s:
        now = db.utcnow()
        s.add_all(CallLog(function="log_bodyweight", started_at=now, ms=1, ok=True, error_code=None, result_bytes=1,
                          user_id=uid) for _ in range(services.WRITE_LIMIT))
    writes = len(calls(uid))
    r = set_status(signed, made, "open")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=unchanged"
    assert len(calls(uid)) == writes
    r = set_status(signed, made, "dropped")
    assert r.status_code == 429 and [g.status for g in rows(Goal, uid)] == ["open"]


@pytest.mark.parametrize("field, wrong", [("calorie_target_kcal", "a\x00b"), ("protein_target_g", "12abc"),
                                          ("add_back_exercise_kcal", "yes")])
def test_the_amounts_form_with_a_record_no_form_draws_is_refused_and_keeps_what_was_typed(client, field, wrong):
    """What the form was drawn with is a number, nothing, or the switch's "on" (signed-in-look.md, 23)."""
    sign_in(client)
    before = only_user().calorie_target_kcal
    r = post(client, "/settings/targets", calorie_target_kcal="2100", **{f"drawn_{field}": wrong})
    assert r.status_code == 400 and web.TARGETS_ERROR_GENERAL in r.text and 'value="2100"' in r.text
    assert only_user().calorie_target_kcal == before
