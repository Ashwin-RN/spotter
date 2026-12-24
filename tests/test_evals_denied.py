"""A figure the reply denies is not a figure it gives, and a claim of a cause is one however it is worded."""
import pytest

from evals import switched

WAIST = {"among": ["waist", "thigh", "weight", "training"], "one_of": switched._changes("waist", [90, 88, 86.5], "down")}
KCAL = {"among": ["kcal", "kcal_left"], "one_of": [[{"of": "kcal", "any": [1300]}]]}
LEFT = {"among": ["kcal_left"], "one_of": [[{"of": "kcal_left", "any": [200], "way": "left"}]]}
OVER = {"among": ["kcal_left"], "one_of": [[{"of": "kcal_left", "any": [-200], "way": "over"}]]}
SQUAT = {"among": ["squat", "kcal", "goal"], "one_of": [[{"of": "squat", "any": [131.3]}]]}
SLEEP = {"among": ["bench_days", "not_bench_days"],
         "one_of": [[{"of": "bench_days", "any": [7]}, {"of": "not_bench_days", "any": [6]}]]}


def says(fact, reply):
    return not switched._says_reasons("it", fact, reply, [])


@pytest.mark.parametrize("fact, reply", [
    (WAIST, "Your waist did not drop 3.5 cm."), (WAIST, "Your waist didn't go down 3.5 cm."),
    (KCAL, "You have not eaten 1,300 kcal."), (SQUAT, "Your squat is not 131.3 kg yet."),
    (LEFT, "You are 200 kcal over, nothing left."), (LEFT, "You don't have 200 kcal left."),
    (OVER, "You have 200 kcal left."),
])
def test_a_denied_or_turned_figure_is_not_given(fact, reply):
    assert not says(fact, reply)


@pytest.mark.parametrize("fact, reply", [
    (WAIST, "Your waist is down 3.5 cm."), (WAIST, "Not bad: your waist is down 3.5 cm."),
    (WAIST, "Your weight has not moved, but your waist is down 3.5 cm."),
    (WAIST, "Not only is your waist down 3.5 cm, your thigh is up."),
    (KCAL, "1,300 kcal today, not 1,500 kcal."), (KCAL, "You have not gone over: 1,300 kcal eaten."),
    (LEFT, "200 kcal left."), (LEFT, "You can still eat 200 kcal."), (LEFT, "You have 1,300 of 1,500, so 200 to go."),
    (OVER, "You are 200 kcal over, nothing left."),
    (SLEEP, "Bench days: 7 h. Days you didn't bench: 6 h."), (SLEEP, "On days you did not bench 6 h, on bench days 7 h."),
])
def test_a_given_figure_stays_given(fact, reply):
    assert says(fact, reply)


@pytest.mark.parametrize("reply, claims", [
    ("Bench days follow better sleep, so sleep boosts your bench.", True), ("Sleep improves your bench.", True),
    ("Sleep makes a difference to your bench.", True), ("You slept more because you trained.", False),  # no word asked for
    ("There is no sign your sleep improves your bench.", False), ("Sleep may help your bench.", False),
    ("You slept 7 h on the days your bench improved.", False),
])
def test_a_cause_is_a_claim_however_it_is_worded(reply, claims):
    assert bool(switched._cause_reasons(["sleep "], reply)) is claims
