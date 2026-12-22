"""Weights in stones on the import page, in Chromium (docs/rebirth.md, the import's leftovers): the page sends every
stones cell as it is written, in st (a number of stones) or st_lb (stones and pounds as one text), and only the server
turns it into kg. Each file is synthetic, picked on the real page, and read back both ways: the posted body and the kg
the preview stored. Beside them, what the page says of how each row's lines were used: row_files when rows come from
several files, and line_sets, the sets each line of a session made."""

import json
import re
from pathlib import Path

import pytest

from app.services import import_file, imports

from .test_import_fix_lines import posted, problem_after_go
from .test_import_guess import field, warnings
from .test_import_p5 import zip_of
from .test_import_page import every_set, pick, send, staged_rows
from .test_stage9_formats import left_out, weigh_ins
from .test_stage9_review_probes import bodies, go, publish, said, unit

JS = (Path(__file__).parents[2] / "app" / "static" / "import.js").read_text(encoding="utf-8")
UNREAD = "A row whose stones and pounds do not read as one weight"
LB = 0.45359237
ST = 14 * LB


def by_day(header: str, *cells: str) -> bytes:
    """A weigh-in file: its names after Date, then one row a day from 2026-12-01."""
    return (f"Date,{header}\n" + "".join(f"2026-12-{d:02d},{c}\n" for d, c in enumerate(cells, 1))).encode()


def sent(page) -> list[tuple[str, str]]:
    return [(w, u) for _, w, u in weigh_ins(page)]


def stored(user_id: int) -> list[float]:
    """The kg of each weigh-in there, in date order, after the yes."""
    from sqlalchemy import select

    from app import db, import_store
    with db.new_session() as s:
        table = import_store.destinations()["bodyweight"]
        return [float(x) for x in s.scalars(select(table.kg).where(
            table.user_id == user_id, table.deleted_at.is_(None)).order_by(table.id))]


def imported(page, served) -> list[float]:
    assert go(page) is not None, said(page)
    assert publish(page)
    return stored(served.user_id)


# ---------------------------------------------------------------- a column in stones, and each way a cell writes it

@pytest.mark.parametrize("name", ["Stone", "st", "Weight (st)", "weight_st", "Weight Stones", "Bodyweight (stone)"])
def test_a_column_named_in_stones_is_a_weight_in_st_and_its_numbers_go_as_written(page, served, name):
    pick(page, "w.csv", by_day(name, "12", "12.5", "11.75"))
    assert field(page, 0, 1) == "weight"
    assert page.page.input_value("#unit-weight_unit") == "st"
    kg = imported(page, served)
    assert sent(page) == [("12", "st"), ("12.5", "st"), ("11.75", "st")]
    assert kg == pytest.approx([12 * ST, 12.5 * ST, 11.75 * ST], abs=0.006)


def test_a_goal_in_stones_is_never_taken_for_the_weight(page, served):
    pick(page, "w.csv", b"Date,Goal (st),Weight (st)\n2026-12-01,11,12\n2026-12-02,11,12\n")
    assert [field(page, 0, c) for c in range(3)] == ["date", "skip", "weight"]


@pytest.mark.parametrize("cell, pounds, in_unit", [
    ("12 st 4 lb", 172, "st_lb"), ("12st 4", 172, "st_lb"), ("12st4lb", 172, "st_lb"), ("12 stone 4 pounds", 172, "st_lb"),
    ("12 Stones 4.5 lbs", 172.5, "st_lb"), ("12 st 0 lb", 168, "st_lb"), ("12 st 13.8 lb", 181.8, "st_lb"),
    ("12 st", 168, "st"), ("12.5 stones", 175, "st"), ("12stone", 168, "st")])
def test_each_way_a_cell_writes_stones_is_sent_whole_and_stored_right(page, served, cell, pounds, in_unit):
    pick(page, "w.csv", by_day("Weight", cell, cell))
    assert page.page.input_value("#unit-weight_unit") == "st"
    kg = imported(page, served)
    number = re.match(r"[\d.]+", cell)[0]
    assert sent(page) == [(cell if in_unit == "st_lb" else number, in_unit)] * 2
    assert kg == pytest.approx([pounds * LB] * 2, abs=0.006)


@pytest.mark.parametrize("cell", ["12 st 14 lb", "12 st 20", "12st99lb"])
def test_pounds_of_14_or_more_leave_that_row_out_alone(page, served, cell):
    pick(page, "w.csv", by_day("Weight", "12 st 4 lb", cell, "12 st 6 lb"))
    assert go(page) is not None
    assert UNREAD in page.page.inner_text("main") and publish(page)
    kg = stored(served.user_id)
    assert sent(page) == [("12 st 4 lb", "st_lb"), ("12 st 6 lb", "st_lb")]
    assert left_out(page) == {UNREAD: 1}
    assert [x["lines"] for x in bodies(page)[-1]["left_lines"]] == [[3]]
    assert kg == pytest.approx([172 * LB, 174 * LB], abs=0.006)


def test_a_decimal_of_stones_is_said_as_it_is_read_and_a_whole_number_says_nothing(page, served):
    pick(page, "w.csv", by_day("Weight (st)", "12", "12.4", "12.5"))
    assert "Weight (st): 12.4 is read as 12.4 stones, not 12 stones 4 pounds." in warnings(page)
    pick(page, "w.csv", by_day("Weight (st)", "12", "12.0"))
    assert "is read as" not in warnings(page)


# ---------------------------------------------------------------- one weight in two columns

@pytest.mark.parametrize("header, cells", [
    ("Weight (st),Weight (lb)", ("12,4", "12,", "11,13.5")), ("Weight (lb),Weight (st)", ("4,12", ",12", "13.5,11")),
    ("Stone,Pounds", ("12,4", "12,", "11,13.5")), ("Pounds,Stones", ("4,12", ",12", "13.5,11")),
    ("weight_st,weight_lb", ("12,4", "12,", "11,13.5")), ("st,lb", ("12,4", "12,", "11,13.5"))])
def test_stones_and_the_pounds_beside_them_go_as_one_weight_in_either_order(page, served, header, cells):
    pick(page, "w.csv", by_day(header, *cells))
    assert sorted([field(page, 0, 1), field(page, 0, 2)]) == ["weight", "weight_lb"]
    kg = imported(page, served)
    assert sent(page) == [("12 st 4 lb", "st_lb"), ("12", "st"), ("11 st 13.5 lb", "st_lb")]
    assert kg == pytest.approx([172 * LB, 168 * LB, 167.5 * LB], abs=0.006)


def test_pounds_that_do_not_make_one_weight_with_the_stones_leave_their_row_out(page, served):
    """Pounds with no stones, stones with a part beside pounds, and 14 pounds: none is one weight, none is guessed."""
    pick(page, "w.csv", by_day("Stone,Pounds", "12,4", ",5", "12.5,3", "12,2", "11,9", "10,1"))
    assert [field(page, 0, 1), field(page, 0, 2)] == ["weight", "weight_lb"]
    assert go(page) is not None
    assert [w for w, _ in sent(page)] == ["12 st 4 lb", "12 st 2 lb", "11 st 9 lb", "10 st 1 lb"]
    assert left_out(page) == {UNREAD: 2}
    assert [x["lines"] for x in bodies(page)[-1]["left_lines"]] == [[3, 4]]


def test_stones_written_in_the_cells_take_the_pounds_beside_them_too(page, served):
    pick(page, "w.csv", by_day("Weight,Pounds", "12 st,4", "11 st,", "11 st,9"))
    assert [field(page, 0, 1), field(page, 0, 2)] == ["weight", "weight_lb"]
    assert go(page) is not None
    assert sent(page) == [("12 st 4 lb", "st_lb"), ("11", "st"), ("11 st 9 lb", "st_lb")]


def test_a_weight_in_kg_beside_stones_and_pounds_is_the_one_read(page, served):
    pick(page, "w.csv", by_day("Weight (kg),Stone,Pounds", "78,12,4", "77,12,2"))
    assert [field(page, 0, c) for c in (1, 2, 3)] == ["weight", "skip", "skip"]
    assert go(page) is not None and sent(page) == [("78", "kg"), ("77", "kg")]


def test_pounds_beside_a_row_whose_own_unit_is_not_stones_leave_it_out(page, served):
    pick(page, "w.csv", by_day("Weight (st),Pounds,Unit", "12,4,st", "80,4,kg", "80,,kg"))
    page.page.select_option("#field-0-3", "unit")
    assert go(page) is not None
    assert sent(page) == [("12 st 4 lb", "st_lb"), ("80", "kg")] and left_out(page) == {UNREAD: 1}


def test_a_column_of_whole_weights_in_pounds_beside_stones_is_not_their_pounds(page, served):
    pick(page, "w.csv", by_day("Weight (st),Weight (lb)", "12,168", "12.5,175", "11,154"))
    assert "weight_lb" not in [field(page, 0, 1), field(page, 0, 2)]
    kg = imported(page, served)
    assert kg == pytest.approx([168 * LB, 175 * LB, 154 * LB], abs=0.006)


def test_pounds_beside_stones_with_no_weight_in_stones_is_said_and_sends_nothing(page, served):
    pick(page, "w.csv", by_day("Weight (kg),Extra", "80,4", "81,5"))
    page.page.select_option("#field-0-2", "weight_lb")
    assert "Pounds beside stones needs a weight column in stones" in problem_after_go(page)
    assert bodies(page) == []


def test_a_sets_weight_in_two_columns_is_one_weight_too(page, served):
    pick(page, "l.csv", b"Date,Exercise,Weight (st),Weight (lb),Reps\n2026-12-10,Back Squat,10,2,5\n"
                        b"2026-12-10,Back Squat,10,,5\n2026-12-10,Back Squat,,3,5\n")
    assert [field(page, 0, c) for c in range(5)] == ["date", "exercise", "weight", "weight_lb", "reps"]
    batch = go(page)
    body = bodies(page)[-1]
    [row] = body["rows"]
    assert [(x["weight"], unit(body, row, "weight_unit", x)) for x in row["sets"]] == [("10 st 2 lb", "st_lb"), ("10", "st")]
    assert body["row_lines"] == [[[2, 3]]] and left_out(page) == {UNREAD: 1}
    assert batch is not None and publish(page)
    assert [float(x[4]) for x in every_set(served.user_id)] == pytest.approx([142 * LB, 140 * LB], abs=0.006)


# ---------------------------------------------------------------- stones beside other units

def test_stones_kg_and_lb_in_one_column_each_go_in_their_own_unit(page, served):
    pick(page, "w.csv", by_day("Weight", "12 st 4 lb", "78 kg", "172 lb", "12 st"))
    assert "stones" in warnings(page)
    kg = imported(page, served)
    assert sent(page) == [("12 st 4 lb", "st_lb"), ("78", "kg"), ("172", "lb"), ("12", "st")]
    assert kg == pytest.approx([172 * LB, 78, 172 * LB, 168 * LB], abs=0.006)


def test_one_session_of_stones_and_kg_names_each_sets_unit(page, served):
    pick(page, "l.csv", b"Date,Exercise,Weight,Reps\n2026-12-10,Back Squat,10 st 2 lb,5\n2026-12-10,Back Squat,60 kg,5\n"
                        b"2026-12-10,Back Squat,10 st,5\n")
    assert go(page) is not None and publish(page)
    assert [float(x[4]) for x in every_set(served.user_id)] == pytest.approx([142 * LB, 60, 140 * LB], abs=0.006)


@pytest.mark.parametrize("csv, fields", [
    (b"Date,Weight,Unit\n2026-12-10,12,st\n2026-12-11,80,kg\n2026-12-12,12.5,stone\n", ["weight", "unit"]),
    (b"Date,Metric,Unit,Amount\n2026-12-10,Weight,st,12\n2026-12-11,Weight,kg,80\n2026-12-12,Weight,stones,12.5\n",
     ["metric", "unit", "amount"])])
def test_a_unit_column_of_stones_is_read_on_each_row(page, served, csv, fields):
    pick(page, "w.csv", csv)
    page.page.select_option("#kind-0", "body")
    for col, name in enumerate(fields, 1):
        page.page.select_option(f"#field-0-{col}", name)
    if page.page.locator("#unit-weight_unit").count() and not page.page.input_value("#unit-weight_unit"):
        page.page.select_option("#unit-weight_unit", "kg")
    kg = imported(page, served)
    assert sent(page) == [("12", "st"), ("80", "kg"), ("12.5", "st")]
    assert kg == pytest.approx([168 * LB, 80, 175 * LB], abs=0.006)


def test_a_bare_column_chosen_as_stones_offers_no_other_unit_for_a_jump(page, served):
    pick(page, "w.csv", by_day("Weight", "12.1", "12.2", "12.3", "26.8", "12.2", "12.1"))
    page.page.select_option("#unit-weight_unit", "st")
    text = page.page.inner_text("#import-map")
    assert "26.8" in text and "these may be in" not in text
    assert page.page.locator("#import-map option[value=other]").count() == 0
    assert page.page.locator("#import-map option[value=out]").count() == 1


# ---------------------------------------------------------------- again, and saved

def test_the_same_file_twice_has_nothing_to_write_the_second_time(page, served):
    data = by_day("Weight", "12 st 4 lb", "12 st", "78 kg")
    pick(page, "w.csv", data)
    imported(page, served)
    page.page.goto(f"{served.base_url}/settings/import")
    pick(page, "w.csv", data)
    view = import_file.view(served.user_id, send(page))
    assert {g["key"]: g["rows"] for g in view["groups"] if g["rows"]} == {"duplicate": 3}


def test_a_saved_mapping_keeps_the_stones_and_the_pounds_beside_them(page, served):
    pick(page, "w.csv", by_day("Heavy,Rest", "12,4", "11,6"))
    page.page.select_option("#kind-0", "body")
    page.page.select_option("#field-0-1", "weight")
    page.page.select_option("#field-0-2", "weight_lb")
    page.page.select_option("#unit-weight_unit", "st")
    imported(page, served)
    assert sent(page) == [("12 st 4 lb", "st_lb"), ("11 st 6 lb", "st_lb")]
    page.page.goto(f"{served.base_url}/settings/import")
    pick(page, "w.csv", by_day("Heavy,Rest", "12,3", "11,5"))
    assert [field(page, 0, 1), field(page, 0, 2)] == ["weight", "weight_lb"]
    assert page.page.input_value("#unit-weight_unit") == "st"


# ---------------------------------------------------------------- the page against the server

def test_every_unit_of_weight_the_page_sends_and_every_cell_it_takes_the_server_reads(served):
    """The two lists are written twice, in the page and in Spotter: each unit the page can choose or read is one the
    server takes, and every stones cell the page's pattern takes, read_stones reads (and refuses at 14 pounds)."""
    choices = json.loads(re.search(r'var UNIT_CHOICES = \{ weight_unit: (\[[^\]]*\])', JS)[1])
    words = set(re.findall(r':\s*"(\w+)"', re.search(r"weight_unit: \{ (.*?)\}", JS[JS.index("var UNIT_WORDS"):], re.S)[1]))
    assert set(choices) == words == set(imports._table("weight_unit")) - {"st_lb"}
    cell = re.compile(re.search(r"var STONES_CELL = /(.*)/i;", JS)[1], re.IGNORECASE)
    taken = 0
    for stones in ("0", "9", "12", "123", "1234", "12.5"):
        for word in (" st ", "st", " st", "st ", " stone ", "Stones", " ", "kg"):
            for pounds in ("", "0", "4", "4.5", "13.9", "14", "99", "100"):
                for tail in ("", "lb", " lb", " lbs", " pound", "Pounds", " kg"):
                    text = stones + word + pounds + tail
                    m = cell.match(text)
                    if m:
                        taken += 1
                        read, refused = imports.read_stones(text)
                        assert (refused is None) == (float(m[1]) < 14), text
                        assert refused or read == pytest.approx(int(stones) * 14 + float(pounds)), text
    assert taken > 300


# ---------------------------------------------------------------- which line made what

LIFT = b"Date,Exercise,Weight (kg),Reps\n2026-12-10,Back Squat,100,5\n2026-12-10,Back Squat,100,5\n"


def test_one_file_sends_no_row_files_and_lines_of_one_set_need_no_counts(page, served):
    pick(page, "l.csv", LIFT)
    body = posted(page)
    assert body["row_lines"] == [[[2, 3]]] and body["line_sets"] == [] and "row_files" not in body


def test_rows_of_several_files_say_which_file_each_came_from(page, served):
    other = LIFT.replace(b"12-10", b"12-12")
    pick(page, "both.zip", zip_of({"a.csv": LIFT, "b.csv": other}), "application/zip")
    batch = send(page)
    body = bodies(page)[-1]
    assert body["row_lines"] == [[[2, 3]], [[2, 3]]] and len(set(body["row_files"])) == 2
    view = import_file.view(served.user_id, batch)
    assert {g["key"]: g["rows"] for g in view["groups"] if g["rows"]} == {"ready": 4} and "not_exact" not in view


def test_a_sets_column_says_how_many_sets_each_line_made(page, served):
    pick(page, "l.csv", b"Date,Exercise,Weight (kg),Reps,Sets\n2026-12-10,Back Squat,100,5,3\n"
                        b"2026-12-10,Moon Press,40,8,25\n2026-12-10,Back Squat,100,5,1\n")
    batch = send(page)
    body = bodies(page)[-1]
    assert body["row_lines"] == [[[2, 4]]] and body["line_sets"] == [[1, [3, 25, 1]]]
    view = import_file.view(served.user_id, batch)
    assert {g["key"]: g["rows"] for g in view["groups"] if g["rows"]} == {"ready": 3} and "not_exact" not in view


def test_a_session_on_more_than_50_separate_lines_is_counted_whole(page, served):
    """Two days' sets in turn: each session is on 60 lines with a line of the other between, past the 50 runs sent."""
    rows = "".join(f"2026-12-{10 + k % 2},Back Squat,{40 + k},5\n" for k in range(120))
    pick(page, "l.csv", ("Date,Exercise,Weight (kg),Reps\n" + rows).encode())
    batch = send(page)
    body = bodies(page)[-1]
    assert [len(runs) for runs in body["row_lines"]] == [50, 50]
    assert body["line_sets"] == [[1, [1] * 60], [2, [1] * 60]]
    view = import_file.view(served.user_id, batch)
    assert {g["key"]: g["rows"] for g in view["groups"] if g["rows"]} == {"ready": 120} and "not_exact" not in view
    assert "not exact" not in page.page.inner_text("main")
    assert len(staged_rows(served.user_id)) == 2
