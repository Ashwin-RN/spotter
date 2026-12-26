"""The test chats of the first-time set-up (contract docs/contracts/first-time-set-up.md, part E): the file loads, shares no
id with the others, and what each seeds goes in. A run is asked for by hand:

    python -m evals.run --switched --cases evals/setup_cases.json"""
import json

import pytest

from evals import figures, judge, run, switched

CASES_FILE = figures.CASES_FILE.parent / "setup_cases.json"
CASES = switched.load_cases(CASES_FILE)


def test_the_file_asks_every_answer_of_what_matters_and_of_a_missed_target_and_shares_no_id():
    from app import wants
    ids = {c["id"] for c in CASES}
    assert len(ids) == len(CASES)
    assert {f"setup_doing_{c.value}" for c in wants.BY_NAME["focus"].choices} <= ids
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
