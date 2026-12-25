"""P6 joined: the import page, its service, the runner, the readers and the export, together, with no stand-in for any
function of import_parts, imports, import_file, import_history or export. The runner is advanced only by
import_parts.run_until_idle or run_once; time moves only by the fixtures' clock (site's and switched's clock[0]).
Synthetic data only; SQLite files of the test's own; no network; in-process clients only."""

import csv
import dataclasses
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app import db, import_store, services
from app import weight_store as store
from app.models import User
from app.services import export, import_file, import_history, import_parts, import_undo, imports
from tests.test_rebirth_agent_surface import mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

PAGE = "/settings/import"
UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}
DAY = NOW.date()
KINDS = ("bodyweight", "measurement", "lift_session", "food_entry", "cardio_entry")


# ---------------------------------------------------------------- files

def on(k: int) -> str:
    """The day k days before NOW's day, as a file writes it."""
    return (DAY - timedelta(days=k)).isoformat()


def weigh(k, kg=None):
    return {"kind": "bodyweight", "date": on(k), "weight": kg if kg is not None else round(82 - k * 0.001, 1)}


def waist(k, cm=84.0, kind="waist"):
    return {"kind": "measurement", "date": on(k), "measurement_kind": kind, "value": cm}


def lift(k, *names):
    names = names or ("Back Squat",)
    return {"kind": "lift_session", "date": on(k),
            "sets": [{"exercise": name, "weight": 100, "reps": 5, "times": 3} for name in names]}


def meal(k, *foods):
    foods = foods or (("Oats", 300), ("Rice", 500))
    return {"kind": "food_entry", "date": on(k),
            "entries": [{"description": d, "kcal": kcal, "meal": "lunch"} for d, kcal in foods]}


def cardio(k, minutes=30):
    return {"kind": "cardio_entry", "date": on(k), "exercise": "Outdoor Run", "minutes": minutes, "distance": 5}


def ten_years(days: int = 3_652, own: str | None = None) -> list[dict]:
    """A history of ten years, one row of each kind on its days: a weigh-in and two foods a day, a lift session every
    third day (3 sets of 3; with own, a second exercise of the person's own), a run every seventh, a waist every
    thirtieth. 12,818 entries for the ten years."""
    rows = []
    for k in range(days):
        rows.append(weigh(k))
        rows.append(meal(k))
        if k % 3 == 0:
            rows.append(lift(k, "Back Squat", *((own,) if own else ())))
        if k % 7 == 0:
            rows.append(cardio(k))
        if k % 30 == 0:
            rows.append(waist(k))
    return rows


def entries_of(rows) -> dict:
    """{kind: entries} a file holds as Spotter counts them: a food row one entry a food, any other row one."""
    out = dict.fromkeys(KINDS, 0)
    for r in rows:
        out[r["kind"]] += len(r["entries"]) if r["kind"] == "food_entry" else 1
    return out


def sent(rows, own=None, source=None) -> str:
    return json.dumps({"rows": rows, "units": UNITS, "source": source, "left_out": [], "mappings": [],
                       **({"own": own} if own else {})}, separators=(",", ":"))


# ---------------------------------------------------------------- the page

def post(client, **fields):
    return client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], **fields})


def batch_of(response) -> int:
    assert response.status_code == 303, (response.status_code, response.text[-2000:])
    return int(re.search(r"batch=(\d+)", response.headers["location"]).group(1))


def words(client, batch, extra="") -> str:
    r = client.get(f"{PAGE}?batch={batch}{extra}")
    assert r.status_code == 200, r.text[-2000:]
    return " ".join(re.sub(r"<[^>]+>", " ", r.text).split())


def stage(client, rows, **extra) -> int:
    return batch_of(post(client, action="stage", rows=sent(rows, **extra)))


def confirm(client, uid, batch):
    view = import_file.view(uid, batch)
    assert view["status"] == "staged", view
    return post(client, action="confirm", batch=str(batch), version=view["version"])


# ---------------------------------------------------------------- the record

def live(uid) -> dict:
    """{kind: live entries} of the person."""
    out = {}
    with db.new_session() as s:
        for kind, model in import_store.destinations().items():
            out[kind] = s.scalar(select(func.count()).select_from(model).where(model.user_id == uid,
                                                                               model.deleted_at.is_(None)))
    return out


def items(uid, batch) -> dict:
    with db.new_session() as s:
        Item = import_store.Item
        return dict(s.execute(select(Item.outcome, func.count()).where(Item.user_id == uid, Item.batch_id == batch)
                              .group_by(Item.outcome)).all())


def the_run(uid, batch):
    with db.new_session() as s:
        row = s.scalar(select(import_store.Run).where(import_store.Run.user_id == uid,
                                                      import_store.Run.batch_id == batch))
        return None if row is None else {c.name: getattr(row, c.name) for c in import_store.runs.c}


def parts_of(uid, batch) -> list:
    with db.new_session() as s:
        return [(p.number, p.state, p.reason, p.entries) for p in s.scalars(
            select(import_store.Part).where(import_store.Part.user_id == uid, import_store.Part.batch_id == batch)
            .order_by(import_store.Part.number))]


def status(uid, batch) -> str:
    with db.new_session() as s:
        return s.get(import_store.Batch, batch).status


def read_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def exported(uid) -> dict:
    return ok(export.export_data(uid))["files"]


def turns() -> int:
    return import_parts.run_until_idle(limit=10_000)


# ---------------------------------------------------------------- one file, one yes, written in parts

def test_a_ten_year_file_through_the_page_is_written_in_parts_and_undone_in_parts(site):
    client, _, uid, clock = site
    rows = ten_years()
    want = entries_of(rows)
    total = sum(want.values())
    assert total == 12_818 and len(rows) > import_parts.SMALL_ROWS

    batch = stage(client, rows)
    assert the_run(uid, batch)["state"] == "checking" and import_file.view(uid, batch)["status"] == "checking"
    assert f"Checking your file: {len(rows):,} rows. This page updates by itself." in words(client, batch)
    assert live(uid) == dict.fromkeys(KINDS, 0)

    assert turns() >= 1
    view = import_file.view(uid, batch)
    assert view["status"] == "staged" and view["writes"] == total, view.get("writes")
    assert view["promise"] == import_file.PROMISE and "window_line" not in view
    assert the_run(uid, batch)["state"] == "ready" and the_run(uid, batch)["entries_total"] == total
    assert len(parts_of(uid, batch)) >= 12

    r = confirm(client, uid, batch)
    assert batch_of(r) == batch
    assert the_run(uid, batch)["state"] == "writing" and status(uid, batch) == "published"
    assert live(uid) == dict.fromkeys(KINDS, 0)  # no request writes a part
    assert f"Writing: 0 of {total:,} entries written." in words(client, batch)

    assert turns() >= 12
    run = the_run(uid, batch)
    assert run["state"] == "done" and run["entries_written"] == total and run["parts_done"] == run["parts_total"]
    assert live(uid) == want
    assert items(uid, batch) == {"written": total}  # one item an entry
    listed = {b["id"]: b for b in import_history.listing(uid)}
    assert listed[batch]["state"] == "Imported" and listed[batch]["progress"]["state"] == "done"
    record = import_history.record(uid, batch)
    assert record["written"] == total and record["progress"]["entries_written"] == total

    files = exported(uid)
    assert "import_unwritten.csv" not in files
    batches = {r["batch_id"]: r for r in read_csv(files["import_batches.csv"]) if r["row"] == "batch"}
    assert batches[str(batch)]["state"] == "published"

    again = stage(client, rows)  # the same file a second time: every row already there
    assert again != batch
    turns()
    view = import_file.view(uid, again)
    assert view["status"] == "staged" and view["writes"] == 0
    batch_of(confirm(client, uid, again))
    turns()
    assert live(uid) == want and items(uid, again) == {}

    undo = import_history.undo_view(uid, batch)
    assert undo["goes"]["count"] == total
    r = post(client, action="undo", batch=str(batch), code=undo["code"])
    assert batch_of(r) == batch
    assert the_run(uid, batch)["state"] == "undoing"
    assert "Undoing: 0 of" in words(client, batch)
    assert turns() >= 2
    assert the_run(uid, batch)["state"] == "stopped" and status(uid, batch) == "undone"
    assert live(uid) == dict.fromkeys(KINDS, 0)


# ---------------------------------------------------------------- more helpers

def chat(client, auth, rows, **extra):
    """import_entries through the app's own MCP endpoint, as an assistant sends it, an answer that is not a refusal
    checked against the published result schema (tests.test_rebirth_import_batch.mcp)."""
    from tests.test_rebirth_import_batch import mcp
    return mcp(client, auth, {"rows": rows, **UNITS, **extra})


def chat_import(client, auth, rows) -> dict:
    """A chat preview, then its yes: the yes's answer."""
    shown = chat(client, auth, rows, dry_run=True)
    assert "token" in shown, shown
    return chat(client, auth, rows, dry_run=False, token=shown["token"])


def weigh_ins(n, first=0):
    return [weigh(k) for k in range(first, first + n)]


def accepted_file(client, uid, rows, **extra) -> int:
    """A page send, checked by the runner and said yes to: its batch, accepted, nothing written yet."""
    batch = stage(client, rows, **extra)
    turns()
    assert batch_of(confirm(client, uid, batch)) == batch
    assert the_run(uid, batch)["state"] in ("writing", "queued")
    return batch


def undo_code(uid, batch) -> str:
    view = import_history.undo_view(uid, batch)
    assert view is not None, batch
    return view["code"]


def stop_by_page(client, uid, batch):
    return post(client, action="undo", batch=str(batch), code=undo_code(uid, batch))


def none_left(uid) -> dict:
    """Rows of the person in every import table, and their live entries."""
    with db.new_session() as s:
        out = {t.name: s.scalar(select(func.count()).select_from(t).where(t.c.user_id == uid))
               for t in (import_store.batches, import_store.items, import_store.runs, import_store.parts,
                         import_store.row_chunks, import_store.run_exercises, import_store.stages)}
    return {**out, **{k: v for k, v in live(uid).items() if v}}


def own_ids(uid, name) -> list[int]:
    from app.models import Exercise
    with db.new_session() as s:
        return list(s.scalars(select(Exercise.id).where(Exercise.user_id == uid, Exercise.name == name)))


def own(name):
    return [{"name": name, "kind": "lift", "records": "reps", "linked_to": None}]


# ---------------------------------------------------------------- past the 24-hour window

def test_past_the_window_accepted_at_once_waits_and_finishes_by_itself(site, monkeypatch):
    client, token, uid, clock = site
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2_500)
    rows = weigh_ins(4_000)
    batch = stage(client, rows)
    turns()
    view = import_file.view(uid, batch)
    assert view["writes"] == 4_000 and view["window_line"] == (
        "Spotter imports up to 2,500 entries in any 24 hours. 2,000 are written in the next few minutes, the other "
        "2,000 by themselves from about 18 Dec, 12:00 pm. You do not need to come back.")
    page = words(client, batch)
    assert "This import would be refused now" not in page and import_file.PROMISE in page
    r = confirm(client, uid, batch)
    assert batch_of(r) == batch and "too_many_imported" not in client.get(r.headers["location"]).text

    turns()
    run = the_run(uid, batch)
    assert run["state"] == "waiting" and run["entries_written"] == 2_000
    assert run["next_attempt_at"] == NOW + timedelta(hours=24, seconds=1)
    waiting = ("2,000 of 4,000 written. The other 2,000 are written by themselves from about 18 Dec, 12:00 pm: "
               "Spotter imports up to 2,500 entries in any 24 hours.")
    assert waiting in words(client, batch)
    assert {b["id"]: b["state"] for b in import_history.listing(uid)}[batch] == "Waiting"
    progress = import_history.record(uid, batch)["progress"]
    assert (progress["state"], progress["entries_written"], progress["next_at"]) == (
        "waiting", 2_000, NOW + timedelta(hours=24, seconds=1))

    # a chat yes now, past the window, is accepted and queued behind the page's import: never too_many_imported
    later = [weigh(5_000), weigh(5_001)]
    answer = chat_import(client, token, later)
    assert answer["accepted"] is True and answer["batch"]["status"] == "published"
    assert answer["summary"] == ("Accepted: 2 entries. Spotter writes them itself once the earlier import is written. "
                                 "Nothing more to send.")

    clock[0] = NOW + timedelta(hours=24)
    assert turns() == 0 and the_run(uid, batch)["state"] == "waiting"  # not yet: one second short
    clock[0] = NOW + timedelta(hours=24, seconds=1)
    turns()
    assert the_run(uid, batch)["state"] == "done" and live(uid)["bodyweight"] == 4_002
    assert "Imported" in words(client, batch) and "written by themselves" not in words(client, batch)


def test_the_chat_s_accepted_answer_says_when_for_each_state(site, monkeypatch):
    client, token, uid, clock = site
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 3)
    assert "accepted" not in chat_import(client, token, [weigh(1), weigh(2), weigh(3)])  # fits: today's answer
    answer = chat_import(client, token, [weigh(4), weigh(5)])
    assert answer["accepted"] is True and answer["summary"] == (
        "Accepted: 2 entries. Spotter writes them itself, from about 18 Dec, 12:00 pm. Nothing more to send.")
    shown = chat(client, token, [weigh(6)], dry_run=True)
    queued = chat(client, token, [weigh(6)], dry_run=False, token=shown["token"])
    assert queued["summary"] == ("Accepted: 1 entry. Spotter writes them itself once the earlier import is written. "
                                 "Nothing more to send.")
    again = chat(client, token, [weigh(6)], dry_run=False, token=shown["token"])  # the same yes sent again
    assert again["error"] == "already_done" and again["message"] == (
        "This import was accepted: 0 of 1 entries are written. Spotter writes the rest itself. Nothing more to send.")
    clock[0] = NOW + timedelta(hours=24, seconds=1)
    turns()
    assert live(uid)["bodyweight"] == 6
    # the four answers, each from a window as the plan works it out
    user = SimpleNamespace(time_zone="UTC")
    at = datetime(2026, 12, 22, 14, 5, tzinfo=timezone.utc)
    receipt = import_parts.Receipt(1, "writing", True, 1_000, 0, 0, None)
    said = {name: imports._accepted_words(user, r, w) for name, r, w in (
        ("now", receipt, import_parts.Window(1_000, 0, None)),
        ("later", receipt, import_parts.Window(0, 1_000, at)),
        ("split", receipt, import_parts.Window(600, 400, at)),
        ("queued", dataclasses.replace(receipt, state="queued"), import_parts.Window(1_000, 0, None)))}
    assert said == {
        "now": "Accepted: 1,000 entries. Spotter writes them itself in the next few minutes. Nothing more to send.",
        "later": "Accepted: 1,000 entries. Spotter writes them itself, from about 22 Dec, 2:05 pm. Nothing more to send.",
        "split": "Accepted: 1,000 entries. Spotter writes them itself: 600 in the next few minutes, the other 400 from "
                 "about 22 Dec, 2:05 pm. Nothing more to send.",
        "queued": "Accepted: 1,000 entries. Spotter writes them itself once the earlier import is written. Nothing "
                  "more to send."}


# ---------------------------------------------------------------- a change between parts

def test_a_hand_edit_between_parts_leaves_that_day_for_review_and_writes_the_rest(site):
    client, _, uid, clock = site
    batch = accepted_file(client, uid, weigh_ins(2_500))
    assert import_parts.run_once() and the_run(uid, batch)["parts_done"] == 1  # the oldest 1,000 days
    ok(services.log_bodyweight(uid, {"kg": 70.5, "date": on(5)}, "web"))  # days the plan saw empty
    ok(services.log_bodyweight(uid, {"kg": 71.5, "date": on(9)}, "web"))
    turns()
    run = the_run(uid, batch)
    assert (run["state"], run["review_parts"], run["entries_written"]) == ("done", 2, 2_498)
    assert live(uid)["bodyweight"] == 2_500
    review = [p for p in parts_of(uid, batch) if p[1] == "review"]
    assert [(p[2], p[3]) for p in review] == [("changed", 1), ("changed", 1)]
    page = words(client, batch)
    assert ("2 days were not written: they changed after the preview. Each keeps your entries; Spotter settles it "
            "that way by itself on 16 Jan.") in page and page.count("You changed this day.") == 2
    assert {b["id"]: b["state"] for b in import_history.listing(uid)}[batch] == "Imported, 2 days to look at"
    assert import_history.record(uid, batch)["progress"]["review"] == 2
    assert batch_of(post(client, action="keep", batch=str(batch), part=str(review[0][0]))) == batch
    assert [p[1] for p in parts_of(uid, batch) if p[0] == review[0][0]] == ["kept"]
    page = words(client, batch)
    assert "1 day was not written: it changed after the preview. It keeps your entries" in page
    clock[0] = NOW + timedelta(days=30, minutes=1)
    turns()
    assert [p[1] for p in parts_of(uid, batch) if p[1] in ("review", "kept")] == ["kept", "kept"]
    assert the_run(uid, batch)["review_parts"] == 0
    assert {b["id"]: b["state"] for b in import_history.listing(uid)}[batch] == "Imported"
    with db.new_session() as s:
        model = import_store.destinations()["bodyweight"]
        kept = s.scalars(select(model.kg).where(model.user_id == uid, model.date.in_(
            [date.fromisoformat(on(5)), date.fromisoformat(on(9))]), model.deleted_at.is_(None)))
        assert sorted(float(x) for x in kept) == [70.5, 71.5]  # the person's entries, never the file's


def test_a_chat_import_behind_an_unfinished_page_run_is_queued_then_written(site):
    client, token, uid, _ = site
    first = accepted_file(client, uid, weigh_ins(2_100))
    answer = chat_import(client, token, [meal(3), cardio(4)])
    assert answer["accepted"] is True and "earlier import" in answer["summary"]
    second = answer["batch"]["id"]
    assert the_run(uid, second)["state"] == "queued" and live(uid)["food_entry"] == 0
    assert {b["id"]: b["state"] for b in import_history.listing(uid)}[second] == "Accepted"
    turns()
    assert the_run(uid, first)["state"] == the_run(uid, second)["state"] == "done"
    assert live(uid) == {**dict.fromkeys(KINDS, 0), "bodyweight": 2_100, "food_entry": 2, "cardio_entry": 1}
    assert items(uid, second) == {"written": 3}


# ---------------------------------------------------------------- stop

def test_stop_while_writing_takes_back_what_was_written_in_parts(site):
    client, _, uid, _ = site
    batch = accepted_file(client, uid, weigh_ins(2_500))
    assert import_parts.run_once()
    assert live(uid)["bodyweight"] == 1_000
    assert batch_of(stop_by_page(client, uid, batch)) == batch
    assert the_run(uid, batch)["state"] == "undoing"
    page = words(client, batch)
    assert "Undoing: 0 of 1,000 entries taken back. Nothing more of this import is written." in page
    assert "Stop and undo" not in page
    turns()
    assert the_run(uid, batch)["state"] == "stopped" and status(uid, batch) == "undone"
    assert live(uid)["bodyweight"] == 0 and {p[1] for p in parts_of(uid, batch)} == {"done", "skipped"}
    assert {b["id"]: b["state"] for b in import_history.listing(uid)}[batch] == "Undone"
    assert "This import was undone" in words(client, batch) or "Undone" in words(client, batch)


def test_stop_while_waiting_is_due_at_once(site, monkeypatch):
    client, _, uid, _ = site
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 1_500)
    batch = accepted_file(client, uid, weigh_ins(2_500))
    turns()
    assert the_run(uid, batch)["state"] == "waiting" and live(uid)["bodyweight"] == 1_000
    assert batch_of(stop_by_page(client, uid, batch)) == batch
    run = the_run(uid, batch)
    assert run["state"] == "undoing" and run["next_attempt_at"] is None and run["claimed_by"] is None
    turns()
    assert the_run(uid, batch)["state"] == "stopped" and live(uid)["bodyweight"] == 0


def test_stop_while_queued_with_nothing_written_cancels_and_takes_back_the_own_exercise(site):
    client, _, uid, _ = site
    first = stage(client, weigh_ins(2_100))
    rows = weigh_ins(2_100, first=3_000) + [lift(3_500, "Zorbo Pull")]
    second = stage(client, rows, own=own("Zorbo Pull"))
    assert len(own_ids(uid, "Zorbo Pull")) == 1
    turns()
    with db.new_session() as s:
        assert own_ids(uid, "Zorbo Pull")[0] in import_parts.reserved(s, uid)
    assert batch_of(confirm(client, uid, first)) == first
    assert batch_of(confirm(client, uid, second)) == second
    assert the_run(uid, second)["state"] == "queued"
    assert "Accepted. It starts once your earlier import is written." in words(client, second)
    assert batch_of(stop_by_page(client, uid, second)) == second
    assert the_run(uid, second)["state"] == "stopped" and status(uid, second) == "cancelled"
    assert own_ids(uid, "Zorbo Pull") == []
    assert "Cancelled" in words(client, second)
    turns()
    assert the_run(uid, first)["state"] == "done" and live(uid)["bodyweight"] == 2_100
    assert live(uid)["lift_session"] == 0


# ---------------------------------------------------------------- erasure

def test_erasure_between_parts_leaves_no_row_of_the_account_and_the_run_ends(site):
    from app.services import account
    client, _, uid, _ = site
    batch = accepted_file(client, uid, weigh_ins(2_500))
    assert import_parts.run_once() and live(uid)["bodyweight"] == 1_000
    ok(account.purge(uid))
    assert turns() == 0
    assert none_left(uid) == dict.fromkeys(("import_batch", "import_item", "import_run", "import_part", "import_rows",
                                            "import_run_exercise", "import_stage"), 0)
    assert the_run(uid, batch) is None


def test_an_account_deleted_between_parts_leaves_no_row_and_the_run_ends(person):
    from app.services import account
    data, why = import_file.posted(sent(weigh_ins(2_200) + [lift(3_000, "Zorbo Pull")], own=own("Zorbo Pull")))
    assert why is None, why
    batch = ok(import_file.stage(person, data))["batch"]
    turns()
    version = import_file.view(person, batch)["version"]
    assert ok(import_file.confirm(person, batch, version)) == {"batch": batch, "accepted": True}
    assert import_parts.run_once()
    assert ok(account.delete_account(person))["deleted"] is True
    assert turns() == 0
    assert none_left(person) == dict.fromkeys(("import_batch", "import_item", "import_run", "import_part",
                                               "import_rows", "import_run_exercise", "import_stage"), 0)


# ---------------------------------------------------------------- the export part way

def test_an_export_part_way_carries_the_unwritten_rows_and_the_run_s_state(site):
    client, _, uid, _ = site
    rows = weigh_ins(2_500)
    batch = accepted_file(client, uid, rows)
    assert import_parts.run_once()
    files = exported(uid)
    unwritten = read_csv(files["import_unwritten.csv"])
    assert len(unwritten) == 1_500 and {r["state"] for r in unwritten} == {"todo"}
    assert {r["batch_id"] for r in unwritten} == {str(batch)} and {r["kind"] for r in unwritten} == {"bodyweight"}
    assert sorted(r["date"] for r in unwritten) == sorted(on(k) for k in range(1_500))
    assert "import_unwritten" in files["README.txt"]
    batches = {r["batch_id"]: r for r in read_csv(files["import_batches.csv"]) if r["row"] == "batch"}
    assert batches[str(batch)]["state"] == "writing"
    turns()
    files = exported(uid)
    assert "import_unwritten.csv" not in files and "import_unwritten" not in files["README.txt"]


# ---------------------------------------------------------------- refused whole

def big_day(n=5_001):
    return {"kind": "food_entry", "date": on(400),
            "entries": [{"description": f"Rice {k}", "kcal": 100, "meal": "lunch"} for k in range(n)]}


def test_a_file_with_one_day_over_the_limit_is_refused_on_the_page_and_nothing_is_saved(site):
    client, _, uid, _ = site
    r = post(client, action="stage", rows=sent(weigh_ins(30) + [big_day()]))
    assert r.status_code == 400
    said = " ".join(re.sub(r"<[^>]+>", " ", r.text).split())
    day = date.fromisoformat(on(400))
    month = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")[day.month - 1]
    assert (f"{day.day} {month} {day.year} holds 5,001 food entries. Spotter takes up to 5,000 for one day: no real "
            "day holds more. Nothing was saved.") in said
    assert none_left(uid) == dict.fromkeys(("import_batch", "import_item", "import_run", "import_part", "import_rows",
                                            "import_run_exercise", "import_stage"), 0)
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(store.pending).where(store.pending.c.user_id == uid)) == 0


def test_a_day_the_check_finds_too_full_is_refused_on_the_page_the_person_lands_on(site):
    """The send passes the day rule in the zone it was sent in (UTC); the person's zone changes before the runner's
    check, so two UTC days of 2,600 weigh-ins each fall on one local day: the check refuses the file whole, and the
    page the person lands on says so with its numbers. Nothing is saved."""
    client, _, uid, _ = site
    stamp = lambda day, k: f"{day}T{k // 3600 % 24:02d}:{k // 60 % 60:02d}:{k % 60:02d}Z"  # noqa: E731
    rows = ([{"kind": "bodyweight", "date": stamp("2026-11-03", 72_000 + k), "weight": 80} for k in range(2_600)]
            + [{"kind": "bodyweight", "date": stamp("2026-11-04", k), "weight": 80} for k in range(2_600)])
    batch = stage(client, rows)
    assert the_run(uid, batch)["state"] == "checking"
    ok(services.update_settings(uid, {"time_zone": "Asia/Kolkata"}, "web"))
    turns()
    assert status(uid, batch) == "expired" and the_run(uid, batch) is None
    view = import_file.view(uid, batch)
    assert "again" not in view
    said = words(client, batch)
    assert ("4 Nov 2026 holds 5,200 weigh-ins. Spotter takes up to 5,000 for one day: no real day holds more. "
            "Nothing was saved.") in said and "Preview again" not in said
    assert live(uid)["bodyweight"] == 0
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(import_store.row_chunks).where(
            import_store.row_chunks.c.user_id == uid)) == 0


# ---------------------------------------------------------------- shapes and sizes

def test_a_file_of_every_kind_with_own_exercises_and_several_foods_a_row(site):
    client, _, uid, _ = site
    rows = []
    for k in range(700):
        rows.append(weigh(k))
        rows.append(meal(k, ("Oats", 300), ("Milk", 120), ("Banana", 90)))
        if k % 2 == 0:
            rows.append(lift(k, "Back Squat", "Zorbo Pull"))
        if k % 5 == 0:
            rows.append(cardio(k))
        if k % 10 == 0:
            rows.append(waist(k))
            rows.append(waist(k, 99.0, "hips"))
    want = entries_of(rows)
    assert sum(want.values()) > import_parts.SMALL_ENTRIES
    batch = accepted_file(client, uid, rows, own=own("Zorbo Pull"))
    turns()
    assert the_run(uid, batch)["state"] == "done"
    assert live(uid) == want and items(uid, batch) == {"written": sum(want.values())}
    with db.new_session() as s:
        model = import_store.destinations()["lift_session"]
        assert s.scalar(select(func.count()).select_from(model).where(model.user_id == uid)) == 350
        assert import_parts.reserved(s, uid) == set()  # done, nothing left for the person: reservations gone
    assert len(own_ids(uid, "Zorbo Pull")) == 1


@pytest.mark.parametrize("shape", ["one kind", "one day"])
def test_a_file_of_one_kind_or_of_one_day_is_written_whole(site, shape):
    client, _, uid, _ = site
    if shape == "one kind":
        rows = [cardio(k) for k in range(2_300)]
    else:
        rows = [meal(400, *[(f"Food {k}-{j}", 100) for j in range(4)]) for k in range(600)]
    want = entries_of(rows)
    batch = accepted_file(client, uid, rows)
    turns()
    assert the_run(uid, batch)["state"] == "done"
    assert live(uid) == want and items(uid, batch) == {"written": sum(want.values())}
    if shape == "one day":  # one day key is never split: one part holds the day's 2,400 entries
        assert [p[3] for p in parts_of(uid, batch)] == [2_400]


def test_two_thousand_entries_take_today_s_path_and_two_thousand_and_one_the_plan(site):
    client, _, uid, _ = site
    small = stage(client, weigh_ins(2_000))
    assert the_run(uid, small) is None and import_file.view(uid, small)["status"] == "staged"
    assert "promise" not in import_file.view(uid, small)
    r = confirm(client, uid, small)
    assert batch_of(r) == small and status(uid, small) == "published" and live(uid)["bodyweight"] == 2_000
    large = stage(client, weigh_ins(2_001, first=2_000))
    assert the_run(uid, large)["state"] == "checking"


# ---------------------------------------------------------------- as c6b5f6f answers: rebuild off, mixed, small

def unchanged_answers(client, auth, uid, monkeypatch, folded: bool) -> dict:
    """Every entry point an import touches, as a person and an assistant meet them on one surface: a chat import
    previewed, said yes to and sent again; a chat import past the import limit; get_log and get_trends; the import
    page's address read and a send of exactly 2,000 entries (on the folded surface: previewed, said yes to and drawn);
    the export, each file by its SHA-256. Tokens, their ends and 64-hex versions are put to a mark. Self-contained:
    the recorder of tests/fixtures/import_parts_joined_golden.json (from a git archive of c6b5f6f) reads this
    function's text, so it uses only what that tree has."""
    import hashlib as _hashlib
    import json as _json
    import re as _re
    from datetime import date as _date, timedelta as _timedelta

    from app import services as _services
    from app.services import export as _export, imports as _imports
    from tests.test_web import session_of as _session_of

    units = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}
    hexes = _re.compile(r"\b[0-9a-f]{64}\b")
    out = {}

    def norm(value):
        value = _json.loads(hexes.sub("<hex>", _json.dumps(value, sort_keys=True, default=str)))
        if isinstance(value, dict):
            for key in ("token", "expires_at", "proposal", "version"):
                if value.get(key) is not None:
                    value[key] = f"<{key}>"
        return value

    def text_of(html):
        main = _re.search(r"<main\b.*?</main>", html, _re.S)
        html = main.group(0) if main else html
        html = _re.sub(r'(name="(?:csrf_token|key|version|code)" value=")[^"]*(")', r"\1*\2", html)
        html = _re.sub(r'(nonce=")[^"]*(")', r"\1*\2", html)
        return hexes.sub("*", _re.sub(r"(\?v=)[0-9A-Za-z_-]+", r"\1*", html))

    def page(response):
        return [response.status_code, response.headers.get("location"), text_of(response.text)]

    def day(k):
        return (_date(2026, 12, 17) - _timedelta(days=k)).isoformat()

    rows = [{"kind": "bodyweight", "date": day(3), "weight": 80.4},
            {"kind": "measurement", "date": day(3), "measurement_kind": "waist", "value": 84.5},
            {"kind": "lift_session", "date": day(4), "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]},
            {"kind": "food_entry", "date": day(4), "entries": [{"description": "Rice", "kcal": 500, "meal": "lunch"},
                                                                {"description": "Dal", "kcal": 220, "meal": "lunch"}]},
            {"kind": "cardio_entry", "date": day(5), "exercise": "Outdoor Run", "minutes": 30, "distance": 5}]
    shown = _services.import_entries(uid, {"rows": rows, "dry_run": True, **units}, "claude")
    out["chat_preview"] = norm(shown)
    if "token" in shown:
        sent = {"rows": rows, "dry_run": False, "token": shown["token"], **units}
        out["chat_yes"] = norm(_services.import_entries(uid, sent, "claude"))
        out["chat_again"] = norm(_services.import_entries(uid, sent, "claude"))
    if not folded:  # past the limit: on the folded surface this is the one answer P6 changes (accepted, in parts)
        kept = _imports.IMPORT_LIMIT
        monkeypatch.setattr(_imports, "IMPORT_LIMIT", 1)
        over = [{"kind": "bodyweight", "date": day(6), "weight": 80.1}]
        shown = _services.import_entries(uid, {"rows": over, "dry_run": True, **units}, "claude")
        out["over_preview"] = norm(shown)
        if "token" in shown:
            out["over_yes"] = norm(_services.import_entries(
                uid, {"rows": over, "dry_run": False, "token": shown["token"], **units}, "claude"))
        monkeypatch.setattr(_imports, "IMPORT_LIMIT", kept)
    out["get_log"] = norm(_services.get_log(uid, day(4), 3))
    out["get_trends"] = norm(_services.get_trends(uid))
    out["page"] = page(client.get("/settings/import"))
    many = [{"kind": "bodyweight", "date": day(100 + k), "weight": 80} for k in range(2_000)]
    body = _json.dumps({"rows": many, "units": units, "source": None, "left_out": [], "mappings": []},
                       separators=(",", ":"))
    r = client.post("/settings/import", data={"csrf_token": _session_of(client)["csrf"], "action": "stage",
                                              "rows": body})
    out["stage"] = page(r)
    found = _re.search(r"batch=(\d+)", r.headers.get("location") or "")
    if folded and found:
        batch = int(found.group(1))
        from app.services import import_file as _import_file
        view = _import_file.view(uid, batch)
        out["view"] = norm(view)
        out["view_page"] = page(client.get(f"/settings/import?batch={batch}"))
        r = client.post("/settings/import", data={"csrf_token": _session_of(client)["csrf"], "action": "confirm",
                                                  "batch": str(batch), "version": view["version"]})
        out["confirm"] = page(r)
        out["published_page"] = page(client.get(f"/settings/import?batch={batch}"))
        out["published_view"] = norm(_import_file.view(uid, batch))
    files = _export.export_data(uid)["files"]
    out["export"] = {name: _hashlib.sha256(text.encode("utf-8") if isinstance(text, str) else text).hexdigest()[:16]
                     for name, text in files.items()}
    return out


GOLDEN = __import__("pathlib").Path(__file__).parent / "fixtures" / "import_parts_joined_golden.json"


def no_zone(uid):
    """The account as its sign-in makes it: the record of before was made with no time zone set."""
    with db.session_scope() as s:
        s.get(User, uid).time_zone = None


def _golden(key: str) -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))[key]


@pytest.mark.parametrize("mixed", ["weight only", "five, no notes", "notes, no food"], indirect=True)
def test_in_a_mixed_state_every_entry_point_answers_as_c6b5f6f(mixed, monkeypatch, request):
    client, auth, uid = mixed  # the fixture's clock is the neighbours' NOW (tests.test_rebirth_memory._use)
    no_zone(uid)
    state = request.node.callspec.params["mixed"]
    assert unchanged_answers(client, auth, uid, monkeypatch, False) == _golden(f"mixed: {state}")


@pytest.mark.old_side
def test_with_the_rebuild_off_every_entry_point_answers_as_c6b5f6f(web_client, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    client = web_client()
    sign_in(client)
    uid = only_user().id
    no_zone(uid)
    assert unchanged_answers(client, None, uid, monkeypatch, False) == _golden("off")


def test_a_small_import_that_fits_answers_as_c6b5f6f_and_its_export_too(site, monkeypatch):
    client, auth, uid, _ = site
    assert unchanged_answers(client, auth, uid, monkeypatch, True) == _golden("folded")
