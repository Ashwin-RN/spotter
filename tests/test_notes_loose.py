"""Loose notes, T6, T7 and T15, as the notebook has them (docs/contracts/notebook.md): a note may have no kind; a passing
one rides with advice for 14 days, then what it is about, a word, a date or its history finds it; a new note from an
assistant says what it is about and how long it lasts, or it is not kept. Synthetic data only; SQLite files of the test's
own; no network; in-process clients only."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db, memory_store, services
from app.services import memory
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures among them
    DAY, choose, notes as stored_notes, ok, person, raw, site, switched, texts, versions,
)
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

FLAT = "Felt flat all week, new job."
MILK = "No milk with breakfast."
TODAY = DAY.isoformat()
RIDES = "Kept{}, about {}. It goes along with answers about that through {}, and is found by a search after."
STAYS = "Kept{}, about {}. It goes along with answers about that until they change it."
PAST = "Its last day, {}, is past, so it goes along with no answer. A search by filters.about finds it."
TELL = "Say in your reply, in a few words, that you kept it and that they can tell you to drop it. Ask nothing more about it."
OLDER = "Notes past their last day were left out: filters.about, filters.query or from_date and to_date find them."
NO_ABOUT = ("missing_field", "A note says what it is about.",
            "Send details.about: a list of names, such as shoulder, bench, sleep or travel.", "about")
NO_LASTS = ("missing_field", "A note says how long it holds.",
            "Send details.lasts, one of three: 'until changed' (an aim, a rule, a habit), 'passing' (a sore knee, a cold: "
            "gone in 2 weeks), or its last day as YYYY-MM-DD.", "lasts")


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


def saved(out) -> str:
    """The answer to a save, with what comes before the earlier notes it names."""
    return ok(out)["summary"].split(" They also said:")[0]


def zone(uid, name):
    ok(services.update_settings(uid, {"time_zone": name}, "web"))


# ---------------------------------------------------------------- T6: kept with no kind and no subject

def test_a_note_is_kept_with_no_kind_and_one_on_nothing_is_general_and_passing(shared):
    for i, nothing in enumerate(({}, {"kind": None, "subject": None}, {"kind": " ", "subject": ""})):
        out = ok(save(shared, f"{FLAT} {i}", **nothing))
        assert (out["note"]["kind"], out["note"]["about"], out["note"]["lasts"]) == (None, ["general"], "passing"), nothing
    milk = ok(save(shared, MILK, kind="Fact", subject="Food"))["note"]
    assert (milk["kind"], milk["about"], milk["lasts"]) == ("fact", ["food"], "until changed")


@pytest.mark.parametrize("sent, field", [({"kind": "wish"}, "kind"), ({"kind": 5}, "kind"), ({"lasts": "soon"}, "lasts"),
                                         ({"lasts": 5}, "lasts"), ({"about": [5]}, "about"), ({"subject": 5}, "subject")])
def test_a_word_spotter_does_not_take_is_still_refused(shared, sent, field):
    out = save(shared, **sent)
    assert out["error"] == "invalid_field" and out["field"] == field
    assert stored_notes(shared) == 0


def test_for_date_still_needs_an_aim(shared):
    out = save(shared, for_date=TODAY)
    assert out["error"] == "invalid_field" and out["message"] == "for_date is for an aim."


# ---------------------------------------------------------------- the 14 days

@pytest.mark.parametrize("back, rides", [(0, True), (13, True), (14, False), (200, False)])
def test_a_loose_note_rides_through_its_14th_day(shared, back, rides):
    ok(save(shared, date=day(back), about="general, new job", lasts="passing"))
    want = [FLAT] if rides else []
    for filters in ({}, {"exercise": "Bench Press"}, {"subject": "food"}):
        assert texts(ok(read(shared, filters))) == want, filters
    for filters in ({"about": "new job"}, {"history": True}, {"on": day(back)}, {"on": day(back - 13)}):
        assert texts(ok(read(shared, filters))) == [FLAT], filters  # still found, and live on each of its own days
    assert texts(ok(read(shared, {"on": day(back - 14)}))) == []
    assert [n["text"] for n in memory.fitting(shared, exercise="Bench Press").get("context", [])] == want
    assert [n["text"] for n in memory.fitting(shared, subject="food").get("context", [])] == want


def test_the_days_are_counted_to_the_day_the_question_is_about(person, switched):
    """One end for every note: it goes along with a question about a day up to it, and with none about a day after it."""
    _, clock = switched
    choose(person, True, True)
    ok(save(person))
    assert texts(ok(read(person, {"on": "2027-03-01"}))) == []
    assert (texts(ok(read(person, {"on": day(-13)}))), texts(ok(read(person, {"on": day(-14)})))) == ([FLAT], [])
    clock[0] += timedelta(days=13)
    assert texts(ok(read(person))) == [FLAT]
    clock[0] += timedelta(days=1)
    assert texts(ok(read(person))) == [] and texts(ok(read(person, {"on": TODAY}))) == [FLAT]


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
    assert OLDER not in ok(read(shared))["summary"]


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
    for filters in ({}, {"subject": "food"}, {"exercise": "Squat"}):
        assert ok(read(shared, filters))["summary"].endswith(" " + OLDER), filters
    history = ok(read(shared, {"history": True}))  # there it is, so nothing was left out
    assert sorted(texts(history)) == [FLAT, MILK] and OLDER not in history["summary"]
    assert ok(read(shared, view="markdown"))["summary"].endswith(OLDER)
    for asked in ({"filters": {"query": "milk"}}, {"filters": {"about": "food"}}, {"from_date": day(3)}, {"to_date": TODAY}):
        assert OLDER not in ok(memory.read(shared, {"area": "context", **asked}))["summary"], asked


def test_an_ended_older_note_is_given_only_where_history_is_asked(shared):
    out = ok(save(shared, date=day(20)))
    ok(edit(shared, out, state="resolved"))
    assert OLDER not in ok(read(shared))["summary"]
    history = ok(read(shared, {"history": True}))
    assert texts(history) == [FLAT] and OLDER not in history["summary"]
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
    ok(talk("log", kind="context", details={"text": FLAT, "about": "new job", "lasts": "passing"}, date=day(21)))
    for asked in ({"filters": {"about": "new job"}}, {"filters": {"query": "job"}}, {"from_date": day(28), "to_date": day(14)},
                  {"filters": {"query": "job"}, "from_date": day(28), "to_date": day(14)}):
        assert texts(ok(talk("get_data", area="context", **asked))) == [FLAT], asked
        several = ok(talk("get_data", queries=[{"area": "context", **asked}, {"area": "context"}]))
        assert texts(several["results"][0]["result"]) == [FLAT] and texts(several["results"][1]["result"]) == []
    assert talk("get_data", area="context", filters={"query": "  "})["error"] == "invalid_field"


def test_null_clears_a_kind_and_a_subject_and_an_omitted_key_does_not(talk):
    out = ok(talk("log", kind="context", details={"text": MILK, "kind": "constraint", "subject": "food",
                                                  "lasts": "until changed"}))
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["note"]["revision"], text="No milk."))
    assert (out["after"]["kind"], out["after"]["about"]) == ("limit", ["food"]) and out["changed"] == ["text"]
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["after"]["revision"], subject=None))
    assert out["changed"] == ["about"] and out["after"]["about"] == ["general"] and out["after"]["kind"] == "limit"
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["after"]["revision"], note_kind=None))
    assert out["changed"] == ["note_kind"] and out["after"]["kind"] is None
    # text and state sent as null have no meaning, and change nothing
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=out["after"]["revision"], subject="food",
                  text=None, state=None))
    assert out["changed"] == ["about"] and out["after"]["about"] == ["food"]


# ---------------------------------------------------------------- what a save and an edit answer

def test_a_save_of_a_loose_note_says_how_long_it_rides(shared):
    def rides(last) -> str:
        return f"Note saved. {RIDES.format('', 'general', last)} {TELL}"
    assert ok(save(shared))["summary"] == rides(day(-13))
    assert saved(save(shared, "Until sooner", until=day(-5))) == rides(day(-5))
    assert saved(save(shared, "Until later", until=day(-50))) == rides(day(-50))  # a last day given is its last
    assert saved(save(shared, "Three days old", date=day(3))) == rides(day(-10))
    assert saved(save(shared, "Its last day", date=day(13))) == rides(TODAY)
    assert saved(save(shared, "Past its days", date=day(14))) == f"Note saved. {PAST.format(day(1))} {TELL}"


def test_an_intention_for_a_day_rides_no_longer_than_that_day(shared):
    """An aim leaves the advice after its day, so the line may not promise 14."""
    soon = (DAY + timedelta(days=2)).isoformat()
    assert saved(save(shared, kind="intention", for_date=soon)) == f"Note saved. {RIDES.format(' as an aim', 'general', soon)} {TELL}"
    assert saved(save(shared, "Gone by", kind="intention", for_date=day(1), date=day(2))) == \
        f"Note saved. {PAST.format(day(1))} {TELL}"


def test_every_save_says_what_the_note_will_do_and_until_when_and_an_edit_of_an_ended_note_says_nothing(shared):
    for text, more, says in (("a", {"subject": "food"}, STAYS.format("", "food")),
                             ("b", {"exercise": "Squat"}, STAYS.format("", "Back Squat")),
                             ("c", {"body_region": "knee"}, STAYS.format("", "knee")),
                             ("d", {"date": day(5), "until": day(1)}, PAST.format(day(1))),
                             ("e", {"date": day(30), "until": day(20)}, PAST.format(day(20)))):
        assert saved(save(shared, text, **more)) == f"Note saved. {says} {TELL}", more
    out = ok(save(shared, "f"))
    assert ok(edit(shared, out, state="resolved"))["summary"] == "Note updated."
    assert ok(edit(shared, out, text="still ended"))["summary"] == "Note updated."


def test_an_edit_says_what_it_left_the_note_with(shared):
    out = ok(save(shared, subject="food"))
    assert ok(edit(shared, out, lasts="passing"))["summary"] == "Note updated. " + RIDES.format("", "food", day(-13))
    assert ok(edit(shared, out, date=day(20)))["summary"] == "Note updated. " + PAST.format(day(7))
    assert ok(edit(shared, out, lasts="until changed"))["summary"] == "Note updated. " + STAYS.format("", "food")
    assert ok(edit(shared, out, subject=None))["summary"] == "Note updated. " + STAYS.format("", "general")
    out = ok(edit(shared, out, lasts="passing"))
    assert out["after"]["effective_on"] == day(20) and out["summary"].endswith(PAST.format(day(7)))


def test_the_persons_own_page_is_told_nothing_of_the_days(shared):
    out = ok(save(shared, by="web"))
    assert out["summary"] == "Note saved."
    assert ok(edit(shared, out, by="web", text="Changed on the page"))["summary"] == "Note updated."


# ---------------------------------------------------------------- no kind: rank, Markdown and ends

def test_a_note_with_no_kind_comes_last_and_under_its_own_heading(shared):
    ok(save(shared, "loose"))
    for kind in ("preference", "fact", "trying", "intention", "constraint"):
        ok(save(shared, kind, kind=kind, subject="food", date=day(1)))
    order = ["constraint", "intention", "trying", "preference", "fact", "loose"]  # a preference is a fact now: the older id first
    assert texts(ok(read(shared))) == order
    assert [n["text"] for n in memory.own_notes(shared)["active"]] == order
    text = ok(read(shared, view="markdown"))["markdown"]
    assert text == memory.own_markdown(shared)
    assert [x for x in text.splitlines() if x.startswith("## ")] == [
        "## Limits", "## Aims", "## Trying", "## Facts", "## Other notes"]


def test_the_first_heading_is_there_when_every_note_has_no_kind(shared):
    out = ok(save(shared))
    line = f"- {FLAT} (general, since {TODAY}, until {day(-13)}, id {out['id']}, revision 1)"
    assert memory.own_markdown(shared) == f"# Notes\n\n## Other notes\n\n{line}\n"


def test_the_persons_page_and_download_show_an_old_loose_note(shared):
    ok(save(shared, date=day(300)))
    found = memory.own_notes(shared)
    assert [n["text"] for n in found["history"]] == [FLAT] and found["active"] == []  # past its last day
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
    assert (back["entry"]["kind"], back["entry"]["about"]) == ("fact", ["food"])
    loose = ok(save(shared, MILK))
    ok(edit(shared, loose, subject="food"))
    assert ok(memory.restore(shared, loose["id"], undo_edit=True, revision=2))["entry"]["about"] == ["general"]


def test_the_same_loose_note_sent_twice_is_one(shared):
    first = ok(save(shared))
    again = ok(save(shared))
    assert again["duplicate"] is True and again["id"] == first["id"] and stored_notes(shared) == 1


# ---------------------------------------------------------------- a surface with a store not switched

# ---------------------------------------------------------------- T7: the two choices

def test_keep_off_leaves_every_note_and_erase_all_takes_the_loose_ones_and_leaves_every_entrys_note(talk):
    out = ok(talk("log", kind="context", details={"text": MILK, "about": "new job", "lasts": "passing"}, date=TODAY))
    ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=1, text=FLAT))
    ok(talk("log", kind="bodyweight", details={"kg": 80}, notes="after a flight"))
    ok(talk("log", kind="cardio", parts=[{"movement": "Treadmill run", "minutes": 30}], notes="easy"))
    choose(talk.uid, False, False)
    assert stored_notes(talk.uid) == 1 and versions(talk.uid) == 1
    assert talk("get_data", area="context") == memory.not_allowed()
    text = json.dumps(ok(talk("get_log")))
    assert "after a flight" in text and "easy" in text and FLAT not in text
    ok(memory.erase_all(talk.uid))
    assert stored_notes(talk.uid) == 0 and versions(talk.uid) == 0
    assert json.dumps(ok(talk("get_log"))) == text


READS = (("get_data", {"area": "context"}), ("get_data", {"area": "context", "filters": {"query": "job"}}),
         ("get_data", {"area": "context", "from_date": day(30)}), ("get_trends", {"context": True}),
         ("get_goals", {"context": True}))


def test_share_off_answers_the_same_with_and_without_loose_notes(talk):
    choose(talk.uid, True, False)
    before = [raw(talk.client, talk.token, f, **a) for f, a in READS]
    saved = [raw(talk.client, talk.token, "log", kind="context", date=on,
                 details={"text": text, "about": "new job", "lasts": "passing"})
             for text, on in ((FLAT, day(20)), (MILK, TODAY))]
    assert stored_notes(talk.uid) == 2
    assert set(saved) == {raw(talk.client, talk.token, "log", kind="context", date=TODAY,
                              details={"text": "x", "about": "food", "lasts": "until changed"})}
    assert "advice" not in saved[0]
    assert [raw(talk.client, talk.token, f, **a) for f, a in READS] == before


# ---------------------------------------------------------------- T15: what a new note from an assistant is about, and lasts


def log_note(talk, **details):
    """log with kind context; date goes at the top of log, every other field in details. It lasts until it is changed, unless
    the caller says how long."""
    on = {"date": details.pop("date")} if "date" in details else {}
    if "for_date" in details:
        details["kind"] = "intention"
    lasts = {} if "until" in details else {"lasts": "until changed"}
    return talk("log", kind="context", details={"text": FLAT, **lasts, **details}, **on)


@pytest.mark.parametrize("sent", [
    {}, {"about": None}, {"about": " "}, {"about": []}, {"subject": None}, {"subject": "  "}, {"exercise": None},
    {"exercise": " "}, {"body_region": None}, {"kind": "fact"}, {"until": TODAY}, {"date": TODAY}, {"for_date": TODAY},
    {"subject": None, "date": TODAY}, {"about": "food", "lasts": None}, {"about": "food", "lasts": " "}], ids=str)
def test_a_new_note_that_does_not_say_what_it_is_about_or_how_long_it_lasts_is_refused(talk, sent):
    out = log_note(talk, **sent)
    assert (out["error"], out["message"], out["fix"], out["field"]) == (NO_LASTS if "lasts" in sent else NO_ABOUT), out
    assert len(out["errors"]) == 1 and "proposal" not in out and stored_notes(talk.uid) == 0


@pytest.mark.parametrize("sent, about", [
    *(({"subject": word}, [word]) for word in ("aims", "body", "food", "gaps", "life")), ({"subject": "training"}, ["workouts"]),
    ({"subject": " LIFE "}, ["life"]), ({"exercise": "Squat"}, ["Back Squat"]), ({"body_region": "knee"}, ["knee"]),
    ({"about": "sleep, Dubai"}, ["sleep", "dubai"]), ({"about": ["bench press"]}, ["Bench Press"]),
    ({"subject": "life", "exercise": "bench press"}, ["Bench Press", "life"])], ids=str)
def test_about_or_one_of_its_older_names_says_it(talk, sent, about):
    out = ok(log_note(talk, **sent))
    assert out["note"]["about"] == about and stored_notes(talk.uid) == 1


def test_the_refusal_is_the_same_bytes_however_about_is_left_out_and_whatever_is_stored(talk):
    faults = [{"text": FLAT, "lasts": "passing", **nothing} for nothing in ({}, {"about": ""}, {"subject": " "})]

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


def test_a_word_spotter_does_not_know_is_the_persons_own_and_a_kind_it_does_not_take_is_refused(talk):
    assert ok(log_note(talk, subject="money"))["note"]["about"] == ["money"]
    out = log_note(talk, about="money", kind="wish")
    assert out["error"] == "invalid_field" and len(out["errors"]) == 1 and stored_notes(talk.uid) == 1


def test_a_new_note_takes_the_place_of_no_other_and_the_old_note_stands(talk):
    old = ok(log_note(talk, subject="food"))
    refused = log_note(talk, subject="food", supersedes=old["id"])
    assert (refused["error"], refused["field"]) == ("invalid_field", "supersedes") and "edit_entry" in refused["fix"]
    with db.new_session() as s:
        assert s.scalar(select(memory_store.MemoryNote.state).where(
            memory_store.MemoryNote.id == old["id"])) == "active"


def test_nothing_else_is_asked_what_it_is_about(talk):
    """The person's page, an edit, a restore and an undo."""
    ok(memory.save(talk.uid, {"text": MILK}, "web"))
    life = ok(memory.save(talk.uid, {"text": FLAT, "subject": "life"}, "web"))
    out = ok(talk("log", kind="context", details={"text": "Trains at home", "subject": "training",
                                                  "lasts": "until changed"}))
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=1, subject="life"))
    out = ok(talk("edit_entry", kind="context", entry_id=out["id"], revision=2, subject="training"))
    assert ok(talk("restore_entry", kind="context", entry_id=out["id"], revision=3, undo_edit=True))["entry"][
        "about"] == ["life"]
    ok(memory.delete(talk.uid, life["id"], "web", revision=1))
    assert ok(talk("restore_entry", kind="context", entry_id=life["id"], revision=2))["entry"]["about"] == ["life"]


@pytest.mark.parametrize("sent, error", [({}, "missing_field"), ({"subject": "life", "date": TODAY}, None),
                                         ({"subject": "money"}, None), ({"subject": 5}, "invalid_field"),
                                         ({"for_date": ""}, "missing_field"), ({"date": TODAY}, "missing_field"),
                                         ({"text": "life and training"}, "missing_field")])
def test_what_a_note_is_about_is_judged_by_the_fields_and_never_by_the_text(talk, sent, error):
    assert log_note(talk, **sent).get("error") == error and stored_notes(talk.uid) == (error is None)
