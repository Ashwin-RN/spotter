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

from . import text_rules as tr
from .test_pages_text import parse
from .test_web import client, only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

TODAY = date(2026, 11, 16)
ZONE = "Asia/Kolkata"
NB = " "
VERDICT = re.compile(r"\b(stall\w*|plateau\w*|rising|holding|slow\w*)\b", re.IGNORECASE)  # decisions 1 and 10
NEW_BEST = re.compile(r"\bnew best", re.IGNORECASE)
ZERO_KG = re.compile(r"(?<![\d.,])0\s?kg")
KG = re.compile(r"\bkg\b")
BASIS = {
    "Estimated max": "From sets of 1 to 10 reps with added weight. Now, 12 weeks ago and a year ago are each the best "
                     "of 28 days.",
    "Most reps with no added weight": "From sets with no added weight. Now, 12 weeks ago and a year ago are each the "
                                      "most of 28 days.",
    "Longest hold with no added weight": "From holds with no added weight. Now, 12 weeks ago and a year ago are each "
                                         "the longest of 28 days.",
}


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


def card_of(markup: str):
    """The How it has moved card in a lift page's main, or None."""
    cards = main_of(markup).find_all("section", "moved-card")
    assert len(cards) <= 1
    return cards[0] if cards else None


def blocks(markup: str) -> list[tuple[str, str | None, list[str]]]:
    """Each block of the card: (its heading, the line under it or None, its lines as a person reads them)."""
    out = []
    for block in card_of(markup).find_all("div", "moved"):
        [h3] = block.find_all("h3")
        small = block.find_all("p", "small")
        out.append((h3.text(), small[0].text() if small else None, [li.text() for li in block.find_all("li")]))
    return out


def order(markup: str) -> list[tuple[str, ...]]:
    """main's children as (tag, classes less is-empty)."""
    return [(c.tag, *[k for k in c.classes if k != "is-empty"]) for c in main_of(markup).elements()]


def page(client, slug: str) -> str:
    r = client.get(f"/progress/{slug}")
    assert r.status_code == 200
    return r.text


def test_a_weighted_lift_draws_each_line_after_the_tiles(person):
    """The best by its measure with its day and the sessions since, now, 12 weeks ago and a year ago each with its
    change to now, the sessions against the 12 weeks before; the card sits after the tiles, a section named by its
    own h2, its best's day a link to that day."""
    client, uid = person
    squat_year(uid)
    markup = page(client, "back-squat")
    assert order(markup) == [("div", "page-head"), ("div", "tiles"), ("section", "card", "moved-card"),
                             ("section", "card", "chart-card"), ("section", "card", "bests-card"), ("section", "card")]
    card = card_of(markup)
    assert card.attrs == {"class": "card moved-card", "aria-labelledby": "moved-title"}
    assert [(h.attrs, h.text()) for h in card.find_all("h2")] == [({"id": "moved-title"}, "How it has moved")]
    assert blocks(markup) == [("Estimated max", BASIS["Estimated max"], [
        f"Best estimated max 87.5{NB}kg on Sat 14 Nov, 0 sessions since",
        f"Now: 87.5{NB}kg",
        f"12 weeks ago: 81.7{NB}kg, +5.8{NB}kg (+7%) since",
        f"A year ago: 70{NB}kg, +17.5{NB}kg (+25%) since",
        "Sessions: 1 in the last 12 weeks, 1 in the 12 before"])]
    assert [a.attrs["href"] for a in card.find_all("a")] == [f"/day/{ago(2)}"]
    # The page and the assistant say the same changes: the summary's words, with a no-break space before each unit.
    summary = services.get_progress(uid, "Back Squat")["summary"]
    for change in (f"+5.8{NB}kg (+7%)", f"+17.5{NB}kg (+25%)"):
        assert change.replace(NB, " ") in summary and change in card.text()


def test_a_pull_up_at_no_added_weight_draws_its_most_reps(person):
    """A pull-up never above 0 kg: the tiles say it needs added weight, the chart is not drawn, and the card says its
    most reps, named apart from the tile and never as 0 kg. A history shorter than 24 weeks draws no line for the
    12 weeks before."""
    client, uid = person
    lifted(uid, 100, ("Pull-Up", 0, 5))
    lifted(uid, 3, ("Pull-Up", 0, 8), ("Pull-Up", 0, 6))
    markup = page(client, "pull-up")
    assert order(markup)[2] == ("section", "card", "moved-card")
    assert blocks(markup) == [("Most reps with no added weight", BASIS["Most reps with no added weight"], [
        "Most reps 8 on Fri 13 Nov, 0 sessions since",
        f"Now: 8{NB}reps",
        f"12 weeks ago: 5{NB}reps, +3{NB}reps (+60%) since",
        "Sessions: 1 in the last 12 weeks"])]
    main = main_of(markup)
    assert not ZERO_KG.search(main.text()) and "Needs added weight" in main.text()
    assert not main.find_all("svg")


def test_a_pull_up_with_both_measures_draws_two_blocks_in_order(person):
    """A pull-up done at 0 kg and with added weight: the estimated max block, then the most reps block."""
    client, uid = person
    lifted(uid, 10, ("Pull-Up", 0, 9))
    lifted(uid, 3, ("Pull-Up", 10, 5), ("Pull-Up", 0, 1))
    shown = blocks(page(client, "pull-up"))
    assert [b[0] for b in shown] == ["Estimated max", "Most reps with no added weight"]
    assert shown[0][2][0] == f"Best estimated max 11.7{NB}kg on Fri 13 Nov, 0 sessions since"
    assert shown[1][2][:2] == ["Most reps 9 on Fri 6 Nov, 1 session since", f"Now: 9{NB}reps"]


def test_a_hold_draws_its_longest_hold_at_no_added_weight_beside_its_weighted_record(person):
    """A plank whose record is a weighted set: its tile says that set, the card says the longest hold with no added
    weight only, and the card sits between the tiles and Bests. No estimated max on a hold's page."""
    client, uid = person
    lifted(uid, 100, ("Plank", 0, None, 60))
    lifted(uid, 5, ("Plank", 10, None, 120))
    lifted(uid, 3, ("Plank", 0, None, 90))
    markup = page(client, "plank")
    assert order(markup) == [("div", "page-head"), ("div", "tiles"), ("section", "card", "moved-card"),
                             ("section", "card", "bests-card")]
    assert blocks(markup) == [("Longest hold with no added weight", BASIS["Longest hold with no added weight"], [
        f"Longest hold 90{NB}s on Fri 13 Nov, 0 sessions since",
        f"Now: 90{NB}s",
        f"12 weeks ago: 60{NB}s, +30{NB}s (+50%) since",
        "Sessions: 1 in the last 12 weeks"])]
    tile = main_of(markup).find_all("div", "tiles")[0].text()
    assert "120" in tile and "longest hold" in tile
    assert "Estimated max" not in markup


def test_a_null_figure_draws_no_line(person):
    """One session today: no 12 weeks ago or year ago line and no 12 before. A lift last trained over 28 days ago:
    no now line, and 12 weeks ago with no change. A lift with no measure has no card."""
    client, uid = person
    lifted(uid, 0, ("Deadlift", 100, 5))
    lifted(uid, 90, ("Front Squat", 60, 5))
    lifted(uid, 2, ("Bench Press", 40, 15))  # no set of 1 to 10 reps, and not a bodyweight lift
    assert blocks(page(client, "deadlift"))[0][2] == [
        f"Best estimated max 116.7{NB}kg on Mon 16 Nov, 0 sessions since", f"Now: 116.7{NB}kg",
        "Sessions: 1 in the last 12 weeks"]
    assert blocks(page(client, "front-squat"))[0][2] == [
        f"Best estimated max 70{NB}kg on Tue 18 Aug, 0 sessions since", f"12 weeks ago: 70{NB}kg",
        "Sessions: 0 in the last 12 weeks"]
    bench = page(client, "bench-press")
    assert card_of(bench) is None and "How it has moved" not in bench


def test_the_same_12_weeks_drawn_with_each_figure_and_absent_with_none(person):
    """Body weight and calories over the same 12 weeks as their own block after the measures: each line only with its
    figure, and no block with neither. The weight now stands alone with no weigh-in near 12 weeks ago."""
    client, uid = person
    lifted(uid, 90, ("Back Squat", 70, 5))  # 12 weeks ago: a change over 12 weeks
    lifted(uid, 2, ("Back Squat", 75, 5), ("Deadlift", 100, 5))
    assert [b[0] for b in blocks(page(client, "back-squat"))] == ["Estimated max"]
    weigh(uid, 0, 80)  # one end only: the weight now, and no change
    eat(uid, 10, 1800)
    assert blocks(page(client, "back-squat"))[1] == (
        "The same 12 weeks", None, [f"Body weight: 80{NB}kg now", f"Eaten: 1,800{NB}kcal a day on 1 day logged"])
    # A lift with no change over 12 weeks has no same 12 weeks, though food is logged: get_progress gives it null.
    assert [b[0] for b in blocks(page(client, "deadlift"))] == ["Estimated max"]
    weigh(uid, 6, 81)
    weigh(uid, 84, 82)
    eat(uid, 0, 1200)
    eat(uid, 83, 1500)
    assert blocks(page(client, "back-squat"))[1] == ("The same 12 weeks", None, [
        f"Body weight: 80{NB}kg now, -2{NB}kg since Mon 24 Aug",
        f"Eaten: 1,650{NB}kcal a day on 2 days logged, without today, which is not over yet"])  # 1,800 and 1,500
    summary = services.get_progress(uid, "Back Squat")["summary"]
    assert "body weight -2 kg since Mon 24 Aug to 80 kg now, 1,650 kcal a day on 2 days logged" in summary


def test_a_person_in_lb_sees_lb_from_the_unrounded_figures(person):
    """lb on every figure and change, converted from the unrounded read (exact_read): 5.83 kg is 12.9 lb where the
    rounded 5.8 kg would read 12.8 lb (81.67 kg, get_progress' own, is 180.1 lb). The page says the summary's changes. No kg in the card."""
    client, uid = person
    in_lb(uid)
    squat_year(uid)
    weigh(uid, 0, 80)
    weigh(uid, 84, 82)
    markup = page(client, "back-squat")
    shown = blocks(markup)
    assert shown[0][2] == [
        f"Best estimated max 192.9{NB}lb on Sat 14 Nov, 0 sessions since",
        f"Now: 192.9{NB}lb",
        f"12 weeks ago: 180.1{NB}lb, +12.9{NB}lb (+7%) since",
        f"A year ago: 154.3{NB}lb, +38.6{NB}lb (+25%) since",
        "Sessions: 1 in the last 12 weeks, 1 in the 12 before"]
    assert shown[1][2] == [f"Body weight: 176.35{NB}lb now, -4.4{NB}lb since Mon 24 Aug"]
    summary = services.get_progress(uid, "Back Squat")["summary"]
    for change in (f"+12.9{NB}lb (+7%)", f"+38.6{NB}lb (+25%)", f"-4.4{NB}lb"):
        assert change.replace(NB, " ") in summary
    assert not KG.search(card_of(markup).text())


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
    assert f"12 weeks ago: {then}{NB}{unit}, {fall}{NB}{unit} (0%) since" in blocks(squat)[0][2]
    assert f"12 weeks ago: {then}{NB}{unit}, {flat}{NB}{unit} (0%) since" in blocks(front)[0][2]
    weighed = {"kg": f"80.1{NB}kg now, +0.1{NB}kg", "lb": f"176.6{NB}lb now, +0.2{NB}lb"}[unit]
    assert blocks(squat)[1][2] == [f"Body weight: {weighed} since Mon 24 Aug"]
    for markup in (squat, front):
        assert not re.search(r"-0(?![.\d])", card_of(markup).text()), card_of(markup).text()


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
    assert blocks(page(client, "back-squat")) == [
        ("Estimated max", BASIS["Estimated max"], [
            f"Best estimated max 116.7{NB}kg on Sat 14 Nov, 1 session since", f"Now: 116.7{NB}kg",
            f"12 weeks ago: 116.7{NB}kg, 0{NB}kg (0%) since", f"A year ago: 120.1{NB}kg, -3.3{NB}kg (-3%) since",
            "Sessions: 11 in the last 12 weeks, 0 in the 12 before"]),
        ("Most reps with no added weight", BASIS["Most reps with no added weight"], [
            "Most reps 6 on Sat 14 Nov, 0 sessions since", f"Now: 6{NB}reps",
            f"12 weeks ago: 5{NB}reps, +1{NB}rep (+20%) since", "Sessions: 1 in the last 12 weeks"]),
        ("The same 12 weeks", None, [f"Body weight: 80{NB}kg now, 0{NB}kg since Mon 24 Aug",
                                     f"Eaten: 1,680{NB}kcal a day on 70 days logged"])]


def test_the_card_says_no_verdict_and_keeps_the_text_rules(person):
    """No verdict word and no "new best" in the card (decisions 1 and 10), and every piece of it keeps the page's
    text rules, in kg and in lb."""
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
            text = card_of(markup).text()
            assert not VERDICT.search(text) and not NEW_BEST.search(text), (slug, text)
            section = re.search(r'<section class="card moved-card".*?</section>', markup, re.S).group(0)
            for piece in tr.html_text(section):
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
    card = source[source.index('<section class="card moved-card"'):source.index("</section>", source.index("moved-card"))]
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
        if slug == "back-squat":  # every line drawn: both changes, the 12 before, and the same 12 weeks
            assert [len(lines) for _, _, lines in blocks(markup)] == [5, 2]
        s = Seen(address, markup, True, zone_missing=not user.time_zone, today=TODAY.isoformat())
        findings = frame_findings(s) + page_rule_findings(s) + titled_card_findings(s) + built_findings(s, uid)
        findings += page_findings(address, markup, entered_text(uid), uid)
        findings += step_4_findings(address, markup, names_of(uid), entered_notes(uid))
        assert not findings, "\n".join(findings)
