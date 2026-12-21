"""P6, package B, in Chromium: a ten-year file is one pick and one yes, a file past 8 MiB of rows is refused on the
device with its size and nothing sent, and no date ranges are offered. Synthetic files only; the page reaches the
app's own address only. The engine is package A's own (tests/test_import_parts_page.py's Engine: the real functions,
the runner advanced by run_until_idle in the test, never by a thread)."""

from datetime import date, timedelta

import pytest

from app.services import import_file
from tests.test_import_parts_page import Engine, run_of

from .test_import_page import pick
from .test_stage9_review_probes import bodies


@pytest.fixture
def engine(monkeypatch):
    return Engine(monkeypatch)


def weigh_ins(days: int, per_day: int = 1) -> bytes:
    first = date(2026, 12, 16) - timedelta(days=days - 1)
    lines = ["date,weight_kg"] + [f"{first + timedelta(days=k)},{80 + (k % 7) / 10}"
                                  for k in range(days) for _ in range(per_day)]
    return ("\n".join(lines) + "\n").encode()


def test_ten_year_file_one_pick_one_yes(page, served, engine):
    """3,653 daily weigh-ins, ten years: one pick, one Preview that posts every row once, the page saying it checks
    the file, then the preview with its promise, one yes, and the page drawing the import being written."""
    p = page.page
    pick(page, "weights.csv", weigh_ins(3653))
    with p.expect_navigation(timeout=120_000):
        p.click("#import-go")
    assert "batch=" in p.url and p.locator("#import-ranges").count() == 0
    sent = bodies(page)
    assert len(sent) == 1 and len(sent[0]["rows"]) == 3653
    assert "Checking your file: 3,653 rows. This page updates by itself." in p.inner_text("main")
    batch = int(p.url.split("batch=")[1].split("&")[0])
    assert engine.check() == 1
    p.goto(p.url)
    assert import_file.PROMISE in p.inner_text("main")
    with p.expect_navigation():
        p.get_by_role("button", name="Yes, import 3,653 entries").click()
    assert run_of(served.user_id, batch).state == "writing"
    assert "Writing: 0 of 3,653 entries written. You can leave this page: Spotter carries on." in p.inner_text("main")
    assert p.get_by_role("link", name="Stop and undo this import").count() == 1
    assert len(bodies(page)) == 1  # the yes carries no rows


def test_too_large_file_refused_in_the_page(page, served, engine):
    """Past 8 MiB of rows (16 weigh-ins a day for 27 years, 160,000 rows): refused on the device with its size in
    MiB and the limit, and nothing posted."""
    p = page.page
    pick(page, "weights.csv", weigh_ins(10_000, per_day=16))
    p.click("#import-go")
    p.wait_for_selector("#import-map-problem:not([hidden])", timeout=120_000)
    said = p.inner_text("#import-map-problem")
    assert said.startswith("This file holds ") and said.endswith(
        " MiB of rows. Spotter takes up to 8 MiB in one import, about 150,000 entries. Nothing was sent."), said
    size = float(said.split("holds ")[1].split(" MiB")[0])
    assert size > 8
    assert page.posts == []


def test_no_ranges_offered(page, served, engine):
    """2,001 weigh-ins, once offered as date ranges: now one send, on the plan path."""
    p = page.page
    pick(page, "weights.csv", weigh_ins(2001))
    with p.expect_navigation(timeout=120_000):
        p.click("#import-go")
    assert p.locator("#import-ranges, .import-ranges").count() == 0
    assert len(bodies(page)) == 1 and len(bodies(page)[0]["rows"]) == 2001
    assert "Checking your file: 2,001 rows." in p.inner_text("main")
