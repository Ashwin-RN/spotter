"""What was going on, marked on the Body weight chart and on a lift's chart (contract figures-phase-3.md, 3g). The clock is
pinned, as in test_time_frames."""

from datetime import timedelta

import pytest

from app import db, services
from app.models import User
from app.services import happened, spells

from . import signed_in as signed_in_page
from .test_pages_text import parse
from .test_time_frames import TODAY, ago, squat, weigh
from .test_web import client, only_user, pinned, seam, sign_in, web_client  # noqa: F401 - fixtures

PAGES = ("/progress", "/progress/back-squat")


@pytest.fixture
def signed_in(client, pinned):  # noqa: F811
    sign_in(client)
    uid = only_user().id
    for n in (0, 6, 13, 20, 27):
        weigh(uid, n, 80)
        squat(uid, n, 100)
    return client, uid


def every(uid):
    with db.new_session() as s:
        return spells.of(s, s.get(User, uid), ago(400), TODAY, True, today=TODAY)


def event(uid, about, word, first, last):
    assert "error" not in happened.log(uid, "event", {
        "about": about, "word": word, "date": ago(first).isoformat(), "until": ago(last).isoformat()}, "claude")


@pytest.mark.parametrize("address", PAGES)
def test_what_was_going_on_in_the_chart_s_days_is_marked_and_said(signed_in, address):
    page, uid = signed_in
    bare = page.get(address).text
    assert "mark-word" not in bare and "mark-says" not in bare
    event(uid, "ill", "flu", 14, 10)
    event(uid, "away", "old trip", 400, 390)  # before the chart's first day
    marked = page.get(address).text
    # The days are shaded once on the chart, and the words stand under it, or in a row of their own on a lift's page.
    [bands] = parse(marked).find_all("g", "mark-bands")
    [said] = parse(marked).find_all("ul", "mark-says") if address == "/progress" else signed_in_page.row(
        signed_in_page.main(marked), "Marked on the line").find_all("ul")
    assert len(bands.find_all("rect")) == 1 and [li.text().split(":")[1].strip() for li in said.find_all("li")] == ["flu"]
    assert "mark-word" not in marked and "old trip" not in marked


def test_only_what_the_person_said_happened_is_marked(signed_in):
    """A gap in training and a target that changed are marked on the pages a link opens, not here."""
    page, uid = signed_in
    squat(uid, 200, 90)
    for goal in (2000, 2200):
        assert "error" not in services.update_settings(uid, {"calorie_target_kcal": goal}, "web")
    assert {"off", "target"} <= {x.source for x in every(uid)}
    assert all("mark-word" not in page.get(address).text and "mark-says" not in page.get(address).text for address in PAGES)


def test_another_person_s_is_not(signed_in, make_user):
    page, _ = signed_in
    event(make_user().id, "ill", "flu", 14, 10)
    for address in PAGES:
        text = page.get(address).text
        assert "mark-word" not in text and "mark-says" not in text and "mark-bands" not in text and "flu" not in text, address


def test_a_lift_with_no_chart_marks_nothing(client, pinned):  # noqa: F811
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_lifts(uid, {"date": (TODAY - timedelta(days=1)).isoformat(),
                                                   "sets": [{"exercise": "Pull Up", "weight_kg": 0, "reps": 8}]}, "claude")
    event(uid, "ill", "flu", 5, 0)
    bare = client.get("/progress/pull-up").text
    assert "mark-word" not in bare and "mark-says" not in bare
