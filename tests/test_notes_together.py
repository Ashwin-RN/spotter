"""Notes, the parts of Stage 10 together (T14): one person's notes on every kind of entry from the chat to the pages, out
in the export and into a second account from its own chat. And a read of the private notes about one subject. Synthetic
data only; SQLite files of the test's own; no network; in-process clients only."""

import pytest

from tests.conftest import claims, rpc, sign
from tests.test_notes_entries import climb
from tests.test_notes_export import as_read, files, table
from tests.test_notes_loose import read, save, shared  # noqa: F401 - a fixture
from tests.test_notes_pages import KINDS, TODAY, day_notes, send
from tests.test_rebirth_activity_surfaces import call, page_of
from tests.test_rebirth_memory import ok, person, site, switched, texts  # noqa: F401 - fixtures among them
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SAID = {kind: f"{kind}: slept badly,\nleft knee stiff" for kind in KINDS}
CHANGED = {kind: f"=changed {kind}\nfelt strong" for kind in KINDS}  # a formula's mark first, which the export guards


def notes_in(answer) -> set:
    """Every entry's note an answer holds, however deep."""
    if isinstance(answer, dict):
        own = {answer["notes"]} if isinstance(answer.get("notes"), str) and answer["notes"] else set()
        return own.union(*(notes_in(v) for v in answer.values()))
    return set().union(*(notes_in(v) for v in answer)) if isinstance(answer, list) else set()


def logged(client, token) -> dict:
    """One entry of each kind log takes, each with its note, by its id. A climb is not among them: it is logged on its own
    page, which takes no note, and the chat adds one with edit_entry."""
    def log(kind, **sent):
        return ok(call(client, token, "log", kind=kind, **sent))
    return {
        "bodyweight": log("bodyweight", details={"kg": 80.4}, notes=SAID["bodyweight"])["id"],
        "measurement": log("measurement", details={"kind": "waist", "value": 84}, notes=SAID["measurement"])["id"],
        "food_entry": log("food", details={"entries": [
            {"description": "Dal and rice", "kcal": 600, "meal": "lunch", "notes": SAID["food_entry"]}]})["ids"][0],
        "lift_session": log("lifts", parts=[{"movement": "Back Squat", "weight_kg": 100, "reps": 5}],
                            notes=SAID["lift_session"])["id"],
        "cardio_entry": log("cardio", parts=[{"movement": "Outdoor Run", "minutes": 32, "distance_km": 5}],
                            notes=SAID["cardio_entry"])["id"],
    }


def rows_of(archive: dict) -> list[dict]:
    """The export's live entries as import rows an assistant sends, each with its note as its file gives it. A
    measurement's note is in measurement_events.csv, as the README says."""
    def live(name):
        return [{**r, "notes": as_read(r["notes"])} for r in table(archive[name])[1] if not r["deleted_at"]]
    out = [{"kind": "bodyweight", "date": r["date"], "weight": float(r["kg"]), "notes": r["notes"]}
           for r in live("bodyweight.csv")]
    out += [{"kind": "measurement", "date": r["date"], "measurement_kind": r["kind"], "value": float(r["value"]),
             "notes": r["notes"]} for r in live("measurement_events.csv")]
    out += [{"kind": "food_entry", "date": r["date"], "entries": [
        {"description": r["description"], "kcal": int(r["kcal"]), "meal": r["meal"], "notes": r["notes"]}]}
        for r in live("food_entries.csv")]
    sets = table(archive["lift_sets.csv"])[1]
    out += [{"kind": "lift_session", "date": r["date"], "notes": r["notes"], "sets": [
        {"exercise": x["exercise"], "weight": float(x["weight_kg"]), "reps": int(x["reps"])}
        for x in sets if x["session_id"] == r["id"]]} for r in live("lift_sessions.csv")]
    out += [{"kind": "cardio_entry", "date": r["date"], "exercise": r["exercise"], "minutes": float(r["minutes"]),
             "distance": float(r["distance_km"]), "notes": r["notes"]} for r in live("cardio_entries.csv")]
    return out


def test_a_note_on_every_kind_goes_from_the_chat_to_the_page_the_export_and_a_second_account(site, make_user):
    client, token, uid, _ = site
    ids = {**logged(client, token), "climb": climb(uid)}
    ok(call(client, token, "edit_entry", kind="climb", entry_id=ids["climb"], revision=1, notes=SAID["climb"]))
    assert notes_in(call(client, token, "get_log")) == set(SAID.values())

    for kind in KINDS:
        assert send(client, kind, ids[kind], notes=CHANGED[kind].replace("\n", "\r\n")).status_code == 303, kind
    assert notes_in(call(client, token, "get_log")) == set(CHANGED.values())
    on_the_day = [kind for kind in KINDS if kind != "climb"]
    assert sorted(day_notes(page_of(client, f"/day/{TODAY}"))) == sorted(CHANGED[kind] for kind in on_the_day)

    rows = rows_of(files(uid))
    assert len(rows) == len(on_the_day)  # a climb does not come back (docs/rebirth.md)
    make_user(subject="user_B", time_zone="UTC")
    theirs = sign(claims(sub="user_B"), seed=False)
    assert notes_in(call(client, theirs, "get_log")) == set()
    units = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}
    seen = ok(call(client, theirs, "import_entries", rows=rows, **units))
    assert seen["failed"] == [] and notes_in(call(client, theirs, "get_log")) == set()  # a preview writes nothing
    r = rpc(client, "tools/call", {"name": "import_entries", "arguments": {  # call takes the sign-in's token by that name
        "rows": rows, "dry_run": False, "token": seen["token"], **units}}, token=theirs)
    assert ok(r.json()["result"]["structuredContent"])["failed"] == []
    assert notes_in(call(client, theirs, "get_log")) == {CHANGED[kind] for kind in on_the_day}
    assert notes_in(call(client, token, "get_log")) == set(CHANGED.values())  # the first account's are as they were


@pytest.mark.parametrize("about", [{"body_region": "knee"}, {"exercise": "Back Squat"}])
@pytest.mark.parametrize("subject", ["training", "body", "aims"])
def test_a_read_about_one_subject_never_skips_a_note_that_names_none(shared, about, subject):  # noqa: F811
    ok(save(shared, "Left knee sore: no deep squats.", kind="constraint", **about))
    ok(save(shared, "No milk with breakfast.", subject="food"))
    assert texts(ok(read(shared, {"subject": subject}))) == ["Left knee sore: no deep squats."]
