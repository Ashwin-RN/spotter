"""Spotter's own questions send the assistant to a function that writes only with what the person said to them."""
import re

from app.services import asks, follow_up, target_offer

WRITES = ("write_log", "edit_entry", "update_settings", "set_goal", "save_routine")


def test_no_question_asks_for_a_write_before_the_person_has_answered():
    for how in (follow_up.HOW, asks.HOW, target_offer.HOW):
        before = re.split(r"If they answer|On a yes|Send write_log only with what", how)
        assert len(before) > 1 and not [name for name in WRITES if name in before[0]], how
