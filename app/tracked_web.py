"""The page "What you track", /tracked: each thing a person tracks, with its last 7 days, and the names that are kept and not tracked.
It only shows: whatever is there is changed in the chat. app/services/tracking.py says what is on it and with which figures, and
app/drawn.py draws the 7 days. Here are the words between."""
from starlette.requests import Request

from app import db, drawn, formatting, metrics, users, whole
from app.models import User
from app.services import tracking
from app.signed_in_web import UNIT_SPACE

NOTHING_LOGGED = "nothing logged"


def _start(words: str) -> str:
    return words[:1].upper() + words[1:]


def _held(words: str) -> str:
    """No line ends between a number and its unit."""
    return UNIT_SPACE.sub("\u00a0", words)


def _day_words(row: tracking.Row, day: tracking.Day) -> str:
    if not day.held.of:
        return NOTHING_LOGGED
    figure = whole.figure(day.held, "", row.say)
    return ", ".join(filter(None, (figure["words"], day.held.value is not None and day.held.without and f"{day.held.without} of {day.held.of} {whole.NOT_KNOWN}")))


def _week_words(row: tracking.Row) -> str:
    if row.week.value is None:
        return f"This week: {whole.NOT_KNOWN if row.week.of else NOTHING_LOGGED}"
    return f"This week {formatting.amount(row.week.value, None)} of {row.say(row.aim)}"


def _when(row: tracking.Row, today) -> str:
    """Which day or week the large figure is of. A weekday says it of the days that are drawn, and no longer of an older one."""
    if row.week is not None:
        return "This week"
    if row.since == today:
        return "Today"
    return formatting.weekday(row.since) if row.since >= row.days[0].on else formatting.on_day(row.since, today)


def line(row: tracking.Row, today) -> dict:
    """One row as the page prints it."""
    monday = metrics.week_start(today)
    days = [day for day in row.days if row.week is None or day.on >= monday]
    said = [f"{formatting.day(day.on, today)}: {_day_words(row, day)}" for day in days]
    return {"name": row.name, "when": _when(row, today), "figure": _held(_start(row.now["words"]) if row.now else "Nothing"),
            "notes": [_held(words) for words in (row.now and row.now.get("note"), row.goal, row.counts) if words],
            "strip": drawn.strip([(7 - len(days) + n, day.held.value, bool(day.held.of), day.torn) for n, day in enumerate(days)], row.name,
                                 ". ".join([_week_words(row), *said] if row.week is not None else said), reading=row.reading,
                                 aim=None if row.week is not None else row.aim, limit=row.less,
                                 week=None if row.week is None else (row.week.value or 0, row.aim, bool(row.week.without)))}


def count(user_id: int) -> int:
    """How many rows the page has, for the row on Progress."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        return len(tracking.shown(s, user, users.today_for(user)).shown)


def read(user_id: int) -> dict:
    """{rows, kept, today}: what tracked.html prints."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        today = users.today_for(user)
        held = tracking.shown(s, user, today)
        return {"rows": [line(row, today) for row in held.shown], "kept": held.kept, "today": today}


async def tracked_page(request: Request):
    from app import web

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    return web.page(request, "tracked.html", look=await web._db(web.own_look, user.id), **await web._db(read, user.id))
