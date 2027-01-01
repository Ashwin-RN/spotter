"""What the logging card draws: the figures of what was just logged, beside the answer and never in it.

of(user_id, function, out, started_at)
    out: the finished answer of a write. started_at: when its call began (db.utcnow()), whose day is today for all of the card: midnight
    can fall between an answer and its card. So it is for the card of every answer (mcp_server.CARDS).
    Returns {"card": {parts, lines[, look]}} by its places (places.py, and docs/contracts/card-says.md for what stands where), or None
    when the figures cannot be read: the entry is saved by then and the words go out as they are, so nothing here may fail an answer.
    look: of a person with a look of their own (app/look.py). NOTHING where there is nothing to draw, and for a person who wants no
    card after a log.
example(user_id, function, out, started_at)
    the same of set_look's answer: a made-up meal and a made-up lift in the look it speaks of, a part each. A look in the person's own
    words is seen on other kinds of card too before their yes: steps, [{name, parts}], the first of them those 2 parts, and none of a
    figure the person never wants brought up.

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

from app import calllog, chance, day_rules, db, details, fitness_store, formatting, lifting, measure_store, metrics, rules, shapes, users, whole
from app.look import STANDARD, Look, figure_of
from app.models import Exercise, User
from app.services import (
    amounts, body, cardio, common, context_activity, day_facts, entries, food, goals, happened, lifts, looks, measure, measurements, memory,
    places, subjects, taken, targets, things,
)
from app.services.bears_on import ENTRY_OF
from app.thing_store import Tally

log_ = logging.getLogger("spotter.cards")

NEW, SAME, NONE = "new", "same", "none"
NOTHING = {"nothing": True}  # in place of the figures: the app opens a card's frame before there is an answer, so an answer has to say that it draws none
COLUMN_OF = places.COLUMN_OF
FIGURE_OF = {column: figure_of(word) for word, column in COLUMN_OF.items()}  # and a column's figure, by the name a limit has for it
# The example of a look, made up. Its goals stand in for those the person has, so it counts what their own card does.
EXAMPLE_FOOD = (("breakfast", "Oats and milk", "1 bowl", 490, (20, 70, 13)), ("lunch", "Lentil soup", "1 bowl", 233, (10, 38, 5)),
                ("dinner", "Salmon", "1 fillet", 312, (30, 0, 20)), ("dinner", "Potatoes", "1 plate", 280, (7, 58, 1)))
EXAMPLE_GOALS = {"calorie_target_kcal": 2000, "protein_target_g": 120, "carbs_target_g": 230, "fat_target_g": 70}
EXAMPLE_LIFT, EXAMPLE_REPS = {"kg": 80, "lb": 175}, 8
EXAMPLE_LIMIT = {"calorie_target_kcal": 1000}  # what that day is past, whatever goals the person has
EXAMPLE_WEIGHTS, EXAMPLE_GOAL = (79.6, 79.4, 79.5, 79.1, 79.2, 78.9, 79.0, 78.6), 77  # kg, every third day up to today
LIFT_WEEKS, WEIGHT_WEEKS, LAST = 12, 4, 12  # how far back a lift's line goes, a weight's, and how many runs a pace's has
POINTS = places.POINTS
NAMED = 4  # foods named in a note
BESIDE, ALONE = 4, 12  # the most lines under a graph, and on a card with none
# What a person reads when a write is refused for something that is theirs to settle, or to wait for, by the refusal's code.
# {day}: the first day the message names. Any other refusal is of how the assistant wrote the call. It mends most of those by
# itself, and then a card of what went in stands under this one. Nobody knows here whether it will, so MENDED and SAYS_WHY speak of this
# one try alone: a call is saved whole or not at all, so they hold with no card after it too. log.js says the same where it has no figures.
REFUSED = {"date_in_future": "{day} is still to come.", "date_too_old": "{day} is more than 2 years ago.",
           "too_many_writes": "Too much was sent in a few minutes. Wait a little, then send it again.",
           "database_unavailable": "Spotter could not be reached. Try again in a minute."}
MENDED, SAYS_WHY = "One entry was not logged", "Nothing from it was saved."
ASKS = "The chat asks about it first."
FILL_IN = "The product's name or label would fill it in"  # what to do about an amount that nobody knows
AGAIN = {"date_in_future": "Send it again with a day up to today", "date_too_old": "Send it again with a later day"}  # what to do about it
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
            look = looks.worn(s, user_id)
            card = _Card(s, user, function, out, started_at, look).drawn() if look.draws("log") else None
            return {"card": worded(card)} if card else NOTHING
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
            return None if user is None else {"card": worded(_Card(s, user, function, out, started_at, looks.told(s, user_id, out)).example())}
    except Exception as error:  # noqa: BLE001 - the words say the look too
        log_.error("An example card could not be worked out: %s.", calllog.crash_text(error))
        return None


def kinds() -> dict[str, type]:
    """{kind: its model} of every entry a line is made of."""
    return {**entries.entry_kinds(), "climb": fitness_store.ActivityClimb, day_facts.KIND: day_facts.Said, **happened.MODELS, taken.KIND: Tally}


def _line(mark: str, name: str, words: str = "", figure: str = "") -> dict:
    return {"mark": mark, "name": name, **({"words": words} if words else {}), **({"figure": figure} if figure else {})}


def worded(card):
    """The words of a card as they stand on it: by stops, and with no full stop at the end of a line, which has its own. Its look is no words."""
    if isinstance(card, dict):
        return {key: value if key == "look" else worded(value) for key, value in card.items()}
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


def _on(name: str, units, row) -> str:
    """What a set was done with, "80 kg", "20 kg help", or "" for no weight."""
    return re.sub(r"^(?:at|with) ", "", lifts._set_words(name, *lifts.set_row(row)[2:6], units)[1] or "")


def _done(name: str, units, row) -> str:
    return lifts._set_words(name, *lifts.set_row(row)[2:6], units)[0]


def _done_whole(name: str, units, row) -> str:
    """The same by itself: reps are a bare number in a block, and have their word anywhere else."""
    number, side = re.fullmatch(r"(.*?)( a side)?", _done(name, units, row)).groups()
    return number + (f" {formatting.counted(number, 'reps')}" if row.time_s is None and row.distance_m is None else "") + (side or "")


def _top(name: str, sets: list[dict], units) -> tuple:
    """(the set that says the most, how one is said, how large it is, whether by its weight): by the reps, seconds or metres where no set
    has a weight."""
    every = [part["row"] for one in sets for part in one["parts"]]
    weighed = any(_on(name, units, row) for row in every)
    say = functools.partial(_on if weighed else _done_whole, name, units)

    def size(row) -> float:
        return (row.weight_kg or 0) if weighed else row.reps or row.time_s or row.distance_m or 0
    return max(every, key=size), say, size, weighed


def top_figure(name: str, sets: list[dict], units) -> dict:
    """The same as a card's figure: "80 kg", "9 reps"."""
    top, say, size, weighed = _top(name, sets, units)
    if weighed:
        return places.done(formatting.shown_number(size(top), "weight_kg", units=units), formatting.unit_word("weight", units), say(top) or "no help")
    unit = "reps" if top.time_s is None and top.distance_m is None else "s" if top.distance_m is None else "m"
    return places.done(size(top), unit, say(top))


def placed_sets(id_: str, name: str, sets: list[dict], units, unsaid=frozenset(), todo: bool = False) -> dict:
    """Some sets of one lift as a row of a picture: {id, name, figure, text, blocks}, from drawn_sets. todo: whether they are still to do."""
    drawn, blocks = drawn_sets(name, sets, units, unsaid), []
    for one, block, under in zip(sets, drawn["blocks"], drawn["under"]):
        rows = [part["row"] for part in one["parts"]]
        first = under[0] or (_on(name, units, rows[0]) if any(under) else "")  # a drop steps down from something
        plain = isinstance(block, str)
        blocks.append({"words": block if plain else block["parts"][0][0], "weight": rows[0].weight_kg or 0, "todo": todo,
                       "under": ", ".join(filter(None, (first, *under[1:]))),
                       **({} if plain else {"says": block["says"], "steps": block["parts"]})})
    return {"id": id_, "name": places.cut(name), "figure": drawn["figure"], "text": drawn["text"], "blocks": blocks}


def drawn_sets(name: str, sets: list[dict], units, unsaid=frozenset()) -> dict:
    """Some sets of one lift as they are done and said: {figure, text, blocks, under}. sets: lifts.whole_sets', each part with its stored row.

    figure: what was done, "72.5 kg", or "up to 75 kg" where the sets differ. Of a lift with no weight it is the reps, the seconds or
    the metres. A drop goes on from its set, so it is no other set. text: all of them in one line, for who hears the card. blocks: a
    word a set, what was done in it. A set that went on, or one that more was said of, is {says, parts [[word, weight]]}: the set in
    one line, and each part with where its height comes from.
    under: the weights that stand under each block, one a part: each set's own where they differ, and each drop's. "" for none."""
    on, done = functools.partial(_on, name, units), functools.partial(_done, name, units)
    rows = [[part["row"] for part in one["parts"]] for one in sets]
    firsts = [some[0] for some in rows]
    top, say, size, weighed = _top(name, sets, units)
    said = {say(row) for row in firsts}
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
    return {"figure": figure, "blocks": blocks, "under": [under(some) for some in rows],
            "text": subjects.without(lifts.sets_text([(name, *lifts.set_row(part["row"])[2:6], lifts.only_part(part.get("details")))
                                                      for one in sets for part in one["parts"]], units).removeprefix(f"{name} "), unsaid)}


def sets_of(rows: list, units) -> list[dict]:
    """A session's stored sets of one lift as drawn_sets takes them."""
    return lifts.whole_sets([{**given, "row": x} for x, given in zip(rows, lifts.set_dicts(rows))], units)


class _Card:
    """One answer's card, with the day, the units and the unsaid figures it is worked out in."""

    def __init__(self, s, user, function: str, out: dict, started_at: datetime, look: Look = STANDARD, today: date | None = None):
        self.s, self.user, self.out, self.started_at, self.look = s, user, out, started_at, look
        self.did = VERBS.get(function, "logged")
        self.today, self.units = today or users.today_for(user, started_at), users.units_for(user)
        self.notes = memory.shared(s, user.id, self.today)
        self.unsaid = memory.unsaid_of(self.notes)  # said in no word and drawn in no graph
        self.undrawn = self.unsaid | look.unsaid  # a look is of the figures alone: a food named Protein Bar keeps its name
        self.told: list[dict] = []  # what a line says as figures (_tell), by the place it has under "of", which goes no further than here

    # ------------------------------------------------ the whole card

    def drawn(self) -> dict | None:
        """One message is one card, or None for nothing to draw."""
        if "error" in self.out:
            return self._placed(self._refused(), [], [])
        rows = [row for row in self.out.get("results") or [self.out] if row.get("kind")]
        lines = [self._note(self.out)] if not rows and "saved" in self.out else []  # a note's answer while an assistant may not read notes: only that it is kept
        held = self._held(rows)
        return self._placed(lines, rows, [[held[key] for key in self._keys(row) if key in held] for row in rows])

    def _looks(self) -> dict:
        """What the page is handed of the person's look, and nothing for the standard one."""
        sent = self.look.sent()
        return {"look": sent} if sent else {}

    def example(self) -> dict:
        """The meal goes the way a real one does, against the goals this person has, so it shows what they will see."""
        kept = targets.held(self.s, self.user, self.today).on(self.today)
        eaten = [fitness_store.FoodLog(meal=meal, description=what, portion=much, kcal=kcal, source="you_said", macros_estimated=True,
                                       **dict(zip(rules.MACROS, grams))) for meal, what, much, kcal, grams in EXAMPLE_FOOD]
        mine, before = [e for e in eaten if e.meal == "dinner"], [e for e in eaten if e.meal != "dinner"]

        def meal(goals: dict) -> dict:
            aims = targets.as_aims(goals, kept.up, kept.words, kept.every)
            return self._meal(self.today, mine, places.of_food(before, mine, food.day_numbers(self.user, eaten, [], aims), self.look, self.undrawn, ""))
        named = lambda *parts: [{**part, "name": f"Example: {part['name']}"} for part in parts]
        parts = named(meal({column: None if value is None else EXAMPLE_GOALS.get(column) for column, value in kept.items()}), self._example_lift())
        if not self.look.own:
            return {"parts": parts, "lines": [], **self._looks()}
        steps = [("Meal and lift", parts), *([("Past a limit", named(meal(dict.fromkeys(kept) | EXAMPLE_LIMIT)))] if FIGURE_OF["kcal"] not in self.undrawn else []),
                 *([("Weight", named(self._example_weight()))] if self._quietly("bodyweight") is None else [])]
        return {"parts": parts, "lines": [], "steps": [{"name": name, "parts": of} for name, of in steps], **self._looks()}

    def _example_weight(self) -> dict:
        say = lambda kg: formatting.show(kg, "weigh_in", units=self.units)
        days = [self.today - timedelta(days=3 * back) for back in reversed(range(len(EXAMPLE_WEIGHTS)))]
        points = [[day.isoformat(), kg, say(kg), self._day(day)] for day, kg in zip(days, EXAMPLE_WEIGHTS)]
        line = places.line(points, chance.small("weight", EXAMPLE_WEIGHTS[-1]), (), {"number": EXAMPLE_GOAL, "words": say(EXAMPLE_GOAL)})
        return places.part("weight", "Body weight", self._kg(EXAMPLE_WEIGHTS[-1]), [{"kind": "before", "words": f"{points[-2][2]} on {points[-2][3]}"}],
                           [{"kind": "goal", "words": f"{say(EXAMPLE_WEIGHTS[-1] - EXAMPLE_GOAL)} to go"}], {"kind": "line", "lines": [line]})

    def _example_lift(self) -> dict:
        last = EXAMPLE_LIFT[self.units.weight]
        kg = last * formatting.LB if self.units.weight == "lb" else last
        load, best = formatting.show(kg, "weight_kg", units=self.units), formatting.show(metrics.epley(kg, EXAMPLE_REPS), "estimated_max", units=self.units)
        row = {"id": "lift:bench-press", "name": "Bench Press", "figure": load, "text": f"3 × {EXAMPLE_REPS} at {load}",
               "blocks": [{"words": str(EXAMPLE_REPS), "weight": kg, "under": "", "todo": False}] * 3}
        return places.part(row["id"], row["name"], places.done(last, formatting.unit_word("weight", self.units), load), (), (),
                           places.sets([row]), f"New best: estimated max {best}", True)

    def _by_days(self, lines: list[dict]) -> list[dict]:
        """Lines that say the same of different days are one line with all of them. A line that says no more than its day has it
        under "on", which goes no further than here."""
        days: dict[tuple, set] = {}
        of: dict[tuple, dict] = {}
        for line in lines:
            key = tuple((name, value) for name, value in line.items() if name not in ("on", "of"))
            days.setdefault(key, set()).add(line.get("on"))
            of.setdefault(key, {"of": line["of"]} if "of" in line else {})
        out = []
        for line, on, told in ((dict(key), sorted(filter(None, on)), of[key]) for key, on in days.items()):
            if on:
                more = "s" if len(on) > 1 and line["name"].endswith(" day") else ""
                line = _line(line["mark"], line["name"] + more, f"{self._days(on)}.", line.get("figure", ""))
            out.append(line | told)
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
        month = months.pop() if len(months) == 1 else ""  # said once, at the end, when each of them ends with it
        if not all(text.endswith(month) for text, _ in said):
            month = ""
        return formatting.joined([text.removesuffix(month) for text, _ in said]) + month

    def _few(self, lines: list[dict], most: int) -> list[dict]:
        """What waits for the person or was not written comes first, and what was there already last. Those there is no room for are
        in one line, each by its name and figure."""
        lines = sorted(lines, key=lambda line: (NONE, NEW, SAME).index(line["mark"]))
        if len(lines) <= most:
            return lines
        rest = lines[most - 1:]
        return [*lines[:most - 1], _line(rest[0]["mark"], f"And {formatting.show(len(rest), 'count')} more",
                                         f"{places.listed([self._in_a_list(line) for line in rest])}.")]

    def _in_a_list(self, line: dict) -> str:
        told = self.told[line["of"]] if "of" in line else {}
        figure = whole.listed(told["figure"]) if "figure" in told else {"words": line.get("figure")}
        return whole.named(line["name"], figure, told.get("sign", ""))

    @staticmethod
    def _keys(row: dict) -> list[tuple]:
        return [(row["kind"], entry) for entry in row.get("ids") or [row.get("id")] if entry]

    def _held(self, rows: Iterable[dict]) -> dict:
        """{(kind, id): the entry as it stands}, a deleted one too."""
        ids: dict[str, set] = {}
        for kind, entry in (key for row in rows for key in self._keys(row)):
            ids.setdefault(kind, set()).add(entry)
        models = kinds()
        return {(kind, e.id): e for kind, some in ids.items() if kind in models for e in self.s.scalars(
            select(models[kind]).where(models[kind].user_id == self.user.id, models[kind].id.in_(some)))}

    def _is_new(self, entry) -> bool:
        """Whether the call wrote it, or wrote into it."""
        return entry.deleted_at is None and entry.updated_at >= self.started_at

    def _quiet(self, text: str) -> bool:
        return subjects.quiet(text, self.unsaid)

    def _quietly(self, kind: str, found: list = ()) -> str | None:
        """The figure that some entries of a kind are, when the person never wants it brought up. A meal is none: it holds several, and
        each of those is left off by itself."""
        figure = self._thing_of(kind, found)
        return figure if figure in self.unsaid else None

    @staticmethod
    def _thing_of(kind: str, found: list) -> str | None:
        """The figure that entries of a kind are, by the name a limit and a look have for it."""
        return rules.link_name(found[0].kind) if kind == measure.KIND and found else ENTRY_OF.get(kind)

    def _on(self, day: date) -> str:
        """The day of an entry in a line's name, only when it is not today."""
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
        kind_figure = self._quietly(row["kind"], found)
        if kind_figure:
            words, figure = "", ""
        on = {"on": found[0].date} if words == self._when(found[0]) else {}
        told = self._tell(row, found, bool(kind_figure))
        return [line | {"of": told} for line in self._of_row(row, found, name, words, figure, on, bool(kind_figure))]

    def _of_row(self, row: dict, found: list, name: str, words: str, figure: str, on: dict, kind_figure: bool) -> list[dict]:
        if self.did == "changed":
            if not row.get("changed"):
                return [_line(SAME, f"Nothing to change: {name}", words, figure)]
            changed = {} if kind_figure else self._changes(row["kind"], found[0], figure)
            change = " ".join(self._sentence(*one, figure) for one in changed.values()) or ("" if kind_figure else _whole(
                re.sub(r"(?:^|(?<=\. ))[a-z]", lambda found: found[0].upper(), subjects.without(row.get("summary", "").partition(" changed: ")[2], self.undrawn))))
            return [_line(NEW, f"Changed: {name}", change or words, figure)]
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

    def _note(self, row: dict) -> dict:
        """A note, with its words only where the person lets an assistant read them. typed: they are the person's, and no sentence of
        Spotter's. It goes no further than here."""
        if row.get("saved") is False:
            return _line(NONE, "Note not kept", "Notes are off in Settings.")
        return {**self._note_line(row), "typed": True}

    def _note_line(self, row: dict) -> dict:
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
        e, value, words = found[0], self._comes_to(found), self._when(found[0])
        if e.kind in measure.ADDING:  # what adds up over a day has the day's total beside it, once it is another figure
            total = measure.day_of(self.s, self.user.id, e.kind, e.date)["value"]
            if total != value:
                words = f"{measurements.shown(e.kind, total)} in all on {words}"
        return measurements.kind_word(e.kind), words, measurements.shown(e.kind, value)

    @staticmethod
    def _comes_to(found: list) -> float:
        """What some measurements of one kind and day come to: the sum of what adds up, else the reading."""
        return measure_store.fold(found) if found[0].kind in measure.ADDING else found[0].value

    def _of_climb(self, found: list) -> tuple[str, str, str]:
        entry = common.row_dict(found[0])
        words = ", ".join([*context_activity.tries_words(entry["attempts"]), context_activity.done_words(entry)])
        return "Climb" + self._on(found[0].date), f"{_capital(words)}.", entry["grade"]

    def _of_day(self, found: list) -> tuple[str, str, str]:
        clash = subjects.without(" ".join(day_facts.clashes(self.s, self.user.id, found[0].date, day_facts.part_of(found[0]), self.today)), self.undrawn)
        return _capital(shapes.shown(found[0].name, found[0].word)), clash or self._when(found[0]), ""

    def _of_happened(self, found: list) -> tuple[str, str, str]:
        e = found[0]
        dates = happened.dates(e, self.today) if e.shape == happened.EVENT else self._day(e.on_date)
        return happened.said(e), f"{_capital(dates)}.", ""

    def _of_taken(self, found: list) -> tuple[str, str, str]:
        name, figure, says, _ = self._took(found, beside=True)
        return name + self._on(found[0].date), f"{says}." if says else "", figure["words"]

    def _took(self, found: list, beside: bool = False) -> tuple[str, dict, str, list[dict]]:
        """(what was taken, its figure, what stands under that, what is next): the amount that stands for it, with how many they took. Or
        how many they took, and that the amount is not known. beside: in a line, whose name stands right by the figure."""
        held = taken.come_to(self.s, found)
        name, many = _capital(held.thing.name), places.done(held.count, held.one, held.many)
        if held.of is None or things.id_of(held.of) in self.undrawn:
            return name, many, "", []
        if held.held.value is None:
            return name, many, f"{_capital(held.of.name)} amount {whole.NOT_KNOWN}", [{"kind": "find", "words": FILL_IN}]
        amount = whole.figure(held.held, held.of.unit, lambda v: formatting.amount(v, held.of.unit))
        return name, self._of_what(held, amount, beside), many["words"] if beside else held.said, []

    def _of_what(self, held: taken.ComesTo, amount: dict, beside: bool) -> dict:
        """A figure of what stands for some times of 1 thing taken, with what it is of, unless the name beside it says that."""
        said = beside and things.named_for(self.s, held.thing, [held.of])
        return amount if said else {**amount, "words": places.with_name(amount["words"], held.of.name, held.of.unit)}

    # ------------------------------------------------ a line

    def _line_of(self, what: str, points: list[list], every: Iterable[date], small, goal: dict | None = None, quantity: str = "") -> dict | None:
        """A line as a picture. points: [day, number, words, name], the last one what was logged. every: all the days there is a point
        of, for where the record breaks off. goal: a goal's numbers, on the same measure as the points."""
        if self._quiet(what) or len(points) < POINTS or self.look.size != STANDARD.size:
            return None
        ends = set(day_rules.breaks(every))
        breaks = [{"after": i, "words": places.gap(one + timedelta(days=1), later - timedelta(days=1), self.today)}
                  for i, ((one, *_), (later, *_)) in enumerate(itertools.pairwise(points)) if any(one <= end < later for end in ends)]
        aim = {"number": goal["target_value"], "words": formatting.show(goal["target_value"], quantity, units=self.units)} if (
            goal is not None and goal.get("target_value") is not None) else None
        one = places.line([[day.isoformat(), *rest] for day, *rest in points], small, breaks, aim)
        return one and {"kind": "line", "lines": [one]}

    def _goals(self, history=None) -> list[dict]:
        """Every open goal as it stands today, once a card, less those of what the person never wants brought up."""
        if not hasattr(self, "_open_goals"):
            self._open_goals = [goal for goal in goals.open_numbers(self.s, self.user, self.today, history=history) if not self._quiet(goal["label"])]
        return self._open_goals

    # ------------------------------------------------ lifts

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

    def _whole(self, name: str, new: list, session) -> list[dict]:
        """The sets that hold what is new, as lifts.whole_sets has them, each part with its stored row: a drop added to a set
        that was there is shown with its set."""
        rows = sorted((x for x in session.sets if x.exercise.name == name), key=lambda x: x.id)
        return [one for one in sets_of(rows, self.units) if any(part["row"] in new for part in one["parts"])]

    # ------------------------------------------------ cardio

    def _ran(self, entry) -> tuple[str, str, str]:
        """(the activity, how far in what time, the rest of what the answer says of it)."""
        time = formatting.show(entry.minutes, "session_time")
        far = formatting.show(entry.distance_km, "km", units=self.units) if entry.distance_km else ""
        parts = [part.removeprefix(f"{far}, ") for part in cardio.summary_parts(entry, self.today, self.units)[1:]]
        said = " ".join(f"{_capital(part)}." for part in parts if not subjects.quiet(part, self.undrawn))
        return entry.exercise.name, f"{far} in {time}" if far else time, said

    def _pace(self, entry) -> dict | None:
        """The line of an activity, up to one entry of it."""
        name, every = entry.exercise.name, cardio.sessions_of(self.s, self.user, entry.exercise, self.today)[::-1]
        upto = every[:[e.id for e in every].index(entry.id) + 1]
        alike = [e for e in upto if bool(e.distance_km) == bool(entry.distance_km)]  # a pace is no time: one measure on a line
        shown, mile = alike[-LAST:], formatting.MI if self.units.distance == "mi" else 1
        if len(shown) < POINTS:
            return None
        word, points = formatting.unit_word("distance", self.units), []
        for e in shown:
            on, day = metrics.on_or_before(e.date, self.today), formatting.days(e.date, e.date, self.today)
            if e.distance_km:  # up is faster
                points.append([on, -e.minutes / e.distance_km, f"{metrics.pace(e.distance_km / mile, e.minutes)} per {word}",
                               f"{day}, {formatting.show(e.distance_km, 'km', units=self.units)}"])
            else:
                points.append([on, e.minutes, formatting.show(e.minutes, "session_time"), f"{day}, {name.lower()}"])
        return self._line_of("Pace" if entry.distance_km else "Time", points, [metrics.on_or_before(e.date, self.today) for e in upto], None)

    # ------------------------------------------------ body weight

    def _weighed(self, entry, on: date, goal: dict | None) -> dict | None:
        """The weigh-ins themselves (body.line), up to one of them."""
        every = [(row.date, row.kg) for row in body.weigh_ins(self.s, self.user.id, self.today)]
        weighed = [day for d, _ in every if (day := metrics.on_or_before(d, self.today)) <= on]
        points = [[p.first, p.kg, formatting.show(p.kg, "weigh_in", units=self.units), self._day(p.first)]
                  for p in body.line(every, self.today, on - timedelta(weeks=WEIGHT_WEEKS) + timedelta(days=1), on).points]
        return self._line_of("Weigh-ins", points, weighed, chance.small("weight", entry.kg), goal, "bodyweight_derived")

    # ------------------------------------------------ the parts and the lines (docs/contracts/card-says.md)

    def _placed(self, lines: list[dict], rows: list[dict], entries_of: list[list]) -> dict | None:
        """The first thing of the message with something to draw is the part, and all the rest is a line each. lines: those of no entry.
        One line with nothing beside it is the part."""
        if self.did == "deleted":
            return None
        part, inside = self._first_part(rows, entries_of)
        left: list[tuple] = []
        for n, (row, found) in enumerate(zip(rows, entries_of)):
            if row.get("duplicate") and found and set(found) <= {e for some in entries_of[:n] for e in some}:
                continue  # this message said it before, so it has been said
            rest = [e for e in found if (row["kind"], e.id) not in inside]
            same = (meal := self._meal_of(row, rest)) and next((held for of, held in left if self._meal_of(of, held) == meal), None)
            if same:
                same.extend(rest)
            elif rest or not found:
                left.append((row, rest))
        lines = lines + [line for row, found in left for line in self._lines(row, found)]
        lines = self._few(self._by_days(lines + ([] if "error" in self.out else self._asked())), BESIDE if part else ALONE)
        if part is None and len(lines) == 1:
            part, lines = self._alone(lines[0]), []
        if part is None and not lines:
            return None
        return {"parts": [part] if part else [], "lines": [self._beside(line) for line in lines], **self._looks()}

    def _meal_of(self, row: dict, found: list) -> tuple | None:
        """The meal that the foods of a row are of: 1 thing, with its sum, also where a message sent its foods apart."""
        whole_ = self.did == "logged" and row["kind"] == food.KIND and not row.get("waiting") and len({(e.date, e.meal) for e in found}) == 1
        return (found[0].date, found[0].meal, bool(row.get("duplicate")), self._is_new(found[0])) if whole_ else None

    def _first_part(self, rows: list[dict], entries_of: list[list]) -> tuple[dict | None, set]:
        """(the part, the entries it is of). As with the graphs, the latest day with one leads, and a kind with none leads only by itself."""
        fresh = [(row["kind"], new) for row, found in zip(rows, entries_of) if self.did == "logged" and row["kind"] in PARTS
                 and not row.get("waiting") and not self._quietly(row["kind"], found) and (new := [e for e in found if self._is_new(e)])]
        leads = max((new[0].date for kind, new in fresh if kind in GRAPHS), default=None) or max((new[0].date for _, new in fresh), default=None)
        on = list(dict.fromkeys(e for _, new in fresh for e in new if e.date == leads))  # 2 rows name 1 entry, where a message said it twice
        first = None
        for kind, new in fresh:
            if new[0].date != leads:
                continue
            part, of = PARTS[kind](self, new[0], on)
            made = (part, {(kind, e.id) for e in of})
            if part and "picture" in part:
                return made
            first = first or (made if part else None)
        return first or (None, set())

    def _id_of(self, kind: str, found: list) -> str:
        """The name get_figures has for what some entries of a kind are of."""
        if kind == measure.KIND:
            return rules.link_name(found[0].kind)
        if kind == cardio.KIND:
            return places.exercise(found[0].exercise)
        if kind == lifts.KIND and len({x.exercise_id for x in found[0].sets}) == 1:
            return places.exercise(found[0].sets[0].exercise)
        if kind == taken.KIND:
            return things.id_of(taken.called(self.s, found[0]))
        return {food.KIND: "food", lifts.KIND: "workout"}.get(kind) or ENTRY_OF.get(kind, kind)

    # what a line says, as figures

    def _figure_of(self, kind: str, found: list) -> dict | None:
        """The figure of some entries of one kind, for a kind that has one."""
        if kind == food.KIND:
            return self._kcal(food.day_sums(found)["kcal"]) if "food" not in self.undrawn else None
        if kind == "bodyweight":
            return self._kg(found[0].kg)
        if kind == taken.KIND:
            return self._took(found, beside=True)[1]
        return self._measured_as(found[0].kind, self._comes_to(found)) if kind == measure.KIND else None

    @staticmethod
    def _kcal(held: whole.Sum) -> dict:
        return whole.figure(held, "kcal", lambda v: formatting.show(v, "kcal"))

    def _kg(self, kg: float) -> dict:
        return places.done(formatting.shown_number(kg, "weigh_in", units=self.units), formatting.unit_word("weight", self.units),
                           formatting.show(kg, "weigh_in", units=self.units))

    @staticmethod
    def _measured_as(kind: str, value: float) -> dict:
        return places.done(value, rules.MEASUREMENTS[kind][0], measurements.shown(kind, value))

    def _tell(self, row: dict, found: list, quiet: bool) -> int:
        """Keeps what the line of one row says as figures, and gives its place: id, name, figure, day (the whole day of a thing that adds
        up, where that is more), large (what a line of something taken says by itself: its figure and words), sign (what its figure would be read wrong without), was, changes [(what, what it was, what it is)] and
        left. quiet: the figure is left out."""
        kind, e = row["kind"], found[0]
        told = {"id": self._id_of(kind, found), "figure": None if quiet else self._figure_of(kind, found),
                "sign": None if quiet or getattr(e, "completed", True) else context_activity.done_words(common.row_dict(e))}
        if kind == taken.KIND and not quiet:
            told["large"] = self._took(found)[1:3]
        if self.did == "changed" and row.get("changed"):
            told["name"] = SAYS.get(kind, _Card._of_food)(self, found)[0]
            said = (told["figure"] or {}).get("words")
            changes = {} if quiet else self._changes(kind, e, said or "")
            moved = next((column for column, (_, _, now) in changes.items() if said and now == said), None)
            if moved:
                was = self._was(e)
                told["was"] = (self._kcal(whole.added([(int(was["kcal"]), bool(was.get("estimated")))])) if kind == food.KIND else
                               self._kg(was["kg"]) if kind == "bodyweight" else self._measured_as(e.kind, was["value"]))
            told["changes"] = [one for column, one in changes.items() if column != moved]
            told["left"] = self._left_of(row, e)
        elif self.did == "logged" and kind == lifts.KIND:
            told["best"] = self._told_best(found)
        elif told["figure"] and self.did == "logged" and kind in (food.KIND, measure.KIND, taken.KIND):
            told["day"] = self._whole_day(kind, found, told["figure"])
        self.told.append({key: value for key, value in told.items() if value})
        return len(self.told) - 1

    def _whole_day(self, kind: str, found: list, figure: dict) -> dict | None:
        """What the day of an entry comes to, for a thing that adds up over a day and has more in it than the entry."""
        if kind == food.KIND:
            day = self._kcal(food.day_sums(food._day_rows(self.s, self.user.id, found[0].date, self.today)[0])["kcal"])
        elif kind == taken.KIND:
            row = next((one.row for one in self._comes_of(found) if one.row["id"] == self._leads(found) and "before" in one.row), None)
            return row and self._of_what(taken.come_to(self.s, found), row["day"], beside=True)
        elif found[0].kind in measure.ADDING:
            day = self._measured_as(found[0].kind, measure.day_of(self.s, self.user.id, found[0].kind, found[0].date)["value"])
        else:
            return None
        return day if day["value"] != figure["value"] else None

    def _left_of(self, row: dict, entry) -> dict | None:
        """What is left today of the first target that a change of a food moved."""
        if row["kind"] != food.KIND or entry.date != self.today:
            return None
        changed = {column for column, value in self._was(entry).items() if value != getattr(entry, column)}
        return next((one.next for one in places.followed(self.s, self.user, entry.date, [entry], self.look, self.undrawn, today=self.today)
                     if one.next and ("date" in changed or COLUMN_OF.get(one.row["id"]) in changed)), None)

    def _beside(self, line: dict) -> dict:
        """A line as the contract has it: its figures whole, and its words only what they do not say."""
        told = self.told[line["of"]] if "of" in line else {}
        if "name" in told:  # a change, by what was changed
            words = ". ".join(_changed(*one) for one in told["changes"]) if told.get("changes") else "" if "was" in told else line.get("words", "")
        else:
            words = ". ".join(filter(None, ("" if "figure" in told else line.get("figure"), line.get("words"))))
            if "best" in told:  # what was logged never gives way to it
                words = next((both for said in told["best"] if len(both := f"{said}. {words}") <= places.WORDS), told["best"][-1])
            words = "" if "figure" in told and words.rstrip(".") == self._day(self.today) else words
        return {"mark": line["mark"], "name": places.cut(told.get("name") or line["name"]),
                **{key: told[key] for key in ("figure", "day", "was", "left") if key in told}, **({"best": True} if "best" in told else {}),
                **({"words": said} if (said := places.short(words) or (places.cut(words, places.WORDS) if line.get("typed") else "")) else {})}

    def _alone(self, line: dict) -> dict:
        """A line with nothing beside it, as a part."""
        told, held = self.told[line["of"]] if "of" in line else {}, self._beside(line)
        if "large" in told:
            figure, says = told["large"]
            told, line = told | {"figure": figure}, line if "name" in told else line | {"words": says}
        texts = subjects.sentences(". ".join(filter(None, ("" if "figure" in told else line.get("figure"), line.get("words"))))) if (
            "name" not in told or not told.get("changes") and "was" not in told) else []
        texts = [text for text in texts if text]
        next_ = [told["left"]] if "left" in told else []
        if texts and texts[-1].endswith("?"):
            next_.append({"kind": "ask", "words": texts.pop()})
        if again := AGAIN.get(self.out.get("error")):
            next_.append({"kind": "log", "words": again})
        changes = list(told.get("changes", ()))
        compared = [{"kind": "before", "words": f"It was {told['was']['words']}"}] if "was" in told else []
        if "figure" in told:
            answer = told["figure"]
        elif changes:
            what, was, now = changes.pop(0)
            said = f"{what} {now}".strip()
            answer, compared = {"words": said or f"It was {was}"}, [{"kind": "before", "words": f"It was {was}"}] if was and said else []
        else:
            first = texts.pop(0) if texts else STANDS[line["mark"]]
            answer = {"words": first if len(first) <= places.WORDS else places.cut(first, places.WORDS) if line.get("typed") else ASKS}
        if "day" in told:
            compared.append({"kind": "now", "words": f"{told['day']['words']} that day"})
        compared += [{"kind": "changed", "words": _changed(*one)} for one in changes]
        return places.part(told.get("id") or ("refused" if "error" in self.out else "note"), f"{held['name']}, corrected" if "name" in told else held["name"],
                           answer, compared, next_, note=places.short(" ".join(texts)))

    # the part of each kind: (the part, the entries it is of). first: the entry that is named first. new: all that is new of that day

    def _food_part(self, first, new: list) -> tuple[dict | None, list]:
        mine = _of_kind(food.KIND, new)
        return self._meal(first.date, mine, places.followed(self.s, self.user, first.date, new, self.look, self.undrawn, today=self.today)), mine

    def _meal(self, on: date, mine: list, held: list) -> dict:
        """held: what the person follows of it. Its figure is what they put first, and the calories for who put nothing first."""
        by_id = {one.row["id"]: one.row for one in held}
        row = by_id.get(self.look.leads) or by_id.get("calories") or (held[0].row if held and self.look.leads != STANDARD.leads else None)
        meals = {e.meal for e in mine}
        name = _capital(mine[0].meal) if len(meals) == 1 else f"{formatting.show(len(meals), 'count')} meals"
        says = places.listed([e.description for e in mine])
        note = says if row is None or row["id"] == "calories" else places.short(f"{row['name']} in {says}") or row["name"]
        before = row and row.get("before")
        next_ = [one.next for one in held if one.next][:1]
        missing = next((one.row for one in held if on >= self.today and "target" in one.row and one.row["day"]["without"]), None)
        if missing:
            next_.append({"kind": "find", "words": self._not_known(missing, on, mine)})
        return places.part("food", name + self._day_after(on), row["this"] if row else {"words": says},
                           [{"kind": "before", "words": f"{before['words']} before {'it' if len(meals) == 1 else 'them'}"}] if before and before["value"] is not None else (),
                           next_, places.bars([one.row for one in held]) if self.look.size == STANDARD.size else None, note if row else "")

    def _not_known(self, row: dict, on: date, mine: list) -> str:
        """Which foods of a day a thing is not known for."""
        eaten = food._day_rows(self.s, self.user.id, on, self.today)[0] or mine
        column = COLUMN_OF.get(row["id"])
        thing = None if column else next((one for one in things.tracked(self.s, self.user.id) if things.id_of(one) == row["id"]), None)
        names = ([e.description for e in eaten if getattr(e, column) is None] if column else
                 amounts.lacking(self.s, self.user, thing, on, eaten, self.today) if thing else [])
        said = f"{row['name']} is not known for {formatting.show(row['day']['without'], 'count')} food{'' if row['day']['without'] == 1 else 's'}"
        return f"{said}: {places.listed(names, places.WORDS - len(said) - 2)}".removesuffix(": ")

    def _day_after(self, on: date) -> str:
        """The day of an entry in a part's name, only when it is not today."""
        return "" if on >= self.today else f", {self._day(on)}"

    def _lifts_part(self, session, new: list) -> tuple[dict | None, list]:
        """Its sets. The graph of a lift comes when they ask about the lift."""
        sets, old = self._new_sets(session)
        if not sets:
            return None, []
        names = list(dict.fromkeys(x.exercise.name for x in sets))
        history = lifts.once(self.s, self.user.id, self.today, names={*names, *goals.open_lifts(self.s, self.user)})
        on = metrics.on_or_before(session.date, self.today)
        rows, compared, bests, firsts = [], [], self._bests(session, sets, old, history), []
        for name in names:
            mine = [x for x in sets if x.exercise.name == name]
            held, id_ = self._whole(name, mine, session), places.exercise(mine[0].exercise)
            rows.append(placed_sets(id_, name, held, self.units, self.unsaid))
            if name not in bests and history["logged"].get(name) == 1 and not any(x.exercise.name == name for x in old):
                firsts.append(name)
            if last := self._last(name, on, history):
                day, before = last
                compared.append({"id": id_, "name": places.cut(name), "now": top_figure(name, held, self.units),
                                 "was": top_figure(name, before, self.units), "when": self._day(day), "best": name in bests})
        aims = [g for g in self._goals(history) if g["exercise"] in names] if on == self.today else []
        next_, picture = places.aims(aims, self.units, self.today, named=len(names) > 1), places.sets(rows)
        if len(names) == 1:
            name, = names
            note = self._best_words(name, bests[name], session, history) if name in bests else "Your first one logged" if firsts else ""
            was = [{"kind": "before", "words": f"{one['was']['words']} on {one['when']}"} for one in compared]
            top = top_figure(name, self._whole(name, sets, session), self.units)
            kept = subjects.without(note, self.unsaid)
            return places.part(rows[0]["id"], name + self._day_after(on), {**top, "words": rows[0]["figure"]}, was, next_, picture,
                               kept if kept == note else "", name in bests), [session]
        done = sum(len(row["blocks"]) for row in rows)
        says = _new_bests(len(bests)) if bests else f"{formatting.show(done, 'count')} set{'' if done == 1 else 's'}"
        return places.part("workout", f"{formatting.show(len(names), 'count')} lifts{self._day_after(on)}", {"words": says}, compared, next_,
                           picture), [session]

    def _bests(self, session, new: list, old: list, history) -> dict[str, dict]:
        """{lift: the best that the new sets of a session set}, in the order they were done."""
        of = lambda sets, name: [x for x in sets if x.exercise.name == name]  # noqa: E731
        return {name: hit for name in dict.fromkeys(x.exercise.name for x in new)
                if (hit := self._best(name, of(new, name), of(old, name), session, history)) is not None}

    def _told_best(self, found: list) -> list[str]:
        """What a line can say of the bests of some sessions, the longest first: "New best" where the line is of 1 lift, and which or how
        many where it is of more. [] with none, or none that may be said."""
        names, bests = set(), {}
        for session in found:
            new, old = self._new_sets(session)
            names |= {x.exercise.name for x in session.sets}  # as the line names them, those from earlier in the day too
            history = lifts.once(self.s, self.user.id, self.today, names={*names, *goals.open_lifts(self.s, self.user)})
            bests |= self._bests(session, new, old, history)
        ways = [] if not bests else ["New best"] if len(names) == 1 else [f"New best: {formatting.joined(list(bests))}", _new_bests(len(bests))]
        return [said for said in ways if not subjects.quiet(said, self.unsaid)]

    def _last(self, name: str, on: date, history) -> tuple[date, list[dict]] | None:
        """(the day, the sets) of a lift's last session of an earlier day."""
        for t in reversed(history["sessions"]):
            day = metrics.on_or_before(t.date, self.today)
            if day < on and (mine := [x for x in t.sets if x.exercise.name == name]):
                return day, sets_of(mine, self.units)
        return None

    def _best_words(self, name: str, hit: dict, session, history) -> str:
        best, was = re.split(r", (?:up|down) from ", lifts.shown_best(hit, self.units)["text"].removeprefix(f"{name} "))
        day = self._beaten(name, hit, session, history)
        return f"New best: {best}. It was {was}" + (f" on {self._day(day)}" if day else "")

    def _cardio_part(self, first, new: list) -> tuple[dict | None, list]:
        mine = [e for e in _of_kind(cardio.KIND, new) if e.exercise_id == first.exercise_id]
        entry = max(mine, key=lambda e: metrics.order_key(e.date, e.id, self.today))
        every = cardio.sessions_of(self.s, self.user, entry.exercise, self.today)
        before = next((e for e in every
                       if e.date < entry.date and bool(e.distance_km) == bool(entry.distance_km)), None)
        aims = [g for g in self._goals() if g["exercise"] == entry.exercise.name] if entry.date >= self.today else []
        name, figure, said = self._ran(entry)
        note = f"{said} The last of {formatting.show(len(mine), 'count')} logged." if len(mine) > 1 else f"{said} Your first one logged." if len(every) == 1 else said
        return places.part(places.exercise(entry.exercise), name + self._day_after(entry.date), {"words": figure},
                           [{"kind": "before", "words": f"{self._ran(before)[1]} on {self._day(before.date)}"}] if before else (),
                           places.aims(aims, self.units, self.today), self._pace(entry), places.short(note)), mine

    def _weight_part(self, first, new: list) -> tuple[dict | None, list]:
        mine = _of_kind("bodyweight", new)
        entry = max(mine, key=lambda e: body.reading_order(e, self.today))
        on = metrics.on_or_before(entry.date, self.today)
        every = body.weigh_ins(self.s, self.user.id, self.today)
        before = next((row for row in reversed(every) if metrics.on_or_before(row.date, self.today) < on), None)
        held = [g for g in self._goals() if g["kind"] == "bodyweight"]
        aims = [{**g, "latest": entry.kg} for g in held] if on == self.today else []
        return places.part("weight", "Body weight" + self._day_after(on), self._kg(entry.kg),
                           [{"kind": "before", "words": f"{formatting.show(before.kg, 'weigh_in', units=self.units)} on {self._day(before.date)}"}] if before else (),
                           places.aims(aims, self.units, self.today, "bodyweight"), self._weighed(entry, on, next(iter(held), None)),
                           "Your first one logged" if len(every) == len(mine) == 1 else ""), mine

    def _measure_part(self, first, new: list) -> tuple[dict | None, list]:
        """A thing that adds up over a day has what was there before it, and a bar for a target. A reading has the one before it, and
        its line."""
        mine = [e for e in _of_kind(measure.KIND, new) if e.kind == first.kind]
        id_, word, on = rules.link_name(first.kind), measurements.kind_word(first.kind), metrics.on_or_before(first.date, self.today)
        name = word + self._day_after(on)
        if first.kind in measure.ADDING:
            held = [one for one in places.followed(self.s, self.user, first.date, mine, self.look, self.undrawn, today=self.today) if one.row["id"] == id_]
            was, now = places.adds_up(self.s, self.user, first.kind, mine)
            say = functools.partial(measurements.shown, first.kind)
            return places.part(id_, name, whole.figure(now, rules.MEASUREMENTS[first.kind][0], say),
                               [{"kind": "before", "words": f"{say(was.value)} before it"}] if was.value else (),
                               [one.next for one in held if one.next], places.bars([one.row for one in held]) if self.look.size == STANDARD.size else None), mine
        days = [d for d in measure_store.days(self.s, self.user.id, kinds=(first.kind,), today=self.today) if d.date <= on]
        start = on - timedelta(weeks=LIFT_WEEKS)
        points = [[d.date, d.value, measurements.shown(d.kind, d.value), self._day(d.date)] for d in days if d.date >= start]
        before = next((d for d in reversed(days) if d.date < on), None)
        return places.part(id_, name, self._measured_as(first.kind, days[-1].value),
                           [{"kind": "before", "words": f"{measurements.shown(first.kind, before.value)} on {self._day(before.date)}"}] if before else (),
                           (), self._line_of(word, points, [d.date for d in days], chance.small(id_, days[-1].value)), "Your first one logged" if len(days) == 1 else ""), mine


    def _taken_part(self, first, new: list) -> tuple[dict | None, list]:
        """All of 1 thing that the message says they took, by the word they have for 1 of it."""
        mine = [e for e in _of_kind(taken.KIND, new) if taken.counted_in(self.s, e) == taken.counted_in(self.s, first)]
        name, figure, says, next_ = self._took(mine)
        leads, held = self._leads(mine), self._comes_of(mine)
        rows = [one.row for one in held]
        before = next((row["before"] for row in rows if row["id"] == leads and "before" in row), None)
        drawn = [row for row in rows if row["id"] != leads or "before" in row or "target" in row]  # else it says the answer again
        return places.part(self._id_of(taken.KIND, mine), name + self._day_after(first.date), figure,
                           [{"kind": "before", "words": f"{before['words']} before it"}] if before and before["value"] is not None else (),
                           [*next_, *(one.next for one in held if one.next)], places.bars(drawn) if self.look.size == STANDARD.size else None, note=says), mine

    def _leads(self, found: list) -> str | None:
        """What the answer of some times of 1 thing taken is an amount of, by its id: what they hold, or what their count is of."""
        held = taken.come_to(self.s, found)
        of = held.of or amounts.counted_as(self.s, held.thing, held.one)
        return of and things.id_of(of)

    def _comes_of(self, found: list) -> list[places.Followed]:
        """What the person tracks of what some times of 1 thing hold, by its day."""
        return places.followed(self.s, self.user, found[0].date, found, self.look, self.undrawn, today=self.today)


def _of_kind(kind: str, some: list) -> list:
    return [e for e in some if isinstance(e, kinds()[kind])]


def _changed(what: str, was: str, now: str) -> str:
    said = _capital(f"{what} {now}".strip())
    return f"{said}, was {was}" if said and was else said or f"It was {was}"


def _new_bests(n: int) -> str:
    return f"{formatting.show(n, 'count')} new best{'' if n == 1 else 's'}"


GRAPHS = {lifts.KIND, food.KIND, cardio.KIND, "bodyweight"}  # the kinds with a graph: they lead
# The kinds that can be the part of a card, and how each is made: the kinds with a graph, and a measurement.
PARTS: dict[str, Callable[[_Card, object, list], tuple[dict | None, list]]] = {
    lifts.KIND: _Card._lifts_part, food.KIND: _Card._food_part, cardio.KIND: _Card._cardio_part, "bodyweight": _Card._weight_part,
    measure.KIND: _Card._measure_part, taken.KIND: _Card._taken_part}
STANDS = {NEW: "Logged", SAME: "It was there already", NONE: "Not in the record"}  # a thing with no other word to say
# How an entry of each kind is said in a line: (name, words, figure).
SAYS: dict[str, Callable[[_Card, list], tuple[str, str, str]]] = {
    lifts.KIND: _Card._of_lifts, food.KIND: _Card._of_food, cardio.KIND: _Card._of_cardio, "bodyweight": _Card._of_weight,
    "measurement": _Card._of_measurement, "climb": _Card._of_climb, day_facts.KIND: _Card._of_day, taken.KIND: _Card._of_taken,
    **dict.fromkeys(happened.MODELS, _Card._of_happened)}
