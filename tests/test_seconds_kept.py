"""A time is kept, compared, shown and handed out at the second it was said at (rules.kept_minutes)."""

import csv
import io

import pytest

from app import formatting, metrics, rules, services
from tests.test_import import ago, imp, run
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

RUN = "Outdoor Run"
SAID = {"minutes to 2 decimals": {"minutes": 41.33}, "minutes in full": {"minutes": 41.333333}, "seconds": {"time_s": 2480}}


def test_every_second_of_10_hours_comes_back_however_it_was_sent():
    for seconds in range(60, 36_001):
        exact = seconds / 60
        kept = rules.bounded("minutes", exact)[0]
        assert kept == rules.bounded("minutes", round(exact, 2))[0] == rules.bounded("minutes", kept)[0], seconds
        assert round(kept * 60) == seconds and formatting.clock(kept) == formatting.clock(exact), seconds


@pytest.mark.parametrize("km", [0.4, 1.0, 1.61, 5.0, 10.01, 42.2])
def test_a_pace_is_the_one_the_seconds_give(km):
    for seconds in range(60, 36_001, 7):
        # halves of a second are left out: there the exact answer itself is between two
        if abs(seconds / km % 1 - 0.5) > 0.001:
            kept = rules.bounded("minutes", seconds / 60)[0]
            assert metrics.pace(km, kept) == formatting.clock(seconds / km / 60), seconds


@pytest.mark.parametrize("said", SAID)
def test_a_run_of_41_20_reads_41_20_everywhere(site, said):
    client, token, uid, _ = site
    out = call(client, token, "log", items=[{"kind": "cardio", "details": {"parts": [
        {"movement": RUN, "distance_km": 8, **SAID[said]}]}}])
    assert "41:20" in str(out) and "41:18" not in str(out)
    read = services.get_cardio(uid, exercise=RUN)
    assert round(read["sessions"][0]["minutes"] * 60) == 2480 and read["sessions"][0]["pace"] == "5:10"
    assert "41:20" in client.get(f"/day/{DAY}").text
    held = list(csv.DictReader(io.StringIO(services.export_data(uid)["files"]["cardio_entries.csv"].lstrip("\ufeff"))))
    assert round(float(held[0]["minutes"]) * 60) == 2480


def test_a_goal_of_25_20_is_reached_by_a_run_of_25_20(make_user):
    person = make_user()
    ok(services.set_goal(person.id, {"kind": "cardio_best", "exercise": RUN, "distance_km": 5, "start_value": 28,
                                     "target_value": 25.33, "target_date": ago(-60)}, "claude"))
    ok(services.log_cardio(person.id, {"exercise": RUN, "minutes": 25 + 20 / 60, "distance_km": 5}, "claude"))
    goal = services.get_goals(person.id)["goals"][0]
    assert "25:20" in goal["label"] and goal["status"] == "reached"


def test_a_file_brought_in_when_times_were_kept_to_a_tenth_is_still_known(make_user):
    person = make_user()
    imp(person, run(ago(3), RUN, 41.3, 8))   # as it was kept then
    again = imp(person, run(ago(3), RUN, 41 + 20 / 60, 8))
    assert again["counts"]["cardio_entry"]["already_there"] == 1 and again["counts"]["cardio_entry"]["written"] == 0
