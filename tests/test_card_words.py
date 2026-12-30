"""The words on both cards: true whatever comes after them, short, whole sentences, and never of more time than the record holds.
Synthetic data through the MCP endpoint; no network; the clock is frozen."""
import json
from datetime import date

import pytest

from app import db, formatting
from app.fitness_store import PlanGoal
from app.services import cards, entries, question_card, subjects
from tests.test_cards import ago, chat, food, run, weigh  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def on(n: int) -> str:
    day = date.fromisoformat(ago(n))
    return formatting.days(day, day, date.fromisoformat(ago(0)))


def edit(chat, entry, revision=1, kind="food", **details):
    return chat.line("edit_entry", kind=kind, entry_id=entry, revision=revision, details=details)


# ================================================================ a refusal

# ================================================================ a change

# ================================================================ sentences

def test_no_card_has_a_semicolon_in_its_words():
    held = {"tiles": [{"note": "2 × 5 at 70 kg; 70 kg × 5, then 60 × 6.", "sets": {"parts": [["5; then", 70]]}}], "view": "/view?a=1;b=2"}
    assert cards.stops(held) == {
        "tiles": [{"note": "2 × 5 at 70 kg. 70 kg × 5, then 60 × 6.", "sets": {"parts": [["5. Then", 70]]}}], "view": "/view?a=1;b=2"}


# ================================================================ a young record

def test_since_names_the_day_the_earlier_best_was_done(chat):
    for n, kg in ((95, 70), (90, 80), (86, 75), (30, 85), (2, 90)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    said = call(chat.client, chat.token, "get_figures", show=["bench press"], over="12w")["results"][0]["says"][0]
    assert said == f"{BENCH}: up 5 kg since {on(30)}. {BENCH}: its best is up 10 kg since {on(90)}. {BENCH}: estimated max from 80 kg to 90 kg, 2 sessions in these 12 weeks."


# ================================================================ one weight a day

# ================================================================ a food nobody knows the protein of
