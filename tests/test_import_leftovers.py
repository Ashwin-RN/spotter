"""Stage 10, the import's two leftovers. Counting: every count of rows on the import page and in import_batches.csv is
of the file's own rows, by the lines the page sends (row_lines, row_files, line_sets), and one that cannot be known
says it is not exact. Stones: a weight in stones and pounds has one reader (imports.read_stones), which reads or
refuses and never takes a stones value as pounds. Synthetic data only; no network; in-process clients only; the clock
is the neighbours' frozen NOW."""

import json
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import db, fitness_store
from app import weight_store as store
from app.models import Exercise
from app.services import export, exercises_own, import_file, import_history, import_parts, imports
from tests.test_import_parts_fix_page import (  # noqa: F401 - fixtures
    batch_row, data_of, engine, own, parts, pressed, send, sets_of, staged, undo_all, yes,
)
from tests.test_import_parts_page import run_of, text_of
from tests.test_rebirth_import_batch import food, imported, mcp, preview, run, waist, weigh
from tests.test_rebirth_import_p5 import read_csv
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

PAGE = "/settings/import"
NEW = "Zorbo Press"  # no exercise of Spotter's, and none of the person's own
LB = 0.45359237
FILE, NOT_EXACT, SENT = "rows of the file", "rows of the file, not exact", "rows as sent"
SAID = "These counts are not exact: some rows of the file may be counted twice or missed."


def a_set(name, kg=100, reps=5, times=1) -> dict:
    return {"exercise": name, "weight": kg, "reps": reps, **({"times": times} if times > 1 else {})}


def session(on, *sets) -> dict:
    return {"kind": "lift_session", "date": on, "sets": list(sets)}


def eaten(on, *foods) -> dict:
    return {"kind": "food_entry", "date": on, "entries": [
        {"description": name, "kcal": kcal, "meal": "lunch"} for name, kcal in foods]}


def groups(view) -> dict:
    return {g["key"]: g["rows"] for g in view["groups"]}


def unknown(uid, rows, **lines) -> list[tuple]:
    """(name, rows, whole) of each name the preview of this send does not know."""
    view = import_file.view(uid, staged(uid, rows, **lines))
    return [(n["name"], n["rows"], bool(n.get("whole"))) for n in view["unknown"]]


def exported(uid) -> dict:
    """{batch id: its row of import_batches.csv}."""
    files = ok(export.export_data(uid))["files"]
    return {int(r["batch_id"]): r for r in read_csv(files["import_batches.csv"]) if r["row"] == "batch"}


def six(row) -> dict:
    return {k: int(row[k]) for k in ("ready", "duplicate", "changed", "held", "left_out", "invalid")}


def shown(client, batch) -> str:
    return text_of(client.get(f"{PAGE}?batch={batch}").text)


# ---------------------------------------------------------------- a name Spotter does not know: the lines that hold it

def test_a_name_on_one_line_of_three_is_one_row(person):
    rows = [session("2026-12-10", a_set("Back Squat"), a_set(NEW), a_set("Bench Press"))]
    assert unknown(person, rows, row_lines=[[[2, 4]]], line_sets=[]) == [(NEW, 1, False)]


def test_a_name_on_every_line_is_every_row(person):
    rows = [session("2026-12-10", a_set(NEW, 50), a_set(NEW, 55), a_set(NEW, 60))]
    assert unknown(person, rows, row_lines=[[[2, 2], [5, 5], [9, 9]]], line_sets=[]) == [(NEW, 3, False)]


def test_equal_sets_joined_into_one_item_keep_their_lines(person):
    rows = [session("2026-12-10", a_set(NEW, times=3), a_set("Back Squat"))]
    assert unknown(person, rows, row_lines=[[[2, 5]]], line_sets=[]) == [(NEW, 3, False)]


def test_a_sets_column_is_the_lines_never_the_sets(person):
    rows = [session("2026-12-10", a_set("Back Squat", times=4), a_set(NEW, times=3), a_set(NEW, 60))]
    assert unknown(person, rows, row_lines=[[[2, 4]]], line_sets=[[1, [4, 3, 1]]]) == [(NEW, 2, False)]


def test_one_line_of_twenty_five_sets_sent_as_two_items_is_one_row(person):
    rows = [session("2026-12-10", a_set(NEW, times=20), a_set(NEW, times=5), a_set("Back Squat"))]
    assert unknown(person, rows, row_lines=[[[2, 3]]], line_sets=[[1, [25, 1]]]) == [(NEW, 1, False)]


def test_a_name_in_two_sessions_is_its_lines_in_both(person):
    rows = [session("2026-12-10", a_set(NEW), a_set("Back Squat")),
            session("2026-12-11", a_set("Back Squat"), a_set(NEW, 60), a_set(NEW.upper(), 70))]
    assert unknown(person, rows, row_lines=[[[2, 3]], [[4, 6]]], line_sets=[]) == [(NEW, 3, False)]


def test_an_unknown_activity_is_its_cardio_rows(person):
    rows = [{**run("2026-12-10"), "exercise": "Zorbo Glide"}, {**run("2026-12-11"), "exercise": "Zorbo Glide"},
            run("2026-12-12")]
    assert unknown(person, rows, row_lines=[[[2, 2]], [[3, 3]], [[4, 4]]], line_sets=[]) == [("Zorbo Glide", 2, False)]


def test_where_the_lines_do_not_say_which_set_the_rows_are_said_as_the_entries_they_make(site):
    client, _, uid, _ = site
    rows = [session("2026-12-10", a_set("Back Squat", times=4), a_set(NEW, times=3), a_set(NEW, 60))]
    batch = staged(uid, rows, row_lines=[[[2, 4]]])  # 8 sets, 3 lines, and no word of which line made which
    [name] = import_file.view(uid, batch)["unknown"]
    assert (name["rows"], name["whole"]) == (3, True)
    said = shown(client, batch)
    assert f"{NEW}: in entries made from 3 rows of the file. Closest: " in said, said


def test_a_send_with_no_lines_says_its_names_as_sent(person):
    rows = [session("2026-12-10", a_set(NEW), a_set("Back Squat")), session("2026-12-11", a_set(NEW))]
    assert unknown(person, rows) == [(NEW, 2, False)]


def test_the_chat_s_unknown_names_are_as_they_were(person):
    out = preview(person, session("2026-12-10", a_set(NEW), a_set("Back Squat")), session("2026-12-11", a_set(NEW)))
    [name] = out["unknown_names"]
    assert set(name) == {"name", "kind", "rows", "closest"} and (name["name"], name["kind"], name["rows"]) == (
        NEW, "lift", 2)


# ---------------------------------------------------------------- the 2 new fields of a send

TWO = [weigh("2026-12-10", 80), session("2026-12-11", a_set("Back Squat", times=3), a_set("Bench Press"))]
LINES = {"row_lines": [[[2, 2]], [[3, 4]]]}
MANY = [[k, k] for k in range(1, 101, 2)]  # 50 runs, all a row keeps


def test_posted_keeps_both_fields_beside_row_lines():
    data = data_of(send(TWO, **LINES, row_files=[0, 1], line_sets=[[2, [3, 1]]]))
    assert data["row_files"] == [0, 1] and data["line_sets"] == [[2, [3, 1]]]
    assert data_of(send(TWO, **LINES, line_sets=[]))["line_sets"] == []
    assert not {"row_files", "line_sets"} & set(data_of(send(TWO, **LINES)))


def test_a_session_past_fifty_runs_says_its_true_number_of_lines():
    long = [session("2026-12-11", *(a_set("Back Squat", 100 + k) for k in range(60)))]
    assert data_of(send(long, row_lines=[MANY], line_sets=[[1, [1] * 60]]))["line_sets"] == [[1, [1] * 60]]


BAD = {
    "files with no lines": {"row_files": [0, 1]},
    "sets with no lines": {"line_sets": []},
    "files not a list": {**LINES, "row_files": "01"},
    "a file missing": {**LINES, "row_files": [0]},
    "a file as text": {**LINES, "row_files": [0, "1"]},
    "a file as true": {**LINES, "row_files": [0, True]},
    "a file below 0": {**LINES, "row_files": [0, -1]},
    "a file past 999": {**LINES, "row_files": [0, 1000]},
    "sets not a list": {**LINES, "line_sets": {}},
    "sets as nothing": {**LINES, "line_sets": None},
    "an item of 3": {**LINES, "line_sets": [[2, [3, 1], 0]]},
    "a row twice": {**LINES, "line_sets": [[2, [3, 1]], [2, [3, 1]]]},
    "a row not there": {**LINES, "line_sets": [[3, [3, 1]]]},
    "row 0": {**LINES, "line_sets": [[0, [3, 1]]]},
    "a row as text": {**LINES, "line_sets": [["2", [3, 1]]]},
    "a weigh-in": {**LINES, "line_sets": [[1, [1]]]},
    "a line of no set": {**LINES, "line_sets": [[2, [4, 0]]]},
    "a line of 1,001": {**LINES, "line_sets": [[2, [1001, 1]]]},
    "a count as text": {**LINES, "line_sets": [[2, ["3", 1]]]},
    "a count as true": {**LINES, "line_sets": [[2, [3, True]]]},
    "another sum": {**LINES, "line_sets": [[2, [2, 1]]]},
    "fewer lines than its own": {**LINES, "line_sets": [[2, [4]]]},
    "more lines than its own": {**LINES, "line_sets": [[2, [2, 1, 1]]]},
}


@pytest.mark.parametrize("name", list(BAD))
def test_posted_refuses_either_field_in_another_shape(name):
    data, why = import_file.posted(send(TWO, **BAD[name]))
    assert data is None and why == "The rows could not be read. Pick the file again.", name


def test_the_same_rows_with_other_lines_are_another_preview(person):
    first = staged(person, TWO, **LINES)
    placed = staged(person, TWO, **LINES, line_sets=[[2, [3, 1]]])
    assert first != placed and staged(person, TWO, **LINES, line_sets=[[2, [3, 1]]]) == placed
    assert staged(person, TWO, **LINES, row_files=[0, 1], line_sets=[[2, [3, 1]]]) not in (first, placed)


# ---------------------------------------------------------------- 2 files that share line numbers

def test_two_files_that_share_line_numbers_count_each_row_once(site):
    client, _, uid, _ = site
    rows = [weigh("2026-12-10", 80), weigh("2026-12-11", 81), session("2026-12-10", a_set("Back Squat"),
                                                                    a_set("Bench Press"))]
    batch = staged(uid, rows, row_lines=[[[2, 2]], [[3, 3]], [[2, 3]]], row_files=[0, 0, 1], line_sets=[])
    view = import_file.view(uid, batch)
    assert groups(view)["ready"] == 4 and view["summary"].startswith("Preview, nothing written. 4 rows from ")
    assert "not_exact" not in view and SAID not in shown(client, batch)
    assert (six(exported(uid)[batch])["ready"], exported(uid)[batch]["counted_in"]) == (4, FILE)
    yes(uid, batch)
    assert "4 rows were written, as 3 entries." in shown(client, batch)
    assert import_file.view(uid, batch)["counts"]["ready"] == 4
    assert (six(exported(uid)[batch])["ready"], exported(uid)[batch]["counted_in"]) == (4, FILE)


def test_a_run_s_record_counts_two_files_rows_and_its_export_says_so_while_it_writes(person, engine, parts):
    rows = [weigh(f"2026-12-1{k}", 80 + k / 10) for k in range(3)] + [
        session(f"2026-12-1{k}", a_set("Back Squat"), a_set("Bench Press")) for k in range(3)]
    batch = staged(person, rows, row_lines=[[[2, 2]], [[3, 3]], [[4, 4]], [[2, 3]], [[4, 5]], [[6, 7]]],
                   row_files=[0, 0, 0, 1, 1, 1], line_sets=[])
    assert import_file.view(person, batch)["rows"] == 9  # while it is checked
    assert engine.check() == 1
    view = import_file.view(person, batch)
    assert groups(view)["ready"] == 9 and "not_exact" not in view
    yes(person, batch)
    assert import_parts.run_once() and run_of(person, batch).state == "writing"
    row = exported(person)[batch]
    assert (row["state"], six(row)["ready"], row["counted_in"]) == ("writing", 9, FILE)
    import_parts.run_until_idle()
    record = import_history.record(person, batch)
    assert (record["rows"], record["written"], record["unwritten"]) == (9, 6, None)
    assert six(exported(person)[batch])["ready"] == 9


# ---------------------------------------------------------------- more than 50 separate lines in one session

GAPS = list(range(2, 122, 2))  # 60 lines, none beside another


def long_session(names=("Back Squat",)):
    return session("2026-12-10", *(a_set(names[k % len(names)], 100 + k % 7 + k // 7) for k in range(60)))


@pytest.mark.parametrize("planned", [False, True])
def test_sixty_lines_with_gaps_count_sixty(site, engine, monkeypatch, planned):
    client, _, uid, _ = site
    if planned:
        monkeypatch.setattr(import_parts, "SMALL_ROWS", 0)
    batch = staged(uid, [long_session()], row_lines=[[[k, k] for k in GAPS[:50]]], line_sets=[[1, [1] * 60]])
    if planned:
        assert import_file.view(uid, batch)["rows"] == 60
        assert engine.check() == 1
    view = import_file.view(uid, batch)
    assert groups(view)["ready"] == 60 and view["summary"].startswith("Preview, nothing written. 60 rows on ")
    assert "60 rows" in shown(client, batch) and SAID not in shown(client, batch)
    yes(uid, batch)
    import_parts.run_until_idle()
    assert "60 rows were written, as 1 entry." in shown(client, batch)
    row = exported(uid)[batch]
    assert (six(row)["ready"], row["counted_in"]) == (60, FILE)


def test_a_name_on_lines_past_the_fifty_named_is_counted_still(person):
    names = [NEW if k in (1, 55, 59) else "Back Squat" for k in range(60)]
    rows = [session("2026-12-10", *(a_set(n, 100 + k) for k, n in enumerate(names)))]
    assert unknown(person, rows, row_lines=[[[k, k] for k in GAPS[:50]]], line_sets=[[1, [1] * 60]]) == [
        (NEW, 3, False)]


def test_a_refusal_never_names_a_line_that_did_not_make_its_set(person):
    """Line 2 made 25 sets, sent as 2 items; lines 3 and 4 made one item together: 3 items, 3 lines, and no item its
    own line but by what each line made."""
    rows = [session("2026-12-10", a_set("Back Squat", times=20), a_set("Back Squat", times=5),
                    {**a_set("Bench Press", times=2), "reps": -5})]
    lines = {"row_lines": [[[2, 4]]]}
    placed = import_file.view(person, staged(person, rows, **lines, line_sets=[[1, [25, 1, 1]]]))
    guessed = import_file.view(person, staged(person, rows, **lines))
    for view in (placed, guessed):
        [said] = next(g for g in view["groups"] if g["key"] == "invalid")["examples"]
        assert said.startswith("Lines 2 to 4, set 3: "), said
    one = [session("2026-12-10", a_set("Back Squat", times=4), {**a_set("Bench Press", times=3), "reps": -5})]
    view = import_file.view(person, staged(person, one, row_lines=[[[7, 7], [9, 9]]], line_sets=[[1, [4, 3]]]))
    [said] = next(g for g in view["groups"] if g["key"] == "invalid")["examples"]
    assert said.startswith("Line 9: "), said


# ---------------------------------------------------------------- the room page: a name's rows left out

def leave(uid, batch, *names):
    view = import_file.view(uid, batch)
    at = {n["name"]: n["at"] for n in view["waiting"]["names"]}
    ok(import_file.resolve(uid, batch, view["version"], {str(at[n]): ("leave", None) for n in names}))
    return import_file.view(uid, batch)


def lines_kept(uid, batch) -> tuple:
    page = json.loads(batch_row(uid, batch).page)
    return page["row_lines"], page["line_sets"]


@pytest.fixture
def full(monkeypatch):
    """Room for no exercise of the person's own: a send that keeps one waits."""
    monkeypatch.setattr(exercises_own, "CAP", 0)


def test_one_set_a_line_a_name_left_out_takes_its_lines_with_it(person, full):
    rows = [weigh("2026-12-09", 80), session("2026-12-10", a_set("Back Squat"), a_set(NEW), a_set("Bench Press"),
                                             a_set(NEW, 60))]
    batch = staged(person, rows, own=[own(NEW)], row_lines=[[[2, 2]], [[3, 6]]], line_sets=[])
    view = leave(person, batch, NEW)
    assert groups(view) == {"ready": 3, "duplicate": 0, "changed": 0, "held": 0, "left_out": 2, "invalid": 0}
    assert lines_kept(person, batch) == ([[[2, 2]], [[3, 3], [5, 5]]], [])
    assert "not_exact" not in view and exported(person)[batch]["counted_in"] == FILE


def test_a_sets_column_a_name_left_out_counts_lines_never_sets(person, full):
    rows = [session("2026-12-09", a_set(NEW, times=5)),
            session("2026-12-10", a_set("Back Squat", times=4), a_set(NEW, times=3), a_set("Bench Press", times=2))]
    batch = staged(person, rows, own=[own(NEW)], row_lines=[[[2, 2]], [[3, 4], [8, 8]]],
                   line_sets=[[1, [5]], [2, [4, 3, 2]]])
    view = leave(person, batch, NEW)
    assert groups(view) == {"ready": 2, "duplicate": 0, "changed": 0, "held": 0, "left_out": 2, "invalid": 0}
    assert lines_kept(person, batch) == ([[[3, 3], [8, 8]]], [[1, [4, 2]]])  # the row kept is row 1 now
    assert "not_exact" not in view and six(exported(person)[batch])["left_out"] == 2


@pytest.mark.parametrize("planned", [False, True])
def test_past_fifty_lines_a_name_left_out_takes_only_its_own(person, engine, full, monkeypatch, planned):
    if planned:
        monkeypatch.setattr(import_parts, "SMALL_ROWS", 0)
    batch = staged(person, [long_session(("Back Squat", NEW, "Bench Press"))], own=[own(NEW)],
                   row_lines=[[[k, k] for k in GAPS[:50]]], line_sets=[[1, [1] * 60]])
    if planned:
        assert engine.check() == 1
    view = import_file.view(person, batch)
    at = view["waiting"]["names"][0]["at"]
    ok(import_file.resolve(person, batch, view["version"], {str(at): ("leave", None)}))
    if planned:
        assert engine.check() == 1
    view = import_file.view(person, batch)
    assert (groups(view)["ready"], groups(view)["left_out"], view.get("not_exact")) == (40, 20, None)


def test_a_cardio_name_left_out_is_its_lines(person, full):
    rows = [{**run("2026-12-10"), "exercise": "Zorbo Glide"}, run("2026-12-11")]
    batch = staged(person, rows, own=[{**own("Zorbo Glide"), "kind": "cardio", "records": None}],
                   row_lines=[[[2, 2]], [[3, 3]]], line_sets=[])
    view = leave(person, batch, "Zorbo Glide")
    assert (groups(view)["ready"], groups(view)["left_out"], view.get("not_exact")) == (1, 1, None)


def test_lines_that_do_not_say_which_set_stay_and_the_counts_say_so(person, full):
    rows = [session("2026-12-10", a_set("Back Squat", times=4), a_set(NEW, times=3))]
    batch = staged(person, rows, own=[own(NEW)], row_lines=[[[2, 3]]])
    view = leave(person, batch, NEW)
    assert view["not_exact"] is True and exported(person)[batch]["counted_in"] == NOT_EXACT


# ---------------------------------------------------------------- counts that are not exact say so

def not_exact(client, uid, batch, ready) -> None:
    """The preview, the export, the published page and the export after it all say the counts are not exact."""
    assert import_file.view(uid, batch)["not_exact"] is True and SAID in shown(client, batch)
    row = exported(uid)[batch]
    assert (six(row)["ready"], row["counted_in"]) == (ready, NOT_EXACT)
    yes(uid, batch)
    assert import_file.view(uid, batch)["not_exact"] is True and SAID in shown(client, batch)
    assert exported(uid)[batch]["counted_in"] == NOT_EXACT


def test_a_page_that_does_not_say_what_each_line_made_is_not_exact(site):
    client, _, uid, _ = site
    not_exact(client, uid, staged(uid, [session("2026-12-10", a_set("Back Squat", times=3))], row_lines=[[[2, 2]]]), 1)


def test_a_day_of_food_partly_there_already_is_not_exact(site):
    client, _, uid, _ = site
    imported(uid, eaten("2026-12-10", ("Rice", 400)))
    rows = [eaten("2026-12-10", ("Rice", 400), ("Dal", 200)), weigh("2026-12-10", 80)]
    batch = staged(uid, rows, row_lines=[[[2, 3]], [[4, 4]]], line_sets=[])
    assert groups(import_file.view(uid, batch))["held"] == 2  # the Rice of line 2 is there already, never held
    not_exact(client, uid, batch, 1)


def test_a_day_of_food_partly_refused_is_not_exact(site):
    client, _, uid, _ = site
    rows = [eaten("2026-12-10", ("Rice", 400), ("Dal", -5))]
    not_exact(client, uid, staged(uid, rows, row_lines=[[[2, 3]]], line_sets=[]), 2)


def test_a_day_of_food_whole_is_exact(person):
    imported(person, eaten("2026-12-10", ("Rice", 400), ("Dal", 200)))
    rows = [eaten("2026-12-10", ("Rice", 400), ("Dal", 200)), eaten("2026-12-11", ("Rice", 410)),
            eaten("2026-12-12", ("Dal", -5))]
    view = import_file.view(person, staged(person, rows, row_lines=[[[2, 3]], [[4, 4]], [[5, 5]]], line_sets=[]))
    assert groups(view) == {"ready": 1, "duplicate": 2, "changed": 0, "held": 0, "left_out": 0, "invalid": 1}
    assert "not_exact" not in view


def test_a_row_whose_lines_the_page_does_not_give_is_not_exact(person):
    view = import_file.view(person, staged(person, [weigh("2026-12-10", 80), weigh("2026-12-11", 80.2)],
                                           row_lines=[[[2, 2]], []], line_sets=[]))
    assert groups(view)["ready"] == 2 and view["not_exact"] is True


@pytest.mark.parametrize("planned", [False, True])
def test_a_batch_bound_before_exact_was_kept_reads_as_not_exact(site, engine, monkeypatch, planned):
    client, _, uid, _ = site
    if planned:
        monkeypatch.setattr(import_parts, "SMALL_ROWS", 0)
    batch = staged(uid, [weigh("2026-12-10", 80)], row_lines=[[[2, 2]]], line_sets=[])
    if planned:
        assert engine.check() == 1
    yes(uid, batch)
    import_parts.run_until_idle()
    assert "not_exact" not in import_file.view(uid, batch)
    with db.session_scope() as s:  # as a batch from before it holds: file counts, and no word of exact
        row = s.merge(batch_row(uid, batch))
        row.page = json.dumps({k: v for k, v in json.loads(row.page).items()
                               if k in ("units", "source", "left_out", "row_lines", "file_counts")})
    assert import_file.view(uid, batch)["not_exact"] is True and SAID in shown(client, batch)
    assert exported(uid)[batch]["counted_in"] == NOT_EXACT


def test_a_stored_preview_from_before_exact_was_kept_says_not_exact(person, engine, monkeypatch):
    monkeypatch.setattr(import_parts, "SMALL_ROWS", 0)
    batch = staged(person, [weigh("2026-12-10", 80)], row_lines=[[[2, 2]]], line_sets=[])
    assert engine.check() == 1 and "not_exact" not in import_file.view(person, batch)
    with db.session_scope() as s:
        row = s.merge(batch_row(person, batch))
        row.page = json.dumps({k: v for k, v in json.loads(row.page).items() if k != "counts_exact"})
        found = s.merge(run_of(person, batch))
        found.preview = json.dumps({k: v for k, v in json.loads(found.preview).items() if k != "not_exact"})
    assert import_file.view(person, batch)["not_exact"] is True


# ---------------------------------------------------------------- the export: each kind of batch

def test_each_kind_of_batch_says_what_its_counts_count(site):
    client, _, uid, _ = site
    chat = imported(uid, weigh("2026-12-01", 80), weigh("2026-12-02", 80.2))["batch"]["id"]
    data, why = import_file.pasted("kind,date,weight\nbodyweight,2026-12-03,80.1\nbodyweight,2026-12-04,80.3\n",
                                   {"weight_unit": "kg", "distance_unit": "", "length_unit": ""})
    assert why is None, why
    pasted = ok(import_file.stage(uid, data))["batch"]
    before = staged(uid, [weigh("2026-12-05", 80)])  # a page from before it sent lines
    filed = staged(uid, [session("2026-12-06", a_set("Back Squat"), a_set("Bench Press"))],
                   left_out=[{"reason": "An empty row", "rows": 3}], row_lines=[[[2, 3]]], line_sets=[])
    undone = staged(uid, [session("2026-12-07", a_set("Back Squat"), a_set("Bench Press"))], row_lines=[[[2, 3]]],
                    line_sets=[])
    yes(uid, undone)
    ok(undo_all(uid, undone))
    rows = exported(uid)
    assert {b: (six(rows[b])["ready"], rows[b]["counted_in"]) for b in (chat, pasted, before, filed, undone)} == {
        chat: (2, SENT), pasted: (2, SENT), before: (1, SENT), filed: (2, FILE), undone: (2, FILE)}
    assert rows[undone]["state"] == "undone" and six(rows[filed])["left_out"] == 3
    assert SAID not in shown(client, pasted)  # counted as sent: exact in its own unit
    files = ok(export.export_data(uid))["files"]
    record = read_csv(files["import_batches.csv"])
    assert list(record[0])[-1] == "counted_in" and {r["counted_in"] for r in record if r["row"] == "item"} == {""}
    said = " ".join(files["README.txt"].split())
    assert ("counted_in says what they count: rows of the file (marked not exact where Spotter cannot be sure), or "
            "rows as sent where the file's rows were not kept. An import from chat has no file: its rows are the ones "
            "your assistant sent. left_out always counts the rows the import page left out.") in said
    assert {m["format_version"] for m in read_csv(files["manifest.csv"])} == {"2"}


def test_the_export_of_a_run_says_it_too(person, engine, parts):
    batch = staged(person, [pressed(f"2026-12-1{k}", name="Back Squat") for k in range(3)],
                   row_lines=[[[2, 2]], [[3, 3]], [[4, 4]]], line_sets=[])
    assert engine.check() == 1
    files = ok(export.export_data(person))["files"]
    assert exported(person)[batch]["state"] == "ready" and "counted_in says" in " ".join(files["README.txt"].split())


def test_a_mixed_surface_exports_no_record_of_imports(person, monkeypatch):
    from app import import_store
    staged(person, [weigh("2026-12-10", 80)], row_lines=[[[2, 2]]], line_sets=[])
    monkeypatch.setattr(import_store, "folded", lambda: False)
    files = ok(export.export_data(person))["files"]
    assert "import_batches.csv" not in files and "counted_in" not in files["README.txt"]


# ---------------------------------------------------------------- stones and pounds: one reader

@pytest.mark.parametrize("value, pounds", [
    (12, 168), ("12", 168), (12.0, 168), ("12 st", 168), ("12 stone", 168), ("12st", 168), ("12 st 4 lb", 172),
    ("12st 4", 172), ("12st4lb", 172), ("12 4", 172), ("12 4 lb", 172), ("12 stones 4 pounds", 172),
    (" 11 ST 6.5 LBS ", 160.5), ("0", 0), (0, 0), ("0 st 13.9 lb", 13.9)])
def test_a_stones_value_reads_as_its_pounds(value, pounds):
    assert imports.read_stones(value) == (pounds, None) and imports._pounds(value) == pounds


@pytest.mark.parametrize("value", [12.4, "12.4", "172 lb", "172lb", 1250, "1250", "12 st 14 lb", "12 14", "12.4 st",
                                   "-12", -12, "12-4", "12 st -1 lb", "twelve", "st", "12 kg", "4 lb", "12 st 4 kg",
                                   True, float("nan"), float("inf"), [12], {"st": 12}, "12 st4.5.6"])
def test_a_value_that_does_not_read_as_stones_and_pounds_is_refused_never_read_as_pounds(value):
    back, refusal = imports.read_stones(value, "Set 2")
    assert back is value and refusal["message"].startswith("Set 2: weight '"), refusal
    assert refusal["message"].endswith("' does not read as stones and pounds.")
    assert refusal["fix"] == "Write it as 12 st 4 lb, or send weight_unit st for stones with a decimal."
    assert imports._pounds(value) is value


@pytest.mark.parametrize("blank", [None, "", "  "])
def test_a_blank_weight_goes_back_for_the_field_s_own_check(blank):
    assert imports.read_stones(blank) == (blank, None)


def test_every_whole_stone_and_pound_reads_exactly():
    for stones in range(0, 40):
        for tenths in range(0, 140, 3):
            pounds = Decimal(tenths) / 10
            got, refusal = imports.read_stones(f"{stones} st {pounds} lb")
            assert refusal is None and Decimal(str(got)) == stones * 14 + pounds


UNIT = {"weight_unit": "st_lb"}


def kgs(uid) -> list[float]:
    with db.new_session() as s:
        return list(s.scalars(select(store.Weight.kg).where(store.Weight.user_id == uid, store.Weight.deleted_at.is_(
            None)).order_by(store.Weight.date)))


def held(uid) -> int:
    Session, _ = fitness_store.lifts()
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(Session).where(Session.user_id == uid)) + len(kgs(uid))


def in_chat(uid, rows):
    out = ok(imports.import_entries(uid, {"rows": rows, **UNIT, "dry_run": True}, "claude"))
    return out["failed"], out


def on_page(uid, rows):
    batch = staged(uid, rows, units=UNIT)
    view = import_file.view(uid, batch)
    return next(g for g in view["groups"] if g["key"] == "invalid")["examples"], view


def in_paste(uid, weight):
    data, why = import_file.pasted(f"kind,date,weight\nbodyweight,2026-12-10,{weight}\n",
                                   {**UNIT, "distance_unit": "", "length_unit": ""})
    assert why is None, why
    return import_file.view(uid, ok(import_file.stage(uid, data))["batch"])


GOOD = [(12, 168), ("12", 168), ("12st4lb", 172), ("12 st 4 lb", 172)]
WRONG = [12.4, "12.4", "172 lb", 1250]


@pytest.mark.parametrize("weight, pounds", GOOD)
def test_a_weigh_in_reads_alike_in_chat_on_the_page_and_pasted(person, weight, pounds):
    rows = [weigh("2026-12-10", weight)]
    failed, out = in_chat(person, rows)
    assert failed == [] and out["counts"]["bodyweight"]["written"] == 1
    if isinstance(weight, str):
        assert in_paste(person, weight)["writes"] == 1
    refused, view = on_page(person, rows)
    assert refused == [] and view["writes"] == 1 and "weights in stones and pounds." in view["units"]
    yes(person, view["batch"])
    assert kgs(person) == [pytest.approx(pounds * LB, abs=1e-9)]


@pytest.mark.parametrize("weight", WRONG)
def test_a_weigh_in_that_does_not_read_is_refused_and_nothing_is_written(person, weight):
    said = f"weight '{weight}' does not read as stones and pounds."
    [failed], out = in_chat(person, [weigh("2026-12-10", weight)])
    assert failed["message"] == f"Row 1: {said}" and out["counts"]["bodyweight"]["written"] == 0, failed
    [refused], view = on_page(person, [weigh("2026-12-10", weight)])
    assert refused == f"Row 1: {said}" and view["writes"] == 0
    assert in_paste(person, weight)["writes"] == 0
    assert held(person) == 0


def test_a_weigh_in_with_no_weight_says_so_in_its_own_words(person):
    [failed], _ = in_chat(person, [weigh("2026-12-10", "")])
    assert "weight is missing." in failed["message"] and "stones" not in failed["message"]


@pytest.mark.parametrize("weight, pounds", GOOD)
def test_a_set_reads_alike_in_chat_and_on_the_page(person, weight, pounds):
    rows = [session("2026-12-10", a_set("Back Squat", weight))]
    failed, _ = in_chat(person, rows)
    refused, view = on_page(person, rows)
    assert failed == [] and refused == []
    yes(person, view["batch"])
    [(_, _, kg)] = sets_of(person)
    assert kg == pytest.approx(pounds * LB, abs=0.006)


@pytest.mark.parametrize("weight", WRONG)
def test_a_set_that_does_not_read_is_refused_and_nothing_of_its_session_is_written(person, weight):
    rows = [session("2026-12-10", a_set("Back Squat", 7), a_set("Bench Press", weight))]
    said = f"weight '{weight}' does not read as stones and pounds."
    [failed], out = in_chat(person, rows)
    assert failed["message"] == f"Row 1, set 2: {said}" and out["counts"]["lift_session"]["written"] == 0, failed
    [refused], view = on_page(person, rows)
    assert refused == f"Row 1, set 2: {said}" and view["writes"] == 0 and held(person) == 0


def test_a_refused_weight_is_said_once_beside_the_set_s_other_fault(person):
    rows = [session("2026-12-10", {**a_set("Back Squat", "12.4"), "reps": -5})]
    [failed], _ = in_chat(person, rows)
    assert failed["message"].startswith("Row 1: 2 problems. ") and failed["message"].count("weight") == 1, failed
    assert failed["message"].count("does not read as stones and pounds.") == 1 and "reps" in failed["message"]
    [failed], _ = in_chat(person, [{**weigh("2026-12-10", "12.4"), "date": "not a day"}])
    assert failed["message"].count("weight") == 1 and failed["message"].startswith("Row 1: 2 problems. "), failed


def test_a_set_s_own_unit_is_read_on_the_page_only(person):
    rows = [session("2026-12-10", {**a_set("Back Squat", "12 st 4 lb"), "units": UNIT}, a_set("Bench Press", 60))]
    view = import_file.view(person, staged(person, rows, units={"weight_unit": "kg"}))
    assert view["writes"] == 1 and "weights in stones and pounds and kg." in view["units"], view["units"]


def test_stones_staged_and_written_are_there_when_staged_again(person):
    rows = [weigh("2026-12-10", "12 st 4 lb"), weigh("2026-12-11", "12"),
            session("2026-12-10", a_set("Back Squat", "15 st 10 lb"), a_set("Bench Press", "8"))]
    first = staged(person, rows, units=UNIT)
    assert import_file.view(person, first)["writes"] == 3
    yes(person, first)
    again = import_file.view(person, staged(person, rows, units=UNIT))
    assert again["writes"] == 0 and groups(again)["duplicate"] == 3


def test_the_units_line_names_stones_and_pounds_once():
    line = import_file._units_line
    assert line({"weight_unit": ["st", "st_lb"]}).startswith("Read as you chose: weights in stones and pounds. ")
    assert line({"weight_unit": ["st_lb", "st"]}).startswith("Read as you chose: weights in stones and pounds. ")
    assert line({"weight_unit": ["st"]}).startswith("Read as you chose: weights in stones. ")
    assert line({"weight_unit": ["st", "kg", "st_lb"]}).startswith(
        "Read as you chose: weights in stones and pounds and kg. ")


def test_a_chat_s_stones_go_through_the_published_function(site):
    client, token, uid, _ = site
    out = mcp(client, token, {"rows": [weigh("2026-12-10", 12.4)], **UNIT, "dry_run": True})
    [failed] = out["failed"]
    assert failed["message"] == "Row 1: weight '12.4' does not read as stones and pounds." and held(uid) == 0
    assert set(failed) == {"row", "kind", "date", "error", "message", "fix"}
