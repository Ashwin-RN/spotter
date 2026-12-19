"""Another account cannot reach an entry's earlier values on the switched stores.

No function takes a revision row. The undo is the only way to one, through the entry: here it is refused for another
account on every switched kind, and the owner's undo still works afterwards, so nothing was spent.
"""
from sqlalchemy import func, select

from app import db, fitness_store, measure_store, services
from tests.test_rebirth_activities import DAY, climb, lift
from tests.test_rebirth_food import eat, entries_of, person, roti, switched  # noqa: F401 - fixtures
from tests.test_rebirth_measures import measure


def _kept(table, uid):
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(table).where(table.c.user_id == uid))


def test_another_account_cannot_undo_an_edit_of_any_switched_kind(person, make_user):
    other = make_user(time_zone="UTC").id
    session = lift(person, ("Deadlift", 100, 5))["id"]
    run = services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "date": DAY}, "claude")["id"]
    wall = climb(person, "V4", key="climb-key-01")["id"]
    food_id = roti(person)["food"]["id"]
    eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"})
    (meal,) = entries_of(person)
    waist = measure(person, "waist", 84)["id"]
    edits = (("lift_session", session, {"notes": "heavy"}), ("cardio_entry", run, {"minutes": 35}),
             ("climb", wall, {"grade": "V5"}), ("food_entry", meal["id"], {"meal": "lunch"}),
             ("measurement", waist, {"value": 85}))
    for kind, item, change in edits:
        done = services.edit_entry(person, kind, item, change, "web")
        assert "error" not in done, (kind, done)
    kept = _kept(fitness_store.revisions, person), _kept(measure_store.history, person)
    assert kept == (4, 1)
    for kind, item, _ in edits:
        for revision in (None, 1, 2):
            refused = services.restore_entry(other, kind, item, "web", undo_edit=True, revision=revision)
            assert refused["error"] == "not_found", (kind, refused)
    assert (_kept(fitness_store.revisions, person), _kept(measure_store.history, person)) == kept
    assert (_kept(fitness_store.revisions, other), _kept(measure_store.history, other)) == (0, 0)
    for kind, item, _ in edits:  # the owner's own undo still finds each
        undone = services.restore_entry(person, kind, item, "web", undo_edit=True)
        assert "error" not in undone, (kind, undone)
