"""A range to stay in is for somebody who has been in it: until then they are on the way to it (the owner's own sentence, "put on 3
or 4 kilos", 28 December 2026). Made-up records."""
import pytest

from app import services
from app.services import page_reads, review
from tests.test_figures_past import clock  # noqa: F401 - fixture
from tests.test_goal_aims import aim, limit
from tests.test_pieces_areas import ago, diary  # noqa: F401 - fixtures
from tests.test_pieces_reads import ask
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

RANGE = {"kind": "bodyweight", "aim": "between", "low": "77.2", "high": "78.2", "text": "put on 3 or 4 kilos"}  # as Gemini sent it


def weighed(diary, kg):
    diary.weigh(DAY, kg)
    diary.save()


def test_on_the_way_until_the_first_day_inside_and_a_range_to_keep_from_then_on(person, diary, clock):
    clock(ago(14))
    diary.weigh(ago(14), 74.2)
    diary.save()
    out = ok(aim(person, **RANGE))
    assert out["saved"] == ("Saved as an aim, with no date: Body weight between 77.2 kg and 78.2 kg. Once they are there, it is to "
                            "stay so.")
    assert out["limit"]["line"] == "Body weight between 77.2 kg and 78.2 kg: now 74.2 kg, 3 kg to go to 77.2 kg."
    for back, kg, line in (
            (7, 75.6, "between 77.2 kg and 78.2 kg: now 75.6 kg, 1.6 kg to go to 77.2 kg."),
            (3, 77.5, "must stay between 77.2 kg and 78.2 kg: now 77.5 kg, 0.3 kg above 77.2 kg."),
            (0, 76.9, "must stay between 77.2 kg and 78.2 kg: now 76.9 kg, 0.3 kg under 77.2 kg. Under since Thu 17 Dec.")):
        clock(ago(back))
        diary.weigh(ago(back), kg)
        diary.save()
        held = limit(person)
        assert held["line"] == f"Body weight {line}"
        assert (held["kept"], held["since"], review.is_missed(held)) == {
            7: (None, None, False), 3: (True, None, False), 0: (False, DAY.isoformat(), True)}[back]


def test_from_above_with_a_date_and_in_what_a_chat_reads(person, diary):
    weighed(diary, 80)
    ok(aim(person, **RANGE, target_date="2027-03-31"))
    line = "Body weight between 77.2 kg and 78.2 kg: now 80 kg, 1.8 kg to go to 78.2 kg. The date is Wed 31 Mar 2027."
    assert limit(person)["line"] == line
    read = str(page_reads.answer(person, ask(person, "goals")))
    assert "1.8 kg to go to 78.2 kg" in read and "since" not in limit(person)["line"] and "must stay" not in read, read


def test_with_nothing_logged_the_same_comes_out_once_something_is(person, diary):
    assert ok(aim(person, **RANGE))["limit"]["line"] == "Body weight must stay between 77.2 kg and 78.2 kg. Nothing logged yet."
    weighed(diary, 74.2)
    assert limit(person)["line"] == "Body weight between 77.2 kg and 78.2 kg: now 74.2 kg, 3 kg to go to 77.2 kg."


@pytest.mark.parametrize("sent, line", [
    ({"kind": "measurement", "measurement_kind": "waist", "low": 80, "high": 82},
     "Waist between 80 cm and 82 cm: now 85 cm, 3 cm to go to 82 cm."),
    ({"kind": "lift", "exercise": "Bench Press", "low": 100, "high": 110},
     "Bench Press between 100 kg and 110 kg: now 80 kg, 20 kg to go to 100 kg."),
    ({"kind": "climb", "scale": "V", "low": "V6", "high": "V7"}, "Hardest climb between V6 and V7: now V4, on the way to V6."),
    ({"kind": "bodyweight", "low": 80, "high": 80}, "Body weight at 80 kg: now 74.2 kg, 5.8 kg to go to 80 kg.")])
def test_it_is_one_rule_for_every_kind(person, diary, sent, line):
    diary.measure(ago(1), "waist", 85)
    diary.lift(ago(1), ("Bench Press", 80, 1))
    diary.climb(ago(1), "V4")
    weighed(diary, 74.2)
    assert ok(aim(person, aim="between", **sent))["limit"]["line"] == line


def test_one_limit_is_kept_as_it_was(person, diary):
    diary.measure(DAY, "waist", 85)
    diary.save()
    held = ok(aim(person, kind="measurement", measurement_kind="waist", aim="hold", high=84))["limit"]
    assert held["line"] == "Waist must not go over 84 cm: now 85 cm, 1 cm over. Over since Thu 17 Dec, the day it was set."


def test_the_call_gemini_sent(site):
    client, token, uid, _ = site
    assert "error" not in services.log_bodyweight(uid, {"kg": 74.2}, "claude")
    out = call(client, token, "set_goal", kind="bodyweight", details={k: v for k, v in RANGE.items() if k != "kind"})
    assert "must stay" not in str(out) and "nder since" not in str(out), out
    assert out["limit"]["line"].endswith("now 74.2 kg, 3 kg to go to 77.2 kg.") and out["goal"]["text"] == "put on 3 or 4 kilos"
