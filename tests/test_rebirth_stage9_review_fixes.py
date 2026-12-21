"""Stage 9 review fixes, the server side: the rulings on the review findings that the probes in
test_rebirth_stage9_review_probes only record. Ruling 7 (the owner's pick by the lead): when the person deleted the
entry an import put in a day's place, an undo of that import never brings back what it replaced, and its answer says
so in one plain sentence. A row of a Spotter export whose estimate cells are both blank comes back with none. Synthetic
data only; no network; the clock is frozen at the neighbours' NOW."""

import json

from sqlalchemy import select

from app import db, fitness_store, services
from app.services import import_undo
from tests.test_rebirth_import_batch import food, imported
from tests.test_rebirth_import_page import staged, yes
from tests.test_rebirth_memory import ok, person, switched  # noqa: F401 - fixtures
from tests.test_rebirth_stage9_review_probes import kcal_on, take_the_files, undo, written


def test_an_undo_never_brings_back_what_the_import_replaced_once_the_person_deleted_its_entry(person):
    imported(person, food("2026-12-14", 400))
    batch = staged(person, food("2026-12-14", 900))
    take_the_files(person, batch, "2026-12-14", "food_entry")
    ok(yes(person, batch))
    assert kcal_on(person, "2026-12-14") == [900]
    ok(services.delete_entry(person, "food_entry", written(person, batch, "food_entry")[0], "web"))
    plan = ok(import_undo.preview(person, batch))
    # The import's own entry, deleted by the person, and the 400 it replaced: neither changes
    assert plan["revert"] == [] and sorted(m.get("why") for m in plan["kept"]) == ["changed", "replaced_deleted"]
    said = ("1 entry you had before this import is not brought back: you deleted the import's entry that took its "
            "place, and that delete stands.")
    assert plan["said"] == [said]
    done = ok(undo(person, batch))
    assert done["said"] == [said] and done["reverted"] == []  # nothing taken back: the batch stands as it was
    assert kcal_on(person, "2026-12-14") == []  # the person's delete stands: 400 is not back


def test_an_undo_with_nothing_left_in_its_place_says_nothing_more(person):
    imported(person, food("2026-12-14", 400))
    batch = staged(person, food("2026-12-14", 900))
    take_the_files(person, batch, "2026-12-14", "food_entry")
    ok(yes(person, batch))
    done = ok(undo(person, batch))
    assert "said" not in done and kcal_on(person, "2026-12-14") == [400]  # the import's 900 out, Spotter's 400 back


def test_an_undo_of_an_earlier_replacement_says_a_later_import_took_its_place(person):
    imported(person, food("2026-12-14", 400))
    a = staged(person, food("2026-12-14", 900))
    take_the_files(person, a, "2026-12-14", "food_entry")
    ok(yes(person, a))
    b = staged(person, food("2026-12-14", 850))
    take_the_files(person, b, "2026-12-14", "food_entry")
    ok(yes(person, b))
    done = ok(undo(person, a))
    assert done["said"] == ["1 entry you had before this import is not brought back: a later import took its place, "
                            "and that one stands."]
    assert kcal_on(person, "2026-12-14") == [850]


def _own_only(uid, name="Zorbo Lonely Press"):
    from app.services import import_file
    data, why = import_file.posted(json.dumps({"rows": [], "units": {}, "source": "spotter", "left_out": [],
                                               "mappings": [], "own": [{"name": name, "kind": "lift",
                                                                        "records": "reps", "linked_to": None}]}))
    assert why is None, why
    return import_file, data


def test_an_archive_of_own_exercises_only_previews_makes_them_on_the_yes_and_cancel_takes_them_back(person):
    from app.services import exercises_own
    import_file, data = _own_only(person)
    batch = ok(import_file.stage(person, data))["batch"]
    view = import_file.view(person, batch)
    assert view["writes"] == 0 and view["keeps"] == 1, view
    assert any("Zorbo Lonely Press" in line for line in view["own"]), view["own"]
    ok(import_file.cancel(person, batch))
    assert exercises_own.listing(person)["exercises"] == []
    batch = ok(import_file.stage(person, data))["batch"]
    ok(yes(person, batch))
    assert [e["name"] for e in exercises_own.listing(person)["exercises"]] == ["Zorbo Lonely Press"]
    assert import_file.view(person, batch)["status"] == "published"


def test_a_send_of_no_rows_and_nothing_to_keep_is_refused_in_words_that_fit():
    from app.services import import_file
    data, why = import_file.posted(json.dumps({"rows": [], "units": {}, "source": None, "left_out": [],
                                               "mappings": []}))
    assert data is None and "no rows and no exercises to keep" in why and "date ranges" not in why


def _cardio_estimates(uid) -> list[tuple]:
    model = fitness_store.cardio_model()
    with db.new_session() as s:
        return [(r.estimated_kcal, r.estimate_weight_kg) for r in s.scalars(select(model).where(model.user_id == uid))]


def test_a_spotter_exports_cardio_with_both_estimate_cells_blank_comes_back_with_none(person):
    ok(services.log_bodyweight(person, {"kg": 75, "date": "2026-12-12", "mode": "reading"}, "web"))
    run = {"kind": "cardio_entry", "date": "2026-12-11", "exercise": "Treadmill Walk", "minutes": 30, "distance": 3,
           "estimated_kcal": "", "estimate_weight_kg": ""}
    batch = staged(person, run, source="spotter")
    ok(yes(person, batch))
    assert _cardio_estimates(person) == [(None, None)]
