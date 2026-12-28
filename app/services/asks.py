"""One question at a time (contract figures-phase-1.md, 1j): what Spotter offers an assistant to ask, and what became of it.

Five questions, QUESTIONS below. Two of a day: is that all the food of today, and were the usual training days with nothing
logged rest or missed. Two that offer a daily target to a person with a goal for their body weight and none set: calories, with
protein, once their own days give the figure, and protein alone until then (services/target_offer.py). And what they work
towards, for one who skipped the set-up (services/follow_up.py).

What a person says of a day decides which days count (app/day_rules.py), and few say it unasked. The question
goes in ask, a field of its own in the answer to a log that is about something else. It is an offer: nothing waits for
it, and nothing is written for a question that is not answered.

When one is offered
    At most one a day in all, by the person's own date, and never within APART of the last, so midnight or a new time zone
    brings no second. Of two that fit, the one asked longest ago. Never beside an answer that already asks or offers
    something, in the answer to a log of an earlier day (both mcp_server.with_ask), or on an account with no time zone, whose day would be a guess.
    food      from EVENING by the person's own clock, once food is logged today: earlier, the day's main meal is often still
              to come and the true answer is no.
    training  about the latest gap before today, BACK days back, all of it in one question: from the first to the last day in a
              row whose weekday they usually train on (_usual), with no workout logged and nothing said on any day of it, an
              illness or a trip that covers it included. A day is asked about once; no usual weekday, no question. A day nobody spoke of stays not known, whatever comes of it.
    calorie_target, protein_target   what target_offer gives, no sooner than TARGET_AGAIN after the last time. A yes sets the
              target by update_settings, so the answers hold no call of log, and with a target set there is nothing to offer.
    towards   what follow_up gives, no sooner than TOWARDS_AGAIN after the last time.
What becomes of it
    Said unasked or asked, what the person says of a day answers the last question of its kind (said, from day_facts). A
    workout logged since for the day asked about answers it too. More food does not: they may never have been asked.
    One not answered by the time that question would next be asked is a skip. After SKIPS in a row it is not asked again,
    until the person says such a thing unasked.
    Spotter does not see the chat, so an assistant that kept a question to itself looks like a person who passed over it. For
    towards, which is asked so seldom, the two are told apart (Question.told): only an assistant that says it asks makes a skip
    (told). One nobody told of is offered once more, in place of itself, and only then counts as one. So the person is never asked
    more than twice by an assistant that tells, and never more than 4 times by one that does not.

The switch (contract 1n), question_choice: on until the person turns it off, on Settings or by update_settings, which
calls it suggest_questions. choice reads it and choose writes it, for every reader and writer there is
    Off, nothing is offered, looked for or written. What the person says of a day is kept as before, and still answers a
    question that waits. One left waiting is no skip: nothing asks again, so nothing judges it.
    A yes starts the count again: only what was asked since (said_at) can be a skip, so a question that skips had
    stopped may come again, for SKIPS more, and the answer to the yes says so (AGAIN). The time is kept because the rows
    cannot say it: the two of a stopped question read the same before the yes and after. A yes said while it is on already
    does the same. The person who says "you can ask again" may not know that only their skips had stopped it.

Two logs at once offer one question: each runs under the account's lock, and the second sees the first one's row.
Rows older than KEPT_DAYS are swept, but for the last SKIPS of each question: they are what keeps a stopped one stopped."""
from collections.abc import Callable, Collection
from functools import partial
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app import db, rules, shape_store, shapes, users
from app.services import day_facts, days, follow_up, target_offer

Asked, Choice = shape_store.QuestionAsked, shape_store.QuestionChoice
FOOD, TRAINING = "food", "training"
EVENING = 20                      # the hour, by the person's clock
APART = timedelta(hours=8)
SKIPS = 2
TARGET_AGAIN = 14                 # days before a target is offered again: a no is seldom said, and once more is enough
TOWARDS_AGAIN = 3                 # days before what they work towards is asked again
BACK, WEEKS, FEWEST, OFTEN = 6, 8, 4, 0.6  # days back; weeks looked at, the fewest of them, and the share trained on
KEPT_DAYS = 400
HOW = ("An offer, not a step. If it fits the talk, ask it once at the end of your reply. If not, leave it out. Send "
       "write_log only with what the person answers. No answer needs nothing. If they say not to ask such things, send "
       "update_settings with suggest_questions false.")
EACH = " Where one of the days was something else, change that day's state. A day they say nothing of is left out."
OFF = ("ill", "away")             # the events that say why a day has no workout (app/shapes.py)
AGAIN = "Spotter may ask again what was not answered."


@dataclass(frozen=True)
class Question:
    """name: the kind of day it is about (app/shapes.py), whose states are its answers. asks: the question, of a day.
    finds(s, user, now): the days it would be about now, in a row, or None. many: the question of more than one day. logged: whether that day holds something of this part of the
    record, so no answer the record denies is offered. Where it holds nothing, something logged for it since answers.
    offers(s, user, today): for one that is about no day, its question and how to use it, in place of asks and the states.
    again: days before it may be asked again. told: whether an assistant says when it asks it, which makes a skip."""
    name: str
    asks: str = ""
    finds: Callable | None = None
    logged: bool = True
    offers: Callable | None = None
    again: int = 1
    told: bool = False
    many: str = ""


def _food(s, user, now) -> list[date] | None:
    today = now.date()
    if now.hour < EVENING or today in days.said(s, user.id, today, today, today).get(FOOD, {}):
        return None
    return [today] if day_facts.holds(s, user.id, FOOD, {today}, today) else None


def _lately(trained: Collection[date], today: date) -> tuple[int, date]:
    """(the last WEEKS weeks, or those since their first workout when they are fewer, and the first day of them)."""
    weeks = min(WEEKS, (today - min(trained)).days // 7) if trained else 0
    return weeks, today - timedelta(days=7 * weeks)


def on_this_weekday(trained: Collection[date], today: date) -> tuple[int, int]:
    """(how many they trained on, how many there were) of the last WEEKS days before today with its weekday."""
    weeks, first = _lately(trained, today)
    return sum(first <= day < today and day.weekday() == today.weekday() for day in trained), weeks


def _usual(trained: set[date], today: date) -> set[int]:
    """The weekdays they usually train on: at least OFTEN of the last WEEKS weeks, or of the weeks since their first
    workout when that is FEWEST or more."""
    weeks, first = _lately(trained, today)
    return {day for day in range(7) if sum(t.weekday() == day and first <= t < today for t in trained) >= OFTEN * weeks
            } if weeks >= FEWEST else set()


def _training(s, user, now) -> list[date] | None:
    today = now.date()
    first = today - timedelta(days=7 * WEEKS + 6)  # to see that the record began a whole WEEKS ago
    said = days.said(s, user.id, first, today, today).get(TRAINING, {})
    trained = set(days.trained(s, user.id, first, today, today))
    usual = _usual(trained, today)
    before = s.scalar(select(func.max(Asked.about_date)).where(Asked.user_id == user.id, Asked.name == TRAINING)) or date.min
    away = [(row.on_date, row.until or today) for row in shape_store.over(s, user.id, first, today) if row.name in OFF]
    gap = []  # the latest day first
    for day in (today - timedelta(days=n) for n in range(1, BACK + 1)):
        silent = day not in trained and day not in said and day > before and not any(a <= day <= b for a, b in away)
        if gap and not silent:
            break
        if silent and (gap or day.weekday() in usual):
            gap.append(day)
    while gap and gap[-1].weekday() not in usual:
        gap.pop()
    return gap[::-1] or None


QUESTIONS = (Question(TRAINING, "Was {days} rest, or missed?", _training, logged=False,
                      many="No workout is logged {days}. Were they rest days, or missed?"),
             Question(FOOD, "Is that everything you ate today?", _food, logged=True),
             *(Question(part, offers=partial(target_offer.question, part=part), again=TARGET_AGAIN)
               for part in (target_offer.CALORIES, target_offer.PROTEIN)),
             Question(follow_up.NAME, offers=follow_up.question, again=TOWARDS_AGAIN, told=True))


def choice(s, user_id: int) -> tuple[bool, datetime | None]:
    """(whether Spotter may suggest a question, when the person last said so either way). With no row, (True, None): on, as
    every account starts."""
    row = s.get(Choice, user_id)
    return (True, None) if row is None else (row.suggest, row.said_at)


def choose(s, user_id: int, suggest: bool) -> bool:
    """Keep what the person said, and when, the same said again too. Whether it is a yes that forgets a skip. Called under
    the account's lock, so of two at once the second finds the first one's row."""
    row, now = s.get(Choice, user_id), db.utcnow()
    skips = [one for question in QUESTIONS for one in _last(s, user_id, question.name)
             if one.answered is False and (row is None or one.created_at >= row.said_at)]
    if row is None:
        s.add(Choice(user_id=user_id, suggest=suggest, said_at=now))
    else:
        row.suggest, row.said_at = suggest, now
    return suggest and bool(skips)


def _last(s, user_id: int, name: str) -> list:
    """The last SKIPS times a question was asked, the newest first."""
    return list(s.scalars(select(Asked).where(Asked.user_id == user_id, Asked.name == name)
                          .order_by(Asked.id.desc()).limit(SKIPS)))


def _answered(s, user_id: int, question: Question, row, today: date) -> bool:
    """Whether the record has answered it since: a workout on the last day it was about, or logged since for one of those
    before it."""
    if question.logged or question.told:
        return False
    return bool(day_facts.holds(s, user_id, question.name, {row.about_date}, today)) or any(s.scalar(
        select(model.id).where(model.user_id == user_id, model.deleted_at.is_(None), model.created_at >= row.created_at,
                               model.date.between(row.about_date - timedelta(days=BACK - 1), row.about_date)).limit(1))
        for model in day_facts.RECORDS[question.name])


def offer(s, user) -> dict | None:
    """The question to offer now, kept as asked, or None. Called under the account's lock, in the transaction of the log
    whose answer carries it. Off, it reads the choice alone."""
    if not isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return None
    on, since = choice(s, user.id)
    if not on:
        return None
    now, at = users.now_for(user), db.utcnow()
    held = {question.name: _last(s, user.id, question.name) for question in QUESTIONS}
    latest = max((rows[0] for rows in held.values() if rows), key=lambda row: row.id, default=None)
    if latest is not None and (latest.asked_on >= now.date() or at - latest.created_at < APART):
        return None
    for question in sorted(QUESTIONS, key=lambda q: held[q.name][0].id if held[q.name] else 0):
        rows = [row for row in held[question.name] if since is None or row.created_at >= since]
        if len(rows) == SKIPS and all(row.answered is False for row in rows):
            continue
        if held[question.name] and (now.date() - held[question.name][0].asked_on).days < question.again:
            continue
        found = question.offers(s, user, now.date()) if question.offers else question.finds(s, user, now)
        if found is None:
            continue
        about = now.date() if question.offers else found[-1]
        if question.told and rows and rows[0].answered is None and rows[0].about_date == rows[0].asked_on:
            about = rows[0].about_date  # the day it was first offered, which tells the second time from the first
            s.delete(rows[0])
        elif rows and rows[0].answered is None:
            rows[0].answered = _answered(s, user.id, question, rows[0], now.date())
            if len(rows) == SKIPS and all(row.answered is False for row in rows):
                continue
        asked(s, user, question.name, about)
        if question.offers:
            return {"question": found.question, "date": about.isoformat(), "how": found.how, "answers": []}
        return _shown(question, found)
    return None


def asked(s, user, name: str, about: date | None = None) -> None:
    """Keep that a question was asked now. about: its day, today for one that is about none."""
    today = users.now_for(user).date()
    s.add(Asked(user_id=user.id, name=name, about_date=about or today, asked_on=today, created_at=db.utcnow()))
    s.flush()


def told(s, user_id: int, answered: bool) -> None:
    """An assistant says that what they work towards was put to them: answered, or not, which is a skip until they answer."""
    for row in _last(s, user_id, follow_up.NAME)[:1]:
        row.answered = answered or bool(row.answered)


def _shown(question: Question, gap: list[date]) -> dict:
    """The question as an assistant reads it: its words, its last day, and the call of log for each answer, with an item for
    each day."""
    names = [rules.WEEKDAYS[day.weekday()].title() for day in gap]
    words = question.asks.format(days=names[0]) if len(gap) == 1 else question.many.format(
        days=f"on {names[0]} or {names[1]}" if len(gap) == 2 else f"from {names[0]} to {names[-1]}")

    def log(state) -> dict:
        items = [{"kind": shapes.DAY, "date": day.isoformat(), "details": {"about": question.name, "state": state.word}}
                 for day in gap]
        return items[0] if len(items) == 1 else {"items": items}

    return {"question": words, "date": gap[-1].isoformat(), "how": HOW + (EACH if len(gap) > 1 else ""),
            "answers": [{"when": f"{state.shown}, such as '{state.when}'", "log": log(state)}
                        for state in shapes.named(question.name).states if state.logged in (None, question.logged)]}


def said(s, user_id: int, name: str) -> None:
    """The person said something of a day, of this kind, asked or not: the last question of it is answered."""
    for row in _last(s, user_id, name)[:1]:
        row.answered = True


def over(cutoff):
    """The rules that pick what the clean-up takes: rows asked before cutoff, but the last SKIPS of each question."""
    newer = Asked.__table__.alias()
    since = select(func.count()).select_from(newer).where(
        newer.c.user_id == Asked.user_id, newer.c.name == Asked.name, newer.c.id > Asked.id).correlate(Asked.__table__)
    return (Asked.created_at <= cutoff) & (since.scalar_subquery() >= SKIPS)
