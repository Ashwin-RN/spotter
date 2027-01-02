"""The one read: a question brings its figures, what the person told Spotter that bears on it, and nothing that does not
(contract one-read). One made-up record of 10 weeks up to a fixed day, on a pinned clock; SQLite files of the test's own; no
network; in-process clients only."""

import json
import logging
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select, update

from app import agent_text, db, pieces, services
from app.memory_store import MemoryNote
from app.models import CallLog
from app.services import bears_on, memory, subjects
from tests import notebook_200
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import choose, ok, raw, site as signed_in, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

TODAY = notebook_200.DAY  # a Sunday
NOW = datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=timezone.utc)
WHOLE = 70  # days of the record
PARTS = [part.field for part in bears_on.PARTS]
QUESTION = "How am I doing?"


def ago(days: int) -> date:
    return TODAY - timedelta(days=days)


def note(uid, text, kind=None, about=(), days=0, lasts="until changed", **more) -> int:
    return ok(memory.save(uid, {"text": text, "kind": kind, "about": list(about), "date": ago(days).isoformat(), "lasts": lasts,
                                **more}, "web"))["id"]


def fill(uid, days=WHOLE):
    """Squats each Monday, at 85 kg and at 100 on 9 and 16 November; a run each Wednesday; a weight each Sunday; and for the
    last 6 weeks a night and three meals a day, with pizza on Saturdays and birthday cake once."""
    for n in range(days, -1, -1):
        day, on = ago(n), ago(n).isoformat()
        if day.weekday() == 0:
            kg = 100 if n in (41, 48) else 85
            ok(services.log_lifts(uid, {"date": on, "sets": [{"exercise": "Back Squat", "weight_kg": kg, "reps": 5}] * 2}, "web"))
        if day.weekday() == 2:
            ok(services.log_cardio(uid, {"date": on, "exercise": "Outdoor Run", "minutes": 30, "distance_km": 5}, "web"))
        if day.weekday() == 6:
            ok(services.log_bodyweight(uid, {"kg": 80 + n / 70, "mode": "reading", "date": on}, "web"))
        if n >= 42:
            continue
        ok(services.log_measurement(uid, {"kind": "sleep_hours", "value": 7, "date": on}, "web"))
        dinner = ("Pizza", 1400) if day.weekday() == 5 else ("Dal and rice", 700)
        ok(services.log_food(uid, {"date": on, "entries": [
            {"description": what, "kcal": kcal, "protein_g": 30, "meal": meal}
            for what, kcal, meal in (("Oats", 400, "breakfast"), ("Paneer wrap", 700, "lunch"), (*dinner, "dinner"))
            if n or meal != "dinner"]}, "web"))
    ok(services.log_food(uid, {"date": ago(3).isoformat(), "entries": [
        {"description": "Birthday cake", "kcal": 20, "meal": "snack"}]}, "web"))


@pytest.fixture
def site(signed_in, monkeypatch):  # noqa: F811
    """(ask, the account's id): an account that keeps and shares its notes, on TODAY, with the record in."""
    client, token, uid, clock = signed_in
    clock[0] = NOW
    choose(uid, True, True)
    fill(uid)
    ok(services.update_settings(uid, {"calorie_target_kcal": 2100, "protein_target_g": 120}, "web"))
    return lambda function="get_figures", **arguments: call(client, token, function, **arguments), uid


def ask(site, question=QUESTION, **more) -> dict:
    return ok(site[0](question=question, **more))


def said(out) -> str:
    return json.dumps(out, ensure_ascii=False)


# ---------------------------------------------------------------- A and B: what is asked, and what nothing changes

def test_a_call_with_no_question_is_what_it_was_whatever_they_told_spotter(site, signed_in):
    client, token, uid, _ = signed_in
    before = raw(client, token, "get_figures", show=["trends", "food"], over="last month")
    note(uid, "Bigger breakfast", "trying", ["breakfast"], 20)
    assert raw(client, token, "get_figures", show=["trends", "food"], over="last month") == before
    assert not {*PARTS} & {*json.loads(before)}
    note(uid, "Never bring up calories", "limit", ["food"], unsaid=["calories"])
    assert "kcal" in before and "kcal" not in raw(client, token, "get_figures", show=["trends", "food"], over="last month")


def test_a_note_changes_no_figure(site):
    before = ask(site, show=["food", "squat"])
    note(site[1], "My scale reads 5 kg too much, and lunch is double", "fact", ["weight", "food", "squat"], 3)
    after = ask(site, show=["food", "squat"])
    assert after["results"] == before["results"] and after["then_and_now"] == before["then_and_now"]
    assert "scale" in said(after["notes"])


@pytest.mark.parametrize("sent, shown", [
    ({"about": ["squat", "protein", "knee"]}, ["lift:back-squat", "protein"]),
    ({"about": "food, sleep, weight, steps, water"}, ["food", "sleep", "weight", "steps"]),
    ({"about": ["knee"]}, ["trends"]), ({}, ["trends"]), ({"about": ["knee"], "show": ["sleep"]}, ["sleep"])])
def test_show_may_be_left_out_and_is_then_what_about_names(site, sent, shown):
    assert [row["show"] for row in ask(site, "What do you think?", **sent)["results"]] == shown


@pytest.mark.parametrize("sent", [{}, {"question": " "}, {"about": []}, {"question": None, "about": ""}])
def test_with_no_question_and_nothing_it_is_about_show_is_still_needed(site, sent):
    out = site[0](**sent)
    assert out["error"] == "missing_field" and "show" in out["message"]


def test_what_cannot_be_read_of_a_question_is_refused_by_its_name(site):
    assert site[0](then="best", show=["squat"])["field"] == "question"
    assert site[0](question=QUESTION, about=["x"] * 30)["field"] == "about"
    assert site[0](question="How\x00?")["field"] == "question" and site[0](question=QUESTION, then="b\x00")["field"] == "then"


def test_the_words_of_a_question_are_in_no_log(site, logs):
    word = "Zebrafinch"
    ask(site, f"{word}, how am I doing?", about=[word], then=word)
    assert site[0](question=f"{word}\x00")["error"] and site[0](question=QUESTION, about=[word] * 30)["error"]
    with db.new_session() as s:
        rows = s.scalars(select(CallLog)).all()
    assert len(rows) >= 3 and not any(word in str(getattr(row, column.key)) for row in rows for column in CallLog.__table__.columns)
    assert word not in logs.text


# ---------------------------------------------------------------- C: what goes along, and in which order

FOOD = {"usual_meals", "food_today", "higher_eating_days"}
TRAINING = {"last_2_weeks", "usual_week", "saved_workouts"}


@pytest.mark.parametrize("question, about, parts", [
    (QUESTION, None, FOOD | TRAINING), ("What should I eat tonight?", ["food"], FOOD), ("Is it going down?", ["weight"], FOOD),
    ("Should I squat tomorrow?", None, TRAINING | {"so_far"}), ("What about my knee?", ["knee"], TRAINING | {"so_far"}),
    ("What can I do with these?", ["dumbbells"], TRAINING), ("Am I sleeping enough?", ["sleep"], set())])
def test_a_part_goes_along_only_when_it_bears_on_the_question(site, question, about, parts):
    ask_, uid = site
    ok(services.save_routine(uid, {"name": "Monday", "lifts": [{"exercise": "Back Squat", "sets": 2, "reps": 5}]}, "web"))
    out = ask(site, question, **({"about": about} if about else {}))
    assert {*out} & (FOOD | TRAINING | {"so_far"}) == parts


def test_the_parts_come_in_the_contract_s_order_with_the_limits_before_the_figures(site):
    ask_, uid = site
    ok(services.save_routine(uid, {"name": "Monday", "lifts": [{"exercise": "Back Squat", "sets": 2, "reps": 5}]}, "web"))
    note(uid, "Vegetarian", "limit", ["food"])
    note(uid, "Squat 120 kg", "aim", ["squat"])
    note(uid, "I like the early hours", "fact", ["workouts"])
    out = ask(site, "What should I eat before squats?", about=["food", "squat"])
    order = ["limits", "notes", "results", "links", "working_towards", "then_and_now", "usual_meals", "food_today",
             "higher_eating_days", "last_2_weeks", "usual_week", "saved_workouts", "so_far"]
    assert [name for name in out if name in order] == order


def test_goals_and_aims_stand_in_the_person_s_order(site):
    from app.memory_store import PersonOrder
    ask_, uid = site
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "target_date": ago(-60).isoformat()}, "web"))
    first, second = note(uid, "A pull-up", "aim", ["pull up"], 9), note(uid, "Run 10 km", "aim", ["run"], 2)

    def order() -> list[str]:
        """The goal and the aims as the whole answer gives them: what its summary said already is not said again."""
        out = ask(site)
        text = " ".join([out["results"][0]["says"][0], *out.get("working_towards", ())])
        at = {name: text.find(words) for name, words in (("goal", "75 kg"), ("Run 10 km", '"Run 10 km"'), ("A pull-up", '"A pull-up"'))}
        assert -1 not in at.values() and all(text.count(words) == 1 for words in ('"Run 10 km"', '"A pull-up"')), text
        return sorted(at, key=at.get)
    assert order() == ["goal", "Run 10 km", "A pull-up"]
    with db.session_scope() as s:
        s.add_all([PersonOrder(user_id=uid, place=n, kind="note", ref_id=ref) for n, ref in enumerate((first, second), 1)])
    assert order() == ["A pull-up", "Run 10 km", "goal"]


def test_usual_meals_are_those_logged_most_and_one_logged_once_is_not_usual(site):
    assert ask(site, "What do I eat?", about=["food"])["usual_meals"] == [
        "Logged most often in the last 28 days.", "Breakfast: Oats on 28 days.", "Lunch: Paneer wrap on 28 days.",
        "Dinner: Dal and rice on 23 days, Pizza on 4 days."]


def test_what_makes_the_higher_days_higher_is_the_food_that_adds_to_them(site):
    words = ask(site, "Why is it not moving?", about=["weight"])["higher_eating_days"]
    assert "4 were over their own average" in words and "All were on a Saturday." in words
    assert "to such a day: Pizza, 1,400 kcal a day more, on 4 of the 4 and 0 of the" in words


def test_the_last_2_weeks_and_the_usual_week_are_what_was_done(site):
    out = ask(site, "Plan my week", about=["workouts"])
    assert [x.split(":")[0] for x in out["last_2_weeks"]] == ["Wed 23 Dec", "Mon 21 Dec", "Wed 16 Dec", "Mon 14 Dec"]
    assert "85 kg" in out["last_2_weeks"][1] and "Outdoor Run: 30:00, 5 km, pace 6:00 per km" in out["last_2_weeks"][0]
    assert out["usual_week"] == ["Monday, 8 of the last 8: Back Squat.", "Wednesday, 8 of the last 8: Outdoor Run."]


def test_so_far_is_their_words_and_their_days_in_order(site):
    ask_, uid = site
    note(uid, "Knee sore after the stairs", "fact", ["knee"], 11, "passing")
    note(uid, "The dentist was fine", "fact", ["teeth"], 11)
    lines = ask(site, "What about it?", about=["knee"])["so_far"]
    days = [x[:10] for x in lines if x[:2] == "20"]
    assert days == sorted(days) and any(x.startswith(f"{ago(11)}: said \"Knee sore after the stairs\"") for x in lines)
    assert any(x.startswith(f"{ago(6)}: did Back Squat, ") for x in lines) and "dentist" not in said(lines)


# ---------------------------------------------------------------- A2 and D: which notes, and how many

@pytest.fixture
def notebook(site):
    """The account with the notebook of 200, and {the text: the id}."""
    return site, notebook_200.keep(site[1])


def test_of_200_notes_every_limit_goes_the_subject_first_and_the_rest_are_counted(notebook):
    site_, ids = notebook
    out = ask(site_, "What should I do about it?", about=["knee"])
    assert {x.split('"')[1] for x in out["limits"]} == {text for text, *_ in notebook_200.LIMITS}
    held = [x.split('"')[1] for x in out["notes"]]
    tried, about = len(notebook_200.TRYING), 9  # 8 facts and a passing remark
    assert {*held[:tried]} == {text for text, *_ in notebook_200.TRYING}
    assert all("knee" in x.casefold() for x in held[tried:tried + about])
    others = [x.split('"')[1] for x in out["working_towards"] if '"' in x]
    told = {text for text, _ in notebook_200.AIMS if f'"{text}"' in out["summary"]}  # said already, so not said again
    assert {*others} | told == {text for text, _ in notebook_200.AIMS} and not {*others} & told
    lines = [*out["notes"], *(x for x in out["working_towards"] if '"' in x)]
    assert sum(len(x.encode()) for x in lines) <= bears_on.NOTES_ROOM == 5_000
    live = sum("ended" not in n for n in notebook_200.notes())
    left = live - len(out["limits"]) - len(lines) - len(told)
    assert out["more_notes"].startswith(f"{left} more, by what they are about: ") and "family 8" in out["more_notes"].casefold()
    assert "swimming" not in out["more_notes"].casefold()  # it works the knee too, so its notes go along
    assert sum("swimming" in x for x in out["notes"]) == 8
    assert "mornings suit" not in out["more_notes"] and "brother" not in out["more_notes"]


def test_while_all_notes_fit_all_go_and_nothing_is_counted(site):
    texts = [f"Line {n}" for n in range(60)]
    for n, text in enumerate(texts):
        note(site[1], text, "fact", ["travel"], n)
    out = ask(site, "Should I squat?")
    assert [x.split('"')[1] for x in out["notes"]] == texts and "more_notes" not in out


def test_the_way_to_open_a_subject_works_and_gives_each_with_its_day_and_id(notebook):
    site_, ids = notebook
    note(site_[1], "The goggles leak", "fact", ["swimming"], 400)
    out = ask(site_)
    [filters] = re.findall(r"\{.*?\}", out["more_notes"])  # as an assistant is told to send it
    opened = ok(site_[0]("get_data", area="context", filters=json.loads(filters.replace("its name", '"Swimming"')), view="markdown"))
    for text, id_ in ids.items():
        if "swimming" in text:
            assert text in said(opened) and str(id_) in said(opened)
    assert "The goggles leak" in said(opened) and "about cycling" not in said(opened)


def test_a_note_is_found_by_what_it_is_about_and_never_by_its_words(site):
    note(site[1], "Squat squat squat, says my nephew", "fact", ["family"], 1)
    note(site[1], "Slow on the way down", "fact", ["squat"], 50)
    out = ask(site, "How is my squat?")
    assert [x.split('"')[1] for x in out["notes"]] == ["Slow on the way down", "Squat squat squat, says my nephew"]
    assert "nephew" not in said(out["so_far"])


def test_notes_go_along_only_while_they_are_shared(site):
    note(site[1], "Vegetarian", "limit", ["food"])
    note(site[1], "Bigger breakfast", "trying", ["breakfast"], 20)
    choose(site[1], True, False)
    out = ask(site, "Is it helping?", about=["breakfast"])
    assert "limits" not in out and "breakfast" not in said(out.get("then_and_now")) and "notes" not in out
    assert "limits" not in site[0]("log", kind="food", details={"entries": [{"description": "Soup", "kcal": 200}]})


# ---------------------------------------------------------------- A4: a read never fails for what stands beside it

def test_a_note_that_cannot_be_read_is_left_out_and_logged_without_its_text(site, caplog):
    broken = note(site[1], "Sore elbow from the garden", "fact", ["elbow"])
    note(site[1], "Vegetarian", "limit", ["food"])
    with db.session_scope() as s:
        s.execute(update(MemoryNote.__table__).where(MemoryNote.__table__.c.id == broken).values(about="{broken"))
    with caplog.at_level(logging.ERROR):
        out = ask(site)
        saved = ok(site[0]("log", kind="food", details={"entries": [{"description": "Soup", "kcal": 200}]}))
    assert "Vegetarian" in said(out["limits"]) and "Vegetarian" in said(saved["limits"]) and "elbow" not in said(out)
    assert f"id {broken}" in caplog.text and "garden" not in caplog.text


def test_a_part_that_fails_is_left_out_and_logged_and_the_others_go(site, caplog, monkeypatch):
    whole = ask(site)

    def fails(b):
        raise ValueError("Oats and the rest of it")
    monkeypatch.setattr(bears_on, "PARTS", tuple(p._replace(read=fails) if p.field == "usual_meals" else p for p in bears_on.PARTS))
    with caplog.at_level(logging.ERROR):
        assert ask(site) == {"note": f"Could not be read this time: usual meals. {whole['note']}",
                             **{name: held for name, held in whole.items() if name not in ("usual_meals", "note")}}
    assert "usual_meals, ValueError" in caplog.text and "Oats" not in caplog.text


# ---------------------------------------------------------------- E: a figure the person never wants to hear

@pytest.fixture
def quiet(site):
    note(site[1], "Never bring up calories", "limit", ["food"], unsaid=["calories"])
    note(site[1], "Vegetarian", "limit", ["food"])
    note(site[1], "No whey", "limit", ["food", "whey"])
    return site


def test_an_unsaid_figure_is_nowhere_beside_a_question_and_the_limits_are(quiet):
    out = ask(quiet, "What should I eat after training tonight?")
    assert "kcal" not in said(out)
    assert {"Never bring up calories", "Vegetarian", "No whey"} == {x.split('"')[1] for x in out["limits"]}
    assert any("Paneer wrap" in x for x in out["usual_meals"]) and "Protein" in out["food_today"]
    left = said({name: held for name, held in out.items() if name != "limits"}).casefold()
    assert "calor" not in left and "left out" not in left.replace("left out: today", "").replace("leave out 1 week", "")


@pytest.mark.parametrize("sent", [{"question": "How many calories today?"}, {"question": "What is my kcal so far?"}])
def test_asked_for_by_name_an_unsaid_figure_is_given(quiet, sent):
    out = ask(quiet, **sent)
    assert "1,100 kcal" in out["food_today"] and "Never bring up calories" in said(out["limits"])


def test_what_an_assistant_picks_to_show_is_no_asking_so_the_figure_stays_out(quiet):
    out = ask(quiet, QUESTION, show=["food"])
    assert "kcal" not in said(out) and "Protein" in out["food_today"] and "Never bring up calories" in said(out["limits"])


def test_an_unsaid_figure_is_not_in_whoami_a_save_or_a_review(quiet):
    ask_, uid = quiet
    me = ask_("whoami")["targets"]
    assert "calorie_target_kcal" not in me and me["protein_target_g"] == 120
    one = ok(ask_("log", kind="food", details={"entries": [{"description": "Cooked 90 kcal soup", "kcal": 90, "protein_g": 4}]}))
    several = ok(ask_("log", items=[
        {"kind": "food", "details": {"entries": [{"description": "Apple", "kcal": 90}]}},
        {"kind": "bodyweight", "details": {"kg": 80}}]))
    for out in (one, several):
        assert "kcal" not in said({**out, "entries": []}) and "Vegetarian" in said(out["limits"])
    assert one["entries"][0]["description"] == "Cooked 90 kcal soup"  # their words stay
    assert "Protein" in one["summary"] and "80 kg" in said(several)
    review = ok(ask_("get_trends"))
    assert review["calories"] is None and review["maintenance"] is None and "alories" not in review["summary"]
    standing = ask_("get_log", date=TODAY.isoformat()).get("standing") or {}
    assert "alories" not in said(standing)


def test_unsaid_names_a_figure_of_spotter_s_on_a_limit_and_is_kept_in_about(site):
    ask_, uid = site
    limit = {"text": "Never my weight", "kind": "limit", "about": ["weight"], "lasts": "until changed"}
    for more, field in (({"unsaid": ["pizza"]}, "unsaid"), ({"unsaid": ["weight"], "kind": "fact"}, "unsaid")):
        assert memory.save(uid, {**limit, **more}, "web")["field"] == field
    saved = ok(memory.save(uid, {**limit, "unsaid": ["weight"]}, "web"))
    with db.new_session() as s:
        assert json.loads(s.get(MemoryNote, saved["id"]).about) == ["figure:weight", "unsaid:weight"]
    assert "weight" not in ask(site, "What did I do?", about=["workouts"])["summary"].casefold()


# ---------------------------------------------------------------- F: one before and after

def test_what_they_try_is_compared_from_its_first_day_and_went_with_is_all_it_says(site):
    note(site[1], "bigger breakfast from today", "trying", ["breakfast"], 20)
    out = ask(site, "Is eating more in the morning helping?", about=["breakfast"])
    lines = out["then_and_now"]
    assert lines[0] == 'Before and since they began to try "bigger breakfast from today" on 7 Dec.'
    assert any(x.startswith("Before, 16 Nov to 6 Dec: ") for x in lines) and any(x.startswith("Since, 7 to 27 Dec: ") for x in lines)
    assert lines[-1] == bears_on.WENT_WITH and "went with" in lines[-1]
    assert "because" not in said(lines) and "caused" not in said(lines)


def test_only_what_they_try_is_a_spell_of_a_comparison(site):
    note(site[1], "I moved to the river", "fact", ["breakfast"], 20)
    lines = ask(site, "Is it helping?", about=["breakfast"])["then_and_now"]
    assert lines[0].startswith("Now is 30 Nov to 27 Dec. Then is 2 to 29 Nov.") and "river" not in said(lines)


@pytest.mark.parametrize("tries", [True, False])
def test_an_outcome_with_nothing_logged_is_said_with_what_to_log(site, tries):
    if tries:
        note(site[1], "stretching each morning", "trying", ["energy"], 20)
    lines = ask(site, "Does it help?", about=["energy"])["then_and_now"]
    assert "Energy: nothing logged, so it cannot be compared. Logged on most days, it can." in lines


@pytest.mark.parametrize("sent, first", [
    ({}, "Now is 30 Nov to 27 Dec. Then is 2 to 29 Nov."), ({"over": "the last 2 weeks"}, "Now is 14 to 27 Dec. Then is 30 Nov to 13 Dec."),
    ({"over": "yesterday"}, "Now is 30 Nov to 27 Dec. Then is 2 to 29 Nov."),
    ({"then": "November"}, "Now is 1 to 27 Dec. Then is 1 to 30 Nov."),
    ({"then": "best"}, "Now is 30 Nov to 27 Dec. Then is 20 Oct to 16 Nov. It is the 4 weeks up to when their lifts stood highest.")])
def test_then_and_now_is_the_time_asked_about_beside_the_same_length_before_or_then(site, sent, first):
    assert ask(site, "How is my squat?", **sent)["then_and_now"][0] == first


def test_then_may_be_something_they_told_spotter(site):
    note(site[1], "Started the late shift", "fact", ["work"], 30)
    lines = ask(site, "What changed?", then="work")["then_and_now"]
    assert 'It is the 4 weeks before they said "Started the late shift".' in lines[0] and "Then is 30 Oct to 26 Nov." in lines[0]
    assert "Nothing kept is about \"the moon\"" in ask(site, "What changed?", then="the moon")["then_and_now"][0]


def test_what_else_changed_in_the_same_days_is_said(site):
    note(site[1], "stretching each morning", "trying", ["knee"], 20)
    assert any(x.startswith("What else changed in these days: ") and "stretching each morning" in x
               for x in ask(site, "How is my food?")["then_and_now"])


# ---------------------------------------------------------------- G: the limits that meet what was saved

@pytest.fixture
def limits(site):
    for text, about in (("No meat", ["food"]), ("Easy on the knee", ["knee"]), ("No barbell at home", ["barbell"]),
                        ("Never two runs in a row", ["run"]), ("No swimming, the ears", ["swimming"])):
        note(site[1], text, "limit", about)
    return site


@pytest.mark.parametrize("kind, details, met", [
    ("lifts", {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, {"Easy on the knee", "No barbell at home"}),
    ("cardio", {"exercise": "Outdoor Run", "minutes": 20}, {"Never two runs in a row", "Easy on the knee"}),
    ("food", {"entries": [{"description": "Soup", "kcal": 200}]}, {"No meat"}), ("bodyweight", {"kg": 80}, set())])
def test_a_save_names_the_limits_that_meet_what_was_saved(limits, kind, details, met):
    out = ok(limits[0]("log", kind=kind, details=details))
    named = {x.split('"')[1] for x in out.get("limits", ())}
    assert named == met and ("limits" in out) == bool(met)


# ---------------------------------------------------------------- H: what it costs

def test_the_statements_do_not_grow_with_the_notes_or_the_entries(site):
    ask_, uid = site

    def statements() -> int:
        seen = []
        engine, count = db.get_engine(), lambda *held: seen.append(1)
        event.listen(engine, "before_cursor_execute", count)
        try:
            ask(site, "How is my squat, and my food?")
        finally:
            event.remove(engine, "before_cursor_execute", count)
        return len(seen)
    for text, kind in (("One", "limit"), ("Two", "aim"), ("Three", "trying"), ("Four", "fact")):
        note(uid, text, kind, ["squat"], 20)
    statements()
    before = statements()
    notebook_200.keep(uid)
    for n in range(100, 160, 3):
        ok(services.log_lifts(uid, {"date": ago(n).isoformat(), "sets": [{"exercise": "Back Squat", "weight_kg": 50, "reps": 5}]}, "web"))
    assert statements() <= before


# ---------------------------------------------------------------- what an assistant is told

def test_the_parts_and_the_inputs_have_their_places(site):
    assert set(PARTS) <= set(mcp_fields()) and len(PARTS) == len(set(PARTS))
    assert "question" in agent_text.INSTRUCTIONS and len(agent_text.INSTRUCTIONS) < 4096
    assert {piece.name.replace("-", " ") for piece in pieces.PIECES} >= {"food", "weight", "sleep"} and "food" in subjects.figures()


def mcp_fields():
    from app import mcp_schemas
    return mcp_schemas.Figures.model_fields
