"""One row for each kind, setting, area and question (contract figures-phase-1, 1q): what a table says of one holds in every
place that reads the table, on the surface with every store switched and on the one with none. Synthetic data only; no
network; in-process clients only."""
import csv
import io
from datetime import timedelta

import pytest

from app import db, items, measure_store, reading, rules, services, shape_store, wants, web
from app.models import User
from app.services import account, day_facts, entries, export, fields, happened, taken
from tests import signed_in
from tests.test_calllog import rows
from tests.test_notes_entries import climb, log_waist, log_weight
from tests.test_pieces_exits import EARLIER, made, now_at
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, only_user, post, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

TODAY, YESTERDAY = DAY.isoformat(), (DAY - timedelta(days=1)).isoformat()
# For every kind of entry a page brings back, one change of it.
CHANGE = {"bodyweight": {"kg": 81}, "measurement": {"value": 82}, "lift_session": {"notes": "slow"}, "food_entry": {"kcal": 510},
          "cardio_entry": {"minutes": 31}, "climb": {"attempts": 5}, "day": {"state": "missed"}, "event": {"word": "a cold"},
          "number": {"value": 6}, "taken": {"form": "scoop"}}
HAPPENED = {"event": {"about": "ill", "word": "flu"}, "number": {"about": "energy", "value": 7}}
# The kinds with one live entry a day once every store has switched: a day holds several of any other, weigh-ins too.
ALONE = {"measurement", "day"}
each = pytest.mark.parametrize("kind", tuple(web.PAGE_KINDS))


def one(uid, kind: str, on: str = TODAY) -> int:
    if kind == "day":
        return ok(day_facts.log_day(uid, {"date": on, "state": "rest"}, "claude"))["id"]
    if kind == "taken":
        return ok(taken.log(uid, {"date": on, "name": "Zorb", "count": 1, "form": "pill"}, "claude"))["id"]
    if kind in HAPPENED:
        return ok(happened.log(uid, kind, {"date": on, **HAPPENED[kind]}, "claude"))["id"]
    entry_id = made(uid, kind)
    if on != TODAY:
        changed(uid, kind, entry_id, {"date": on})
    return entry_id


def another(uid, kind: str) -> int:
    """A second one, that is no repeat of the first."""
    if kind == "climb":  # recorded once a key
        return climb(uid, "climb-key-two")
    if kind == "bodyweight":
        return ok(log_weight(uid, kg=84))["id"]
    return ok(log_waist(uid, value=90))["id"] if kind == "measurement" else one(uid, kind)


def changed(uid, kind: str, entry_id: int, change: dict, by: str = "claude") -> dict:
    return ok(services.edit_entry(uid, kind, entry_id, {**change, "revision": int(now_at(uid, kind, entry_id))}, by))


def entry(uid, kind: str, entry_id: int) -> dict:
    return services.get_entry(uid, kind, entry_id)["entry"]


def revision(uid, kind: str, entry_id: int) -> int:
    with db.new_session() as s:
        return s.get(entries._deletable()[kind], entry_id).revision


def held(uid, kind: str, entry_id: int) -> dict:
    """An entry without what a change of it moves on by itself."""
    return {k: v for k, v in entry(uid, kind, entry_id).items() if k not in ("revision", "updated_at")}


# ---------------------------------------------------------------- a kind's row

def test_every_kind_has_a_row_wherever_kinds_are_told_apart(site):  # noqa: F811
    assert set(web.PAGE_KINDS) == set(items.KINDS) == set(CHANGE) == {*entries.entry_kinds(), "climb", "day", *HAPPENED, "taken"}
    assert {kind for kind, model in entries._deletable().items() if entries._live_unique(model)} <= set(entries.DAY_TAKEN)


@each
def test_an_edit_is_undone_and_a_delete_brought_back_for_every_kind(site, kind):  # noqa: F811
    _, _, uid, _ = site
    entry_id = one(uid, kind)
    before = held(uid, kind, entry_id)
    for by in ("claude", "web"):
        changed(uid, kind, entry_id, CHANGE[kind], by)
        assert held(uid, kind, entry_id) != before
        back = ok(services.restore_entry(uid, kind, entry_id, by, undo_edit=True, revision=revision(uid, kind, entry_id)))
        assert back["undone"] is True and back["replaced"] == [] and held(uid, kind, entry_id) == before
        moved = revision(uid, kind, entry_id)
        ok(services.delete_entry(uid, kind, entry_id, "web", revision=moved))
        assert "error" in services.get_entry(uid, kind, entry_id) and revision(uid, kind, entry_id) == moved + 1
        back = ok(services.restore_entry(uid, kind, entry_id, by, revision=moved + 1))
        assert back["restored"] is True and back["replaced"] == [] and held(uid, kind, entry_id) == before
    now = revision(uid, kind, entry_id)  # a form drawn before the last change saves nothing
    out = services.edit_entry(uid, kind, entry_id, {**CHANGE[kind], "revision": now}, "web", "2020-01-01T00:00:00+00:00")
    assert out["error"] == "entry_changed" and revision(uid, kind, entry_id) == now


@each
def test_a_day_taken_since_stops_an_undo_and_a_page_s_restore_for_the_kinds_with_one_a_day_and_no_other(site, kind):  # noqa: F811
    _, _, uid, _ = site
    entry_id = one(uid, kind)
    changed(uid, kind, entry_id, {"date": EARLIER})
    there = another(uid, kind)
    out = services.restore_entry(uid, kind, entry_id, "claude", undo_edit=True, revision=revision(uid, kind, entry_id))
    if kind not in ALONE:
        assert ok(out)["undone"] is True and entry(uid, kind, entry_id)["date"] == TODAY
        ok(services.delete_entry(uid, kind, entry_id, "web", revision=revision(uid, kind, entry_id)))
        back = ok(services.restore_entry(uid, kind, entry_id, "web", revision=revision(uid, kind, entry_id)))
        assert back["replaced"] == [] and entry(uid, kind, there)["date"] == TODAY
        return
    assert (out["error"], out["entry_id"]) == ("day_taken", there) and "send the same call again" in out["fix"]
    assert entry(uid, kind, entry_id)["date"] == EARLIER and entry(uid, kind, there)["date"] == TODAY
    changed(uid, kind, there, {"date": YESTERDAY})
    changed(uid, kind, entry_id, {"date": TODAY})
    ok(services.delete_entry(uid, kind, entry_id, "web", revision=revision(uid, kind, entry_id)))
    changed(uid, kind, there, {"date": TODAY})
    out = services.restore_entry(uid, kind, entry_id, "web", revision=revision(uid, kind, entry_id))
    assert (out["error"], out["entry_id"]) == ("day_taken", there) and "then restore this one again" in out["fix"]
    assert "error" in services.get_entry(uid, kind, entry_id)
    was = revision(uid, kind, there)  # an assistant's restore swaps the two
    back = ok(services.restore_entry(uid, kind, entry_id, "claude", revision=revision(uid, kind, entry_id)))
    assert [r["id"] for r in back["replaced"]] == [there]
    assert revision(uid, kind, there) == was + 1 and "error" in services.get_entry(uid, kind, there)


@each
def test_a_page_deletes_brings_back_and_names_every_kind(site, kind):  # noqa: F811
    http, _, uid, _ = site
    entry_id = one(uid, kind)
    page = http.get(f"/entries/{kind}/{entry_id}/delete")
    assert page.status_code == 200 and f"Delete {web.PAGE_KINDS[kind].words.lower()}" in page.text
    stale = post(http, f"/entries/{kind}/{entry_id}/delete")
    assert stale.status_code == 409 and "changed since" in stale.text  # a form with no revision
    for path in ("delete", "restore"):
        assert post(http, f"/entries/{kind}/999999/{path}").status_code == 404
    gone = post(http, f"/entries/{kind}/{entry_id}/delete", revision=str(revision(uid, kind, entry_id)))
    assert gone.status_code == 303 and "error" in services.get_entry(uid, kind, entry_id)
    back = post(http, f"/entries/{kind}/{entry_id}/restore", revision=str(revision(uid, kind, entry_id)))
    assert back.status_code == 303 and entry(uid, kind, entry_id)
    named = f"{web.PAGE_KINDS[kind].words} "
    assert web.day_strip({"deleted": f"{kind}:{entry_id}:2"})["words"] == f"{named}deleted."
    assert web.day_strip({"restored": kind})["words"] == f"{named}restored."


# ---------------------------------------------------------------- a setting's row

SENT = {"time_zone": ("Asia/Kolkata", "Europe/London"), "calorie_target_kcal": (2000, None), "target_sessions_per_week": (4, None),
        "add_back_exercise_kcal": (True, False), "weight_unit": ("lb", "kg"),
        "distance_unit": ("mi", "km"), "suggest_questions": (False, True),
        **{question.name: (question.choices[0].value, None) for question in wants.QUESTIONS}}


def test_a_setting_is_checked_kept_read_and_said_by_its_row(site):  # noqa: F811
    _, _, uid, _ = site
    goal = ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "start_value": 80, "target_date": "2027-06-01"}, "web"))["id"]
    given = {**SENT, "towards": (None, [f"goal:{goal}"])}  # what they work towards: a skip, which takes no order back, then one
    kept_as = {f"goal:{goal}": (("goal", goal),)}
    for name, row in account.SETTABLE.items():
        for value in given.get(name, (40, None)):
            out = ok(services.update_settings(uid, {name: value}, "web"))
            assert out["changed"] == [name] and out["summary"].startswith(f"{row.said(value)}. Today is ")
            with db.new_session() as s:
                assert row.read(s, s.get(User, uid)) == (kept_as[value[0]] if name == "towards" and value else value)
            assert ok(services.update_settings(uid, {name: value}, "web"))["changed"] == []
        refused = services.update_settings(uid, {name: {"a": 1}}, "web")
        assert refused["error"] == row.check({"a": 1})[1]["error"]


# ---------------------------------------------------------------- the areas of data

def test_every_area_is_in_the_one_list_and_says_when_it_is_there(site):  # noqa: F811
    assert [a["area"] for a in ok(services.what_is_logged(site[2]))["areas"]] == list(fields.AREAS)


# ---------------------------------------------------------------- the export

def account_row(files: dict) -> dict:
    [row] = csv.DictReader(io.StringIO(files["account.csv"].lstrip("\ufeff")))
    return row


def named_in(readme: str) -> set[str]:
    """The files README.txt has words for: each name that starts one."""
    return {line.split()[0] for line in readme.splitlines() if line.startswith("  ") and line[2:3].strip()}


def test_every_account_has_the_same_columns_and_the_readme_names_the_files_that_are_there(site):  # noqa: F811
    _, _, uid, _ = site
    seen = []
    for on, asked in ((True, False), (False, False), (True, True)):
        ok(services.update_settings(uid, {"suggest_questions": on}, "web"))
        if asked:
            with db.session_scope() as s:
                s.add(shape_store.QuestionAsked(user_id=uid, name="food", about_date=DAY, asked_on=DAY, created_at=db.utcnow()))
        files = services.export_data(uid)["files"]
        row = account_row(files)
        assert list(row) == [*export.ACCOUNT_COLUMNS, "suggest_questions"] and row["suggest_questions"] == str(on).lower()
        assert ("questions_asked.csv" in files) is asked
        assert {name for name in export.FILE_WORDS if name in files} == named_in(files["README.txt"]) & set(export.FILE_WORDS)
        seen.append(files["README.txt"].split("Deleted rows are included")[0].replace(export.ASKED_FILE, ""))
    assert len(set(seen)) == 1 and "suggest_questions is true while" in seen[0]


def test_the_readme_names_each_file_when_it_is_there_and_only_then(site):  # noqa: F811
    known = {export.OWN_FILE_NAME, export.BATCHES_FILE_NAME, export.MAPPINGS_FILE_NAME, export.UNWRITTEN_FILE_NAME,
             "day_facts.csv", export.ASKED_FILE_NAME, export.MANIFEST_NAME}
    assert not named_in(export._readme(export.FILE_WORDS, ())) & known
    for name in known:
        assert named_in(export._readme(export.FILE_WORDS, (name,))) & known == {name}


# ---------------------------------------------------------------- names

def test_every_other_name_of_over_is_taken(site):  # noqa: F811
    http, token, uid, _ = site
    raw(http, token, "whoami")
    ok(services.log_measurement(uid, {"kind": "sleep_hours", "value": 7}, "web"))
    [names] = reading.NAMES["figures"]
    assert set(names) == {"over", "period", "time", "timeframe", "time_frame", "time_range", "date_range", "range", "since", "last"}
    for name in names:
        said, start = {"since": ("1 june", "2026-06-01"), "last": ("week", "2026-12-07")}.get(name, ("this month", "2026-12-01"))
        out = call(http, token, "get_figures", show="sleep", **{name: said})
        assert out.get("from") == start and "note" not in out, (name, out)


def test_a_measurement_s_link_name_is_its_words_joined():
    assert rules.link_name("resting_hr") == "resting-heart-rate" and rules.link_name("waist") == "waist"
    names = [rules.link_name(kind) for kind in rules.KIND_WORDS]
    assert len(set(names)) == len(names) and not [n for n in names if " " in n or n != n.lower()]
    assert set(measure_store.ADDING) <= set(rules.KIND_WORDS)


# ---------------------------------------------------------------- one edit and one undo, the same words for every kind

LABEL = {"bodyweight": "Weigh-in", "measurement": "Measurement", "lift_session": "Lift session", "food_entry": "Food entry",
         "cardio_entry": "Cardio entry", "climb": "Climb", "day": "Kind of day", "event": "Logged event", "number": "Logged number",
         "taken": "Something you took or did"}
SAID = {"bodyweight": "weight from 80 kg to 81 kg", "measurement": "value from 80 cm to 82 cm", "lift_session": "notes changed",
        "food_entry": "calories from 500 kcal to", "cardio_entry": "time from 30:00 to 31:00", "climb": "attempts from 3 to 5",
        "day": "state from rest day to missed workout", "event": "word from 'flu' to 'a cold'", "number": "value from 7 of 10 to 6 of 10",
        "taken": "form from 'pill' to 'scoop'"}


def edited(uid, kind: str, entry_id: int, **change) -> dict:
    return services.edit_entry(uid, kind, entry_id, {**change, "revision": revision(uid, kind, entry_id)}, "claude")


@each
def test_an_edit_names_every_wrong_field_and_what_the_kind_can_change(site, kind):  # noqa: F811
    _, _, uid, _ = site
    entry_id, noun = one(uid, kind), LABEL[kind].lower()
    was, fields = revision(uid, kind, entry_id), ", ".join(entries.editable(kind))
    out = edited(uid, kind, entry_id, colour="red", mood="good", **CHANGE[kind])
    assert [e["message"] for e in out["errors"]] == [f"'{f}' cannot be edited on a {noun}." for f in ("colour", "mood")]
    assert out["error"] == "invalid_field" and out["fix"] == f"A {noun} can change: {fields}."
    none = edited(uid, kind, entry_id)
    assert (none["error"], none["fix"]) == ("nothing_to_change", f"Give one or more of: {fields}.")
    late = edited(uid, kind, entry_id, date="2099-01-01", notes=5)
    assert [e["error"] for e in late["errors"]] == ["date_in_future", "invalid_field"]
    assert revision(uid, kind, entry_id) == was


@each
def test_an_edit_says_what_went_from_what_to_what_and_the_same_again_changes_nothing(site, kind):  # noqa: F811
    _, _, uid, _ = site
    entry_id = one(uid, kind)
    out = ok(edited(uid, kind, entry_id, **CHANGE[kind]))
    assert out["summary"].startswith(f"{LABEL[kind]} changed: {SAID[kind]}"), out["summary"]
    assert {k: out["after"][k] for k in CHANGE[kind]} == CHANGE[kind]  # what it is now, for a food too, whose sentence says what it was
    was = revision(uid, kind, entry_id)
    again = ok(edited(uid, kind, entry_id, **CHANGE[kind]))
    assert again["changed"] == [] and again["before"] == again["after"] and revision(uid, kind, entry_id) == was
    assert again["summary"] == f"{LABEL[kind]}: nothing changed. Every value given is already stored."


@each
def test_an_edit_that_sends_an_entry_s_own_day_with_it_is_taken_however_long_ago_it_is(site, kind):  # noqa: F811
    _, _, uid, _ = site
    entry_id, long_ago = one(uid, kind), DAY - timedelta(days=rules.OLDEST_DAYS + 30)
    with db.session_scope() as s:
        s.get(entries._deletable()[kind], entry_id).date = long_ago
    out = edited(uid, kind, entry_id, date=long_ago.isoformat(), **CHANGE[kind])
    assert "error" not in out and "date" not in out["changed"], out
    assert edited(uid, kind, entry_id, date=(long_ago - timedelta(days=1)).isoformat())["error"] == "date_too_old"


@each
def test_an_edit_is_undone_once_and_still_after_a_delete_and_a_restore(site, kind):  # noqa: F811
    _, _, uid, _ = site
    entry_id = one(uid, kind)
    before = held(uid, kind, entry_id)
    none = services.restore_entry(uid, kind, entry_id, "claude", undo_edit=True)
    assert (none["error"], none["fix"]) == ("nothing_to_undo", "Edit it with edit_entry.")
    ok(edited(uid, kind, entry_id, **CHANGE[kind]))
    ok(services.delete_entry(uid, kind, entry_id, "web"))
    ok(services.restore_entry(uid, kind, entry_id, "web"))
    back = ok(services.restore_entry(uid, kind, entry_id, "claude", undo_edit=True))
    assert back["undone"] is True and held(uid, kind, entry_id) == before
    assert back["summary"] == f"{LABEL[kind]}: the edit was undone."
    was = revision(uid, kind, entry_id)
    again = ok(services.restore_entry(uid, kind, entry_id, "claude", undo_edit=True))
    assert (again["undone"], again["duplicate"], again["entry"]) == (False, True, entry(uid, kind, entry_id))
    assert again["summary"] == f"{LABEL[kind]}: the last edit was already undone, so nothing changed."
    assert again["note"].endswith("To change it, use edit_entry.") and revision(uid, kind, entry_id) == was
    assert services.restore_entry(uid, kind, entry_id, "me", undo_edit=True)["error"] == "invalid_by"
    assert services.edit_entry(uid, kind, entry_id, CHANGE[kind], "me")["error"] == "invalid_by"


@each
def test_an_entry_moved_to_another_day_takes_its_zone_from_now_and_leaves_its_time(site, kind):  # noqa: F811
    _, _, uid, clock = site
    entry_id, model = one(uid, kind), entries._deletable()[kind]

    def when() -> tuple:
        with db.new_session() as s:
            row = s.get(model, entry_id)
            return row.occurred_at, row.original_time, row.zone

    with db.session_scope() as s:
        row = s.get(model, entry_id)
        row.occurred_at, row.original_time, row.zone = clock[0], clock[0].isoformat(), "Asia/Tokyo"
        s.get(User, uid).time_zone = "Europe/London"
    first = when()
    ok(edited(uid, kind, entry_id, **CHANGE[kind]))
    assert when() == first  # the day is the same: so is its time
    ok(edited(uid, kind, entry_id, date=EARLIER))
    assert when() == (None, None, "Europe/London")
    ok(services.restore_entry(uid, kind, entry_id, "claude", undo_edit=True))
    assert when() == first


# ---------------------------------------------------------------- a page's change, and the row it leaves

def forms(uid, kind: str) -> dict:
    """{what a page does: (its address, what its form sends)} for one kind of thing a person keeps, a revision aside."""
    if kind == "food":
        made_one = ok(services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude"))["id"]
        sent = {"serving_label": "1 roti", "kcal_per_serving": "130"}
        return {"save_food": (f"/foods/{made_one}/edit", sent), "delete_entry": (f"/foods/{made_one}/delete", {})}
    if kind == "goal":
        goal = ok(services.set_goal(uid, {"kind": "bodyweight", "start_value": 80, "target_value": 75, "target_date": "2027-06-01"}, "claude"))
        return {"set_goal": (f"/goals/{goal['goal']['id']}/status", {"status": "abandoned"})}
    if kind in ("routine", "program"):
        routine = ok(services.save_routine(uid, {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 8}]},
                                           "claude"))["id"]
        program = ok(services.save_program(uid, {"name": "PPL", "blocks": [{"weeks": 4, "days": [
            {"weekday": "monday", "routine": "Push"}]}]}, "claude"))["id"]
        at = f"/routines/{routine}" if kind == "routine" else f"/routines/program/{program}"
        return {"delete_entry": (f"{at}/delete", {})}
    entry_id = one(uid, kind)
    edit = {"edit_entry": (f"/entries/{kind}/{entry_id}/edit", {k: str(v) for k, v in CHANGE[kind].items()})}
    return {**(edit if kind in web.EDIT_FIELDS else {}), "delete_entry": (f"/entries/{kind}/{entry_id}/delete", {})}


@pytest.mark.parametrize("kind", [*web.PAGE_KINDS, "food", "goal", "routine", "program"])
def test_a_page_s_change_with_no_revision_or_an_old_one_is_refused_and_leaves_its_row(site, kind):  # noqa: F811
    """As an assistant's does: the owner can see that a change was turned away, whichever page it came from."""
    http, _, uid, _ = site
    for function, (address, sent) in forms(uid, kind).items():
        for old in ({}, {"revision": ""}, {"revision": "7"}):
            before = len(rows())
            refused = post(http, address, **sent, **old)
            assert refused.status_code == 409, (address, old, refused.status_code)
            [row] = rows()[before:]
            assert (row.function, row.caller, row.outcome) == (function, "web", "refused"), (address, old)
            assert "other[" not in row.tried and ("revision" in row.tried.split()) is (old == {"revision": "7"}), row.tried


def test_a_page_s_row_names_what_was_sent_and_nothing_the_page_put_there_itself(site):  # noqa: F811
    http, _, uid, _ = site
    entry_id = one(uid, "bodyweight")
    assert post(http, f"/entries/bodyweight/{entry_id}/delete", revision=str(revision(uid, "bodyweight", entry_id))).status_code == 303
    assert rows()[-1].tried == "entry_id kind=bodyweight revision"


def test_the_date_error_says_a_day_is_taken_only_where_it_is():
    out_of_range = web.form_message("bodyweight", "date", None, "date_in_future")
    assert out_of_range == "That date cannot be used: choose a day up to today, from the last two years."
    assert web.form_message("measurement", "date", None, "day_taken").endswith(", with nothing else on it.")


def test_a_week_of_cardio_nobody_spoke_of_is_not_known_in_the_sentence_as_in_the_table(site):  # noqa: F811
    http, _, uid, _ = site
    ok(services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 40, "date": (DAY - timedelta(days=10)).isoformat()}, "claude"))
    sentence = "No training is logged in these 7 days."

    def week():
        training = signed_in.panel(http.get("/progress").text, "Last 28 days")
        row = signed_in.row(training, "Cardio in 7 days")
        return (signed_in.rows(training)["Cardio in 7 days"], signed_in.text(row.find_all("li")[0]),
                [signed_in.text(p) for p in row.find_all("p", "note")])
    assert week() == ("Not known", "17 Dec Lifts not known Cardio not known", [sentence])
    ok(services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 30, "date": TODAY}, "claude"))
    assert week() == ("30 min", "17 Dec 0 lift sessions 30 min of cardio", [])
