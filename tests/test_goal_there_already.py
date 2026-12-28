"""A goal the person is at or past already is saved as reached: the answer says so and since when, and offers one further on
(docs/contracts/first-chat.md, the note of 2026-12-28). Made-up records, every figure worked out by hand from the entries above it."""
import pytest

from app import formatting
from app.services import goals
from tests.test_figures_past import clock  # noqa: F401 - fixture
from tests.test_goal_kinds import one, problems
from tests.test_goals_as_said import BY, SAID, say, stored, weigh
from tests.test_pieces_areas import ago, diary  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BEST = [kind for kind, (_, _, _, past, *_) in SAID.items() if past is not None]


def day(n):
    return formatting.day(ago(n), DAY)


@pytest.mark.parametrize("dated", [{"target_date": BY}, {}], ids=["by a date", "no date"])
@pytest.mark.parametrize("kind", BEST)
def test_a_best_past_the_target_is_saved_as_reached_with_no_plan(person, diary, kind, dated):
    data, log, _, past, way, *_ = SAID[kind]
    log(diary, ago(3), past)
    diary.save()
    out = ok(say(person, kind=kind, **data, **dated))
    held = out["progress"]
    assert (held["status"], held["direction"]) == ("reached", way)
    assert held["should_be_today"] is held["vs_plan"] is held["projected_date"] is None
    assert "They are there already." in out["saved"] and day(3) in out["saved"]
    assert "further on" in out["offer"] and f"goal_id {out['id']}" in out["offer"]


def test_a_climb_done_already_is_saved_too(person, diary):
    diary.climb(ago(5), "V5", "V Scale")
    diary.save()
    out = ok(say(person, kind="climb", scale="V Scale", grade="V4"))
    assert out["progress"]["status"] == "reached" and out["saved"].endswith("V5.")
    assert "They are there already." in out["saved"] and "than the V5 of now" in out["offer"]


@pytest.mark.parametrize("way", [{}, {"direction": "down"}, {"direction": "up"}], ids=["unsaid", "down", "up"])
def test_a_weight_at_the_target_is_reached_whichever_way_it_goes(person, diary, way):
    diary.weigh(ago(40), 82)
    diary.weigh(ago(12), 75)
    diary.save()
    out = weigh(person, **way)
    assert out["progress"]["status"] == "reached"
    assert out["saved"].endswith(f"They are there already. 75 kg, and at it since {day(12 if way != {'direction': 'up'} else 40)}.")


def test_past_it_the_way_that_was_said_is_there_and_the_other_way_is_a_goal_ahead(person, diary):
    diary.weigh(ago(12), 72)
    diary.save()
    assert weigh(person, direction="down")["progress"]["status"] == "reached"
    ahead = weigh(person)
    assert ahead["progress"]["status"] == goals.NO_DATE and ahead["progress"]["direction"] == "up"
    # One ahead gets no goal further on. A new goal of weight gets the daily target that leads there: 1.6 g x 72 kg = 115 g.
    assert "further on" not in ahead["offer"] and "115 g of protein" in ahead["offer"]
    assert "It starts from 72 kg." in ahead["saved"]


def test_the_day_is_the_first_of_the_run_up_to_now(person, diary):
    for n, kg in ((60, 74), (50, 80), (30, 74.5), (9, 74)):
        diary.weigh(ago(n), kg)
    diary.save()
    assert f"since {day(30)}." in weigh(person, direction="down")["saved"]


def test_no_start_is_made_up_and_the_page_offers_nothing(person, diary):
    diary.weigh(ago(1), 74)
    diary.save()
    out = weigh(person, direction="down")
    kept = stored(out["id"])
    assert kept.start_value == 0 and "first entry" in kept.details
    assert one(person)["start_value"] == 74  # what is logged, and nothing else
    assert "offer" not in ok(say(person, by="web", kind="bodyweight", target_value=76, direction="down"))


def test_the_offer_is_made_once(person, diary):
    diary.weigh(ago(1), 74)
    diary.save()
    out = weigh(person, direction="down")
    hit = ok(say(person, goal_id=out["id"], revision=out["goal"]["revision"], status="hit"))
    assert "offer" not in hit


def test_a_start_said_that_the_target_does_not_lie_beyond_is_still_refused(person):
    assert problems(say(person, kind="bodyweight", target_value=75, start_value=75)) == [("target_is_start", "target_value")]
    lift = say(person, kind="lift", exercise="Bench Press", target_value=90, start_value=100)
    assert problems(lift) == [("wrong_direction", "target_value")]
