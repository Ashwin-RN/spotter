"""What the logging card draws: the figures of what was just logged, beside the answer and never in it.

of(user_id, function, out, started_at)
    out: the finished answer of a write. started_at: when its call began (db.utcnow()).
    Returns {"tiles": [tile], "lines": [line]}, one of them with something in it, or None when the figures cannot be read:
    the entry is saved by then and the words go out as they are, so nothing here may fail an answer. With a look of the person's own
    (app/look.py) it has look too, {names, chart}. NOTHING for a person who wants no card after a log.
example(user_id, function, out, started_at)
    the same of set_look's answer: a made-up meal and a made-up lift in the look it speaks of, each drawn as if alone (apart).

    tile: {kind, name, and what it has of: figure, best, rise, note, trail, sets, rows, dials, foods, when}
        figure  what was done: the weight on a lift's sets, or its reps where it takes none, never how many sets there were
        best    a new best or a goal's status, in words. rise {what, now, was}: a new best of one lift as it is drawn, with its sign
        trail   {says, reads, points [[day, place, name, figure]], breaks [index of the last point before one], goal, aim, passed}
                passed: it ends on a new best or on a goal reached
        sets    drawn_sets of what was logged, and says [name, figure]: the lift's own figure for that day
        rows    [{name, sets, best}], a row a lift
        dials   [{name, now, add, of, under, left, says, whole, unit, parts [[size, name, figure, unit]]}], a thing the person tracks
                each. under: its goal is one to stay under, so what goes past it is red (targets.OF says which)
        foods   [[[what, how much, a figure a dial]]], a list a meal, in the order of every dial's parts
    line: {mark, name, words, figure}, for what has no graph. mark: new, same (it was there already) or none (not in the record).
        A correction has the same once more in its parts, which are drawn in place of the words: was (the figure before), estimated,
        pairs [[what it is, what it was]] and left (what is left of today)

Every figure is one Spotter already gives and every word of it is app.formatting's, so the card says what the answer says. A
place, a size and a goal are where a mark stands in the drawing, in stored units; the card shows none of them as a number.

What is new is what the record holds since started_at: an entry made since, or, for a workout that was there, the sets that
its version from before does not hold. So a call sent again shows what was there already, whatever its kept answer says.

Every graph ends on the day of what was logged, so its last point is what was logged and never a later day. Figures the
person never wants brought up are left off, as they are out of the answer (bears_on.at_save)."""
import functools
import itertools
import json
import logging
import re
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta

from sqlalchemy import select

from app import calllog, day_rules, db, details, fitness_store, formatting, lifting, metrics, rules, shapes, users
from app.look import COUNTED, STANDARD, Look
from app.models import Exercise, User
from app.services import (
    body, cardio, common, context_activity, day_facts, entries, food, glance, goals, happened, lifts, looks, measure, measurements, memory,
    page_reads, subjects, targets,
)
from app.services.bears_on import ENTRY_OF

log_ = logging.getLogger("spotter.cards")

NEW, SAME, NONE = "new", "same", "none"
NOTHING = {"nothing": True}  # in place of the figures: the app opens a card's frame before there is an answer, so an answer has to say that it draws none
COLUMN_OF = {"calories": "kcal", **{name: column for column, name in food.MACRO_NAMES.items()}}  # what a meal counts (app/look.py), by its column
FIGURE_OF = {column: COUNTED[word] for word, column in COLUMN_OF.items()}  # and a column's figure, by the name a limit has for it
# The example of a look, made up. Its goals stand in for those the person has, so it counts what their own card does.
EXAMPLE_FOOD = (("breakfast", "Oats and milk", "1 bowl", 490, (20, 70, 13)), ("lunch", "Lentil soup", "1 bowl", 233, (10, 38, 5)),
                ("dinner", "Salmon", "1 fillet", 312, (30, 0, 20)), ("dinner", "Potatoes", "1 plate", 280, (7, 58, 1)))
EXAMPLE_GOALS = {"calorie_target_kcal": 2000, "protein_target_g": 120, "carbs_target_g": 230, "fat_target_g": 70}
EXAMPLE_LIFT, EXAMPLE_REPS = {"kg": (70, 72.5, 72.5, 75, 77.5, 80), "lb": (155, 160, 160, 165, 170, 175)}, 8  # a week apart
LIFT_WEEKS, WEIGHT_WEEKS, LAST = 12, 4, 12  # how far back a lift's line goes, a weight's, and how many runs a pace's has
POINTS = 5  # the fewest points of a line, on both cards: 2, 3 or 4 of a figure that only wobbles go straight up or down too often by chance
NAMED = 4  # foods named in a note
BESIDE, ALONE = 4, 12  # the most lines under a graph, and on a card with none
TOLD = ("on track", "reached")  # a goal's status that says something. Without a date or a start there is none
# What a person reads when a write is refused for something that is theirs to settle, or to wait for, by the refusal's code.
# {day}: the first day the message names. Any other refusal is of how the assistant wrote the call. It mends most of those by
# itself, and then a card of what went in stands under this one. Nobody knows here whether it will, so MENDED and SAYS_WHY speak of this
# one try alone: a call is saved whole or not at all, so they hold with no card after it too. log.js says the same where it has no figures.
REFUSED = {"date_in_future": "{day} is still to come.", "date_too_old": "{day} is more than 2 years ago.",
           "too_many_writes": "Too much was sent in a few minutes. Wait a little, then send it again.",
           "database_unavailable": "Spotter could not be reached. Try again in a minute."}
MENDED, SAYS_WHY = "One try did not go in", "Nothing from that try was saved."
ASKS = "The chat asks about it first."
CHANGES = 2  # of what a correction changed, how much a line says
LONG = 140  # characters of a line's words. A longer text, such as a typed note, gives its first whole sentences
# What a correction is told by, the first the first: a line's large figure, then what a person says of the entry. A session is
# told by its sets, and a kind that is not here by the answer's own words.
TOLD_BY = {food.KIND: ("kcal", "portion", "servings", "grams", "description", "meal", *food.MACRO_WORDS, "date"),
           cardio.KIND: ("distance_km", "minutes", "date"), "bodyweight": ("kg", "date"), measure.KIND: ("value", "date")}
# The figure of a set that each kind of best is of (metrics.prs), and where in the set the best has its place, such as a hold's weight.
BEATEN = {"estimated_max": (lambda w, r, t, d: metrics.epley(w, r), None), "weight": (lambda w, r, t, d: w, None),
          "least_help": (lambda w, r, t, d: w, None), "reps": (lambda w, r, t, d: r, ("weight_kg", 0)),
          "time": (lambda w, r, t, d: t, ("previous_weight_kg", 0)), "carry": (lambda w, r, t, d: w, ("previous_distance_m", 3))}
VERBS = {"edit_entry": "changed", "delete_entry": "deleted", "restore_entry": "put back"}  # any other write: logged


def of(user_id: int, function: str, out: dict, started_at: datetime) -> dict | None:
    """See the module notes. It never raises."""
    try:
        with db.new_session() as s:
            user = s.get(User, user_id)
            if user is None:
                return None
            look = looks.of(s, user_id)
            return worded(_Card(s, user, function, out, started_at, look).drawn()) if look.draws("log") else NOTHING
    except Exception as error:  # noqa: BLE001 - the entry is saved: no answer fails for its card
        log_.error("A card could not be worked out: %s.", calllog.crash_text(error))
        return None


def example(user_id: int, function: str, out: dict, started_at: datetime) -> dict | None:
    """See the module notes. It never raises."""
    if "error" in out or not looks.drawn_anew(out):
        return NOTHING
    try:
        with db.new_session() as s:
            user = s.get(User, user_id)
            return None if user is None else worded(_Card(s, user, function, out, started_at, looks.told(out)).example())
    except Exception as error:  # noqa: BLE001 - the words say the look too
        log_.error("An example card could not be worked out: %s.", calllog.crash_text(error))
        return None


def _line(mark: str, name: str, words: str = "", figure: str = "") -> dict:
    return {"mark": mark, "name": name, **({"words": words} if words else {}), **({"figure": figure} if figure else {})}


def worded(card):
    """The words of a card as they stand on it: by stops, and with no full stop at the end of a line, which has its own."""
    if isinstance(card, dict):
        return {key: worded(value) for key, value in card.items()}
    if isinstance(card, list | tuple):
        return [worded(value) for value in card]
    return re.sub(r"(?<!\.)\.$", "", stops(card)) if isinstance(card, str) else card


def stops(card):
    """A card with no ";" in its words: what a service joins by one is a sentence of its own there."""
    if isinstance(card, str):
        return subjects.full_stops(card)
    if isinstance(card, dict):
        return {key: stops(value) for key, value in card.items()}
    return [stops(value) for value in card] if isinstance(card, list | tuple) else card


def _whole(text: str) -> str:
    """The first sentences of a text, as many as LONG holds and always one: a sentence is never cut."""
    first, *rest = subjects.sentences(stops(text)) or [""]
    for sentence in rest:
        if len(first) + len(sentence) >= LONG:
            break
        first += f" {sentence}"
    return first


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _named(names: list[str]) -> str:
    """The first of them and how many more there are."""
    more = len(names) - NAMED
    return ", ".join(names if more < 2 else [*names[:NAMED], f"and {formatting.show(more, 'count')} more"]) + "."


def drawn_sets(name: str, sets: list[dict], units, unsaid=frozenset()) -> dict:
    """Some sets of one lift as both cards draw them: {figure, load, text, blocks, under}. sets: lifts.whole_sets', each part with
    its stored row.

    figure: what was done, "72.5 kg", or "up to 75 kg" where the sets differ. Of a lift with no weight it is the reps, the seconds or
    the metres. A drop goes on from its set, so it is no other set. load: the figure where it is a weight, else "".
    text: all of them in one line, for who hears the card. blocks: a word a set, what was done in it. A set that went on, or one that more
    was said of, is {says, parts [[word, weight]]}: the set in one line, and each part with where its height comes from.
    under: the weights that stand under each block, one a part: each set's own where they differ, and each drop's. "" for none."""
    def on(row) -> str:
        return re.sub(r"^(?:at|with) ", "", lifts._set_words(name, *lifts.set_row(row)[2:6], units)[1] or "")

    def done(row) -> str:
        return lifts._set_words(name, *lifts.set_row(row)[2:6], units)[0]

    def done_whole(row) -> str:  # reps are a bare number in a block, and have their word anywhere else
        number, side = re.fullmatch(r"(.*?)( a side)?", done(row)).groups()
        return number + (f" {formatting.counted(number, 'reps')}" if row.time_s is None and row.distance_m is None else "") + (side or "")
    rows = [[part["row"] for part in one["parts"]] for one in sets]
    every, firsts = [row for some in rows for row in some], [some[0] for some in rows]
    weighed = any(map(on, every))
    say, size = (on, lambda x: x.weight_kg or 0) if weighed else (done_whole, lambda x: x.reps or x.time_s or x.distance_m or 0)
    top, said = max(every, key=size), {say(row) for row in firsts}
    figure = say(top) or "no help"
    if len(said) > 1 or say(top) not in said:
        figure = figure if figure == "no help" else f"{'down' if size(top) < 0 else 'up'} to {figure}"

    def under(some: list) -> list[str]:
        own = [on(some[0]) or "no weight" if weighed and len(said) > 1 else ""]
        return own + [("" if on(row) == on(before) else on(row) or "no weight") for before, row in zip(some, some[1:])]
    blocks = []
    for one, some in zip(sets, rows):
        cut = [[done(row).removesuffix(" a side"), row.weight_kg or 0] for row in some]
        told = {k: v for k, v in (one["parts"][0].get("details") or {}).items() if k != lifting.SAME_SET}
        plain = len(some) == 1 and not details.words(told, units)
        blocks.append(cut[0][0] if plain else {"says": subjects.without(one["text"], unsaid), "parts": cut})
    return {"figure": figure, "load": figure if weighed else "", "blocks": blocks, "under": [under(some) for some in rows],
            "text": subjects.without(lifts.sets_text([(name, *lifts.set_row(part["row"])[2:6], lifts.only_part(part.get("details")))
                                                      for one in sets for part in one["parts"]], units).removeprefix(f"{name} "), unsaid)}


def sets_of(rows: list, units) -> list[dict]:
    """A session's stored sets of one lift as drawn_sets takes them."""
    return lifts.whole_sets([{**given, "row": x} for x, given in zip(rows, lifts.set_dicts(rows))], units)


class _Card:
    """One answer's card, with the day, the units and the unsaid figures it is worked out in."""

    def __init__(self, s, user, function: str, out: dict, started_at: datetime, look: Look = STANDARD):
        self.s, self.user, self.out, self.started_at, self.look = s, user, out, started_at, look
        self.did = VERBS.get(function, "logged")
        self.today, self.units = users.today_for(user), users.units_for(user)
        self.notes = memory.shared(s, user.id, self.today)
        self.unsaid = memory.unsaid_of(self.notes)  # said in no word and drawn in no graph
        self.undrawn = self.unsaid | look.unsaid  # a look is of the figures alone: a food named Protein Bar keeps its name

    # ------------------------------------------------ the whole card

    def drawn(self) -> dict | None:
        """One message is one card. The latest day with something to draw leads: its entries have their graphs. Everything else
        the message held is a line under them."""
        tiles, lines = [], []
        if "error" in self.out:
            lines = self._refused()
        else:
            rows = [row for row in self.out.get("results") or [self.out] if row.get("kind")]
            if not rows and "saved" in self.out:  # a note's answer while an assistant may not read notes: only that it is kept
                lines = [self._note(self.out)]
            held = self._held(rows)
            entries_of = [[held[key] for key in self._keys(row) if key in held] for row in rows]
            fresh = [[e for e in found if self._is_new(e)] if self._graphed(row) else [] for row, found in zip(rows, entries_of)]
            leads = max((e.date for new in fresh for e in new), default=None)
            drawn: dict[str, dict] = {}  # what has a graph, by its kind: {its id: the entry}
            for row, found, new in zip(rows, entries_of, fresh):
                if new and new[0].date == leads:
                    drawn.setdefault(row["kind"], {}).update((e.id, e) for e in new)
                else:
                    lines += self._lines(row, found)
            for kind, new in drawn.items():
                tiles += map(self._sized, GRAPHS[kind](self, list(new.values())))
            lines += self._asked()
        lines = self._few(self._by_days(lines), BESIDE if tiles else ALONE)
        return {"tiles": tiles, "lines": lines, **self._looks()} if tiles or lines else None

    def _looks(self) -> dict:
        """What the page is handed of the person's look, and nothing for the standard one."""
        sent = self.look.sent()
        return {"look": sent} if sent else {}

    def _sized(self, tile: dict) -> dict:
        """A tile as large as the person likes it: short has no graph, and says what is left of the first thing it would have drawn."""
        if self.look.size == STANDARD.size:
            return tile
        first = next(iter(tile.get("dials", ())), {})
        left = f"{self._left_words({'': first})}." if "of" in first and tile["when"] == "today" else ""
        note = " ".join(filter(None, (tile.get("note"), left)))
        return {key: value for key, value in tile.items() if key not in ("dials", "foods", "trail")} | ({"note": note} if note else {})

    def example(self) -> dict:
        """The meal goes the way a real one does, against the goals this person has, so it shows what they will see."""
        kept = targets.held(self.s, self.user, self.today).on(self.today)
        eaten = [fitness_store.FoodLog(meal=meal, description=what, portion=much, kcal=kcal, source="you_said", macros_estimated=True,
                                       **dict(zip(rules.MACROS, grams))) for meal, what, much, kcal, grams in EXAMPLE_FOOD]
        aims = {column: None if value is None else EXAMPLE_GOALS.get(column) for column, value in kept.items()}
        meal = self._food_tile(self.today, [e for e in eaten if e.meal == "dinner"], eaten, food.day_numbers(self.user, eaten, [], aims))
        tiles = [{**self._sized(tile), "name": f"Example: {tile['name']}"} for tile in (meal, self._example_lift())]
        return {"tiles": tiles, "lines": [], "apart": True, **self._looks()}

    def _example_lift(self) -> dict:
        weights = [n * formatting.LB if self.units.weight == "lb" else n for n in EXAMPLE_LIFT[self.units.weight]]
        days = [self.today - timedelta(weeks=n) for n in reversed(range(len(weights)))]
        best = [metrics.epley(kg, EXAMPLE_REPS) for kg in weights]
        said = [formatting.show(value, "estimated_max", units=self.units) for value in best]
        load = formatting.show(weights[-1], "weight_kg", units=self.units)
        shown = [(day, value, self._day(day), text) for day, value, text in zip(days, best, said)]
        return {"kind": "lift", "name": "Bench Press", "figure": load, "best": f"New best: estimated max {said[-1]}",
                "sets": {"load": load, "text": f"3 × {EXAMPLE_REPS} at {load}", "blocks": [str(EXAMPLE_REPS)] * 3, "under": [[""]] * 3},
                "rise": {"what": "Estimated max", "now": said[-1], "was": f"{said[-2]} on {self._day(days[-2])}"},
                "trail": {**self._trail("Estimated max", self._span(days[0], days[0] + timedelta(days=1), LIFT_WEEKS), shown, days), "passed": True}}

    def _graphed(self, row: dict) -> bool:
        return (self.did == "logged" and row["kind"] in GRAPHS and not row.get("waiting")
                and self._quietly(row["kind"]) is None)

    def _by_days(self, lines: list[dict]) -> list[dict]:
        """Lines that say the same of different days are one line with all of them. A line that says no more than its day has it
        under "on", which goes no further than here."""
        days: dict[tuple, set] = {}
        for line in lines:
            on = line.pop("on", None)
            days.setdefault(tuple(line.items()), set()).add(on)
        out = []
        for line, on in ((dict(key), sorted(filter(None, on))) for key, on in days.items()):
            if on:
                more = "s" if len(on) > 1 and line["name"].endswith(" day") else ""
                line = _line(line["mark"], line["name"] + more, f"{self._days(on)}.", line.get("figure", ""))
            out.append(line)
        return out

    def _days(self, on: list[date]) -> str:
        """'27 Dec', '26 and 27 Dec', '22 to 27 Dec': 3 days in a row or more are a range."""
        runs: list[list[date]] = []
        for day in on:
            if runs and (day - runs[-1][-1]).days == 1:
                runs[-1].append(day)
            else:
                runs.append([day])
        said = [(text, run[-1]) for run in runs for text in (
            [formatting.days(run[0], run[-1], self.today)] if len(run) > 2 else [self._day(d) for d in run])]
        months = {f" {formatting.days(day, day, self.today).partition(' ')[2]}" for _, day in said}
        month = months.pop() if len(months) == 1 else ""  # said once, at the end, when it is the same for all
        return lifts._joined([text.removesuffix(month) for text, _ in said]) + month

    @staticmethod
    def _few(lines: list[dict], most: int) -> list[dict]:
        """What waits for the person or was not written comes first, and what was there already last. Those there is no room for are
        named in one line."""
        lines = sorted(lines, key=lambda line: (NONE, NEW, SAME).index(line["mark"]))
        if len(lines) <= most:
            return lines
        rest = lines[most - 1:]
        return [*lines[:most - 1], _line(rest[0]["mark"], f"And {formatting.show(len(rest), 'count')} more",
                                         _named([line["name"] for line in rest]))]

    @staticmethod
    def _keys(row: dict) -> list[tuple]:
        return [(row["kind"], entry) for entry in row.get("ids") or [row.get("id")] if entry]

    def _held(self, rows: Iterable[dict]) -> dict:
        """{(kind, id): the entry as it stands}, a deleted one too."""
        ids: dict[str, set] = {}
        for kind, entry in (key for row in rows for key in self._keys(row)):
            ids.setdefault(kind, set()).add(entry)
        models = {**entries.entry_kinds(), "climb": fitness_store.ActivityClimb, day_facts.KIND: day_facts.Said, **happened.MODELS}
        return {(kind, e.id): e for kind, some in ids.items() if kind in models for e in self.s.scalars(
            select(models[kind]).where(models[kind].user_id == self.user.id, models[kind].id.in_(some)))}

    def _is_new(self, entry) -> bool:
        """Whether the call wrote it, or wrote into it."""
        return entry.deleted_at is None and entry.updated_at >= self.started_at

    def _quiet(self, text: str) -> bool:
        return subjects.quiet(text, self.unsaid)

    def _quietly(self, kind: str) -> str | None:
        """The figure an entry of this kind is, when the person never wants it brought up."""
        figure = ENTRY_OF.get(kind)
        return figure if figure in self.unsaid else None

    def _on(self, day: date) -> str:
        """The day of an entry in a tile's name, only when it is not today."""
        return "" if day >= self.today else f" on {self._day(day)}"

    def _day(self, day: date) -> str:
        """'26 Dec': a card has no room for the weekday."""
        return formatting.days(day, day, self.today)

    # ------------------------------------------------ what has no graph: 1 plain line

    def _refused(self) -> list[dict]:
        code, message = self.out["error"], self.out.get("message", "")
        if code == "ask_first" and (asked := self._asked()):
            return asked
        if code not in REFUSED:
            return [_line(NONE, MENDED, SAYS_WHY)]
        named = re.search(r"\d{4}-\d\d-\d\d", message)
        day = self._day(date.fromisoformat(named[0])) if named else "That day"
        # A call of several is written whole or not at all, so what was right in it is not in the record either.
        name = "Nothing" if message.startswith("items[") else "Not"
        return [_line(NONE, f"{name} {self.did}", REFUSED[code].format(day=day))]

    def _asked(self) -> list[dict]:
        """What waits for the person's yes, and why, in the answer's own words."""
        name = f"Not {self.did} yet"
        lines = [_line(NONE, name, f"{row['why']} Is it right?") for row in self.out.get("held") or ()]
        if kg := (self.out.get("change") or {}).get("kg"):
            quiet = self._quietly("bodyweight") is not None
            lines.append(_line(NONE, f"{name}: Body weight", "" if quiet else f"{self.out['message']} Is it right?",
                               "" if quiet else formatting.show(kg, "weigh_in", units=self.units)))
        return lines or ([_line(NONE, name, ASKS)] if self.out.get("error") else [])

    def _lines(self, row: dict, found: list) -> list[dict]:
        """The lines of one saved row. found: its entries, all of one kind."""
        if memory.is_context(row["kind"]):
            return [self._note(row)]
        if row.get("waiting"):
            if any(asked["what"] in row.get("summary", "") for asked in self.out.get("held") or ()):
                return []  # _asked says it, with why
            if self._quietly(row["kind"]):
                return [_line(NONE, "Not logged yet")]
            if row.get("note"):  # something was left out of it (items._lacks), which the answer names by its field, for an assistant
                return [_line(NONE, f"Not logged yet: {row['summary'].partition(': ')[0]}", ASKS)]
            return [_line(NONE, "Not logged yet", row.get("summary", ""))]
        if not found:
            return []
        name, words, figure = SAYS.get(row["kind"], _Card._of_food)(self, found)
        words = _whole(words)
        taped = rules.link_name(found[0].kind) if row["kind"] == measure.KIND else None
        kind_figure = self._quietly(row["kind"]) or (taped if taped in self.unsaid else None)
        if kind_figure:
            words, figure = "", ""
        on = {"on": found[0].date} if words == self._when(found[0]) else {}
        if self.did == "deleted":
            gone = self.out.get("deleted") is True
            return [_line(NONE, f"Deleted: {name}" if gone else f"Not deleted yet: {name}", words, figure)]
        if self.did == "changed":
            if not row.get("changed"):
                return [_line(SAME, f"Nothing to change: {name}", words, figure)]
            changed = {} if kind_figure else self._changes(row["kind"], found[0], figure)
            told, left = {column: self._sentence(*one, figure) for column, one in changed.items()}, self._left(row, found[0])
            change = " ".join(told.values()) or ("" if kind_figure else _whole(re.sub(r"(?:^|(?<=\. ))[a-z]", lambda found: found[0].upper(),
                subjects.without(row.get("summary", "").partition(" changed: ")[2], self.undrawn))))
            was = next((old for _, old, now in changed.values() if now == figure), "") if figure else ""
            pairs = tuple((f"{what} {now}".strip(), old) for what, old, now in changed.values() if not was or now != figure)
            drawn = {"was": was, "estimated": bool(figure) and bool(getattr(found[0], "estimated", False)),
                     "pairs": pairs, "left": self._left_words(left)} if changed else {}
            return [_line(NEW, f"Changed: {name}", " ".join(filter(None, (change or words, self._stands(left, told)))), figure)
                    | {key: value for key, value in drawn.items() if value}]
        if self.did == "logged" and (row.get("duplicate") or not any(map(self._is_new, found))):
            return [_line(SAME, f"Already logged: {name}", "" if on else words, figure) | on]
        return [_line(NEW, name if self.did == "logged" else f"{_capital(self.did)}: {name}", "" if on else words, figure) | on]

    def _changes(self, kind: str, entry, figure: str) -> dict[str, tuple[str, str, str]]:
        """{what was changed: (its name, "" for one that needs none, what it was, what it is)}, the CHANGES that matter most, from the version the change
        kept. Empty for a kind or a change with no such words: the answer's own then stand."""
        was = self._was(entry)
        pairs = self._sets_changed(entry, was.get("sets", [])) if kind == lifts.KIND else {
            column: self._pair(entry, column, was[column], getattr(entry, column)) for column in TOLD_BY.get(kind, ())
            if column in was and was[column] != getattr(entry, column)}
        said = {}
        for what, (old, now) in pairs.items():
            one = food.MACRO_WORDS.get(what, ""), old, now
            if FIGURE_OF.get(what) not in self.undrawn and not self._quiet(self._sentence(*one, figure)):
                said[what] = one
        return dict(itertools.islice(said.items(), CHANGES))

    @staticmethod
    def _sentence(name: str, old: str, now: str, figure: str) -> str:
        """One of them in a sentence. figure: the line's own, which is not said twice."""
        return _capital(f"{name or 'It'} was {old}." if old and now in ("", figure) else
                        f"{name} {now}".strip() + (f". It was {old}." if old else "."))

    def _pair(self, entry, column: str, *ends) -> tuple[str, str]:
        """What it was and what it is, each in words, "" for none."""
        quantity = "weigh_in" if column == "kg" else rules.NUMBER_QUANTITIES.get(column)
        if column == "value":
            return measurements.shown_pair(entry.kind, *ends)
        if quantity and None not in ends:
            old, now = common.pair(*ends, quantity, units=self.units)
        else:
            say = functools.partial(formatting.show, quantity=quantity, units=self.units) if quantity else (
                self._day) if column == "date" else str
            old, now = ("" if v is None else say(v) for v in ends)
        return old, now

    def _was(self, entry) -> dict:
        """An entry's values before the change this call made: the newest version it kept."""
        kept = common.newest_version(self.s, entry)
        return common.read_version(type(entry), kept) if kept else {}

    def _sets_changed(self, session, was: list) -> dict[str, tuple[str, str]]:
        """{a lift: its sets as they were and as they are, in words}, of each lift whose sets were changed."""
        rows = [common.version_sets(was), [lifts.set_row(x) for x in sorted(session.sets, key=lambda x: x.id)]]
        names = dict(self.s.execute(select(Exercise.id, Exercise.name).where(Exercise.id.in_({x[0] for some in rows for x in some}))).all())
        said = [{names[key]: lifts.sets_text([(names[key], *x[2:]) for x in some if x[0] == key], self.units)
                 for key in dict.fromkeys(x[0] for x in some)} for some in rows]
        out = {}
        for name in {**said[1], **said[0]}:
            old, now = (some.get(name, "") for some in said)
            if old != now:  # a lift is named once: by the line where it is the only one, else by its sets now, or as they were
                out[name] = (old.removeprefix(f"{name} ") if now else old, now.removeprefix(f"{name} ") if len(said[1]) == 1 else now)
        return out

    def _left(self, row: dict, entry) -> dict[str, dict]:
        """{its column: the dial} of each goal of today that a change of a food moved."""
        if row["kind"] != food.KIND or entry.date != self.today:
            return {}
        changed = {column for column, value in self._was(entry).items() if value != getattr(entry, column)}
        eaten, moved = food._day_rows(self.s, self.user.id, entry.date)
        day = food.day_numbers(self.user, eaten, moved, targets.held(self.s, self.user, self.today).on(entry.date))
        return {column: d for column, one in self._tracked(day, eaten).items()
                if (column in changed or "date" in changed) and "of" in (d := self._dial([], [], "today", *one))}

    @staticmethod
    def _left_words(dials: dict[str, dict]) -> str:
        """The same in one line: "Left today: 1,744 kcal and 63 g protein"."""
        out: dict[str, list[str]] = {}
        for d in dials.values():
            out.setdefault(_capital(d["says"].removeprefix(f"{d['unit']} ")), []).append(
                f"{d['left']} {d['unit']}{'' if d['unit'] == 'kcal' else ' ' + d['name'].lower()}")
        return ". ".join(f"{word} today: {lifts._joined(some)}" for word, some in out.items())

    @staticmethod
    def _stands(dials: dict[str, dict], told: dict) -> str:
        """The same in sentences. told: what the words before them say was changed."""
        if len(dials) == 1 and next(iter(dials)) in told:  # the words before it have named the figure
            return " ".join(f"{d['left']} {d['says'].removeprefix(d['unit'] + ' ')} today." for d in dials.values())
        return " ".join(f"{'' if d['unit'] == 'kcal' else d['name'] + ': '}{d['left']} {d['says']} today." for d in dials.values())

    def _note(self, row: dict) -> dict:
        """A note, with its words only where the person lets an assistant read them."""
        if row.get("saved") is False:
            return _line(NONE, "Note not kept", "Notes are off in Settings.")
        text = next((note.text for note in self.notes if note.id == row.get("id")), "")
        if self.did == "changed":  # the answer holds the note as it now stands, an ended one too
            now = row["after"]
            if not row.get("changed"):
                return _line(SAME, "Nothing to change: a note", _whole(now["text"]))
            return _line(NEW, "Note changed" if now["state"] == "active" else "Note ended", _whole(now["text"]))
        return _line(SAME, "Note kept already", _whole(text)) if row.get("duplicate") else _line(NEW, "Note kept", _whole(text))

    def _when(self, entry) -> str:
        return f"{self._day(entry.date)}."

    def _of_food(self, found: list) -> tuple[str, str, str]:
        one = len({e.meal for e in found}) == 1
        name = _capital(found[0].meal) if one else f"{formatting.show(len(found), 'count')} foods"
        if self.did != "logged":  # a change is of one food, and not of its meal
            name = found[0].description
        figure = "" if "food" in self.undrawn else formatting.show(sum(int(e.kcal) for e in found), "kcal")
        words = _named([e.description for e in found]) if self.did == "logged" else self._when(found[0])
        return name + self._on(found[0].date), words, figure

    def _of_lifts(self, found: list) -> tuple[str, str, str]:
        names = list(dict.fromkeys(x.exercise.name for x in found[0].sets))
        name = names[0] if len(names) == 1 else f"{formatting.show(len(names), 'count')} lifts"
        return name + self._on(found[0].date), f"{lifts.stored_text(found[0], self.units).removeprefix(f'{name} ')}.", ""

    def _of_cardio(self, found: list) -> tuple[str, str, str]:
        name, figure, said = self._ran(found[0])
        return name + self._on(found[0].date), said, figure

    def _of_weight(self, found: list) -> tuple[str, str, str]:
        return "Body weight", self._when(found[0]), formatting.show(found[0].kg, "weigh_in", units=self.units)

    def _of_measurement(self, found: list) -> tuple[str, str, str]:
        e, words = found[0], self._when(found[0])
        if e.kind in measure.ADDING:  # what adds up over a day has the day's total beside it, once it is another figure
            total = measure.day_of(self.s, self.user.id, e.kind, e.date)["value"]
            if total != e.value:
                words = f"{measurements.shown(e.kind, total)} in all on {words}"
        return measurements.kind_word(e.kind), words, measurements.shown(e.kind, e.value)

    def _of_climb(self, found: list) -> tuple[str, str, str]:
        entry = common.row_dict(found[0])
        words = ", ".join([*context_activity.tries_words(entry["attempts"]), context_activity.done_words(entry)])
        return "Climb" + self._on(found[0].date), f"{_capital(words)}.", entry["grade"]

    def _of_day(self, found: list) -> tuple[str, str, str]:
        clash = " ".join(day_facts.clashes(self.s, self.user.id, found[0].date, day_facts.part_of(found[0]), self.today))
        return _capital(shapes.shown(found[0].name, found[0].word)), clash or self._when(found[0]), ""

    def _of_happened(self, found: list) -> tuple[str, str, str]:
        e = found[0]
        dates = happened.dates(e, self.today) if e.shape == happened.EVENT else self._day(e.on_date)
        return happened.said(e), f"{_capital(dates)}.", ""

    # ------------------------------------------------ a line on its water

    def _trail(self, what: str, span: str, shown: list[tuple], every: Iterable[date], goal: dict | None = None,
               quantity: str = "") -> dict | None:
        """shown: [(day, place, name, figure)], the last one what was logged. every: all the days there is a point of, for where
        the record breaks off. goal: a goal's numbers, on the same measure as the places."""
        if self._quiet(what):
            return None
        ends = set(day_rules.breaks(every))
        (began, _, unit), stands = shown[0][3].partition(" "), shown[-1][3]
        out = {"says": f"{what} {span}", "reads": f"{began if stands.endswith(f' {unit}') else shown[0][3]} to {stands}",
               "points": [[day.isoformat(), place, name, figure] for day, place, name, figure in shown],
               "breaks": [i for i, (one, later) in enumerate(zip(shown, shown[1:])) if any(one[0] <= end < later[0] for end in ends)]}
        if goal is not None and goal.get("target_value") is not None:
            aim = formatting.show(goal["target_value"], quantity, units=self.units)
            out |= {"goal": goal["target_value"], "aim": f"Goal {aim}"}
        return out

    def _span(self, first: date, start: date, weeks: int) -> str:
        """How far back a line goes: its weeks, or since the first entry there is, when that is later."""
        return f"over {weeks} weeks" if first <= start else f"since {formatting.days(first, first, self.today)}"

    def _goals(self, history=None) -> list[dict]:
        """Every open goal as it stands today, once a card."""
        if not hasattr(self, "_open_goals"):
            self._open_goals = goals.open_numbers(self.s, self.user, self.today, history=history)
        return self._open_goals

    # ------------------------------------------------ lifts

    def _workouts(self, found: list) -> list[dict]:
        """A tile for each workout, of the sets this call put in it."""
        return [tile for session in found if (tile := self._workout(session))]

    def _new_sets(self, session) -> tuple[list, list]:
        """(the sets that are new, those that were there), as stored. There before: what the oldest version kept since the call
        began holds, and all of it for a session with none."""
        rows = sorted(session.sets, key=lambda x: x.id)
        if session.created_at >= self.started_at:
            return rows, []
        kept = fitness_store.Revision
        before = self.s.scalar(select(kept.before).where(
            kept.user_id == self.user.id, kept.kind == lifts.KIND, kept.entry_id == session.id,
            kept.created_at >= self.started_at).order_by(kept.id).limit(1))
        if before is None:
            return [], rows
        left, new, old = Counter(self._set_key(x) for x in common.version_sets(json.loads(before)["sets"])), [], []
        for x in rows:  # two sets alike are one of each: the earlier one is the one that was there
            key = self._set_key(lifts.set_row(x))
            (old if left[key] > 0 else new).append(x)
            left[key] -= 1
        return new, old

    @staticmethod
    def _set_key(items) -> tuple:
        """A set by its lift and its numbers, whatever its place among the others."""
        return (items[0], *items[2:6])

    def _workout(self, session) -> dict | None:
        new, old = self._new_sets(session)
        if not new:
            return None
        names = list(dict.fromkeys(x.exercise.name for x in new))
        history = lifts.once(self.s, self.user.id, self.today, names={*names, *goals.open_lifts(self.s, self.user)})
        by_lift = {name: [x for x in new if x.exercise.name == name] for name in names}
        on = metrics.on_or_before(session.date, self.today)
        told = {name: self._lift(name, by_lift[name], [x for x in old if x.exercise.name == name], session, history, on)
                for name in names}
        if len(names) == 1:
            return {"kind": "lift", "name": names[0] + self._on(on), **told[names[0]]}
        bests = [name for name in names if "best" in told[name]]
        rows = [{"name": name, "sets": told[name]["sets"], **({"best": True} if name in bests else {})} for name in names]
        return {"kind": "lift", "name": f"{formatting.show(len(names), 'count')} lifts{self._on(on)}", "rows": rows,
                **({"best": f"New best: {lifts._joined(bests)}"} if bests else {})}

    def _lift(self, name: str, new: list, old: list, session, history, on: date) -> dict:
        """The tile of one lift, less its name: its sets, what they are of its record, and its line once it has one."""
        sets = self._blocks(name, self._whole(name, new, session), history, on)
        out, notes = {"figure": sets.pop("figure"), "sets": sets}, []
        hit = self._best(name, new, old, session, history)
        if hit is not None:
            best, was = re.split(r", (?:up|down) from ", lifts.shown_best(hit, self.units)["text"].removeprefix(f"{name} "))
            out["best"], what = f"New best: {best}", lifts.BEST_LABELS[hit["kind"]]
            day = self._beaten(name, hit, session, history)
            out["rise"] = {"what": _capital(what), "now": best.removeprefix(f"{what} "),
                           "was": was + (f" on {self._day(day)}" if day else "")}
        elif history["logged"].get(name) == 1 and not old:
            notes.append("Your first one logged.")
        reached = [g["label"] for g in self._goals(history) if g["exercise"] == name and g["status"] == "reached"] if on == self.today else []
        notes += [f"Goal reached: {label}." for label in reached]
        trail = self._strength(name, history, on, hit is not None or bool(reached))
        kept = subjects.without(" ".join(notes), self.unsaid)
        return {**out, **({"note": kept} if kept else {}), **({"trail": trail} if trail else {})}

    def _best(self, name: str, new: list, old: list, session, history) -> dict | None:
        """The best these sets set, the lift's own measure first: one that this session holds, that its sets from before do not,
        and that no later session has beaten."""
        hits = history["bests"].get(name, [])
        latest = {lifts.best_key(hit): hit for hit in hits}  # in the one order, so the last of each stands
        mine = [hit for hit in latest.values() if hit["session_id"] == session.id]
        if not mine or not old:
            return next(iter(mine), None)
        prior = [x for _, _, sets in self._before(name, session, history) for x in sets]
        was = {lifts.best_key(hit): hit["value"] for hit in metrics.prs(
            prior, [lifts.set_row(x)[2:6] for x in old], lifts.best_kind(name))}
        return next((hit for hit in mine if hit["value"] > was.get(lifts.best_key(hit), float("-inf"))), None)

    @staticmethod
    def _before(name: str, session, history) -> list[tuple]:
        """A lift's sets of every session before one, as History.sets has them."""
        ids = [t.id for t in history["sessions"] if any(x.exercise.name == name for x in t.sets)]
        return history.sets[name][:ids.index(session.id)]

    def _beaten(self, name: str, hit: dict, session, history) -> date | None:
        """The first day that what a best beat was done."""
        figure, place = BEATEN[hit["kind"]]
        at, column = place if place and hit.get(place[0]) is not None else (None, 0)
        return next((on for on, _, sets in self._before(name, session, history) for x in sets
                     if figure(*x) == hit["previous"] and (at is None or x[column] == hit[at])), None)

    def _measured(self, name: str, history, on: date) -> tuple[dict, str, Callable[[float], str]]:
        """A lift's figure a day (lifts.by_day) up to a day, its name, and how one of them is written."""
        held = lifts.by_day(history, name, on - timedelta(weeks=LIFT_WEEKS), on)
        quantity = page_reads.MEASURE_QUANTITY[held["measure"]]

        def said(value: float) -> str:
            text = formatting.show(value, quantity, units=self.units)
            return f"{text} {formatting.counted(text, 'reps')}" if quantity == "reps" else text
        return held, _capital(page_reads.MEASURE_WORDS[held["measure"]]), said

    def _strength(self, name: str, history, on: date, passed: bool) -> dict | None:
        held, what, said = self._measured(name, history, on)
        days = held["days"]
        if len(days) < POINTS or on not in days:
            return None
        way, every = 1 if held["better"] == "up" else -1, [row[0] for row in history.sets[name]]
        goal = next((g for g in self._goals(history) if g["kind"] == held["measure"].replace("estimated_max", "lift")
                     and g["exercise"] == name), None)
        trail = self._trail(what, self._span(min(every), on - timedelta(weeks=LIFT_WEEKS), LIFT_WEEKS), [
            (day, way * value, formatting.days(day, day, self.today), said(value))
            for day, value in days.items()], every, goal, "estimated_max")
        return trail and {**trail, "passed": passed}

    def _whole(self, name: str, new: list, session) -> list[dict]:
        """The sets that hold what is new, as lifts.whole_sets has them, each part with its stored row: a drop added to a set
        that was there is shown with its set."""
        rows = sorted((x for x in session.sets if x.exercise.name == name), key=lambda x: x.id)
        return [one for one in sets_of(rows, self.units) if any(part["row"] in new for part in one["parts"])]

    def _blocks(self, name: str, sets: list[dict], history, on: date) -> dict:
        """Its sets as they are drawn, with the lift's figure for a touch."""
        held, what, said = self._measured(name, history, on)
        tells = {"says": [what, said(held["days"][on])]} if on in held["days"] and not self._quiet(what) else {}
        return {**drawn_sets(name, sets, self.units, self.unsaid), **tells}

    # ------------------------------------------------ cardio

    def _ran(self, entry) -> tuple[str, str, str]:
        """(the activity, how far in what time, the rest of what the answer says of it)."""
        time = formatting.show(entry.minutes, "session_time")
        far = formatting.show(entry.distance_km, "km", units=self.units) if entry.distance_km else ""
        parts = [part.removeprefix(f"{far}, ") for part in cardio.summary_parts(entry, self.today, self.units)[1:]]
        said = " ".join(f"{_capital(part)}." for part in parts if not subjects.quiet(part, self.undrawn))
        return entry.exercise.name, f"{far} in {time}" if far else time, said

    def _runs(self, found: list) -> list[dict]:
        """A tile an activity, its line ending on the last of those logged."""
        return [self._run([e for e in found if e.exercise_id == activity]) for activity in dict.fromkeys(e.exercise_id for e in found)]

    def _run(self, found: list) -> dict:
        entry = max(found, key=lambda e: metrics.order_key(e.date, e.id, self.today))
        name, figure, said = self._ran(entry)
        every = cardio.sessions_of(self.s, self.user, entry.exercise, self.today)[::-1]
        first, upto = len(every) == len(found), every[:[e.id for e in every].index(entry.id) + 1]
        alike = [e for e in upto if bool(e.distance_km) == bool(entry.distance_km)]  # a pace is no time: one measure on a line
        shown, mile = alike[-LAST:], formatting.MI if self.units.distance == "mi" else 1
        trail = None
        if len(shown) >= POINTS:
            word, points = formatting.unit_word("distance", self.units), []
            for e in shown:
                on, day = metrics.on_or_before(e.date, self.today), formatting.days(e.date, e.date, self.today)
                if e.distance_km:  # up is faster
                    points.append((on, -e.minutes / e.distance_km, f"{day}, {formatting.show(e.distance_km, 'km', units=self.units)}",
                                   f"{metrics.pace(e.distance_km / mile, e.minutes)} per {word}"))
                else:
                    points.append((on, e.minutes, f"{day}, {name.lower()}", formatting.show(e.minutes, "session_time")))
            trail = self._trail("Pace" if entry.distance_km else "Time", f"over the last {formatting.show(len(shown), 'count')} sessions", points,
                                [metrics.on_or_before(e.date, self.today) for e in upto])
        more = [f"The last of {formatting.show(len(found), 'count')} logged."] if len(found) > 1 else []
        note = " ".join([said, *more, *(["Your first one logged."] if first and len(found) == 1 else [])]).strip()
        return {"kind": "run", "name": name + self._on(entry.date), "figure": figure, **({"note": note} if note else {}),
                **({"trail": trail} if trail else {})}

    # ------------------------------------------------ body weight

    def _weight(self, found: list) -> list[dict]:
        """One tile: the last of the weigh-ins logged, on the line of the weigh-ins themselves (body.line)."""
        entry = max(found, key=lambda e: body.reading_order(e, self.today))
        on = metrics.on_or_before(entry.date, self.today)
        every = [(row.date, row.kg) for row in body.weigh_ins(self.s, self.user.id, self.today)]
        weighed = [day for d, _ in every if (day := metrics.on_or_before(d, self.today)) <= on]
        start, notes, out = on - timedelta(weeks=WEIGHT_WEEKS) + timedelta(days=1), [], {}
        goal = next((g for g in self._goals() if g["kind"] == "bodyweight"), None)
        if goal is not None and on == self.today:  # what the goal is stands at its line
            if goal["status"] != "reached":
                notes.append(f"{glance.left({**goal, 'latest': entry.kg}, self.units)}{page_reads.by_day(goal, self.today)}.")
            if goal.get("status") in TOLD:
                out["best"] = _capital(goal["status"])
        if len(every) == len(found) == 1:
            notes.append("Your first one logged.")
        shown = [(p.first, p.kg, formatting.days(p.first, p.first, self.today), formatting.show(p.kg, "weigh_in", units=self.units))
                 for p in body.line(every, self.today, start, on).points]
        if len(shown) >= POINTS:
            out["trail"] = self._trail("Weigh-ins", self._span(min(weighed), start, WEIGHT_WEEKS), shown, weighed, goal,
                                       "bodyweight_derived")
            if out["trail"] and "best" in out and goal["status"] == "reached":
                out["trail"]["passed"] = True
        return [{"kind": "weight", "name": "Body weight" + self._on(on),
                 "figure": formatting.show(entry.kg, "weigh_in", units=self.units), **({"note": " ".join(notes)} if notes else {}), **out}]

    # ------------------------------------------------ food

    def _foods(self, found: list) -> list[dict]:
        """A tile a day of food."""
        return [self._day_of_food(on, {e.id for e in found if e.date == on}) for on in dict.fromkeys(e.date for e in found)]

    def _day_of_food(self, on: date, new: set[int]) -> dict:
        eaten, moved = food._day_rows(self.s, self.user.id, on)
        day = food.day_numbers(self.user, eaten, moved, targets.held(self.s, self.user, self.today).on(on))
        return self._food_tile(on, [e for e in eaten if e.id in new], eaten, day)

    def _food_tile(self, on: date, mine: list, eaten: list, day: dict) -> dict:
        """mine: what was just logged, of all that was eaten that day."""
        # The meals of the day in their order, those of before and then these: what every dial is made of.
        meals = [(_capital(meal) if part is not mine else f"This {meal}", rows)
                 for part in ([e for e in eaten if e not in mine], mine)
                 for meal in rules.MEALS if (rows := [e for e in part if e.meal == meal])]
        when, held = "today" if on >= self.today else "that day", self._tracked(day, eaten)
        tracked = list(held.values())
        dials = [self._dial(meals, mine, when, *one) for one in tracked]
        name = _capital(mine[0].meal) if len({e.meal for e in mine}) == 1 else f"{formatting.show(len({e.meal for e in mine}), 'count')} meals"
        note = _named([e.description for e in mine])
        figure, first = {}, next(iter(held), None)
        if first == "kcal" or first and self.look.leads != STANDARD.leads:  # a figure other than the calories is large only for who chose so
            (what, _, value, said, *_), known = held[first], [e for e in mine if held[first][2](e) is not None]
            unknown = len(mine) - len(known)
            if known:
                figure = {"figure": said(rules.keep(sum(map(value, known)), 1)) + ("" if first == "kcal" else f" {what.lower()}")}
            if any(_guessed(e, first) for e in known):
                note += " Estimated."
            if unknown:
                note += f" {what} not logged for {formatting.show(unknown, 'count')} food{'' if unknown == 1 else 's'}."
        marked = "kcal" if "kcal" in held or first is None else first  # the figure a food's mark is of: one the card draws
        foods = [[[e.description, self._much(e, marked), *(said(value(e)) for _, _, value, said, *_ in tracked)]
                  for e in rows] for _, rows in meals]
        return {"kind": "food", "name": name + self._on(on), **figure, "note": note,
                "when": when, **({"dials": dials, "foods": foods} if dials else {})}

    def _much(self, e, marked: str) -> str:
        """How much of a food was eaten, as it was said, and whether its figure in the column marked is an estimate."""
        label = e.saved_food.serving_label if e.saved_food_id is not None and e.saved_food else "serving"
        much = e.portion or (formatting.show(e.grams, "grams") if e.grams else
                             f"{formatting.show(e.servings, 'servings')} × {label}" if e.servings else "amount not logged")
        return much + (", estimated" if _guessed(e, marked) else "")

    def _tracked(self, day: dict, eaten: list) -> dict[str, tuple]:
        """What the person tracks, by its column: (name, unit, an entry's value, its words, the day's total, the goal, whether it is one to stay under, what is left,
        the foods with none). Calories, which every food has. Protein, carbs and fat with a goal for the day, and without one when the grams of a
        food of that day are the person's own: an assistant sends its estimate of them for everybody, and a USDA food has all 3."""
        out = {}
        if "food" not in self.undrawn:
            out["kcal"] = ("Calories", "kcal", lambda e: int(e.kcal), lambda v: formatting.show(v, "kcal"), day["total_kcal"],
                           day["target_kcal"], _under("food"), day["remaining_kcal"], 0)
        for column, key in food.MACRO_NAMES.items():
            held = (day.get("macros") or {}).get(key)
            if held is None or key in self.undrawn or held["target_g"] is None and not any(
                    getattr(e, column) is not None and e.source != "usda" and not e.macros_estimated for e in eaten):
                continue
            out[column] = (food.MACRO_WORDS[column], "g", lambda e, column=column: getattr(e, column),
                           lambda v: "not logged" if v is None else formatting.show(v, "grams"), held["g"] or 0, held["target_g"],
                           _under(key), held["left_g"], held["entries_without"])
        return {column: out[column] for column in (COLUMN_OF[word] for word in self.look.order) if column in out}

    @staticmethod
    def _dial(meals: list, mine: list, when: str, name: str, unit: str, value: Callable, said: Callable, now, goal, under: bool,
              left, without: int) -> dict:
        """One thing the person tracks, over the day. With foods nobody knows it of, what is left is the most it can be."""
        def total(rows) -> float | None:
            known = [v for e in rows if (v := value(e)) is not None]
            return rules.keep(sum(known), 1) if known else None

        def number(v) -> str:
            return said(v).removesuffix(f" {unit}")
        parts = [[0, meal, "", "not logged"] if (v := total(rows)) is None else [v, meal, number(v)] for meal, rows in meals]
        out = {"name": name, "unit": unit, "now": now, "add": total(mine) or 0, "parts": parts}
        if goal is None:
            return {**out, "left": number(now), "says": f"{unit} so far" if without else unit}
        over, room = left < 0, number(abs(left))
        words = ("over at least" if without else "over") if over else ("left at most" if without else "left")
        parts.append([max(0, left), "Over the goal" if over else f"Left {when}", room])
        return {**out, "of": goal, "under": under, "left": room, "says": f"{unit} {words}", "whole": said(goal)}


def _guessed(e, column: str) -> bool:
    """Whether an entry's figure is the assistant's estimate."""
    return bool(e.estimated if column == "kcal" else e.macros_estimated)


def _under(thing: str) -> bool:
    return targets.OF[thing].side == "or less"


# The kinds with a graph, and how each is drawn from its new entries. Any other kind is a line.
GRAPHS: dict[str, Callable[[_Card, list], list[dict]]] = {
    lifts.KIND: _Card._workouts, food.KIND: _Card._foods, cardio.KIND: _Card._runs, "bodyweight": _Card._weight}
# How an entry of each kind is said in a line: (name, words, figure).
SAYS: dict[str, Callable[[_Card, list], tuple[str, str, str]]] = {
    lifts.KIND: _Card._of_lifts, food.KIND: _Card._of_food, cardio.KIND: _Card._of_cardio, "bodyweight": _Card._of_weight,
    "measurement": _Card._of_measurement, "climb": _Card._of_climb, day_facts.KIND: _Card._of_day,
    **dict.fromkeys(happened.MODELS, _Card._of_happened)}
