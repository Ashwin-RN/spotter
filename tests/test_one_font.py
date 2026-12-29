"""Today, Progress, Goals and Settings: one font for every letter, and lines that say one thing each (contract
signed-in-look.md, decisions 7 and 24). Made-up data, no network."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from app import db, drawn, formatting, signed_in_web
from app.services import glance
from tests.test_pages_text import parse
from tests.test_signed_in_look import full, main_of, pages  # noqa: F401 - full is a fixture
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

ROOT = Path(__file__).parents[1] / "app"
SHEET = re.sub(r"/\*.*?\*/", "", (ROOT / "static" / "site" / "signed-in.css").read_text(encoding="utf-8"), flags=re.S)
TODAY = date(2026, 12, 28)


def test_every_letter_of_the_4_pages_is_in_the_one_font(full):
    """The sheet names one font and loads one, every other place takes it from the page, and a page reads no second sheet."""
    declared = re.findall(r"(?<![\w-])font(?:-family)?:([^;}]*)", re.sub(r"@font-face\s*{[^}]*}", "", SHEET))
    named = [value for value in declared if value.strip() != "inherit"]
    assert [re.findall(r'"([^"]+)"', value) for value in named] == [["Bebas Neue"]]
    assert re.findall(r'@font-face\s*{\s*font-family: "([^"]+)"', SHEET) == ["Bebas Neue"]
    assert "font-synthesis: none" in SHEET and "font-weight" not in SHEET
    for path in pages():
        page = parse(full.get(path).text)
        links = page.find_all("link")
        assert [one.attrs["href"].split("/")[-1] for one in links if one.attrs.get("as") == "font"] == ["bebas-neue.woff2"], path
        assert [one.attrs["href"].split("/")[-1].split("?")[0] for one in links if one.attrs["rel"] == "stylesheet"] == ["signed-in.css"], path
        assert not page.find_all("style") and "font-family" not in full.get(path).text, path


def test_no_letter_is_under_16_px():
    sizes = re.findall(r"font-size: ([^;}]*)", SHEET)
    assert sizes and all(float(size.removesuffix("rem")) >= 1 if size.endswith("rem") else float(size.removesuffix("px")) >= 16 for size in sizes)


def test_no_line_hangs_a_weekday_on_a_day_or_two_facts_on_a_semicolon(full):
    """What a person sees: words for a screen reader alone, and the head's own day, are left out."""
    for path in pages():
        main = main_of(full.get(path).text)
        for one in [*main.find_all("p"), *main.find_all("dd"), *main.find_all("dt"), *main.find_all("small"), *main.find_all("strong")]:
            assert not re.search(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d", one.text()) and ";" not in one.text(), (path, one.text())


@pytest.mark.parametrize("day, said", [
    ("2026-12-28", "28 Dec"), ("2027-02-22", "22 Feb"), ("2026-01-02", "2 Jan"), ("2027-12-27", "27 Dec"),
    ("2027-12-28", "28 Dec 2027"), ("2025-12-28", "28 Dec 2025")])
def test_a_day_in_a_line_has_its_year_only_from_12_months_away(day, said):
    assert formatting.on_day(day, TODAY) == said


def test_a_time_is_said_as_the_persons_own_day():
    assert formatting.on_day_utc(datetime(2026, 12, 27, 20, tzinfo=timezone.utc), "Asia/Kolkata", TODAY) == "28 Dec"


def test_the_new_bests_counted_are_the_lifts_that_have_one():
    squat, press = ({"exercise": name, "kind": kind} for name, kind in (("Back Squat", "estimated_max"), ("Bench Press", "heaviest_weight")))
    assert glance.peaks([{"new_bests": [squat, {**squat, "kind": "heaviest_weight"}, press]}, {"new_bests": None}, {}]) == 2
    assert glance.peaks([]) == 0


@pytest.fixture
def a_monday(monkeypatch):
    """The person of 4 weeks lifts on a Monday, with new bests, and not on every day."""
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 12, 28, 12, tzinfo=timezone.utc))


def test_todays_head_counts_the_peaks_on_the_page(a_monday, full):
    main = main_of(full.get(pages()[0]).text)
    [head] = main.find_all("span", "won")
    peaks = [one for one in main.find_all("summary", "lift") if one.find_all("i", "best") or one.find_all("span", "best")]
    assert peaks and head.text() == f"{len(peaks)} new best{'' if len(peaks) == 1 else 's'}"


@pytest.mark.parametrize("held, said", [
    ({"from": "2027-01-30", "to": "2027-02-14"}, "30 Jan to 14 Feb"), ({"from": "2027-01-30", "to": None}, "30 Jan at the soonest"),
    ({"from": "2027-01-30", "to": "2027-01-30"}, "30 Jan"), ({"from": "2026-12-28", "to": "2027-01-05"}, "By 5 Jan"), (None, "Not known yet")])
def test_the_likely_date_of_a_goal(held, said):
    assert signed_in_web.likely({"projected_range": held}, TODAY) == said


def test_the_plans_mark_carries_its_name_inside_the_bar():
    def side(plan: float) -> str:
        [found] = re.findall(r'<text class="goal-words([^"]*)" x="([^"]*)%" y="42">Plan</text>', str(drawn.way(0, 50, 100, plan, "a", "b")))
        assert 0 <= float(found[1]) <= 100
        return found[0].strip()
    assert [side(plan) for plan in (0, 50, 100)] == ["", "mid", "end"]
    assert "Plan" not in drawn.way(0, 50, 100, None, "a", "b")
