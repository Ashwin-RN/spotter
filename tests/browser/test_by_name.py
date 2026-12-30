"""The card for a question's answer sends back the names it was given letter for letter, so a pass on one of them comes back whole
(app/services/by_name.py). In a real browser, inside a frame as a chat app has it. Synthetic data only."""
from app import cards
from app.services import by_name
from tests.browser.test_answer_page import FOOD, WEIGHT, card, draw  # noqa: F401 - the fixture

SHOW = [f"weight{by_name.PASS}weight~{'0f' * 32}"]
