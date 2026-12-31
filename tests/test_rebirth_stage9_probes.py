"""Stage 9 probes, the server side: each test answers one of the two outside reviewers' questions (Astra's A1 to A24,
Neon's N1 to N22; the ids are in each docstring). A probe passes when Spotter does what a person would rightly expect,
and fails when the suspected fault is real. A probe whose right answer is the owner's product choice records what
happens (lines starting RECORD, shown with -rP) and asserts only what is not in question. Synthetic data only; no
network; in-process clients only; the clock is frozen at the neighbours' NOW. The page side is
tests/browser/test_stage9_probes.py."""

import asyncio
import dataclasses
import json
import re

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db, exercises, fitness_store, import_store, measure_store, services
from app import weight_store as store
from app.models import Exercise
from app.services import common, exercises_own as own_ex, import_file, import_undo
from tests.test_rebirth_import_batch import batches, food, imported, items, run, waist, weigh
from tests.test_rebirth_import_page import PAGE, UNITS, batch_of, post, sent, shown, staged, yes
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, session_of, web_client  # noqa: F401 - fixtures

SLED = "Zorbo Sled Drive"  # a name Spotter's list does not take
OWN_PAGE = "/settings/exercises"


def swim(on, minutes=20):
    return {"kind": "cardio_entry", "date": on, "exercise": "Swimming", "minutes": minutes, "distance": 1}


def batch_items(uid, batch):
    with db.new_session() as s:
        return [(i.kind, i.entry_id, i.outcome) for i in s.scalars(select(import_store.Item).where(
            import_store.Item.user_id == uid, import_store.Item.batch_id == batch).order_by(import_store.Item.id))]


def undo(uid, batch):
    return import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"], "web")


def kcal_on(uid, on):
    Food = fitness_store.FoodLog
    with db.new_session() as s:
        return sorted(s.scalars(select(Food.kcal).where(Food.user_id == uid, Food.deleted_at.is_(None),
                                                        Food.date == on)).all())


def cardio_on(uid, on):
    Cardio = fitness_store.ActivityCardio
    with db.new_session() as s:
        return sorted((e.name, c.minutes) for c, e in s.execute(
            select(Cardio, Exercise).join(Exercise, Exercise.id == Cardio.exercise_id).where(
                Cardio.user_id == uid, Cardio.deleted_at.is_(None))).all() if str(c.date) == on)


def own_names(uid):
    return sorted(e["name"] for e in own_ex.listing(uid)["exercises"])


def raw_send(*rows, **extra) -> dict:
    data, why = import_file.posted(json.dumps({"rows": list(rows), "units": UNITS, "source": None, "left_out": [],
                                               "mappings": [], **extra}))
    assert why is None, why
    return data


# ---------------------------------------------------------------- held days and the person's choice

def test_taking_the_files_day_never_deletes_an_entry_whose_new_version_is_withheld_as_changed(person):
    """A1: run A came from Strava before. The file holds run A again with other numbers (changed: shown, never
    written) and a new run B the same day. Taking the file's day must not delete run A: its file version is never
    written, so the person would lose the run altogether."""
    imported(person, {**run("2026-12-14", 30), "source": {"id": "run-a"}}, source="strava")
    (_, run_a, *_), = items(person)
    batch = staged(person, {**run("2026-12-14", 31), "source": {"id": "run-a"}},
                   {**run("2026-12-14", 45), "source": {"id": "run-b"}}, source="strava")
    view = shown(person, batch)
    assert {g["key"]: g["rows"] for g in view["groups"]}["changed"] == 1  # run A again, withheld
    ok(import_file.choose(person, batch, view["version"], "day", "2026-12-14", "cardio_entry", "file"))
    ok(yes(person, batch))
    with db.new_session() as s:
        kept = s.get(fitness_store.ActivityCardio, run_a)
    assert kept.deleted_at is None, (
        f"run A ({run_a}) was deleted by 'take the file's' though its new version was withheld as changed; "
        f"the day now holds {cardio_on(person, '2026-12-14')}")


def test_undo_after_editing_the_meal_that_replaced_spotters_never_leaves_both_meals_on_the_day(person):
    """A2, N15: Spotter's 400 kcal lunch is replaced by the file's 900 kcal; the person edits the imported one to 850,
    then undoes the import. The day must not hold both the restored 400 and the kept 850."""
    imported(person, food("2026-12-14", 400))
    batch = staged(person, food("2026-12-14", 900))
    ok(import_file.choose(person, batch, shown(person, batch)["version"], "day", "2026-12-14", "food_entry", "file"))
    ok(yes(person, batch))
    assert kcal_on(person, "2026-12-14") == [900]
    eaten = next(entry for kind, entry, outcome in batch_items(person, batch)
                 if kind == "food_entry" and outcome == "written")
    with db.new_session() as s:
        revision = s.get(fitness_store.FoodLog, eaten).revision
    ok(services.edit_entry(person, "food_entry", eaten, {"kcal": 850, "revision": revision}, "claude"))
    ok(undo(person, batch))
    day = kcal_on(person, "2026-12-14")
    assert day in ([400], [850]), f"after the undo the day holds {day} kcal entries: {sum(day)} kcal in all"


def test_taking_the_files_run_on_the_review_page_leaves_the_swim_of_that_day_alone(site):
    """A3, N14: Spotter holds a run and a swim on one day; the file holds another run and another swim. The review
    lists them as two groups; the person clicks Take the file's under the run only. Spotter's swim stays, and the
    file's swim is not written."""
    client, _, uid, _ = site
    imported(uid, run("2026-12-14", 30), swim("2026-12-14", 20))
    batch = staged(uid, run("2026-12-14", 45), swim("2026-12-14", 25))
    review = client.get(f"{PAGE}?batch={batch}&review=1").text
    days = review.split('<ul class="held-days">')[1].split("\n  </ul>")[0].split("<li>\n")[1:]
    run_day = next(d for d in days if "Outdoor Run" in d.split("In the file")[1])
    fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', run_day))
    fields.pop("csrf_token", None)
    r = post(client, **{**fields, "choice": "file"})
    assert r.status_code == 303, r.text[-600:]
    ok(yes(uid, batch))
    assert cardio_on(uid, "2026-12-14") == [("Outdoor Run", 45), ("Swimming", 20)], (
        f"the day holds {cardio_on(uid, '2026-12-14')} after taking the file's run only")


def test_a_yes_never_writes_more_entries_than_the_reloaded_preview_said(person):
    """A4: two weigh-ins staged; the person logs one of those days by hand and reloads the preview, which now says
    one entry. They delete the hand-logged one elsewhere and say yes on that page: the yes writes at most what the
    page said."""
    batch = staged(person, weigh("2026-12-14", 80), weigh("2026-12-15", 81))
    hand = ok(services.log_bodyweight(person, {"kg": 81.5, "date": "2026-12-15"}, "claude"))["id"]
    page = shown(person, batch)  # the reload
    said = page["writes"]
    ok(services.delete_entry(person, "bodyweight", hand, "web"))
    out = import_file.confirm(person, batch, page["version"])
    written = [i for i in batch_items(person, batch) if i[2] == "written"]
    assert len(written) <= said, (f"the reloaded page said {said} entry, the yes wrote {len(written)} "
                                  f"(confirm answered {out})")


def test_taking_the_files_waist_records_the_live_measurements_of_the_day(person):
    """A5 (a product choice: a measurement total is replaced by a newer total, not by deleting the old one). Records
    the live waist events of the day after taking the file's 90 over Spotter's 82, and after deleting the 90."""
    imported(person, waist("2026-12-14", 82))
    batch = staged(person, waist("2026-12-14", 90))
    ok(import_file.choose(person, batch, shown(person, batch)["version"], "day", "2026-12-14", "measurement", "file"))
    ok(yes(person, batch))
    E = measure_store.Event

    def events():
        with db.new_session() as s:
            return [(e.id, float(e.value)) for e in s.scalars(select(E).where(
                E.user_id == person, E.kind == "waist", E.deleted_at.is_(None)).order_by(E.id))]

    after_yes = events()
    new = next(entry for kind, entry, outcome in batch_items(person, batch) if outcome == "written")
    gone = services.delete_entry(person, "measurement", new, "web")
    print(f"RECORD A5: live waist events after the yes: {after_yes}; after deleting the imported one "
          f"({'error' not in gone}): {events()}")
    assert 90.0 in [v for _, v in after_yes]


def test_cancel_after_a_preview_that_points_an_existing_name_elsewhere_records_where_the_name_points(person):
    """A10 (a product choice: the page says names are kept when the preview is made). The person's own name Benchy is
    for Bench Press; a file's preview keeps it for Back Squat; the person cancels. Records where Benchy points."""
    ok(own_ex.alias(person, "Benchy", "Bench Press", "web"))
    out = import_file.stage(person, raw_send(weigh("2026-12-14", 80),
                                             aliases=[{"words": "Benchy", "exercise": "Back Squat"}]))
    batch = ok(out)["batch"]
    ok(import_file.cancel(person, batch))
    names = {n["words"]: n["exercise"] for n in own_ex.listing(person)["names"]}
    print(f"RECORD A10: after Cancel, Benchy points at {names.get('Benchy')} (before the preview: Bench Press)")
    assert batches(person) == [(batch, "cancelled")]


def test_the_61st_held_day_records_how_the_review_offers_it(site):
    """A22 (a product choice: the review lists 60 held days). Records whether the 61st held day has its own choice on
    the review page, and that the page says the days past 60 are there. The owner's ruling (2026-12-20): the one
    shared choice covers the days past 60, and before the choice the page says how many days have their own choice
    and how many only the shared one covers."""
    client, _, uid, _ = site
    days = [f"2026-10-{d:02d}" for d in range(1, 32)] + [f"2026-11-{d:02d}" for d in range(1, 31)]
    assert len(days) == 61
    imported(uid, *[weigh(d, 80) for d in days])
    batch = staged(uid, *[weigh(d, 80.5) for d in days])
    review = client.get(f"{PAGE}?batch={batch}&review=1").text
    forms = re.findall(r'name="on" value="([\d-]+)"', review)
    more = re.search(r"And (\d+) more days?\b", review)
    flat = " ".join(review.split())
    said = re.search(r"(\d+) days? (?:is|are) listed below, each with its own choice\. (\d+) more days? (?:is|are) not "
                     r"listed: only the choice for every day covers (?:it|them)\.", flat)
    print(f"RECORD A22: {len(forms)} held days have their own choice; the 61st ({days[-1]}) has one: "
          f"{days[-1] in forms}; the page says: {more.group(0) if more else 'nothing of the rest'}; before the "
          f"choice: {said.group(0) if said else 'nothing'}")
    assert more is not None  # the person is told the days past the list are there
    assert said is not None and (int(said.group(1)), int(said.group(2))) == (len(forms), len(days) - len(forms))
    assert flat.index(said.group(0)) < flat.index('name="scope" value="all"')  # said before the shared choice


# ---------------------------------------------------------------- the person's own exercises

def test_a_refused_own_exercise_at_the_cap_leaves_none_made_before_it(person, monkeypatch):
    """A11: one name short of the cap, a preview keeps two new names: the second is refused, and the page says
    nothing was sent. Nothing of that preview stays on the account: the first name is not made either."""
    monkeypatch.setattr(own_ex, "CAP", 2)  # the cap of 200, at 2: the same rule with 1 made and 2 asked
    ok(own_ex.create(person, SLED, "reps", None, "web"))
    sets = [{"exercise": n, "weight": 60, "reps": 5} for n in ("Zorbo Press One", "Zorbo Press Two")]
    out = import_file.stage(person, raw_send({"kind": "lift_session", "date": "2026-12-14", "sets": sets}, own=[
        {"name": "Zorbo Press One", "kind": "lift", "records": "reps", "linked_to": None},
        {"name": "Zorbo Press Two", "kind": "lift", "records": "reps", "linked_to": None}]))
    assert "error" not in out and "waiting" in import_file.view(person, out["batch"]), out  # the file is kept and waits
    assert own_names(person) == [SLED], f"while it waits the account holds {own_names(person)}"


@pytest.mark.parametrize("second", ["Zorbo Machine", "Zorbo - Machine"])
def test_two_own_names_whose_stored_keys_collide_answer_and_never_raise(person, second):
    """A12, N5: "Zorbo (Machine)" and a name that differs only in punctuation are two names to the matcher but one
    key to the store: the second is made or refused in words, never a database error."""
    ok(own_ex.create(person, "Zorbo (Machine)", "reps", None, "web"))
    try:
        out = own_ex.create(person, second, "reps", None, "web")
    except IntegrityError as e:
        raise AssertionError(f"creating {second!r} after 'Zorbo (Machine)' raised {type(e).__name__}: "
                             f"{str(e).splitlines()[0][:160]}") from None
    assert "error" in out or out["exercise"]["name"] == second, out


def test_show_again_on_a_merged_exercise_never_leaves_its_name_pointing_elsewhere(site):
    """N7: an own lift merged into Back Squat is hidden and its name is kept as the person's name for Back Squat.
    Show again on the exercises page must not bring it back shown while its name still logs to Back Squat."""
    client, _, uid, _ = site
    made = ok(own_ex.create(uid, SLED, "reps", None, "web"))["exercise"]
    ok(services.log_lifts(uid, {"date": "2026-12-15", "sets": [{"exercise": SLED, "weight_kg": 60, "reps": 5}]},
                          "web"))
    ok(own_ex.merge_into(uid, made["id"], "Back Squat", "web"))
    r = client.post(OWN_PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "show",
                                    "exercise": str(made["id"])})
    listing = own_ex.listing(uid)
    back = next(e for e in listing["exercises"] if e["id"] == made["id"])
    points = {n["words"]: n["exercise"] for n in listing["names"]}.get(SLED)
    logged = services.log_lifts(uid, {"date": "2026-12-16", "sets": [{"exercise": SLED, "weight_kg": 61, "reps": 5}]},
                                "web")
    assert back["hidden"] or points in (None, SLED), (
        f"Show again answered {r.status_code}: {SLED} is shown again while the name {SLED} still points at {points}; "
        f"a set logged as {SLED} now reads: {str(logged.get('summary'))[:80]}")


def test_merge_into_a_shared_lift_of_the_same_name_that_records_time_is_refused(person, monkeypatch):
    """N8: the person's own Zorbo records reps. Spotter later lists its own Zorbo, a hold that records time. A merge
    of the person's into it must be refused: their sets of reps would become sets of a hold."""
    made = ok(own_ex.create(person, "Zorbo", "reps", None, "web"))["exercise"]
    hold = dataclasses.replace(exercises.BY_NAME["Plank"], key="zorbo", name="Zorbo", aliases=())
    monkeypatch.setitem(exercises.BY_NAME, "Zorbo", hold)  # a later deploy's list: Zorbo is a hold
    with db.session_scope() as s:
        s.add(Exercise(key="zorbo", name="Zorbo", kind="lift", category="core", retired=False))
    out = own_ex.merge_into(person, made["id"], "Zorbo", "web")
    assert out.get("error") == "invalid_field", f"the merge of reps into a hold answered {out}"


def test_a_rejected_import_entries_call_makes_no_own_exercise(person):
    """N19: an assistant's import that keeps a name as the person's own, refused whole for its unit, leaves no own
    exercise behind."""
    out = services.import_entries(person, {"rows": [{"kind": "lift_session", "date": "2026-12-14", "sets": [
        {"exercise": "Zorbo Thing", "weight": 60, "reps": 5}]}], "dry_run": True, "own": ["Zorbo Thing"],
        "weight_unit": "stone"}, "claude")
    assert "error" in out, out
    assert own_names(person) == [], f"the refused call ({out['error']}) left {own_names(person)} made"


# ---------------------------------------------------------------- undo, then the corrected file

def test_a_sourced_row_reimported_with_corrected_numbers_after_its_undo_records_its_outcome(person):
    """N3 (a product choice, the owner's standing question 1): a Strava run imported with the wrong unit is undone,
    and the same run is sent again with the right numbers. Records how the preview decides it."""
    imported(person, {**run("2026-12-14", 30), "distance": 5, "source": {"id": "s1"}}, source="strava")
    first = batches(person)[-1][0]
    assert ok(undo(person, first))["batch"]["status"] == "undone"
    again = staged(person, {**run("2026-12-14", 30), "distance": 8.05, "source": {"id": "s1"}}, source="strava")
    view = shown(person, again)
    groups = {g["key"]: g["rows"] for g in view["groups"]}
    print(f"RECORD N3: after the undo the corrected run previews as {groups}; it would write {view['writes']}")
    assert sum(groups[k] for k in ("ready", "duplicate", "changed", "held", "invalid")) == 1


# ---------------------------------------------------------------- the page's posts

def test_a_yes_refused_because_spotter_changed_says_so_on_the_page(site):
    """N16: between the preview and the yes the person logs a weigh-in on that day elsewhere. The yes writes nothing
    and the page the person lands on says so, as a refusal, not a fresh preview with nothing said."""
    client, _, uid, _ = site
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80))))
    version = re.search(r'name="version" value="([0-9a-f]{64})"', client.get(f"{PAGE}?batch={batch}").text).group(1)
    ok(services.log_bodyweight(uid, {"kg": 81, "date": "2026-12-14"}, "claude"))
    r = post(client, action="confirm", batch=str(batch), version=version)
    landed = client.get(r.headers["location"]).text if r.status_code == 303 else r.text
    assert 'class="notice error" role="alert"' in landed, (
        f"the yes answered {r.status_code} to {r.headers.get('location')}, and that page says nothing changed")


def test_writes_on_the_own_exercises_page_count_toward_the_write_limit(site, monkeypatch):
    """N21: the write limit counts web and Claude together. With the limit at 2, four makes on the exercises page in
    a row are not all taken."""
    client, _, uid, _ = site
    monkeypatch.setattr(common, "WRITE_LIMIT", 2)
    answers = [client.post(OWN_PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "make",
                                           "name": f"Zorbo Lift {n}", "kind": "lift", "records": "reps"}).status_code
               for n in ("One", "Two", "Three", "Four")]
    assert len(own_names(uid)) < 4, f"all four makes were taken past a limit of 2: answers {answers}"


def test_the_import_page_reads_the_posted_rows_off_the_event_loop(site, monkeypatch):
    """N21: the rows field (up to 1 MB of JSON) is read in a worker thread, as every database call of the page is,
    never on the event loop that serves every other request."""
    client, _, _, _ = site
    seen = []
    real = import_file.posted

    def watched(text):
        try:
            asyncio.get_running_loop()
            seen.append("event loop")
        except RuntimeError:
            seen.append("worker thread")
        return real(text)

    monkeypatch.setattr(import_file, "posted", watched)
    batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80))))
    assert seen == ["worker thread"], f"the posted rows were read on: {seen}"
