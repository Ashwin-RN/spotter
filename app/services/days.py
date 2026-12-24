"""What a person said of a day: whether its food is all there, and whether it was a rest day. The one door for every reader
that works a figure out by it: get_trends, get_figures and the pages. day_facts keeps the days and lists them.

said(s, user_id, first, last) -> {subject: {day: word}}
    food        all, part or nothing
    training    rest, missed or trained
    Only the days somebody spoke of, from first to last. A day that is not there is a day nobody spoke for: it is never
    read as rest, nor as a day with no food."""
from app.services.day_facts import said  # noqa: F401

FOOD, TRAINING = "food", "training"
REST, MISSED, TRAINED = "rest", "missed", "trained"
