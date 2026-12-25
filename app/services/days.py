"""What a person said of a day: whether its food is all there, and whether it was a rest day. The one door for every reader
that works a figure out by it: get_trends, get_figures and the pages. day_facts keeps the days and lists them.

said(s, user_id, first, last) -> {subject: {day: word}}
    food        all, part or nothing
    training    rest, missed or trained
    Only the days somebody spoke of, from first to last. A day that is not there is a day nobody spoke for: it is never
    read as rest, nor as a day with no food.
food_not_over(s, user_id, today) -> {day}
    Today, while its food is in no average (day_rules.not_over), by what the person said of it: an answer of a later day is
    today's, as that day's food is. None before every store has switched, where today counts as any other day."""
from datetime import date

from app import day_rules, import_store, metrics
from app.services.day_facts import said

FOOD, TRAINING = "food", "training"
REST, MISSED, TRAINED = "rest", "missed", "trained"


def food_not_over(s, user_id: int, today: date) -> set[date]:
    if not import_store.folded():
        return set()
    told = said(s, user_id, today, date.max).get(FOOD, {})
    return day_rules.not_over(today, {metrics.on_or_before(day, today): word for day, word in told.items()})
