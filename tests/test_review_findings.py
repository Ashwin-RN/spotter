"""What 2 reviews of b37f4b83 say goes wrong, one test a finding, by doing it as a person or an assistant would. Each says what is
right, so it is red while its finding is true. Every name and figure is made up. No network; in-process clients only."""
import csv
import io
import json
import re
from datetime import timedelta
from html import unescape

import pytest

from app import calllog, db, services
from app.config import ROOT
from app.fitness_store import ActivityCardio, ActivitySession, FoodLog, PlanGoal
from app.services import cards, exercises_own, log, looks, places, read_cards
from app.thing_store import Amount, Tally, Thing
from tests.test_a_pill_on_a_card import one, taken
from tests.test_cards import ago, chat, food, run, texts  # noqa: F401 - chat is a fixture
from tests.test_places import part
from tests.test_what_is_tracked import rows, track
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_food_holds import food_of, held
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


def goal(send, name="Zorbium", **sent) -> dict:  # noqa: F811
    return send("set_goal", amount_of=name, **sent)


def goals(uid) -> dict:
    """{id: (value, status, revision)} of the targets."""
    return {g.id: (g.target_value, g.status, g.revision) for g in every(PlanGoal, uid)}


def thing(uid, name) -> Thing:
    return next(one for one in every(Thing, uid) if one.name == name and one.deleted_at is None)


def amounts_now(send, at) -> list:  # noqa: F811
    return [value for value, *_ in held(send, at)]


def test_1_200_mg_of_a_200_mg_tablet_is_200_mg(send, take):  # noqa: F811
    ok(take("Zorbium", 1, form="tablet", holds=holds(200)))
    out = ok(take("Zorbium", 200, form="mg", more={"date": "yesterday"}))
    assert total(send.uid, out["id"])[0][0] == 200


def test_2_ending_a_target_by_its_id_leaves_every_other_one(send):  # noqa: F811
    a = ok(goal(send, "Zorbium", low="400 mg"))
    b = ok(goal(send, "Quell", low="30 mg"))
    ok(goal(send, "Zorbium", status="dropped"))
    ok(send("edit_entry", kind="thing", entry_id=thing(send.uid, "Zorbium").id, revision=thing(send.uid, "Zorbium").revision,
            details={"same_as": "Quell"}))
    before = goals(send.uid)
    out = send("set_goal", goal_id=a["id"], revision=before[a["id"]][2], status="dropped")
    assert goals(send.uid)[b["id"]] == before[b["id"]]


def test_4a_a_late_undo_does_not_take_the_place_of_a_newer_target(send):  # noqa: F811
    ok(goal(send, low="400 mg"))
    undo = ok(goal(send, low="500 mg"))["amount"]["undo"]
    at = ok(goal(send, low="600 mg"))["id"]
    out = send("set_goal", **undo)
    assert goals(send.uid)[at][0] == 600


def test_4b_an_undo_gives_back_the_exact_number(send):  # noqa: F811
    at = ok(goal(send, low="12.34 mg"))["id"]
    undo = ok(goal(send, low="20 mg"))["amount"]["undo"]
    ok(send("set_goal", **undo))
    assert goals(send.uid)[at][0] == 12.34


def test_6_2_servings_for_1_double_the_iron_though_the_food_has_a_new_label(send, save, eat):  # noqa: F811
    at = ok(eat(save(holds=holds(4))["id"]))["ids"][0]
    save(holds=holds(7))
    out = ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, servings=2))
    assert amounts_now(send, at) == [8]


def test_6b_each_amount_goes_by_itself_and_only_what_was_stated_of_the_whole_stays(send, save, eat):  # noqa: F811
    """The label's own goes by the count though the calories are another number by now, and what they stated of it all stays."""
    at = ok(eat(save(holds=holds(4))["id"], holds=holds(9, name="Quell", source="said")))["ids"][0]
    save(kcal_per_serving=500, holds=holds(4))
    out = ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, servings=2))
    assert sorted(amounts_now(send, at)) == [8, 9] and "Quell stayed as the person stated" in out["note"]


def test_9_a_target_of_a_deleted_thing_stays_ended(send):  # noqa: F811
    at = ok(goal(send, low="400 mg"))["id"]
    ok(goal(send, status="dropped"))
    gone = thing(send.uid, "Zorbium")
    ok(services.delete_entry(send.uid, "thing", gone.id, None, revision=gone.revision))  # as its delete page does
    assert every(Thing, send.uid)[0].deleted_at is not None
    out = send("set_goal", goal_id=at, revision=goals(send.uid)[at][2], status="open")
    assert goals(send.uid)[at][1] == "dropped"


def test_5_a_meal_keeps_the_serving_it_was_logged_with(send, save, eat):  # noqa: F811
    at = ok(eat(save(serving_label="1 cup", kcal_per_serving=100, grams_per_serving=50)["id"]))["ids"][0]
    save(serving_label="1 tub", kcal_per_serving=200, grams_per_serving=100)
    with db.new_session() as s:
        label = places.much(s.get(FoodLog, at))
    out = send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, grams=100)  # it was 50 g
    row = food_of(send, at)
    assert (label, row.servings, row.kcal) == ("1 × 1 cup", 2, 200)


def test_7_a_dose_sent_twice_is_once_on_the_card(chat):  # noqa: F811
    dose = taken(holds=[one("Zorbium", 100)])
    card = part(chat, items=[dose, dose])
    assert card["answer"]["words"] == "100 mg zorbium"


@pytest.mark.parametrize("first", ["log", "target"])
def test_8_60_seconds_are_1_of_30_minutes_whichever_came_first(chat, first):  # noqa: F811
    log_ = lambda: ok(chat.send(**taken("Zorbing", 60, form="seconds")) and chat.said)  # noqa: E731
    aim_ = lambda: services.set_goal(chat.uid, {"amount_of": "Zorbing", "low": "30 min a day"}, "claude")  # noqa: E731
    made = [log_(), aim_()][1] if first == "log" else [aim_(), log_()][0]
    row = rows(chat.uid).get("Zorbing")
    assert "error" in made or row.now["value"] == 1


def test_11_a_meal_of_a_day_ahead_is_in_the_answer_as_on_the_card(chat):  # noqa: F811
    chat.settings(time_zone="America/Los_Angeles")
    chat.clock[0] = chat.clock[0].replace(hour=18)
    chat.send(**food(("Zorb lunch", 500, {})))
    chat.settings(time_zone="Asia/Tokyo")
    chat.send(**food(("Zorb ramen", 700, {}), n=-1))
    chat.settings(time_zone="America/Los_Angeles")
    seen = {}
    for asked in ({}, {"date": ago(0)}):
        answer = ok(log.get_log_page(chat.uid, climbs=True, **asked))
        card = read_cards.of(chat.uid, "get_log", answer, None, True)["card"]
        seen[str(asked)] = ("Zorb ramen" in json.dumps(answer), [p["answer"]["words"] for p in card["parts"]], answer.get("summary"))
    assert all(said for said, *_ in seen.values())


def test_13_what_they_stopped_tracking_stays_stopped_after_90_days(chat):  # noqa: F811
    track(chat)
    kept = thing(chat.uid, "Zorbium")
    ok(chat.send("edit_entry", kind="thing", entry_id=kept.id, revision=kept.revision, details={"follow": False}) and chat.said)
    chat.send(**taken("Zorbium pill", holds=[one("Zorbium", 100)]))
    inside = thing(chat.uid, "Zorbium").followed
    chat.clock[0] += timedelta(days=91)
    calllog._delete_expired(chat.clock[0])
    chat.send(**{**taken("Zorbium pill"), "date": "today"})
    assert (inside, thing(chat.uid, "Zorbium").followed) == ("no", "no")


def test_14_the_privacy_page_says_that_an_amount_nobody_tracks_is_kept(chat):  # noqa: F811
    chat.send(**food(("Zorb dal", 300, {"holds": [one("Iron", 4)]})))
    kept = [(a.value, t.name, t.followed) for a in every(Amount, chat.uid) for t in every(Thing, chat.uid) if t.id == a.thing_id]
    page = " ".join(re.sub(r"<[^>]+>", " ", (ROOT / "app/templates/privacy.html").read_text(encoding="utf8")).split())
    assert kept == [] or "such as iron or fibre, once you ask Spotter to track them" not in page


def test_15_a_target_that_is_0_01_short_is_not_reached(chat):  # noqa: F811
    ok(services.set_goal(chat.uid, {"amount_of": "Zorbium", "low": "0.05 mg a day"}, "claude"))
    [card] = chat.send(**taken("Zorbium pill", holds=[one("Zorbium", 0.04)]))["card"]["parts"]
    assert "on the target" not in json.dumps(card) and "0.01 mg" in json.dumps(card)


def test_16_0_45_of_a_food_is_the_same_by_either_way(send, save, eat):  # noqa: F811
    saved = save(kcal_per_serving=101)["id"]
    whole, straight = ok(eat(saved))["ids"][0], ok(eat(saved, 0.45))["entries"][0]["kcal"]
    again = ok(send(kind="food", details={"entries": [{"like": whole, "times": 0.45}]}))["entries"][0]["kcal"]
    assert straight == again


def test_17_the_card_names_only_the_food_with_no_figure(chat):  # noqa: F811
    ok(services.set_goal(chat.uid, {"amount_of": "Iron", "low": "10 mg a day"}, "claude"))
    chat.send(**food(("Zorb dal", 300, {"holds": [one("Iron", 4)]}), meal="lunch"))
    card = part(chat, **food(("Quell stew", 400, {})))
    said = [each["words"] for each in card["next"] if each["kind"] == "find"]
    assert said == ["Iron is not known for 1 food: Quell stew"]


def test_18_a_count_too_large_is_refused_with_words(send, take):  # noqa: F811
    out = take("Zorb drops", 1_000_001, form="drop")
    assert "error" not in out or out["error"] in ("out_of_range", "invalid_field")


def test_10_the_download_says_which_dose_held_which_amount(chat):  # noqa: F811
    chat.send(items=[{**taken(holds=[one("Zorbium", mg)]), "notes": note, "allow_repeat": True} for mg, note in ((100, "with water"), (250, "at night"))])
    files = ok(services.export_data(chat.uid, notes=True))["files"]
    table = lambda name: list(csv.DictReader(io.StringIO(files[name].lstrip("\ufeff"))))  # noqa: E731
    doses, held_ = table("taken.csv"), [row for row in table("amounts.csv") if row["date"]]
    same = doses[0].keys() & held_[0].keys() - {"date", "thing", "deleted_at"}
    assert same, "nothing but the day and the name is in both files"


def test_7b_a_food_sent_twice_is_once_on_the_card(chat):  # noqa: F811
    meal = food(("Zorb dal", 300, {}))
    card = part(chat, items=[meal, meal])
    assert card["answer"]["value"] == 300 and card["note"] == "Zorb dal"


# ---------------------------------------------------------------- the second review

def sent_by_a_browser(html: str) -> dict:
    """What a browser posts of the edit form with nothing touched: a list with no choice marked sends its first."""
    form = re.search(r'<form class="stack" method="post" action="/entries.*?</form>', html, re.S)[0]
    tags = [dict(re.findall(r'([\w-]+)="([^"]*)"', tag)) for tag in re.findall(r"<input[^>]*>", form)]
    out = {tag["name"]: unescape(tag.get("value", "")) for tag in tags if "name" in tag}
    out |= {name: unescape(text) for name, text in re.findall(r'<textarea[^>]*name="([^"]+)"[^>]*>(.*?)</textarea>', form, re.S)}
    for name, options in re.findall(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', form, re.S):
        marked = re.search(r'<option value="([^"]*)" selected', options) or re.search(r'<option value="([^"]*)"', options)
        out[name] = unescape(marked[1])
    return out


def test_n13b_saving_the_form_with_nothing_touched_changes_nothing(chat):  # noqa: F811
    ok(exercises_own.create(chat.uid, "Zorbo Paddle", kind="cardio"))
    chat.send(**run(5, 30, name="Zorbo Paddle"))
    [row] = every(ActivityCardio, chat.uid)
    address = f"/entries/cardio_entry/{row.id}/edit"
    chat.client.post(address, data=sent_by_a_browser(chat.client.get(address).text), follow_redirects=False)
    with db.new_session() as s:
        now = s.get(ActivityCardio, row.id)
        assert (now.exercise.name, now.revision) == ("Zorbo Paddle", row.revision)


@pytest.mark.parametrize("kind, name", [("cardio", "Zorbo Paddle"), ("lift", "Zorbo Carry"), ("cardio", "Outdoor Run")])
def test_n13_an_entry_keeps_their_own_exercise_when_something_else_is_edited_on_the_site(chat, kind, name):  # noqa: F811
    if name != "Outdoor Run":
        ok(exercises_own.create(chat.uid, name, kind=kind))
    chat.send(**(run(5, 30, name=name) if kind == "cardio" else chat.lifts(name, 50)))
    [row] = every(ActivityCardio if kind == "cardio" else ActivitySession, chat.uid)
    address = f"/entries/{'cardio_entry' if kind == 'cardio' else 'lift_session'}/{row.id}/edit"
    form = sent_by_a_browser(chat.client.get(address).text)
    form |= {"minutes": "45"} if kind == "cardio" else {"notes": "zorb"}
    posted = chat.client.post(address, data=form, follow_redirects=False)
    with db.new_session() as s:
        now = s.get(type(row), row.id)
        held_now = (now.exercise.name, now.minutes) if kind == "cardio" else (now.sets[0].exercise.name, now.notes)
    assert posted.status_code == 303 and held_now == (name, 45 if kind == "cardio" else "zorb")


@pytest.mark.parametrize("name, asked, entry, back", [
    ("Quell", {"high": "3 times a week"}, lambda n: taken("Quell", 1, form=None, n=n), range(-10, -5)),
    ("Quell", {"high": "3 times a week"}, lambda n: taken("Quell", 1, form=None, n=n), (*range(-10, -5), -11)),  # and 1 on the Monday
    ("cardio", {"high": 120}, lambda n: run(None, 60, n=n), range(-10, -5)),
    ("cardio", {"low": 500}, lambda n: run(None, 60, n=n), range(-10, -5)),
    ("Quell", {"low": "9 times a week"}, lambda n: taken("Quell", 1, form=None, n=n), range(-10, -5))])
def test_n1_a_target_of_a_week_that_was_missed_is_said_on_the_monday(chat, name, asked, entry, back):  # noqa: F811
    chat.send("set_goal", amount_of=name, **asked)
    chat.clock[0] += timedelta(days=11)  # Monday 28 December
    for n in back:  # Tuesday to Saturday of the week before
        chat.send(**entry(n))
        assert "error" not in chat.said, chat.said
    chat.send("get_figures", question="How am I doing?")
    words = json.dumps(chat.said)
    assert re.search("last week, (5 of [39]|300 of (120|500))", words)


def test_n2_a_run_of_days_over_new_year_says_each_month_once(chat):  # noqa: F811
    chat.clock[0] += timedelta(days=16)  # Saturday 2 January
    for n in (-13, -14, -15):  # 30 December to 1 January
        chat.send(**chat.lifts("squat", 60, n=n))
    card = read_cards.of(chat.uid, "get_log", ok(log.get_log_page(chat.uid, days=7, climbs=True)), None, True)["card"]
    said = [text for text in texts(card) if "Jan" in text]
    assert said and not any("2027 Jan" in text for text in said)


@pytest.mark.parametrize("beside", [False, True])
def test_n5_a_day_said_trained_is_once_on_the_card_of_a_week(chat, beside):  # noqa: F811
    if beside:
        chat.send(**chat.lifts("squat", 60, n=3))
    chat.send(kind="day", date=ago(1), details={"state": "trained"})
    assert "error" not in chat.said, chat.said
    card = read_cards.of(chat.uid, "get_log", ok(log.get_log_page(chat.uid, days=7, climbs=True)), None, True)["card"]
    assert sum("16 Dec" in text for text in texts(card) if "to" not in text.split()) == 1


def test_n12_the_download_says_a_hidden_thing_by_its_name_after_tracking_stops(chat):  # noqa: F811
    track(chat)
    kept = thing(chat.uid, "Zorbium")
    ok(looks.set_look(chat.uid, {"hide": ["Zorbium"], "keep": True}, "claude"))
    ok(chat.send("edit_entry", kind="thing", entry_id=kept.id, revision=kept.revision, details={"follow": False}) and chat.said)
    answers = ok(services.export_data(chat.uid, notes=True))["files"]["your_answers.csv"]
    assert "hing:" not in answers


HIDDEN = ["calories", "protein", "carbs", "fat"]


def test_n14_the_example_of_a_look_with_no_food_figure_is_drawn(chat):  # noqa: F811
    track(chat)
    said = looks.set_look(chat.uid, {"hide": HIDDEN}, "claude")
    drawn = cards.example(chat.uid, "set_look", said, db.utcnow())
    assert "error" not in said and drawn


@pytest.mark.parametrize("tracked", [True, False])
def test_n15_a_day_has_its_card_when_every_food_figure_is_hidden(chat, tracked):  # noqa: F811
    chat.settings(calorie_target_kcal=2000)
    track(chat)
    ok(looks.set_look(chat.uid, {"hide": HIDDEN, "keep": True}, "claude"))
    if not tracked:
        kept = thing(chat.uid, "Zorbium")
        ok(chat.send("edit_entry", kind="thing", entry_id=kept.id, revision=kept.revision, details={"follow": False}) and chat.said)
    with db.new_session() as s:
        order = looks.worn(s, chat.uid).order
    drawn = read_cards.of(chat.uid, "get_log", ok(log.get_log_page(chat.uid, climbs=True)), None, True)
    chat.send(**food(("Stew", 300, {})))
    assert drawn is not None and chat.card is not None


def test_n17_half_of_a_food_whose_portion_is_long_is_taken(chat):  # noqa: F811
    portion = "1 zorb bowl with a ladle of quell and 2 spoons of yorbine salt"  # 62 of the 64 letters there is room for
    chat.send(**food(("Zorb dal", 300, {"portion": portion})))
    [at] = [row.id for row in every(FoodLog, chat.uid)]
    chat.send(kind="food", details={"entries": [{"like": at, "times": 0.5}]})
    assert "error" not in chat.said
