"""The P6 fix round's join: the owner's ruling of 2026-12-21 on an undo's own exercises ("Hide it"). An own exercise
an import made, that only that import's undone entries name, is hidden by the undo: it leaves the list and the
pickers, nothing is deleted, and a restore of one of its entries or the file imported again shows it again. One any
other entry of the person's names, live or deleted, or that the person changed since, stays as it is. The undo's view
says of each which goes, which is hidden and which stays, and why. One rule for the inline undo, the undo in parts and
a stop after a partial write. Synthetic data only; no network; the clock is the neighbours' frozen NOW."""

from sqlalchemy import select

from app import db, import_store, services
from app.services import common, entries, exercises_own, import_file, import_history, import_parts
from tests.test_import_parts_fix_page import (  # noqa: F401 - fixtures
    engine, own, own_state, parts, pressed, sets_of, staged, undo_all, yes,
)
from tests.test_import_parts_page import run_of
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures

HIDE_LINE = ("Zorbo Row is hidden, not deleted: only this import's entries name it, and the undo deletes them. "
             "Restoring one of them, or importing the file again, shows it again.")


def sessions_of(uid, batch) -> list[int]:
    """The lift sessions the batch wrote, by id."""
    Item = import_store.Item
    with db.new_session() as s:
        return list(s.scalars(select(Item.entry_id).where(Item.user_id == uid, Item.batch_id == batch,
                                                          Item.kind == "lift_session", Item.outcome == "written")
                              .order_by(Item.id)))


def picker(uid) -> list[str]:
    """The lifts a name is matched against and a picker offers the person: the list, hidden ones left out."""
    with db.new_session() as s:
        return [e.name for e in common.exercises(s, "lift", uid)]


def logged(uid, name, on="2026-12-01") -> int:
    """A session the person logged themselves with one of their own lifts: its id."""
    return ok(services.log_lifts(uid, {"date": on, "new_session": True, "sets": [
        {"exercise": name, "weight_kg": 20, "reps": 8}]}, "web"))["id"]


def delete_session(session_id: int) -> None:
    """A session deleted as a delete deletes it (entries.remove, the delete's own path)."""
    with db.session_scope() as s:
        entries.remove(s, s.get(import_store.destinations()["lift_session"], session_id), "web")


def three_made(uid) -> int:
    """An import that made 3 own lifts: Zorbo Row named by its rows alone, Zorbo Curl named by its rows and by a session
    the person logged, Zorbo Fly named by nothing. The batch, published."""
    rows = [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Curl")]
    batch = staged(uid, rows, own=[own("Zorbo Row"), own("Zorbo Curl"), own("Zorbo Fly")])
    yes(uid, batch)
    logged(uid, "Zorbo Curl")
    return batch


def test_the_undo_view_says_which_goes_which_is_hidden_and_which_stays_and_why(person):
    batch = three_made(person)
    view = import_history.undo_view(person, batch)
    assert view["own"] == {
        "line": "This import made 3 exercises of your own. Once it is undone, 1 goes, 1 is hidden and 1 stays.",
        "lines": ["Zorbo Fly goes: nothing of yours names it.", HIDE_LINE,
                  "Zorbo Curl stays: something of yours names it besides this import's entries."]}


def test_an_inline_undo_hides_the_one_only_its_entries_name_and_keeps_its_entries(person):
    batch = three_made(person)
    assert "Zorbo Row" in picker(person)
    ok(undo_all(person, batch))
    assert own_state(person) == {"Zorbo Row": True, "Zorbo Curl": False}
    assert "Zorbo Row" not in picker(person) and "Zorbo Curl" in picker(person)
    with db.new_session() as s:  # nothing destroyed: the undone sessions are still there, deleted, under it
        session = import_store.destinations()["lift_session"]
        rows = [s.get(session, k) for k in sessions_of(person, batch)]
        assert rows and all(r is not None and r.deleted_at is not None for r in rows)


def test_a_restore_of_one_of_its_entries_shows_it_again(person):
    batch = three_made(person)
    ok(undo_all(person, batch))
    first = sessions_of(person, batch)[0]  # the Zorbo Row session
    ok(entries.restore_entry(person, "lift_session", first, "web"))
    assert own_state(person) == {"Zorbo Row": False, "Zorbo Curl": False}
    assert "Zorbo Row" in picker(person)


def test_importing_the_file_again_shows_it_again(person):
    batch = three_made(person)
    ok(undo_all(person, batch))
    again = staged(person, [pressed("2026-12-10", name="Zorbo Row")], own=[own("Zorbo Row")])
    assert own_state(person)["Zorbo Row"] is False  # shown for the preview, as the page sends it
    yes(person, again)
    assert own_state(person)["Zorbo Row"] is False and "Zorbo Row" in picker(person)


def test_a_cancelled_import_of_it_again_leaves_it_hidden_as_the_undo_did_so_a_restore_still_shows_it(person):
    batch = three_made(person)
    ok(undo_all(person, batch))
    again = staged(person, [pressed("2026-12-10", name="Zorbo Row")], own=[own("Zorbo Row")])
    ok(import_file.cancel(person, again))
    assert own_state(person)["Zorbo Row"] is True
    ok(entries.restore_entry(person, "lift_session", sessions_of(person, batch)[0], "web"))
    assert own_state(person)["Zorbo Row"] is False


def test_an_exercise_a_deleted_entry_of_the_persons_own_names_stays(person):
    rows = [pressed("2026-12-10", name="Zorbo Row")]
    batch = staged(person, rows, own=[own("Zorbo Row")])
    yes(person, batch)
    delete_session(logged(person, "Zorbo Row"))  # the person's own session, deleted
    view = import_history.undo_view(person, batch)
    assert view["own"]["lines"] == ["Zorbo Row stays: something of yours names it besides this import's entries."]
    ok(undo_all(person, batch))
    assert own_state(person) == {"Zorbo Row": False}


def test_an_exercise_the_person_changed_since_stays_as_it_is(person):
    rows = [pressed("2026-12-10", name="Zorbo Row")]
    batch = staged(person, rows, own=[own("Zorbo Row")])
    yes(person, batch)
    made = next(e for e in exercises_own.listing(person)["exercises"] if e["name"] == "Zorbo Row")
    ok(exercises_own.rename(person, made["id"], "Zorbo Rows", "web"))
    ok(undo_all(person, batch))
    assert own_state(person) == {"Zorbo Rows": False}


def test_a_restore_never_shows_one_the_person_hid_or_changed_after_the_undo(person):
    batch = three_made(person)
    ok(undo_all(person, batch))
    made = next(e for e in exercises_own.listing(person)["exercises"] if e["name"] == "Zorbo Row")
    ok(exercises_own.rename(person, made["id"], "Zorbo Rows", "web"))  # changed while hidden: no longer the undo's
    ok(entries.restore_entry(person, "lift_session", sessions_of(person, batch)[0], "web"))
    assert own_state(person)["Zorbo Rows"] is True
    # A hide of the person's own is never undone by a restore
    curl = logged(person, "Zorbo Curl", "2026-12-02")
    curl_id = next(e for e in exercises_own.listing(person)["exercises"] if e["name"] == "Zorbo Curl")["id"]
    ok(exercises_own.hide(person, curl_id, "web"))
    delete_session(curl)
    ok(entries.restore_entry(person, "lift_session", curl, "web"))
    assert own_state(person)["Zorbo Curl"] is True


def test_the_undo_in_parts_hides_it_at_its_end_and_a_restore_shows_it(person, engine, parts):
    rows = [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Row"),
            pressed("2026-12-12", name="Zorbo Row")]
    batch = staged(person, rows, own=[own("Zorbo Row"), own("Zorbo Fly")])
    assert engine.check() == 1
    yes(person, batch)
    import_parts.run_until_idle()
    assert run_of(person, batch).state == "done"
    view = import_history.undo_view(person, batch)
    assert view["own"]["lines"] == ["Zorbo Fly goes: nothing of yours names it.", HIDE_LINE]
    ok(undo_all(person, batch))
    import_parts.run_until_idle()
    assert run_of(person, batch).state == "stopped" and sets_of(person) == []
    assert own_state(person) == {"Zorbo Row": True}
    ok(entries.restore_entry(person, "lift_session", sessions_of(person, batch)[1], "web"))
    assert own_state(person) == {"Zorbo Row": False}


def test_a_stop_after_a_partial_write_hides_it_too(person, engine, parts):
    rows = [pressed(f"2026-12-1{k}", name="Zorbo Row") for k in range(5)]
    batch = staged(person, rows, own=[own("Zorbo Row")])
    assert engine.check() == 1
    yes(person, batch)
    assert import_parts.run_once() and 0 < run_of(person, batch).entries_written < 5
    view = import_history.undo_view(person, batch)
    assert view["own"]["lines"] == [HIDE_LINE]
    ok(undo_all(person, batch))
    import_parts.run_until_idle()
    assert run_of(person, batch).state == "stopped" and sets_of(person) == []
    assert own_state(person) == {"Zorbo Row": True}


def test_one_the_file_held_hidden_is_hidden_as_the_file_held_it_and_a_restore_leaves_it_hidden(person, engine, parts):
    """A Spotter export's hidden own exercise, made for its rows: a stop part way owes the file's mark. The undo hides
    it as the file held it, so a restore of one of its entries does not show it."""
    rows = [pressed(f"2026-12-1{k}", name="Zorbo Row") for k in range(5)]
    batch = staged(person, rows, source="spotter", own=[own("Zorbo Row", hidden=True)])
    assert engine.check() == 1
    yes(person, batch)
    assert import_parts.run_once() and 0 < run_of(person, batch).entries_written < 5
    assert own_state(person) == {"Zorbo Row": False}
    assert import_history.undo_view(person, batch)["own"]["lines"] == [
        "Zorbo Row is hidden, not deleted, as your file held it: only this import's entries name it."]
    ok(undo_all(person, batch))
    import_parts.run_until_idle()
    assert own_state(person) == {"Zorbo Row": True}
    ok(entries.restore_entry(person, "lift_session", sessions_of(person, batch)[0], "web"))
    assert own_state(person) == {"Zorbo Row": True}


def test_the_own_plan_of_a_run_is_no_use_of_what_it_made(person, engine, parts):
    """An accepted run not yet written holds its reservation of Zorbo Row: its own plan is never a use of what it made
    (exercises_own._in_use, besides), so the view says both go, as the stop then does."""
    rows = [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Row"),
            pressed("2026-12-12", name="Zorbo Row")]
    batch = staged(person, rows, own=[own("Zorbo Row"), own("Zorbo Fly")])
    assert engine.check() == 1
    yes(person, batch)
    row = next(e["id"] for e in exercises_own.listing(person)["exercises"] if e["name"] == "Zorbo Row")
    with db.new_session() as s:
        assert import_parts.reserved(s, person) == {row}
    view = import_history.undo_view(person, batch)
    assert view["own"]["line"] == "This import made 2 exercises of your own. Once it is undone, 2 go."
    ok(undo_all(person, batch))
    assert own_state(person) == {}
