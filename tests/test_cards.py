"""The logging card's figures (app/services/cards.py): what each kind of log gives it, that each is the figure of the answer's own
words, what counts as just logged, and the records that are odd. Synthetic data through the MCP endpoint; no network; the clock is
frozen and moved a minute a call."""
import json
import re
from datetime import timedelta

import pytest

from app import db, services
from app.services import cards, memory
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, choose, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


class Chat:
    """A person who logs, and the card of each answer."""

    def __init__(self, site):
        self.client, self.token, self.uid, self.clock = site

    def send(self, function="log", **sent):
        self.clock[0] += timedelta(minutes=1)
        at = db.utcnow()
        self.said = call(self.client, self.token, function, **sent)
        self.card = cards.of(self.uid, function, self.said, at)
        return self.card

    def tile(self, function="log", **sent):
        card = self.send(function, **sent)
        assert len(card["tiles"]) == 1 and not card["lines"], card
        return card["tiles"][0]

    def line(self, function="log", **sent):
        card = self.send(function, **sent)
        assert len(card["lines"]) == 1 and not card["tiles"], card
        return card["lines"][0]

    def lifts(self, name, kg=None, reps=5, sets=3, n=0, **more):
        part = {"movement": name, "reps": reps, **({} if kg is None else {"weight_kg": kg}), **more}
        return {"kind": "lifts", "date": ago(n), "parts": [part] * sets}

    def settings(self, **values):
        ok(services.update_settings(self.uid, values, "web"))


@pytest.fixture
def chat(site):
    return Chat(site)


def ago(n):
    return (DAY - timedelta(days=n)).isoformat()


def food(*rows, n=0, meal="dinner"):
    return {"kind": "food", "date": ago(n), "details": {"entries": [{"meal": meal, "description": what, "kcal": kcal, **more}
                                                                    for what, kcal, more in rows]}}


def run(km, minutes, n=0, name="Outdoor Run"):
    return {"kind": "cardio", "date": ago(n), "parts": [{"movement": name, "minutes": minutes, **({"distance_km": km} if km else {})}]}


def weigh(kg, n=0, unit="kg"):
    return {"kind": "bodyweight", "date": ago(n), "details": {unit: kg}}


def texts(value):
    held = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [value] if isinstance(value, str) else [text for one in held for text in texts(one)]


# ================================================================ food: the dials

# ================================================================ lifts

# ================================================================ cardio and body weight

# ================================================================ the figure of the card is the figure of the words

# ================================================================ what is just logged, and what has no graph

# ================================================================ safe, private and never in the way

def test_a_card_that_cannot_be_worked_out_costs_nothing_but_the_card(chat, monkeypatch, logs):
    def broken(*args, **more):
        raise RuntimeError("Salmon 312")
    chat.send(**food(("Salmon", 312, {})))
    monkeypatch.setattr(cards.food, "day_numbers", broken)
    assert cards.of(chat.uid, "log", chat.said, chat.clock[0]) is None
    assert "A card could not be worked out" in logs.text and "Salmon" not in logs.text


# ================================================================ one message, one card

def rest(n):
    return {"kind": "day", "date": ago(n), "details": {"about": "training", "state": "rest day"}}


def tape(kind, value):
    return {"kind": "measurement", "details": {"kind": kind, "value": value}}


def shape(card):
    return [tile["name"] for tile in card["tiles"]], [(line["mark"], line["name"], line.get("words", "")) for line in card["lines"]]
