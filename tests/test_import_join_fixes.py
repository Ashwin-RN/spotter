"""The P6 fix round's join, beside the "Hide it" ruling (test_import_join_hide.py): a plan's token bounded by its rows'
end as a small preview's is (one rule, import_file.token_hold); a row whose source id an earlier import wrote as another
kind says that kind in the chat answer (entry_kind); the import page's counts of rows in one unit, the file's rows,
once the page sent each row's lines (import_file.file_rows), from the preview to the published page; a refused row's
place kept beside its message, never parsed back out of it (imports.AT_KEY); and an undo's end (after_undo) once on
every path. Synthetic data only; no network; in-process clients only; the clock is the neighbours' frozen NOW."""

from datetime import timedelta
from types import SimpleNamespace

from app import db
from app.services import import_file, import_history, import_parts, imports
from tests.test_import_parts_fix_page import (  # noqa: F401 - fixtures
    batch_row, engine, own, own_state, parts, pressed, staged, token_end, undo_all, yes,
)
from tests.test_import_parts_page import run_of, text_of
from tests.test_rebirth_import_batch import imported, items, mcp, preview, waist, weigh
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

PAGE = "/settings/import"


# ---------------------------------------------------------------- the plan's token: the rows' end bounds it

def test_a_plan_bound_late_in_its_rows_life_gets_a_token_that_ends_with_them(person, switched, engine, parts):
    _, clock = switched
    batch = staged(person, [pressed("2026-12-10"), pressed("2026-12-11"), pressed("2026-12-12")])
    end = NOW + timedelta(hours=24)
    assert batch_row(person, batch).expires_at == end
    clock[0] = NOW + timedelta(hours=23, minutes=50)  # 10 minutes of the rows left, the token's hold is 30
    assert engine.check() == 1 and run_of(person, batch).state == "ready"
    assert token_end(person, batch) == end
    assert import_file.view(person, batch)["expires_at"] == end


def test_a_plan_bound_early_keeps_its_own_hold(person, engine, parts):
    batch = staged(person, [pressed("2026-12-10"), pressed("2026-12-11"), pressed("2026-12-12")])
    assert engine.check() == 1
    assert token_end(person, batch) == NOW + import_parts.TOKEN_HOLD


def test_the_one_rule_never_gives_a_token_past_its_rows_or_below_nothing():
    hold = timedelta(minutes=30)
    assert import_file.token_hold(SimpleNamespace(expires_at=NOW + timedelta(hours=2)), hold, NOW) == hold
    assert import_file.token_hold(SimpleNamespace(expires_at=NOW + timedelta(minutes=5)), hold, NOW) == timedelta(
        minutes=5)
    assert import_file.token_hold(SimpleNamespace(expires_at=NOW - timedelta(minutes=5)), hold, NOW) == timedelta(0)
    assert import_file.token_hold(SimpleNamespace(expires_at=None), hold, NOW) == hold


# ---------------------------------------------------------------- a source id written as another kind

def test_a_source_id_written_as_another_kind_says_that_kind_beside_its_entry(person):
    imported(person, weigh("2026-12-15", 80, {"id": "a1"}), source="hevy")
    [(kind, weight_id, *_)] = items(person)
    assert kind == "bodyweight"
    shown = ok(preview(person, {**waist("2026-12-15", 82), "source": {"id": "a1"}}, source="hevy"))
    assert shown["changed"] == [{"row": 1, "kind": "measurement", "date": "2026-12-15",
                                 "source": {"namespace": "hevy", "id": "a1"}, "entry_id": weight_id,
                                 "entry_kind": "bodyweight"}]


def test_entry_kind_passes_the_published_answer_schema(site):
    client, token, uid, _ = site
    imported(uid, weigh("2026-12-15", 80, {"id": "a1"}), source="hevy")
    out = mcp(client, token, {"rows": [{**waist("2026-12-15", 82), "source": {"id": "a1"}}], "weight_unit": "kg",
                              "length_unit": "cm", "source": "hevy", "dry_run": True})
    assert out["changed"][0]["entry_kind"] == "bodyweight" and out["changed"][0]["kind"] == "measurement"


# ---------------------------------------------------------------- the page's counts in one unit

REASON = "A row whose wt is not a number Spotter can read"


def session(on, *names) -> dict:
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": n, "weight": 100, "reps": 5} for n in names]}


def groups(view) -> dict:
    return {g["key"]: g["rows"] for g in view["groups"]}


def sheet(uid) -> int:
    """The shape of the rehearsal's own spreadsheet: 4 rows of the file, one left out for its weight (line 4), the
    other 3 (lines 2, 3 and 5) one session. The batch."""
    return staged(uid, [session("2026-09-13", "Back Squat", "Leg Press", "Bench Press")],
                  left_out=[{"reason": REASON, "rows": 1}],
                  left_lines=[{"reason": REASON, "lines": [4], "dates": ["2026-09-13"]}],
                  row_lines=[[[2, 3], [5, 5]]])


def test_a_session_made_of_three_rows_is_counted_as_three_rows_everywhere_on_the_preview(person):
    view = import_file.view(person, sheet(person))
    assert groups(view) == {"ready": 3, "duplicate": 0, "changed": 0, "held": 0, "left_out": 1, "invalid": 0}
    assert view["summary"].startswith("Preview, nothing written. 3 rows on ") and view["summary"].endswith(
        "Would write 1 lift session. The heaviest set is 100 kg."), view["summary"]
    ready = next(g for g in view["groups"] if g["key"] == "ready")
    assert ready["why"].endswith(" These 3 rows of the file make 1 entry: each session, weigh-in, measurement, cardio "
                                 "entry and food is one entry, however many rows of the file it was made from."), \
        ready["why"]
    assert view["writes"] == 1


def test_the_published_page_says_the_counts_its_preview_said(site):
    client, _, uid, _ = site
    batch = sheet(uid)
    yes(uid, batch)
    assert import_file.view(uid, batch)["counts"] == {"ready": 3, "duplicate": 0, "changed": 0, "held": 0,
                                                      "left_out": 1, "invalid": 0}
    said = text_of(client.get(f"{PAGE}?batch={batch}").text)
    assert ("3 rows were written, as 1 entry. 0 already there, 0 held on days Spotter already had, 0 changed, 0 "
            "refused, 1 left out.") in said, said


def test_one_line_that_makes_two_entries_is_one_row(person):
    batch = staged(person, [weigh("2026-12-10", 80), waist("2026-12-10", 82)], row_lines=[[[2, 2]], [[2, 2]]])
    view = import_file.view(person, batch)
    assert groups(view)["ready"] == 1
    assert view["summary"].startswith("Preview, nothing written. 1 row on "), view["summary"]
    ready = next(g for g in view["groups"] if g["key"] == "ready")
    assert " This row of the file makes 2 entries: " in ready["why"], ready["why"]


def test_a_food_file_whose_rows_are_its_foods_needs_no_line_on_entries(person):
    """Shaped like Lose It's export: 4 foods on 4 rows of the file, sent as 3 days of food."""
    def eaten(on, *foods):
        return {"kind": "food_entry", "date": on,
                "entries": [{"description": name, "kcal": kcal, "meal": "lunch"} for name, kcal in foods]}

    rows = [eaten("2026-09-01", ("Oatmeal", 320)), eaten("2026-09-02", ("Salad", 420)),
            eaten("2026-09-03", ("Soup", 250), ("Tea", 2))]
    batch = staged(person, rows, row_lines=[[[2, 2]], [[5, 5]], [[7, 7], [9, 9]]])
    view = import_file.view(person, batch)
    assert groups(view)["ready"] == 4
    assert view["summary"].startswith("Preview, nothing written. 4 rows from "), view["summary"]
    assert next(g for g in view["groups"] if g["key"] == "ready")["why"] == import_file.WHY["ready"]


def test_a_preview_whose_page_sent_no_lines_counts_rows_as_sent(person):
    batch = staged(person, [session("2026-09-13", "Back Squat", "Leg Press")])
    view = import_file.view(person, batch)
    assert groups(view)["ready"] == 1 and view["summary"].startswith("Preview, nothing written. 1 row on ")
    assert import_file.view(person, batch)["counts"]["ready"] == 1


def test_a_plan_checks_writes_and_says_its_rows_in_the_file_s_rows(person, engine, parts):
    rows = [session("2026-12-10", "Back Squat", "Leg Press"), session("2026-12-11", "Back Squat"),
            session("2026-12-12", "Back Squat", "Leg Press", "Bench Press")]
    batch = staged(person, rows, row_lines=[[[2, 3]], [[4, 4]], [[5, 7]]])
    checking = import_file.view(person, batch)
    assert checking["status"] == "checking" and checking["rows"] == 6
    assert checking["lines"][0] == "Checking your file: 6 rows. This page updates by itself."
    assert engine.check() == 1
    assert groups(import_file.view(person, batch))["ready"] == 6
    yes(person, batch)
    import_parts.run_until_idle()
    assert run_of(person, batch).state == "done"
    record = import_history.record(person, batch)
    assert record["rows"] == 6 and record["written"] == 3 and record["unwritten"] is None
    assert import_file.view(person, batch)["counts"]["ready"] == 6


def test_file_rows_counts_each_line_once():
    lines = [[[2, 3], [5, 5]], [[3, 4]], [], [[10, 20]], [[12, 12]]]
    assert import_file.file_rows(lines, [1]) == 3
    assert import_file.file_rows(lines, [1, 2]) == 4  # line 3 is in both
    assert import_file.file_rows(lines, [3]) == 1  # a row the page sent no lines for counts as one
    assert import_file.file_rows(lines, [4, 5, 5]) == 11
    assert import_file.file_rows(lines, []) == 0


# ---------------------------------------------------------------- a refusal's place, kept beside its message

def _refused():
    return [session("2026-12-10", "Back Squat", "Back Squat", "Back Squat"), weigh("2026-12-11", 80)]


def test_the_page_reads_a_refusal_s_place_never_its_sentence(person, monkeypatch):
    """The chat's words for a row's place may change: the page's line for it does not."""
    rows = _refused()
    rows[0]["sets"][1]["reps"] = -5
    monkeypatch.setattr(imports, "row_head", lambda n, item=None: f"Item {n}" + (f" ({item[0]} {item[1]})" if item
                                                                                   else ""))
    chat = preview(person, *rows)
    assert chat["failed"][0]["message"].startswith("Item 1 (set 2): "), chat["failed"][0]
    assert "at" not in chat["failed"][0]  # the place is the page's, never in an answer
    batch = staged(person, rows, row_lines=[[[10, 12]], [[13, 13]]])
    invalid = next(g for g in import_file.view(person, batch)["groups"] if g["key"] == "invalid")
    rest = chat["failed"][0]["message"].split(": ", 1)[1]
    assert invalid["examples"] == [f"Line 11: {rest}"], invalid["examples"]


def test_a_chat_refusal_is_said_as_before(person):
    rows = _refused()
    rows[0]["sets"][1]["reps"] = -5
    chat = preview(person, *rows)
    assert chat["failed"][0]["message"].startswith("Row 1, set 2: ") and "at" not in chat["failed"][0]


# ---------------------------------------------------------------- an undo's end, once on every path

class Spy:
    def __init__(self, monkeypatch):
        self.ends, self.cancels = 0, 0
        real_end, real_cancel = import_file.after_undo, import_file._undoes

        def after_undo(s, user_id, batch):
            self.ends += 1
            return real_end(s, user_id, batch)

        def undoes(s, user_id, batch):
            self.cancels += 1
            return real_cancel(s, user_id, batch)

        monkeypatch.setattr(import_file, "after_undo", after_undo)
        monkeypatch.setattr(import_file, "_undoes", undoes)


def test_an_inline_undo_ends_once(person, monkeypatch):
    batch = staged(person, [pressed("2026-12-10", name="Zorbo Row")], own=[own("Zorbo Row")])
    yes(person, batch)
    spy = Spy(monkeypatch)
    ok(undo_all(person, batch))
    assert (spy.ends, spy.cancels) == (1, 0)


def test_an_undo_in_parts_ends_once_written_whole_or_stopped_part_way(person, engine, parts, monkeypatch):
    whole = staged(person, [pressed(f"2026-12-1{k}", name="Zorbo Row") for k in range(3)], own=[own("Zorbo Row")])
    assert engine.check() == 1
    yes(person, whole)
    import_parts.run_until_idle()
    spy = Spy(monkeypatch)
    ok(undo_all(person, whole))
    import_parts.run_until_idle()
    import_parts.run_until_idle()  # a turn more finds nothing left to end
    assert (spy.ends, spy.cancels) == (1, 0)
    part_way = staged(person, [pressed(f"2026-11-1{k}", name="Zorbo Fly") for k in range(5)], own=[own("Zorbo Fly")])
    assert engine.check() == 1
    yes(person, part_way)
    assert import_parts.run_once() and 0 < run_of(person, part_way).entries_written < 5
    ok(undo_all(person, part_way))
    import_parts.run_until_idle()
    assert (spy.ends, spy.cancels) == (2, 0)
    assert own_state(person) == {"Zorbo Row": True, "Zorbo Fly": True}


def test_a_stop_before_anything_is_written_ends_as_a_cancel_once(person, engine, parts, monkeypatch):
    batch = staged(person, [pressed(f"2026-12-1{k}", name="Zorbo Row") for k in range(3)], own=[own("Zorbo Row")])
    assert engine.check() == 1
    yes(person, batch)
    spy = Spy(monkeypatch)
    ok(undo_all(person, batch))
    import_parts.run_until_idle()
    assert (spy.ends, spy.cancels) == (0, 1)
    assert own_state(person) == {}
    with db.new_session() as s:
        assert import_parts.reserved(s, person) == set()
