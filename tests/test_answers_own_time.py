"""An answer whose own rule says how far back it looks (pieces.Answer.own): no time that is asked for changes it, and its page
offers none. Every other answer goes by the time asked for. On the long made-up record of tools/ui_capture.py."""
import re

import pytest

from app import pieces
from app.services import page_reads
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures
from tools import ui_capture

# A link for each answer that has an own time, and for some that go by the time asked for.
OWN = ("sleep~usual-range", "food~rate:-0.25", "food~weekend-and-week", "activity:run~race:10", "food~each:event-{trip}",
       "lift:bench-press~off", "lift:bench-press~quiet", "weight~beside:event-{cut}.event-{cut_before}",
       "sleep~around:event-{flu}", "workouts~days-since", "workouts~due", "muscles~days-since", "workouts~weeks-kept",
       "lift:bench-press~inside", "lift:barbell-row~left-right", "lift:bench-press~next:5", "food~maintenance", "food~to-eat")
ASKED = ("lift:bench-press~rest", "sets~near-failure", "workouts~length", "workouts~start", "workouts~load",
         "activity:run~gear", "climbs~grade", "lift:bench-press~first-last", "protein~per-kilo", "activity:run~per-beat")


def test_an_answer_says_the_same_for_every_time_only_where_its_rule_fixes_it(site):  # noqa: F811
    client, uid = site[0], next(x for x in site if isinstance(x, int))
    ids = ui_capture.switched_record(uid)
    rows = {}
    for link in (*OWN, *ASKED):
        said = set()
        for over in pieces.PERIODS:
            ask, missed = page_reads.asked(uid, [link.format(**ids)], over)
            assert not missed and ask.wants, link
            [result] = page_reads.answer(uid, ask)["results"]
            said.add(" ".join(result["says"]))
        rows[link] = pieces.answer(ask.wants[0].name, ask.wants[0].by)
        assert rows[link].own == (link in OWN) == (len(said) == 1), (link, said)
        page = client.get(f"/view?show={link.format(**ids)}")
        assert page.status_code == 200 and ('aria-label="How far back"' in page.text) == (link in ASKED), link
    assert {row.name for row in pieces.ANSWERS if row.own} == {rows[link].name for link in OWN}


@pytest.mark.parametrize("sent, name", [
    ({"about": "ill", "word": "flu"}, "flu"), ({"about": "ill"}, "the illness"), ({"about": "away"}, "the trip"),
    ({"about": "race"}, "the race"), ({"about": "block"}, "the training block"), ({"about": "routine"}, "the change of routine")])
def test_what_happened_goes_by_the_persons_word_or_by_what_it_is(person, sent, name):  # noqa: F811
    from app import users
    from app.db import session_scope
    from app.models import User
    from app.services import happened, spells
    assert "error" not in happened.log(person, "event", sent, "web")
    with session_scope() as s:
        [spell] = spells.compared(s, s.get(User, person), today=users.today_for(s.get(User, person)))
    assert spell.called == name and not re.search(r"\bill\b", spell.called)
