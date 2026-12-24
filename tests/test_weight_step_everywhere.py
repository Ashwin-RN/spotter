"""An assistant is given a body weight at a weigh-in's step, 0.01 kg, in every answer that holds one: 150.3 lb is kept as
68.17493321100001 kg, and an assistant quotes a number as it is given. Every store switched; synthetic data; in-process
clients only."""

import json
import re

from sqlalchemy import select

from app import answer_shape, db, weight_store
from tests.test_nulls_and_repeats import ask  # noqa: F401 - a fixture
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def kgs(answer) -> set[float]:
    """Every number of a field named for a kg in the answer, wherever it stands."""
    return {float(v) for v in re.findall(r'"(?:\w+_)?kg": (-?[\d.]+)', json.dumps(answer))}


def test_every_answer_that_holds_a_weigh_in_gives_it_at_two_decimals(ask):
    logged = ok(ask("log", kind="bodyweight", details={"weight": 150.3, "weight_unit": "lb"}))
    day = ok(ask("get_log"))
    entry = day["days"][0]["weigh_in"]
    stale = ask("delete_entry", kind="bodyweight", entry_id=entry["id"], revision=entry["revision"] + 1)
    assert stale["error"] == "stale_revision"
    for answer in (logged, day, stale):
        assert kgs(answer) == {68.17}
    edited = ok(ask("edit_entry", kind="bodyweight", entry_id=entry["id"], revision=entry["revision"], lb=151.7))
    assert kgs(edited) == {68.17, 68.81}  # as it was, and as it is
    ok(ask("log", kind="bodyweight", details={"weight": 150.3, "weight_unit": "lb"}))
    assert kgs(ok(ask("get_log"))) == {68.81, 68.17, 68.49}  # the day's mean too
    Weight = weight_store.model()
    with db.new_session() as s:  # what is kept is the exact number still
        assert max(s.scalars(select(Weight.kg).where(Weight.user_id == ask.uid))) == 151.7 * 0.45359237


def test_only_a_body_weight_is_touched():
    answer = {"kg": 68.17493321100001, "rows": [{"mean_kg": None, "value": 1.23456, "note": "kg 1.23456"}, 7], "ok": True}
    assert answer_shape.weighed(answer) == {"kg": 68.17, "rows": [{"mean_kg": None, "value": 1.23456,
                                                                  "note": "kg 1.23456"}, 7], "ok": True}


def test_an_answer_with_no_weight_to_round_is_handed_back_itself():
    from app.answer_shape import weighed
    plain = {"saved": True, "entries": [{"kg": 80.5, "kcal": 210.123}], "kg": None}
    assert weighed(plain) is plain
    odd = {"entries": [{"kg": 68.17493321100001}, {"kg": 80.0}], "note": "x"}
    assert weighed(odd) == {"entries": [{"kg": 68.17}, {"kg": 80.0}], "note": "x"} and odd["entries"][0]["kg"] != 68.17
