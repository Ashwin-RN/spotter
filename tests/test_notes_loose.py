"""Loose notes, T6, T7 and T15: a note may have no kind and no subject on the surface with every store switched; one on
nothing rides with advice for 14 days, then a word or a date finds it; a new note from an assistant says what it is
about, or it is not kept (N9). A surface with a store not switched answers as before. Synthetic data only; SQLite files
of the test's own; no network; in-process clients only."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db, memory_store, services
from app.services import memory
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures among them
    DAY, choose, notes as stored_notes, ok, person, raw, site, switched, texts, versions,
)
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

FLAT = "Felt flat all week, new job."
MILK = "No milk with breakfast."
TODAY = DAY.isoformat()
RIDES = "It comes with advice through {}, then only a search finds it. To keep it with advice, send subject with edit_entry."
PAST = ("It is past its 14 days, so only a search finds it. To bring it with advice, send subject with "
        "edit_entry.")
OLDER = "Older loose notes: send filters.query, or from_date and to_date."
SHORT = {"code": "ask_first", "message": "Not saved: the note does not say what it is about.",
         "fix": "Ask the person what this changes about their training, food or body, then send it with that subject. "
                "If it changes none of them, do not save it. A remark on a day goes with its date, today's too."}


def day(back: int) -> str:
    return (DAY - timedelta(days=back)).isoformat()


@pytest.fixture
def shared(person):
    """An account that keeps its notes and shares them."""
    choose(person, True, True)
    return person


@pytest.fixture
def talk(site):
    """The same through MCP: call(function, **arguments), with the account's id and clock on it."""
    client, token, uid, clock = site
    choose(uid, True, True)

    def send(function, **arguments):
        return call(client, token, function, **arguments)
    send.uid, send.clock, send.client, send.token = uid, clock, client, token
    return send


def save(uid, text=FLAT, by="claude", **details):
    return memory.save(uid, {"text": text, **details}, by)


def read(uid, filters=None, **more):
    return memory.read(uid, {"area": "context", **({"filters": filters} if filters else {}), **more})


def edit(uid, out, by="claude", **changes):
    """An edit of the note the answer out names, with its revision as stored."""
    with db.new_session() as s:
        revision = s.get(memory_store.MemoryNote, out["id"]).revision
    return memory.edit(uid, out["id"], {**changes, "revision": revision}, by)


def zone(uid, name):
    ok(services.update_settings(uid, {"time_zone": name}, "web"))


# ---------------------------------------------------------------- T6: kept with no kind and no subject

def test_a_note_is_kept_with_no_kind_and_no_subject(shared):
    for i, nothing in enumerate(({}, {"kind": None, "subject": None}, {"kind": " ", "subject": ""})):
        out = ok(save(shared, f"{FLAT} {i}", **nothing))
        assert out["note"]["kind"] is None and out["note"]["subject"] is None, nothing
    assert ok(save(shared, MILK, kind="Fact", subject="Food"))["note"]["kind"] == "fact"


@pytest.mark.parametrize("sent, field", [({"kind": "wish"}, "kind"), ({"subject": "money"}, "subject"),
                                         ({"kind": 5}, "kind"), ({"subject": ["food"]}, "subject")])
def test_a_word_spotter_does_not_take_is_still_refused(shared, sent, field):
    out = save(shared, **sent)
    assert out["error"] == "invalid_field" and out["field"] == field
    assert stored_notes(shared) == 0


def test_for_date_still_needs_an_intention(shared):
    out = save(shared, for_date=TODAY)
    assert out["error"] == "invalid_field" and out["message"] == "for_date is for an intention."


# ---------------------------------------------------------------- the 14 days

@pytest.mark.parametrize("back, rides", [(0, True), (13, True), (14, False), (200, False)])
def test_a_loose_note_rides_through_its_14th_day(shared, back, rides):
    ok(save(shared, date=day(back)))
    want = [FLAT] if rides else []
    for filters in ({}, {"exercise": "Bench Press"}, {"subject": "food"}, {"history": True}, {"on": day(back)}):
        assert texts(ok(read(shared, filters))) == want, filters
    assert [n["text"] for n in memory.fitting(shared, exercise="Bench Press").get("context", [])] == want
    assert [n["text"] for n in memory.fitting(shared, subject="food").get("context", [])] == want


def test_the_days_are_counted_from_now_whatever_the_question_is_about(person, switched):
    """A read about an old day does not wake an old note, and one about a day to come does not end a new one."""
    _, clock = switched
    choose(person, True, True)
    ok(save(person))
    assert texts(ok(read(person, {"on": "2027-03-01"}))) == [FLAT]
    clock[0] += timedelta(days=13)
    assert texts(ok(read(person))) == [FLAT]
    clock[0] += timedelta(days=1)
    assert texts(ok(read(person))) == [] and texts(ok(read(person, {"on": TODAY}))) == []


def test_a_note_dated_tomorrow_by_a_flight_west_rides(shared):
    zone(shared, "Pacific/Kiritimati")  # already the next day there
    out = ok(save(shared))
    assert out["note"]["effective_on"] == (DAY + timedelta(days=1)).isoformat()
    zone(shared, "UTC")
    assert texts(ok(read(shared))) == [FLAT]
    assert [n["text"] for n in memory.fitting(shared)["context"]] == [FLAT]


@pytest.mark.parametrize("about", [{"subject": "training"}, {"exercise": "Bench Press"}, {"body_region": "chest"}])
def test_a_note_on_something_does_not_stop_after_14_days(shared, about):
    ok(save(shared, date=day(14), **about))
    assert texts(ok(read(shared, {"exercise": "Bench Press"}))) == [FLAT]
    assert "Older loose notes" not in ok(read(shared))["summary"]


# ---------------------------------------------------------------- found by a word or a date

def test_an_old_loose_note_is_found_by_its_words_and_by_its_dates(shared):
    ok(save(shared, date=day(21)))
    ok(save(shared, "A note of another day, no words in common", date=day(40)))
    for filters in ({"query": "job"}, {"query": "  JOB  flat "}, {"query": "new job."}):
        assert texts(ok(read(shared, filters))) == [FLAT], filters
    assert texts(ok(read(shared, {"query": "job holiday"}))) == []
    for dates in ({"from_date": day(21), "to_date": day(21)}, {"from_date": day(30)}):
        assert texts(ok(read(shared, **dates))) == [FLAT], dates
    assert texts(ok(read(shared, to_date=day(22)))) == ["A note of another day, no words in common"]
    assert len(texts(ok(read(shared, to_date=TODAY)))) == 2
    assert texts(ok(read(shared, {"query": "job"}, from_date=day(21), to_date=day(20)))) == [FLAT]
    assert texts(ok(read(shared, {"query": "job"}, from_date=day(20)))) == []
    # With a filter too: a word and a date narrow what the filter gives, a loose note fitting each question
    ok(save(shared, MILK, subject="food"))
    assert texts(ok(read(shared, {"subject": "body", "query": "job"}))) == [FLAT]
    assert texts(ok(read(shared, {"subject": "body", "query": "milk"}))) == []


def test_a_word_is_found_whatever_its_case_or_how_its_accent_is_written(shared):
    ok(save(shared, "Ate at the caf\u00e9, STRASSE side", date=day(30)))
    for query in ("CAFE\u0301", "caf\u00e9", "stra\u00dfe"):
        assert len(texts(ok(read(shared, {"query": query})))) == 1, query


@pytest.mark.parametrize("query, code", [("", "invalid_field"), ("   ", "invalid_field"), ("x" * 201, "invalid_field"),
                                         (5, "invalid_field"), (["job"], "invalid_field")])
def test_a_query_is_1_to_200_characters_of_text(shared, query, code):
    out = read(shared, {"query": query})
    assert out["error"] == code and out["field"] == "filters.query"
    assert "xxx" not in json.dumps(out)
    ok(read(shared, {"query": " " + "x" * 200 + " "}))


def test_the_dates_are_checked_and_named(shared):
    assert read(shared, from_date="last week")["field"] == "from_date"
    out = read(shared, from_date=TODAY, to_date=day(1))
    assert out["error"] == "invalid_date" and out["field"] == "from_date"
    ok(read(shared, from_date=TODAY, to_date=TODAY))
    out = read(shared, {"colour": "red"}, days=3)
    assert "query" in out["fix"] and "from_date" in out["fix"]


def test_a_read_that_leaves_an_older_loose_note_out_says_how_to_find_it(shared):
    ok(save(shared, MILK, subject="food"))
    assert not ok(read(shared))["summary"].endswith(OLDER)
    ok(save(shared, date=day(20)))
    for filters in ({}, {"subject": "food"}, {"exercise": "Squat"}, {"history": True}):
        assert ok(read(shared, filters))["summary"].endswith(" " + OLDER), filters
    assert ok(read(shared, view="markdown"))["summary"].endswith(OLDER)
    for asked in ({"filters": {"query": "milk"}}, {"from_date": day(3)}, {"to_date": TODAY}):
        assert OLDER not in ok(memory.read(shared, {"area": "context", **asked}))["summary"], asked


def test_an_ended_older_note_is_named_only_where_history_is_asked(shared):
    out = ok(save(shared, date=day(20)))
    ok(edit(shared, out, state="resolved"))
    assert OLDER not in ok(read(shared))["summary"]
    assert ok(read(shared, {"history": True}))["summary"].endswith(OLDER)
    assert texts(ok(read(shared, {"query": "job"}))) == []
    assert texts(ok(read(shared, {"query": "job", "history": True}))) == [FLAT]


def test_the_cursor_holds_to_its_words_its_dates_and_the_day(person, switched):
    _, clock = switched
    choose(person, True, True)
    for i in range(40):
        ok(save(person, f"{i} job " + "x" * 1_000))
    asked = {"from_date": day(3), "to_date": TODAY}
    first = ok(read(person, {"query": "job"}, **asked))
    assert not first["complete"]
    cursor = first["cursor"]
    assert ok(read(person, {"query": "job"}, cursor=cursor, **asked))["complete"]
    for filters, dates in (({"query": "job x"}, asked), ({}, asked), ({"query": "job"}, {**asked, "from_date": day(2)}),
                           ({"query": "job"}, {"from_date": day(3)})):
        assert read(person, filters, cursor=cursor, **dates)["error"] == "stale_cursor", (filters, dates)
    plain = ok(read(person, {"on": TODAY}))["cursor"]
    ok(read(person, {"on": TODAY}, cursor=plain))
    clock[0] += timedelta(days=1)  # after midnight the same question may draw from other notes
    assert read(person, {"on": TODAY}, cursor=plain)["error"] == "stale_cursor"


# ---------------------------------------------------------------- through MCP

def test_an_old_note_is_found_through_get_data_alone_and_among_queries(talk):
    ok(talk("log", kind="context", details={"text": FLAT}, date=day(21)))
    for asked in ({"filters": {"query": "job"}}, {"from_date": day(28), "to_date": day(14)},
                  {"filters": {"query": "job"}, "from_date": day(28), "to_date": day(14)}):
        assert texts(ok(talk("get_data", area="context", **asked))) == [FLAT], asked
        several = ok(talk("get_data", queries=[{"area": "context", **asked}, {"area": "context"}]))
        assert texts(several["results"][0]["result"]) == [FLAT] and texts(several["results"][1]["result"]) == []
    assert talk("get_data", area="context", filters={"query": "  "})["error"] == "invalid_field"


def test_null_clears_a_kind_and_a_subject_and_an_omitted_key_does_not(talk):
    out = ok(talk("log", kind="context", details={"text": MILK, "kind": "constraint", "subject": "food"}))
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["note"]["revision"], text="No milk."))
    assert (out["after"]["kind"], out["after"]["subject"]) == ("constraint", "food") and out["changed"] == ["text"]
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["after"]["revision"], subject=None))
    assert out["changed"] == ["subject"] and out["after"]["subject"] is None and out["after"]["kind"] == "constraint"
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["after"]["revision"], note_kind=None))
    assert out["changed"] == ["note_kind"] and out["after"]["kind"] is None
    # text and state sent as null have no meaning, and change nothing
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["after"]["revision"], subject="food",
                  text=None, state=None))
    assert out["changed"] == ["subject"]


# ---------------------------------------------------------------- what a save and an edit answer

def test_a_save_of_a_loose_note_says_how_long_it_rides(shared):
    assert ok(save(shared))["summary"] == "Note saved. " + RIDES.format((DAY + timedelta(days=13)).isoformat())
    assert ok(save(shared, "Until sooner", until=(DAY + timedelta(days=5)).isoformat()))["summary"].endswith(
        RIDES.format((DAY + timedelta(days=5)).isoformat()))
    assert ok(save(shared, "Until later", until=(DAY + timedelta(days=50)).isoformat()))["summary"].endswith(
        RIDES.format((DAY + timedelta(days=13)).isoformat()))
    assert ok(save(shared, "Three days old", date=day(3)))["summary"].endswith(RIDES.format(
        (DAY + timedelta(days=10)).isoformat()))
    assert ok(save(shared, "Its last day", date=day(13)))["summary"].endswith(RIDES.format(TODAY))
    assert ok(save(shared, "Past its days", date=day(14)))["summary"] == "Note saved. " + PAST


def test_an_intention_for_a_day_rides_no_longer_than_that_day(shared):
    """An intention leaves the advice after its day, so the line may not promise 14."""
    soon = (DAY + timedelta(days=2)).isoformat()
    assert ok(save(shared, kind="intention", for_date=soon))["summary"].endswith(RIDES.format(soon))
    assert ok(save(shared, "Gone by", kind="intention", for_date=day(1), date=day(2)))["summary"] == "Note saved."


def test_neither_line_is_given_for_a_note_that_does_not_come_with_advice_or_is_about_something(shared):
    for text, more in (("a", {"subject": "food"}), ("b", {"exercise": "Squat"}), ("c", {"body_region": "knee"}),
                       ("d", {"date": day(5), "until": day(1)}), ("e", {"date": day(30), "until": day(20)})):
        assert ok(save(shared, text, **more))["summary"] == "Note saved.", more
    out = ok(save(shared, "f"))
    assert ok(edit(shared, out, state="resolved"))["summary"] == "Note updated."
    assert ok(edit(shared, out, text="still ended"))["summary"] == "Note updated."


def test_an_edit_says_what_it_left_the_note_with(shared):
    out = ok(save(shared, subject="food"))
    assert ok(edit(shared, out, subject=None))["summary"].endswith(RIDES.format((DAY + timedelta(days=13)).isoformat()))
    assert ok(edit(shared, out, date=day(20)))["summary"] == "Note updated. " + PAST
    assert ok(edit(shared, out, subject="food"))["summary"] == "Note updated."
    out = ok(edit(shared, out, subject=None))
    assert out["after"]["effective_on"] == day(20) and out["summary"].endswith(PAST)


def test_the_persons_own_page_is_told_nothing_of_the_days(shared):
    out = ok(save(shared, by="web"))
    assert out["summary"] == "Note saved."
    assert ok(edit(shared, out, by="web", text="Changed on the page"))["summary"] == "Note updated."


# ---------------------------------------------------------------- no kind: rank, Markdown and ends

def test_a_note_with_no_kind_comes_last_and_under_its_own_heading(shared):
    ok(save(shared, "loose"))
    for kind in ("preference", "fact", "intention", "constraint"):
        ok(save(shared, kind, kind=kind, subject="food", date=day(1)))
    order = ["constraint", "intention", "fact", "preference", "loose"]
    assert texts(ok(read(shared))) == order
    assert [n["text"] for n in memory.own_notes(shared)["active"]] == order
    text = ok(read(shared, view="markdown"))["markdown"]
    assert text == memory.own_markdown(shared)
    assert [x for x in text.splitlines() if x.startswith("## ")] == [
        "## Constraints", "## Intentions", "## Facts", "## Preferences", "## Other notes"]


def test_the_first_heading_is_there_when_every_note_has_no_kind(shared):
    out = ok(save(shared))
    line = f"- {FLAT} (since {TODAY}; id {out['id']}, revision 1)"
    assert memory.own_markdown(shared) == f"# Notes\n\n## Other notes\n\n{line}\n"


def test_the_persons_page_and_download_show_an_old_loose_note(shared):
    ok(save(shared, date=day(300)))
    assert [n["text"] for n in memory.own_notes(shared)["active"]] == [FLAT]
    assert FLAT in memory.own_markdown(shared)
    with db.new_session() as s:
        assert [n["kind"] for n in memory.export(s, shared)["notes"]] == [None]


def test_a_note_with_no_kind_ends_as_resolved_alone(shared):
    out = ok(save(shared))
    for state in ("done", "cancelled"):
        refused = edit(shared, out, state=state)
        assert refused["error"] == "invalid_field" and refused["field"] == "state"
        assert "None" not in json.dumps(refused) and "no kind" in refused["message"]
    assert ok(edit(shared, out, state="resolved"))["after"]["state"] == "resolved"
    intention = ok(save(shared, MILK, kind="intention"))
    ok(edit(shared, intention, state="done"))
    refused = edit(shared, intention, note_kind=None)
    assert refused["field"] == "note_kind" and "None" not in json.dumps(refused)


def test_an_undo_brings_back_a_cleared_kind_and_subject_and_a_note_with_neither(shared):
    out = ok(save(shared, subject="food", kind="fact"))
    ok(edit(shared, out, subject=None, note_kind=None))
    back = ok(memory.restore(shared, out["id"], undo_edit=True, revision=2))
    assert (back["entry"]["kind"], back["entry"]["subject"]) == ("fact", "food")
    loose = ok(save(shared, MILK))
    ok(edit(shared, loose, subject="food"))
    assert ok(memory.restore(shared, loose["id"], undo_edit=True, revision=2))["entry"]["subject"] is None


def test_the_same_loose_note_sent_twice_is_one(shared):
    first = ok(save(shared))
    again = ok(save(shared))
    assert again["duplicate"] is True and again["id"] == first["id"] and stored_notes(shared) == 1


# ---------------------------------------------------------------- a surface with a store not switched

@pytest.mark.parametrize("mixed", ["notes, no food"], indirect=True)
def test_mixed_the_note_store_answers_as_before(mixed):
    client, token, uid = mixed
    zone(uid, "UTC")
    choose(uid, True, True)
    assert save(uid, subject="body")["note"]["kind"] == "fact"
    out = save(uid)
    assert out["error"] == "missing_field" and out["message"] == "A note needs subject."
    assert out["fix"] == "Send subject: aims, body, food, training, life, gaps."
    out = call(client, token, "log", kind="context", details={"text": MILK})
    assert out["message"] == "A note needs subject."  # and N9 is not asked
    assert ok(call(client, token, "log", kind="context", details={"text": MILK, "subject": "life"}))["note"][
        "subject"] == "life"
    out = read(uid, {"query": "job"})
    assert out["message"] == "query is not a filter of area context."
    assert out["fix"] == "Filter by exercise, subject, on, history."
    for name in ("from_date", "to_date"):
        out = read(uid, **{name: TODAY})
        assert out["message"] == f"area context does not take {name}."
        assert out["fix"] == "Send filters (exercise, subject, on, history), cursor and view."
    note = ok(read(uid, {"subject": "body"}))["relevant"][0]
    for field in ("note_kind", "subject"):
        out = memory.edit(uid, note["id"], {field: None, "revision": 1})
        assert out["error"] == "missing_field" and out["message"] == f"A note needs {field}."
    published = json.dumps(listed(client, token))
    assert '"Note"' in published and "LooseNote" not in published


# ---------------------------------------------------------------- T7: the two choices

def test_keep_off_erases_the_loose_notes_and_leaves_every_entrys_note(talk):
    ok(talk("log", kind="context", details={"text": FLAT}, date=TODAY))
    ok(talk("log", kind="bodyweight", details={"kg": 80}, notes="after a flight"))
    ok(talk("log", kind="cardio", parts=[{"movement": "Treadmill run", "minutes": 30}], notes="easy"))
    choose(talk.uid, False, False)
    assert stored_notes(talk.uid) == 0 and versions(talk.uid) == 0
    text = json.dumps(ok(talk("get_log")))
    assert "after a flight" in text and "easy" in text and FLAT not in text


READS = (("get_data", {"area": "context"}), ("get_data", {"area": "context", "filters": {"query": "job"}}),
         ("get_data", {"area": "context", "from_date": day(30)}), ("get_trends", {"context": True}),
         ("get_goals", {"context": True}))


def test_share_off_answers_the_same_with_and_without_loose_notes(talk):
    choose(talk.uid, True, False)
    before = [raw(talk.client, talk.token, f, **a) for f, a in READS]
    saved = [raw(talk.client, talk.token, "log", kind="context", details={"text": text}, date=on)
             for text, on in ((FLAT, day(20)), (MILK, TODAY))]
    assert stored_notes(talk.uid) == 2
    assert set(saved) == {raw(talk.client, talk.token, "log", kind="context", details={"text": "x", "subject": "food"})}
    assert "advice" not in saved[0]
    assert [raw(talk.client, talk.token, f, **a) for f, a in READS] == before


# ---------------------------------------------------------------- T15: N9, what a new note from an assistant is about

ABOUT = ("aims", "body", "food", "training", "gaps")
SAYS = {"exercise": "Squat", "body_region": "knee", "date": TODAY, "for_date": TODAY}


def log_note(talk, **details):
    """log with kind context; date goes at the top of log, every other field in details."""
    on = {"date": details.pop("date")} if "date" in details else {}
    if "for_date" in details:
        details["kind"] = "intention"
    return talk("log", kind="context", details={"text": FLAT, **details}, **on)


@pytest.mark.parametrize("sent", [
    {"subject": "life"}, {"subject": " LIFE "}, *({"subject": "life", k: v} for k, v in SAYS.items()), {},
    {"subject": None}, {"subject": "  "}, {"exercise": None}, {"exercise": " "}, {"body_region": None},
    {"kind": "fact"}, {"until": TODAY}], ids=str)
def test_a_new_note_that_does_not_say_what_it_is_about_is_refused(talk, sent):
    out = log_note(talk, **sent)
    assert (out["error"], out["message"], out["fix"], out["field"]) == (
        SHORT["code"], SHORT["message"], SHORT["fix"], "subject"), out
    assert "proposal" not in out and stored_notes(talk.uid) == 0


@pytest.mark.parametrize("sent", [*({"subject": s} for s in ABOUT), *({k: v} for k, v in SAYS.items()),
                                  {"subject": None, "date": TODAY}, {"subject": "", "date": TODAY}], ids=str)
def test_a_subject_or_one_of_the_four_says_it(talk, sent):
    out = ok(log_note(talk, **sent))
    assert out["note"]["subject"] == (sent.get("subject") or None) and stored_notes(talk.uid) == 1


def test_the_refusal_is_the_same_bytes_for_both_faults_and_whatever_is_stored(talk):
    faults = [{"text": FLAT}, {"text": FLAT, "subject": "life"}]

    def answers():
        return {raw(talk.client, talk.token, "log", kind="context", details=d) for d in faults}
    first = answers()
    assert len(first) == 1
    for i in range(3):
        ok(log_note(talk, text=f"{FLAT} {i}", subject="food"))
    assert answers() == first
    choose(talk.uid, True, False)
    assert answers() == first
    choose(talk.uid, False, False)  # after the gate: with keep off the one refusal answers, whatever is sent
    assert [json.loads(a)["error"] for a in answers()] == ["not_allowed"]


def test_a_word_spotter_does_not_take_is_left_to_its_own_refusal(talk):
    out = log_note(talk, subject="money")
    assert out["error"] == "invalid_field" and len(out["errors"]) == 1


def test_a_replacement_says_it_too_and_the_old_note_stands_until_it_does(talk):
    old = ok(log_note(talk, subject="food"))
    assert log_note(talk, supersedes=old["id"])["error"] == "ask_first"
    with db.new_session() as s:
        assert s.scalar(select(memory_store.MemoryNote.state).where(
            memory_store.MemoryNote.id == old["id"])) == "active"


def test_nothing_else_is_asked_what_it_is_about(talk):
    """The person's page, an edit, a restore and an undo."""
    ok(memory.save(talk.uid, {"text": MILK}, "web"))
    life = ok(memory.save(talk.uid, {"text": FLAT, "subject": "life"}, "web"))
    out = ok(talk("log", kind="context", details={"text": "Trains at home", "subject": "training"}))
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=1, subject="life"))
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=2, subject="training"))
    assert ok(talk("restore_entry", kind="context", entry_id=out["id"], revision=3, undo_edit=True))["entry"][
        "subject"] == "life"
    ok(memory.delete(talk.uid, life["id"], "web", revision=1))
    assert ok(talk("restore_entry", kind="context", entry_id=life["id"], revision=2))["entry"]["subject"] == "life"


@pytest.mark.parametrize("sent, says", [({}, False), ({"subject": "life", "date": TODAY}, False),
                                        ({"subject": "money"}, True), ({"subject": 5}, True), ({"for_date": ""}, False),
                                        ({"date": TODAY}, True), ({"text": "life and training"}, False)])
def test_says_about_judges_the_fields_and_never_the_text(sent, says):
    assert memory.says_about(sent) is says
