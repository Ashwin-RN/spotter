"""A calorie target the person set, and "How much should I eat?" (contract card-says.md): it is the answer while it gets them to their goal
in time, and else the card names it beside the figure worked out. The made-up people of tests/test_to_eat.py. No network, no clock but the
test's: today is Thursday 17 December 2026."""
import pytest

from app import db, worked
from app.models import User
from app.services import targets
from tests.test_places import eating, words
from tests.test_pieces_areas import diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import person  # noqa: F401 - a fixture
from tests.test_to_eat import live, read


def with_target(diary, kcal, side=None, **person_):  # noqa: F811
    """(the card's part, the sentences of an assistant) of a person of live's with a calorie target. They eat 2,500 a day, which holds 80 kg."""
    uid = live(diary, **person_)
    with db.session_scope() as s:
        targets.put(s, s.get(User, uid), "food", kcal, "web", side)
    [part] = eating(uid)["parts"]
    return part, read(uid)[1]


def says(part):
    """What a person reads: the figure, what stands under it, and what to do."""
    return part["answer"]["words"], words(part["compared"]), words(part["next"])


EATS = ["You eat 2,500", "You burn 2,500", "1 workout a week is in it"]
KEEP = "Stay at this. Look again in 3 weeks"
LOSES = dict(by=70)  # 3 kg by 25 February, which needs 2,170 a day


def test_a_target_that_gets_there_in_time_is_the_answer(diary):  # noqa: F811
    part, said = with_target(diary, 2150, **LOSES)
    assert says(part) == ("2,150 kcal", ["Your target", *EATS], ["At your target: around 21 Feb 2027"]) and "note" not in part
    assert said[:3] == ["Eat by your own target, at most 2,150 kcal a day.", "About 2,170 kcal a day loses the 0.3 kg a week your goal needs.",
                        "At your target you get there around 21 Feb 2027."]
    assert "Your target is" not in " ".join(said) and "Ways to the goal" not in " ".join(said)


def test_in_time_is_as_near_as_the_scale_can_tell_and_then_no_day_is_said(diary, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worked, "swings", lambda *_: 50.0)
    part, said = with_target(diary, 2215, **LOSES)
    assert says(part) == ("2,215 kcal", ["Your target", *EATS], [KEEP]) and "you get there" not in " ".join(said)


@pytest.mark.parametrize("person_", [LOSES, dict(goal=None), dict(goal=83.0, by=100)], ids=["to lose", "no goal", "to gain"])
def test_who_takes_the_offer_has_a_target_that_is_the_answer(diary, monkeypatch, person_):  # noqa: F811
    monkeypatch.setattr(worked, "swings", lambda *_: 0.0)
    offer = says(with_target(diary, 3600, **{**LOSES, **person_})[0])[2][-1]
    assert offer.startswith("Set your target to ")
    with db.session_scope() as s:
        targets.put(s, s.get(User, diary.uid), "food", int("".join(filter(str.isdigit, offer))), "web")
    assert words(eating(diary.uid)["parts"][0]["compared"])[0] == "Your target"


def test_past_what_the_scale_can_tell_it_misses(diary, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worked, "swings", lambda *_: 50.0)
    assert says(with_target(diary, 2225, **LOSES)[0])[1][0] == "Your target is at most 2,225 kcal"


@pytest.mark.parametrize("kcal", [2700, 1100, 1500], ids=["not in time", "under the lowest", "over 1% a week"])
def test_a_target_that_misses_is_named_beside_the_figure_with_the_first_ways_and_an_offer(diary, kcal):  # noqa: F811
    part, said = with_target(diary, kcal, run=40, **LOSES)
    answer, compared, next_ = says(part)
    assert (answer, compared[:3]) == ("2,150 kcal", [f"Your target is at most {kcal:,} kcal", *EATS[:2]])
    assert [one.get("way") for one in part["next"]] == ["food", "movement", None] and next_[-1] == "Set your target to 2,150 kcal?"
    text = " ".join(said)
    assert f"Your target is at most {kcal:,} kcal a day." in said and "Eat by your own target" not in text
    assert "2,300 kcal a day and Outdoor Run 100 minutes more a week" in text  # an assistant has every way


def test_with_no_target_nothing_is_changed(diary):  # noqa: F811
    uid = live(diary, run=40, **LOSES)
    [part] = eating(uid)["parts"]
    assert [one["way"] for one in part["next"]] == ["food", "movement", "both"] and "target" not in " ".join(read(uid)[1])


# ================================================================ what the first rule left open

@pytest.mark.parametrize("kcal, side", [(2300, "at most"), (1800, "at most")])
def test_with_no_goal_of_body_weight_the_target_is_the_answer_and_no_day_is_said(diary, kcal, side):  # noqa: F811
    part, said = with_target(diary, kcal, goal=None)
    assert says(part) == (f"{kcal:,} kcal", ["Your target", *EATS], [KEEP])
    assert said[0] == f"Eat by your own target, {side} {kcal:,} kcal a day." and "get there" not in " ".join(said)


@pytest.mark.parametrize("kcal", [1100, 1500, 3500])
def test_with_no_goal_the_2_limits_hold_all_the_same(diary, kcal):  # noqa: F811
    part, _ = with_target(diary, kcal, goal=None)
    assert says(part) == ("2,500 kcal", [f"Your target is at most {kcal:,} kcal", *EATS], ["This holds your weight. Set a goal to change it",
                                                                                                              "Set your target to 2,500 kcal?"])


def test_a_gain_with_no_date_offers_no_target_that_only_holds_the_weight(diary):  # noqa: F811
    assert says(with_target(diary, 2400, goal=83.0)[0]) == (
        "2,500 kcal", ["Your target is at least 2,400 kcal", *EATS], ["This holds your weight. To gain, pick a later date"])


@pytest.mark.parametrize("by, too_fast", [(None, False), (14, True)], ids=["no date", "a date too soon"])
def test_a_goal_with_no_date_that_can_be_met_has_no_time_to_miss(diary, by, too_fast):  # noqa: F811
    part, said = with_target(diary, 2300, by=by)
    assert says(part) == ("2,300 kcal", ["Your target", *EATS], ["At your target: around 11 Apr 2027"])
    assert ("Your goal's date needs over 1% of your weight a week, which is too fast." in said) is too_fast


def test_a_target_that_moves_them_away_from_a_goal_with_no_date_misses(diary):  # noqa: F811
    answer, compared, next_ = says(with_target(diary, 2600)[0])
    assert (compared[0], next_[-1]) == ("Your target is at most 2,600 kcal", f"Set your target to {answer}?")


def test_no_target_under_1500_is_offered(diary):  # noqa: F811
    part, _ = with_target(diary, 1600, kg=55.0, food=1400, goal=52.0, by=70, walk=60)
    assert part["answer"]["value"] < worked.DOCTORS and words(part["compared"])[0] == "Your target is at most 1,600 kcal"
    assert "Set your target" not in " ".join(words(part["next"]))


def test_a_target_from_1200_to_1500_that_gets_there_has_the_doctor_s_sentence(diary):  # noqa: F811
    part, said = with_target(diary, 1450, kg=55.0, food=1800, goal=52.0, by=70)
    assert part["answer"]["words"] == "1,450 kcal" and words(part["compared"])[0] == "Your target" and part["note"] == worked.DOCTOR.removesuffix(".")
    assert worked.DOCTOR in said


# ================================================================ a goal to gain, and a side that points away

def test_a_target_that_gains_in_time_is_the_answer(diary):  # noqa: F811
    part, said = with_target(diary, 2800, goal=83.0, by=100)
    assert says(part) == ("2,800 kcal", ["Your target", *EATS], ["At your target: around 4 Mar 2027"])
    assert said[0] == "Eat by your own target, at least 2,800 kcal a day."


@pytest.mark.parametrize("kcal", [2600, 3500], ids=["not in time", "over 1% a week"])
def test_a_target_that_gains_too_little_or_too_fast_misses(diary, kcal):  # noqa: F811
    answer, compared, next_ = says(with_target(diary, kcal, goal=83.0, by=100)[0])
    assert (compared[0], next_[-1]) == (f"Your target is at least {kcal:,} kcal", f"Set your target to {answer}?")


def test_a_gain_with_no_date_goes_by_a_target_that_gains(diary):  # noqa: F811
    assert says(with_target(diary, 2700, goal=83.0)[0]) == ("2,700 kcal", ["Your target", *EATS], ["At your target: around 11 Apr 2027"])


@pytest.mark.parametrize("kcal, side, goal, said_", [(2150, "or more", 77.0, "at least 2,150"), (2800, "or less", 83.0, "at most 2,800")])
def test_a_side_that_points_away_from_the_goal_is_judged_by_its_number_and_said(diary, kcal, side, goal, said_):  # noqa: F811
    part, said = with_target(diary, kcal, side, goal=goal, by=100 if goal > 80 else 70)
    assert says(part)[:2] == (f"{kcal:,} kcal", ["Your target", *EATS]) and said[0] == f"Eat by your own target, {said_} kcal a day."


# ================================================================ too little logged

def test_a_new_person_eats_by_their_target_and_is_told_what_to_log(diary):  # noqa: F811
    part, said = with_target(diary, 1900, by=70, days=range(1, 3))
    assert says(part) == ("1,900 kcal", ["Your target"], ["Needs food logged on 12 more of the last 21 days"])
    assert said[0] == "Eat by your own target, at most 1,900 kcal a day." and said[1].startswith("Needs food logged on 12 more")


def test_a_new_person_s_target_under_the_lowest_is_no_answer(diary):  # noqa: F811
    part, _ = with_target(diary, 1100, by=70, days=range(1, 3))
    assert says(part)[:2] == ("Not known yet", ["Your target is at most 1,100 kcal"])


def test_with_too_little_of_the_last_7_days_the_target_answers_and_not_what_the_goal_needs(diary):  # noqa: F811
    part, _ = with_target(diary, 2150, by=70, days=range(4, 28))
    assert says(part) == ("2,150 kcal", ["Your target", *EATS[1:]], ["At your target: around 21 Feb 2027"]) and "note" not in part


def test_who_logs_under_the_lowest_is_still_asked_whether_that_is_all(diary):  # noqa: F811
    part, said = with_target(diary, 1200, kg=55.0, food=1100, change=-0.55, goal=52.0)
    assert says(part)[0] == "1,200 kcal" and words(part["next"]) == ["Is all of your food logged?"]
    assert said[0] == "Eat by your own target, at most 1,200 kcal a day." and "Is all of your food logged?" in " ".join(said)
