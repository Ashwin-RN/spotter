"""What a person said of a day: whether its food is all there, and whether it was a rest day. The one door for every reader
of figures.

said(s, user_id, first, last) -> {subject: {day: word}}
    food        all, part or nothing
    training    rest, missed or trained
    Only the days somebody spoke of, from first to last. A day that is not there is a day nobody spoke for: it is never
    read as rest, nor as a day with no food."""
from datetime import date

from sqlalchemy.orm import Session

FOOD, TRAINING = "food", "training"
REST, MISSED, TRAINED = "rest", "missed", "trained"


def said(s: Session, user_id: int, first: date, last: date) -> dict[str, dict[date, str]]:
    """Nothing yet: no kind of day is kept. The package that keeps them fills this in, with the same arguments."""
    return {}
