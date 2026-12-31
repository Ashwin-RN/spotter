"""A target on a thing of the person's own, such as a mineral, a drink or a sauna: set by set_goal, and read wherever a target is
(app/services/targets.py). Every name and figure is made up. No network; in-process clients only."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db
from app.fitness_store import PlanGoal
from app.models import User
from app.services import amounts, export_data, set_goal, targets, things
from app.thing_store import Thing
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import DAY, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

PAGES = (f"/day/{DAY}", "/progress", "/goals", "/routines", "/foods", "/settings", "/view", "/view?show=goals", "/view?show=trends")
READS = (("whoami", {}), ("read_log", {}), ("read_log", {"days": 7}), ("what_is_logged", {}), ("get_goals", {}), ("get_trends", {}),
         ("get_data", {"area": "food"}), ("get_figures", {"question": "how am I doing"}), ("get_figures", {"show": "goals"}))


@pytest.fixture
def send(site):  # noqa: F811
    http, token, uid, _ = site

    def sent(function: str, **arguments) -> dict:
        return json.loads(raw(http, token, function, **arguments))
    sent.uid, sent.page = uid, lambda path: page_of(http, path)
    return sent


def kept(uid: int, name: str, value: float, *, unit: str | None = "mg", direction: str = "up", days: int = 1, ago: int = 0) -> str:
    """A target put straight in the table, and its thing: its name in targets.every."""
    with db.session_scope() as s:
        thing, err = things.make(s, uid, name, things.SUBSTANCE if unit else things.OWN, unit)
        assert err is None, err
        thing.followed = things.IN_FOOD_TOO
        s.add(PlanGoal(user_id=uid, kind="amount", unit="own", thing_id=thing.id, start_value=0, start_date=DAY - timedelta(days=ago),
                       target_value=value, direction=direction, status="open", text="", details=json.dumps({"days": days}) if days > 1 else None))
        return things.id_of(thing)


def test_no_reader_asks_the_fixed_9_for_a_target_that_is_kept(send):
    named = kept(send.uid, "Zorbium", 400), kept(send.uid, "Sauna", 3, unit=None, days=7), kept(send.uid, "Yorbine", 14, direction="down")
    for path in PAGES:
        assert send.page(path), path
    for function, asked in READS:
        assert "error" not in send(function, **asked), (function, asked)
    assert send("whoami")["amounts"] == {"Zorbium": "400 mg of Zorbium a day or more", "Sauna": "3 × Sauna a week or more",
                                         "Yorbine": "14 mg of Yorbine a day or less"}
    with db.session_scope() as s:
        user = s.get(User, send.uid)
        assert set(named) <= set(targets.every(s, user)) and set(targets.now(s, user)) == set(named)
        assert targets.held(s, user, DAY).on(DAY).side(named[2]) == "or less"


def test_2_things_of_one_name_are_2_targets_and_neither_hides_the_other(send):
    with db.session_scope() as s:
        user = s.get(User, send.uid)
        targets.put(s, user, "water", 2000, "web")
    kept(send.uid, "water", 3, unit=None)
    assert send("whoami")["amounts"] == {"water": "2,000 ml of water a day or more, and 3 × water a day or more"}


# ---------------------------------------------------------------- the way in

def goal(send, name="Zorbium", **sent) -> dict:
    return send("set_goal", amount_of=name, **sent)


def of(send, name="Zorbium") -> Thing | None:
    with db.new_session() as s:
        return s.scalar(select(Thing).where(Thing.user_id == send.uid, Thing.name == name, Thing.deleted_at.is_(None)))


def stands(send) -> dict:
    return send("whoami").get("amounts", {})


def on_day(send, name: str, ago: int, days: int | None = None):
    """(the value, its side) a target of a thing had so many days ago."""
    with db.new_session() as s:
        held = targets.held(s, s.get(User, send.uid), DAY)
        value = held.aim(things.id_of(of(send, name)), DAY - timedelta(days=ago), days)
        return value and (value, held.side(things.id_of(of(send, name)), DAY - timedelta(days=ago)))


def started(send, ago: int) -> None:
    """The one target as it was set so many days ago."""
    with db.session_scope() as s:
        s.scalar(select(PlanGoal).where(PlanGoal.user_id == send.uid, PlanGoal.kind == "amount")).start_date = DAY - timedelta(days=ago)


def test_a_new_name_with_its_unit_starts_the_thing_and_sets_the_target(send):
    out = goal(send, "Zorbium", low="400 mg")
    assert out["saved"] == "Saved: 400 mg of Zorbium a day or more, from Thu 17 Dec. Counts food and what you take."
    assert out["note"] == f"New: Zorbium. To take back both: set_goal as undo has it, then delete_entry, kind thing, entry_id {of(send).id}."
    assert (of(send).unit, of(send).followed) == ("mg", "all") and stands(send) == {"Zorbium": "400 mg of Zorbium a day or more"}


@pytest.mark.parametrize("sent, says", [
    ({"high": "14 units a week"}, "14 units of Yorb a week or less"),
    ({"low": "1,000 IU per day"}, "1,000 IU of Yorb a day or more"),
    ({"target_value": 30, "direction": "up"}, None),
    ({"low": "0.4g"}, "0.4 g of Yorb a day or more"),
    ({"high": "0 units weekly"}, "0 units of Yorb a week or less"),
    ({"low": "2.5 cups/day"}, "2.5 cups of Yorb a day or more"),
])
def test_the_number_has_its_unit_and_its_days_in_it(send, sent, says):
    goal(send, "Yorb", **sent)
    assert stands(send) == ({"Yorb": says} if says else {})


def test_a_number_with_no_unit_starts_nothing(send):
    out = goal(send, "zorb", low=50)
    assert (out["field"], out["message"]) == ("amount_of", "'zorb' is not an amount Spotter keeps yet, and '50' has no unit.")
    assert out["fix"] == 'Nothing was started. Ask them which unit, then send it with the number, such as "400 mg", or "3 times a week" for something they do.'
    assert of(send, "zorb") is None and stands(send) == {}


def test_a_side_nobody_said_is_asked_for_and_nothing_is_started(send):
    out = goal(send, target_value=None, text="x", direction="none", low=None, high=None)
    assert out["error"] == "missing_field"
    with db.session_scope() as s:
        out = set_goal(send.uid, {"amount_of": "Zorbium", "target_value": "400 mg"}, "claude")
    assert (out["message"], out["fix"]) == ("At least or at most 400 mg?", "Nothing was saved. Send low for at least, high for at most.")
    out = goal(send, low="400 mg", high="600 mg")
    assert out["message"] == "An amount has one number." and of(send) is None


def test_a_new_target_takes_the_place_of_the_old_one_whichever_side_it_has(send):
    goal(send, low="400 mg")
    out = goal(send, low="420 mg")
    assert out["saved"].startswith("Saved: 420 mg of Zorbium a day or more, from Thu 17 Dec. It was 400 mg or more.")
    out = goal(send, high="0.6 g")
    assert out["saved"].startswith("Saved: 600 mg of Zorbium a day or less, from Thu 17 Dec. It was 420 mg or more.")
    assert stands(send) == {"Zorbium": "600 mg of Zorbium a day or less"}
    assert goal(send, high="600 mg")["saved"].startswith("Set already: 600 mg of Zorbium a day or less.")
    with db.new_session() as s:
        assert len(s.scalars(select(PlanGoal).where(PlanGoal.user_id == send.uid)).all()) == 1


def test_the_way_back_of_a_change_gives_the_one_before(send):
    goal(send, low="400 mg a week")
    out = goal(send, high="500 mg a day")
    assert stands(send) == {"Zorbium": "500 mg of Zorbium a day or less"}
    send("set_goal", **out["amount"]["undo"])
    assert stands(send) == {"Zorbium": "400 mg of Zorbium a week or more"}
    out = goal(send, status="dropped")
    assert out["saved"] == "Taken away: 400 mg of Zorbium a week or more. The days it held for keep it." and stands(send) == {}
    assert of(send).followed == "all"
    send("set_goal", **out["amount"]["undo"])
    assert stands(send) == {"Zorbium": "400 mg of Zorbium a week or more"}


def test_undoing_a_target_that_started_its_thing_takes_back_both(send):
    out = goal(send, low="400 mg")
    assert "error" not in send("set_goal", **out["amount"]["undo"])
    thing = of(send)
    with db.session_scope() as s:
        assert things.in_use(s, s.get(Thing, thing.id)) is None
        things.delete(s, s.get(Thing, thing.id), "web")
    assert of(send) is None and stands(send) == {}
    gone = send("restore_entry", kind="goal", entry_id=out["id"], undo_edit=True, revision=2)
    assert gone["message"] == "Zorbium was deleted." and stands(send) == {}


def test_a_target_keeps_its_thing_tracked(send):
    goal(send, low="400 mg")
    thing = of(send)
    out = send("edit_entry", kind="thing", entry_id=thing.id, revision=thing.revision, details={"follow": False})
    assert out["message"] == "Zorbium has an open target, so it is tracked."
    assert out["fix"] == "Nothing was saved. The target must end first." and of(send).followed == "all"
    ended = goal(send, status="dropped")
    assert "error" not in send("edit_entry", kind="thing", entry_id=thing.id, revision=of(send).revision, details={"follow": False})
    assert of(send).followed == "no"
    assert "error" not in send("restore_entry", kind="goal", entry_id=ended["id"], undo_edit=True, revision=ended["amount"]["revision"])
    assert of(send).followed == "all"


def test_a_target_of_a_name_that_is_joined_is_of_the_one_it_is_read_as(send):
    goal(send, "Zorbium", low="400 mg")
    send("write_log", kind="thing", details={"name": "Yorbium", "unit": "mg", "follow": False})
    one, other = of(send, "Zorbium"), of(send, "Yorbium")
    out = send("edit_entry", kind="thing", entry_id=one.id, revision=one.revision, details={"same_as": "Yorbium"})
    assert "error" not in out and stands(send) == {"Yorbium": "400 mg of Yorbium a day or more"}
    assert of(send, "Yorbium").followed == "all"
    assert goal(send, "Zorbium", low="500 mg")["amount"]["of"] == "Yorbium"
    assert stands(send) == {"Yorbium": "500 mg of Yorbium a day or more"} and other.id == of(send, "Yorbium").id


def test_a_change_from_a_day_to_a_week_leaves_the_past_weeks_as_they_were(send):
    goal(send, "Yorb", high="2 units a day")
    started(send, 20)
    goal(send, "Yorb", high="2 units a week")
    assert on_day(send, "Yorb", 0) == (2, "or less") and on_day(send, "Yorb", 0, days=1) is None
    assert on_day(send, "Yorb", 1) is None and on_day(send, "Yorb", 1, days=1) == (2, "or less")
    with db.new_session() as s:
        held = targets.held(s, s.get(User, send.uid), DAY)
        name = things.id_of(of(send, "Yorb"))
        week = DAY - timedelta(days=DAY.weekday() + 1)
        assert held.met(name, {week: 1.0, DAY: 1.0}) == (1, 1, 1)
        assert held.of(name, (week, DAY)) == [(2, DAY, "or less")]
        assert held.changes(name) == [(2, DAY - timedelta(days=20)), (2, DAY)]
    earlier = send("get_data", area="food", from_date="2026-12-10")["earlier_targets"]
    assert [row["amounts"] for row in earlier] == [{"Yorb": "2 units of Yorb a day or less"}]


def test_a_thing_that_is_counted_takes_a_number_alone_and_a_word_beside_it_counts_for_nothing(send):
    send("write_log", kind="taken", details={"name": "Sauna", "count": 1})
    out = goal(send, "sauna", low="3 sessions a week")
    assert out["saved"] == "Saved: 3 × Sauna a week or more, from Thu 17 Dec."
    assert out["note"] == "Each one they log is kind taken, name Sauna, count."
    assert goal(send, "sauna", low="3 a week")["saved"] == "Set already: 3 × Sauna a week or more."


def test_of_a_pill_and_what_it_holds_with_one_name_the_unit_says_which(send):
    send("write_log", kind="taken", details={"name": "Zorbium", "count": 1, "holds": [{"name": "Zorbium", "amount": 200, "unit": "mg", "from": "label"}]})
    assert goal(send, low="400 mg")["amount"]["says"] == "400 mg of Zorbium a day or more"
    assert goal(send, low="300")["amount"]["says"] == "300 mg of Zorbium a day or more"


@pytest.mark.parametrize("name", ["mood", "Energy level", "waist", "resting heart rate", "body weight"])
def test_what_does_not_add_up_takes_no_target(send, name):
    out = goal(send, name, low="7 points")
    assert (out["message"], out["fix"]) == (f"'{name}' does not add up over a day, so it takes no target.", "Nothing was saved.")
    assert of(send, name) is None


def test_a_name_a_food_keeps_a_number_of_is_no_thing_of_theirs(send):
    out = goal(send, "carbohydrates", low="200")
    assert out["amount"]["of"] == "carbs"


def test_a_unit_that_cannot_be_turned_is_refused_and_the_old_target_stands(send):
    goal(send, low="400 mg")
    assert goal(send, low="400 IU")["error"] == "wrong_unit" and stands(send) == {"Zorbium": "400 mg of Zorbium a day or more"}
    assert goal(send, "z" * 500, low="400 mg")["field"] == "amount_of"
    assert goal(send, status="hit")["message"].startswith("An amount is never hit")
    assert goal(send, low="-5 mg")["error"] == "out_of_range"


def test_nothing_of_another_person_is_a_target(send, make_user):
    out, other = goal(send, low="400 mg"), make_user().id
    with db.session_scope() as s:
        assert set(targets.every(s, s.get(User, other))) == set(targets.OF)
    assert set_goal(other, {"goal_id": out["id"], "high": "1 mg"}, "claude")["error"] == "not_found"
    assert set_goal(other, {"amount_of": "Zorbium", "low": 5}, "claude")["error"] == "invalid_field"
    assert stands(send) == {"Zorbium": "400 mg of Zorbium a day or more"}


def test_a_row_named_by_its_id_is_changed_alone(send):
    out = goal(send, low="400 mg")
    assert send("set_goal", goal_id=out["id"], low="500 mg")["amount"]["value"] == 500
    assert send("set_goal", goal_id=out["id"], amount_of="water", low="500 mg")["error"] == "cannot_change_kind"
    assert send("set_goal", goal_id=out["id"], amount_of="yorb", low="500 mg")["error"] == "cannot_change_kind"


# ---------------------------------------------------------------- how it stands

def take(send, name="Zorb pill", mg=None, *, ago=0, count=1, source="label", holds="Zorbium") -> dict:
    """Something taken. mg: of Zorbium in 1 of it, "unknown" where nobody can say, None for a thing that holds nothing."""
    held = {} if mg is None else {"holds": [{"name": holds, **({"amount": mg, "unit": "mg", "from": source} if mg != "unknown" else {"amount": None, "unit": "mg"})}]}
    out = send("write_log", kind="taken", details={"name": name, "count": count, **held}, date=(DAY - timedelta(days=ago)).isoformat(), allow_repeat=True)
    assert "error" not in out, out
    return out


def eat(send, mg=None, *, ago=0) -> None:
    held = {"holds": [{"name": "Zorbium", "amount": mg, "unit": "mg", "from": "label"}]} if mg is not None else {}
    out = send("write_log", kind="food", details={"entries": [{"description": "stew", "kcal": 300, **held}]}, date=(DAY - timedelta(days=ago)).isoformat(), allow_repeat=True)
    assert "error" not in out, out


def from_pills(send, name="Zorbium", unit="mg") -> None:
    out = send("write_log", kind="thing", details={"name": name, "unit": unit, "follow": "taken"})
    assert "error" not in out, out


def today(send, says: str) -> str:
    """The sentence of today's log that starts with a target."""
    return next((line for line in json.dumps(send("read_log"), ensure_ascii=False).replace("\\n", '"').split('"') if says in line), "")


def figures(send) -> str:
    return json.dumps(send("get_figures", show="goals"), ensure_ascii=False)


def test_what_is_not_known_is_never_a_0(send):
    from_pills(send)
    goal(send, low="400 mg")
    says = "400 mg of Zorbium a day or more"
    assert f"{says}: nothing logged yet today." in today(send, says)
    take(send, "Quell", "unknown")
    assert f"{says}: not known today, as nothing logged today says how much." in today(send, says)
    take(send, mg=60, source="estimate"), take(send, "Zorb drop", 200)
    assert f"{says}: 260 mg so far (60 mg of it estimated, 1 of 3 not known), about 140 mg to go." in today(send, says)
    assert ": 0 mg so far" not in figures(send)
    take(send, "Zorb drop", 200)
    assert f"{says}: 460 mg so far (60 mg of it estimated, 1 of 4 not known), met." in today(send, says)


def test_a_limit_is_not_said_to_be_kept_while_something_is_not_known(send):
    from_pills(send)
    goal(send, high="100 mg")
    started(send, 9)
    take(send, mg=50, ago=3), take(send, mg=50, ago=2), take(send, "Quell", "unknown", ago=2), take(send, mg=150, ago=1)
    assert "target met on 1 of 2 days in the last 7 days" in figures(send)
    take(send, mg=50), take(send, "Quell", "unknown")
    assert "50 mg so far (1 of 2 not known), about 50 mg left." in today(send, "100 mg of Zorbium a day or less")
    take(send, mg=70)
    assert "120 mg so far (1 of 3 not known), 20 mg over." in today(send, "100 mg of Zorbium a day or less")


def test_a_week_adds_up_its_days(send):
    goal(send, "Sauna", low="3 a week")  # refused: nobody has logged one
    take(send, "Sauna", ago=2), take(send, "Sauna", ago=1, count=1)
    goal(send, "Sauna", low="3 a week")
    says = "3 × Sauna a week or more"
    assert f"{says}: 2 so far, 1 to go." in today(send, says)
    take(send, "Sauna")
    assert f"{says}: 3 so far, met." in today(send, says)


def test_a_week_with_nothing_logged_is_not_known(send):
    from_pills(send)
    goal(send, high="100 mg a week")
    started(send, 30)
    assert "nothing logged yet this week." in today(send, "100 mg of Zorbium a week or less")
    with db.new_session() as s:
        user = s.get(User, send.uid)
        name = things.id_of(of(send))
        held = targets.stretches(s, user, targets.every(s, user)[name], DAY - timedelta(days=DAY.weekday() + 14), DAY, DAY)
    assert [(one.known, one.held.value) for one in held] == [(False, None)] * 3


def test_a_week_that_food_counts_in_is_known_when_each_of_its_days_is(send):
    goal(send, high="100 mg a week")
    started(send, 30)
    monday = DAY.weekday() + 7
    for ago in range(monday, monday - 7, -1):
        eat(send, 10, ago=ago), eat(send, 1, ago=ago), eat(send, 1, ago=ago)

    def last_week():
        with db.new_session() as s:
            user = s.get(User, send.uid)
            one, _ = targets.stretches(s, user, targets.every(s, user)[things.id_of(of(send))], DAY - timedelta(days=monday), DAY, DAY)
            return one.known, one.held.value, one.over
    assert last_week() == (True, 84, True)
    eat(send, ago=monday)  # a food that says nothing of it
    assert last_week() == (False, 84, True)


def test_what_counts_later_changes_no_day_before(send):
    goal(send, low="100 mg")  # food and pills
    started(send, 9)
    for ago in (3, 2, 1):
        eat(send, 60, ago=ago), take(send, mg=50, ago=ago)
    eat(send, 60), take(send, mg=50)
    assert "110 mg so far, met." in today(send, "100 mg of Zorbium a day or more")
    was = figures(send)
    entry = of(send)
    assert "error" not in send("edit_entry", kind="thing", entry_id=entry.id, revision=entry.revision, details={"follow": "taken"})
    assert "50 mg so far, 50 mg to go." in today(send, "100 mg of Zorbium a day or more")
    with db.new_session() as s:
        held = amounts.of_days(s, s.get(User, send.uid), of(send), DAY - timedelta(days=3), DAY, DAY)
    assert [total.every.value for total in held.sums.values()] == [110, 110, 110, 50]
    assert ("target met on" in was) == ("target met on" in figures(send))


def test_the_words_and_the_list_give_the_same_figure(send):
    from_pills(send)
    goal(send, low="400 mg")
    for mg in (33.3, 33.3, 33.3):
        take(send, mg=mg)
    assert "99.9 mg so far, 300 mg to go." in today(send, "400 mg of Zorbium a day or more")
    assert "99.9 mg so far, 300 mg short of the target." in figures(send)
    assert "99.9 mg" in json.dumps(send("read_log")["days"], ensure_ascii=False)


def test_the_review_names_one_that_is_missed(send):
    from_pills(send)
    goal(send, low="400 mg")
    started(send, 20)
    for ago in range(1, 6):
        take(send, mg=100, ago=ago)
    assert "Zorbium in the last 7 days, 100 mg a day over 5 logged days, against 400 mg." in send("get_trends")["summary"]


# ---------------------------------------------------------------- what a new name is

@pytest.mark.parametrize("name, sent, says", [
    ("Sauna", "3 times a week", "3 × Sauna a week or more"),
    ("Cold plunge", "3x a week", "3 × Cold plunge a week or more"),
    ("Coffee", "2 coffees a day", "2 × Coffee a day or more"),
    ("Zorbium", "400 mg", "400 mg of Zorbium a day or more"),
    ("Whey", "2 scoops a day", "2 scoops of Whey a day or more"),
])
def test_a_count_of_times_starts_a_thing_counted_by_itself(send, name, sent, says):
    goal(send, name, low=sent)
    assert stands(send) == {name: says}


def test_one_that_is_counted_is_moved_by_what_is_logged(send):
    assert "Each one they log is kind taken, name Sauna, count." in json.dumps(goal(send, "Sauna", low="3 times a week"))
    take(send, "Sauna")
    assert "3 × Sauna a week or more: 1 so far, 2 to go." in today(send, "Sauna a week")


@pytest.mark.parametrize("name, sent", [("run", "20 km a week"), ("walk", "30 minutes a day"), ("bench press", "2 times a week")])
def test_training_is_no_thing_to_have_a_target_on(send, name, sent):
    out = goal(send, name, low=sent)
    assert out["message"] == f"amount_of '{name}' is not an amount Spotter keeps." and out["fix"].startswith("Use one of: food, protein")
    assert stands(send) == {} and of(send, name) is None


# ---------------------------------------------------------------- what an assistant is told, and what the person takes with them

def test_the_page_says_how_and_the_way_it_says_is_taken(send):
    page = send("guide", topic="set_goal")
    assert ('A vitamin, a mineral, fibre, alcohol or anything else they count: amount_of its name, with low for at least or high for at most, '
            'as "400 mg", "14 units a week" or "3 times a week".') in json.dumps(page, ensure_ascii=False).replace('\\"', '"')
    goal(send, "Zorbium", low="400 mg"), goal(send, "Yorb", high="14 units a week")
    assert stands(send) == {"Zorbium": "400 mg of Zorbium a day or more", "Yorb": "14 units of Yorb a week or less"}


def test_the_export_names_the_thing_a_target_is_of_and_dates_what_counted(send):
    from tests.test_export import table
    goal(send, "Zorbium", low="400 mg")
    entry = of(send)
    send("edit_entry", kind="thing", entry_id=entry.id, revision=entry.revision, details={"follow": "taken"})
    files = export_data(send.uid)["files"]
    [row] = table(files["goals.csv"])
    assert (row["thing"], row["kind"], row["target_value"], row["direction"]) == ("Zorbium", "amount", "400", "up")
    assert [(change["field"], change["old"], change["new"]) for change in table(files["plan_changes.csv"])] == [("counts", "all", "taken")]
