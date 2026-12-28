"""What the end review found in bringing a file in (docs/contracts/figures-phase-2.md, 2g, and its notes on the import): a
file of before the details is known again, an undo takes back what an import did and no more, a detail goes only to the set
it was said of, what a person cleared stays out, and the page takes what the app takes. Each case is worked out by hand;
the last one is random, from fixed seeds. The page's script runs in node on made-up files. No network."""
import csv
import io
import itertools
import json
import random
import zipfile
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, event, func, select

from app import db, details, fitness_store, import_store, services, shapes
from app.services import entries as change
from app.services import export, import_file, import_history, import_parts, import_undo, imports
from tests.live import brought_in
from tests.test_import_details import (  # noqa: F401 - fixtures among them
    DAY, FILE, RUN, SQUAT, Cardio, as_it_was, entries, imported, in_parts, needs_node, one, page, ride, said_in, said_of,
    say_yes, send, undone, workout,
)
from tests.test_import_script_details import HEVY, KEEP_WARMUPS, Script, hevy, lift_fields, lifts, ride_fields, rides
from tests.test_pieces_areas import Diary
from tests.test_reads_grow import statements
from tests.test_rebirth_import_page import shown, staged
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

Item, Revision = import_store.Item, fitness_store.Revision


def edit(uid, row, kind="lift_session", **changes):
    return ok(services.edit_entry(uid, kind, row["id"], changes, "web"))


def forget_versions(uid):
    """Every kept version gone, as 10 later changes or 90 days take them."""
    with db.session_scope() as s:
        s.execute(delete(Revision).where(Revision.user_id == uid))


def zipped(files) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


# ---------------------------------------------------------------- 1. a file read before its details were

BY_HAND = {"moved, its note changed": [{"date": "2026-12-14", "notes": "Felt good"}],
           "moved, a set put right": [{"date": "2026-12-14", "sets": [one(105), one(100)]}],
           "its note changed and a set put right": [{"notes": "Felt good", "sets": [one(105), one(100)]}]}
# A file of an earlier page, and the note that page made of it. The columns stood in the note in the file's order, a set
# type but normal first.
EARLIER = {
    "rpe": (hevy(("normal", "8"), ("normal", "9")), (), "rpe, Back Squat: set 1 8, set 2 9"),
    "rpe that is no count": (hevy(("normal", "6"), ("normal", "9")), (), "rpe, Back Squat: set 1 6, set 2 9"),
    "set types": (hevy(("warmup", ""), ("failure", "10")), (KEEP_WARMUPS,),
                  "set_type, Back Squat: set 1 warmup, set 2 failure\nrpe, Back Squat: set 2 10"),
    "a note and a superset": (
        HEVY + "".join(f'Leg Day,"12 Dec 2026, 18:30","12 Dec 2026, 19:40",Slow day,Back Squat,3,Belt on,{k},normal,100,5,,,8\n'
                       for k in (0, 1)), (),
        "Slow day\nsuperset_id, Back Squat: 3\nexercise_notes, Back Squat: Belt on\nrpe, Back Squat: 8")}


@needs_node
@pytest.mark.parametrize("how", BY_HAND)
@pytest.mark.parametrize("file", EARLIER)
def test_a_file_read_before_its_details_were_is_never_written_twice(page, file, how):
    text, chosen, note = EARLIER[file]
    imported(page.uid, workout(one("100", "5", times=2), notes=note), source="hevy")
    [row] = entries(page.uid)
    assert row["notes"] == note
    for changes in BY_HAND[how]:
        edit(page.uid, row, **{**changes, **({"sets": [{"exercise": x["exercise"], "weight_kg": x["weight"], "reps": x["reps"]}
                                                       for x in changes["sets"]]} if "sets" in changes else {})})

    def again():
        batch, view = send(page, text, *chosen)
        assert view["writes"] == 0
        say_yes(page, batch, view)
        return entries(page.uid, live=False)

    [held], [now] = entries(page.uid), again()
    assert all(now[k] == held[k] for k in ("id", "date", "notes", "deleted_at", "dedupe_key")) and said_of(now) == {"minutes": 70}
    ok(services.delete_entry(page.uid, "lift_session", row["id"], "web"))
    assert again() == entries(page.uid, live=False) and entries(page.uid) == []


@needs_node
def test_a_row_says_the_note_it_had_only_where_that_was_another(page):
    for text, chosen, note in EARLIER.values():
        [row] = page.sent(text, *chosen)["rows"]
        assert row["notes_before"] == note
    [row] = page.sent(hevy(("normal", ""), ("dropset", "")))["rows"]
    assert row["notes_before"] == "set_type, Back Squat: set 2 dropset" and "notes" not in row  # a drop is said on its set
    [row] = page.sent(HEVY + 'Ride,"12 Dec 2026, 18:30",,,Cycling,,,0,normal,,,3.5,900,8\n')["rows"]
    assert row["notes"] == "rpe: 8" and "notes_before" not in row  # a ride keeps it in its note, as it did


@needs_node
def test_a_column_the_person_had_kept_as_a_note_is_known_by_the_mapping_and_by_the_one_saved_since(page):
    before = {**page.sent(FILE)["mappings"][0], "options": {"warmups": True}}
    before["fields"] = [{"start": "date", "end": "keep_note", "rpe": "keep_note"}.get(f, f) for f in before["fields"]]
    note = "end_time, Back Squat: 12 Dec 2026, 19:40\nrpe, Back Squat: set 1 8, set 2 9"
    again = page.sent(FILE, saved=[before])
    assert again["rows"][0]["notes_before"] == note and "notes" not in again["rows"][0]
    third = page.sent(FILE, saved=[json.loads(json.dumps(again["mappings"][0]))])
    assert third["rows"] == again["rows"] and third["mappings"] == again["mappings"]
    assert import_file.posted(json.dumps(again))[1] is None  # the server takes the mapping as it is saved


def test_the_note_a_row_had_is_no_field_of_an_entry_and_a_chat_can_not_send_it(person):
    imported(person, workout(notes_before="rpe, Back Squat: 8"))
    assert entries(person)[0]["notes"] == ""
    out = ok(services.import_entries(person, {"rows": [workout(notes_before="x")], "weight_unit": "kg"}, "claude"))
    assert "notes_before" in out["failed"][0]["message"]


def test_two_alike_of_one_day_are_each_known_by_the_note_they_had(person):
    old, now = workout(one(times=2), notes="rpe, Back Squat: 8"), workout(one(times=2, rpe=8), notes_before="rpe, Back Squat: 8")
    imported(person, old, old)
    for n, row in enumerate(entries(person)):
        edit(person, row, date=f"2026-12-0{n + 1}", notes="Mine")
    batch = staged(person, now, now)
    assert (shown(person, batch)["writes"], shown(person, batch)["fills"]) == (0, 2)
    assert shown(person, staged(person, now, now, now))["writes"] == 1


def test_a_row_with_an_id_whose_detail_left_its_note_is_not_shown_as_changed(person):
    imported(person, ride(source={"id": "7"}, notes="Gear: blue Pegasus"), source="strava")
    batch = staged(person, ride(source={"id": "7"}, gear=["blue Pegasus"], notes_before="Gear: blue Pegasus"), source="strava")
    view = shown(person, batch)
    assert [g["key"] for g in view["groups"] if g["rows"]] == ["duplicate"] and view["fills"] == 1


def test_a_row_brought_in_by_its_old_note_between_the_plan_and_its_part_is_not_written_beside_it(person, in_parts):
    days = [f"2026-12-0{n}" for n in range(1, 6)]
    now = [workout(one(rpe=8), on=on, notes_before="rpe, Back Squat: 8") for on in days]
    batch = staged(person, *now)
    import_parts.run_until_idle()
    version = shown(person, batch)["version"]
    ok(import_file.confirm(person, batch, version))
    ok(brought_in(person, {"rows": [workout(on=days[2], notes="rpe, Back Squat: 8")], "weight_unit": "kg"}))
    import_parts.run_until_idle()
    held = entries(person)
    assert sorted(x["date"].isoformat() for x in held) == days


# ---------------------------------------------------------------- 2. the undo of an import, and what others filled since

def plans(uid, batch) -> dict:
    plan = import_undo.preview(uid, batch)
    return {name: [m.get("why") for m in plan[name]] for name in ("revert", "kept", "expired", "gone") if plan[name]}


FILLS = [{"rpe": 8}, {"rpe": 8, "side": "left"}, {"rpe": 8, "side": "left", "rest_s": 90}]
KEPT = [("reps_left", 2), ("side", "left"), ("rest_s", 90)]  # what each fill is the first to say


ORDERS = list(itertools.permutations(range(4)))


@pytest.mark.parametrize("order, parts", [*((order, False) for order in ORDERS), *((order, True) for order in ORDERS[::4])], ids=str)
def test_an_import_and_3_fills_are_undone_in_any_order(person, order, parts, request):
    if parts:
        request.getfixturevalue("in_parts")
    days = [f"2026-12-{n:02}" for n in range(1, 4)]
    batches = [imported(person, *(workout(one(**said), on=on) for on in days)) for said in ({}, *FILLS)]
    there, live = dict(KEPT), True
    for n in order:
        batch = batches[n]
        if not live:  # the import that wrote them took them away: a fill finds them gone, and nothing of it is taken back
            if not parts:
                assert plans(person, batch) == {"gone": [None] * 3}
                assert import_history.undo_view(person, batch)["gone"] == 3
            continue
        out = undone(person, batch)
        if n == 0:
            live = False
        else:
            there.pop(KEPT[n - 1][0])
        assert parts or (len(out["reverted"]), out["kept"], out["expired"]) == (3, [], [])
        assert [said_in(x) for x in entries(person)] == ([[there]] * 3 if live else [])
    assert entries(person) == []


@pytest.mark.parametrize("parts", [False, True])
def test_a_change_of_the_persons_between_two_fills_is_kept_and_only_what_came_after_it_goes_back(person, parts, request):
    if parts:
        request.getfixturevalue("in_parts")
    days = ["2026-12-01", "2026-12-02"]
    first, a, = (imported(person, *(workout(one(**said), on=on) for on in days)) for said in ({}, FILLS[0]))
    edit(person, entries(person)[0], notes="Good one")
    b = imported(person, *(workout(one(**FILLS[1]), on=on) for on in days))
    undone(person, a)
    assert [said_in(x) for x in entries(person)] == [[{"reps_left": 2, "side": "left"}], [{"side": "left"}]]
    undone(person, b)
    assert [said_in(x) for x in entries(person)] == [[{"reps_left": 2}], [{}]]
    undone(person, first)
    [mine] = entries(person)
    assert (mine["notes"], said_in(mine)) == ("Good one", [{"reps_left": 2}])


def test_a_whole_workouts_details_and_its_start_go_back_with_the_fill_that_gave_them(person):
    imported(person, workout())
    before = entries(person)
    a = imported(person, workout(effort=7, start=f"{DAY}T18:30:00+00:00"))
    imported(person, workout(effort=7, minutes=50))
    undone(person, a)
    [now] = entries(person)
    assert said_of(now) == {"minutes": 50} and (now["occurred_at"], now["original_time"]) == (None, None)
    assert [{**as_it_was(x), "details": None} for x in entries(person)] == [as_it_was(x) for x in before]


def test_an_import_that_gave_way_to_a_later_one_and_came_back_can_be_undone(person):
    first = imported(person, workout())
    batch = staged(person, workout(one(90)))
    ok(import_file.choose(person, batch, shown(person, batch)["version"], "day", DAY, "lift_session", "file"))
    ok(import_file.confirm(person, batch, shown(person, batch)["version"]))
    assert plans(person, first) == {"kept": ["changed"]}
    undone(person, batch)
    assert plans(person, first) == {"revert": [None]}


def test_an_entry_an_undo_kept_and_the_person_deleted_since_does_not_come_back(person):
    first = imported(person, workout(), workout(on="2026-12-11"))
    row = entries(person)[0]
    edit(person, row, notes="Mine")
    undone(person, first)
    ok(services.delete_entry(person, "lift_session", row["id"], "web"))
    imported(person, workout(), workout(on="2026-12-11"))  # the undo took back the one of the 12th alone
    assert [x["date"].isoformat() for x in entries(person)] == [DAY]
    [mine] = entries(person)
    fill = imported(person, workout(effort=7))
    ok(services.delete_entry(person, "lift_session", mine["id"], "web"))  # and one deleted or restored is the person's
    assert plans(person, fill) == {"kept": ["changed"]}
    ok(services.restore_entry(person, "lift_session", mine["id"], "web"))
    assert plans(person, fill) == {"kept": ["changed"]}


# ---------------------------------------------------------------- 3. whose detail it is

def sets_sent(*sets) -> list:
    return [{"exercise": SQUAT, "weight_kg": kg, "reps": 5, **({"set_number": n} if n else {})} for kg, n in sets]


WHOSE = [
    # the brief's: the first of two alike is taken out, and the file then says the sides
    ([{"reps_left": 1}, {"reps_left": 2}], [(80, 2)], [{"reps_left": 1, "side": "left"}, {"reps_left": 2, "side": "right"}],
     [{"reps_left": 2, "side": "right"}]),
    # nothing tells which of the two it was: only what both say
    ([{}, {}], [(80, 2)], [{"side": "left", "rest_s": 90}, {"side": "right", "rest_s": 90}], [{"rest_s": 90}]),
    ([{}, {}, {}], [(80, 1), (80, 3)], [{"side": "left"}, {"side": "right"}, {"side": "left"}], [{}, {}]),
    ([{}, {}, {}], [(80, 1), (80, 3)], [{"side": "left"}] * 3, [{"side": "left"}] * 2),
    # what it says is of neither: the person changed it, and one went
    ([{"reps_left": 1}, {"reps_left": 2}], [(80, 2, 4)], [{"reps_left": 1, "side": "left"}, {"reps_left": 2, "side": "left"}],
     [{"reps_left": 4}]),
    # one went and another's weight was changed: the one left could be either
    ([{}, {}], [(85, 2)], [{"side": "left"}, {"side": "right"}], [{}]),
    ([{}, {}, {}], [(80, 2), (85, 3)], [{"side": "left"}, {"side": "right"}, {"side": "right"}], [{}, {}]),
    # the two changed places, or what was said of each was changed: nobody can tell, so neither gets a side
    ([{"reps_left": 1}, {"reps_left": 2}], [(80, 2), (80, 1)], [{"reps_left": 1, "side": "left"}, {"reps_left": 2, "side": "right"}],
     [{"reps_left": 2}, {"reps_left": 1}]),
    # the person changed what was said of one: the file's word of it is of another set, and the others stand
    ([{"reps_left": 1}, {"reps_left": 2}], [(80, 1, 4), (80, 2)], [{"reps_left": 1, "side": "left"}, {"reps_left": 2, "side": "right"}],
     [{"reps_left": 4}, {"reps_left": 2, "side": "right"}]),
    # none went: each is where it was, with its weight put right or not
    ([{}, {}], [(80, 1), (85, 2)], [{"side": "left"}, {"side": "right"}], [{"side": "left"}, {"side": "right"}]),
    # one more, put after the others as log puts it
    ([{}, {}], [(80, 1), (80, 2), (80, None)], [{"side": "left"}, {"side": "right"}], [{"side": "left"}, {"side": "right"}, {}]),
    # one's weight was changed and one was put in: nobody can tell the two apart
    ([{}, {}], [(85, 1), (80, 2), (90, None)], [{"side": "left"}, {"side": "right"}], [{}, {}, {}]),
]


def test_a_detail_goes_to_the_set_it_was_said_of_or_to_none(person):
    days = [(date(2026, 12, 12) - timedelta(days=n)).isoformat() for n in range(len(WHOSE))]
    imported(person, *(workout(*(one(80, **said) for said in first), on=on) for on, (first, *_) in zip(days, WHOSE)))
    rows = {x["date"].isoformat(): x for x in entries(person)}
    for on, (_, left, *_) in zip(days, WHOSE):
        edit(person, rows[on], sets=sets_sent(*(x[:2] for x in left)))
        for n, (_, _, *said) in enumerate(left, 1):
            if said:
                edit(person, rows[on], set_details=[{"exercise": SQUAT, "set_number": n, "reps_left": said[0]}])
    imported(person, *(workout(*(one(80, **said) for said in again), on=on) for on, (_, _, again, _) in zip(days, WHOSE)))
    now = {x["date"].isoformat(): said_in(x) for x in entries(person)}
    assert [now[on] for on in days] == [want for *_, want in WHOSE]


def test_a_set_put_in_where_one_like_it_was_taken_out_gets_nothing(person):
    imported(person, workout(one(80, reps_left=1), one(80, reps_left=2)))
    [row] = entries(person)
    edit(person, row, sets=sets_sent((80, 2)))
    edit(person, row, sets=sets_sent((80, 1), (80, None)))
    imported(person, workout(one(80, reps_left=1, side="left"), one(80, reps_left=2, side="right")))
    assert said_in(entries(person)[0]) == [{"reps_left": 2, "side": "right"}, {}]


def test_what_went_with_a_set_is_not_taken_for_cleared_on_the_one_beside_it(person):
    imported(person, workout(one(80, reps_left=1, side="left"), one(80, reps_left=2)))
    [row] = entries(person)
    edit(person, row, sets=sets_sent((80, 2)))
    imported(person, workout(one(80, reps_left=1, side="left"), one(80, reps_left=2, side="right")))
    assert said_in(entries(person)[0]) == [{"reps_left": 2, "side": "right"}]


# ---------------------------------------------------------------- 4. what was cleared stays cleared

@pytest.mark.parametrize("parts", [False, True])
@pytest.mark.parametrize("by", ["the import that wrote it", "a fill"])
def test_what_the_person_cleared_stays_out_once_no_version_shows_it(person, by, parts, request):
    if parts:
        request.getfixturevalue("in_parts")
    told = [workout(one(rpe=8, side="left"), on=on, effort=7) for on in ("2026-12-01", "2026-12-02")]
    if by == "a fill":
        imported(person, *(workout(on=x["date"]) for x in told))
    imported(person, *told)
    row, other = entries(person)
    edit(person, row, details={"effort": None}, set_details=[{"exercise": SQUAT, "set_number": 1, "reps_left": None}])
    for n in range(11):
        edit(person, row, notes=f"Note {n}")
    batch = staged(person, *told)
    import_parts.run_until_idle()
    assert "fills" not in shown(person, batch)
    forget_versions(person)
    assert "fills" not in shown(person, staged(person, *told))
    more = [{**x, "sets": [{**x["sets"][0], "rest_s": 90}]} for x in told[1:]]
    for _ in range(2):  # what is new still comes, to the entry nothing was cleared of; and again, once an undo took it back
        batch = imported(person, *more)
        assert [said_in(x) for x in entries(person)] == [[{"side": "left"}], [{"reps_left": 2, "side": "left", "rest_s": 90}]]
        undone(person, batch)
        forget_versions(person)
        assert [said_in(x) for x in entries(person)] == [[{"side": "left"}], [{"reps_left": 2, "side": "left"}]]


def test_what_an_item_keeps_of_what_was_said_is_a_digest_and_nothing_with_nothing_said(person):
    imported(person, workout(one(technique=["my own words"])), workout(on="2026-12-11"), ride(gear=["blue Pegasus"]))
    with db.new_session() as s:
        said = {(i.kind, i.position): i.said for i in s.scalars(select(Item).where(Item.user_id == person))}
    assert said.pop(("lift_session", 2)) is None
    assert all(len(x) == 64 and set(x) <= set("0123456789abcdef") for x in said.values()) and len(set(said.values())) == 2


# ---------------------------------------------------------------- 5. reads that grow no more

def ran(work) -> tuple[int, int]:
    """The statements of a piece of work, and the rows they gave of workouts and sets."""
    seen, engine = [], db.get_engine()

    def one_more(conn, cursor, statement, *_):
        seen.append(statement)

    event.listen(engine, "after_cursor_execute", one_more)
    loaded = []

    def load(target, _):
        loaded.append(target)

    for model in (fitness_store.ActivitySession, fitness_store.ActivitySet):
        event.listen(model, "load", load)
    try:
        work()
    finally:
        event.remove(engine, "after_cursor_execute", one_more)
        for model in (fitness_store.ActivitySession, fitness_store.ActivitySet):
            event.remove(model, "load", load)
    return len(seen), len(loaded)


def test_an_import_of_1_workout_reads_no_more_of_a_record_of_1000_than_of_50(make_user, switched):  # noqa: F811
    found = []
    for count in (50, 1000):
        uid = make_user(time_zone="UTC").id
        d = Diary(uid)
        for n in range(count):
            row = d.lift(date(2026, 12, 1) - timedelta(days=3 * n), *[(SQUAT, 60 + k, 5) for k in range(5)])
            row.logged_by, row.revision = "import", 2
        d.save()
        row = workout(one(60, rpe=8), on="2010-01-01", notes_before="rpe, Back Squat: 8")
        found.append(ran(lambda: ok(brought_in(uid, {"rows": [{k: v for k, v in row.items() if k != "notes_before"}],
                                                     "weight_unit": "kg"}))))
    assert found[0] == found[1] and found[0][1] == 0


# ---------------------------------------------------------------- 6. the page takes what the app takes

FIELD = {"warm_up": "warmup", "minutes": "workout_min"}  # a detail's field on the page, where that has another name
LEVELS = {"set": "lift", "lift_session": "lift", "cardio_entry": "cardio"}
SEEN = ["👟", ".", "x" * 64, "seat 4.5", "Größe 5", "paused; Paused", "a; b; c; d; e", "a;A;b;c;d;e", "pin-12; pin 12", "./; /"]
UNSEEN = ["x" * 65, "a; b; c; d; e; f", "\u200b", "ok; \u2060"]


def said_as(row, way) -> list:
    """The cells tried of a detail said in one way: at, inside and past its ends, off its steps, and each of its words."""
    if row.kept == shapes.AMOUNT:
        low, high = ((end - way.zero) / way.by if way else end for end in (row.low, row.high))
        low, high = sorted((low, high))
        low = max(low, way.least or low) if way else low
        step = row.step or 10 ** -row.places
        near = [low, low + step, (low + high) / 2, high - step, high, low - step, high + step, low + step / 2, step / 25]
        return [f"{x:.4f}".rstrip("0").rstrip(".") for x in near]
    if row.states:
        words = [w for one in row.states for w in (one.word, *one.others)] + list(row.nothing)
        return [*words, *(w.upper() for w in words), *(w.replace(" ", "-") for w in words), "neither"]
    return ["true", "false", "maybe"] if row.kept == shapes.FLAG else [*SEEN, *UNSEEN]


def as_said(row, cell: str):
    """What log is sent for a cell."""
    if row.kept == shapes.FLAG:
        return {"true": True, "false": False}.get(cell, cell)
    return [w.strip() for w in cell.split(";")] if row.kept == shapes.LABEL else cell


CASES = [(level, row, way) for level in LEVELS for row in shapes.details_of(level) for way in (None, *row.ways)]


@needs_node
@pytest.mark.parametrize("level", LEVELS)
def test_the_page_and_the_app_agree_on_every_detail_at_inside_and_past_its_ends(page, level):
    for of, row, way in CASES:
        if of == level:
            agree(page, level, row, way)


def agree(page, level, row, way):
    name = way.name if way else row.name
    cells = said_as(row, way)
    lift, minutes = LEVELS[level] == "lift", 600
    if name == "climbed_ft":  # the page has one field for a height, in the unit its cell names
        name, cells = row.name, ["1000 ft", "0 ft", "-1 ft"]
    quoted = ['"' + c.replace('"', '""') + '"' for c in cells]
    days = [(date(2026, 12, 1) - timedelta(days=n)).isoformat() for n in range(len(cells))]
    if lift:
        text = "Date,Exercise,Weight (kg),Reps,Mine\n" + "".join(f"{on},Back Squat,100,5,{c}\n" for on, c in zip(days, quoted))
        chosen = lift_fields(FIELD.get(name, name)) + ((("option-warmups-0", False),) if name == "warm_up" else ())
    else:
        text = "Date,Activity,Minutes,Mine\n" + "".join(f"{on},Outdoor Run,{minutes},{c}\n" for on, c in zip(days, quoted))
        chosen = ride_fields(FIELD.get(name, name))
    rows = {r["date"]: r for r in page.sent(text, *chosen)["rows"]}
    assert len(rows) == len(cells)
    taken = 0
    for on, cell in zip(days, cells):
        said = {name: as_said(row, cell)}
        if cell.endswith(" ft"):
            said = {"climbed_ft": cell.removesuffix(" ft")}
        kept, err = details.check(level, said, {"minutes": minutes})
        item = rows[on]["sets"][0] if level == "set" else rows[on]
        if err:
            assert row.name not in item and cell.split(";")[0] in rows[on]["notes"], cell
            continue
        taken += 1
        assert "notes" not in rows[on], (cell, rows[on])
        sent, _ = details.check(level, {row.name: item.get(row.name)}, {"minutes": minutes})
        assert sent == kept, (cell, item)
    assert 0 < taken < len(cells) or row.kept == shapes.CHOICE


@needs_node
@pytest.mark.parametrize("field, cell, value", [
    ("rest_s", "90.5", None), ("result", "victory", ["won"]),
    ("result", "Defeat", ["lost"]), ("result", "tie; drawn", ["drew"]), ("result", "tied", ["drew"]),
    ("gear", "👟", ["👟"]), ("gear", ".", ["."]), ("route", "river loop; River Loops", ["River Loops"]), ("setup", "seat 4.5; seat 45", ["seat 4.5", "seat 45"]),
    ("setup", "seat 4.5; seat 4,5", ["seat 4,5"]), ("side", "Left-side", "left"), ("moving_min", "600.5", None), ("climbed_m", "0.001", None)])
def test_what_the_review_found_the_page_stricter_or_looser_in(page, field, cell, value):
    of_set = field in {row.name for row in shapes.details_of("set")}
    head, chosen = (lifts, lift_fields(field)) if of_set else (rides, ride_fields(field))
    text = head("Mine", f'"{cell}"')
    if field == "moving_min":
        text = text.replace(",30,", ",700,")
    [row] = page.sent(text, *chosen)["rows"]
    item = row["sets"][0] if of_set else row
    assert item.get(field) == value and (row.get("notes") == (f"Mine: {cell}" if not of_set else f"Mine, Back Squat: {cell}")
                                         if value is None else "notes" not in row)


@needs_node
def test_a_start_on_another_day_than_its_entrys_stays_in_the_note_and_the_entry_goes_in(page):
    [row] = page.sent(rides("Mine", "2026-12-02 06:00"), *ride_fields("start"))["rows"]
    assert "start" not in row and row["notes"] == "Mine: 2026-12-02 06:00"


@needs_node
def test_labels_of_marks_come_back_whole_from_an_export(page, make_user):
    owner = make_user(time_zone="UTC").id
    said = {"gear": ["👟", "blue Pegasus"], "result": ["won"], "route": [".", "a;b"]}
    ok(services.log_cardio(owner, {"exercise": RUN, "minutes": 30, "date": "2026-12-10", "details": said}, "claude"))
    batch, view = send(page, zipped(ok(export.export_data(owner))["files"]), name="export.zip")
    say_yes(page, batch, view)
    [now] = entries(page.uid, Cardio)
    assert said_of(now) == said and now["notes"] == ""


# ---------------------------------------------------------------- 7. words that are true

# What the page says of each file of an export that an import does not bring back, and what it is in Spotter
LEFT = {"account.csv": "your account", "goals.csv": "your goals", "goal_metadata.csv": "your goals", "saved_foods.csv": "your saved foods",
        "saved_food_metadata.csv": "your saved foods", "routines.csv": "your routines", "routine_metadata.csv": "your routines",
        "programs.csv": "your program", "program_metadata.csv": "your program", "plan_changes.csv": "your program",
        "entry_versions.csv": "before you changed it", "fitness_revisions.csv": "before you changed it",
        "weight_revisions.csv": "before you changed it", "measurement_revisions.csv": "before you changed it",
        "feedback.csv": "the feedback you sent", "climb_metadata.csv": "each climb", "context_climbs.csv": "your climbs, with their names and styles",
        "day_facts.csv": "such as an illness or a race, nor numbers of your own", "target_changes.csv": "the daily targets you had",
        "import_batches.csv": "earlier imports", "import_mappings.csv": "the column choices"}


@needs_node
def test_the_page_says_of_each_file_what_is_not_brought_in(page, make_user):
    from app.services import context_activity, happened
    owner = make_user(time_zone="UTC").id
    climb = context_activity.record_climb(owner, on=date(2026, 12, 10), scale="V", grade="V5", attempts=2, completed=True,
                                          key="0123456789abcdef0123456789abcdef", approved=True)
    ok(change.edit_entry(owner, "climb", climb["id"], {"details": {"climb": ["Midnight Lightning"], "style": ["slab"]}}, "web"))
    ok(happened.log(owner, "event", {"about": "ill", "word": "flu"}, "claude"))
    ok(services.log_bodyweight(owner, {"kg": 80, "date": "2026-12-10"}, "claude"))
    files = ok(export.export_data(owner))["files"]
    assert "Midnight Lightning" in files["context_climbs.csv"] and set(LEFT) <= set(files)
    answer = page.read(zipped(files), name="export.zip")
    for name, words in LEFT.items():  # each by itself, beside a file that makes the archive Spotter's
        said = page.read(zipped({name: files[name], "bodyweight.csv": files["bodyweight.csv"]}), name="export.zip")["said"]
        assert [x for x in said if x.startswith("Not imported: ") and words in x], (name, said)
    assert not any("made anew" in x for x in answer["said"])
    assert [r["kind"] for r in answer["sent"]["rows"]] == ["bodyweight"]


def test_the_readme_says_that_an_import_replaces_or_fills_in(person):
    ok(services.log_lifts(person, {"date": DAY, "sets": [{"exercise": SQUAT, "weight_kg": 100, "reps": 5}]}, "claude"))
    imported(person, workout(one(reps_left=2)))
    text = " ".join(ok(export.export_data(person))["files"]["README.txt"].split())
    assert "or replaced or filled in (outcome updated)" in text and "or replaced (outcome updated)" not in text
    assert "or replaced or filled in (outcome updated)" in " ".join(export.BATCHES_FILE_RUNS.split())


# ---------------------------------------------------------------- the whole of it, at random

WORDS = {"reps_left": [0, 1, 2, 3], "side": ["left", "right"], "rest_s": [60, 90], "technique": [["paused"], ["wide"]]}
WHOLE = {"effort": [5, 7, 9], "minutes": [40, 50], "gear": [["belt"], ["straps"]]}


class World:
    """One person's record beside a file that says more each time it is sent, or less. What is true of each set of the file
    is dealt once (true), so a detail on a set is right only when it is that set's own. The model holds, for each entry, the
    sets the person left in it, each by its place in the file or None for one of their own, and what they said of it."""

    def __init__(self, uid, seed, parts):
        self.uid, self.r, self.parts, self.batches, self.rows, self.model = uid, random.Random(seed), parts, [], [], {}
        for n in range(4):
            sets = [self.r.choice((80, 80, 100)) for _ in range(self.r.randint(1, 4))]
            self.rows.append({"on": f"2026-12-{n + 1:02}", "kg": sets, "true": [self.deal(WORDS) for _ in sets], "whole": self.deal(WHOLE)})
        self.clock, self.new_kg = 0, 200
        if self.r.random() < .5:  # one the person had logged themselves, the same as the file has it
            row = self.rows[0]
            ok(services.log_lifts(uid, {"date": row["on"], "sets": [{"exercise": SQUAT, "weight_kg": kg, "reps": 5} for kg in row["kg"]]}, "web"))
            self.hold(0, theirs=True)

    def deal(self, words):
        return {name: self.r.choice(some) for name, some in words.items()}

    def hold(self, n, theirs):
        """The entry of a row, the newest: as the file has it, with nothing said by the person."""
        with db.new_session() as s:
            new = s.scalar(select(func.max(fitness_store.ActivitySession.id)).where(fitness_store.ActivitySession.user_id == self.uid))
        self.model[new] = {"n": n, "theirs": theirs, "live": True, "on": self.rows[n]["on"], "notes": "", "at": self.clock,
                           "sets": [{"of": k, "kg": kg, "said": {}} for k, kg in enumerate(self.rows[n]["kg"])], "whole": {}}

    def file(self):
        some = self.r.random()
        def part(true):
            return {name: value for name, value in true.items() if self.r.random() < some}
        return [workout(*(one(kg, **part(true)) for kg, true in zip(row["kg"], row["true"])), on=row["on"], **part(row["whole"]))
                for row in self.rows]

    def state(self):
        return {x["id"]: x for x in entries(self.uid)}

    def check(self):
        """No detail on a set or a workout it was not said of, and everything of the person's as they left it."""
        held = self.state()
        assert set(held) == {i for i, m in self.model.items() if m["live"]}
        for i, x in held.items():
            m, row = self.model[i], self.rows[self.model[i]["n"]]
            assert (x["date"].isoformat(), x["notes"], [s["weight_kg"] for s in x["sets"]]) == (m["on"], m["notes"], [s["kg"] for s in m["sets"]])
            for got, mine, true in [(said_of(x), m["whole"], row["whole"]), *(
                    (got, s["said"], {} if s["of"] is None else row["true"][s["of"]]) for got, s in zip(said_in(x), m["sets"]))]:
                for name, value in mine.items():  # what the person said, or cleared
                    assert got.get(name) == value, (i, name, got, mine)
                assert all(true.get(name) == value for name, value in got.items() if name not in mine), (i, got, true, m)

    def send(self):
        self.clock += 1
        before, had = self.state(), dict(self.model)
        batch = imported(self.uid, *self.file())
        after = self.state()
        for n, row in enumerate(self.rows):
            # an import's is known wherever it is, and once deleted too; one the person logged only on its day
            if not any(m["n"] == n and (m["live"] and m["on"] == row["on"] if m["theirs"] else m["live"] or not m.get("undone"))
                       for m in had.values()):
                new = [i for i in after if i not in before and after[i]["date"].isoformat() == row["on"]]
                assert len(new) == 1, (n, new)
                self.model[new[0]] = {"n": n, "theirs": False, "live": True, "on": row["on"], "notes": "", "at": self.clock, "whole": {},
                                      "sets": [{"of": k, "kg": kg, "said": {}} for k, kg in enumerate(row["kg"])]}
        gave = {i: (as_it_was(before[i]), as_it_was(after[i])) for i in before if before[i] != after[i]}
        self.batches.append({"id": batch, "at": self.clock, "wrote": set(after) - set(before), "gave": gave})
        self.check()

    def theirs(self):
        """One change of the person's to one entry, each set named by its number."""
        self.clock += 1
        live = [i for i, m in self.model.items() if m["live"]]
        if not live:
            return
        i = self.r.choice(live)
        m, row, r = self.model[i], {"id": i}, self.r
        what, k = r.choice(("notes", "move", "take out", "weigh", "add", "say", "clear", "whole", "delete")), r.randrange(len(m["sets"]))
        now = self.state()[i]
        if what == "notes":
            m["notes"] = f"Note {self.clock}"
            edit(self.uid, row, notes=m["notes"])
        elif what == "move":
            m["on"] = f"2026-11-{self.clock:02}"
            edit(self.uid, row, date=m["on"])
        elif what == "delete":
            m["live"] = False
            ok(services.delete_entry(self.uid, "lift_session", i, "web"))
        elif what == "whole":
            name, value = r.choice([("effort", 3), ("effort", None), ("gear", None)])
            if said_of(now).get(name) == value:
                return  # it says so already: no change
            m["whole"][name] = value
            edit(self.uid, row, details={name: value})
        elif what in ("say", "clear"):
            name = r.choice(sorted(WORDS)) if what == "clear" else "reps_left"
            value = None if what == "clear" else 9
            if said_in(now)[k].get(name) == value:
                return
            m["sets"][k]["said"][name] = value
            edit(self.uid, row, set_details=[{"exercise": SQUAT, "set_number": k + 1, name: value}])
        else:
            sent = [(s["kg"], n) for n, s in enumerate(m["sets"], 1)]
            self.new_kg += 5  # a weight no other set has, so that what is true of it can be known at all
            if what == "take out" and len(sent) > 1:
                del sent[k], m["sets"][k]
            elif what == "weigh":
                sent[k], m["sets"][k]["kg"] = (self.new_kg, k + 1), self.new_kg
            else:
                sent.append((self.new_kg, None))
                m["sets"].append({"of": None, "kg": self.new_kg, "said": {}})
            edit(self.uid, row, sets=sets_sent(*sent))
        m["at"] = self.clock
        self.check()

    def undo(self, batch):
        before = self.state()
        self.batches.remove(batch)
        if any(plans(self.uid, batch["id"]).get("revert", ())):
            raise AssertionError("a member to take back has no reason")
        if "revert" in plans(self.uid, batch["id"]):
            undone(self.uid, batch["id"])
        after = self.state()
        for i, m in self.model.items():
            if i in batch["wrote"]:
                if m["at"] <= batch["at"] and m["live"]:
                    m["live"], m["undone"] = False, True
            elif i in batch["gave"] and m["live"]:
                was, now = batch["gave"][i]
                want = as_it_was(before[i])
                if m["at"] <= batch["at"]:  # what this one gave goes, and nothing else
                    want["details"] = without(want["details"], was["details"], now["details"])
                    for x, a, b in zip(want["sets"], was["sets"], now["sets"]):
                        x["details"] = without(x["details"], a["details"], b["details"])
                assert as_it_was(after[i]) == want
        for i in set(before) & set(after) - set(batch["gave"]):
            assert before[i] == after[i]
        self.check()


def without(text, was, now) -> str | None:
    gave = set(details.load(now)) - set(details.load(was))
    return details.dump({name: value for name, value in details.load(text).items() if name not in gave})


@pytest.mark.parametrize("seed", [*range(1, 6), *range(7, 24)])  # each a record the code before got wrong
def test_records_imported_filled_changed_and_undone_at_random(person, seed, request):
    if seed % 3 == 2:
        request.getfixturevalue("in_parts")
    w = World(person, seed, seed % 3 == 2)
    w.check()
    w.send()
    for _ in range(9):
        act = w.r.random()
        if act < .4:
            w.send()
        elif act < .8 or not w.batches:
            w.theirs()
        else:
            w.undo(w.r.choice(w.batches))
    for batch in list(reversed(w.batches)):
        w.undo(batch)
    left = w.state()  # what the person entered or changed, and nothing else
    assert set(left) == {i for i, m in w.model.items() if m["live"]}
    assert all(m["theirs"] or m["at"] > 0 for m in w.model.values() if m["live"])
    assert all(as_it_was(left[i])["details"] is None and not any(said_in(left[i]))
               for i, m in w.model.items() if m["live"] and m["theirs"] and m["at"] == 0)


SPARE, PAUSE = [{"reps_left": n} for n in range(5)], [{"rest_s": 60}, {"rest_s": 180}]


@pytest.mark.parametrize("said, file, now", [
    ([{}, {}], [SPARE[2] | PAUSE[0], SPARE[1] | PAUSE[1]], [SPARE[2] | PAUSE[0], SPARE[1] | PAUSE[1]]),
    ([SPARE[1]], [SPARE[2] | PAUSE[0]], [SPARE[1] | PAUSE[0]]),
    ([SPARE[1], {}], [SPARE[2] | PAUSE[0], PAUSE[1]], [SPARE[1] | PAUSE[0], PAUSE[1]]),
    ([SPARE[1], SPARE[3]], [SPARE[2] | PAUSE[0], SPARE[4] | PAUSE[1]], [SPARE[1] | PAUSE[0], SPARE[3] | PAUSE[1]]),
    ([SPARE[1], SPARE[3]], [SPARE[3] | PAUSE[0], SPARE[1] | PAUSE[1]], [SPARE[1] | PAUSE[1], SPARE[3] | PAUSE[0]]),
    ([SPARE[0], {"warm_up": True}], [{"warm_up": True} | PAUSE[0], SPARE[0] | PAUSE[1]], [SPARE[0], {"warm_up": True}]),
], ids=["nothing said", "one set", "said otherwise of one", "said otherwise of both", "the other way round",
        "the other way round, in other words"])
def test_equal_sets_said_by_hand_go_by_their_place_unless_what_is_said_is_another_s(person, said, file, now):
    ok(services.log_lifts(person, {"date": DAY, "sets": [
        {"exercise": SQUAT, "weight_kg": 100, "reps": 5, **({"details": x} if x else {})} for x in said]}, "claude"))
    imported(person, workout(*(one(**x) for x in file)))
    [after] = entries(person)
    assert said_in(after) == now


def test_what_a_file_filled_is_taken_out_in_as_many_statements_for_many_workouts_as_for_a_few(person):
    asked = []
    for first, many in ((0, 6), (10, 30)):  # more than the 5 the undo's page names one by one
        days = [(date.fromisoformat(DAY) - timedelta(days=first + n)).isoformat() for n in range(many)]
        imported(person, *(workout(on=day) for day in days))
        batch = imported(person, *(workout(one(reps_left=2), on=day, effort=7) for day in days))
        assert sum(said_of(row) == {"effort": 7} and said_in(row) == [{"reps_left": 2}] for row in entries(person)) == many
        with statements() as seen:
            undone(person, batch)
        asked.append(len(seen))
        assert not any(said_of(row) or any(said_in(row)) for row in entries(person))
    assert asked[0] == asked[1]


def test_the_readme_names_every_file_beside_it(person):
    files = ok(export.export_data(person))["files"]
    assert [name for name in files if f"  {name} " not in files["README.txt"].replace("\n", " ")] == ["README.txt"]


def test_the_readme_says_how_many_versions_are_kept(person):
    """As common._trim keeps them: 10 of edits and undos, and 10 of deletes and restores."""
    at = ok(services.log_bodyweight(person, {"kg": 80, "date": DAY}, "claude"))["id"]
    for n in range(12):
        ok(change.edit_entry(person, "bodyweight", at, {"kg": 80.1 + n / 10}, "web"))
    for _ in range(7):
        ok(services.delete_entry(person, "bodyweight", at, "web"))
        ok(services.restore_entry(person, "bodyweight", at, "web"))
    kept = [row["action"] for row in csv.DictReader(io.StringIO(ok(export.export_data(person))["files"]["weight_revisions.csv"]))]
    assert [kept.count(why) for why in ("edit", "delete", "restore")] == [10, 5, 5] and len(kept) == 20
