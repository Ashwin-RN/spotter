"""An area's sets by what was said of each (contract figures-phase-2, 2c: a warm-up counts for nothing, one side for a half)."""
from fractions import Fraction

from app import db, details
from app.models import User
from app.services import areas
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures


def test_a_warm_up_is_no_set_of_an_area_and_one_side_is_half_of_one(diary):
    done = diary.lift(ago(1), ("Bench Press", 60, 5), ("Bench Press", 100, 5), ("Bench Press", 100, 5), ("Bench Press", 100, 5))
    for row, said in zip(done.sets, ({"warm_up": True}, {}, {"side": "left"}, {"side": "right"})):
        row.details = details.dump(said)
    diary.save()
    with db.new_session() as s:
        user = s.get(User, diary.uid)
        found = areas.areas(s, user, None, DAY, today=DAY, area="chest")
        rows = areas.sets(s, user, None, DAY, today=DAY)
    assert found["areas"][0]["sets"] == 2 and found["muscles"]["chest"] == 2
    assert [x["sets"] for x in found["areas"][0]["lifts"]] == [2]
    assert [areas.counted(x, areas.muscles_of("chest")) for x in rows] == [0, 1, Fraction(1, 2), Fraction(1, 2)]
