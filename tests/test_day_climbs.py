"""A day with only a climb shows it: on Today, on its day page and in the 28-day grid, as the assistant's get_log does."""

import re
from datetime import date, timedelta

import pytest

from app import services
from app.services import context_activity
from tests.test_pieces_page import main_of
from tests.test_rebirth_activity_surfaces import call, climb_forms, edit_fields, page_of
from tests.test_rebirth_memory import DAY as ON, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

DAY, BEFORE = ON.isoformat(), (ON - timedelta(days=1)).isoformat()


def climb(uid, on, grade="V4", key="climb-0001", **details):
    done = context_activity.record_climb(uid, on=date.fromisoformat(on), scale="V scale", grade=grade,
                                         **{"attempts": 3, "completed": True, **details}, key=key, approved=True)
    assert done["status"] == "recorded", done
    return done



def words(page, on):
    return re.search(rf'<a class="pill ([^"]*)" href="/day/{on}"><span class="sr">[^<]*: ([^<]+)</span>', page).groups()


def test_a_climb_alone_shows_on_today_its_day_and_the_grid(site):
    client, _, uid, _ = site
    empty = page_of(client, f"/day/{DAY}")
    assert "Nothing logged yet" in empty and 'id="climbs-title"' not in empty and "Cardio only" in empty
    climb(uid, DAY)
    today = page_of(client, f"/day/{DAY}")
    assert "Nothing logged yet" not in today and "Climbs logged" in today
    assert re.search(r'id="climbs-title">Climbs</h2>.*?V4 \(V scale\).*?3 attempts, completed', today, re.S)
    assert words(today, DAY) == ("is-cardio is-today", "climbs only") and "Cardio or climbs only" in today
    assert words(today, BEFORE) == ("is-none", "no training logged")


def test_an_older_days_climbs_show_there_and_in_todays_grid(site):
    client, token, uid, _ = site
    climb(uid, BEFORE, attempts=1, completed=False)
    climb(uid, BEFORE, grade="6a", key="climb-0002")
    before = page_of(client, f"/day/{BEFORE}")
    assert "V4 (V scale)" in before and "1 attempt, not completed" in before and "6a (V scale)" in before
    today = page_of(client, f"/day/{DAY}")
    assert "Nothing logged yet" not in today and 'id="climbs-title"' not in today
    assert words(today, BEFORE) == ("is-cardio", "climbs only")
    call(client, token, "log", kind="cardio", details={"exercise": "Treadmill Walk", "minutes": 20, "date": BEFORE})
    assert words(page_of(client, f"/day/{DAY}"), BEFORE) == ("is-cardio", "cardio and climbs")
    call(client, token, "log", kind="lifts",
         details={"date": BEFORE, "sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5}]})
    assert words(page_of(client, f"/day/{DAY}"), BEFORE) == ("is-lift", "lift session")


def test_a_climbs_delete_on_its_day_takes_it_away(site):
    client, _, uid, _ = site
    climb(uid, DAY)
    path = re.search(r'href="(/entries/climb/\d+/delete)"', page_of(client, f"/day/{DAY}")).group(1)
    assert "V4 (V scale)" in page_of(client, path)
    held = services.get_log(uid, climbs=True)["days"][0]["climbs"][0]
    assert post(client, path, revision=held["revision"]).status_code == 303
    after = page_of(client, f"/day/{DAY}")
    assert "V4" not in main_of(after).text() and "Nothing logged yet" in after


def test_the_grid_says_climbs_only_where_activities_have_switched(site):
    _, _, uid, _ = site
    climb(uid, DAY)
    grid = {d["date"]: d for d in services.get_days(uid)["days"]}
    assert grid[DAY]["climbs"] == 1 and "climbs" not in grid[BEFORE]


def test_a_person_whose_only_climb_is_months_old_is_not_new(site):
    client, token, uid, _ = site
    assert services.account_empty(uid) == {"empty": True} and "new_account_note" in call(client, token, "whoami")
    climb(uid, (ON - timedelta(days=90)).isoformat())
    assert services.account_empty(uid) == {"empty": False}  # past the 28 days Today draws
    assert "Nothing logged yet" not in page_of(client, f"/day/{DAY}")
    assert "new_account_note" not in call(client, token, "whoami")


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_climbs_edit_form_with_no_date_moves_nothing(site, blank):
    client, _, uid, _ = site
    climb(uid, BEFORE)
    form = climb_forms(page_of(client, "/settings/climbing"))[0]
    sent = edit_fields(form, scale="V scale", date=blank, attempts="7")
    assert post(client, "/settings/climbing", **sent).status_code == 400
    [held] = services.get_log(uid, date=BEFORE, climbs=True)["days"][0]["climbs"]
    assert (held["date"], held["attempts"], held["revision"]) == (BEFORE, 3, 1)
