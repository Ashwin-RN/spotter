"""How a lift has moved, on its page (contract plateau-read.md, package P2): the card "How it has moved" after the
tiles, one block per moved entry, on a weighted lift, a pull-up at no added weight, a hold beside its weighted record,
and a pull-up with both measures; a null figure draws no line; the same 12 weeks drawn and absent; lb; the filters on
unrounded figures; no verdict word; the Progress page and the day page unchanged by the read. Every test runs on a
fixed clock: Monday 16 November 2026, noon UTC, the same date in Asia/Kolkata."""

import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import db, services
from app.models import User
from app.services import progress

from . import signed_in, text_rules as tr
from .test_pages_text import parse
from .test_web import client, only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

TODAY = date(2026, 11, 16)
ZONE = "Asia/Kolkata"
NB = " "
VERDICT = re.compile(r"\b(stall\w*|plateau\w*|rising|holding|slow\w*)\b", re.IGNORECASE)  # decisions 1 and 10
NEW_BEST = re.compile(r"\bnew best", re.IGNORECASE)
ZERO_KG = re.compile(r"(?<![\d.,])0\s?kg")
KG = re.compile(r"\bkg\b")
BASIS = ["The best of the 28 days up to then."]


@pytest.fixture
def person(client, monkeypatch):
    """A signed-in person in Asia/Kolkata on the fixed day: (the client, their id)."""
    now = datetime(TODAY.year, TODAY.month, TODAY.day, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "utcnow", lambda: now)
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": ZONE}, "web")
    return client, uid


def ago(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def lifted(uid: int, days_ago: int, *sets) -> None:
    """Sets as (exercise, weight_kg, reps) or (exercise, weight_kg, None, time_s), each by its exact name."""
    rows = [{"exercise": x[0], "exact": True, "weight_kg": x[1],
             **({"reps": x[2]} if x[2] is not None else {"time_s": x[3]})} for x in sets]
    r = services.log_lifts(uid, {"date": ago(days_ago), "sets": rows, "new_session": True}, "claude")
    assert "error" not in r, r


def weigh(uid: int, days_ago: int, kg: float) -> None:
    assert "error" not in services.log_bodyweight(uid, {"kg": kg, "date": ago(days_ago)}, "web")


def eat(uid: int, days_ago: int, kcal: int) -> None:
    r = services.log_food(uid, {"date": ago(days_ago),
                                "entries": [{"description": "dal", "kcal": kcal, "estimated": False}]}, "web")
    assert "error" not in r, r


def in_lb(uid: int) -> None:
    with db.session_scope() as s:
        s.get(User, uid).weight_unit = "lb"


def squat_year(uid: int) -> None:
    """P1's squat_year: 70 kg estimated a year ago, 81.67 twelve weeks ago, 87.5 now."""
    lifted(uid, 370, ("Back Squat", 60, 5))
    lifted(uid, 100, ("Back Squat", 70, 5))
    lifted(uid, 2, ("Back Squat", 75, 5))


def main_of(markup: str):
    [main] = parse(markup).find_all("main")
    return main


MOVED = ("Best estimated max", "Most reps with no added weight", "Longest hold with no added weight", "12 weeks ago", "A year ago",
         "Your body weight", "Eaten a day, 12 weeks", "Sessions")


def moved(markup: str) -> list[tuple]:
    """The rows that say how a lift has moved, in order: (its name, its figure, {a term: its value}, the lines under them)."""
    top = signed_in.main(markup).find_all("section", "panel")[0]
    out = []
    for one in top.find_all("details"):
        head, inside = one.elements()
        name, *rest = [signed_in.text(e) for e in head.elements()]
        if name in MOVED:
            lists = inside.find_all("dl", "facts")
            held = [(signed_in.text(t), signed_in.text(v)) for dl in lists
                    for t, v in zip(dl.find_all("dt"), dl.find_all("dd"), strict=True)]
            out.append((name, " ".join(rest), held, [signed_in.text(p) for p in inside.find_all("p")]))
    return out


def page(client, slug: str) -> str:
    r = client.get(f"/progress/{slug}")
    assert r.status_code == 200
    return r.text


def test_a_weighted_lift_says_each_figure_in_a_row_of_its_own(person):
    """The best by its measure with its day and the sessions since, the best of the last 28 days, 12 weeks ago and a year ago each with
    its change to now, the sessions against the 12 weeks before; the best's day is a link to that day."""
    client, uid = person
    squat_year(uid)
    markup = page(client, "back-squat")
    assert signed_in.lift(markup)["panels"] == ["Estimated max", "Muscles", "New bests"]
    assert moved(markup) == [
        ("Best estimated max", "87.5 kg", [("Done on", "Sat 14 Nov"), ("Sessions since", "No sessions"), ("Best of the last 28 days", "87.5 kg")], []),
        ("12 weeks ago", "81.7 kg", [("Since then", "+5.8 kg (+7%)")], BASIS),
        ("A year ago", "70 kg", [("Since then", "+17.5 kg (+25%)")], BASIS),
        ("Sessions", "3", [("Last trained", "Sat 14 Nov"), ("In the last 12 weeks", "1"), ("In the 12 weeks before", "1")], [])]
    best = signed_in.row(signed_in.main(markup), "Best estimated max")
    assert [a.attrs["href"] for a in best.find_all("a")] == [f"/day/{ago(2)}"]
    # The page and the assistant say the same changes: the summary's words.
    summary = services.get_progress(uid, "Back Squat")["summary"]
    for change in ("+5.8 kg (+7%)", "+17.5 kg (+25%)"):
        assert change in summary and change in signed_in.text(signed_in.main(markup))


def test_a_pull_up_at_no_added_weight_says_its_most_reps(person):
    """A pull-up never above 0 kg goes by its most reps, never as 0 kg: no line is drawn, and the page says what a line starts from. A
    history shorter than 24 weeks says nothing of the 12 weeks before."""
    client, uid = person
    lifted(uid, 100, ("Pull-Up", 0, 5))
    lifted(uid, 3, ("Pull-Up", 0, 8), ("Pull-Up", 0, 6))
    markup = page(client, "pull-up")
    held = signed_in.lift(markup)
    assert (held["name"], held["figure"], held["notes"]) == ("Most reps", "8 reps", ["The line starts from a set with added weight."])
    assert moved(markup) == [
        ("Most reps with no added weight", "8 reps", [("Done on", "Fri 13 Nov"), ("Sessions since", "No sessions"), ("Best of the last 28 days", "8 reps")], []),
        ("12 weeks ago", "5 reps", [("Since then", "+3 reps (+60%)")], BASIS),
        ("Sessions", "2", [("Last trained", "Fri 13 Nov"), ("In the last 12 weeks", "1")], [])]
    assert not ZERO_KG.search(main_of(markup).text()) and not main_of(markup).find_all("svg")


def test_a_pull_up_with_both_measures_says_both_in_order(person):
    """A pull-up done at 0 kg and with added weight: the estimated max, then the most reps, each with its own sessions since."""
    client, uid = person
    lifted(uid, 10, ("Pull-Up", 0, 9))
    lifted(uid, 3, ("Pull-Up", 10, 5), ("Pull-Up", 0, 1))
    shown = moved(page(client, "pull-up"))
    assert [name for name, *_ in shown] == ["Best estimated max", "Most reps with no added weight", "Sessions"]
    assert shown[0][1:3] == ("11.7 kg", [("Done on", "Fri 13 Nov"), ("Sessions since", "No sessions"), ("Best of the last 28 days", "11.7 kg")])
    assert shown[1][1:3] == ("9 reps", [("Done on", "Fri 6 Nov"), ("Sessions since", "1"), ("Best of the last 28 days", "9 reps")])


def test_a_hold_says_its_longest_hold_at_no_added_weight_beside_its_weighted_record(person):
    """A plank whose record is a weighted set: the figure at the top is that set's, and a row of its own says the longest hold with no
    added weight. No estimated max on a hold's page."""
    client, uid = person
    lifted(uid, 100, ("Plank", 0, None, 60))
    lifted(uid, 5, ("Plank", 10, None, 120))
    lifted(uid, 3, ("Plank", 0, None, 90))
    markup = page(client, "plank")
    held = signed_in.lift(markup)
    assert held["panels"] == ["Longest hold", "Muscles", "New bests"] and held["figure"] == "120 s"
    assert dict(held["rows"])["Best set"] == "120 s at 10 kg"
    assert moved(markup) == [
        ("Longest hold with no added weight", "90 s", [("Done on", "Fri 13 Nov"), ("Sessions since", "No sessions"), ("Best of the last 28 days", "90 s")], []),
        ("12 weeks ago", "60 s", [("Since then", "+30 s (+50%)")], BASIS),
        ("Sessions", "3", [("Last trained", "Fri 13 Nov"), ("In the last 12 weeks", "1")], [])]
    assert "Estimated max" not in markup


def test_a_null_figure_draws_no_row(person):
    """One session today: no 12 weeks ago or year ago row and no 12 before. A lift last trained over 28 days ago: no best of the last 28
    days, and 12 weeks ago with no change. A lift with no measure says its sessions alone."""
    client, uid = person
    lifted(uid, 0, ("Deadlift", 100, 5))
    lifted(uid, 90, ("Front Squat", 60, 5))
    lifted(uid, 2, ("Bench Press", 40, 15))  # no set of 1 to 10 reps, and not a bodyweight lift
    assert moved(page(client, "deadlift")) == [
        ("Best estimated max", "116.7 kg", [("Done on", "Mon 16 Nov"), ("Sessions since", "No sessions"), ("Best of the last 28 days", "116.7 kg")], []),
        ("Sessions", "1", [("Last trained", "Mon 16 Nov"), ("In the last 12 weeks", "1")], [])]
    assert moved(page(client, "front-squat")) == [
        ("Best estimated max", "70 kg", [("Done on", "Tue 18 Aug"), ("Sessions since", "No sessions")], []),
        ("12 weeks ago", "70 kg", [], BASIS),
        ("Sessions", "1", [("Last trained", "Tue 18 Aug"), ("In the last 12 weeks", "No sessions")], [])]
    assert moved(page(client, "bench-press")) == [("Sessions", "1", [("Last trained", "Sat 14 Nov")], [])]


def test_the_same_12_weeks_drawn_with_each_figure_and_absent_with_none(person):
    """Body weight and calories over the same 12 weeks, a row each after the measures: each only with its figure. The weight now stands
    alone with no weigh-in near 12 weeks ago, and says so."""
    client, uid = person

    def same(slug: str) -> list[tuple]:
        return [one for one in moved(page(client, slug)) if one[0] in ("Your body weight", "Eaten a day, 12 weeks")]
    lifted(uid, 90, ("Back Squat", 70, 5))  # 12 weeks ago: a change over 12 weeks
    lifted(uid, 2, ("Back Squat", 75, 5), ("Deadlift", 100, 5))
    assert same("back-squat") == []
    weigh(uid, 0, 80)  # one end only: the weight now, and no change
    eat(uid, 10, 1800)
    assert same("back-squat") == [("Your body weight", "80 kg", [], ["No weigh-in near 12 weeks ago to set it beside."]),
                                  ("Eaten a day, 12 weeks", "1,800 kcal", [("Days logged", "1")], [])]
    # A lift with no change over 12 weeks has no same 12 weeks, though food is logged: get_progress gives it null.
    assert same("deadlift") == []
    weigh(uid, 6, 81)
    weigh(uid, 84, 82)
    eat(uid, 0, 1200)
    eat(uid, 83, 1500)
    assert same("back-squat") == [
        ("Your body weight", "80 kg", [("Since Mon 24 Aug", "-2 kg")], []),
        ("Eaten a day, 12 weeks", "1,650 kcal", [("Days logged", "2"), ("Left out", "today, which is not over yet")], [])]  # 1,800 and 1,500
    summary = services.get_progress(uid, "Back Squat")["summary"]
    assert "body weight -2 kg since Mon 24 Aug to 80 kg now, 1,650 kcal a day on 2 days logged" in summary


def test_a_person_in_lb_sees_lb_from_the_unrounded_figures(person):
    """lb on every figure and change, converted from the unrounded read (exact_read): 5.83 kg is 12.9 lb where the
    rounded 5.8 kg would read 12.8 lb (81.67 kg, get_progress' own, is 180.1 lb). The page says the summary's changes. No kg on it."""
    client, uid = person
    in_lb(uid)
    squat_year(uid)
    weigh(uid, 0, 80)
    weigh(uid, 84, 82)
    markup = page(client, "back-squat")
    assert [one[:3] for one in moved(markup)][:4] == [
        ("Best estimated max", "192.9 lb", [("Done on", "Sat 14 Nov"), ("Sessions since", "No sessions"), ("Best of the last 28 days", "192.9 lb")]),
        ("12 weeks ago", "180.1 lb", [("Since then", "+12.9 lb (+7%)")]),
        ("A year ago", "154.3 lb", [("Since then", "+38.6 lb (+25%)")]),
        ("Your body weight", "176.35 lb", [("Since Mon 24 Aug", "-4.4 lb")])]
    summary = services.get_progress(uid, "Back Squat")["summary"]
    for change in (f"+12.9{NB}lb (+7%)", f"+38.6{NB}lb (+25%)", f"-4.4{NB}lb"):
        assert change.replace(NB, " ") in summary
    assert not KG.search(main_of(markup).text())


@pytest.mark.parametrize("unit", ["kg", "lb"])
def test_a_half_rounds_up_and_a_change_that_shows_as_0_has_no_sign(person, unit):
    """The fix round (the review of 2026-11-28): 80.0 kg to 80.1 kg of body weight reads +0.1 kg, or +0.2 lb; 116.7 kg to 116.4 kg,
    -0.26%, reads (0%), never (-0%); 116.7 kg to 116.68 kg reads 0 with no sign. In kg and in lb (the exact read)."""
    client, uid = person
    if unit == "lb":
        in_lb(uid)
    lifted(uid, 84, ("Back Squat", 116.7, 1), ("Front Squat", 116.7, 1))
    lifted(uid, 1, ("Back Squat", 116.4, 1), ("Front Squat", 116.68, 1))
    weigh(uid, 0, 80.1)
    weigh(uid, 1, 80.0)
    weigh(uid, 84, 80.0)
    then, fall, flat = {"kg": ("116.7", "-0.3", "0"), "lb": ("257.3", "-0.7", "0")}[unit]
    squat, front = page(client, "back-squat"), page(client, "front-squat")

    def said(markup: str, name: str) -> tuple:
        return next(one[1:3] for one in moved(markup) if one[0] == name)
    assert said(squat, "12 weeks ago") == (f"{then} {unit}", [("Since then", f"{fall} {unit} (0%)")])
    assert said(front, "12 weeks ago") == (f"{then} {unit}", [("Since then", f"{flat} {unit} (0%)")])
    now, since = {"kg": ("80.1 kg", "+0.1 kg"), "lb": ("176.6 lb", "+0.2 lb")}[unit]
    assert said(squat, "Your body weight") == (now, [("Since Mon 24 Aug", since)])
    for markup in (squat, front):
        assert not re.search(r"-0(?![.\d])", main_of(markup).text()), main_of(markup).text()


def test_each_figure_goes_through_its_filter(person, monkeypatch):
    """Stood in for with unrounded figures, as a lb read gives them: each is shown at its step, a percent whole, a
    change that shows as 0 with no sign, a fall with its minus, one rep and one session in the singular."""
    client, uid = person
    lifted(uid, 2, ("Back Squat", 75, 5))
    real = services.get_progress

    def unrounded(user_id, *args, **kw):
        out = real(user_id, *args, **kw)
        if not args:
            return out
        moved = [{"measure": "estimated_max_kg",
                  "best": {"date": ago(2), "value": 116.74, "sessions_since": 1, "days_since": 2},
                  "now": 116.74, "twelve_weeks_ago": 116.7, "change_12_weeks": 0.04, "change_12_weeks_pct": 0.034,
                  "a_year_ago": 120.06, "change_1_year": -3.32, "change_1_year_pct": -2.765,
                  "sessions_last_12_weeks": 11, "sessions_12_weeks_before": 0},
                 {"measure": "reps", "best": {"date": ago(2), "value": 6, "sessions_since": 0, "days_since": 2},
                  "now": 6, "twelve_weeks_ago": 5, "change_12_weeks": 1, "change_12_weeks_pct": 20.0,
                  "a_year_ago": None, "change_1_year": None, "change_1_year_pct": None,
                  "sessions_last_12_weeks": 1, "sessions_12_weeks_before": None}]
        same = {"days": 84, "bodyweight_change_kg": 0.004, "kcal_average": 1680, "kcal_days_logged": 70}
        return {**out, "lift": {**out["lift"], "moved": moved, "same_weeks": same},
                "weighed": progress.Weighed(80.004, (TODAY - timedelta(days=84), 80.0))}
    monkeypatch.setattr(services, "get_progress", unrounded)
    shown = moved(page(client, "back-squat"))
    assert [one[:3] for one in shown[:-1]] == [
        ("Best estimated max", "116.7 kg", [("Done on", "Sat 14 Nov"), ("Sessions since", "1"), ("Best of the last 28 days", "116.7 kg")]),
        ("12 weeks ago", "116.7 kg", [("Since then", "0 kg (0%)")]), ("A year ago", "120.1 kg", [("Since then", "-3.3 kg (-3%)")]),
        ("Most reps with no added weight", "6 reps", [("Done on", "Sat 14 Nov"), ("Sessions since", "No sessions"), ("Best of the last 28 days", "6 reps")]),
        ("12 weeks ago", "5 reps", [("Since then", "+1 rep (+20%)")]),
        ("Your body weight", "80 kg", [("Since Mon 24 Aug", "0 kg")]), ("Eaten a day, 12 weeks", "1,680 kcal", [("Days logged", "70")])]
    assert shown[-1][2] == [("Last trained", "Sat 14 Nov"), ("In the last 12 weeks", "11"), ("In the 12 weeks before", "No sessions"),
                            ("In the last 12 weeks", "1")]


def test_the_card_says_no_verdict_and_keeps_the_text_rules(person):
    """No verdict word anywhere on the page, and no "new best" in the panel that says how it moved (decisions 1 and 10): that is the
    name of a panel of its own. Every piece of the page keeps the text rules, in kg and in lb."""
    client, uid = person
    squat_year(uid)
    lifted(uid, 100, ("Pull-Up", 0, 5))
    lifted(uid, 3, ("Pull-Up", 10, 5), ("Pull-Up", 0, 8))
    lifted(uid, 3, ("Plank", 0, None, 90))
    weigh(uid, 0, 80)
    weigh(uid, 84, 82)
    eat(uid, 1, 1800)
    for unit in ("kg", "lb"):
        if unit == "lb":
            in_lb(uid)
        for slug in ("back-squat", "pull-up", "plank"):
            markup = page(client, slug)
            text = signed_in.text(main_of(markup).find_all("section", "panel")[0])
            assert not VERDICT.search(main_of(markup).text()) and not NEW_BEST.search(text), (slug, text)
            for piece in tr.html_text(re.search(r"<main.*?</main>", markup, re.S).group(0)):
                assert tr.check(piece.text, tr.TITLE if piece.kind == "title" else tr.PAGE) == [], (slug, piece)


def test_the_progress_page_and_the_day_page_do_not_read_moved(person, monkeypatch):
    """Decision 9: the Progress page and its Lifts card gain nothing, and the day page is left alone. Each is the same
    page with moved emptied from every lift get_progress gives, but for each form's fresh key."""
    client, uid = person
    squat_year(uid)
    lifted(uid, 0, ("Pull-Up", 0, 8))
    paths = ("/progress", f"/day/{ago(2)}")

    def drawn() -> list[str]:
        return [re.sub(r'name="key" value="[^"]*"', 'name="key"', client.get(p).text) for p in paths]
    before = drawn()
    assert "How it has moved" not in before[0] and "sessions since" not in before[0] and "best on" not in before[0]
    assert "Back Squat" in before[0] and "Pull-Up" in before[0]
    real, read = services.get_progress, []

    def emptied(user_id, *args, **kw):
        out = real(user_id, *args, **kw)
        read.append(out)
        if "lifts" in out:
            out = {**out, "lifts": [{**row, "moved": []} for row in out["lifts"]]}
        if "lift" in out:
            out = {**out, "lift": {**out["lift"], "moved": [], "same_weeks": None}}
        return out
    monkeypatch.setattr(services, "get_progress", emptied)
    assert drawn() == before
    assert any(row["moved"] for out in read for row in out.get("lifts", []))  # the Progress page read moved's rows


def test_the_card_reads_get_progress_own_figures_with_no_sum_in_the_template():
    """The template works out no figure: every number in the card goes through moved_value, moved_change,
    signed_change or the show and day filters."""
    from app import web  # noqa: PLC0415

    source = (web.HERE / "templates" / "progress_lift.html").read_text(encoding="utf-8")
    card = source[source.index("{% for m in lift.moved %}"):source.index('{% call rows.row("Sessions"')]
    assert not re.search(r"\{\{[^}]*[-+*/][^}]*\}\}", card), card
    assert not re.search(r"\|\s*(round|int|float|sum)\b", card), card


@pytest.mark.parametrize("unit", ["kg", "lb"])
def test_a_filled_card_keeps_every_page_rule(person, unit):
    """The lift pages with every line drawn, a year of a squat, a pull-up with both measures and a hold, with weigh-ins
    and food: the frame rules, the page rules, T1's text rules, T3's step 4 checks and the card rule find nothing."""
    from .test_page_rules import (Seen, built_findings, frame_findings, page_rule_findings,  # noqa: PLC0415
                                  titled_card_findings)
    from .test_pages_text import entered_notes, entered_text, names_of, page_findings, step_4_findings  # noqa: PLC0415

    client, uid = person
    if unit == "lb":
        in_lb(uid)
    squat_year(uid)
    lifted(uid, 100, ("Pull-Up", 0, 5), ("Plank", 0, None, 60))
    lifted(uid, 3, ("Pull-Up", 10, 5), ("Pull-Up", 0, 8), ("Plank", 0, None, 90))
    for n, kg in ((0, 80), (6, 81), (84, 82)):
        weigh(uid, n, kg)
    for n, kcal in ((0, 2000), (83, 1500)):
        eat(uid, n, kcal)
    user = only_user()
    for slug in ("back-squat", "pull-up", "plank"):
        address = f"/progress/{slug}"
        markup = page(client, slug)
        if slug == "back-squat":  # every row drawn: both changes, the 12 before, and the same 12 weeks
            assert [(name, len(held)) for name, _, held, _ in moved(markup)] == [
                ("Best estimated max", 3), ("12 weeks ago", 1), ("A year ago", 1), ("Your body weight", 1), ("Eaten a day, 12 weeks", 2), ("Sessions", 3)]
        s = Seen(address, markup, True, zone_missing=not user.time_zone, today=TODAY.isoformat())
        findings = frame_findings(s) + page_rule_findings(s) + titled_card_findings(s) + built_findings(s, uid)
        findings += page_findings(address, markup, entered_text(uid), uid)
        findings += step_4_findings(address, markup, names_of(uid), entered_notes(uid))
        assert not findings, "\n".join(findings)
