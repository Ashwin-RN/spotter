"""The saved workouts go out with what the person told Spotter that any plan has to fit, before the workouts: an assistant changes a
plan from that answer alone. In the same words as an answer to a question has it, and by the same choices."""
import pytest

from app import services
from app.services import bears_on, happened, memory
from tests.test_one_read import ago, ask, note, said, signed_in, site  # noqa: F401 - fixtures
from tests.test_rebirth_memory import choose, ok, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BINDS = {"limits", "notes", "going_on", "more_notes", "notes_off"}


@pytest.fixture
def plans(site):  # noqa: F811
    """() -> the saved workouts as an assistant reads them, of an account with one."""
    ok(services.save_routine(site[1], {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 8}]}, "web"))
    return lambda: ok(site[0]("get_routines"))


def test_what_binds_stands_before_the_workouts_as_a_question_gets_it(site, plans):  # noqa: F811
    uid, bare = site[1], plans()
    assert not BINDS & {*bare}
    note(uid, "Left shoulder: nothing overhead", "limit", ["left shoulder"])
    note(uid, "Trains at home with dumbbells", "fact", ["training"])
    ok(happened.log(uid, "event", {"about": "ill", "word": "flu", "date": ago(1).isoformat()}, "claude"))
    out, asked = plans(), ask(site, "How am I doing?")
    bound = BINDS & {*out}
    assert bound == {"limits", "notes", "going_on"} and {name: out[name] for name in bound} == {name: asked[name] for name in bound}
    assert max([*out].index(name) for name in bound) < [*out].index("routines")
    assert {name: held for name, held in out.items() if name not in bound} == bare


def test_what_is_over_binds_no_plan(site, plans):  # noqa: F811
    bare = plans()
    note(site[1], "No squats this week", "limit", ["squat"], 20, lasts=ago(10).isoformat())
    ok(happened.log(site[1], "event", {"about": "ill", "word": "flu", "date": ago(9).isoformat(), "until": ago(4).isoformat()}, "claude"))
    assert plans() == bare


@pytest.mark.parametrize("keep", [True, False])
def test_notes_that_are_not_sent_are_told_of_and_never_given(site, plans, keep):  # noqa: F811
    note(site[1], "Left shoulder: nothing overhead", "limit", ["left shoulder"])
    choose(site[1], keep, False)
    out = plans()
    assert "overhead" not in said(out) and "limits" not in out and out["notes_off"].startswith("This account does not let")


def test_the_workouts_are_given_when_the_notes_cannot_be_read(site, plans, monkeypatch):  # noqa: F811
    bare = plans()

    def fails(*_):
        raise RuntimeError("no")
    monkeypatch.setattr(memory, "told", fails)
    out = plans()
    assert out["routines"] == bare["routines"] and "Could not be read this time" in out["note"] and "limits" in out["note"]
    monkeypatch.setattr(bears_on.page_reads, "_open", fails)
    out = plans()
    assert out["routines"] == bare["routines"] and "limits" in out["note"]
