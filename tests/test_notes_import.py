"""Notes on every entry, T10: on the folded surface a note on a row of any kind is imported by each of the three ways a
yes is written, a file read in before notes were kept is still already there, and a note that is not added is said. A
surface with a store not switched, and a call that is not bound, take no such note, as before. Synthetic data only;
SQLite files of the test's own; no network."""

import json
import re
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import db, fitness_store, import_store, measure_store, services, weight_store
from app.services import common, import_file, import_parts, imports
from tests.test_notes_entries import log_water
from tests.test_notes_export import TEXTS, as_read, files, table
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_import_batch import (  # noqa: F401 - fixtures
    asked, food, imported, items, lifts, live, preview, run, waist, weigh, write)
from tests.test_rebirth_import_page import shown, staged, yes
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

ON, NEXT = "2026-12-01", "2026-12-02"
NOTE, OTHER = "slept badly", "felt strong"
MODELS = {"bodyweight": weight_store.Weight, "measurement": measure_store.Event,
          "lift_session": fitness_store.ActivitySession, "food_entry": fitness_store.FoodLog,
          "cardio_entry": fitness_store.ActivityCardio}
KINDS = tuple(MODELS)
BUILD = {"bodyweight": lambda on: weigh(on, 80.5), "measurement": lambda on: waist(on, 84), "lift_session": lifts,
         "food_entry": food, "cardio_entry": run}


def row(kind, note=None, on=ON, source=None) -> dict:
    """An import row of the kind with this note, where its kind carries it: a food's on its own entry."""
    out = BUILD[kind](on)
    if note is not None:
        (out["entries"][0] if kind == "food_entry" else out)["notes"] = note
    if source:
        out["source"] = {"namespace": "hevy", "id": source}
    return out


def notes_of(uid, kind) -> list[str]:
    with db.new_session() as s:
        model = MODELS[kind]
        return list(s.scalars(select(model.notes).where(model.user_id == uid, model.deleted_at.is_(None))
                              .order_by(model.id)))


def everything(uid) -> dict:
    return {kind: live(MODELS[kind], uid) for kind in KINDS}


def said_left(n: int) -> str:
    return f"The notes on {n} {'row' if n == 1 else 'rows'} already there were not added."


# ---------------------------------------------------------------- the three writers

WAYS = ("many rows a statement", "a row at a time", "in parts")


def by_way(way, uid, monkeypatch, *rows) -> int:
    """The rows staged and said yes to on the page, written by this way: the batch."""
    if way == "a row at a time":
        monkeypatch.setattr(imports, "CHUNK", 0)
    if way == "in parts":
        monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    batch = staged(uid, *rows)
    import_parts.run_until_idle(limit=100)
    ok(yes(uid, batch))
    import_parts.run_until_idle(limit=100)
    with db.new_session() as s:
        planned = s.scalar(select(import_store.Part.id).where(import_store.Part.batch_id == batch)) is not None
    assert planned == (way == "in parts")
    return batch


@pytest.mark.parametrize("way", WAYS)
def test_each_writer_keeps_the_note_of_every_kind_in_one_yes_and_the_file_again_writes_nothing(person, monkeypatch, way):
    rows = [row(kind, f"  {kind} {NOTE}\n") for kind in KINDS] + [row(kind, on=NEXT) for kind in KINDS]
    by_way(way, person, monkeypatch, *rows)
    for kind in KINDS:
        assert notes_of(person, kind) == [f"{kind} {NOTE}", ""], kind
    held, monkey = everything(person), monkeypatch
    monkey.undo()
    again = ok(preview(person, *rows))
    assert again["row_outcomes"]["already_there"] == len(rows) and "not added" not in again["summary"]
    ok(write(person, again["token"], *rows))
    assert everything(person) == held


def test_a_part_frozen_with_no_notes_key_is_written_with_none(person):
    """The units import_run froze before notes were kept, as write_units reads them: each builder writes ""."""
    noted = ("bodyweight", "measurement", "food_entry")
    with db.session_scope() as s:
        user = common.lock_user(s, person)
        checked, failed, _ = imports._check_rows(s, user, [row(kind) for kind in noted], {
            "weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}, DAY, {"namespace": None})
        assert failed == []
        for r in checked:
            r.update(at=r.get("at"), unmatched=r.get("entries"), unmatched_ordinals=[1])
        units = [{"k": r["n"], "kind": r["kind"], "date": r["date"], "g": None, "origin": None, "occurrence": 1,
                  "content": "0" * 64, "values": imports.unit_values(r)} for r in checked]
        assert "notes" not in json.dumps(units, default=str)
        imports.write_units(s, user, units, "UTC")
    assert {kind: notes_of(person, kind) for kind in noted} == {kind: [""] for kind in noted}


def test_what_is_not_written_yet_is_exported_with_its_note(person, monkeypatch):
    monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    batch = staged(person, *(row(kind, NOTE) for kind in KINDS), *(row(kind, on=NEXT) for kind in KINDS))
    import_parts.run_until_idle(limit=100)
    monkeypatch.setattr(import_parts, "wake", lambda s: None)
    ok(yes(person, batch))
    rows = table(files(person)["import_unwritten.csv"])[1]
    values = {(r["kind"], r["date"]): json.loads(r["values"]) for r in rows}
    assert len(values) == 2 * len(KINDS)
    for kind in KINDS:
        assert values[(kind, ON)]["notes"] == NOTE and "notes" not in values[(kind, NEXT)], kind


# ---------------------------------------------------------------- one form of no note

# _content of a row of each kind with no note, as the code before migration 0035 worked it out: an item keeps this hash,
# and a file read in then is already there only while it stays the same.
BEFORE_0035 = {
    "bodyweight": "124c8529e31f2076d2427d7c74558b6473e2b23cf34032329ad04eb54b680e6d",
    "measurement": "887c56e920afac2b2593abf762c6432f77914d2fc3d25fa8483480da6e0146b3",
    "lift_session": "3fc51cd0f6c06279adbd7ecdc2348ba764036749607be18d944cd9210e14c84e",
    "food_entry": "7f7cb93625f51ec0b874511276ca179da45bf8378d7d3d260bb03ba96c1d09cf",
    "cardio_entry": "50192261c45e12b1a7be475518ebc365892d138593ac1bc61965ea0ce32eb310",
}


def checked_row(kind) -> dict:
    eaten = {"meal": "lunch", "description": "Rice", "kcal": 500, "source": "you_said", "estimated": False}
    return {"kind": kind, "date": date(2026, 12, 1), **{
        "bodyweight": {"kg": 80.5, "at": None},
        "measurement": {"measurement_kind": "waist", "value": 84, "unit": "cm", "source": ("84", "cm")},
        "lift_session": {"notes": "", "keyed": [[1, 1, 100, 5, None, None]]},
        "food_entry": {"entries": [eaten]},
        "cardio_entry": {"exercise": SimpleNamespace(id=7), "values": {"minutes": 30}, "given": {"minutes": 30},
                         "notes": ""}}[kind]}


@pytest.mark.parametrize("kind", KINDS)
def test_a_row_with_no_note_has_the_content_it_had_before_notes_were_kept(kind):
    assert imports._content(checked_row(kind)) == BEFORE_0035[kind]


@pytest.mark.parametrize("nothing", [None, "", "  \n "], ids=["null", "empty", "spaces"])
def test_a_blank_note_is_no_note_and_the_same_file_with_or_without_it_is_already_there(person, nothing):
    bare = [row(kind, source=f"{kind}-1") for kind in KINDS]
    blank = []
    for kind in KINDS:
        r = row(kind, source=f"{kind}-1")
        (r["entries"][0] if kind == "food_entry" else r)["notes"] = nothing
        blank.append(r)
    ok(imported(person, *bare))
    out = ok(preview(person, *blank))
    assert out["row_outcomes"]["already_there"] == len(KINDS) and out["changed"] == []
    assert "not added" not in out["summary"]
    assert {kind: notes_of(person, kind) for kind in KINDS} == {kind: [""] for kind in KINDS}


# ---------------------------------------------------------------- a changed note, said

@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("held, sent", [(None, NOTE), (NOTE, OTHER), (NOTE, None)], ids=["added", "changed", "gone"])
def test_with_a_source_id_a_changed_note_is_a_changed_row_and_is_listed(person, kind, held, sent):
    ok(imported(person, row(kind, held, source="one")))
    out = ok(imported(person, row(kind, sent, source="one")))
    assert out["row_outcomes"]["changed"] == 1 and [c["kind"] for c in out["changed"]] == [kind]
    assert "not added" not in out["summary"] and notes_of(person, kind) == [held or ""]


@pytest.mark.parametrize("kind", KINDS)
def test_without_a_source_id_a_note_an_entry_already_there_lacks_is_counted_and_said(person, kind):
    ok(imported(person, row(kind, NOTE), row(kind, on=NEXT)))
    # the same note, and no note where one is held: nothing is left behind, so nothing is said
    for rows in ([row(kind, NOTE), row(kind, on=NEXT)], [row(kind)]):
        assert "not added" not in ok(preview(person, *rows))["summary"]
    rows = [row(kind, OTHER), row(kind, NOTE, on=NEXT)]
    shown_first = ok(preview(person, *rows))
    assert shown_first["row_outcomes"]["already_there"] == 2 and shown_first["summary"].endswith(said_left(2))
    done = ok(write(person, shown_first["token"], *rows))
    assert done["summary"].endswith(said_left(2)) and notes_of(person, kind) == [NOTE, ""]
    assert ok(preview(person, row(kind, OTHER)))["summary"].endswith(said_left(1))


def test_the_page_says_it_too_in_the_files_rows(person):
    """3 of a day's 4 foods come with another note, and a session of 3 lines with one: 6 of the file's rows."""
    foods = [{"description": f"Food {k}", "kcal": 100 + k, "meal": "lunch"} for k in range(4)]
    session = lifts(ON)
    ok(imported(person, {"kind": "food_entry", "date": ON, "entries": foods}, session))
    noted = [{**f, "notes": OTHER} if k else f for k, f in enumerate(foods)]
    text = json.dumps({"rows": [{"kind": "food_entry", "date": ON, "entries": noted}, {**session, "notes": OTHER}],
                       "units": {"weight_unit": "kg"}, "source": None, "left_out": [], "mappings": [],
                       "row_lines": [[[2, 5]], [[6, 8]]]})
    data, why = import_file.posted(text)
    assert why is None, why
    assert said_left(6) in shown(person, ok(import_file.stage(person, data))["batch"])["summary"]


def test_a_day_of_water_with_two_notes_among_it_holds_them_joined_and_each(person):
    for ml, note in ((250, NOTE), (500, None), (300, OTHER)):
        ok(log_water(person, ml, date=ON, allow_repeat=True, **({"notes": note} if note else {})))

    def day(note):
        return {"kind": "measurement", "date": ON, "measurement_kind": "water_ml", "value": 1050, "notes": note}
    for there in (f"{NOTE}\n{OTHER}", NOTE, OTHER):
        out = ok(preview(person, day(there)))
        assert out["row_outcomes"]["already_there"] == 1 and "not added" not in out["summary"], there
    for lacking in (f"{OTHER}\n{NOTE}", "another"):
        assert ok(preview(person, day(lacking)))["summary"].endswith(said_left(1)), lacking


def test_two_alike_with_two_notes_are_the_same_two_whatever_their_order(person):
    def eat(*notes):
        return {"kind": "food_entry", "date": ON, "entries": [
            {"description": "Milk", "kcal": 120, "meal": "breakfast", **({"notes": n} if n else {})} for n in notes]}
    both = [weigh(ON, 80.5) | {"notes": NOTE}, weigh(ON, 80.5) | {"notes": OTHER}]
    ok(imported(person, *both, eat(NOTE, OTHER, None)))
    assert "not added" not in ok(preview(person, *reversed(both), eat(None, OTHER, NOTE)))["summary"]
    # one held note answers one note sent
    assert ok(preview(person, eat(NOTE, NOTE, OTHER)))["summary"].endswith(said_left(1))


def test_an_entry_the_person_changed_since_still_has_the_note_it_was_imported_with(person):
    ok(imported(person, *(row(kind, NOTE) for kind in KINDS)))
    change = {"bodyweight": {"kg": 80.4}, "lift_session": {"date": NEXT}, "food_entry": {"kcal": 510},
              "cardio_entry": {"minutes": 31}}
    for kind, fields in change.items():
        with db.new_session() as s:
            entry = s.scalar(select(MODELS[kind]).where(MODELS[kind].user_id == person))
        ok(services.edit_entry(person, kind, entry.id, {**fields, "revision": entry.revision}, "web"))
    out = ok(preview(person, *(row(kind, NOTE) for kind in KINDS)))
    assert out["row_outcomes"]["already_there"] == len(KINDS) and "not added" not in out["summary"]
    # with another note: a session's note is in the key it was stored under, so a moved one is then another session
    others = [kind for kind in KINDS if kind != "lift_session"]
    out = ok(preview(person, *(row(kind, OTHER) for kind in others)))
    assert out["row_outcomes"]["already_there"] == 4 and out["summary"].endswith(said_left(4))


# ---------------------------------------------------------------- shapes and sizes

@pytest.mark.parametrize("note", TEXTS, ids=lambda t: ascii(t[:12]))
def test_a_note_of_any_text_goes_in_and_comes_out_of_the_export_as_written(person, note):
    ok(imported(person, *(row(kind, note) for kind in KINDS)))
    out = files(person)
    for kind, name in (("bodyweight", "bodyweight.csv"), ("measurement", "measurement_events.csv"),
                       ("food_entry", "food_entries.csv"), ("lift_session", "lift_sessions.csv"),
                       ("cardio_entry", "cardio_entries.csv")):
        assert notes_of(person, kind) == [note], kind
        assert [as_read(r["notes"]) for r in table(out[name])[1]] == [note], name


@pytest.mark.parametrize("kind", KINDS)
def test_a_note_past_2000_characters_refuses_its_row_with_the_reason_and_is_never_cut(person, kind):
    out = ok(imported(person, row(kind, "x" * 2001), row(kind, "y" * 2000, on=NEXT)))
    [failed] = out["failed"]
    assert failed["row"] == 1 and "notes is 2001 characters; the most is 2000." in failed["message"], failed
    assert notes_of(person, kind) == ["y" * 2000]


def test_a_note_that_is_no_text_refuses_its_row(person):
    out = ok(preview(person, *(row(kind, 7) for kind in KINDS)))
    assert out["row_outcomes"]["failed"] == len(KINDS)


def test_ten_times_the_file_keeps_every_note_on_its_own_entry(person):
    """500 rows, 100 of each kind over 100 days, every third with no note."""
    days = [(DAY - timedelta(days=k)).isoformat() for k in range(1, 101)]
    text = {(kind, on): None if (i + j) % 3 == 0 else f"{kind} {on}" for i, kind in enumerate(KINDS)
            for j, on in enumerate(days)}
    ok(yes(person, staged(person, *(row(kind, note, on=on) for (kind, on), note in text.items()))))
    with db.new_session() as s:
        for kind, model in MODELS.items():
            got = {(kind, r.date.isoformat()): r.notes or None for r in s.scalars(
                select(model).where(model.user_id == person))}
            assert got == {k: v for k, v in text.items() if k[0] == kind}


def a_day_of(n: int, note) -> list[dict]:
    foods = [{"description": f"Food {k}", "kcal": 100, "meal": "snack", "notes": note(k)} for k in range(n)]
    return [{"kind": "food_entry", "date": ON, "entries": foods[k:k + 30]} for k in range(0, n, 30)]


def test_a_day_of_5000_foods_each_with_a_note_goes_in_and_again_writes_nothing(person):
    rows = a_day_of(5_000, lambda k: f"note {k}")
    batch = staged(person, *rows)
    import_parts.run_until_idle(limit=100)
    ok(yes(person, batch))
    import_parts.run_until_idle(limit=100)
    assert notes_of(person, "food_entry") == [f"note {k}" for k in range(5_000)]
    again = staged(person, *rows)
    import_parts.run_until_idle(limit=100)
    summary = shown(person, again)["summary"]
    assert "Would write nothing." in summary and "not added" not in summary


def test_5000_notes_of_2000_characters_are_past_8_mib_and_refused_whole(person):
    rows = a_day_of(5_000, lambda k: "x" * 2000)
    data, why = import_file.posted(json.dumps({"rows": rows, "units": {}, "source": None, "left_out": [],
                                               "mappings": []}))
    assert data is None and "8 MiB" in why and "Nothing was" in why, why
    assert everything(person) == dict.fromkeys(KINDS, 0)


# ---------------------------------------------------------------- the same kinds everywhere, and nowhere else

def test_the_service_the_import_and_the_page_agree_on_the_kinds_that_take_a_note(person):
    script = (Path(import_file.__file__).parents[1] / "static" / "import.js").read_text(encoding="utf-8")
    fields = script.split("  var FIELDS = {", 1)[1].split("\n  };", 1)[0]
    page = {kind: "keep_note" in rest for kind, rest in re.findall(r"^    (body|lift|food|cardio): (.*)$", fields, re.M)}
    of = {"bodyweight": "body", "measurement": "body", "lift_session": "lift", "food_entry": "food",
          "cardio_entry": "cardio"}
    assert set(of) == set(imports.ORDER)
    for kind in imports.ORDER:
        out = ok(preview(person, row(kind, NOTE)))
        assert (common.takes_notes(kind), out["row_outcomes"]["written"] == 1, page[of[kind]]) == (True,) * 3, kind
    # a food's note is its entry's own: one on the row names no food, and is refused
    refused = ok(preview(person, food(ON) | {"notes": NOTE}))["failed"][0]["message"]
    assert "'notes'" in refused, refused


NEW = ("bodyweight", "measurement", "food_entry")  # the kinds whose import row took no note before


def refuses_the_new_ones(out) -> None:
    out = ok(out)
    assert [f["kind"] for f in out["failed"]] == list(NEW) and out["row_outcomes"]["written"] == 2, out
    assert all("notes" in f["message"] and "takes" in f["fix"] and "notes" not in f["fix"] for f in out["failed"]), out


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_a_surface_not_folded_refuses_a_note_where_it_did_before(mixed):
    _, _, uid = mixed
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    rows = [row(kind, NOTE) for kind in (*NEW, "lift_session", "cardio_entry")]
    refuses_the_new_ones(services.import_entries(uid, asked(*rows), "claude"))


def test_a_call_that_is_not_bound_refuses_a_note_where_it_did_before(person):
    rows = [row(kind, NOTE) for kind in (*NEW, "lift_session", "cardio_entry")]
    refuses_the_new_ones(services.import_entries(person, asked(*rows), "web"))
