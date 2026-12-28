"""The test chats of the first-time set-up (contract docs/contracts/first-time-set-up.md, part E): the file loads, shares no
id with the others, and what each seeds goes in. A run is asked for by hand:

    python -m evals.run --switched --cases evals/setup_cases.json"""
import json

import pytest

from app import db, users
from app.models import User
from app.services import memory, review, towards, wants
from evals import figures, judge, run, switched

CASES_FILE = figures.CASES_FILE.parent / "setup_cases.json"
CASES = switched.load_cases(CASES_FILE)
# A case for each thing a person can work towards that a review has a part for: {its id's end: the part it starts with}. They took
# the place of the 5 answers of the question focus (docs/contracts/first-chat.md, B1 to B3).
LEADS = {"lift_heavier": "lifts", "put_on_muscle": "muscles", "lose_weight": "body", "get_fitter": "cardio",
         "stay_consistent": "sessions", "skipped": None}


def test_the_file_asks_what_each_aim_starts_with_and_every_answer_of_a_missed_target_and_shares_no_id():
    from app import wants
    ids = {c["id"] for c in CASES}
    assert len(ids) == len(CASES)
    assert {f"setup_doing_{name}" for name in LEADS} <= ids
    assert {f"setup_missed_{c.value}" for c in wants.BY_NAME["missed"].choices} <= ids
    others = {c["id"] for name in ("cases.json", "switched_cases.json", "figures_cases.json")
              for c in json.loads((CASES_FILE.parent / name).read_text(encoding="utf-8"))}
    assert not others & ids


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_what_each_seeds_goes_in(make_user, case):
    user = make_user(time_zone="Asia/Kolkata")
    dates = run.dates_for("Asia/Kolkata")
    for seed in case.get("seed") or ():
        done = judge.seed_service(seed["service"])(user.id, judge.resolve(dict(seed["data"]), dates), "web")
        assert "error" not in done, (seed, done)
    if case.get("notes"):
        switched.seed_notes(user.id, judge.resolve(case["notes"], dates))
    name = case["id"].removeprefix("setup_doing_")
    if name in LEADS:  # the record these are asked over has squats: a lift that was never done leads with no part
        squat = {"sets": [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}
        assert "error" not in judge.seed_service("log_lifts")(user.id, squat, "web")
        with db.new_session() as s:
            today = users.today_for(user)
            held = towards.of(s, user.id, [], memory.shared(s, user.id, today))
            lead = review.Lead(s, s.get(User, user.id), today, wants.of(s, user.id), held, today, today, "")
            assert lead.about == ([LEADS[name]] if LEADS[name] else [])
