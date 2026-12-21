"""Stage 9, package P5, on the folded surface: the undo page (the list of imports, a batch's view, the two-step undo
bound by the service's code, the counts after it, once only, and the one 404 for another account's batch), the
shapes of files the page did not recognise (a hash and counts per account, the names readable only from 3
accounts, erasure, the owner's list, nothing in the export), the model slot (built and off, its input never a value)
and the export's manifest.csv and import_batches.csv. The browser side is tests/browser/test_import_p5.py. Synthetic
data only; no network; in-process clients only; the clock is frozen at the neighbours' NOW."""

import csv
import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import config, db, formatting, import_store, services, users
from app import weight_store as store
from app.models import User
from app.services import account, export, import_file, import_guess, import_history, import_shapes, import_undo
from tests.conftest import settings
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_import_batch import count, food, imported, items, live, run, waist, weigh
from tests.test_rebirth_import_page import PAGE, UNITS, post, shown, staged, yes
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, sign_in, web_client  # noqa: F401 - fixtures

ROOT = Path(__file__).resolve().parent.parent


def published(uid, *rows, **extra) -> int:
    """A file's rows staged and published through the page's service: the batch id."""
    batch = staged(uid, *rows, **extra)
    ok(yes(uid, batch))
    return batch


def undone(uid, batch) -> dict:
    return ok(import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"], "web"))


def entry_ids(uid, batch) -> list[int]:
    with db.new_session() as s:
        return list(s.scalars(select(import_store.Item.entry_id).where(
            import_store.Item.user_id == uid, import_store.Item.batch_id == batch).order_by(import_store.Item.id)))


def flat(text: str) -> str:
    """A page's text with its runs of white space made one space."""
    return " ".join(text.split())


def code_of(text: str) -> str:
    return re.search(r'name="code" value="([^"]+)"', text).group(1)


def undo_post(client, batch, code, **extra):
    return post(client, action="undo", batch=str(batch), code=code, **extra)


# ---------------------------------------------------------------- the list of imports

def test_the_import_page_lists_each_import_with_when_source_kinds_and_state(site):
    client, _, uid, _ = site
    first = published(uid, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2), run("2026-12-11"), source="hevy")
    whole = published(uid, weigh("2026-12-12", 80.4))
    part = published(uid, weigh("2026-12-13", 80.6), weigh("2026-12-14", 80.8))
    edited = entry_ids(uid, part)[0]
    ok(services.edit_entry(uid, "bodyweight", edited, {"kg": 79.5, "revision": 1}, "web"))
    undone(uid, whole)
    undone(uid, part)
    listed = import_history.listing(uid)
    assert [(b["id"], b["source"], b["kinds"], b["state"]) for b in listed] == [
        (part, "No app named", "2 weigh-ins", "Partly undone"), (whole, "No app named", "1 weigh-in", "Undone"),
        (first, "Hevy", "2 weigh-ins, 1 cardio entry", "Imported")]
    page = client.get(PAGE).text
    assert "Your imports" in page and f'href="/settings/import?batch={first}"' in page
    assert "Partly undone" in page and "2 weigh-ins, 1 cardio entry" in page


def test_a_staged_or_cancelled_import_is_not_listed(site):
    client, _, uid, _ = site
    staged(uid, weigh("2026-12-14", 80))
    gone = staged(uid, weigh("2026-12-15", 81))
    ok(import_file.cancel(uid, gone))
    assert import_history.listing(uid) == [] and "Your imports" not in client.get(PAGE).text


# ---------------------------------------------------------------- the undo, two steps

def test_undo_is_a_preview_then_a_yes_bound_by_the_code_and_then_says_what_happened(site):
    client, _, uid, _ = site
    batch = published(uid, weigh("2026-12-13", 80), weigh("2026-12-14", 80.2), run("2026-12-14"))
    view = client.get(f"{PAGE}?batch={batch}").text
    assert "Imported" in view and "2 weigh-ins, 1 cardio entry" in view
    assert f'href="/settings/import?batch={batch}&amp;undo=1#undo"' in view and 'value="undo"' not in view
    asked = client.get(f"{PAGE}?batch={batch}&undo=1")
    assert asked.status_code == 200 and "Undo this import" in asked.text and "Nothing changes until you say yes" in asked.text
    assert 'value="undo"' in asked.text and "Yes, undo this import" in asked.text
    assert live(store.Weight, uid) == 2  # the first step changes nothing
    goes = re.search(r'Goes</th>\s*<td class="num">(\d+)</td>', asked.text)
    assert goes and goes.group(1) == "3"
    assert undo_post(client, batch, "0" * 24).status_code == 404 and live(store.Weight, uid) == 2  # another code
    done = undo_post(client, batch, code_of(asked.text))
    assert done.status_code == 303 and done.headers["location"] == f"{PAGE}?batch={batch}"
    after = flat(client.get(done.headers["location"]).text)
    assert '<h2 id="status-title">Undone</h2>' in after and "3 entries were taken back" in after
    assert "0 kept as they were, 0 past what an undo can reach, 0 already gone" in after
    assert live(store.Weight, uid) == 0
    with db.new_session() as s:
        record = s.scalar(select(import_store.Undo).where(import_store.Undo.user_id == uid))
    assert (record.batch_id, record.reverted, record.kept, record.expired, record.gone) == (batch, 3, 0, 0, 0)


def test_a_change_made_after_the_import_stays_and_the_import_reads_as_partly_undone(site):
    client, _, uid, _ = site
    batch = published(uid, weigh("2026-12-13", 80), weigh("2026-12-14", 80.2))
    edited = entry_ids(uid, batch)[0]
    ok(services.edit_entry(uid, "bodyweight", edited, {"kg": 79.5, "revision": 1}, "web"))
    asked = client.get(f"{PAGE}?batch={batch}&undo=1").text
    assert re.search(r'Goes</th>\s*<td class="num">1</td>', asked)
    assert re.search(r'Stays</th>\s*<td class="num">1</td>', asked) and "Changed since the import" in asked
    after = flat(client.get(undo_post(client, batch, code_of(asked)).headers["location"]).text)
    assert "Partly undone" in after and "1 entry was taken back. 1 kept as it was" in after
    assert live(store.Weight, uid) == 1


def test_what_the_import_took_the_place_of_comes_back(site):
    client, _, uid, _ = site
    imported(uid, weigh("2026-12-14", 80))
    batch = staged(uid, weigh("2026-12-14", 82))
    ok(import_file.choose(uid, batch, shown(uid, batch)["version"], "day", "2026-12-14", "bodyweight", "file"))
    ok(yes(uid, batch))
    view = flat(client.get(f"{PAGE}?batch={batch}").text)
    assert "By your choice it took the place of 1 of your entry on days Spotter already had." in view
    asked = client.get(f"{PAGE}?batch={batch}&undo=1").text
    assert re.search(r'Comes back</th>\s*<td class="num">1</td>', asked) and "80 kg" in asked
    client.get(undo_post(client, batch, code_of(asked)).headers["location"])
    with db.new_session() as s:
        kgs = s.scalars(select(store.Weight.kg).where(store.Weight.user_id == uid, store.Weight.deleted_at.is_(None)))
        assert [float(k) for k in kgs] == [80.0]


def test_an_undone_import_cannot_be_undone_twice(site):
    client, _, uid, _ = site
    batch = published(uid, weigh("2026-12-14", 80))
    code = code_of(client.get(f"{PAGE}?batch={batch}&undo=1").text)
    assert undo_post(client, batch, code).status_code == 303
    again = client.get(f"{PAGE}?batch={batch}&undo=1").text
    assert 'value="undo"' not in again and "Undo this import" not in again and "undone once" in again
    second = undo_post(client, batch, code)
    assert second.status_code == 400 and "nothing to undo" in second.text
    assert count(import_store.Undo, uid) == 1


def test_an_undo_post_without_the_forms_token_changes_nothing(site):
    client, _, uid, _ = site
    batch = published(uid, weigh("2026-12-14", 80))
    code = code_of(client.get(f"{PAGE}?batch={batch}&undo=1").text)
    r = client.post(PAGE, data={"action": "undo", "batch": str(batch), "code": code})
    assert r.status_code == 403 and live(store.Weight, uid) == 1 and count(import_store.Undo, uid) == 0


def test_another_accounts_import_answers_the_same_404_as_a_missing_one(site, make_user):
    """Their batch id, a missing id and a malformed one: the same 404 page on the batch's view, its undo step and the
    undo's post, even with their own valid code; nothing of theirs changes."""
    client, _, uid, _ = site
    other = make_user(time_zone="UTC").id
    theirs = published(other, weigh("2026-12-14", 77.7))
    their_code = ok(import_undo.preview(other, theirs))["code"]
    published(uid, weigh("2026-12-14", 80))
    answers = []
    for batch in (str(theirs), "999999999", "x1"):
        for r in (client.get(f"{PAGE}?batch={batch}"), client.get(f"{PAGE}?batch={batch}&undo=1"),
                  undo_post(client, batch, their_code)):
            assert r.status_code == 404, (batch, r.status_code)
            answers.append(re.sub(r'name="csrf_token" value="[^"]*"', "", r.text))
    assert len(set(answers)) == 1 and "77.7" not in answers[0]
    assert live(store.Weight, other) == 1 and count(import_store.Undo, other) == 0
    assert theirs not in [b["id"] for b in import_history.listing(uid)]


# ---------------------------------------------------------------- the counts reconcile, and every line has its day

def three_foods(on) -> dict:
    return {"kind": "food_entry", "date": on, "entries": [
        {"description": name, "kcal": kcal, "meal": "lunch"} for name, kcal in (("Rice", 300), ("Dal", 200), ("Curd", 90))]}


def test_a_food_imports_rows_and_entries_reconcile_on_the_preview_the_result_and_its_undo(site):
    """2 days of food of 3 foods each, a weigh-in and a run: 4 rows, 8 entries. The preview, the result and the undo
    each say which they count, and the numbers add up across them."""
    client, _, uid, _ = site
    batch = staged(uid, three_foods("2026-12-12"), three_foods("2026-12-13"), weigh("2026-12-13", 80),
                   run("2026-12-13"))
    preview = flat(client.get(f"{PAGE}?batch={batch}").text)
    assert re.search(r'Ready</th> <td class="num">4</td>', preview)
    assert "These 4 rows hold 8 entries: a row of food holds one entry for each food." in preview
    assert "Yes, import 8 entries" in preview
    ok(yes(uid, batch))
    view = flat(client.get(f"{PAGE}?batch={batch}").text)
    assert "4 rows were written, as 8 entries." in view
    assert "1 weigh-in, 1 cardio entry, 6 food entries from 2 rows of food." in view
    asked = flat(client.get(f"{PAGE}?batch={batch}&undo=1").text)
    assert re.search(r'Goes</th> <td class="num">8</td>', asked)
    assert "1 weigh-in, 1 cardio entry, 6 food entries." in asked
    assert [b["kinds"] for b in import_history.listing(uid)] == ["1 weigh-in, 1 cardio entry, 6 food entries"]


def test_a_measurement_and_a_food_entry_in_the_undo_list_carry_their_day(site):
    client, _, uid, _ = site
    published(uid, waist("2026-12-14", 84), food("2026-12-14"))
    batch = import_history.listing(uid)[0]["id"]
    asked = flat(client.get(f"{PAGE}?batch={batch}&undo=1").text)
    with db.new_session() as s:
        on = formatting.day(date(2026, 12, 14), users.today_for(s.get(User, uid)))
    assert f"<li>Waist 84 cm on {on}.</li>" in asked
    assert f"<li>Lunch on {on}: Rice, 500 kcal.</li>" in asked


# ---------------------------------------------------------------- unknown file shapes

HEADERS = ["Day", "Body Weight (kg)", "Mood  Note"]
SHAPE = {"file_kind": "csv", "headers": HEADERS, "kind": "body", "fields": ["date", "weight", "skip"],
         "date_format": "iso"}


def with_shapes(*rows, shapes) -> str:
    """The rows field as the page's script posts it, with the shapes of the files it did not recognise."""
    return json.dumps({"rows": list(rows), "units": UNITS, "source": None, "left_out": [], "mappings": [],
                       "shapes": shapes}, separators=(",", ":"))


def shaped(uid, on="2026-12-14", shape=None) -> int:
    data, why = import_file.posted(with_shapes(weigh(on, 80), shapes=[shape or SHAPE]))
    assert why is None, why
    return ok(import_file.stage(uid, data))["batch"]


def seen_rows() -> list[tuple]:
    with db.new_session() as s:
        return [(r.user_id, r.fingerprint, r.times) for r in s.scalars(select(import_store.ShapeSeen)
                                                                       .order_by(import_store.ShapeSeen.id))]


def readable() -> list:
    with db.new_session() as s:
        return list(s.scalars(select(import_store.Shape)))


def dumped(model) -> str:
    """Every column of every row of a table, as text."""
    with db.new_session() as s:
        return json.dumps([[getattr(r, c.key) for c in model.__table__.columns] for r in s.scalars(select(model))],
                          default=str)


def test_a_fingerprint_is_the_file_kind_and_the_normalised_sorted_names():
    mark = import_shapes.fingerprint("csv", HEADERS)
    assert mark == import_shapes.fingerprint("csv", ["mood note", " body weight (KG)", "DAY"])
    assert mark != import_shapes.fingerprint("json", HEADERS)
    assert mark != import_shapes.fingerprint("csv", HEADERS + ["Day"])  # a repeated name is a different shape
    assert import_shapes.columns(HEADERS) == ["body weight (kg)", "day", "mood note"] and len(mark) == 64


def test_below_3_accounts_a_shape_is_a_hash_and_counts_only(person, make_user):
    other = make_user(time_zone="UTC").id
    shaped(person)
    shaped(person, "2026-12-15")  # the same account again: one row, counted twice
    shaped(other)
    mark = import_shapes.fingerprint("csv", HEADERS)
    assert sorted(seen_rows()) == sorted([(person, mark, 2), (other, mark, 1)]) and readable() == []
    text = dumped(import_store.ShapeSeen).casefold()
    assert all(name not in text for name in ("body weight", "mood", "day"))


def test_from_the_third_account_the_names_and_the_mapping_are_kept(person, make_user):
    others = [make_user(time_zone="UTC").id for _ in range(2)]
    for uid in (person, *others):
        shaped(uid)
    [shape] = readable()
    assert shape.file_kind == "csv" and json.loads(shape.columns) == ["body weight (kg)", "day", "mood note"]
    assert json.loads(shape.mapping) == {"kind": "body", "date_format": "iso", "fields": [
        ["day", "date"], ["body weight (kg)", "weight"], ["mood note", "skip"]]}
    assert "80" not in shape.columns + shape.mapping
    listed = import_shapes.listing()
    assert [(x["accounts"], x["times"], x["columns"]) for x in listed] == [(3, 3, json.loads(shape.columns))]


def test_a_shape_with_anything_but_names_and_fields_is_dropped_and_a_value_never_kept(person):
    for bad in ({**SHAPE, "rows": [["2026-12-14", "80"]]}, {**SHAPE, "name": "my-export.csv"},
                {**SHAPE, "file_kind": "xlsx"}, {**SHAPE, "fields": ["date"]}, {**SHAPE, "fields": ["date", "80 kg", "x"]}):
        data, why = import_file.posted(with_shapes(weigh("2026-12-14", 80), shapes=[bad]))
        assert why is None and data["shapes"] == [], bad
    assert import_file.posted(json.dumps({"rows": [weigh("2026-12-14", 80)], "shapes": "x"}))[0] is None


def test_a_shape_is_counted_only_once_a_preview_is_made_and_never_for_pasted_rows(person):
    data, _ = import_file.posted(json.dumps({"rows": [weigh("2026-12-14", 80)], "units": {}, "shapes": [SHAPE]}))
    assert "error" in import_file.stage(person, data) and seen_rows() == []  # no unit: no preview, nothing counted
    data, _ = import_file.pasted("kind,date,weight\nbodyweight,2026-12-14,80\n", {"weight_unit": "kg"})
    ok(import_file.stage(person, data))
    assert data["shapes"] == [] and seen_rows() == []
    shaped(person)
    assert len(seen_rows()) == 1


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_off_the_folded_surface_nothing_is_counted(mixed):
    _, _, uid = mixed
    with db.session_scope() as s:
        import_shapes.record(s, uid, [import_file._shape(SHAPE)], db.utcnow())
    assert seen_rows() == []


def test_erasure_takes_the_accounts_part_and_the_names_once_under_3_accounts(person, make_user):
    others = [make_user(time_zone="UTC").id for _ in range(3)]
    for uid in (person, *others):
        shaped(uid)
    ok(account.purge(others[0]))
    assert len(seen_rows()) == 3 and len(readable()) == 1  # 3 accounts left: kept
    ok(account.delete_account(others[1]))
    assert len(seen_rows()) == 2 and readable() == []  # 2 left: the names go
    shaped(others[2], "2026-12-15")
    assert readable() == []  # the same 2 accounts again: still a hash
    rows = ok(account.purge(person))["rows"]
    assert rows["import_shape_seen"] == 1 and count(import_store.ShapeSeen, person) == 0


def test_the_export_carries_nothing_of_the_shapes(person, make_user):
    for uid in (person, make_user(time_zone="UTC").id, make_user(time_zone="UTC").id):
        shaped(uid)
    files = ok(export.export_data(person))["files"]
    text = json.dumps({k: v if isinstance(v, str) else v.decode() for k, v in files.items()}).casefold()
    assert import_shapes.fingerprint("csv", HEADERS) not in text and "mood note" not in text and "mood  note" not in text


def test_the_owner_page_lists_shapes_from_3_accounts_with_counts_and_to_the_owner_alone(switched, web_client,
                                                                                         make_user):
    options, _ = switched
    owner = web_client(**options, owner_user_id="user_01WEB")
    sign_in(owner)
    others = [make_user(time_zone="UTC").id for _ in range(3)]
    shaped(others[0])
    shaped(others[1])
    page = owner.get("/owner/accounts").text
    assert "Files the import page did not recognise" in page and "None yet." in page and "mood note" not in page
    shaped(others[2])
    shaped(others[2], "2026-12-15")
    page = owner.get("/owner/accounts").text
    row = re.search(r"<tr><td class=\"lead wide-cell\">body weight \(kg\), day, mood note</td>.*?</tr>", page, re.S)
    assert row and "body: day as date, body weight (kg) as weight" in row.group(0)
    assert re.findall(r'<td class="num" data-label="(?:Accounts|Previews)">(\d+)</td>', row.group(0)) == ["3", "4"]
    stranger = web_client(**options)
    sign_in(stranger)
    assert stranger.get("/owner/accounts").status_code == 404


# ---------------------------------------------------------------- the model slot, built and off

MARKED = ("date,Lift Name,Load,Comment\n"
          "2026-12-01,QXMARK Squat,100,QXSECRET note one\n"
          "2026-12-02,QXMARK Bench,72.5,\n"
          "03/12/2026,QXMARK Row,,QXSECRET two\n")


def test_the_slots_input_holds_counts_and_names_never_a_value():
    rows = list(csv.reader(io.StringIO(MARKED)))
    shapes = import_guess.column_shapes(rows[0], rows[1:])
    assert shapes == [{"name": "date", "date": 3, "number": 0, "text": 0, "empty": 0},
                      {"name": "Lift Name", "date": 0, "number": 0, "text": 3, "empty": 0},
                      {"name": "Load", "date": 0, "number": 2, "text": 0, "empty": 1},
                      {"name": "Comment", "date": 0, "number": 0, "text": 2, "empty": 1}]
    text = json.dumps(shapes)
    assert all(marker not in text for marker in ("QXMARK", "QXSECRET", "100", "72.5", "2026-12-01"))
    assert import_guess.propose(shapes) == {"available": False, "reason": "not_available"}
    for bad in ([{**shapes[0], "values": ["QXMARK Squat"]}], [{**shapes[0], "date": "3"}], [], "x",
                [{"name": "date", "date": True, "number": 0, "text": 0, "empty": 0}]):
        assert import_guess.propose(bad) == {"available": False, "reason": "not_column_shapes"}, bad


def test_the_slot_is_off_reads_no_variable_and_on_would_change_nothing(switched):
    assert config.Settings.__dataclass_fields__["import_model"].default is False
    assert config.load_settings({}).import_model is False
    assert config.load_settings({"SPOTTER_IMPORT_MODEL": "1", "IMPORT_MODEL": "1"}).import_model is False
    options, _ = switched
    config.use_settings(settings(**options, import_model=True))
    assert import_guess.propose([{"name": "a", "date": 1, "number": 0, "text": 0, "empty": 0}])["available"] is False


def test_the_slot_has_no_network_code_and_nothing_calls_it():
    source = (ROOT / "app" / "services" / "import_guess.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import|from)\s+(urllib|http|socket|requests|httpx|anthropic|ssl)\b", source, re.M)
    uses = re.compile(r"import_guess\.\w+\(|^\s*from app\.services import [^\n]*\bimport_guess\b|"
                      r"^\s*import app\.services\.import_guess", re.M)
    assert [p.name for p in (ROOT / "app").rglob("*.py") if uses.search(p.read_text(encoding="utf-8"))] == []
    script = (ROOT / "app" / "static" / "import.js").read_text(encoding="utf-8")
    assert "propose" not in script and "fetch(" not in script and "XMLHttpRequest" not in script


@pytest.mark.parametrize("on", [False, True])
def test_the_page_shows_no_button_for_the_model(switched, web_client, on):
    options, _ = switched
    client = web_client(**options, import_model=on)
    sign_in(client)
    assert "error" not in services.update_settings(next(iter(_user_ids())), {"time_zone": "UTC"}, "web")
    page = client.get(PAGE).text
    buttons = re.findall(r"<button[^>]*>(.*?)</button>", page, re.S)
    assert [b.strip() for b in buttons] == ["Sign out", "Preview"] and "model" not in page.casefold()


def _user_ids():
    from app.models import User
    with db.new_session() as s:
        return list(s.scalars(select(User.id)))


# ---------------------------------------------------------------- the export: manifest and the batch record

def read_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def test_the_export_has_a_manifest_and_the_record_of_imports_and_the_readme_names_both(person):
    first = published(person, weigh("2026-12-10", 80), run("2026-12-11"), source="hevy")
    second = published(person, weigh("2026-12-12", 80.4), weigh("2026-12-13", 80.6))
    edited = entry_ids(person, second)[0]
    ok(services.edit_entry(person, "bodyweight", edited, {"kg": 79.5, "revision": 1}, "web"))
    undone(person, second)
    third = published(person, weigh("2026-12-14", 81))
    undone(person, third)
    waiting = staged(person, weigh("2026-12-15", 77.7))
    out = ok(export.export_data(person))
    files, rows = out["files"], out["rows"]
    assert list(files)[-1] == "manifest.csv"
    manifest = read_csv(files["manifest.csv"])
    assert {m["format_version"] for m in manifest} == {"2"}
    assert [m["file"] for m in manifest] == [n for n in files if n != "manifest.csv"]
    assert all(m["rows"] == ("" if not m["file"].endswith(".csv") else str(rows[m["file"]])) for m in manifest)
    assert rows["manifest.csv"] == len(manifest) and "README.txt" in [m["file"] for m in manifest]
    record = read_csv(files["import_batches.csv"])
    batches = [(r["batch_id"], r["source"], r["state"], r["ready"]) for r in record if r["row"] == "batch"]
    assert batches == [(str(first), "hevy", "published", "2"), (str(second), "", "partly_undone", "2"),
                       (str(third), "", "undone", "1"), (str(waiting), "", "staged", "1")]
    made = [(r["batch_id"], r["kind"], r["entry_id"], r["outcome"]) for r in record if r["row"] == "item"]
    assert made == [(str(b), kind, str(entry), outcome) for b in (first, second, third)
                    for kind, entry, outcome, *_ in items_of(person, b)]
    text = files["import_batches.csv"]
    with db.new_session() as s:
        secrets = [x for b in s.scalars(select(import_store.Batch).where(import_store.Batch.user_id == person))
                   for x in (b.proposal, b.source_digest) if x]
    assert secrets and not any(x in text for x in secrets) and "77.7" not in text
    assert ok(import_undo.preview(person, first))["code"] not in text
    readme = files["README.txt"]
    assert "import_batches.csv" in readme and "manifest.csv" in readme
    assert rows["import_batches.csv"] == len(record)


def items_of(uid, batch) -> list[tuple]:
    with db.new_session() as s:
        return [(i.kind, i.entry_id, i.outcome) for i in s.scalars(select(import_store.Item).where(
            import_store.Item.user_id == uid, import_store.Item.batch_id == batch).order_by(import_store.Item.id))]


def test_the_streamed_export_writes_the_same_files_with_the_manifest_last(person, tmp_path):
    published(person, weigh("2026-12-10", 80))
    whole = ok(export.export_data(person))
    sink = tmp_path / "out.zip"
    token = export.SINK.set(sink)
    try:
        streamed = ok(export.export_data(person))
    finally:
        export.SINK.reset(token)
    with zipfile.ZipFile(sink) as z:
        names = z.namelist()
        assert names[-1] == "manifest.csv" and names == list(whole["files"])
        for name in ("manifest.csv", "import_batches.csv"):
            assert z.read(name).decode("utf-8") == whole["files"][name]
    assert streamed["rows"] == whole["rows"]


def test_the_export_and_the_page_know_the_same_newest_format():
    script = (ROOT / "app" / "static" / "import.js").read_text(encoding="utf-8")
    assert re.search(r"var EXPORT_FORMAT = (\d+);", script).group(1) == str(export.FORMAT_VERSION) == "2"


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_off_the_folded_surface_the_export_has_no_manifest_and_no_record_of_imports(mixed):
    _, _, uid = mixed
    files = ok(export.export_data(uid))["files"]
    assert "manifest.csv" not in files and "import_batches.csv" not in files and "manifest" not in files["README.txt"]


def test_erasure_takes_the_undo_record(person):
    undone(person, published(person, weigh("2026-12-14", 80)))
    assert count(import_store.Undo, person) == 1
    rows = ok(account.purge(person))["rows"]
    assert rows["import_undo"] == 1 and count(import_store.Undo, person) == 0


def test_migration_0032_builds_its_three_tables_and_comes_down_alone(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine, inspect

    from tests.conftest import alembic_config
    url = "sqlite:///" + (tmp_path / "m.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0032")
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            names = set(inspect(c).get_table_names())
            assert {"import_shape_seen", "import_shape", "import_undo"} <= names
            checks = {t: sorted(x["name"] for x in inspect(c).get_check_constraints(t))
                      for t in ("import_shape_seen", "import_shape", "import_undo")}
            assert checks == {"import_shape_seen": ["ck_import_shape_seen_fingerprint", "ck_import_shape_seen_seen",
                                                    "ck_import_shape_seen_times"],
                              "import_shape": ["ck_import_shape_file_kind", "ck_import_shape_fingerprint",
                                               "ck_import_shape_size"],
                              "import_undo": ["ck_import_undo_counts"]}
            assert [i["name"] for i in inspect(c).get_indexes("import_shape_seen")] == [
                "ix_import_shape_seen_fingerprint"]
        command.downgrade(cfg, "0031")
        with engine.connect() as c:
            assert not {"import_shape_seen", "import_shape", "import_undo"} & set(inspect(c).get_table_names())
            assert "import_batch" in inspect(c).get_table_names()
    finally:
        engine.dispose()
