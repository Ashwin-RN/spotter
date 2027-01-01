"""What a food, something taken or a thing holds, in the words of an answer, and what an answer says of the things themselves. It adds
up nothing (amounts.py) and changes nothing (things.py), and names none.

of          the amounts of a row by the names a call sends. after: as a plan leaves them. in_words: the same in a sentence.
asks        what is asked for: how much of something a thing holds, where nobody knows.
stays       that a figure stays where none came with an edit. left_out: the amounts that are a food's own numbers.
before      what the person has, before a write. news: what that write made or brought back, and what to do about a new name.
whole_write the one opening of a log of a kind of its own: the lock, the write limit, the account's say, and all of it or none."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import object_session

from app import db, formatting, rules
from app.fitness_store import FoodLog, FoodSaved
from app.services import amounts, common, things
from app.services.amounts import Told
from app.thing_store import Amount, Tally, Thing, amounts_of, link

SAID_EACH = 4  # amounts named one by one in an answer: more are counted
OTHERS_SHOWN = 40  # names a person has, beside a new one


def plain(value: float) -> int | float:
    return int(value) if value == int(value) else value


def start(name: str) -> str:
    """A name at the start of a sentence."""
    name = rules.quote(name)
    return name[:1].upper() + name[1:]


def read_as(s, thing: Thing) -> Thing:
    return s.get(Thing, things.roots(s, thing.user_id)[thing.id])


def one_of(thing: Thing, word: str | None = None) -> str:
    """word: the one a time of it was counted by, where that is another."""
    return f"1 × {rules.quote(word or thing.unit or thing.name)}"


def of_rows(s, rows: list) -> dict[int, list[tuple[Amount, Thing]]]:
    """{the id of each row: each amount of it, with what that is of as it is read now}, for rows of one person and table."""
    roots = things.roots(s, rows[0].user_id) if rows else {}
    return {at: [(one, s.get(Thing, roots[one.thing_id])) for one in things.standing(roots, some)] for at, some in amounts_of(s, rows).items()}


def held(s, row) -> list[tuple[Amount, Thing]]:
    return of_rows(s, [row])[row.id]


# ---------------------------------------------------------------- the amounts

def as_said(one: Amount) -> str:
    """The figure as it was sent, and how many it is for: '200 mg per 2'. With none said, a food's is for the whole of it."""
    return sent(one.said_value, one.said_unit, one.said_per, of_food=getattr(one, link(FoodLog)) is not None)


def sent(value: float, unit: str, per: float | None, *, of_food: bool) -> str:
    return formatting.amount(value, unit) + (
        ("" if of_food else " for 1") if per is None else f" per {formatting.amount(per, None)}")


def _is_the_count(one: Amount) -> bool:
    """Whether an amount is the count of its entry itself, as 200 mg are: that is said once."""
    row = object_session(one).get(Tally, at) if (at := getattr(one, link(Tally))) is not None else None
    return row is not None and row.word is not None and (one.said_value, one.said_per) == (1, None) and things.same_word(row.word, one.said_unit)


def _amount(one: Amount, thing: Thing) -> str:
    """'100 mg of magnesium', with the figure as it was sent where that is another, and whether it is an estimate."""
    figure = formatting.amount(one.value, thing.unit)
    told = "" if as_said(one) in (figure, f"{figure} for 1", f"{figure} per 1") or _is_the_count(one) else f" ({as_said(one)})"
    return f"{figure} of {rules.quote(thing.name)}{told}{', estimated' if one.source in amounts.ESTIMATED else ''}"


def figures(s, row) -> dict[int, float]:
    """{each thing a row has a figure for: that figure}."""
    return {thing.id: one.value for one, thing in held(s, row) if one.value is not None}


def words_of(s, rows: list) -> dict[int, str]:
    """{the id of each row: in_words of it}, for rows of one person and table."""
    return {at: _in_words(each) for at, each in of_rows(s, rows).items()}


def in_words(s, row) -> str:
    """The amounts of a row that have a figure, in words; '' for none. Many are counted, known or not."""
    return _in_words(held(s, row))


def counted(each: list) -> str:
    """'5 things in it', where they are too many to name one by one, else ''."""
    return f"{formatting.show(len(each), 'count')} things in it" if len(each) > SAID_EACH else ""


def _in_words(each: list[tuple[Amount, Thing]]) -> str:
    return counted(each) or formatting.joined([_amount(one, thing) for one, thing in each if one.value is not None])


def each_in_words(s, rows: list) -> dict[int, str]:
    """{the id of each row: all it holds, one by one, those that are not known too}, for rows of one person and table."""
    return {at: ", ".join(f"{rules.quote(thing.name)} not known" if one.value is None else _amount(one, thing) for one, thing in each)
            for at, each in of_rows(s, rows).items()}


def _as_sent(each: list[tuple[Amount, Thing]]) -> list[dict]:
    return [{"name": thing.name, "amount": None if one.value is None else plain(one.value), "unit": thing.unit, "from": one.source,
             **({} if one.value is None else {"as_said": as_said(one)})} for one, thing in each]


def of(s, row) -> list[dict]:
    return _as_sent(held(s, row))


def of_each(s, rows: list) -> dict[int, dict]:
    """{the id of each row: {holds: what it holds}, or nothing where it holds none}, to stand beside the rest of the row."""
    return {at: {"holds": _as_sent(each)} if each else {} for at, each in of_rows(s, rows).items()}


def after(s, row, plan: amounts.Plan) -> list[dict]:
    """The same once a plan is written."""
    goes, roots = {one.id for one in plan.gone}, things.roots(s, row.user_id)
    stays = [*(one for one in amounts_of(s, [row])[row.id] if one.id not in goes),
             *(Amount(**one, **{link(row): row.id}) for one in plan.new)]
    return _as_sent([(one, s.get(Thing, roots[one.thing_id])) for one in things.standing(roots, stays)])


def moved(old: list[dict], now: list[dict]) -> str:
    """What an edit made of the amounts, each as of gives them: 'Magnesium from 100 mg to 200 mg', or 'Magnesium still 200 mg' where only
    how it was said moved. Many are counted."""
    was, says = {one["name"]: one for one in old}, []

    def figure(one: dict | None) -> str | None:
        return None if one is None or one["amount"] is None else formatting.amount(one["amount"], one["unit"]) + (
            ", estimated" if one["from"] in amounts.ESTIMATED else "")
    for one in now:
        if one == was.get(one["name"]):
            continue
        had, has, name = figure(was.get(one["name"])), figure(one) or "not known", start(one["name"])
        says.append(f"{name} still {has}" if had == has else f"{name} from {had} to {has}" if had else f"{name} set to {has}")
    return ". ".join(says) if len(says) <= SAID_EACH else f"{formatting.show(len(says), 'count')} amounts of what it holds"


def stays(s, kept: list[Amount]) -> str:
    """That each of these keeps its figure, as an edit named it with none, or ''."""
    if not kept:
        return ""
    roots = things.roots(s, kept[0].user_id)
    each = [(s.get(Thing, roots[one.thing_id]), one.value) for one in kept]
    said = (formatting.joined([f"{start(thing.name)} stays {formatting.amount(value, thing.unit)}" for thing, value in each])
            if len(each) <= SAID_EACH else f"{formatting.show(len(each), 'count')} amounts stay as they are")
    return f"{said}, since no amount came. If it is not known any more, send from: {amounts.NONE}."


def _of_itself(row, told: list[Told], names: list[str]) -> str:
    """The same of a food, whose own numbers have fields of their own. One the food has already as it was sent needs no word."""
    of_one = "_per_serving" if isinstance(row, FoodSaved) else ""
    fields = {one.name: f"{amounts.KEPT[rules.words_key(one.name)]}{of_one}" for one in told if one.name in names}
    asked = {one.name: fields[one.name] for one in told if one.name in fields and (
        one.value is None or rules.to_float(one.value) != getattr(row, fields[one.name]))}
    each = formatting.joined([rules.quote(name) for name in asked])
    are = "is a number" if len(asked) == 1 else "are numbers"
    return f"{start(each)} {are} of the food itself: send {formatting.joined(list(dict.fromkeys(asked.values())))}." if asked else ""


def left_out(row, told: list[Told], names: list[str]) -> str:
    """The amounts that are a food's own numbers, each as it was sent, or ''. row: what they were sent for."""
    if isinstance(row, (FoodLog, FoodSaved)):
        return _of_itself(row, told, names)
    figures = []
    for one in (one for one in told if one.name in names):
        figure = "" if one.value is None else formatting.amount(one.value, one.unit or None)
        itself = figure and rules.words_key(one.unit or "") in amounts.KEPT  # a unit that says what it is of, such as kcal
        figures.append(figure if itself else " ".join(filter(None, (figure, rules.quote(one.name)))))
    was = "was" if len(figures) == 1 else "were"
    return f"{formatting.joined(figures)} {was} left out. Spotter counts these only on food entries." if figures else ""


def asks(s, row, thing: Thing, new: bool) -> str:
    """What to do about what one of a thing holds and nobody knows, or ''. new: whether the thing was made just now, as the person is
    asked once."""
    lacks = [rules.quote(of.name) for one, of in held(s, row) if one.value is None]
    if not lacks:
        return ""
    word = row.word if isinstance(row, Tally) and not amounts.is_one(row.word, thing.unit) else None
    what = f"How much {formatting.joined(lacks)} {one_of(thing, word)} holds is"
    send = f"kind taken, the same name, {f'form {rules.quote(word)}, ' if word else ''}holds with from: estimate and no count"
    say = "Say in your reply that it is an estimate."
    return (f"{what} not known. Ask once for the product or its label. If they cannot say, do not leave it: send your estimate of a usual "
            f"one, {send}, so that nothing is logged twice. {say}" if new else
            f"{what} still not known, and they were asked before. Send your estimate of a usual one now: {send}. {say}")


def _food(row: FoodLog) -> str:
    return f"{rules.quote(row.description)} (id {row.id})"


def not_known(s, foods: list[FoodLog], today: date) -> str:
    """What to do about what the person tracks in their food where these foods have no figure for it, or ''. Spotter makes none up."""
    roots, held = things.roots(s, foods[0].user_id), things.food_from(s, foods[0].user_id, today)
    tracked = [thing for thing in _live(s, foods[0].user_id)
               if thing.followed == things.IN_FOOD_TOO and thing.id in held and roots[thing.id] == thing.id]
    lacks: dict[tuple, list[str]] = {}
    for row in foods if tracked else ():
        known = figures(s, row)
        if missing := tuple(rules.quote(thing.name) for thing in tracked if thing.id not in known):
            lacks.setdefault(missing, []).append(_food(row))
    if not lacks:
        return ""
    said = " ".join(f"{start(formatting.joined([*names]))} {'is' if len(names) == 1 else 'are'} not known for {formatting.joined(of)}." for names, of in lacks.items())
    each, one = "it" if {len(names) for names in lacks} == {1} else "each", sum(map(len, lacks.values())) == 1
    added = "It is added to that food" if each == "it" else "They are added to that food"
    return (f"{said} Send your estimate of {each} now: kind food, details {{id, holds: [{{name, amount, unit, from: estimate}}]}}"
            f"{'' if one else ', an item for each food'}. {added}, logged once.")


def of_foods(s, foods: list[FoodLog]) -> str:
    """What these foods hold beside their own numbers, where there is a figure, in words, or ''."""
    each = [(row, held) for row in foods if (held := in_words(s, row))]
    if len(foods) == 1:
        return "".join(f"It holds {held}." for _, held in each)
    if len(each) > SAID_EACH:
        return f"What {formatting.show(len(each), 'count')} of them hold is kept too."
    return " ".join(f"{start(row.description)} holds {held}." for row, held in each)


def unsaved_of(s, sent: list[tuple[FoodLog, list[Told], float]]) -> str:
    """What a repeat of foods brought that they do not have, or ''. sent: each food, what came with it, and how many of it (first)."""
    says = [f"{rules.quote(name)} for {_food(row)}" for row, told, count in sent for names in [amounts.beside(s, row, told, count)]
            for name in (*names.others, *names.lacks)]
    return (f"This was not saved: {formatting.joined(says)}. To add it to a food that is there: kind food, details {{id, holds}}." if says else "")


def unsaved(names: list[str]) -> str:
    """What a repeat brought that is not known yet."""
    each = formatting.joined([rules.quote(name) for name in names]) if len(names) <= SAID_EACH else f"{len(names)} things"
    return f"How much {each} it holds was not saved. Send holds again with no count." if names else ""


def earlier(s, thing: Thing, before: amounts.Figures) -> str:
    """That what was logged keeps its figure where what 1 of the thing holds changed, or ''. before: amounts.figures_of_one, from the
    start of the change."""
    roots = things.roots(s, thing.user_id)
    was, now = ({roots[at]: value for (_, at), value in reversed(each.get(thing.id, {}).items())}
                for each in (before, amounts.figures_of_one(s, thing.user_id, thing)))
    count = amounts.with_figure(s, thing, [at for at, value in was.items() if now.get(at) != value])
    return f"{formatting.show(count, 'count')} logged before now {'keeps' if count == 1 else 'keep'} the amount from then." if count else ""


def filled(days: list[date], today: date) -> str:
    """That entries logged before took what came, and on which days, for the person to hear, or ''. days: the day of each."""
    if not days:
        return ""
    each = [formatting.day(day, today) for day in sorted(set(days))]
    on = formatting.joined(each) if len(each) <= SAID_EACH else f"{each[0]} to {each[-1]}"
    return f"{formatting.show(len(days), 'count')} logged before, on {on}, now {'has' if len(days) == 1 else 'have'} it too. Tell them."


def filled_from(s, thing: Thing, days: list[date], today: date) -> str:
    """The same, with what 1 of the thing holds, for an answer that does not say it."""
    roots = things.roots(s, thing.user_id)
    holds = _in_words([(one, s.get(Thing, roots[one.thing_id])) for one in things.standing(
        roots, amounts.of_one(s, thing.user_id, thing)[thing.id])]) if days else ""
    return f"{start(one_of(read_as(s, thing)))} holds {holds}. {filled(days, today)}" if days else ""


# ---------------------------------------------------------------- the things

def entries(count: int, own: bool) -> str:
    """How many entries a thing has, or hold it, or ''."""
    n, one = formatting.show(count, "count"), count == 1
    return "" if not count else f"{n} {'entry' if one else 'entries'}." if own else f"{n} {'entry holds' if one else 'entries hold'} it."


def before(s, user_id: int) -> dict[int, bool]:
    """{each thing the person has: whether it is deleted}."""
    return {thing_id: gone is not None for thing_id, gone in s.execute(select(Thing.id, Thing.deleted_at).where(Thing.user_id == user_id))}


def _live(s, user_id: int) -> list[Thing]:
    return list(s.scalars(select(Thing).where(Thing.user_id == user_id, Thing.deleted_at.is_(None)).order_by(Thing.id)))


def _new_names(live: list[Thing], new: list[Thing], had: dict[int, bool]) -> str:
    """What is new, beside what they had of the same sort."""
    sorts = {thing.sort for thing in new}
    names = list(dict.fromkeys(rules.quote(thing.name) for thing in new))
    others = [name for name in dict.fromkeys(rules.quote(thing.name) for thing in live if thing.id in had and thing.sort in sorts)
              if name not in names]
    said = f"New: {formatting.joined(names)}."
    if not others:
        return said
    more = len(others) - OTHERS_SHOWN
    others = [*others[:OTHERS_SHOWN], *([f"{formatting.show(more, 'count')} more"] if more > 0 else [])]
    which, those = (("it could be one of these", "the") if len(names) == 1 else ("any new one could be one they have", "those"))
    return (f"{said} The person also has {formatting.joined(others)}. If {which}, ask them. Only on their yes, join {those} 2 names: "
            "edit_entry, kind thing.")


def is_back(s, thing: Thing) -> str:
    """That a deleted thing is in use again, with what is true of it now."""
    tracked = f" and is {things.TRACKED}" if thing.followed != things.NOT_FOLLOWED else ""
    kept = f" It is kept in {rules.quote(thing.unit)}{tracked}." if thing.sort == things.SUBSTANCE else ""
    count = " Its earlier entries count again." if thing.sort == things.SUBSTANCE and amounts.entries_of(s, thing).count else ""
    return f"{start(thing.name)} was deleted before and is back.{kept}{count}"


def is_gone(s, thing: Thing) -> str:
    """What a delete of a thing left, for the assistant."""
    of, name = amounts.entries_of(s, thing), start(thing.name)
    n, one = formatting.show(of.count, "count"), of.count == 1
    if thing.sort == things.SUBSTANCE:
        left = f" The {n} {'entry that held it is' if one else 'entries that held it are'} kept, and no total counts it now."
        return f"{name} was deleted.{left if of.count else ''} Logging {rules.quote(thing.name)} again brings it back."
    counts = f", and what {'it holds' if one else 'they hold'} still counts" if of.hold else ""
    left = f" Its {n} {'entry is' if one else 'entries are'} kept{counts}."
    return f"{name} was deleted.{left if of.count else ''} Logging it again brings it back."


def news(s, user_id: int, had: dict[int, bool]) -> tuple[str, list[dict]]:
    """(what a write made or brought back, in words, or ''; each new thing by its id and revision, which joining two takes). had: before,
    from the start of the write."""
    live = _live(s, user_id)
    new = [thing for thing in live if thing.id not in had]
    back = [is_back(s, thing) for thing in live if had.get(thing.id)]
    return (" ".join([*back, *([_new_names(live, new, had)] if new else [])]),
            [{"id": thing.id, "revision": thing.revision, "name": thing.name, "sort": thing.sort, "unit": thing.unit} for thing in new])


def said(*parts: str) -> dict:
    """The note of an answer, there only when it says something."""
    note = " ".join(filter(None, parts))
    return {"note": note} if note else {}


# ---------------------------------------------------------------- a log of its own

def whole_write(user_id: int, data: dict | None, by: str, step) -> dict:
    """What step(s, user, data, by) gives, (an answer, None) or (None, an error). With an error nothing of it is kept."""
    data, err = common.check_data(data)
    err = err or common.check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user, err = common.opened(s, user_id, by)
        if err:
            return err
        out, err = amounts.whole_or_none(s, step, user, data, by)
        return err or out
