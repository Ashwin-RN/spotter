"""What the card draws beside a read of the log: the days that were read, and nothing else.

of(user_id, function, out, started_at, card=True) -> as cards.of has it
    out: the finished answer of get_log. started_at: when the read began, whose day is today for all of the card: midnight can fall
    before it is drawn. card: false where the assistant said that nothing is to be drawn. It never raises.
by_days(user_id, names, first, last, today, timed) -> the same days, for the card of get_figures (question_card.py)

A read of days draws what it has a figure for. 1 day is drawn by its things, and several by their days. What is on neither is a line each,
said as the card after a log says it (cards._Card). With nothing to draw, nothing is drawn.

1 set of figures by day feeds the average, the count, the marks and the rows (_Thing), and 1 reader of the days feeds both cards (_Days).
Which days count is days' and, for what a food or a pill holds, amounts', each day's target targets', what a person follows and where it stands places', and whether a miss is told review's. No thing is named here: whatever adds
up over a day, or has a target for one, or is tracked in what they eat and take, is a _Thing, and any other entry goes by what pieces.PIECES says of its kind (_OVER) or by its own
line."""
import copy
import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

from sqlalchemy import select

from app import calllog, day_rules, db, formatting, measure_store, metrics, pieces, rules, users, whole
from app.look import FOOD, STANDARD, figure_of
from app.models import User
from app.services import (
    amounts, cards, common, compare, day_facts, days, entries, food, happened, looks, measure, measurements, places, review, taken, targets,
    things, wants,
)
from app.services.bears_on import ENTRY_OF

log_ = logging.getLogger("spotter.cards")
LEAST = day_rules.AVERAGE_DAYS
READINGS = ("bodyweight", measure.KIND)  # of 1 day in the order they were taken, and not the one they were logged in (body.reading_order)


def of(user_id: int, function: str, out: dict, started_at: datetime | None, card: bool = True) -> dict | None:  # noqa: ARG001
    """See the module notes."""
    if "error" in out or not card:
        return cards.NOTHING
    try:
        with db.reading() as s:
            user = s.get(User, user_id)
            if user is None:
                return None
            look = looks.worn(s, user_id)
            if not look.draws("question"):
                return cards.NOTHING
            common.own(s, user_id)
            drawn = _Read(s, user, look, out, users.today_for(user, started_at)).drawn()
            return {"card": cards.worded(drawn)} if drawn else cards.NOTHING
    except Exception as error:  # noqa: BLE001 - the words go out as they are
        log_.error("A card could not be worked out: %s.", calllog.crash_text(error))
        return None


def by_days(user_id: int, names: Iterable[str], first: date, last: date, today: date, timed: bool) -> dict[str, tuple[dict, str]]:
    """{a thing's name: (its part by its days, on how many of them its target was met)}, all of 1 reading of the days. In it is each of the
    names that adds up over a day or can have a target for one, and has 2 days logged or more: 1 day is said by its own figure. timed:
    whether a time was asked for. With none, the days of a thing begin with the first that is logged."""
    with db.reading() as s:
        held = _Days(s, s.get(User, user_id), looks.worn(s, user_id), first, last, today)
        things = {thing.aim: thing for thing in held._things().values() if thing.several}
        return {name: ((held if timed else held.since(thing.known[0]))._lead(thing), held._met(thing)[1])
                for name in names if (thing := things.get(figure_of(name)))}


class _Thing(NamedTuple):
    """One thing over the days that were read. sums: {day: what its entries come to}, of the days that have any, and 0 of a day of nothing
    eaten. left: {day: why} of the days whose sum is not all of it. whole: {day: its figure} of the others. says: a figure of a day, or of
    an average of them, in words, and near: that figure as the words have it. part: the days a person said to
    be logged in part, today too, which is left out first for not being over. open: today, until the person said that it is over."""
    id: str
    name: str
    unit: str
    sums: Mapping[date, whole.Sum]
    left: Mapping[date, str]
    says: Callable[[float, bool], str]
    near: Callable[[float], float]
    part: frozenset[date] = frozenset()
    open: date | None = None

    @property
    def aim(self) -> str:
        """Its name in targets.every, and wherever else a figure is asked for by name."""
        return figure_of(self.id)

    @property
    def whole(self) -> dict[date, float]:
        return {day: held.value for day, held in self.sums.items() if day not in self.left}

    @property
    def known(self) -> list[date]:
        return [day for day, held in self.sums.items() if held.value is not None]

    @property
    def several(self) -> bool:
        return len(self.known) > 1

    def say(self, value: float, average: bool = False) -> str:
        return self.says(value, average)

    def going(self, day: date) -> bool:
        """Whether its day can still grow, or have its first entry."""
        return self.left.get(day) == day_rules.NOT_OVER or day == self.open and day not in self.sums

    def torn(self, day: date) -> bool:
        """Whether what is there of its day is not all of it: today too, where the person said so."""
        return day in self.part or day in self.left and not self.going(day)

    def why(self, day: date) -> str:
        """Why its day is not whole, "" where its own figure says it, or where that is only that the day goes on."""
        return day_rules.WHY[day_rules.PART] if day in self.part else "" if self.going(day) else self.left.get(day, "")

    def figure(self, day: date) -> dict:
        """Its figure of a day, as it stands by itself in a row or over a mark."""
        held = whole.figure(self.sums[day], self.unit, self.say)
        return {**held, "words": f"{held['words']} so far"} if self.going(day) else held

    def average(self) -> dict | None:
        """The average of its whole days, None with too few of them."""
        full = self.whole
        if len(full) < LEAST:
            return None
        mean = lambda numbers: sum(Decimal(str(n)) for n in numbers) / len(full)  # noqa: E731
        held = whole.Sum(mean(full.values()), mean([self.sums[day].estimated for day in full]), 0, len(full))
        figure = whole.figure(held, self.unit, lambda value: self.say(value, True))
        kept = {name: self.near(figure[name]) for name in ("value", "estimated")}
        return {**figure, **kept, "words": f"{figure['words']} a day"}


def _shown(name: str) -> tuple[Callable[[float, bool], str], Callable[[float], float]]:
    """_Thing's says and near, of a figure that Spotter has a quantity for: near by its words' step, or by 0.1."""
    step = min(.1, formatting.STEP[compare.quantity(name, True)])
    return (lambda value, average: formatting.show(value, compare.quantity(name, average)),
            lambda value: formatting.rounded(value, "count", step=step))


class _Days:
    """What adds up over a day, or can have a target for one, over some days, and the part of a card that is 1 such thing by its days."""

    undrawn: frozenset[str] = frozenset()  # what a person leaves out, for a card that is not of 1 thing they asked for by name

    def __init__(self, s, user, look, first: date, last: date, today: date):
        self.s, self.user, self.look, self.first, self.last, self.today = s, user, look, first, last, today
        self.wants, self.targets = wants.of(s, user.id), targets.held(s, user, today)
        self.entries = self._entries()

    @property
    def days(self) -> list[date]:
        return [self.first + timedelta(days=n) for n in range((self.last - self.first).days + 1)]

    def since(self, day: date) -> "_Days":
        """The same from a later day on, before which it has nothing that is asked of it."""
        out = copy.copy(self)
        out.first = day
        return out

    def _kinds_read(self) -> Iterable[str]:
        return food.KIND, measure.KIND, taken.KIND

    def _rows(self, kind: str) -> list[tuple[date, object]]:
        """(the day it counts on, an entry) of a kind."""
        model, last = cards.kinds()[kind], None if self.last == self.today else self.last  # what is dated after today is today's (metrics.on_or_before)
        return [(metrics.on_or_before(row.date, self.today), row) for row in self.s.scalars(select(model).where(
            model.user_id == self.user.id, model.deleted_at.is_(None), model.date >= self.first, *([model.date <= last] if last else [])))]

    def _draws(self, kind: str, row) -> bool:  # noqa: ARG002
        """Whether an entry is on the card: all that was asked for by name is."""
        return True

    def _entries(self) -> dict[str, dict[date, list]]:
        """{kind: {day: its entries}} of the days, by the day each counts on."""
        out: dict[str, dict[date, list]] = {}
        for kind in self._kinds_read():
            order = measure_store.order if kind in READINGS else lambda row: row.id
            for day, row in sorted(self._rows(kind), key=lambda one: (one[0], order(one[1]))):
                if self._draws(kind, row):
                    out.setdefault(kind, {}).setdefault(day, []).append(row)
        return out

    def _over_the_days(self, name: str) -> str:
        return f"{name}, {formatting.days(self.first, self.last, self.today)}"

    def _of(self, kind: str, day: date | None = None) -> list:
        """The entries of a kind, of all the days or of one."""
        by_day = self.entries.get(kind, {})
        return [e for on, some in by_day.items() if day in (None, on) for e in some]

    # ------------------------------------------------ what has a figure for a day

    def _things(self) -> dict[str, _Thing]:
        """{its name: a thing} of all that adds up over a day, and of what a target for a day can be of."""
        first, last = self.first, self.last
        eaten = days.food(self.s, self.user.id, first, last, self.today)
        part = frozenset(day for day, word in days.said(self.s, self.user.id, first, last, self.today).get(days.FOOD, {}).items() if word == day_rules.PART)
        by_day = {day: food.day_sums(rows) for day, rows in self.entries.get(food.KIND, {}).items()} | {
            day: dict.fromkeys(places.WORD_OF, whole.Sum(0, 0, 0, 1)) for day in eaten.nothing}
        out = [(id_, FOOD[id_], pieces.piece(figure_of(id_)).unit,
                {day: held[column] for day, held in by_day.items()}, eaten) for column, id_ in places.WORD_OF.items()]
        growing = days.growing(self.s, self.user.id, first, last, self.today)
        for kind in dict.fromkeys(e.kind for e in self._of(measure.KIND)):
            id_, adds = rules.link_name(kind), kind in measure.ADDING
            if adds or id_ in targets.OF:
                events = {day: [e for e in some if e.kind == kind] for day, some in self.entries[measure.KIND].items()}
                out.append((id_, measurements.kind_word(kind), rules.MEASUREMENTS[kind][0],
                            {day: whole.Sum(measure_store.fold(some), 0, 0, len(some)) for day, some in events.items() if some},
                            growing if adds else days.Counted()))
        open_ = compare.still_open(self.s, self.user, {figure_of(id_) for id_, *_ in out}, today=self.today)
        return {id_: _Thing(id_, name, unit, dict(sorted(sums.items())), {**{
            day: "" for day, held in sums.items() if held.without}, **{day: why for day, why in counted.left.items() if day in sums}}, *_shown(figure_of(id_)),
                            part if counted is eaten else frozenset(), self.today if figure_of(id_) in open_ else None)
            for id_, name, unit, sums, counted in out if sums} | self._tracked(open_, part)

    def _tracked(self, open_: frozenset[str], part: frozenset[date]) -> dict[str, _Thing]:
        """The same of what a food or a pill holds. open_: what is eaten or drunk whose today goes on. part: the days of food logged in part."""
        out = {}
        for thing, held in amounts.tracked(self.s, self.user, self.first, self.last, self.today):
            id_, in_food = things.id_of(thing), amounts.in_food_on(self.s, self.user, thing, self.today)
            sums = dict.fromkeys(held.counted.nothing, whole.Sum(0, 0, 0, 1)) | {day: total.every for day, total in held.sums.items()}
            if sums and id_ not in self.undrawn:
                # that not every amount is known is said by the figure itself
                left = {day: "" if why == amounts.NOT_ALL_KNOWN else why for day, why in held.counted.left.items() if day in sums}
                out[id_] = _Thing(id_, cards._capital(thing.name), thing.unit, dict(sorted(sums.items())), left,
                                  lambda value, _, unit=thing.unit: formatting.amount(value, unit), formatting.amount_number,
                                  frozenset(filter(in_food, part)), self.today if not in_food(self.today) or "food" in open_ else None)
        return out

    def _tells(self, missed: bool) -> bool:
        return review.tells(self.wants, missed)

    def _met(self, thing: _Thing) -> tuple[int, str]:
        """(on how many of its whole days it had a target, on how many it was met in words, "" where that is not told)."""
        target = self.targets.every.get(thing.aim)
        if target is None or target.days != 1:
            return 0, ""
        met, judged, _ = self.targets.met(thing.aim, thing.whole, target.seen(users.units_for(self.user)))
        told = judged and self._tells(met < judged)
        return judged, f"{targets.WORD.capitalize()} met on {met} of {judged} {'day' if judged == 1 else 'days'}" if told else ""

    def _lead(self, thing: _Thing) -> dict:
        """The part of the days: the thing by its days."""
        full, average, name = thing.whole, thing.average(), self._over_the_days(thing.name)
        met = [{"kind": "target", "words": words}] if thing.several and (words := self._met(thing)[1]) else []  # 1 day alone is its own row
        drawn = len(thing.known) >= places.POINTS
        picture = self._graph(thing) if drawn and self.look.size == STANDARD.size else None
        compared = [] if drawn else [self._row(thing, day) for day in thing.known]
        if average is None:
            return places.part(thing.id, name, {"words": self._logged(thing)}, [*met, *compared],
                               [{"kind": "log", "words": f"An average needs {LEAST} full days, {len(full)} so far"}], picture)
        return places.part(thing.id, name, average, [{"kind": "now", "words": f"Average of {len(full)} full days"}, *met, *compared], (), picture)

    def _logged(self, thing: _Thing) -> str:
        return f"{len(thing.known)} {'' if len(thing.known) == len(self.days) else f'of {len(self.days)} '}days logged"

    def _row(self, thing: _Thing, day: date) -> dict:
        """One day of a thing where there are too few for a picture. Only a day that is whole stands against its target."""
        row, now, aim = {"id": day.isoformat(), "name": formatting.days(day, day, self.today)}, thing.figure(day), None
        if day not in thing.left:
            aim = self.targets.aim(thing.aim, day, 1) if thing.aim in self.targets.every else None
        elif why := thing.why(day):
            now["note"] = cards._capital(", ".join(filter(None, (now.get("note"), why))))
        if aim is None:
            return row | {"now": now}
        stood = places._row(thing.id, thing.name, thing.unit, thing.say, whole.Sum(), thing.sums[day], aim, not self.targets.least(thing.aim, day), places.THAT_DAY,
                             target=self.targets.every[thing.aim])
        return row | {"now": now, **{key: stood.row[key] for key in ("target", "side", "stands")}}

    def _graph(self, thing: _Thing) -> dict | None:
        """A mark a day. A week keeps its places, by their names. In a longer line an empty mark at an end would say nothing."""
        week = len(self.days) <= places.NAMED
        first, last = (self.first, self.last) if week else (thing.known[0], thing.known[-1])
        held = {day: (day, thing.sums[day].value, thing.figure(day)["words"]) for day in thing.known}
        marks = places.every_day(held, first, last)
        torn = [n for n, (day, number, _) in enumerate(marks) if number is not None and thing.torn(day)]
        gaps = places.empty({day: day in thing.sums for n, (day, number, _) in enumerate(marks) if number is None or n in torn}, "day",
                            self.today if thing.going(self.today) else None)
        line = places.line([[day.isoformat(), number, words, formatting.days(day, day, self.today)] for day, number, words in marks], None, adds=True, gaps=gaps)
        return line and {"kind": "line", "lines": [places.signs(line, self.targets, thing.aim, torn, thing.going(last))]}

class _Read(_Days):
    """All of the days that were read, each thing and each other entry of them."""

    def __init__(self, s, user, look, out: dict, today: date):
        # All that a read holds is what its card is about, so all of it is new to the log's card, which says each entry.
        self.log = cards._Card(s, user, "log", {"results": []}, datetime.min.replace(tzinfo=UTC), look, today)
        self.undrawn, self.quiet = self.log.undrawn, False  # quiet: whether anything was left out
        super().__init__(s, user, look, *(min(date.fromisoformat(out[end]), self.log.today) for end in ("from", "to")), self.log.today)

    def _kinds_read(self) -> Iterable[str]:
        return cards.kinds()

    def _rows(self, kind: str) -> list[tuple[date, object]]:
        if kind == day_facts.KIND:
            return [(metrics.on_or_before(row.date, self.today), row) for row, _ in day_facts.of_days(self.s, self.user.id, self.first, self.last, self.today)]
        if kind in happened.MODELS:
            by_day = happened.on_days(self.s, self.user.id, self.first, self.last, self.today, one_today=True)[kind]
            return list({row.id: (day, row) for day in sorted(by_day, reverse=True) for row in by_day[day]}.values())  # once, on its first day here
        return super()._rows(kind)

    def _draws(self, kind: str, row) -> bool:
        """Not what the person never wants brought up, nor what their look leaves out."""
        self.quiet |= (out := self.log._thing_of(kind, [row]) in self.undrawn)
        return not out

    def drawn(self) -> dict | None:
        part, lines = self._day(self.days[0]) if len(self.days) == 1 else self._days()
        if part is None and len(lines) > 1 and len(self.days) > 1:  # with nothing to draw by its days, the first other thing is the card
            first, *lines = lines
            part = self._alone(first)
        lines = self.log._few(lines, cards.BESIDE if part else cards.ALONE)
        if part is None and len(lines) == 1:
            part, lines = self._alone(lines[0]), []
        return {"parts": [part] if part else [], "lines": [self.log._beside(line) for line in lines], **self.log._looks()} if part or lines else None

    def _alone(self, line: dict) -> dict:
        part = self.log._alone(line)
        return part if len(self.days) == 1 else {**part, "name": self._over_the_days(part["name"])}

    def _line(self, id_: str, name: str, figure: dict | None = None, words: str = "", was: dict | None = None) -> dict:
        """A line of what several entries come to."""
        self.log.told.append({key: value for key, value in {"id": id_, "figure": figure, "was": was}.items() if value})
        return {"mark": cards.SAME, "name": name, "words": words, "figure": "", "of": len(self.log.told) - 1}

    def _followed(self, day: date) -> list[dict]:
        """The rows of what the person follows, of 1 day, each with whether its day is whole."""
        new = [*self._of(food.KIND, day), *self._of(measure.KIND, day), *self._of(taken.KIND, day)]
        return places.followed(self.s, self.user, day, new, self.look, self.undrawn, read=(self.first, self.last), today=self.today)

    # ------------------------------------------------ 1 day

    def _day(self, day: date) -> tuple[dict | None, list[dict]]:
        things, rows = self._things(), self._followed(day)
        first = next((one for one in rows if one.row["day"]["value"] is not None), None)
        name = "Today" if day == self.today else self.log._day(day)
        if first is None:
            return self._to_come(name) if day == self.today and not self.entries else None, self.log._by_days(self._each(day, set()))
        row, over, lead = first.row, "left" not in first.row, things[first.row["id"]]
        missed = row.get("stands") == "over" or over and row.get("stands") == "left"
        stands = first.next["words"] if first.next and (lead.going(day) or not lead.torn(day)) and self._tells(missed) else ""
        said = over or not stands  # the answer is what the day came to, and a row with no more than that says it twice
        drawn = [one.row for one in rows if one is not first or not said or "target" in row]
        picture = places.bars([one | ({"torn": True} if things[one["id"]].torn(day) else {}) for one in drawn]) if self.look.size == STANDARD.size else None
        answer = {**row["day"], "words": places.with_name(row["day"]["words"], row["name"], row["day"]["unit"])} if said else {"words": stands.removesuffix(" today")}
        return places.part("day", name, answer,
                           [{"kind": "target", "words": stands}] if stands and over else (), (), picture,
                           cards._capital(lead.why(day))), self._each(day, {one.row["id"] for one in rows})

    def _to_come(self, name: str) -> dict | None:
        """Today with nothing in it yet: all that its targets leave, what the person put first the first."""
        first = figure_of(self.look.leads)
        said = [{"kind": "target", "words": self.targets.every[thing].left(value)}
                for thing, value in sorted(targets.now(self.s, self.user).items(), key=lambda one: one[0] != first)
                if self.targets.every[thing].days == 1 and thing not in self.undrawn]
        return places.part("day", name, {"words": said[0]["words"]}, said[1:], note="" if self.quiet else "Nothing logged yet") if said else None

    def _each(self, day: date, bars: set[str]) -> list[dict]:
        """A line for each meal and each other entry of a day, less what its bars say: those of food say what was said of the food. With bars the card is named by
        the day, and no line is."""
        out, on = [], self.log._on(day)
        for kind in self.entries:
            for some in self._apart(kind, self._of(kind)):
                if kind == measure.KIND and rules.link_name(some[0].kind) in bars or kind == day_facts.KIND and some[0].name == days.FOOD and bars & places.COLUMN_OF.keys():
                    continue
                for line in self.log._lines({"kind": kind, "ids": [e.id for e in some]}, some):
                    if "of" in line:
                        self.log.told[line["of"]].pop("day", None)
                    out.append({**line, "mark": cards.SAME, **({"name": line["name"].removesuffix(on)} if bars else {})})
        return out

    def _apart(self, kind: str, some: list) -> list[list]:
        """The entries of a kind, as many as make a line: a meal's foods are 1, and so is all that adds up, and 1 thing taken or done."""
        by: dict = {}
        for e in some:
            one = (e.meal if kind == food.KIND else e.kind if kind == measure.KIND and e.kind in measure.ADDING else
                   taken.counted_in(self.s, e) if kind == taken.KIND else e.id)
            by.setdefault(one, []).append(e)
        return [by[meal] for meal in rules.MEALS if meal in by] if kind == food.KIND else [*by.values()]

    # ------------------------------------------------ several days

    def _in_order(self, things: Mapping[str, _Thing]) -> list[_Thing]:
        """What the person follows on any of the days, in their order."""
        held: dict[str, places.Followed] = {}
        for day in self.days:
            for one in self._followed(day):
                if one.row["id"] not in held or "target" in one.row:
                    held[one.row["id"]] = one
        order = [*self.look.order]
        rows = sorted(held.values(), key=lambda one: order.index(one.row["id"]) if one.row["id"] in order else len(order))
        return [things[one.row["id"]] for one in places._in_order(rows, self.look)]

    def _days(self) -> tuple[dict | None, list[dict]]:
        things = self._things()
        followed = self._in_order(things)
        lead = next((thing for thing in followed if thing.known), None)
        others = [thing for thing in (*followed, *(thing for id_, thing in things.items() if thing not in followed and id_ not in places.COLUMN_OF))
                  if thing is not lead]
        lines = [line for thing in others if (line := self._thing_line(thing, lead))]
        said = {self.log.told[line["of"]]["id"] for line in lines} | ({lead.id} if lead else set())
        return lead and self._lead(lead), lines + self._kinds(said)

    def _thing_line(self, thing: _Thing, lead: _Thing | None) -> dict | None:
        """The line of another thing: its average, or on how many days it was logged where the card does not say that already."""
        if average := thing.average():
            judged, met = self._met(thing)
            rests = "" if met and judged == len(thing.whole) else f"Average of {len(thing.whole)} full days"
            return self._line(thing.id, thing.name, average, ". ".join(filter(None, (rests, met))))
        read_off = thing.id in {rules.link_name(kind) for kind in rules.MEASUREMENTS if kind not in measure.ADDING}
        if read_off or not thing.known or lead and {lead.id, thing.id} <= places.COLUMN_OF.keys():
            return None  # said by _kinds, or with no figure at all, or of the same food as the part, which has said its days
        return self._line(thing.id, thing.name, words=self._logged(thing))

    def _kinds(self, said: set[str]) -> list[dict]:
        """A line for each other thing of the days, by its kind. said: the names of what is on the card already."""
        out, single, counted = [], [], False  # counted: whether a line has every workout, those with no details too (_done)
        over = {kind: thing for kind, name in ENTRY_OF.items() if (thing := pieces.piece(name)).daily in _OVER}
        for kind in sorted(self.entries, key=lambda kind: [*_OVER].index(over[kind].daily) if kind in over else len(_OVER)):
            some = [e for e in self._of(kind) if self.log._id_of(kind, [e]) not in said]
            if kind == food.KIND or not some:
                continue
            if kind == taken.KIND:
                # one whose amount the card says by its days has been said
                out += [self._took(held) for held in self._apart(kind, some) if self.log._leads(held) not in said]
                continue
            if kind in over:
                out.append(_OVER[over[kind].daily](self, over[kind], some))
                counted |= over[kind].daily == "happens" and not pieces.narrower(over[kind].name)
                continue
            by: dict[str, list] = {}
            for e in some:
                if not (counted and days.is_workout(e)):
                    by.setdefault(self.log._id_of(kind, [e]), []).append(e)
            for id_, held in by.items():
                if self.log._figure_of(kind, held):  # read off, and not done: where it is now, and where it was
                    first, last = (self.log._figure_of(kind, [e]) for e in (held[0], held[-1]))
                    out.append(self._line(id_, cards.SAYS[kind](self.log, held)[0], last, was=first if first != last else None))
                else:
                    single += [line | {"mark": cards.SAME} for e in held if not (kind == day_facts.KIND and e.name == days.FOOD and said & places.COLUMN_OF.keys())
                               for line in self.log._lines({"kind": kind, "ids": [e.id]}, [e])]
        return out + self.log._by_days(single)

    def _took(self, some: list) -> dict:
        """How many of 1 thing they took or did, and on which days."""
        held = taken.come_to(self.s, some)
        return self._line(things.id_of(held.thing), cards._capital(held.thing.name), places.done(held.count, held.one, held.many),
                          self.log._days(sorted({metrics.on_or_before(e.date, self.today) for e in some})))

    def _done(self, thing: pieces.Piece, some: list) -> dict:
        """What was done, by how often and on which days. A day said to be trained with no details is a workout too (days.unsure)."""
        on = {metrics.on_or_before(e.date, self.today) for e in some}
        told = set() if pieces.narrower(thing.name) else days.unsure(days.trained(self.s, self.user.id, self.first, self.last, self.today))
        count = len(some) + len(told)
        return self._line(thing.name, thing.name.capitalize(), places.done(count, thing.name, formatting.show(count, "count")), self.log._days(sorted(on | told)))

    def _moved(self, thing: pieces.Piece, some: list) -> dict:
        """What was done for some time, by all of it and its names."""
        total = sum(e.minutes for e in some)
        return self._line(thing.name, thing.name.capitalize(), places.done(total, thing.unit, formatting.show(total, "minutes")), places.listed(list(dict.fromkeys(e.exercise.name for e in some))))


# What several entries come to over some days, by what their thing does in a day (pieces.Piece.daily), in the order of the lines. Any other
# kind is read off, or has a line of its own.
_OVER: dict[str, Callable[[_Read, pieces.Piece, list], dict]] = {"happens": _Read._done, "amount": _Read._moved}
