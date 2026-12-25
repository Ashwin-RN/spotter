"""Hard sets as a thing with a figure a week (contract figures-phase-2, 2h; the seam with phase 3): by its name it has a line, a
comparison and an around, and a week whose sets nobody spoke for is a week not known, never one of 0."""
from app.services import page_reads
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import person  # noqa: F401 - fixtures
from tests.test_reads_details import workout
from tests.test_spells import happened

SAID = {"reps_left": 1}


def told(uid, text, **when):
    ask, missed = page_reads.asked(uid, [text], when.get("over"))
    assert not missed, missed
    return page_reads.answer(uid, ask)["results"][0]


def test_hard_sets_a_week_name_the_weeks_nobody_spoke_for_and_how_many_sets_were(diary):
    """4 weeks of 7 days: 3 hard sets, then 2, then sets with nothing said, then sets with 5 left, which is a true 0."""
    workout(diary, ago(25), *[(100, 5, SAID)] * 3)
    workout(diary, ago(18), *[(100, 5, SAID)] * 2, (100, 5))
    workout(diary, ago(11), *[(100, 5)] * 3)
    workout(diary, ago(4), *[(100, 5, {"reps_left": 5})] * 3)
    uid = diary.save().uid
    found = told(uid, "hard sets", over="4w")
    assert found["show"] == "hard-sets"
    assert found["says"][0].startswith("Sets with 3 or fewer left: 5 sets, 1.7 sets a week over 3 of 4 weeks, with sets with no reps left said in the other 1, "), found
    assert "Reps left said for 8 of 12 sets." in found["says"]
    ask, _ = page_reads.asked(uid, ["hard sets"], "4w")
    [line] = [r for d in page_reads.read(uid, ask, page=True)[2] for r in d.data if r.series]
    assert [mark[1] for mark in line.series[0][1]] == [3, 2, None, 0]


def test_hard_sets_are_set_beside_a_night_and_around_an_event_by_name(diary):
    for n in range(1, 60, 2):
        workout(diary, ago(n), *[(100, 5, SAID)] * (3 if n % 4 == 1 else 1))
        diary.measure(ago(n), "sleep_hours", 8 if n % 4 == 1 else 6)
    uid = diary.save().uid
    happened(uid, "ill", "flu", ago(30), ago(28))
    assert told(uid, "hard sets by sleep")["show"] == "hard-sets~sleep"
    assert "left: 3 sets on" in told(uid, "hard sets by sleep")["says"][0]
    assert "Sets with 3 or fewer left around flu" in told(uid, "hard sets since my flu")["says"][0]
    assert told(uid, "hard sets by muscle")["show"] == "sets~near-failure"
