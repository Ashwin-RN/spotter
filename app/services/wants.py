"""What a person wants of Spotter, kept and read (contract first-time-set-up.md; the questions are app/wants.py's).

of(s, user_id) -> Wants    their answers, in one read. Three states a question: not asked (no row), skipped (a row with no
                           answer) and answered. A skip is never asked again. An answer that is no longer in the table
                           reads as skipped, and a row of a question that is gone is not read.
keep(s, user_id, values)   keep answers, None for a skip, in the caller's transaction and under the account's lock. The
                           day of an answer is that of its last change: the same one again moves nothing.
wishes(wants)              what an assistant is told of them beside an answer, a sentence an answer, or None.
answered(wants)            {name: the words of the answer}, for those they answered."""
from collections.abc import Mapping
from typing import NamedTuple

from sqlalchemy import select

from app import db
from app.want_store import PersonWant
from app.wants import BY_NAME, QUESTIONS, Choice


class Wants(NamedTuple):
    """held: {the name of a question they were asked: the choice they made, or None for a skip}."""
    held: Mapping[str, Choice | None]

    def acts(self, name: str) -> str | None:
        """What Spotter goes by: the value of their answer, else what a skip means."""
        choice = self.held.get(name)
        return BY_NAME[name].skipped if choice is None else choice.value

    @property
    def unasked(self) -> tuple[str, ...]:
        """The questions they were never asked, in the order of the table."""
        return tuple(question.name for question in QUESTIONS if question.name not in self.held)


def _rows(s, user_id: int) -> dict[str, PersonWant]:
    return {row.name: row for row in s.scalars(select(PersonWant).where(PersonWant.user_id == user_id))}


def of(s, user_id: int) -> Wants:
    rows = _rows(s, user_id)
    return Wants({question.name: question.of(rows[question.name].answer) for question in QUESTIONS if question.name in rows})


def keep(s, user_id: int, values: Mapping[str, str | None]) -> None:
    rows, now = _rows(s, user_id), db.utcnow()
    for name, answer in values.items():
        if name in rows:
            if rows[name].answer != answer:
                rows[name].answer, rows[name].at = answer, now
        else:
            s.add(PersonWant(user_id=user_id, name=name, answer=answer, at=now))
    s.flush()


def wishes(wants: Wants) -> str | None:
    return " ".join(choice.wish for question in QUESTIONS if (choice := wants.held.get(question.name))) or None


def answered(wants: Wants) -> dict[str, str]:
    return {question.name: choice.words for question in QUESTIONS if (choice := wants.held.get(question.name))}
