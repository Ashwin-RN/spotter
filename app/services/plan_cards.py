"""The card of a goal that was set and of a routine that was saved: what a person is going to do, by its places (places.py, and
docs/contracts/card-says.md for what stands where).

of(user_id, function, out, started_at) -> dict | None
    The card beside an answer of set_goal or save_routine, worked out of the answer and of the stores. cards.NOTHING for a refusal, for
    a goal that is closed or in words alone, and for a person who wants no card after a log. None when it cannot be worked out: the
    words go out as they are. The new shape stands under card, beside what the page draws until it draws from that alone

A goal: its words and its day, where they are now, a path from the start to it, and the pace it needs or what is left.
A routine: its lifts with the sets still to do, and beside each what they did the last time."""
import logging
from collections.abc import Callable
from datetime import date, datetime
from types import SimpleNamespace

from app import calllog, db, details, formatting, pieces, rules, users
from app.models import Exercise, User
from app.services import cards, common, glance, goals, lifts, looks, memory, places, routines, subjects, targets

log_ = logging.getLogger("spotter.cards")

FIRST_ENTRY = "Nothing logged yet. The first entry is where it starts"


def of(user_id: int, function: str, out: dict, started_at: datetime) -> dict | None:  # noqa: ARG001 - every card is made of the same
    """See the module notes. It never raises."""
    if "error" in out:
        return cards.NOTHING
    try:
        with db.new_session() as s:
            user = s.get(User, user_id)
            if user is None:
                return None
            look, today = looks.of(s, user_id), users.today_for(user)
            if not look.draws("log"):
                return cards.NOTHING
            common.own(s, user_id)
            part = PARTS[function](s, user, out, today, users.units_for(user), memory.unsaid_of(memory.shared(s, user_id, today)))
        if part is None:
            return cards.NOTHING
        sent = look.sent()
        return cards.worded({**cards.NOTHING, "card": {"parts": [part], "lines": [], **({"look": sent} if sent else {})}})
    except Exception as error:  # noqa: BLE001 - it is saved: no answer fails for its card
        log_.error("A card could not be worked out: %s.", calllog.crash_text(error))
        return None


# ---------------------------------------------------------------- a goal

def _goal(s, user, out: dict, today: date, units, unsaid: frozenset[str]) -> dict | None:  # noqa: ARG001
    if held := out.get("amount"):
        return _amount(held, unsaid)
    stored = out.get("goal")
    if not stored or stored["status"] != "open":
        return None
    row = s.get(Exercise, stored["exercise_id"]) if stored["exercise_id"] else None
    about = (places.exercise(row) if row else rules.link_name(stored["measurement_kind"]) if stored["measurement_kind"] else
             goals.KINDS[stored["kind"]].of)
    if limit := out.get("limit"):
        return None if subjects.quiet(limit["label"], unsaid) else places.part(
            about, "Goal", {"words": places.cut(limit["label"], places.WORDS)}, _now(limit, units))
    g = out["progress"]
    if g is None or subjects.quiet(g["label"], unsaid):
        return None
    return places.part(about, "Goal", {"words": places.cut(f"{g['label']}{glance.by_day(g, today)}", places.WORDS)}, _now(g, units),
                       _ahead(g, today, units), _path(g, units))


def _amount(held: dict, unsaid: frozenset[str]) -> dict | None:
    """What a day or a week is to hold."""
    if held["says"] is None or held["of"] in unsaid:
        return None
    was = held["was"] is not None and held["was"] != held["value"]
    return places.part(held["of"], "Goal", {"words": held["says"]}, [
        {"kind": "before", "words": f"{formatting.show(held['was'], targets.OF[held['of']].quantity)} before"}] if was else ())


def _now(g: dict, units) -> list[dict]:
    """Where they are now, in the words of its kind: a grade is no amount."""
    if g["latest"] is None:
        return []
    now = g.get("latest_grade") or g["latest"]
    if not isinstance(now, str):
        now = goals.stands_figure(now, goals.goal_quantity(g["kind"], g["unit"]), units=units)
    return [{"kind": "now", "words": f"{now} now"}]


def _ahead(g: dict, today: date, units) -> list[dict]:
    """The pace that gets there by its day. With no day, or once it is reached, where it stands."""
    if g["latest"] is None:
        return [{"kind": "log", "words": FIRST_ENTRY}]
    if g["needed_per_week"] and g["status"] != "reached":
        return [{"kind": "pace", "words": goals.rate_a_week(g, abs(g["needed_per_week"]), units).lstrip("+")}]
    return places.aims([g], units, today, places.MEASURES.get(g["kind"], g["kind"]))


def _path(g: dict, units) -> dict | None:
    """The start, now and the goal, as numbers to place 3 marks by."""
    if not goals.KINDS[g["kind"]].amount or None in (g["start_value"], g["latest"]):
        return None
    quantity = goals.goal_quantity(g["kind"], g["unit"])
    return {"kind": "path", **{name: goals.plotted(g[key], quantity, units) for name, key in
                               (("start", "start_value"), ("now", "latest"), ("goal", "target_value"))}}


# ---------------------------------------------------------------- a routine

def _sets(name: str, some: list[tuple], units) -> list[dict]:
    """Sets that no row holds, as cards.placed_sets takes them. some: (kg, reps, seconds, metres, what was said) each."""
    rows = [SimpleNamespace(id=n, exercise_id=0, exercise=SimpleNamespace(name=name), set_number=n, weight_kg=kg or 0, reps=reps, time_s=time_s,
                            distance_m=distance_m, details=details.dump(said) if said else None)
            for n, (kg, reps, time_s, distance_m, said) in enumerate(some, 1)]
    return cards.sets_of(rows, units)


def _routine(s, user, out: dict, today: date, units, unsaid: frozenset[str]) -> dict | None:
    saved = out["routine"]
    items = [item for item in map(routines.placed, saved["lifts"]) if item]
    rows_of = {row.name: row for row in s.query(Exercise).filter(
        Exercise.name.in_({item["exercise"] for item in items}), Exercise.user_id.is_(None) | (Exercise.user_id == user.id))}
    cardio = {item["exercise"] for item in items if "minutes" in item}
    lifted = routines.latest_sessions(s, user.id, today, {item["exercise"] for item in items} - cardio)
    ran = routines.latest_cardio(s, user.id, today, cardio)
    todo, last = [], {}
    for item in items:
        name = item["exercise"]
        id_ = places.exercise(rows_of[name]) if name in rows_of else pieces.exercise(name) or name
        if name in cardio:
            minutes = formatting.show(item["minutes"], "minutes")
            todo.append({"id": id_, "name": places.cut(name), "figure": minutes, "text": routines.item_text(item, units=units),
                         "blocks": [{"words": minutes, "weight": 0, "under": "", "todo": True}]})
            if (before := ran.get(name)) and before["minutes"]:
                was = places.done(before["minutes"], "min", formatting.show(before["minutes"], "minutes"))
                last[name] = {"id": id_, "name": places.cut(name), "was": was, "when": formatting.days(before["date"], before["date"], today)}
            continue
        plan = [(item["weight_kg"], item.get("reps"), item.get("time_s"), item.get("distance_m"), {})] * item["sets"]
        todo.append(cards.placed_sets(id_, name, _sets(name, plan, units), units, unsaid, todo=True))
        if before := lifted.get(name):
            last[name] = {"id": id_, "name": places.cut(name), "was": cards.top_figure(name, _sets(name, before["sets"], units), units),
                          "sets": places.cut(lifts.sets_text([(name, *one) for one in before["sets"]], units).removeprefix(f"{name} "), places.WORDS),
                          "when": formatting.days(before["date"], before["date"], today)}
    return places.part(f"routine:{saved['id']}", "Routine saved", {"words": places.cut(saved["name"], places.WORDS)}, last.values(), (), places.sets(todo))


PARTS: dict[str, Callable[..., dict | None]] = {"set_goal": _goal, "save_routine": _routine}
