"""That a person stopped following a thing is kept as their choice, by the thing's id, and not read from an old version, which the sweep
deletes (app/services/wants.py, things.follow_named). Every name and figure is made up. No network; in-process clients only."""
import pytest
from sqlalchemy import delete, select

from app import db, fitness_store, services
from app.models import User
from app.services import account, export, looks, things, wants
from app.thing_store import Thing
from app.want_store import PersonWant
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take  # noqa: F401 - fixtures
from tests.test_things_said import drop, edit, start, thing  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


def kept(uid: int) -> list[tuple]:
    with db.new_session() as s:
        return [tuple(row) for row in s.execute(select(PersonWant.name, PersonWant.answer).where(PersonWant.user_id == uid))]


@pytest.fixture
def forget(send):  # noqa: F811
    """What the sweep does in the end: every kept version is gone."""
    def one() -> None:
        with db.session_scope() as s:
            s.execute(delete(fitness_store.Revision).where(fitness_store.Revision.user_id == send.uid))
    return one


@pytest.fixture
def pill(send, take, forget):  # noqa: F811
    """A pill named for what it holds, logged once more when no version is left."""
    def one(name: str = "Zorbium", called: str | None = None) -> None:
        forget()
        ok(take(f"{called or name} pill", 1, holds=holds(100, name=name), more={"allow_repeat": True}))
    return one


@pytest.fixture
def undo(send, thing):  # noqa: F811
    def one(name: str = "Zorbium") -> dict:
        at = thing(name)
        return ok(send("restore_entry", kind="thing", entry_id=at.id, revision=at.revision, undo_edit=True))
    return one


def test_one_they_stopped_stays_so_when_no_version_is_left(send, thing, edit, pill):  # noqa: F811
    pill()
    assert thing("Zorbium").followed == "taken" and kept(send.uid) == []
    ok(edit("Zorbium", follow=False))
    pill()
    assert thing("Zorbium").followed == "no" and kept(send.uid) == [(f"stopped:{thing('Zorbium').id}", "yes")]


def test_one_never_stopped_is_still_followed_by_its_pill(send, thing, pill):  # noqa: F811
    ok(start(send, follow=False, unit="mg"))  # never followed, so nothing was stopped
    assert kept(send.uid) == []
    pill()
    assert thing("Zorbium").followed == "taken"


def test_followed_again_takes_the_choice_away_and_a_second_stop_keeps_it(send, thing, edit, pill):  # noqa: F811
    pill()
    for follow, rows in ((False, 1), (True, 0), ("taken", 0), (False, 1)):
        ok(edit("Zorbium", follow=follow))
        assert len(kept(send.uid)) == rows
    pill()
    assert thing("Zorbium").followed == "no"


def test_a_target_that_follows_it_again_takes_the_choice_away(send, thing, edit, pill):  # noqa: F811
    pill()
    ok(edit("Zorbium", follow=False))
    with db.session_scope() as s:
        assert things.follow(s, s.get(Thing, thing("Zorbium").id), things.IN_FOOD_TOO, "web")[1] is None  # filing.py, as a target is set
    assert kept(send.uid) == []


def test_an_undo_of_a_stop_follows_it_and_takes_the_choice_away(send, thing, edit, undo):  # noqa: F811
    ok(start(send, follow=True, unit="mg"))
    ok(edit("Zorbium", follow=False))
    assert len(kept(send.uid)) == 1
    undo()
    assert thing("Zorbium").followed == "all" and kept(send.uid) == []


def test_an_undo_of_a_follow_is_a_stop(send, thing, edit, undo, pill):  # noqa: F811
    pill()
    ok(edit("Zorbium", follow=False))
    ok(edit("Zorbium", follow=True))
    undo()
    assert thing("Zorbium").followed == "no" and len(kept(send.uid)) == 1
    pill()
    assert thing("Zorbium").followed == "no"


def test_an_undo_of_another_change_leaves_the_choice(send, thing, edit, undo, pill):  # noqa: F811
    pill()
    ok(edit("Zorbium", follow=False))
    ok(edit("Zorbium", name="Zorbium salt"))
    undo("Zorbium salt")
    pill()
    assert thing("Zorbium").followed == "no"


def test_a_refused_edit_keeps_no_choice(send, edit):  # noqa: F811
    ok(start(send, follow=True, unit="mg"))
    assert "error" in edit("Zorbium", follow=False, same_as="Nobody has this") and kept(send.uid) == []


@pytest.mark.parametrize("stopped, rows, after", [(True, 1, "no"), (False, 0, "all")])
def test_one_deleted_and_brought_back_is_as_it_was(send, thing, edit, drop, pill, stopped, rows, after):  # noqa: F811
    ok(start(send, follow=True, unit="mg"))
    if stopped:
        ok(edit("Zorbium", follow=False))
    ok(drop("Zorbium"))
    assert len(kept(send.uid)) == rows
    pill()  # its name brings it back
    back = thing("Zorbium")
    assert back.deleted_at is None and back.followed == after and len(kept(send.uid)) == rows


@pytest.mark.parametrize("stopped", ["Zorbium", "Yorbine"])
def test_of_2_read_as_one_a_stop_of_either_stands(send, thing, edit, pill, stopped):  # noqa: F811
    for name in ("Zorbium", "Yorbine"):
        ok(start(send, name, follow=name == stopped, unit="mg"))
    ok(edit(stopped, follow=False))
    ok(edit("Zorbium", same_as="Yorbine"))
    pill()
    pill("Yorbine")
    assert (thing("Zorbium").followed, thing("Yorbine").followed) == ("no", "no")
    ok(edit("Zorbium", same_as=None))  # apart again, each with its own choice
    assert kept(send.uid) == [(f"stopped:{thing(stopped).id}", "yes")]
    for name in ("Zorbium", "Yorbine"):
        pill(name)
        assert thing(name).followed == ("no" if name == stopped else "taken")


def test_it_is_no_answer_and_in_no_read_and_no_download(send, edit, site):  # noqa: F811
    def read() -> tuple:
        with db.new_session() as s:
            asked, look = looks.beside(s, send.uid)
            return (asked, wants.of(s, send.uid), look.rows(), looks.worn(s, send.uid).rows(), send("whoami").get("wants"))

    def files() -> dict[str, str]:
        return {name: text if isinstance(text, str) else text.decode() for name, text in export.export_data(send.uid)["files"].items()}
    ok(start(send, follow=True, unit="mg"))
    before = read()
    ok(edit("Zorbium", follow=False))
    assert len(kept(send.uid)) == 1 and read() == before
    assert before[0].held == {} and before[0].to_ask == wants.ASKED  # nothing counts as asked
    assert "your_answers.csv" not in files() and not any("stopped:" in text for text in files().values())
    assert "error" not in services.update_settings(send.uid, {"detail": "full"}, "web")
    assert files()["your_answers.csv"].count("\n") == 2  # the header and the 1 answer
    assert "stopped:" not in site[0].get("/settings").text


def test_it_goes_with_their_health_data_and_with_the_account(send, edit):  # noqa: F811
    def stop() -> None:
        ok(start(send, follow=True, unit="mg"))
        ok(edit("Zorbium", follow=False))
        assert len(kept(send.uid)) == 1
    stop()
    assert account.purge(send.uid)["purged"] and kept(send.uid) == [] and every(Thing, send.uid) == []
    stop()
    assert account.delete_account(send.uid)["deleted"] and kept(send.uid) == []
    with db.new_session() as s:
        assert s.get(User, send.uid) is None
