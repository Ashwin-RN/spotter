"""Stage 9 review probes, the server side: each test answers one finding of the two outside reviews of the server side
(imports, undo, own exercises, export). SA1 to SA20 are Astra's numbered findings, in its file's order (its summary
list at the top repeats them); SN1 to SN12 are Neon's. A finding both made is one test with both ids. A probe passes
when Spotter does what the reviewer says it should, and fails when the fault is real. A probe whose right answer is
the owner's product choice records what happens (lines starting RECORD, shown with -rP) and asserts only what is not
in question. The races that need PostgreSQL are shown here by the order in which each path takes its locks, recorded
through a seam: the true concurrency is the PostgreSQL rig's. Synthetic data only; no network; in-process clients
only; the clock is frozen at the neighbours' NOW."""

import csv
import io
import json
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from alembic import command
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.sql.dml import Delete, Update
from sqlalchemy.sql.selectable import Select

from app import calllog, db, fitness_store, import_store, measure_store, services
from app.models import Exercise
from app.services import account, common, export, import_file, import_undo, imports
from app.services import exercises_own as own_ex
from tests.conftest import alembic_config
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_agent_surface import mixed  # noqa: F401 - a fixture
from tests.test_rebirth_import_batch import batches, food, imported, items, preview, weigh, write
from tests.test_rebirth_import_page import PAGE, UNITS, post, sent, shown, staged, yes
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, session_of, web_client  # noqa: F401 - fixtures

OWN_PAGE = "/settings/exercises"
ZORBO = "Zorbo Press"


# ---------------------------------------------------------------- helpers

def send(*rows, units=None, source=None, **extra) -> dict:
    data, why = import_file.posted(json.dumps({"rows": list(rows), "units": UNITS if units is None else units,
                                               "source": source, "left_out": [], "mappings": [], **extra}))
    assert why is None, why
    return data


def stage(uid, data) -> int:
    return ok(import_file.stage(uid, data))["batch"]


def lift(on, name=ZORBO, kg=60):
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": name, "weight": kg, "reps": 5}]}


def own_entry(name=ZORBO, linked_to=None):
    return {"name": name, "kind": "lift", "records": "reps", "linked_to": linked_to}


def own_names(uid) -> list:
    return sorted(e["name"] for e in own_ex.listing(uid)["exercises"])


def own_of(uid, name) -> dict | None:
    return next((e for e in own_ex.listing(uid)["exercises"] if e["name"] == name), None)


def names(uid) -> dict:
    return {n["words"]: n["exercise"] for n in own_ex.listing(uid)["names"]}


def groups(view) -> dict:
    return {g["key"]: g["rows"] for g in view["groups"]}


def kcal_on(uid, on):
    Food = fitness_store.foods()[1]
    with db.new_session() as s:
        return sorted(s.scalars(select(Food.kcal).where(Food.user_id == uid, Food.deleted_at.is_(None),
                                                        Food.date == date.fromisoformat(on))).all())


def foods(uid):
    Food = fitness_store.foods()[1]
    with db.new_session() as s:
        return {f.id: (f.description, f.kcal, f.source, f.estimated, f.deleted_at is None)
                for f in s.scalars(select(Food).where(Food.user_id == uid))}


def waists(uid, on="2026-12-14"):
    E = measure_store.Event
    with db.new_session() as s:
        return [(e.id, float(e.value)) for e in s.scalars(select(E).where(
            E.user_id == uid, E.kind == "waist", E.deleted_at.is_(None), E.date == date.fromisoformat(on))
            .order_by(E.id))]


def written(uid, batch, kind=None):
    with db.new_session() as s:
        return [i.entry_id for i in s.scalars(select(import_store.Item).where(
            import_store.Item.user_id == uid, import_store.Item.batch_id == batch,
            import_store.Item.outcome == "written").order_by(import_store.Item.id)) if kind in (None, i.kind)]


def undo(uid, batch):
    return import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"], "web")


def take_the_files(uid, batch, on, kind):
    ok(import_file.choose(uid, batch, shown(uid, batch)["version"], "day", on, kind, "file"))


def sweep_at(clock, when, monkeypatch):
    clock[0] = when
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()


def table(text_: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text_.lstrip("\ufeff"))))


WATCHED = ("user", "import_batch", "weight_proposal", "import_stage")


@contextmanager
def lock_trail():
    """Each statement that locks or changes one of WATCHED, in the order sent: ("lock", table) for a SELECT ... FOR
    UPDATE and for the account lock (on SQLite an UPDATE of the user row that changes nothing), ("delete", table) and
    ("update", table). What PostgreSQL locks row by row, in that order."""
    trail = []

    def seen(conn, element, multiparams, params, execution_options):
        if isinstance(element, Select) and element._for_update_arg is not None:
            trail.extend(("lock", t.name) for t in element.get_final_froms() if getattr(t, "name", None) in WATCHED)
        elif isinstance(element, (Delete, Update)) and getattr(element.table, "name", None) in WATCHED:
            name = element.table.name
            trail.append(("lock" if name == "user" else "delete" if isinstance(element, Delete) else "update", name))
    engine = db.get_engine()
    event.listen(engine, "before_execute", seen)
    try:
        yield trail
    finally:
        event.remove(engine, "before_execute", seen)


def first(trail, name):
    return next((k for k, (_, t) in enumerate(trail) if t == name), None)


# ---------------------------------------------------------------- held days and the person's choice

def test_sa2_sn1_taking_the_files_day_never_deletes_any_entry_of_a_withheld_changed_food_row(person):
    """SA2, SN1: a sourced food row wrote two entries (breakfast 300, lunch 500). The file holds that row again with
    lunch at 550 (changed: shown, never written) and a new dinner the same day. Taking the file's day must delete
    neither of the row's entries: its new version is never written."""
    imported(person, {"kind": "food_entry", "date": "2026-12-14", "source": {"id": "d1"}, "entries": [
        {"description": "Oats", "kcal": 300, "meal": "breakfast"},
        {"description": "Rice", "kcal": 500, "meal": "lunch"}]}, source="mfp")
    mine = [entry for kind, entry, *_ in items(person) if kind == "food_entry"]
    assert len(mine) == 2
    batch = staged(person, {"kind": "food_entry", "date": "2026-12-14", "source": {"id": "d1"}, "entries": [
        {"description": "Oats", "kcal": 300, "meal": "breakfast"},
        {"description": "Rice", "kcal": 550, "meal": "lunch"}]},
        {"kind": "food_entry", "date": "2026-12-14", "entries": [{"description": "Soup", "kcal": 600, "meal": "dinner"}]},
        source="mfp")
    view = shown(person, batch)
    assert groups(view)["changed"] == 1 and groups(view)["held"] == 1, view["groups"]
    take_the_files(person, batch, "2026-12-14", "food_entry")
    ok(yes(person, batch))
    now = foods(person)
    lost = [now[e][:2] for e in mine if not now[e][4]]
    assert lost == [], (f"'take the file's' deleted {lost} of the changed row, whose new version was withheld; the "
                        f"day now holds {kcal_on(person, '2026-12-14')} kcal entries")


def test_sn2_the_files_measurement_taken_over_spotters_can_still_be_edited(person):
    """SN2: Spotter holds waist 82 on a day; the person takes the file's 90 and says yes. The 90 they now see can be
    edited. (Whether the 82 stays live beside it is the owner's ruling on A5; recorded.)"""
    ok(services.log_measurement(person, {"kind": "waist", "value": 82, "date": "2026-12-14"}, "claude"))
    batch = staged(person, {"kind": "measurement", "date": "2026-12-14", "measurement_kind": "waist", "value": 90})
    take_the_files(person, batch, "2026-12-14", "measurement")
    ok(yes(person, batch))
    print(f"RECORD SN2: live waist events of the day after the yes: {waists(person)}")
    new = written(person, batch, "measurement")[0]
    out = services.edit_entry(person, "measurement", new, {"value": 91}, "web")
    assert "error" not in out, f"editing the imported 90 (id {new}) answered {out.get('error')}: {out.get('message')}"


def test_sn2_two_measurement_kinds_held_on_one_day_each_have_their_own_choice(person):
    """SN2 (second part): Spotter holds waist and hips on one day, and so does the file. The review lists them as two
    held days, each with its own choice, as it lists two cardio activities of a day (A3, N14)."""
    for kind, value in (("waist", 82), ("hips", 95)):
        ok(services.log_measurement(person, {"kind": kind, "value": value, "date": "2026-12-14"}, "claude"))
    batch = staged(person, {"kind": "measurement", "date": "2026-12-14", "measurement_kind": "waist", "value": 90},
                   {"kind": "measurement", "date": "2026-12-14", "measurement_kind": "hips", "value": 100})
    days = [d for d in shown(person, batch, review=True)["review"]["days"]
            if d["date"] == "2026-12-14" and d["kind"] == "measurement"]
    assert len(days) == 2, (f"the review lists {len(days)} held measurement day(s) for waist and hips: "
                            f"{[(d['part'], d['file']) for d in days]}")


def test_sa4_a_preview_drawn_before_an_edit_of_spotters_measurement_writes_nothing(person):
    """SA4: the person takes the file's waist 90 over Spotter's 82, then edits the 82 to 84 in another tab, then says
    yes on the page drawn before the edit. The yes writes nothing: the day it was decided on changed."""
    held = ok(services.log_measurement(person, {"kind": "waist", "value": 82, "date": "2026-12-14"}, "claude"))["id"]
    batch = staged(person, {"kind": "measurement", "date": "2026-12-14", "measurement_kind": "waist", "value": 90})
    take_the_files(person, batch, "2026-12-14", "measurement")
    version = shown(person, batch)["version"]
    ok(services.edit_entry(person, "measurement", held, {"value": 84}, "web"))
    out = import_file.confirm(person, batch, version)
    assert out.get("published") is not True, (
        f"the yes from before the edit published (answer {out}); the day's live waists now {waists(person)}")


# ---------------------------------------------------------------- undo

def test_sa3_undoing_an_earlier_replacement_never_brings_back_what_a_later_import_replaced(person):
    """SA3: Spotter's 400 kcal lunch is replaced by import A's 900; import B replaces A's 900 by 850. Undoing A while
    B stands leaves the day at 850, never 400 and 850."""
    imported(person, food("2026-12-14", 400))
    a = staged(person, food("2026-12-14", 900))
    take_the_files(person, a, "2026-12-14", "food_entry")
    ok(yes(person, a))
    b = staged(person, food("2026-12-14", 850))
    take_the_files(person, b, "2026-12-14", "food_entry")
    ok(yes(person, b))
    assert kcal_on(person, "2026-12-14") == [850]
    ok(undo(person, a))
    day = kcal_on(person, "2026-12-14")
    assert day == [850], f"after undoing A the day holds {day} kcal entries: {sum(day)} kcal in all"


def test_sn9_undo_after_the_person_deleted_the_imported_replacement_records_what_comes_back(person):
    """SN9 (a product choice: whether undoing an import brings back the entry it replaced when the person deleted the
    import's entry and logged their own since). Records the day after the undo."""
    imported(person, food("2026-12-14", 400))
    batch = staged(person, food("2026-12-14", 900))
    take_the_files(person, batch, "2026-12-14", "food_entry")
    ok(yes(person, batch))
    ok(services.delete_entry(person, "food_entry", written(person, batch, "food_entry")[0], "web"))
    ok(services.log_food(person, {"date": "2026-12-14", "entries": [
        {"description": "Pasta", "kcal": 750, "meal": "lunch"}]}, "claude"))
    plan = ok(import_undo.preview(person, batch))
    ok(undo(person, batch))
    print(f"RECORD SN9: undo plan revert={[m['id'] for m in plan['revert']]} kept="
          f"{[(m['id'], m.get('why')) for m in plan['kept']]}; the day after the undo: "
          f"{kcal_on(person, '2026-12-14')} kcal entries")
    assert 750 in kcal_on(person, "2026-12-14")  # the person's own entry is never touched


def test_sa5_an_entry_kept_by_a_partial_undo_still_holds_its_source_id(person):
    """SA5: import a sourced weigh-in x and a run; edit the weigh-in; undo the batch (the run goes, the edited
    weigh-in stays). x sent again on a corrected date is the entry that stayed, never a second reading."""
    imported(person, weigh("2026-12-14", 80, {"id": "x"}),
             {"kind": "cardio_entry", "date": "2026-12-14", "exercise": "Outdoor Run", "minutes": 30, "distance": 5},
             source="hevy")
    first = batches(person)[-1][0]
    weighed = next(entry for kind, entry, *_ in items(person) if kind == "bodyweight")
    ok(services.edit_entry(person, "bodyweight", weighed, {"kg": 81, "revision": 1}, "claude"))
    done = ok(undo(person, first))
    assert [m["id"] for m in done["kept"]] == [weighed] and done["batch"]["status"] == "undone", done
    again = ok(preview(person, weigh("2026-12-15", 81, {"id": "x"}), source="hevy"))
    assert again["row_outcomes"]["written"] == 0, (
        f"x on its corrected date previews as {again['row_outcomes']}: a second reading of the weigh-in that stayed")


def test_sa6_a_food_row_corrected_after_its_undo_writes(person):
    """SA6: rice of 200 kcal with 5 g protein, from Lose It, is imported and undone; the same source id is sent again
    with 15 g protein. The corrected row writes (the owner's ruling: a corrected file after an undo writes)."""
    row = {"kind": "food_entry", "date": "2026-12-14", "source": {"id": "r1"},
           "entries": [{"description": "Rice", "kcal": 200, "meal": "lunch", "protein_g": 5}]}
    imported(person, row, source="loseit")
    ok(undo(person, batches(person)[-1][0]))
    fixed = {**row, "entries": [{**row["entries"][0], "protein_g": 15}]}
    again = ok(preview(person, fixed, source="loseit"))
    assert again["row_outcomes"]["written"] == 1, (
        f"the corrected row previews as {again['row_outcomes']}; the day holds {kcal_on(person, '2026-12-14')}")


# ---------------------------------------------------------------- what a row may claim

def test_sa12_a_row_of_another_app_never_takes_a_spotter_exports_provenance(person):
    """SA12: a send from a Spotter export (source spotter) holds a row whose own source is Lose It, its lunch marked
    claude_estimate, and a Strava cardio row carrying an estimate. Neither keeps what only a Spotter row may: the food
    is refused or stored as the file's number, and the run's estimate is refused or made from body weight now."""
    ok(services.log_bodyweight(person, {"kg": 75, "date": "2026-12-12", "mode": "reading"}, "web"))
    eaten = {"kind": "food_entry", "date": "2026-12-14", "source": {"namespace": "loseit", "id": "x"},
             "entries": [{"description": "Rice", "kcal": 200, "meal": "lunch", "source": "claude_estimate"}]}
    ran = {"kind": "cardio_entry", "date": "2026-12-11", "exercise": "Treadmill Walk", "minutes": 32.5,
           "distance": 5.2, "source": {"namespace": "strava", "id": "y"}, "estimated_kcal": "176",
           "estimate_weight_kg": "81.3"}
    batch = stage(person, send(eaten, ran, source="spotter"))
    view = shown(person, batch)
    faults = []
    if view["writes"]:
        ok(yes(person, batch))
        rice = [f for f in foods(person).values() if f[0] == "Rice"]
        if rice and rice[0][2] == "claude_estimate":
            faults.append(f"the Lose It row's food is stored as {rice[0][2]} (estimated {rice[0][3]})")
        Cardio = fitness_store.cardio_model()
        with db.new_session() as s:
            kept = [(c.estimated_kcal, c.estimate_weight_kg) for c in s.scalars(select(Cardio).where(
                Cardio.user_id == person))]
        if kept and kept[0][1] == 81.3:
            faults.append(f"the Strava row kept the file's estimate {kept[0]}")
    assert not faults, f"{'; '.join(faults)} (the preview said {groups(view)})"


def test_sa13_a_spotter_exports_own_cardio_estimate_over_5000_kcal_comes_back(person, make_user):
    """SA13: at 80 kg a 400-minute Outdoor Run is 5,208 kcal by Spotter's own sum (9.3 MET). That run, exported and
    read back into a fresh account, keeps its run and its estimate."""
    ok(services.log_bodyweight(person, {"kg": 80, "date": "2026-12-12", "mode": "reading"}, "web"))
    ok(services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 400, "date": "2026-12-12"}, "claude"))
    Cardio = fitness_store.cardio_model()
    with db.new_session() as s:
        kcal, kg = s.execute(select(Cardio.estimated_kcal, Cardio.estimate_weight_kg).where(
            Cardio.user_id == person)).one()
    assert (kcal, kg) == (5208, 80)  # what Spotter itself stores, and its export carries
    other = make_user(time_zone="UTC").id
    ok(services.log_bodyweight(other, {"kg": 75, "date": "2026-12-12", "mode": "reading"}, "web"))
    batch = stage(other, send({"kind": "cardio_entry", "date": "2026-12-12", "exercise": "Outdoor Run", "minutes": 400,
                               "estimated_kcal": str(kcal), "estimate_weight_kg": str(kg)}, source="spotter"))
    view = shown(other, batch)
    refused = [e for g in view["groups"] if g["key"] == "invalid" for e in g["examples"]]
    assert groups(view)["ready"] == 1 and view["writes"] == 1, f"the run previews as {groups(view)}: {refused}"


def test_sa14_a_send_that_would_pass_the_import_limit_on_a_fresh_account_is_refused_in_words(person, monkeypatch):
    """SA14: on a fresh account, 333 food rows of 30 entries and one of 10 (10,000 food entries, the send's most),
    plus one weigh-in: 10,001 entries, past the 10,000 a day. The yes never raises: it refuses, and says to split the
    file, since waiting never makes it fit."""
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 10_000)  # the limit by its name on this surface
    day = date(2026, 12, 16)
    rows = [{"kind": "food_entry", "date": (day - timedelta(days=k)).isoformat(),
             "entries": [{"description": "a", "meal": "snack", "kcal": 1}] * (30 if k < 333 else 10)}
            for k in range(334)] + [weigh("2026-12-16", 80)]
    batch = stage(person, send(*rows))
    version = shown(person, batch)["version"]
    try:
        out = import_file.confirm(person, batch, version)
    except IndexError as e:
        raise AssertionError(f"the yes raised IndexError: {e}") from None
    assert "error" in out, f"10,001 entries were taken: {out}"
    assert "wait" not in out["message"].casefold(), f"the refusal says to wait: {out['message']}"


def test_sa15_sn5_a_paste_of_only_a_byte_order_mark_is_refused_in_words(site):
    """SA15, SN5: a paste holding only U+FEFF is refused as an empty paste, never a server error."""
    try:
        data, why = import_file.pasted("\ufeff", {})
    except IndexError as e:
        raise AssertionError(f"pasted('\\ufeff') raised IndexError: {e}") from None
    assert data is None and why
    client, _, _, _ = site
    try:
        r = post(client, action="paste", pasted="\ufeff")
    except IndexError as e:
        raise AssertionError(f"POST action=paste with a lone BOM raised IndexError: {e}") from None
    assert r.status_code == 400, r.status_code


# ---------------------------------------------------------------- the person's own exercises

def test_sa7_two_cancelled_previews_leave_no_name_neither_kept(person):
    """SA7: no name Benchy at first. Preview A keeps it for Bench Press, preview B (other rows) for Back Squat. Both
    are cancelled, A first: Benchy is no name of the person's."""
    a = stage(person, send(weigh("2026-12-14", 80), aliases=[{"words": "Benchy", "exercise": "Bench Press"}]))
    b = stage(person, send(weigh("2026-12-15", 80), aliases=[{"words": "Benchy", "exercise": "Back Squat"}]))
    assert names(person) == {"Benchy": "Back Squat"}
    ok(import_file.cancel(person, a))
    ok(import_file.cancel(person, b))
    assert names(person) == {}, f"after both cancels the person's names are {names(person)}"


def test_sa8_cancel_puts_back_the_link_of_a_hidden_lift_the_preview_brought_back(person):
    """SA8: an own lift linked to Bench Press, logged and hidden. A preview brings it back linked to Back Squat; the
    person cancels. It is hidden again and still linked to Bench Press."""
    made = ok(own_ex.create(person, ZORBO, "reps", "Bench Press", "web"))["exercise"]
    ok(services.log_lifts(person, {"date": "2026-12-10", "sets": [
        {"exercise": ZORBO, "exact": True, "weight_kg": 60, "reps": 5}]}, "web"))
    ok(own_ex.hide(person, made["id"], "web"))
    with db.new_session() as s:
        category = s.get(Exercise, made["id"]).category
    batch = stage(person, send(lift("2026-12-14"), own=[own_entry(linked_to="Back Squat")]))
    assert own_of(person, ZORBO)["linked_to"] == "Back Squat"
    ok(import_file.cancel(person, batch))
    after = own_of(person, ZORBO)
    with db.new_session() as s:
        category_after = s.get(Exercise, made["id"]).category
    assert (after["hidden"], after["linked_to"], category_after) == (True, "Bench Press", category), (
        f"after cancel: hidden {after['hidden']}, linked to {after['linked_to']}, category {category_after} "
        f"(before the preview: hidden, Bench Press, {category})")


def test_sa9_a_write_never_makes_an_exercise_its_preview_did_not_offer(person):
    """SA9: a preview of a valid weigh-in and a future-dated session of an unknown lift. The write sends the same rows
    and token with own naming that lift: the lift is not made (the preview never said it would be)."""
    rows = (weigh("2026-12-14", 80), lift("2026-12-18"))
    shown_ = ok(preview(person, *rows))
    assert shown_["failed"][0]["error"] == "date_in_future"
    out = write(person, shown_["token"], *rows, own=[ZORBO])
    assert ZORBO not in own_names(person), f"the write made {ZORBO} (answer {out.get('error') or 'published'})"


@pytest.mark.parametrize("end", ["cancel", "expiry"])
def test_sa10_a_chat_previews_new_exercise_goes_when_the_preview_is_cancelled_or_ends(person, switched, monkeypatch,
                                                                                     end):
    """SA10: an assistant's import preview keeps an unknown lift as the person's own. Cancelled, or left to end and
    swept, the exercise it made goes, as on the page (the owner's ruling: cancel means cancel)."""
    _, clock = switched
    shown_ = ok(preview(person, lift("2026-12-14"), own=[ZORBO]))
    assert own_names(person) == [ZORBO]
    if end == "cancel":
        ok(imports.cancel(person, shown_["token"], "claude"))
    else:
        sweep_at(clock, NOW + timedelta(minutes=6), monkeypatch)
    assert own_names(person) == [], f"after the {end} the person's own exercises are {own_names(person)}"


@pytest.mark.parametrize("how", ["a second unknown lift", "a future date"])
def test_sa11_sn3_a_refused_log_call_makes_no_own_exercise(site, how):
    """SA11, SN3: a log of lifts keeps Zorbo A as the person's own (details.own) and is refused for another reason:
    nothing of the call stays, Zorbo A included."""
    client, token, uid, _ = site
    parts = [{"movement": "Zorbo A", "weight_kg": 60, "reps": 5}]
    extra = {}
    if how == "a second unknown lift":
        parts.append({"movement": "Zorbo B", "weight_kg": 60, "reps": 5})
    else:
        extra["date"] = "2026-12-18"
    out = call(client, token, "log", kind="lifts", parts=parts, details={"own": "Zorbo A"}, **extra)
    assert "error" in out, out
    assert own_names(uid) == [], f"the refused log ({out['error']}) left {own_names(uid)} made"


@pytest.mark.parametrize("variant", ["zorbo press", "Zorbo  Press"])
def test_sn11_an_own_exercise_another_previews_rows_name_in_other_case_stays(person, variant):
    """SN11: preview 1 makes Zorbo Press; preview 2's rows name it as written in another case or spacing, and read it
    as that lift. Cancelling preview 1 leaves Zorbo Press for preview 2."""
    first_ = stage(person, send(lift("2026-12-14"), own=[own_entry()]))
    second = stage(person, send(lift("2026-12-15", name=variant, kg=70)))
    assert groups(shown(person, second))["ready"] == 1  # preview 2 reads the name as the own lift
    ok(import_file.cancel(person, first_))
    assert own_names(person) == [ZORBO], (
        f"cancelling preview 1 took {ZORBO} away from preview 2, whose rows name it as {variant!r}; preview 2 now "
        f"reads {groups(shown(person, second))}")


# ---------------------------------------------------------------- the export

def test_sa19_sn7_exercise_revisions_export_no_internal_field(person):
    """SA19, SN7: an own exercise renamed, and a name of the person's kept then taken off: fitness_revisions.csv
    carries no scope (the account's id), no stored key and no words key."""
    made = ok(own_ex.create(person, ZORBO, "reps", None, "web"))["exercise"]
    ok(own_ex.rename(person, made["id"], "Zorbo Press Two", "web"))
    ok(own_ex.alias(person, "Benchy", "Bench Press", "web"))
    ok(own_ex.alias(person, "Benchy", None, "web"))
    rows = table(ok(export.export_data(person))["files"]["fitness_revisions.csv"])
    found = [(r["kind"], sorted({"scope", "key", "words_key"} & set(json.loads(r["before"]))))
             for r in rows if r["kind"] in (own_ex.REVISION_KIND, own_ex.ALIAS_KIND)]
    assert found, rows
    print(f"RECORD SA19: revision fields exported: {[(r['kind'], sorted(json.loads(r['before']))) for r in rows]}")
    assert all(not leaked for _, leaked in found), f"internal fields exported: {found} (the account's id is {person})"


# ---------------------------------------------------------------- the page's posts and the write limit

def test_sa18_sn6_import_page_writes_count_toward_the_write_limit(site, monkeypatch):
    """SA18, SN6: with the write limit at 2, four distinct sends on the import page in a row are not all staged."""
    client, _, uid, _ = site
    monkeypatch.setattr(common, "WRITE_LIMIT", 2)
    answers = [post(client, action="stage", rows=sent(weigh(f"2026-12-1{n}", 80))).status_code for n in range(4)]
    assert len(batches(uid)) < 4, f"all four sends were staged past a limit of 2: answers {answers}"


def test_sn6_at_the_write_limit_the_import_page_answers_429_and_changes_nothing(site, monkeypatch):
    """SN6: two writes on the exercises page reach a limit of 2. A send and a cancel on the import page then answer
    too many changes (429), and the staged batch stays staged."""
    client, _, uid, _ = site
    batch = int(post(client, action="stage", rows=sent(weigh("2026-12-10", 80))).headers["location"].split("batch=")[1])
    monkeypatch.setattr(common, "WRITE_LIMIT", 2)
    for n in ("One", "Two"):
        client.post(OWN_PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "make",
                                    "name": f"Zorbo Lift {n}", "kind": "lift", "records": "reps"})
    staged_ = post(client, action="stage", rows=sent(weigh("2026-12-11", 80))).status_code
    cancelled = post(client, action="cancel", batch=str(batch)).status_code
    assert (staged_, cancelled, dict(batches(uid))[batch]) == (429, 429, "staged"), (
        f"at the limit a send answered {staged_} and a cancel {cancelled}; the batch is {dict(batches(uid))[batch]}")


def test_sn6_the_yes_on_the_import_page_rechecks_consent_under_the_account_lock(person, monkeypatch):
    """SN6 (its D6 part): the page's yes runs as a web call (context_import._as_web sets the call), so the account
    lock re-checks what the door checked."""
    seen = []
    real = common._recheck
    monkeypatch.setattr(common, "_recheck", lambda s, uid, needs: (seen.append(uid), real(s, uid, needs))[1])
    batch = staged(person, weigh("2026-12-14", 80))
    ok(yes(person, batch))
    assert person in seen, "the yes took the account lock with no re-check"


# ---------------------------------------------------------------- the old and the mixed surface (against d4013f0)

PUSH_UP = {"kind": "lift_session", "date": "2026-12-01", "sets": [{"exercise": "Push-Up", "weight": 0, "reps": 12}]}


def test_sa20_with_the_rebuild_off_a_0_kg_set_is_the_heaviest_as_at_d4013f0(make_user):
    """SA20: with the rebuild off, a preview of a 0 kg Push-Up set answers heaviest_set_kg 0, as d4013f0 did
    (git show d4013f0:app/services/imports.py, _ranges: every set's weight)."""
    uid = make_user(time_zone="UTC").id
    out = services.import_entries(uid, {"rows": [PUSH_UP], "weight_unit": "kg"}, "claude")
    assert out["ranges"]["heaviest_set_kg"] == 0, f"heaviest_set_kg is {out['ranges']['heaviest_set_kg']!r}"


@pytest.mark.parametrize("mixed", ["five, no notes"], indirect=True)
def test_sa20_on_a_mixed_surface_a_0_kg_set_is_the_heaviest_as_at_d4013f0(mixed):
    """SA20: some stores switched: the same, as d4013f0."""
    client, token, uid = mixed
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    out = call(client, token, "import_entries", rows=[PUSH_UP], weight_unit="kg")
    assert out["ranges"]["heaviest_set_kg"] == 0, f"heaviest_set_kg is {out['ranges']['heaviest_set_kg']!r}"


@pytest.mark.parametrize("mixed", ["five, no notes"], indirect=True)
def test_sn10_on_a_mixed_surface_the_exercises_page_is_not_found_signed_out_too(mixed):
    """SN10: at d4013f0 /settings/exercises was no route, so 404 to everyone. With some stores switched it is still
    404, signed in or out, never a redirect to sign in."""
    client, _, _ = mixed
    signed_in = client.get(OWN_PAGE).status_code
    client.cookies.clear()
    signed_out = client.get(OWN_PAGE).status_code
    assert (signed_in, signed_out) == (404, 404), f"signed in: {signed_in}; signed out: {signed_out}"


# ---------------------------------------------------------------- migration 0030

def test_sa16_sn12_downgrading_0030_refuses_while_a_choice_is_saved(tmp_path):
    """SA16, SN12 (a): a staged batch with a held day's choice and no saved mapping. Downgrading to 0029 refuses, and
    the choice stays."""
    url = "sqlite:///" + (tmp_path / "choice.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0032")
    engine = create_engine(url)
    try:
        with engine.begin() as c:
            c.execute(text("INSERT INTO user (id, provider, subject, created_at, updated_at, last_seen_at) VALUES "
                           "(1, 'p', 's', '2026-12-17 12:00:00', '2026-12-17 12:00:00', '2026-12-17 12:00:00')"))
            c.execute(text("INSERT INTO import_batch (id, user_id, source_digest, status, ready, duplicate, changed, "
                           "ambiguous, excluded, invalid, created_at, expires_at) VALUES (1, 1, 'd', 'staged', 0, 0, 0, "
                           "1, 0, 0, '2026-12-17 12:00:00', '2026-12-17 12:30:00')"))
            c.execute(text("INSERT INTO import_choice (user_id, batch_id, kind, part, from_date, to_date, choice, "
                           "created_at) VALUES (1, 1, 'bodyweight', NULL, '2026-12-14', '2026-12-14', 'file', "
                           "'2026-12-17 12:00:00')"))
        refused = None
        try:
            command.downgrade(cfg, "0029")
        except RuntimeError as e:
            refused = str(e)
        with engine.connect() as c:
            kept = "import_choice" in inspect(c).get_table_names()
        assert refused is not None and kept, f"the downgrade went through and import_choice is {'kept' if kept else 'dropped'}"
    finally:
        engine.dispose()


def test_sn12_the_batch_expiry_index_records_its_columns_and_whether_it_is_partial(tmp_path):
    """SN12 (b) (a product choice: an index past a size Spotter has not reached). Records ix_import_batch_expiry's
    columns and filter; the sweep's delete reads it (pinned in test_rebirth_import_batch)."""
    url = "sqlite:///" + (tmp_path / "index.db").as_posix()
    command.upgrade(alembic_config(url), "0032")
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            found = {i["name"]: i for i in inspect(c).get_indexes("import_batch")}["ix_import_batch_expiry"]
            sql = c.execute(text("SELECT sql FROM sqlite_master WHERE name = 'ix_import_batch_expiry'")).scalar()
    finally:
        engine.dispose()
    print(f"RECORD SN12b: ix_import_batch_expiry on {found['column_names']}; partial: {' WHERE ' in sql.upper()}")
    assert found["column_names"]


# ---------------------------------------------------------------- PostgreSQL's locks, shown by their order

def test_sa1_sn8_a_staging_and_an_erasure_of_one_account_are_serialised(person, monkeypatch):
    """SA1, SN8 (the race needs PostgreSQL; this is its lock order): a send that keeps no name is staged under its own
    hold (import_stage:{id}), never the account lock, and the purge takes the account lock, never that hold. On
    PostgreSQL the two are separate locks, so a purge can commit between the stage's consent check and its inserts.
    Either the stage takes the account lock after its hold, or the purge takes the stage's hold."""
    trail = []
    real_hold = import_store.hold
    monkeypatch.setattr(import_store, "hold",
                        lambda s, uid, *names_: (trail.append(("hold", names_)), real_hold(s, uid, *names_))[1])
    for module in (common, import_file, account, own_ex):
        real = module.lock_user
        monkeypatch.setattr(module, "lock_user", lambda s, uid, _real=real: (trail.append(("lock", uid)),
                                                                             _real(s, uid))[1])
    stage(person, send(weigh("2026-12-14", 80)))
    staging = list(trail)
    trail.clear()
    ok(account.purge(person))
    purging = list(trail)
    hold = ("hold", (f"import_stage:{person}",))
    stage_locks = hold in staging and ("lock", person) in staging[staging.index(hold):]
    purge_holds = hold in purging
    assert stage_locks or purge_holds, f"the stage took {staging}; the purge took {purging}"


def test_sa17_sn4_the_sweep_takes_a_batch_and_its_proposal_in_the_order_cancel_does(person, switched, monkeypatch):
    """SA17, SN4 (2) (the deadlock needs PostgreSQL; this is its lock order): cancel locks the batch, then deletes its
    proposal and staged rows. The sweep deletes proposals and staged rows, then batches. Two paths that take the same
    rows in opposite orders can each wait on the other."""
    _, clock = switched
    now_batch = staged(person, weigh("2026-12-14", 80))
    with lock_trail() as cancelling:
        ok(import_file.cancel(person, now_batch))
    staged(person, weigh("2026-12-15", 80))
    clock[0] = NOW + timedelta(minutes=31)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    with lock_trail() as sweeping:
        calllog.sweep()
    order = {}
    for path, trail in (("cancel", cancelling), ("sweep", sweeping)):
        b, p, st = (first(trail, t) for t in ("import_batch", "weight_proposal", "import_stage"))
        order[path] = (b is not None and p is not None and b < p, b is not None and st is not None and b < st)
    assert order["cancel"] == order["sweep"], (
        f"batch before proposal, batch before staged rows: cancel {order['cancel']}, sweep {order['sweep']}; "
        f"cancel took {cancelling}; the sweep took {sweeping}")


def test_sn4_a_choice_takes_the_account_lock_before_the_batch_as_the_yes_does(person):
    """SN4 (1) (the deadlock needs PostgreSQL; this is its lock order): the yes locks the account, then the batch. A
    choice locks the batch, then inserts its choice, whose foreign key takes a share lock on the account row: the
    opposite order. A choice takes the account lock first too."""
    batch = staged(person, weigh("2026-12-14", 80))
    version = shown(person, batch)["version"]
    with lock_trail() as choosing:
        ok(import_file.choose(person, batch, version, "all", None, None, "spotter"))
    version = shown(person, batch)["version"]
    with lock_trail() as confirming:
        ok(import_file.confirm(person, batch, version))
    order = {}
    for path, trail in (("choose", choosing), ("confirm", confirming)):
        u, b = first(trail, "user"), first(trail, "import_batch")
        order[path] = u is not None and b is not None and u < b
    assert order == {"choose": True, "confirm": True}, (
        f"account lock before the batch: {order}; the choice took {choosing}; the yes took {confirming}")
