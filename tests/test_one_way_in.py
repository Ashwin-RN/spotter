"""One way in for what a person wants (contract one-way-in): set_goal files it by what is sent, and nobody chooses a place.
Synthetic data only; no network. The day is Thursday 17 December 2026."""
from datetime import timedelta

import pytest

from app import db, services
from app.fitness_store import AMOUNT, PlanChange, PlanGoal
from app.models import User
from app.services import filing, goals, targets
from tests.test_goals_as_said import DAY, ago, diary, person, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import choose, site  # noqa: F401 - fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def ask(uid, by="claude", **sent):
    return services.set_goal(uid, sent, by)


def held(uid):
    with db.new_session() as s:
        return targets.now(s, s.get(User, uid))


def on(uid, thing, day):
    with db.new_session() as s:
        return targets.held(s, s.get(User, uid), DAY).aim(thing, day)


def rows(uid):
    with db.new_session() as s:
        return [(row.status, row.target_value) for row in s.query(PlanGoal).filter_by(user_id=uid, kind=AMOUNT)]


def set_on(uid, thing, value, day):
    """The amount's one row as set on an earlier day."""
    ask(uid, amount_of=thing, target_value=value)
    with db.session_scope() as s:
        targets.row(s, uid, thing).start_date = day


# ================================================================ an amount

@pytest.mark.parametrize("sent, thing, value, says", [
    ({"amount_of": "steps", "target_value": 10000}, "steps", 10000, "10,000 steps a day or more"),
    ({"amount_of": "sleep", "target_value": 7.5}, "sleep", 7.5, "7.5 h of sleep a day or more"),
    ({"amount_of": "water", "target_value": 2000}, "water", 2000, "2,000 ml of water a day or more"),
    ({"amount_of": "food", "target_value": 2200}, "food", 2200, "2,200 kcal a day or less"),
    ({"amount_of": "protein", "target_value": 150}, "protein", 150, "150 g of protein a day or more"),
    ({"amount_of": "workouts", "target_value": 4}, "workouts", 4, "4 workouts a week or more"),
    ({"amount_of": "cardio", "target_value": 150}, "cardio", 150, "150 min of cardio a week or more"),
    # by the other names a client may send one under
    ({"kind": "calories", "target_value": 2200}, "food", 2200, "2,200 kcal a day or less"),
    ({"kind": "sessions", "target_value": 1}, "workouts", 1, "1 workout a week or more"),
    ({"kind": "measurement", "measurement_kind": "water_ml", "target_value": 2000}, "water", 2000, "2,000 ml of water a day or more"),
    ({"kind": "measurement", "measurement_kind": "Sleep hours", "target_value": 8}, "sleep", 8, "8 h of sleep a day or more"),
    ({"kind": "measurement", "measurement_kind": "steps", "aim": "hold", "low": 9000}, "steps", 9000, "9,000 steps a day or more"),
])
def test_an_amount_is_kept_and_said_back(person, sent, thing, value, says):
    out = ask(person, **sent)
    assert (out["shape"], out["saved"]) == ("amount", f"Saved: {says}, from Thu 17 Dec.")
    assert (out["amount"]["of"], out["amount"]["value"], out["amount"]["was"], out["amount"]["says"]) == (thing, value, None, says)
    assert held(person) == {thing: value}


def test_an_amount_changes_in_its_one_row_and_the_days_before_keep_theirs(person):
    set_on(person, "steps", 8000, ago(10))
    out = ask(person, amount_of="steps", target_value=10000)
    assert out["saved"] == "Saved: 10,000 steps a day or more, from Thu 17 Dec. It was 8,000 steps."
    assert rows(person) == [("open", 10000)]
    assert [on(person, "steps", day) for day in (ago(11), ago(10), ago(1), DAY)] == [None, 8000, 8000, 10000]
    ask(person, amount_of="steps", target_value=12000)  # of two on one day, the later
    assert [on(person, "steps", day) for day in (ago(1), DAY)] == [8000, 12000]


def test_one_taken_away_and_set_again_is_the_same_row(person):
    set_on(person, "water", 2000, ago(5))
    gone = ask(person, amount_of="water", status="dropped")
    assert gone["saved"] == "Taken away: 2,000 ml of water a day or more. The days it held for keep it."
    assert held(person) == {} and rows(person) == [("dropped", 2000)] and on(person, "water", ago(1)) == 2000
    assert ask(person, amount_of="water", status="dropped")["saved"] == "There was no water target."
    assert ask(person, amount_of="water", target_value=2500)["saved"].startswith("Saved: 2,500 ml of water")
    assert rows(person) == [("open", 2500)]


def test_the_same_again_changes_nothing(person):
    ask(person, amount_of="sleep", target_value=8)
    assert ask(person, amount_of="sleep", target_value=8)["saved"] == "Set already: 8 h of sleep a day or more."
    with db.new_session() as s:
        assert s.query(PlanChange).filter_by(user_id=person).count() == 0


def test_an_amount_is_changed_by_its_id_and_an_edit_of_it_is_undone(person):
    first = ask(person, amount_of="steps", target_value=8000)
    second = ask(person, goal_id=first["id"], target_value=9000, revision=first["amount"]["revision"])
    assert second["amount"]["value"] == 9000 and ask(
        person, goal_id=first["id"], target_value=1, revision=first["amount"]["revision"])["error"] == "stale_revision"
    back = services.restore_entry(person, "goal", first["id"], "claude", undo_edit=True, revision=second["amount"]["revision"])
    assert "error" not in back and held(person) == {"steps": 8000}


@pytest.mark.parametrize("thing, first, then", [("food", 2000, 1800), ("workouts", 4, 5), ("sleep", 7.5, 8), ("water", 2000, 3000)])
def test_any_amount_is_put_back_as_it_was_by_what_its_answer_says_to_send(person, thing, first, then):
    set_ = ask(person, amount_of=thing, target_value=first)
    changed = ask(person, amount_of=thing, target_value=then)
    assert held(person) == {thing: then} and changed["amount"]["undo"] == {"amount_of": thing, "target_value": first}
    ask(person, **changed["amount"]["undo"])
    assert held(person) == {thing: first}
    assert ask(person, amount_of=thing, target_value=first)["amount"]["undo"] is None  # nothing changed, nothing to put back
    ask(person, **set_["amount"]["undo"])
    assert held(person) == {} and set_["amount"]["undo"] == {"amount_of": thing, "status": "dropped"}


def test_an_id_goes_first_and_an_amount_never_lands_on_another_row(person):
    steps = ask(person, amount_of="steps", target_value=8000)
    ask(person, amount_of="steps", target_value=9000)
    old = ask(person, goal_id=steps["id"], amount_of="steps", target_value=1, revision=steps["amount"]["revision"])
    other = ask(person, goal_id=steps["id"], amount_of="water", target_value=2000, revision=2)
    assert (old["error"], other["error"]) == ("stale_revision", "cannot_change_kind") and held(person) == {"steps": 9000}


def test_an_amount_lowered_after_moving_west_is_what_every_day_since_is_judged_by(person):
    services.update_settings(person, {"time_zone": "Pacific/Kiritimati"}, "claude")
    ask(person, amount_of="steps", target_value=10000)
    ask(person, amount_of="steps", target_value=12000)
    services.update_settings(person, {"time_zone": "Pacific/Pago_Pago"}, "claude")
    ask(person, amount_of="steps", target_value=8000)
    with db.new_session() as s:
        user = s.get(User, person)
        seen = targets.held(s, user, DAY + timedelta(days=8))
        assert {seen.aim("steps", DAY + timedelta(days=n)) for n in range(1, 8)} == {8000}


def test_an_amount_taken_away_comes_back_however_many_goals_are_open(person, monkeypatch):
    first = ask(person, amount_of="water", target_value=2000)
    gone = ask(person, amount_of="water", status="dropped")
    monkeypatch.setattr(goals, "GOALS_OPEN", 0)
    back = services.restore_entry(person, "goal", first["id"], "claude", undo_edit=True, revision=gone["amount"]["revision"])
    assert "error" not in back and held(person) == {"water": 2000}


def test_a_list_of_the_record_says_the_amounts_too(person):
    ask(person, amount_of="steps", target_value=9000)
    assert services.get_data(person, {"area": "measurements"})["amounts"] == {"steps": "9,000 steps a day or more"}


@pytest.mark.parametrize("sent, field, words", [
    ({"amount_of": "alcohol", "target_value": 2}, "amount_of", "is not an amount Spotter keeps"),
    ({"amount_of": "steps"}, "target_value", "is missing"),
    ({"amount_of": "steps", "target_value": 300000}, "target_value", "is outside 0 to 200,000"),
    ({"amount_of": "food", "target_value": 100}, "target_value", "target_value 100 is outside 800 to 10,000"),
    ({"amount_of": "food", "target_value": 2000, "status": "hit"}, "status", "never hit"),
])
def test_what_cannot_be_an_amount_is_said_under_its_field(person, sent, field, words):
    out = ask(person, **sent)
    assert out["field"] == field and words in out["message"] and held(person) == {}


def test_a_date_on_an_amount_is_said_to_count_for_nothing(person):
    out = ask(person, amount_of="steps", target_value=10000, target_date="2027-03-31")
    assert out["warnings"] == ["target_date was ignored: an amount is kept to every day or week, so it has no date."]


def test_an_amount_is_in_no_read_of_goals(person):
    """No plan line, no pace and no share of the way: it is no goal, and no open goal of the cap."""
    ask(person, amount_of="steps", target_value=10000)
    with db.new_session() as s:
        user = s.get(User, person)
        assert goals.open_numbers(s, user, DAY) == [] and goals._open_goals(s, person) == 0 and goals.ids(s, user) == set()
        assert goals.as_they_stood(s, user, ago(0), today=DAY, history={}) == ([], [])
    assert services.get_goals(person, include_closed=True)["goals"] == services.goal_charts(person)["goals"] == []
    assert services.whoami(person).get("goals", []) == [] and services.what_is_logged(person)["goals"] == []


def test_a_goal_says_whether_it_is_to_reach_or_to_stay(person):
    assert ask(person, kind="bodyweight", target_value=75)["shape"] == "reach"
    assert ask(person, kind="bodyweight", aim="hold", high=80)["shape"] == "stay"


# ================================================================ where one is read

def walked(uid, **steps):
    """Steps by how many days ago."""
    for n, count in steps.items():
        out = services.log_measurement(uid, {"kind": "steps", "value": count, "date": ago(int(n[1:])).isoformat()}, "claude")
        assert "error" not in out, out


def text_of(uid, show):
    from app.services import page_reads
    from tests.test_pieces_reads import ask as show_
    from tests.test_pieces_reads import said
    return said(page_reads.answer(uid, show_(uid, show)))


def test_whoami_and_what_is_logged_name_each_amount(person):
    assert "amounts" not in services.whoami(person) and "amounts" not in services.what_is_logged(person)
    ask(person, amount_of="steps", target_value=10000)
    ask(person, amount_of="workouts", target_value=4)
    said = {"workouts": "4 workouts a week or more", "steps": "10,000 steps a day or more"}
    assert services.whoami(person)["amounts"] == services.what_is_logged(person)["amounts"] == said
    assert services.goal_charts(person)["amounts"] == said  # what the Goals page is drawn from


def test_todays_log_says_what_is_left_of_the_day(person):
    from app.services import log
    ask(person, amount_of="steps", target_value=10000)
    ask(person, amount_of="water", target_value=2000)
    walked(person, d0=7200)
    assert log.get_log_page(person)["standing"]["amounts"] == [
        "10,000 steps a day or more: 7,200 steps so far, 2,800 steps to go.", "2,000 ml of water a day or more: nothing logged yet today."]


@pytest.mark.parametrize("thing, aim, kind, value, says", [
    ("sleep", 8, "sleep_hours", 6.5, "8 h of sleep a day or more: 6.5 h so far, 1.5 h to go."),
    ("sleep", 7.17, "sleep_hours", 7.17, "7.17 h of sleep a day or more: 7.17 h so far, met."),
    ("water", 2000, "water_ml", 1250, "2,000 ml of water a day or more: 1,250 ml so far, 750 ml to go."),
])
def test_a_day_is_judged_in_the_unit_of_its_amount(person, thing, aim, kind, value, says):
    """A night of 6.5 hours is not 390 of the 8 asked for (a chat on Sonnet 5.6, 28 December 2026)."""
    from app.services import log
    ask(person, amount_of=thing, target_value=aim)
    assert "error" not in services.log_measurement(person, {"kind": kind, "value": value}, "claude")
    assert log.get_log_page(person)["standing"]["amounts"] == [says]


def test_nights_short_of_the_sleep_asked_for_are_not_met(person):
    set_on(person, "sleep", 8, ago(20))
    for n, slept in enumerate((6.5, 6, 8, 7, 6.5, 6, 7), start=1):
        out = services.log_measurement(person, {"kind": "sleep_hours", "value": slept, "date": ago(n).isoformat()}, "claude")
        assert "error" not in out, out
    assert "Sleep target met on 1 of 7 days" in text_of(person, "sleep")
    from app.services import review
    assert "sleep in the last 7 days" in review.get_trends(person)["summary"].lower()


def test_the_review_says_an_amount_that_the_last_days_missed(person):
    """5 days of 8,000, 7,000, 9,000, 6,000 and 10,000 are 40,000, so 8,000 a day against 10,000. Today is not over."""
    set_on(person, "steps", 10000, ago(20))
    walked(person, d1=8000, d2=7000, d3=9000, d4=6000, d5=10000, d0=100)
    assert "8,000 steps a day over 5 logged days, against 10,000 steps" in text_of(person, "trends")


def test_the_goals_read_lists_the_amounts_under_their_own_heading(person):
    set_on(person, "steps", 8000, ago(20))
    walked(person, d1=8000, d2=7000, d3=9000)
    words = text_of(person, "goals")
    assert "Daily and weekly amounts: 8,000 steps a day or more. Steps target met on 2 of 3 days in the last 7 days" in words


# ================================================================ their own words

def notes(uid):
    from app.services.memory import MemoryNote
    with db.new_session() as s:
        return [(n.text, n.kind, n.lasts, n.for_date) for n in s.query(MemoryNote).filter_by(user_id=uid)]


def test_words_with_no_number_are_kept_as_a_note(person):
    choose(person, True, True)
    out = ask(person, text="get abs")
    assert (out["shape"], out["saved"]) == ("words", filing.SAVED_WORDS)
    assert notes(person) == [("get abs", "aim", "until changed", None)] and rows(person) == []
    assert services.get_goals(person, include_closed=True)["goals"] == []


@pytest.mark.parametrize("text", ["feel fitter", "keep up with my kids", "look good at my wedding", "stop being tired"])
def test_words_that_name_nothing_spotter_knows_are_kept_in_one_call(person, text):
    """A note says what it is about, and nobody is asked for that here (3 chats on Sonnet 5.6, 28 December 2026)."""
    choose(person, True, True)
    assert ask(person, text=text)["saved"] == filing.SAVED_WORDS and notes(person) == [(text, "aim", "until changed", None)]


def test_words_with_a_day_keep_it_and_a_number_in_them_is_pointed_at(person):
    choose(person, True, True)
    out = ask(person, text="run a 10k with my sister", target_date="2027-03-31")
    assert out["warnings"] == [filing.NUMBER_IN] and out["saved"] == filing.WORDS_NUMBER
    [(_, _, _, day)] = notes(person)
    assert day.isoformat() == "2027-03-31"


def test_private_notes_get_one_answer_whatever_is_stored(person):
    choose(person, True, False)
    first, again = ask(person, text="get abs"), ask(person, text="get abs")
    assert first == again and "id" not in first and first["saved"] == filing.SAVED_WORDS


def test_with_notes_off_nothing_is_kept_and_it_says_so(person):
    choose(person, False, False)
    out = ask(person, text="get abs")
    assert (out["shape"], out["saved"], out["summary"]) == ("words", False, filing.NOTES_OFF) and notes(person) == []
    assert ask(person, amount_of="steps", target_value=10000)["shape"] == "amount"


# ================================================================ through the app's own endpoint, against the published shape

def test_an_assistant_files_all_three_through_one_function(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    amount = call(client, token, "set_goal", amount_of="steps", target_value=10000)
    assert (amount["shape"], amount["revision"]) == ("amount", 1) and amount["summary"].startswith("Saved: 10,000 steps a day")
    assert call(client, token, "set_goal", text="get abs")["shape"] == "words"
    assert call(client, token, "set_goal", kind="bodyweight", target_value=75)["shape"] == "reach"
    changed = call(client, token, "set_goal", goal_id=amount["id"], revision=amount["revision"], target_value=12000)
    assert changed["amount"]["was"] == 10000 and held(uid) == {"steps": 12000}
    assert call(client, token, "whoami")["amounts"] == {"steps": "12,000 steps a day or more"}
    call(client, token, "get_log")
    call(client, token, "what_is_logged")
    assert call(client, token, "set_goal", kind="nonsense", target_value=3)["error"] == "invalid_field"
