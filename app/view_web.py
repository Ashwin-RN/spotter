"""The page a link draws, /view: one page about whatever the person is talking about (Stage 10, the page contract).

web.view_page has let the person through and read the link; view(user_id, ask) gives what view.html prints. Every figure
and every sentence about one is page_reads': here is only what stands beside them, which is where each word leads, the
page's days in words, which entries can be changed and where, and the points of the lines as a table.

A sentence loses its thing's name where the heading or the title right above it is that name ("Chest: 96 sets." under
Chest): the name is printed once. Nothing else of a sentence is touched.

Every address is built from what the link was read as, by pieces.query: never a word that was sent. No word of a kind of
entry or measurement is written here: they come with the Reads."""
import re
from dataclasses import replace
from datetime import date, timedelta

from markupsafe import Markup

from app import charts, db, exercises, formatting, links, metrics, pieces, rules, web
from app.models import User
from app.pieces import Ask, Drawing, Read
from app.services import areas, page_reads, spells

# A period of pieces.PERIODS as a choice, and as the page's own line says it.
PERIOD_WORDS = {"1w": ("1 week", "The last week"), "4w": ("4 weeks", "The last 4 weeks"),
                "12w": ("12 weeks", "The last 12 weeks"), "1y": ("1 year", "The last year"), "all": ("All", "All there is")}
# The ready pages as a way there, and which of them a page about one thing leads to: by its piece's name, else what it is
# about. The page a thing is part of comes first.
WIDER_WORDS = {"body": "The whole body", "progress": "Every lift", "goals": "All goals",
               "trends": pieces.TITLES["trends"]}
WIDER = {"area": ("body",), "lift": ("progress", "body"), "activity": ("trends",), "goal": ("goals",), "body": ("progress",),
         "progress": ("body",), "muscles": ("body",), "sets": ("body", "progress"), "volume": ("progress",),
         "weight": ("trends", "body"), "food": ("trends",), "workouts": ("trends", "progress"), "goals": ("progress", "body"),
         "trends": ("progress", "body")}
# A tape by its link name, and the area it is measured at.
TAPES = {rules.link_name(kind): area for kind, area in exercises.TAPE.items()}
NO_YEAR_LEFT_OUT = date.min  # formatting leaves out today's year: with this one it leaves out none


def _unnamed(name: str | None, sentence: str) -> str:
    """The sentence without the name it starts with, when that name stands right above it."""
    rest = re.sub(rf"\A{re.escape(name)}(?:: |, | (?=[0-9]))", "", sentence) if name else sentence
    return rest if rest == sentence else rest[:1].upper() + rest[1:]


def _held(text: str) -> str:
    """An entry's sets with each weight held to its reps, so a line never ends in the middle of "85 kg x 5"."""
    return text.replace(" \u00d7 ", "\u00a0\u00d7\u00a0")


def _day(read: Read) -> date | None:
    """The one day a Read is of, or None."""
    last = (read.which or "").rpartition(":")[2]
    return date.fromisoformat(last) if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", last, re.ASCII) else None


class _Page:
    """One page: what was read, and where its words lead."""

    def __init__(self, ask: Ask, held: page_reads.Shown):
        self.ask, self.today, self.first, self.last, self.own_first = ask, held.today, held.first, held.last, held.own_first
        self.title, self.lead, self.drawings, self.names = held.title, held.lead, held.drawings, held.names
        self.under = dict(held.under)  # what is still to be said under a lift
        self.here = web.view_path(ask)
        self.wants = [w for w in ask.wants if not w.out]
        self.days = bool(self.wants) and self.wants[0].name == pieces.ONE_DAY
        dated = {w.day for w in self.wants}
        # The days all of it is about, when it is about certain days: the ask's, or the one day every name is of.
        self.on = ask.on or ((*dated, *dated) if len(dated) == 1 and None not in dated and not ask.questions else None)
        self.asked = [*(pieces.link_name(w) for w in self.wants), *(f"{pieces.QUESTION.name}:{n}" for n, _ in
                                                                    enumerate(ask.questions, 1))]
        self.placed: set[str] = set()  # the entries drawn so far: an entry's place is where it is first
        self.linked: set[str] = set()  # the pages the drawings lead to
        self.told: list[tuple[str, str]] = []  # (its id, a figure's own words), for the fold-out at the end

    # ------------------------------------------------ where a word leads

    def address(self, ask: Ask) -> str | None:
        """The link of an ask, or None when no link can say it or it is this page."""
        try:
            path = web.view_path(ask)
        except pieces.NoLink:
            return None
        return None if path == self.here else path

    def to(self, name: str) -> str | None:
        """The page of one thing by its link name, over the same time. A day's page leads to how a thing is going, and what
        has a time of its own keeps it unless this page was given one."""
        ask = pieces.read_link(f"show={name}", self.today)
        if ask is None or ask.dropped:
            return None
        if not self.days and ask.on is None:
            own = ask.wants[0].name in ("goal", "goals", pieces.ONE_DAY)
            ask = replace(ask, on=self.ask.on, over=self.ask.over if own else pieces.period(self.ask))
        return self.address(ask)

    def to_days(self, first: date, last: date) -> str | None:
        """This page about other days. A day alone that is today is Today's own page, which moves on with the calendar."""
        if self.ask.on is None and self.on is not None:  # each name has its own day, so each gets the other one
            return self.address(replace(self.ask, wants=tuple(w if w.out else replace(w, day=last) for w in self.ask.wants)))
        one = first == last == self.today and len(self.wants) == 1 and self.days and not self.ask.questions
        return self.address(replace(self.ask, on=None if one else (first, last)))

    def areas(self) -> dict[str, str]:
        """Each area's page, for the body and the list under it. The area this page is about leads to the page itself."""
        return {area: self.to(f"area:{area}") or self.here for area in exercises.AREAS}

    # ------------------------------------------------ the page's days

    def when(self) -> str:
        """What days the page is about, unless its title says so."""
        over = pieces.period(self.ask)
        dates = formatting.days(self.first, self.last, NO_YEAR_LEFT_OUT)
        if self.on is not None:  # a drawing of one day's own has the day as its heading
            return "" if self.days or self.ask.on is None else dates
        if self.days:
            today = formatting.day(self.today, NO_YEAR_LEFT_OUT)
            return f"{today}. For the rest, the last 12 weeks, {dates}" if self.over_time() else today
        if self.ask.on is None and not self.over_time():
            return ""
        if over in PERIOD_WORDS:
            return f"{PERIOD_WORDS[over][1]}, {dates}"
        return f"The last {over.removesuffix('w')} weeks, {dates}" if isinstance(over, str) else dates

    def over_time(self) -> bool:
        """Whether how far back changes anything here: not on a page of certain days alone, nor of answers whose own rule
        says how far back they look (each says its days)."""
        return self.ask.on is None and (bool(self.ask.questions) or any(
            w.name != pieces.ONE_DAY and w.day is None and not self._own(w) for w in self.wants))

    @staticmethod
    def _own(want: pieces.Want) -> bool:
        row = want.by and pieces.answer(want.name, want.by)
        return bool(row and row.own)

    def periods(self) -> list[tuple[str, str | None]]:
        """(its words, its address), the one in use with no address. The subject's own, or one asked for, that is none of
        the five stands after them."""
        if not self.over_time():
            return []
        over = pieces.period(self.ask) or (pieces.SPAN if self.days else None)

        def since(first: date) -> str | None:
            return next((name for name, days in pieces.PERIODS.items()
                         if days and first == self.today - timedelta(days=days - 1)), None)

        used = over if isinstance(over, str) else since(over or self.first)
        out = [(words, None if name == used else self.address(replace(self.ask, over=name)))
               for name, (words, _) in PERIOD_WORDS.items()]
        if used not in PERIOD_WORDS:
            out.append((f"{used.removesuffix('w')} weeks" if used else
                        f"Since {formatting.days(self.first, self.first, self.today)}", None))
        elif self.own_first is not None and since(self.own_first) is None:
            out.append((f"Since {formatting.days(self.own_first, self.own_first, self.today)}",
                        self.address(replace(self.ask, over=None))))
        return out

    def beside(self) -> list[tuple[str, str]]:
        """The ways to other days: the day before, the day after, and the same for today."""
        if not self.days and self.on is None:
            return []
        first, last = self.on or (self.today, self.today)
        out = []
        if first == last:
            out.append(("Day before", self.to_days(first - timedelta(days=1), first - timedelta(days=1))))
            if last < self.today:
                out.append(("Day after", self.to_days(last + timedelta(days=1), last + timedelta(days=1))))
        if last < self.today:
            out.append(("The same for today", self.to_days(self.today - (last - first), self.today)))
        return [(words, href) for words, href in out if href]

    def moves(self) -> list[tuple[str, str]]:
        """The ways on, after parts: what each line is of and what a goal is about, then the wider pages, without those that
        something above leads to."""
        out = []
        if self.days:
            first, last = self.ask.on or (self.today, self.today)
            monday = metrics.week_start(last)
            if first == last and monday < min(monday + timedelta(days=6), self.today):
                out.append(("This week" if monday == metrics.week_start(self.today) else "That week",
                            self.to_days(monday, min(monday + timedelta(days=6), self.today))))
        lines = [r for d in self.drawings if d.picture == "strips" and len({pieces.strip_of(r) for r in d.data}) > 1
                 for r in d.data]
        halves = [r for w in self.wants if w.by for d in self.drawings for r in d.data if "~" not in pieces.read_name(r)]
        goals = [r for d in self.drawings if d.heading is None for r in d.data if r.piece.about == "goal"]
        for read in [*lines, *halves, *goals]:
            out.append((read.said, self.to(pieces.strip_of(read))))
        subject = self.wants[0] if self.wants else None
        if subject is not None:
            piece = pieces.piece(subject.name)
            if piece.about == "area" and subject.name != "area":  # a tape: the place it is measured at
                out += [(f"The {TAPES[subject.name]} area", self.to(f"area:{TAPES[subject.name]}")),
                        (WIDER_WORDS["body"], self.to("body"))]
            for name in WIDER.get(subject.name, WIDER.get(piece.about, ())):
                out.append((WIDER_WORDS[name], self.to(name)))
        if any(r.piece.name == "goal" for d in self.drawings for r in d.data):
            out.append((WIDER_WORDS["goals"], self.to("goals")))
        if any(w.name == "notes" for w in self.wants):
            out.append(("Change a note", web.on_page(links.notes_page())))
        seen: dict[str, str] = {}
        for words, href in out:
            if href and href not in seen.values() and href not in self.linked:
                seen.setdefault(words, href)
        return list(seen.items())

    # ------------------------------------------------ the drawings

    def heading(self, drawing: Drawing) -> tuple[str | None, str | None]:
        """(a drawing's name, where it leads): the thing's own page, or the day's. A thing that was asked for beside another
        and that compose leaves to its title has its own name here, since the title is the first one's."""
        read = next((r for r in drawing.data if r.piece.about != "goal"), drawing.data[0] if drawing.data else None)
        name = drawing.heading
        if read is None:
            return name, None
        if name is None and drawing.picture != "strips" and pieces.read_name(read) in self.asked[1:]:
            name = read.said
        day = _day(read)
        return name, self.to(f"{pieces.ONE_DAY}:{day.isoformat()}" if day else pieces.strip_of(read)) if name else None

    def strips(self, drawing: Drawing) -> dict[str, tuple[Markup | None, Markup | None]]:
        """charts.strips_svg's words: each strip of a thing with a page of its own starts with its name, which leads there,
        as the areas do; a strip of what the page itself is about has no need of it. What is said under one lift is under its
        strip."""
        reads: dict[str, list[Read]] = {}
        for read in drawing.data:
            reads.setdefault(pieces.strip_of(read), []).append(read)
        out = {}
        for strip, held in reads.items():
            href, name, over = self.to(strip), held[0].said, None
            if href:
                self.linked.add(href)
                says = " ".join(_unnamed(name, s) for r in held for s in r.says)
                line = next((points for r in held for label, points in r.series or () if not label), ())
                latest = next((p[2] for p in reversed(line) if p[1] is not None and self.first <= p[0] <= self.last), None)
                link = Markup('<a href="{}">{}</a>').format(href, charts.together(name))
                over = Markup('<p class="strip-says named">{} {}</p>').format(link, charts.together(says))
                if latest and not says:
                    over = Markup('<p class="strip-name named"><span>{}</span> <b>{}</b></p>').format(link, charts.together(latest))
            note = self.under.pop(strip, None)
            out[strip] = (over, Markup('<p class="strip-says">{}</p>').format(charts.together(note)) if note else None)
        return out

    def sections(self, read: Read, alone: bool) -> list[dict]:
        """A Read's entries under their headings, neighbours with one heading together: [{heading, href, lines: [{text,
        place, change}]}]. An entry that is several lines, such as a workout's lifts, has its place at the first of them, and
        after the last a line of its own that says the change is to all of them. alone: no other Read of its drawing has
        entries, so lines with no heading need no word of whose they are."""
        entries = read.entries or ()
        of_day = _day(read) is not None
        lines_of: dict[str, int] = {}
        places = [web.entry_place(e["kind"], e["id"]) if e["kind"] in web.page_kinds() else None for e in entries]
        for place in filter(None, places):
            lines_of[place] = lines_of.get(place, 0) + 1
        out: list[dict] = []

        def add(heading: str | None, href: str | None, **line) -> None:
            if not out or out[-1]["heading"] != heading:
                out.append({"heading": heading, "href": href, "lines": []})
            out[-1]["lines"].append(line)

        for at, (e, place) in enumerate(zip(entries, places)):
            heading, text, href = e["heading"], e["text"], None
            if heading:
                name = self.names.get(heading) if e["kind"] in page_reads.EXERCISED else None
                href = self.to(name) if name else None
            elif not alone and not of_day:
                heading, href = read.said, self.to(pieces.read_name(read))
            elif e["date"] and not of_day:  # one of several days' lines: its day is its heading
                day = date.fromisoformat(str(e["date"]))
                said = formatting.day(day, self.today)
                if text.startswith(f"{said}: "):
                    heading, text, href = said, text.removeprefix(f"{said}: "), self.to(f"{pieces.ONE_DAY}:{day}")
            first = place is not None and place not in self.placed
            if first:
                self.placed.add(place)
            if href:
                self.linked.add(href)
            change = None
            if place and place not in places[at + 1:]:
                change = {"kind": e["kind"], "id": e["id"], "revision": e["revision"], "edit": e["kind"] in web.EDIT_FIELDS}
            several = place is not None and lines_of[place] > 1
            add(heading, href, text=_held(page_reads.noted(text, e.get("note"))), place=place if first else None, change=None if several else change)
            if several and change:
                add(None, None, text=f"All of this {web.page_words()[e['kind']].lower()}", place=None, change=change)
        return out

    def parts(self) -> list[dict]:
        """The drawings in their order, each with what its partial takes. Neighbours that are a name and its sentences alone
        are one list, so eight of them read as one thing. What is said under one lift follows its strip, or its sentences when
        it has no line, and what a figure shows in words goes to the fold-out at the end. rests: what stands beside each answer, as
        (whose it is, where there are several, its sentences), folded under the picture."""
        out: list[dict] = []
        for drawing in self.drawings:
            name, href = self.heading(drawing)
            if href:
                self.linked.add(href)
            if drawing.picture == "figure":
                drawing = self.figure(drawing)
            drawing = replace(drawing, says=tuple(_unnamed(name, s) for s in drawing.says),
                              data=tuple(replace(r, says=tuple(_unnamed(name, s) for s in r.says)) for r in drawing.data))
            rests = [r for r in drawing.data if r.rest]
            strips = self.strips(drawing) if drawing.picture == "strips" else None
            if strips is None:
                noted = [self.under.pop(pieces.strip_of(r)) for r in drawing.data if pieces.strip_of(r) in self.under]
                drawing = replace(drawing, says=(*drawing.says, *noted))
            says = (*drawing.says, *(s for r in drawing.data for s in r.says))
            part = {"id": drawing.id, "state": drawing.state, "heading": name, "href": href, "drawing": drawing,
                    "of_day": bool(name) and all(_day(r) for r in drawing.data),
                    "row": (drawing.id, name, href, says) if name and href and drawing.picture is None and not self.days
                    and not rests else None,
                    "rests": [(r.said if len(rests) > 1 else None, r.rest) for r in rests],
                    "strips": strips,
                    "entries": [s for r in drawing.data
                                for s in self.sections(r, sum(bool(x.entries) for x in drawing.data) < 2)]}
            if part["row"] and out and "rows" in out[-1]:
                out[-1]["rows"].append(part["row"])
            else:
                out.append({"rows": [part["row"]]} if part["row"] else part)
        return out

    def figure(self, drawing: Drawing) -> Drawing:
        """A figure without the sentence that says every muscle it shades, which is kept for the fold-out. On a page of the
        muscles alone that sentence came as the lead; a ready page's lead is its own and stays."""
        shown = [g["text"] for r in drawing.data for g in r.groups or () if g["value"]]

        def tells(sentence: str) -> bool:
            return bool(shown) and all(text in sentence for text in shown)
        ready = bool(self.wants) and self.wants[0].by is None and self.wants[0].name in pieces.READY
        said = [*filter(tells, (*(() if ready else (self.lead,)), *drawing.says, *(s for r in drawing.data for s in r.says)))]
        if not said:
            return drawing
        self.told.append((f"{drawing.id}-words", " ".join(said)))
        self.lead = "" if not ready and tells(self.lead) else self.lead
        return replace(drawing, says=tuple(s for s in drawing.says if not tells(s)),
                       data=tuple(replace(r, says=tuple(s for s in r.says if not tells(s))) for r in drawing.data))

    def lines(self) -> list[tuple[str, list[tuple[str, str]]]]:
        """Every point of every line drawn: (whose line, [(the first day of its mark, the figure in words)])."""
        out = []
        for drawing in self.drawings:
            for read in drawing.data if drawing.picture == "strips" else ():
                for label, points in read.series or ():
                    rows = [(formatting.day(p[0], self.today), p[2]) for p in points if p[1] is not None]
                    if rows:
                        out.append((f"{read.said}, {label}" if label else read.said, rows))
        return out

    def sources(self) -> set[str]:
        """Where figures in the entries shown come from, when the person did not give them."""
        return {e["source"] for d in self.drawings for r in d.data for e in r.entries or () if e.get("source")}


def _then(user_id: int, held: page_reads.Shown) -> list[spells.Spell]:
    """What was going on in the page's days, to mark on its lines. The page is the person's own, whoever made its link, so
    their private notes are among them."""
    if not any(d.picture == "strips" for d in held.drawings):
        return []
    with db.new_session() as s:
        return spells.of(s, s.get(User, user_id), held.first, held.last, True, today=held.today)


def view(user_id: int, ask: Ask) -> dict:
    """What view.html prints, or {error, message, fix}."""
    held = page_reads.shown(user_id, ask)
    if isinstance(held, dict):
        return held
    page = _Page(ask, held)
    parts, sources = page.parts(), page.sources()  # first: they say what the rest need not
    return {"title": page.title, "when": page.when(), "periods": page.periods(), "beside": page.beside(),
            "lead": _unnamed(page.title, page.lead), "paragraphs": held.paragraphs, "parts_shown": parts, "areas": page.areas(),
            "spells": _then(user_id, held),
            "area": areas.places(page.wants[0].which) if page.wants and page.wants[0].name == "area" else (),
            "moves": page.moves(), "told": page.told, "lines": page.lines(), "first": page.first, "last": page.last,
            "today": page.today, "read_at": held.at, "back": page.here, "shows_estimate": page_reads.MET in sources,
            "shows_usda": "usda" in sources,
            "failed": any(r.state == "failed" for d in page.drawings for r in d.data)}
