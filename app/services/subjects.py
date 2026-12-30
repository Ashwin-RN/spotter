"""What a note is about: the names a person or an assistant gives, as they are stored, shown and met (contract notebook, B).

A name is stored as "<sort>:<key>" (migrations/notebook_v1.py). One that Spotter knows is stored as that thing: a part of the
body (part), kit (kit), a figure Spotter works out (figure), a sort of activity (sort), a lift or an activity (lift, own:<id>
for one of the person's own) or a family of lifts (family). Any other is the person's own word (word), its case and spaces
folded. No name is unknown, and none is refused but for its length.

near says how near two names are: the same thing, then a lift and its family, an activity and its sort or a part of the
body and its tape, then a part of the body and what works it. nearness adds that up over two lists, and meets, whether there
is any, is the one rule every reader of notes asks. same is the narrower one a drop asks. The words of a note are never read
here.

A limit can also hold figures the person never wants brought up (contract one-read, E), each as a name of its own sort
(unsaid): unsaid:food. It is no subject: of takes them off, and unsaid gives them.

spoken finds the names Spotter knows in a question, asked_about those less the ones it says to leave out, asked_for the figures it
asks for by name, and without is what is left of an answer once its sentences and fields about some figures are out: a sentence of Spotter's is
about the figures it names.

The person's own exercises are read from rules.OWN, which whoever holds the account loads (common.own)."""
import functools
import re
from collections.abc import Iterable

from app import exercises, pieces, reading, rules
from app.services import exercises_own

ABOUT_MAX, NAME_MAX = 12, 64  # the names of one note, and the characters of one: caps, not measured
# A part of the body with the muscles it is: a muscle of the exercise list, the knee by those around it, or an area of them.
REGIONS = {**{m: (m,) for m in exercises.MUSCLE_NAMES}, "knee": ("quadriceps", "hamstrings", "calves")}
PARTS = {**exercises.AREAS, **REGIONS,
         **{word: tuple(m for area in areas for m in exercises.AREAS[area]) for word, areas in exercises.WIDER.items()}}
OF_BODY = ("lift", "family", "part")
TAPES = {f"part:{area}": f"figure:{rules.link_name(kind)}" for kind, area in exercises.TAPE.items()}  # a part: what is measured of it
_NO_FIGURE = ("lift", "activity", "area", "muscles", "events", "days-said", "test")  # pieces that are no figure of one thing
_FIGURE_WORDS = {"calories": "food", "kcal": "food", "meals": "food", "diet": "food", "eat": "food", "eating": "food",
                 "cals": "food", "deficit": "food", "surplus": "food", "maintenance": "food",
                 "training": "workouts", "body weight": "weight", "bodyweight": "weight", "weigh": "weight", "weighed": "weight",
                 "heavy am i": "weight", "climbing": "climbs", "sleeping": "sleep", "slept": "sleep",
                 "hydration": "water", "rhr": "resting-heart-rate", "resting hr": "resting-heart-rate",
                 "resting pulse": "resting-heart-rate"}
# The words of a figure that say what a person does or has, and do not ask for the figure itself.
_DONE = frozenset(("food", "foods", "meal", "meals", "diet", "diets", "eat", "eats", "eating", "training", "trainings", "workout",
                   "workouts", "climbing", "climbings"))
_SIDES = frozenset(("left", "right", "both", "side", "sides"))
# Words that hold a figure's name and are about something else: nothing here, or these. What is on the bar is no body weight, and
# the fat a person loses is not the fat they eat.
_BODY_FAT = ("word:body fat", "figure:weight")
_NOT_IT = {**dict.fromkeys(("heaviest weight", "weight kg", "weight lb", "start weight", "weight to log", "next weight",
                            "next step", "next steps"), ()),
           **dict.fromkeys(("body fat", "bodyfat", "belly fat", "fat loss", *(f"{verb} fat" for verb in (
               "lose", "losing", "lost", "burn", "burning", "burned", "drop", "dropping", "dropped"))), _BODY_FAT)}
_ON_THE_BAR = frozenset(("weight", "weights"))  # said with a lift, this is the lift's
OWN_WORDS = frozenset(("description", "notes", "name"))  # fields of an answer that hold what the person typed
WORDS_MAX = 4  # the most words of a sentence that are read as one name
UNSAID = "unsaid:"  # a figure a limit keeps quiet, before its key
# Words that keep out what stands after them in the same part of a sentence, those that go on with the names before them, and
# where a part ends. My weight without calories asks for the weight.
_KEEPS_OUT = re.compile(r"\b(?:without|no|not|never|nor|don\W?t|skip(?:ping)?|except|exclud(?:e|ing)|ignor(?:e|ing)|omit(?:ting)?|"
                        r"hid(?:e|ing)|leav(?:e|ing)\b.*\bout|keep\b.*\b(?:out|private|quiet)|(?:other|apart|aside) (?:than|from))\b", re.IGNORECASE)
_AND = frozenset(("and", "or", "nor", "my", "the", "any"))
_ENDS = re.compile(r"[.?!;:\n]+|\bbut\b", re.IGNORECASE)


@functools.cache
def _known() -> dict[str, str]:
    """{a folded word: the name it is stored as}, each word with a last s more or less. Of a word that says two things the
    first here holds: a part of the body, kit, a figure, a sort of activity."""
    sorts = ({part: f"part:{part}" for part in PARTS},
             {word: f"part:{part}" for word, part in reading._REGION_WORDS.items()},
             {kit.replace("_", " "): f"kit:{kit}" for kit in exercises.EQUIPMENT if kit not in ("other", "bodyweight")},
             {p.name.replace("-", " "): f"figure:{p.name}" for p in pieces.PIECES if p.edits and p.name not in _NO_FIGURE},
             {word: f"figure:{name}" for word, name in _FIGURE_WORDS.items()},
             {word: f"sort:{sort}" for sort, words in pieces.CATEGORIES.items() for word in words})
    found = {}
    for words in sorts:
        also = {word[:-1] if word.endswith("s") else word + "s": name for word, name in words.items() if not word.endswith("ss")}
        found = {**also, **words, **found}
    return found


# ---------------------------------------------------------------- a name as said, and as stored

def _part_with_a_side(word: str) -> str | None:
    """The part of the body a folded name says with its side, as left shoulder does, or None for any other name."""
    words = word.split()
    if not _SIDES & set(words):
        return None
    both = {"and"} if {"left", "right"} <= set(words) else set()
    name = _known().get(" ".join(w for w in words if w not in _SIDES | both))
    return name if name and name.startswith("part:") else None


def stored(name: str) -> list[str]:
    """What one name is stored as: one name, or one for each family of a plain word of several, such as row."""
    word = reading.key(name)
    known = _known().get(word) or _part_with_a_side(word)
    if known:
        return [known]
    hit, plain, candidates = rules.find_exercise(name, _exercise_names())
    if hit:
        own = rules.own_row(hit)
        return [f"lift:{exercises_own.note_key(own.id) if own else exercises.BY_NAME[hit].key}"]
    if plain:
        moves = [exercises.BY_NAME[candidate] for candidate in candidates]
        return list(dict.fromkeys(f"family:{m.family}" if m.family else f"lift:{m.key}" for m in moves))
    return [f"word:{' '.join(name.casefold().split())}"]


def _exercise_names() -> list[str]:
    """Every name a lift or an activity is found by: Spotter's list, then the person's own."""
    return [m.name for m in exercises.MOVEMENTS] + list(rules.OWN.get().names().values())


def split(said) -> list:
    """The names of an about as sent: one text at its commas, a list as it came, and nothing blank."""
    said = said.split(",") if isinstance(said, str) else said if isinstance(said, list | tuple) else [said]
    return [name for name in said if name is not None and str(name).strip()]


def read(said, errors: list, field: str = "about") -> list[str]:
    """An about as sent, stored. What cannot be a name is said in errors."""
    given = split(said)
    if len(given) > ABOUT_MAX:
        errors.append(rules.error("invalid_field", f"{field} holds {len(given)} names: it takes {ABOUT_MAX}.",
                                  f"Send the {ABOUT_MAX} that matter most.", field=field))
        return []
    found = []
    for name in given:
        kept, wrong = rules.text(name, field, NAME_MAX) if isinstance(name, str) else (None, rules.error(
            "invalid_field", f"{field} is a list of names.", 'Send names, such as ["Bench Press", "shoulder"].'))
        if wrong or not rules.visible(kept):
            errors.append({**(wrong or rules.error("invalid_field", f"A name in {field} holds nothing that can be seen.",
                                                   "Send names in words.")), "field": field})
        else:
            found += stored(kept)
    return list(dict.fromkeys(found))


def side_not_said(said, text) -> str | None:
    """The first name that gives a part of the body a side the note's text does not: Spotter keeps the part, so the side
    stands in the text or nowhere."""
    spoken = reading._sides(reading._spoken(text)) if isinstance(text, str) else set()
    return next((name for name in split(said) if isinstance(name, str) and (word := reading.key(name)) not in _known()
                 and _part_with_a_side(word) and not reading._sides(word.split()) <= spoken), None)


def unsaid_read(said, errors: list, field: str = "unsaid") -> list[str]:
    """The figures a limit keeps quiet, as sent, stored. A name that is no figure of Spotter's is said in errors."""
    found = [TAPES.get(name, name) for name in read(said, errors, field)]
    if wrong := [name for name in split(said) if isinstance(name, str) and not all(
            TAPES.get(one, one).startswith("figure:") for one in stored(name))]:
        errors.append(rules.error("invalid_field", f"'{rules.quote(wrong[0])}' in {field} is no figure Spotter works out.",
                                  f"Send figures by name: {', '.join(figures())}.", field=field))
    return [UNSAID + name.partition(":")[2] for name in found if name.startswith("figure:")]


@functools.cache
def figures() -> tuple[str, ...]:
    """Every figure a note can be about, by its first name in words."""
    return tuple(dict.fromkeys(name.partition(":")[2].replace("-", " ") for name in (*_known().values(), *TAPES.values())
                               if name.startswith("figure:")))


def of(held) -> list[str]:
    """What a note is about, of the names it holds."""
    return [name for name in held if not name.startswith(UNSAID)]


def unsaid(held) -> list[str]:
    """The figures a note keeps quiet, by their keys."""
    return [name.removeprefix(UNSAID) for name in held if name.startswith(UNSAID)]


# ---------------------------------------------------------------- the names in a sentence

_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")


def _in_words(text: str, look) -> list[tuple[str, list[str]]]:
    """[(the words, the names)] that look knows in a text, each of the longest run of words there is, and no word in two."""
    words, out, at = _WORD.findall(str(text)), [], 0
    while at < len(words):
        for n in range(min(WORDS_MAX, len(words) - at), 0, -1):
            said = " ".join(words[at:at + n])
            if found := look(said):
                out.append((said, found))
                at += n
                break
        else:
            at += 1
    return out


def _parts(text: str, look) -> Iterable[tuple[bool, list[tuple[str, list]]]]:
    """(whether what is named in it is to be left out, what look knows in it) of each part of what a person asks. A part ends with
    its sentence, at a but and at a comma. After a comma, names alone go on with the part before: without calories, weight or
    sleep."""
    for sentence in _ENDS.split(str(text)):
        out = False
        for part in sentence.split(","):
            found = _in_words(part, look)
            named = [word for said, _ in found for word in said.split()]
            alone = named and not {word.casefold() for word in _WORD.findall(part)} - {*map(str.casefold, named), *_AND}
            keeps = _KEEPS_OUT.search(part)
            out = bool(keeps) or bool(out and alone)
            if keeps:
                yield False, _in_words(part[:keeps.start()], look)
                found = _in_words(part[keeps.start():], look)
            yield out, found


def _in_question(text: str) -> list[tuple[str, tuple[str, ...], bool]]:
    """[(the words, folded, the names, whether it says to leave them out)] Spotter knows in what a person asks, stored: no word
    of their own is one. The weight said with a lift is what is on the bar."""
    def look(said: str) -> list[tuple[str, ...]]:
        if (other := _NOT_IT.get(reading.key(said))) is not None:
            return [other]
        names = tuple(name for name in stored(said) if not name.startswith("word:"))
        return [names] if names else []
    found = [(reading.key(said), names, out) for out, held in _parts(text, look) for said, [names] in held]
    lifts = any(_is_lift(name) for _, names, _ in found for name in names)
    return [one for one in found if not (lifts and one[0] in _ON_THE_BAR)]


def spoken(text: str) -> list[str]:
    """The names Spotter knows in what a person asks, stored."""
    return list(dict.fromkeys(name for _, names, _ in _in_question(text) for name in names))


def asked_about(text: str) -> list[str]:
    """Those of spoken's names that a question is about, less the ones it says to leave out: How is my weight without the calories is
    about the weight, and I have no energy about nothing."""
    return list(dict.fromkeys(name for _, names, out in _in_question(text) if not out for name in names))


def asked_for(text: str) -> set[str]:
    """The figures a question asks for by name: How many calories, and not What should I eat, nor How am I doing without the
    calories."""
    return {figure.partition(":")[2] for said, names, out in _in_question(text)
            if not out and said not in _DONE and said not in _NOT_IT
            for name in names if (figure := TAPES.get(name, name)).startswith("figure:")}


def _figures_in(text: str) -> list[tuple[str, str]]:
    """[(the words, the figure's key)] of the figures a text of Spotter's names."""
    def look(said: str) -> list[str]:
        name = "" if reading.key(said) in _NOT_IT else _known().get(reading.key(said))
        return [TAPES.get(name, name)] if name is not None else []
    return [(said, name.partition(":")[2]) for said, [name] in _in_words(text, look) if name.startswith("figure:")]


def figures_in(text: str) -> set[str]:
    """The figures a text names, by their keys."""
    return {key for _, key in _figures_in(text)}


def _tells(text: str, unsaid_) -> bool:
    """Whether a field's name or a fact is one of these figures, and not only what a person did."""
    return any(key in unsaid_ and reading.key(said) not in _DONE for said, key in _figures_in(text))


def quiet(text: str, unsaid_) -> bool:
    """Whether a sentence or a name of Spotter's is about one of these figures."""
    return bool(unsaid_) and any(key in unsaid_ for _, key in _figures_in(text))


def sentences(text: str) -> list[str]:
    """The sentences of a text of Spotter's."""
    return re.split(r"(?<=[.?]) +(?=[^a-z ])", text)


def full_stops(text: str) -> str:
    """A text of Spotter's with no ";": what one joined is a sentence of its own."""
    return re.sub(r"; +(.)", lambda found: f". {found[1].upper()}", text)


def without(value, unsaid_):
    """An answer of Spotter's, or a part of one, without its sentences and its fields about these figures. What the person typed
    stays as it is."""
    if not unsaid_:
        return value
    if isinstance(value, str):  # one word is a name or a kind, and no sentence
        return " ".join(x for x in sentences(value) if not quiet(x, unsaid_)) if " " in value.strip() else value
    if isinstance(value, dict):
        return {name: held if name in OWN_WORDS else without(held, unsaid_) for name, held in value.items()
                if not _tells(name, unsaid_)}
    if isinstance(value, list | tuple):
        kept = [without(held, unsaid_) for held in value]
        return [x for x, was in zip(kept, value) if x or not was]
    return value


def facts_without(line: str, unsaid_) -> str:
    """A saved entry's own line, facts with a comma between, without those that name these figures: 1 food, on Sun 27 Dec."""
    kept = [fact for fact in line.rstrip(".").split(", ") if not _tells(fact, unsaid_)]
    return f"{', '.join(kept)}." if kept else ""


# ---------------------------------------------------------------- a stored name, shown

def _move(key: str):
    """The exercise list's row of a lift's key. For one of the person's own, that of the lift it is a kind of."""
    own_id = exercises_own.note_id(key)
    if own_id is None:
        return exercises.BY_KEY.get(key)
    own = rules.OWN.get().by_id(own_id)
    return exercises.BY_NAME.get(own.linked) if own and own.linked else None


def _is_lift(name: str) -> bool:
    """Whether a stored name is one lift, or a family of them, and no activity."""
    sort, _, key = name.partition(":")
    if sort != "lift":
        return sort == "family"
    own_id = exercises_own.note_id(key)
    row = _move(key) if own_id is None else rules.OWN.get().by_id(own_id)
    return row is not None and row.kind == "lift"


def kit_of(exercise: str) -> list[str]:
    """The kit a lift is done with, stored, by its name in the record."""
    found = [_move(name.partition(":")[2]) for name in stored(exercise) if name.startswith("lift:")]
    return [f"kit:{m.equipment}" for m in found if m and m.equipment]


def called(name: str, user_id: int) -> str | None:
    """A stored name as it is shown: a lift by its name, a family by its first lift's. None for one of the person's own
    exercises that is gone, or is another person's."""
    sort, _, key = name.partition(":")
    if sort == "lift" and (own_id := exercises_own.note_id(key)) is not None:
        mine = rules.OWN.get()
        own = mine.by_id(own_id) if mine.user_id == user_id else None
        return own.name if own else None
    if sort == "lift":
        return exercises.BY_KEY[key].name if key in exercises.BY_KEY else None
    if sort == "family":
        return exercises.FAMILIES[key][0].name if key in exercises.FAMILIES else None
    if name.startswith(UNSAID):
        return f"{sort}: {key.replace('-', ' ')}"
    return key if sort == "word" else key.replace("_", " ").replace("-", " ")


# ---------------------------------------------------------------- whether two are about the same

def _same(name: str) -> str:
    """A name as it is compared: an own word less a last s."""
    return name.removesuffix("s") if name.startswith("word:") else name


def _kin(name: str) -> set[str]:
    """A name with what it is one of: a lift's family, an activity's sort. A part of the body, with its tape."""
    sort, _, key = name.partition(":")
    if name in TAPES:
        return {name, TAPES[name]}
    move = _move(key) if sort == "lift" else None
    if move is None:
        return {name}
    if exercises_own.note_id(key) is None and move.family:
        return {name, f"family:{move.family}"}
    return {name, f"sort:{move.category}"} if move.category in pieces.CATEGORIES else {name}


def _muscles(name: str) -> set[str]:
    sort, _, key = name.partition(":")
    if sort == "part":
        return set(PARTS.get(key, ()))
    moves = [_move(key)] if sort == "lift" else exercises.FAMILIES.get(key, ()) if sort == "family" else [
        m for m in exercises.MOVEMENTS if m.kind == "cardio" and m.category == key] if sort == "sort" else ()
    return {muscle for m in moves if m for muscle in (*m.primary_muscles, *m.secondary_muscles, *m.works)}


SAME = 3


def near(one: str, other: str) -> int:
    """SAME for the same thing, 2 for one of the same family or sort or its tape, 1 for a part of the body and what works it,
    else 0."""
    if _same(one) == _same(other):
        return SAME
    if _kin(one) & _kin(other):
        return 2
    return int("part:" in (one[:5], other[:5]) and bool(_muscles(one) & _muscles(other)))


def nearness(some, others) -> int:
    """How near two lists of names are: each name of the first by the nearest of the second, added up."""
    return sum(max((near(one, other) for other in others), default=0) for one in some)


def meets(some, others) -> bool:
    """Whether two lists of names are about any one thing."""
    return nearness(some, others) > 0


def same(asked, others) -> bool:
    """Whether every name asked for is one of the others, the same thing and nothing near it (E2)."""
    return bool(asked) and all(any(near(one, other) == SAME for other in others) for one in asked)
