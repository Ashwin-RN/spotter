"""What a note is about: the names a person or an assistant gives, as they are stored, shown and met (contract notebook, B).

A name is stored as "<sort>:<key>" (migrations/notebook_v1.py). One that Spotter knows is stored as that thing: a part of the
body (part), kit (kit), a figure Spotter works out (figure), a sort of activity (sort), a lift or an activity (lift, own:<id>
for one of the person's own) or a family of lifts (family). Any other is the person's own word (word), its case and spaces
folded. No name is unknown, and none is refused but for its length.

near says how near two names are: the same thing, then a lift and its family or an activity and its sort, then a part of the
body and what works it. nearness adds that up over two lists, and meets, whether there is any, is the one rule every reader
of notes asks. same is the narrower one a drop asks. The words of a note are never read here.

The person's own exercises are read from rules.OWN, which whoever holds the account loads (common.own)."""
import functools

from app import exercises, pieces, reading, rules
from app.services import exercises_own

ABOUT_MAX, NAME_MAX = 12, 64  # the names of one note, and the characters of one: caps, not measured
# A part of the body with the muscles it is: a muscle of the exercise list, the knee by those around it, or an area of them.
REGIONS = {**{m: (m,) for m in exercises.MUSCLE_NAMES}, "knee": ("quadriceps", "hamstrings", "calves")}
PARTS = {**exercises.AREAS, **REGIONS,
         **{word: tuple(m for area in areas for m in exercises.AREAS[area]) for word, areas in exercises.WIDER.items()}}
OF_BODY = ("lift", "family", "part")
_NO_FIGURE = ("lift", "activity", "area", "muscles", "events", "days-said", "test")  # pieces that are no figure of one thing
_FIGURE_WORDS = {"calories": "food", "kcal": "food", "meals": "food", "diet": "food", "eat": "food", "eating": "food",
                 "training": "workouts", "body weight": "weight", "bodyweight": "weight", "climbing": "climbs"}
_SIDES = frozenset(("left", "right", "both", "side", "sides"))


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


# ---------------------------------------------------------------- a stored name, shown

def _move(key: str):
    """The exercise list's row of a lift's key. For one of the person's own, that of the lift it is a kind of."""
    own_id = exercises_own.note_id(key)
    if own_id is None:
        return exercises.BY_KEY.get(key)
    own = rules.OWN.get().by_id(own_id)
    return exercises.BY_NAME.get(own.linked) if own and own.linked else None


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
    return key if sort == "word" else key.replace("_", " ").replace("-", " ")


# ---------------------------------------------------------------- whether two are about the same

def _same(name: str) -> str:
    """A name as it is compared: an own word less a last s."""
    return name.removesuffix("s") if name.startswith("word:") else name


def _kin(name: str) -> set[str]:
    """A name with what it is one of: a lift's family, an activity's sort."""
    sort, _, key = name.partition(":")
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
    moves = [_move(key)] if sort == "lift" else exercises.FAMILIES.get(key, ()) if sort == "family" else ()
    return {muscle for m in moves if m for muscle in (*m.primary_muscles, *m.secondary_muscles)}


SAME = 3


def near(one: str, other: str) -> int:
    """SAME for the same thing, 2 for one of the same family or sort, 1 for a part of the body and what works it, else 0."""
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
