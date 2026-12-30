"""What was lifted and how it has gone, on both cards: the answer large, then the sets, then the graph, with the least words
(docs/card.md). Synthetic data through the MCP endpoint; no network; the clock is frozen."""
from datetime import date

import pytest

from app import formatting
from app.services import question_card
from tests.test_card_drop_sets import done, send
from tests.test_card_words import edit, on
from tests.test_cards import ago, chat, food, run, weigh  # noqa: F401 - fixtures
from tests.test_question_card import ask, line
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def sets(tile):
    return tile["figure"], tile["sets"]["under"]


# ================================================================ a lift logged

# ================================================================ how it has gone
