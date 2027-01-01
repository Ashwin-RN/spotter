"""A lift's page in the signed-in look: the figure and the line that led to it, every session in 1 row, each new best leading to its
day, and what the lift works. Made-up data; no network; in-process clients only."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

import pytest

from app import db, services, signed_in_web
from app.services import exercises_own as own_ex
from tests.test_plateau_pages import ago, eat, in_lb, lifted, person, squat_year, weigh  # noqa: F401 - person is a fixture
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.signed_in import facts, main, panels, row, rows, text


def shown(client, slug: str):
    r = client.get(f"/progress/{slug}")
    assert r.status_code == 200, slug
    return main(r.text)


def named(page, name: str):
    [held] = [p for p in page.find_all("section", "panel") if text(p.find_all("h2")[0]) == name]
    return held


def top(page):
    """The panel with the figure: (its name, its figure, the words beside its name)."""
    panel = page.find_all("section", "panel")[0]
    beside = [text(n) for n in panel.iter() if "data-read-note" in n.attrs]
    return text(panel.find_all("h2")[0]), text(panel.find_all("p", "big")[0]), *beside


def bests(node) -> list[tuple]:
    """Each day with a new best: (its day, its figure, the rest, where it leads)."""
    return [(text(a.elements()[0]), text(a.find_all("b", "won")[0]), " ".join(map(text, a.find_all("small"))), a.attrs["href"])
            for a in node.find_all("a", "best-day")]


def notes(page) -> list[str]:
    return [text(p) for p in page.find_all("section", "panel")[0].find_all("p", "note") if "ends" not in p.classes]


# ---------------------------------------------------------------- the line

def test_the_page_leads_with_the_figure_and_says_the_figure_the_gold_dot_stands_at(person):  # noqa: F811
    """The figure is the best of 28 days and the dot is the last session, so its own figure and day stand under it."""
    client, uid = person
    for days, kg in ((40, 70), (20, 90), (2, 75)):
        lifted(uid, days, ("Back Squat", kg, 5))
    page = shown(client, "back-squat")
    assert [text(h) for h in page.find_all("h1")] == ["Back Squat"]
    assert panels(page) == ["Estimated max", "Muscles", "New bests"]
    assert top(page) == ("Estimated max", "105 kg", "From your sets")
    [ends] = page.find_all("p", "ends")
    assert [text(end) for end in ends.elements()] == ["81.7 kg on 7 Oct", "87.5 kg on 14 Nov"]
    [trail] = page.find_all("div", "trail")
    assert [read[2:] for read in json.loads(trail.attrs["data-points"])] == [
        ["7 Oct", "81.7\u00a0kg"], ["27 Oct", "105\u00a0kg"], ["14 Nov", "87.5\u00a0kg"]]


def test_a_finger_on_the_line_has_what_the_script_reads_and_a_page_with_no_line_has_none_of_it(person):  # noqa: F811
    client, uid = person
    squat_year(uid)
    lifted(uid, 3, ("Plank", 0, None, 60))
    [box] = [n for n in shown(client, "back-squat").iter() if "data-read" in n.attrs]
    for hook in ("data-read-name", "data-read-figure", "data-read-note"):
        assert len([n for n in box.iter() if hook in n.attrs]) == 1, hook
    assert box.find_all("div", "trail") and not [n for n in shown(client, "plank").iter() if "data-read" in n.attrs]


@pytest.mark.parametrize("sets, slug, said", [
    ([(3, ("Deadlift", 100, 5))], "deadlift", "1 session so far, on Fri 13 Nov. The line starts with the second."),
    ([(3, ("Deadlift", 100, 5)), (3, ("Deadlift", 90, 5))], "deadlift",
     "2 sessions so far, all on Fri 13 Nov. The line starts with the second day."),
    ([(9, ("Pull-Up", 0, 8)), (3, ("Pull-Up", 0, 9))], "pull-up", "The line starts from a set with added weight."),
    ([(9, ("Bench Press", 40, 15)), (3, ("Bench Press", 40, 16))], "bench-press",
     "The line starts from a weighted set of 1 to 10 reps."),
    ([(9, ("Plank", 0, None, 60)), (3, ("Plank", 0, None, 90))], "plank", None),
], ids=["one session", "one day", "no added weight", "no set of 1 to 10 reps", "a hold"])
def test_a_lift_with_no_line_says_why_and_a_hold_has_none(person, sets, slug, said):  # noqa: F811
    client, uid = person
    for days, one in sets:
        lifted(uid, days, one)
    page = shown(client, slug)
    assert not page.find_all("svg") and not page.find_all("div", "trail")
    assert notes(page)[:1] == ([said] if said else [])


def test_a_time_with_1_session_in_it_says_so_and_keeps_the_way_to_the_others(person):  # noqa: F811
    client, uid = person
    lifted(uid, 40, ("Back Squat", 70, 5))
    lifted(uid, 2, ("Back Squat", 75, 5))
    page = shown(client, "back-squat?range=1w")
    assert "1 session in the last 7 days, on Sat 14 Nov. The line starts with the second." in notes(page)
    assert len(page.find_all("nav", "segments")[0].find_all("a")) == 5 and not page.find_all("svg")


def test_every_stretch_laid_over_the_line_is_in_its_row_and_not_only_the_ones_drawn():
    class Spell:
        def __init__(self, n):
            self.said, self.first = f"Trip {n}", date(2026, 1, 1) + timedelta(days=20 * n)
            self.last = self.first + timedelta(days=n + 1)
    chart = {"lift": "Back Squat", "points": [{"date": "2026-01-01", "value": 80.0}, {"date": "2026-11-01", "value": 100.0}],
             "breaks": [], "goal": None}
    line = signed_in_web.lift_line(chart, date(2026, 11, 16), going_on=[Spell(n) for n in range(9)])
    assert len(line["marked"]) == 9 and line["drawn"] == 6
    assert {said.split(":")[0] for said in line["marked"]} == {f"Trip {n}" for n in range(9)}
    assert "mark-says" not in line["svg"]  # said once, in the row
    few = signed_in_web.lift_line(chart, date(2026, 11, 16), going_on=[Spell(1)])
    assert len(few["marked"]) == 1 and few["drawn"] is None


# ---------------------------------------------------------------- the rows

def test_every_session_is_on_the_page_newest_first_each_leading_to_its_day(person):  # noqa: F811
    client, uid = person
    days = list(range(0, 91, 3))
    for n in days:
        lifted(uid, n, ("Back Squat", 100 - n // 3, 5))
    read = services.get_progress(uid, "Back Squat", for_page=True)["lift"]["estimated_max_over_time"]
    held = row(shown(client, "back-squat"), "Sessions")
    [listed] = held.find_all("ul", "by-day")
    assert [a.attrs["href"] for a in listed.find_all("a")] == [f"/day/{ago(n)}" for n in days] and len(read) == len(days)
    assert [text(li.find_all("span")[0]) for li in listed.find_all("li")] == [
        text_of_max(p["estimated_max_kg"]) for p in reversed(read)]
    assert rows(shown(client, "back-squat"))["Sessions"] == str(len(days))


def text_of_max(kg: float) -> str:
    return signed_in_web.show(kg, "estimated_max").replace("\u00a0", " ")


def test_the_rows_hold_how_it_moved_and_the_same_12_weeks(person):  # noqa: F811
    client, uid = person
    squat_year(uid)
    weigh(uid, 84, 82)
    weigh(uid, 0, 80)
    eat(uid, 10, 1800)
    page = shown(client, "back-squat")
    assert top(page)[1:] == ("87.5 kg", "Up 5.8 kg in 12 weeks")
    held = rows(named(page, "Estimated max"))
    assert held == {"Heaviest set": "75 kg × 5", "Best estimated max": "87.5 kg", "12 weeks ago": "81.7 kg", "A year ago": "70 kg",
                    "Your body weight": "80 kg", "Eaten a day, 12 weeks": "1,800 kcal", "Sessions": "3"}
    assert facts(row(page, "Best estimated max")) == {"Done on": "Sat 14 Nov", "Sessions since": "No sessions", "Best of the last 28 days": "87.5 kg"}
    assert facts(row(page, "12 weeks ago")) == {"Since then": "+5.8 kg (+7%)"}
    assert facts(row(page, "Your body weight")) == {"Since Mon 24 Aug": "-2 kg"}
    assert facts(row(page, "Sessions")) == {"Last trained": "Sat 14 Nov", "In the last 12 weeks": "1", "In the 12 weeks before": "1"}


def test_a_change_that_shows_as_none_is_said_as_the_same(person):  # noqa: F811
    client, uid = person
    lifted(uid, 84, ("Back Squat", 100, 1))
    lifted(uid, 1, ("Back Squat", 100, 1))
    assert top(shown(client, "back-squat"))[2] == "The same as 12 weeks ago"


def test_a_pull_up_with_both_measures_counts_the_sessions_of_each(person):  # noqa: F811
    client, uid = person
    lifted(uid, 10, ("Pull-Up", 0, 9))
    lifted(uid, 3, ("Pull-Up", 10, 5), ("Pull-Up", 0, 1))
    page = shown(client, "pull-up")
    held = rows(page)
    assert held["Best estimated max"] == "11.7 kg" and held["Most reps with no added weight"] == "9 reps"
    sessions = row(page, "Sessions")
    assert [text(h) for h in sessions.find_all("h3")][:2] == ["Best estimated max", "Most reps with no added weight"]
    assert [text(dl.find_all("dd")[0]) for dl in sessions.find_all("dl")] == ["Fri 13 Nov", "1", "2"]


@pytest.mark.parametrize("sets, slug, said, best", [
    ([("Plank", 10, None, 120), ("Plank", 0, None, 90)], "plank", ("Longest hold", "120 s"), "120 s at 10 kg"),
    ([("Band Pull-Apart", 0, 20)], "band-pull-apart", ("Most reps", "20 reps"), "20 reps"),
    ([("Assisted Dip", 0, 10)], "assisted-dip", ("Least help", "No help"), "10 reps"),
    ([("Assisted Dip", -20, 8)], "assisted-dip", ("Least help", "20 kg"), "8 reps with 20 kg help"),
], ids=["a hold", "a band", "no help", "help"])
def test_a_lift_of_another_kind_goes_by_its_record(person, sets, slug, said, best):  # noqa: F811
    client, uid = person
    for one in sets:
        if one[0] == "Band Pull-Apart":
            ok(services.log_lifts(uid, {"date": ago(3), "sets": [{"exercise": one[0], "exact": True, "reps": one[2]}]}, "claude"))
        else:
            lifted(uid, 3, one)
    page = shown(client, slug)
    assert top(page) == said and rows(page)["Best set"] == best
    assert "Estimated max" not in text(page)


def test_a_carry_says_each_hand_and_where_a_best_stands(person):  # noqa: F811
    client, uid = person
    for days, kg in ((9, 32), (3, 36)):
        ok(services.log_lifts(uid, {"date": ago(days), "sets": [
            {"exercise": "Farmer's Carry", "exact": True, "weight_kg": kg, "time_s": 45, "distance_m": 40}]}, "claude"))
    page = shown(client, "farmers-carry")
    assert top(page) == ("Heaviest load", "36 kg each") and rows(page)["Best set"] == "40 m at 36 kg each in 45 s"
    assert bests(page) == [("Fri 13 Nov", "36 kg over 40 m", "", f"/day/{ago(3)}")]


# ---------------------------------------------------------------- new bests

def test_the_5_newest_days_with_a_best_stand_and_the_rest_are_1_tap_away_each_leading_to_its_day(person):  # noqa: F811
    client, uid = person
    for n in range(8):
        lifted(uid, 70 - 7 * n, ("Back Squat", 60 + 5 * n, 5))
    panel = named(shown(client, "back-squat"), "New bests")
    held, older = bests(panel), bests(row(panel, "Older bests"))
    assert len(held) == 7 and held[5:] == older and rows(panel)["Older bests"] == "2"  # the first session has none to beat
    assert [href for *_, href in held] == [f"/day/{ago(70 - 7 * n)}" for n in range(7, 0, -1)]
    assert held[0][1:3] == ("110.8 kg", "Heaviest weight 95 kg") and "up from" not in text(panel)
    assert text(panel.find_all("span", "note")[0]) == "Estimated max"


def test_a_day_whose_best_is_of_another_kind_says_which(person):  # noqa: F811
    client, uid = person
    lifted(uid, 9, ("Back Squat", 100, 8))
    lifted(uid, 5, ("Back Squat", 105, 1))
    lifted(uid, 2, ("Back Squat", 105, 8))
    assert [b[1:3] for b in bests(shown(client, "back-squat"))] == [("133 kg", ""), ("105 kg", "Heaviest weight")]


def test_a_lift_with_no_best_yet_says_what_there_is_to_beat(person):  # noqa: F811
    client, uid = person
    lifted(uid, 2, ("Back Squat", 100, 5))
    panel = named(shown(client, "back-squat"), "New bests")
    assert [text(p) for p in panel.find_all("p")] == ["The first session is the one to beat."] and not panel.find_all("a")


def test_a_person_in_lb_reads_lb_all_over_the_page(person):  # noqa: F811
    client, uid = person
    in_lb(uid)
    squat_year(uid)
    page = shown(client, "back-squat")
    assert top(page)[1:] == ("192.9 lb", "Up 12.9 lb in 12 weeks") and not re.search(r"\bkg\b", text(page))
    assert bests(page)[0][1:3] == ("192.9 lb", "Heaviest weight 165.35 lb")


# ---------------------------------------------------------------- what it works

def test_every_lifts_page_says_what_it_works(site):
    """A made-up lift and one of Spotter's list, with sets and with none: the same sentence every answer has, with its blocks."""
    client, _, uid, _ = site
    ok(own_ex.create(uid, "Zorbo Fly", "reps", None, "web"))
    ok(own_ex.set_muscles(uid, "Zorbo Fly", ["chest"], ["shoulders"], "estimate", "web"))
    ok(own_ex.create(uid, "Zorbo Heave", "reps", None, "web"))
    said = {"zorbo-fly": ("Works chest, and shoulders at half. Estimated by your AI.", 2), "zorbo-heave": ("Muscles not known.", 0),
            "bench-press": (own_ex.works_words("Bench Press"), None)}

    def works(slug):
        [held] = named(shown(client, slug), "Muscles").find_all("span", "works")
        return text(held), len(held.find_all("i"))
    before = {slug: works(slug) for slug in said}
    for slug, (words, blocks) in said.items():
        assert before[slug][0] == words and (before[slug][1] == blocks if blocks is not None else before[slug][1] > 1), slug
    today = db.utcnow().date().isoformat()
    ok(services.log_lifts(uid, {"date": today, "sets": [
        {"exercise": name, "exact": True, "weight_kg": 40, "reps": 8} for name in ("Zorbo Fly", "Zorbo Heave", "Bench Press")]}, "web"))
    assert {slug: works(slug) for slug in said} == before


def test_a_lift_with_nothing_logged_says_what_to_do(person):  # noqa: F811
    client, _ = person
    page = shown(client, "back-squat")
    assert panels(page) == ["Sets", "Muscles"]
    assert "No sets of Back Squat logged yet. Tell your AI what you lifted and it shows here." in text(page)
