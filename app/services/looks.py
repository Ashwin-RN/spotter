"""A person's own look (app/look.py, contract own-look.md), read and kept. It is rows of their answers (app/want_store.py), a row a
choice they made, by its field with KEPT_AS before it, and a row for each thing they left out, by its id with LEFT_OUT before it.

of(s, user_id) -> Look     with what they follow in it. No row, or one with no answer, is the standard choice.
worn(s, user_id) -> Look   the same as a card wears it: their look in their own words, where they have one, in place of the quick colour, chart
                           and size. Read by the cards of a log and of a plan. The question card has the quick look alone so far.
on_pages(s, user_id, example, held) -> Look
                           the same as a page of their record wears it. Settings, and what hangs under it, reads of: it never wears one in their
                           own words.
beside(s, user_id) -> (Wants, Look)
                           their answers to the set-up and their look, the rows of both in one read.
off(user_id, card)         whether the person wants no card of a sort, log or question. It never raises: a card is then drawn.
none_of(user_id)           the sorts of card that the person wants none of, in one read.
is_of_look(row)            whether a row of their answers is one of these.
follows(s, user_id)        what they follow: {id: its name}.
as_read(row, follows)      a kept choice as the export says it: (what it is of, the choice). follows: what they follow (follows).
set_look(user_id, data, by) -> dict
    data: the choices to change (Look.asked), keep, and standard: true for every choice back to today's look.
    Returns {summary, look, changed, seen, links[, dry_run]}, or {error, message, fix}. look: every choice as it then stands. seen: those
    this call spoke of that an example can show. dry_run: true without keep, when nothing is written and the answer is of an example.
    What needs no example is kept at once, with no keep: standard, back, and cards by itself.
    A look in the person's own words goes by itself: own, with new or without, back, or keep alone for the example last shown. Its answer
    has 3 more: own, that look, stays (app/services/own_looks.py) and came_to (app/own_look_told.py). standard takes it off too.
told(s, user_id, out) -> Look
                           the look that set_look's answer speaks of, as a card would wear it, for the example.
drawn_anew(out) -> bool    whether that answer is of anything that can be seen in an example."""
import logging
from collections.abc import Mapping

from sqlalchemy import delete, select

from app import calllog, db, links, look, own_look, own_look_card, own_look_page, own_look_told, rules, users
from app.look import COUNTED, FIELDS, KEPT_AS, STANDARD, Look, figure_of
from app.models import User
from app.services import lifts, memory, own_looks, places, targets, wants
from app.services.common import check_by, check_data, check_write_limit, error, lock_user, no_account
from app.want_store import PersonWant

log_ = logging.getLogger("spotter.cards")

NAMES = {KEPT_AS + field: field for field in FIELDS if field != "hide"}
LEFT_OUT, YES = f"{KEPT_AS}hide:", "yes"
SAID = {"colour": "Colour", "hide": "On a meal", "lead": "First on a meal", "chart": "The day so far", "size": "After you log", "cards": "When a card comes"}  # as Settings says them
STANDARD_IS = "Standard"
WON_OVER = ("colour", "chart", "size")  # what a look in their own words says too, and it is that one that is drawn
CARDS_ARE = {"always": "A card comes after a log and with a question.", "questions": "A card comes only with a question.", "never": "No card comes."}


def of(s, user_id: int) -> Look:
    return look.of(_kept(_rows(s, user_id)), follows(s, user_id))


def worn(s, user_id: int) -> Look:
    return _in(own_looks.worn(s, user_id), of(s, user_id))


def on_pages(s, user_id: int, example: bool = False, held: Look | None = None) -> Look:
    """The look of a page of their record, where one in their own words wins too. example: the one last shown, else the look they have.
    held: the quick one, where it was read already."""
    held = held or of(s, user_id)
    if example and (shown := own_looks.now(s, user_id, True)) is not None:
        own = shown
    elif (own := own_looks.now(s, user_id)) is None:
        return held
    return _over(held)._replace(page=own_look_page.page(own), first=tuple(own.get("order", ())), chart="dial" if own.get("forms", {}).get("food") == "dial" else STANDARD.chart)


def _in(own: dict | None, held: Look) -> Look:
    """A quick look with one in their own words over it, which wins over the quick choices of its kind."""
    return held if own is None else _over(held)._replace(own=own)


def _over(held: Look) -> Look:
    return held._replace(**{field: getattr(STANDARD, field) for field in WON_OVER})


def beside(s, user_id: int) -> tuple[wants.Wants, Look]:
    asked, answers = wants.with_every_row(s, user_id)
    return asked, look.of(_kept(answers), follows(s, user_id))


def _rows(s, user_id: int) -> dict[str, str | None]:
    """Every row of a look, by its name."""
    return dict(s.execute(select(PersonWant.name, PersonWant.answer).where(
        PersonWant.user_id == user_id, PersonWant.name.startswith(KEPT_AS, autoescape=True))).all())


def _kept(rows: Mapping[str, str | None]) -> dict[str, str | None]:
    """The choices of those rows, by their fields."""
    return {NAMES[name]: answer for name, answer in rows.items() if name in NAMES} | {
        "hide": " ".join(name.removeprefix(LEFT_OUT) for name, answer in rows.items() if name.startswith(LEFT_OUT) and answer)}


def follows(s, user_id: int) -> Mapping[str, str]:
    user = s.get(User, user_id)
    return look.FOOD if user is None else places.follows(s, user)


def _keep(s, user_id: int, values: Mapping[str, str | None], follows: Mapping[str, str] | None) -> None:
    """A thing left out has a row while it is left out, and any other choice keeps its row, with no answer for the standard one.
    follows: the things the call could speak of, None for every one there is. One they stopped following keeps its row, for when they
    follow it again."""
    wants.keep(s, user_id, {KEPT_AS + field: value for field, value in values.items() if field != "hide"})
    if "hide" in values:
        names = {LEFT_OUT + id_ for id_ in (values["hide"] or "").split()}
        back = delete(PersonWant).where(PersonWant.user_id == user_id, PersonWant.name.startswith(LEFT_OUT, autoescape=True), PersonWant.name.not_in(names))
        s.execute(back if follows is None else back.where(PersonWant.name.in_([LEFT_OUT + id_ for id_ in follows])))
        wants.keep(s, user_id, dict.fromkeys(names, YES))


def off(user_id: int, card: str) -> bool:
    try:
        with db.new_session() as s:
            return not of(s, user_id).draws(card)
    except Exception as err:  # noqa: BLE001 - no answer fails for its card
        log_.error("A look could not be read: %s.", calllog.crash_text(err))
        return False


def none_of(user_id: int) -> frozenset[str]:
    with db.new_session() as s:
        held = of(s, user_id)
    return frozenset(card for card in look.DRAWS["always"] if not held.draws(card))


def is_of_look(row: PersonWant) -> bool:
    return row.name.startswith(KEPT_AS)


def as_read(row: PersonWant, follows: Mapping[str, str]) -> tuple[str, str]:
    left_out = row.name.startswith(LEFT_OUT)
    field, word = ("hide", row.name.removeprefix(LEFT_OUT)) if left_out else (NAMES[row.name], row.answer or STANDARD_IS)
    said = follows.get(word, word.capitalize())
    return f"Your look: {SAID[field]}", f"{said} left out" if left_out else said


def set_look(user_id: int, data: dict | None, by: str) -> dict:
    data, err = check_data(data)
    if err := err or check_by(by):
        return err
    asked = {**data}  # the caller keeps its own
    at_once = asked.get("standard") is True or asked.get("back") is True or asked.keys() == {"cards"}
    flags = {"keep": asked.pop("keep", at_once), **{name: asked.pop(name, False) for name in ("standard", "back", "new")}}
    if wrong := [name for name, value in flags.items() if not isinstance(value, bool)]:
        return error("invalid_field", f"{wrong[0]} is true or false.", "Send true, or leave it out.")
    if flags["standard"] and (asked or flags["back"] or flags["new"]):
        return error("invalid_field", "standard puts every choice back, so it goes alone.", "Send standard: true by itself, then the new choices.")
    if flags["back"] and (asked or flags["new"]):
        return error("invalid_field", "back puts on the look before this one, so it goes alone.", "Send back: true by itself, then the new choices.")
    if "own" in asked and len(asked) > 1:
        return error("invalid_field", "own is a whole look, so it goes with no other choice.", "Send own by itself, then the other choices.")
    if flags["new"] and "own" not in asked:
        return error("invalid_field", "new is of a look in own.", "Send new: true with own, or leave it out.")
    if not asked and not (flags["standard"] or flags["back"] or flags["keep"]):
        return error("nothing_to_change", "No choice was given.", f"Give one of: {', '.join((*look.TAKES, 'own'))}, or standard: true.")
    keep = flags["keep"]
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if limited := check_write_limit(s, user.id):
            return limited
        now = of(s, user.id)
        if "own" in asked or flags["back"] or not asked and not flags["standard"]:
            out = own_looks.shown_or_kept(s, user.id, asked | flags, keep)
            return out if "error" in out else {**out, "came_to": own_look_told.came_to(own_look.checked(out["own"])[0]), "look": _shown(now), "seen": [], **_ending(keep)}
        values, errors = (now.back(), []) if flags["standard"] else now.asked(asked)
        if errors:
            return rules.combine(errors)
        if keep:
            _keep(s, user.id, *(({"hide": None, **values}, None) if flags["standard"] else (values, now.follows)))
        own = ["own"] if flags["standard"] and own_looks.off(s, user.id, keep) else []
        then = now.with_(values)
        of_this = [field for field in FIELDS if flags["standard"] or field in values or field in asked or field == "hide" and "show" in asked]
        leads = next((word for word in then.order if figure_of(word) not in memory.unsaid(s, user.id, users.today_for(user))), None)
        said = [_state(then, bool(values or own), keep, of_this), _words(then, leads), *_notes(targets.settings(user), then, leads, of_this),
                *_won(own_looks.worn(s, user.id), of_this if not flags["standard"] else [])]
        return {"summary": " ".join(said), "look": _shown(then), "changed": [*values, *own], "seen": [field for field in of_this if field != "cards"],
                **_ending(keep)}


def _ending(keep: bool) -> dict:
    return {**({} if keep else {"dry_run": True}), "links": {"settings": links.page("settings")}}


def _shown(held: Look) -> dict:
    return {field: getattr(held, field) for field in FIELDS} | {"colour": held.colour or "standard", "hide": [*held.hide]}


def told(s, user_id: int, out: dict) -> Look:
    held = out["look"]
    quick = Look(**held | {"colour": None if held["colour"] == "standard" else held["colour"], "hide": tuple(held["hide"])})
    if "own" in out:
        return _in(own_look_card.card(own_look.checked(out["own"])[0]) if out["own"] else None, quick)
    return _in(None if "own" in out["changed"] else own_looks.worn(s, user_id), quick)  # changed: standard takes theirs off


def card_said(user_id: int, drawn: dict) -> None:
    """After a card is made. One that says a look can no longer be drawn is the only one that does. It never raises."""
    if (drawn.get("card") or {}).get("look") != own_looks.LOST:
        return
    try:
        own_looks.was_told(user_id)
    except Exception as err:  # noqa: BLE001 - no answer fails for its card
        log_.error("That a look was lost could not be kept: %s.", calllog.crash_text(err))


def drawn_anew(out: dict) -> bool:
    return "own" in out or bool(out["seen"])


def _state(held: Look, changed: bool, keep: bool, of_this: list[str]) -> str:
    if not keep:
        return f"{'Nothing' if of_this == ['cards'] else 'An example, and nothing'} is kept yet: send the same with keep true once the person says yes."
    if not changed:
        return "Nothing changed: it was so already."
    return "Back to the standard look." if held.standard else "Kept, for every chat app and Spotter's own pages."


def _words(held: Look, leads: str | None) -> str:
    """Every choice as it stands, in sentences. leads: what does, with what a limit note holds back passed over."""
    left_out = f" Left out: {lifts._joined([_name(held, id_) for id_ in held.hide])}." if held.hide else ""
    return (f"Colour: {held.colour or 'the standard ones'}. {f"A meal's card: {_name(held, leads)} first." if leads else ''}{left_out} The day's calories: a {held.chart}. "
            f"After a log: {'the whole card' if held.size == 'full' else 'a short card, in words with no graph'}. {CARDS_ARE[held.cards]}")


def _name(held: Look, id_: str) -> str:
    """A thing by its name, in the middle of a sentence."""
    return held.follows[id_].lower()


def _notes(goals: dict, held: Look, leads: str | None, of_this: list[str]) -> list[str]:
    """What the person would not expect of the choices this call spoke of."""
    out = []
    if "colour" in of_this and held.colour and look.lifted(held.colour):
        out.append("That colour is too dark to see on black, so the closest that can be seen is drawn: say so.")
    if "hide" in of_this and held.hide:
        out.append("Leaving out is of the drawing: you may still say these figures. If they never want to hear them, save a limit note too.")
    if {"hide", "lead"} & {*of_this} and leads != held.leads:
        out.append(f"A limit note of theirs holds {_name(held, held.leads)} back, so it is on no card: say so.")
    if {"hide", "lead"} & {*of_this} and leads in COUNTED and leads != STANDARD.lead and goals[targets.OF[figure_of(leads)].column] is None:
        out.append(f"With no {leads} {targets.WORD}, {leads} is on the card only when they give its grams themselves: say so, and offer the {targets.WORD}.")
    if "cards" in of_this and held.cards != "always":
        out.append("An app may show an empty card until a new chat is opened.")
    return out


def _won(own: dict | None, of_this: list[str]) -> list[str]:
    """What of this call is kept and not drawn, since their look in their own words has its own."""
    if own is None or not (won := [field for field in of_this if field in WON_OVER]):
        return []
    return [f"They have a look in their own words, and {lifts._joined(won)} goes by that one: change it there, with own, or send standard: true first."]
