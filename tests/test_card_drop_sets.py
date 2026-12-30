"""A drop set and a rest-pause on the logging card: one block of its parts, counted once (docs/card.md). Synthetic data through the
MCP endpoint; no network."""
import pytest

from tests.test_cards import chat  # noqa: F401 - fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def done(kg, reps, on=False, lift=BENCH):
    return {"movement": lift, "weight_kg": kg, "reps": reps, **({"same_set": True} if on else {})}


def send(*parts):
    return {"kind": "lifts", "parts": list(parts)}


DROPS = [done(80, 8), done(80, 8), done(80, 8), done(60, 6, True), done(40, 8, True)]
