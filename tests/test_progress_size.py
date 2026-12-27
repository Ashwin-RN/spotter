"""get_progress' answer to an assistant has a most (progress.CEILING): over it the oldest part goes, and note says what
was left out and the call that gives it. A page's read is whole."""

import json
import re

import pytest
from sqlalchemy import select

from app import db, services
from app.models import Exercise
from app.services import progress
from tests.test_trends import day, lift, move, user  # noqa: F401 - user is a fixture

NAMES = 50


def size(out):
    return len(json.dumps(out, separators=(",", ":"), ensure_ascii=False))


@pytest.fixture
def small(monkeypatch):
    """The most brought down, so a short record passes it: the rule is the same at any number."""
    monkeypatch.setattr(progress, "CEILING", 7_000)


def asked(note):
    """The get_data call a note names, as an assistant would send it."""
    area, filters, start, end = re.search(r"area (\w+), filters (\{.*?\}), from_date (\S+) and to_date (\S+)\.", note).groups()
    return {"area": area, "filters": json.loads(filters), "from_date": start, "to_date": end, "limit": 300}


def test_a_long_lift_history_keeps_the_newest_and_names_the_call_for_the_rest(user, small):
    whole = {}
    for n in range(80, 0, -1):
        lift(user, n, kg=100 + (80 - n) * 0.5)
    whole = services.get_progress(user.id, "Deadlift", for_page=True)["lift"]
    out = services.get_progress(user.id, "Deadlift")
    assert size(out) <= 7_000 < size(services.get_progress(user.id, "Deadlift", for_page=True))
    got = out["lift"]
    for key in ("estimated_max_over_time", "bests"):
        assert 5 < len(got[key]) < len(whole[key]) and got[key] == whole[key][-len(got[key]):], key
    grown = ("estimated_max_over_time", "bests")
    assert {k: v for k, v in got.items() if k not in grown} == {k: v for k, v in whole.items() if k not in grown}
    left = len(whole["estimated_max_over_time"]) - len(got["estimated_max_over_time"])
    assert f"{left} older sessions' estimated maxes and " in out["note"] and "80 sessions" in out["summary"]
    rest = services.get_data(user.id, asked(out["note"]))
    assert "error" not in rest, rest
    dates = {row[rest["columns"].index("date")] for row in rest["rows"]}
    kept = {p["date"] for p in got["estimated_max_over_time"]}
    assert dates | kept == {p["date"] for p in whole["estimated_max_over_time"]}


@pytest.mark.parametrize("part, key", progress.GROWS)
def test_a_list_cut_inside_one_day_keeps_the_end_it_is_read_from(monkeypatch, part, key):
    """Every item of one day: a list that runs oldest first keeps its last ones, any other its first, with no hole."""
    monkeypatch.setattr(progress, "CEILING", 3_000)
    items = [{"n": n, "exercise": f"Lift {n:02d}", "date": "2026-12-01", "last_trained": "2026-12-01"} for n in range(60)]
    held = {"exercise": "Deadlift", key: items}
    out = {"summary": "\n".join(item["exercise"] for item in items) if key == "lifts" else "One.",
           **({part: held} if part else {key: items})}
    got = progress._bounded(out)
    left = [item["n"] for item in (got[part] if part else got)[key]]
    assert 1 < len(left) < 60
    oldest_first = key in ("estimated_max_over_time", "bests")
    assert left == list(range(60))[-len(left):] if oldest_first else left == list(range(len(left)))


def test_a_long_activity_keeps_its_newest_sessions(user, small):
    for n in range(60, 0, -1):
        move(user, n, 20 + n)
    out = services.get_progress(user.id, "Elliptical")
    assert size(out) <= 7_000
    sessions = out["cardio"]["sessions"]
    assert sessions[0]["date"] == day(user, -1) and 5 < len(sessions) < 60
    assert f"{60 - len(sessions)} older sessions" in out["note"] and out["summary"].startswith("Elliptical: 60 sessions.")
    rest = services.get_data(user.id, asked(out["note"]))
    assert len(rest["rows"]) == 60 - len(sessions)
    assert len(services.get_progress(user.id, "Elliptical", for_page=True)["cardio"]["sessions"]) == 60


def test_every_lift_drops_the_ones_trained_longest_ago_with_their_lines(user):
    with db.new_session() as s:
        listed = list(s.scalars(select(Exercise.name).where(Exercise.kind == "lift", Exercise.retired.is_(False))
                                .order_by(Exercise.id)))
    names = []
    for name in listed:  # those a plain set of weight and reps suits
        r = services.log_lifts(user.id, {"date": day(user, -len(names)), "sets": [
            {"exercise": name, "weight_kg": 50, "reps": 5}]}, "web")
        names += [name] if "error" not in r else []
        if len(names) == NAMES:
            break
    whole = services.get_progress(user.id)
    assert len(whole["lifts"]) == NAMES and "note" not in whole and size(whole) <= progress.CEILING, size(whole)
    progress_most = progress.CEILING
    try:
        progress.CEILING = 12_000
        out = services.get_progress(user.id)
    finally:
        progress.CEILING = progress_most
    kept = [row["exercise"] for row in out["lifts"]]
    assert size(out) <= 12_000 and 5 < len(kept) < NAMES
    assert set(kept) == set(names[:len(kept)]) and kept == sorted(kept)
    lines = out["summary"].split("\n")
    assert [line.split(": estimated")[0] for line in lines[:-1]] == kept
    assert lines[-1] == f"And {NAMES - len(kept)} more lifts, trained longer ago."
    assert f"{NAMES - len(kept)} lifts, trained longest ago" in out["note"]
    assert "get_figures with a lift's name gives one." in out["note"]


def test_many_open_goals_are_cut_too(user, small):
    lift(user, 1)
    for n in range(30):
        r = services.set_goal(user.id, {"kind": "lift", "exercise": "Deadlift", "target_value": 150 + n,
                                        "target_date": day(user, 60 + n)}, "claude")
        assert "error" not in r, r
    for out in (services.get_progress(user.id), services.get_progress(user.id, "Deadlift")):
        goals = out["goals"] if "goals" in out else out["lift"]["goals"]
        assert size(out) <= 7_000 and 0 < len(goals) < 30
        assert f"{30 - len(goals)} open goals. get_figures, with show goals, gives them." in out["note"]


def test_a_year_of_one_lift_comes_whole(user):
    """The most is set from measured answers: 3 sessions a week for a year fits, so an ordinary answer is unchanged."""
    for n in range(156):
        lift(user, 364 - 7 * (n // 3) - 2 * (n % 3), kg=100 + n // 4)
    out = services.get_progress(user.id, "Deadlift")
    assert len(out["lift"]["estimated_max_over_time"]) == 156 and "note" not in out
    assert size(out) < progress.CEILING * 0.75, size(out)


def test_what_was_left_out_is_said_beside_a_lift_with_no_sets(user, small):
    goals = [{"exercise": "Deadlift", "open": True}] * 200
    out = progress._with_note(progress._bounded({"today": day(user, 0), "lifts": [], "goals": goals, "how": "",
                                                 "summary": "No lift sessions logged yet."}),
                              "No lift sessions logged yet.")
    left = 200 - len(out["goals"])
    assert left and out["note"] == (f"Left out to keep this answer short: {left} open goals. get_figures, with show goals, "
                                    "gives them. No lift sessions logged yet.")
