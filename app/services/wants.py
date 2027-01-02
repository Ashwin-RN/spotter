"""What a person wants of Spotter, kept and read (contract first-time-set-up.md; the questions are app/wants.py's), and the
order they put what they work towards in (contract first-chat.md, A).

of(s, user_id) -> Wants    their answers, in one read. Three states a question: not asked (no row), skipped (a row with no
                           answer) and answered. A skip is never asked again. An answer that is no longer in the table
                           reads as skipped, and a row of a question that is gone is not read.
with_every_row(s, user_id) -> (Wants, {name: answer})
                           the same, and beside it the answer of every row of theirs by its name, in that one read. The
                           table holds a person's look too (app/services/looks.py).
keep(s, user_id, values)   keep answers, None for a skip, in the caller's transaction and under the account's lock. The
                           day of an answer is that of its last change: the same one again moves nothing.
wishes(wants)              what an assistant is told of them beside an answer, a sentence an answer, or None.
answered(wants)            {name: the words of the answer}, for those they answered.

The open questions of a first chat are asked together, so one row stands for them, TOWARDS, with SAID or no answer for a skip. It
is no question of app/wants.py: what they said is in their goals and notes, and its order in person_order.
order(s, user_id)          their goals and notes as they put them, (kind, id) each, the most important first. One that is closed
                           or dropped keeps its place, for when it is brought back.
put(s, user_id, order)     keep that order, in the caller's transaction and under the account's lock.

That they stopped following a thing is a row of its own too, by the thing's id, for as long as they do not follow it again. It is no
answer: nothing that reads their answers or their look reads it, and the download leaves it out (ANSWERS), as things.csv says what is
followed.
stop(s, user_id, thing_id, stopped)  keep that they stopped it, or take that away, in the caller's transaction and under the account's lock.
stopped(s, user_id, thing_ids)       whether they stopped any of these."""
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from sqlalchemy import delete, select

from app import db
from app.memory_store import PersonOrder
from app.want_store import PersonWant
from app.wants import BY_NAME, QUESTIONS, Choice

TOWARDS, SAID = "towards", "said"
ASKED = (TOWARDS, *BY_NAME)  # what a row is of when it answers the set-up. The table holds a person's look too (app/services/looks.py)
STOPPED, YES = "stopped:", "yes"  # the name of a row that says a thing was stopped, before its id, and what it holds
ANSWERS = ~PersonWant.name.startswith(STOPPED, autoescape=True)  # every row that is an answer, or a choice of a look
TOWARDS_ASKS, TOWARDS_SAID = "What do you work towards?", "Answered: your goals and notes hold it"


class Wants(NamedTuple):
    """held: {the name of a question they were asked: the choice they made, or None for a skip}. opened: whether they were
    asked the open questions, a skip of them too."""
    held: Mapping[str, Choice | None]
    opened: bool = False

    def acts(self, name: str) -> str | None:
        """What Spotter goes by: the value of their answer, else what a skip means."""
        choice = self.held.get(name)
        return BY_NAME[name].skipped if choice is None else choice.value

    @property
    def unasked(self) -> tuple[str, ...]:
        """The questions they were never asked, in the order of the table."""
        return tuple(question.name for question in QUESTIONS if question.name not in self.held)

    @property
    def to_ask(self) -> tuple[str, ...]:
        """All that is still to be asked, by what update_settings takes the answer as: the open questions first."""
        return (*(() if self.opened else (TOWARDS,)), *self.unasked)


def _rows(s, user_id: int) -> dict[str, PersonWant]:
    return {row.name: row for row in s.scalars(select(PersonWant).where(PersonWant.user_id == user_id))}


def of(s, user_id: int) -> Wants:
    return _among(_rows(s, user_id))


def with_every_row(s, user_id: int) -> tuple[Wants, dict[str, str | None]]:
    rows = _rows(s, user_id)
    return _among(rows), {name: row.answer for name, row in rows.items()}


def _among(rows: Mapping[str, PersonWant]) -> Wants:
    return Wants({question.name: question.of(rows[question.name].answer) for question in QUESTIONS if question.name in rows},
                 TOWARDS in rows)


def keep(s, user_id: int, values: Mapping[str, str | None]) -> None:
    held, now = _rows(s, user_id), db.utcnow()
    for name, answer in values.items():
        if name in held:
            if held[name].answer != answer:
                held[name].answer, held[name].at = answer, now
        else:
            s.add(PersonWant(user_id=user_id, name=name, answer=answer, at=now))
    s.flush()


def stop(s, user_id: int, thing_id: int, stopped: bool) -> None:
    if stopped:
        keep(s, user_id, {f"{STOPPED}{thing_id}": YES})
    else:
        s.execute(delete(PersonWant).where(PersonWant.user_id == user_id, PersonWant.name == f"{STOPPED}{thing_id}"))


def stopped(s, user_id: int, thing_ids: Iterable[int]) -> bool:
    return s.scalar(select(PersonWant.id).where(PersonWant.user_id == user_id, PersonWant.name.in_(
        [f"{STOPPED}{thing_id}" for thing_id in thing_ids])).limit(1)) is not None


def order(s, user_id: int) -> tuple[tuple[str, int], ...]:
    return tuple((row.kind, row.ref_id) for row in s.scalars(select(PersonOrder).where(
        PersonOrder.user_id == user_id).order_by(PersonOrder.place, PersonOrder.id)))


def put(s, user_id: int, wanted: tuple[tuple[str, int], ...]) -> None:
    rows = {(row.kind, row.ref_id): row for row in s.scalars(select(PersonOrder).where(PersonOrder.user_id == user_id))}
    for place, thing in enumerate(wanted, 1):
        if thing in rows:
            rows[thing].place = place
        else:
            s.add(PersonOrder(user_id=user_id, place=place, kind=thing[0], ref_id=thing[1]))
    s.flush()


def wishes(wants: Wants) -> str | None:
    return " ".join(choice.wish for question in QUESTIONS if (choice := wants.held.get(question.name))) or None


def as_read(row: PersonWant) -> tuple[str, str | None]:
    """(the question, the answer) of a row in the words a person reads: as it is kept where the table no longer has it."""
    if row.name == TOWARDS:
        return TOWARDS_ASKS, row.answer and TOWARDS_SAID
    question = BY_NAME.get(row.name)
    choice = question.of(row.answer) if question else None
    return question.asks if question else row.name, choice.words if choice else row.answer


def answered(wants: Wants) -> dict[str, str]:
    return {question.name: choice.words for question in QUESTIONS if (choice := wants.held.get(question.name))}
