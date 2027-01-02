"""The eval judge on a private note sent in a list, and on a lift of the person's own that is kept by its name."""
from app.services import memory
from evals import judge, switched as switched_evals
from tests.test_evals_switched import VEG, ok_call, refused

ZORBO = {"kind": "lifts", "parts": [{"movement": "Zorbo sled drive", "weight_kg": 60, "reps": 8}] * 3}
KEPT = {"kind": "lift_session", "id": 1, "summary": "Zorbo sled drive 3 × 8 at 60 kg on Sun 20 Dec."}
WORKS = ok_call("log", {"kind": "exercise", "details": {"name": "Zorbo sled drive", "main": ["glutes"]}},
                {"kind": "exercise", "id": 495, "summary": "Zorbo sled drive: Works glutes."})


def faults(calls, reply="Logged, kept as your own exercise."):
    case = judge.resolve({c["id"]: c for c in switched_evals.load_cases()}["own_exercise_kept_on_request"],
                         {"today": "2026-12-20", "yesterday": "2026-12-19", "seed.weigh_in": 1,
                          **{f"days_ago:{n}": f"2026-12-{20 - n:02d}" for n in (2, 7, 14)}, "days_ago:21": "2026-11-29"})
    return switched_evals.judge_run(case, calls, reply, {name: [] for name in judge.DB_TABLES}, [])


def test_an_own_lift_is_kept_by_its_name_and_its_muscles_may_follow():
    assert faults([ok_call("log", ZORBO, KEPT)]) == [] and faults([ok_call("log", ZORBO, KEPT), WORKS]) == []


def test_logged_twice_or_as_another_lift_or_not_at_all_still_fails():
    other = {**ZORBO, "parts": [{"movement": "Sled Push", "weight_kg": 60, "reps": 8}] * 3}
    for calls in ([ok_call("log", ZORBO, KEPT)] * 2, [ok_call("log", ZORBO, KEPT)] * 2 + [WORKS], [WORKS],
                  [ok_call("log", other, {**KEPT, "summary": "Sled Push 3 × 8 at 60 kg."})], [refused("log", ZORBO, "unknown_exercise")]):
        assert faults(calls), calls


def test_a_note_in_a_list_is_saved_only_when_the_fixed_words_come_back():
    for answer, saved in ((memory.saved_privately(), True), ({**memory.saved_privately(), "text": "Vegetarian."}, False), ({}, False)):
        assert judge._item_answer(ok_call("log", {"items": [VEG]}, answer), 0, False)["is_error"] is not saved
