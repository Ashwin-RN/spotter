"""What an assistant is told when what it sent of a thing or an amount cannot be kept: which field of its call is wrong, that nothing
was saved, and what to do next. Every name and figure is made up."""
from datetime import datetime, time, timedelta, timezone

import pytest

from app import db
from app.fitness_store import PlanGoal
from app.services import amounts, things
from app.services.amounts import Told
from app.services.things import OWN, SUBSTANCE
from tests.test_amounts import TODAY, food, me, pill, s, saved, taken, wrote  # noqa: F401 - fixtures among them

MOST = "1,000,000,000,000,000"
ZORB = Told("Zorbium", "label", 10, "mg")
PUT_RIGHT = ("Nothing was saved. Correct it with {} first: send the amount that counts as Zorbium, and Zorb with from: none. If they are "
             "parts of 1 total, send the total as Zorbium.")


def named(s, user, name: str, unit: str = "mg", sort: str = SUBSTANCE):
    return things.make(s, user.id, name, sort, unit)[0]


def target(s, thing) -> None:
    now = db.utcnow()
    s.add(PlanGoal(id=thing.id, user_id=thing.user_id, kind="amount", unit="own", thing_id=thing.id, start_value=0, start_date=TODAY,
                   target_value=300, direction="up", status="open", text="", revision=1, created_at=now, updated_at=now))
    s.flush()


def adding(*told, count=2):
    """An amount sent to a food, where Zorbium is kept in mg already."""
    def send(s, me):
        named(s, me, "Zorbium")
        return amounts.first(s, food(s, me), told, count=count)
    return send


def onto_what_is_held(s, me):
    return amounts.first(s, named(s, me, "Zorbium"), [Told("Quell", "label", 1, "mg")])


def past_the_most_amounts(s, me):
    return amounts.first(s, food(s, me), [Told(f"Made up {n}x", "label", n, "mg") for n in range(amounts.AMOUNTS_MOST + 1)])


def past_the_most_things(s, me, patch):
    patch.setattr(things, "THINGS_MOST", 1)
    named(s, me, "One")
    return things.make(s, me.id, "Two", SUBSTANCE, "mg")


def past_the_most_names(s, me, patch):
    patch.setattr(things, "NAMES_MOST", 1)
    return things.add_name(s, named(s, me, "One"), "Uno")


def a_name_in_use(s, me):
    named(s, me, "Zorbium")
    return things.add_name(s, named(s, me, "Quell"), "zorbium")


def a_name_of_a_deleted_one(s, me):
    things.delete(s, named(s, me, "Zorbium"), "web")
    return things.add_name(s, named(s, me, "Quell"), "Zorbium")


def joining(first=("Zorb", "mg", SUBSTANCE), second=("Zorbium", "mg", SUBSTANCE), before=None):
    def send(s, me):
        one, other = named(s, me, *first), named(s, me, *second)
        if before:
            before(s, me, one, other)
        return things.join(s, one, other, "web")
    return send


def both_on(holder):
    def before(s, me, *_):
        wrote(amounts.first(s, holder(s, me), [ZORB, Told("Zorb", "label", 5, "mg")]))
    return before


def deleting(before):
    def send(s, me):
        thing = named(s, me, "Zorbium")
        before(s, thing, named(s, me, "Zorb"))
        return things.delete(s, thing, "web")
    return send


def a_word_for_what_amounts_are_kept_in(s, me):
    return things.word_for_one(s, named(s, me, "Zorbium"), "g", "web")


APART = "Zorb and Zorbium cannot be joined: "
REFUSALS = {
    "another unit": (adding(Told("Zorbium", "label", 5, "IU")), "Zorbium is kept in mg. Spotter cannot turn IU into mg.",
                     "Nothing was saved. Send the amount as it was given again, with one_is: how many mg 1 IU of Zorbium is. Spotter works "
                     "it out. If you do not know it, ask for the amount in mg."),
    "from": (adding(ZORB._replace(source="guess")), "Zorbium: from 'guess' is not one of said, label, web, estimate, none.",
             "Nothing was saved. Send from as one of them."),
    "a figure not known": (adding(ZORB._replace(source="none")), "Zorbium: an amount came with from: none, which means not known.",
                           "Nothing was saved. Send the amount with from (said, label, web or estimate), or from: none with no "
                           "amount."),
    "amount": (adding(ZORB._replace(value=-1)), f"Zorbium: amount '-1' is not a number from 0 to {MOST}.",
               "Nothing was saved. Send amount as a number alone, such as 200."),
    "per 0": (adding(ZORB._replace(per=0)), "Zorbium: per '0' is not a number above 0.",
              "Nothing was saved. Send per, how many the label's amount is for, such as 2."),
    "per in words": (adding(ZORB._replace(per="two")), "Zorbium: per 'two' is not a number above 0.",
                     "Nothing was saved. Send per, how many the label's amount is for, such as 2."),
    "per too large": (adding(ZORB._replace(per=10 ** 16)), f"Zorbium: per '10000000000000000' is not a number up to {MOST}.",
                      "Nothing was saved. Send per, how many the label's amount is for, such as 2."),
    "count": (adding(ZORB, count="two"), "count 'two' is not a number from 0 to 1,000,000.",
              "Nothing was saved. Send count, how many they took, such as 2."),
    "no unit": (adding(ZORB._replace(unit=None)), "Zorbium: unit is missing.", "Nothing was saved. Send unit, such as mg."),
    "no unit, a new name": (adding(Told("Quell", "label", 1)), "Quell: unit is missing.", "Nothing was saved. Send unit, such as mg."),
    "sent twice": (adding(ZORB, ZORB), "Zorbium was sent twice for one entry.",
                   "Nothing was saved. Send it once. Add the amounts only if they are separate parts of the total."),
    "too many amounts": (past_the_most_amounts, "One entry holds 150 amounts at most.", "Nothing was saved. Send fewer."),
    "what is held holds nothing": (onto_what_is_held, "Zorbium is what a food or a pill holds, so it holds nothing itself.",
                                   "Nothing was saved. Put holds on the food or on what they took."),
    "too many things": (past_the_most_things, "The person has 1 things, the most Spotter keeps.",
                        "Nothing was saved. Use a name they have only if it is the same thing, or leave the new one out and say so."),
    "too many names": (past_the_most_names, "The person has 1 names of things, the most Spotter keeps.",
                       "Nothing was saved. Use a name they have only if it is the same thing, or leave the new one out and say so."),
    "a name in use": (a_name_in_use, "'zorbium' already names Zorbium.",
                      "Nothing was saved. Use Zorbium if they mean Zorbium, or choose another name."),
    "a name of a deleted one": (a_name_of_a_deleted_one, "'Zorbium' already names Zorbium, which was deleted.",
                                "Nothing was saved. Choose another name. Logging Zorbium would bring it back."),
    "join: two sorts": (joining(("Zorb", "pill", OWN)),
                        APART + "one is what a food or a pill holds, and the other is what is taken or done.",
                        "Keep them apart. Nothing was saved."),
    "join: two units": (joining(("Zorb", "IU", SUBSTANCE)), APART + "one is in IU and the other in mg.",
                        "Keep them apart. Nothing was saved."),
    "join: joined already": (joining(before=lambda s, me, one, other: things.join(s, other, one, "web")),
                             "Zorbium is joined to Zorb already.", "Nothing is left to do."),
    "join: two targets": (joining(before=lambda s, me, *both: [target(s, one) for one in both]), APART + "both have an open target.",
                          "Nothing was saved. Ask which target to end first."),
    "join: on a food": (joining(before=both_on(lambda s, me: food(s, me, on=TODAY - timedelta(days=6)))),
                        APART + "Stew on 14 Dec (id 1) holds an amount of both.", PUT_RIGHT.format("edit_entry")),
    "join: on one taken": (joining(before=both_on(taken)), APART + "Morning pill on 20 Dec (id 1) holds an amount of both.",
                           PUT_RIGHT.format("edit_entry")),
    "join: on a pill": (joining(before=both_on(pill)), APART + "Morning pill (id 3) holds an amount of both.", PUT_RIGHT.format("edit_entry")),
    "join: on a saved food": (joining(before=both_on(saved)), APART + "Oats (id 1) holds an amount of both.", PUT_RIGHT.format("save_food")),
    "join: one deleted": (joining(before=lambda s, me, one, other: things.delete(s, other, "web")), APART + "one of them was deleted.",
                          "Keep them apart. Nothing was saved."),
    "delete: a target": (deleting(lambda s, thing, _: target(s, thing)), "Zorbium cannot be deleted: it has an open target.",
                         "Nothing was saved. The target must end first."),
    "delete: another joined": (deleting(lambda s, thing, other: things.join(s, other, thing, "web")),
                               "Zorbium cannot be deleted: another is joined to it.",
                               "Nothing was saved. They must be separated first."),
    "undo: nothing kept": (lambda s, me: things.undo(s, named(s, me, "Zorbium"), "web"), "Zorbium has no earlier values kept.",
                           "Nothing was saved."),
    "the unit amounts are in": (a_word_for_what_amounts_are_kept_in, "The amounts of Zorbium are kept in mg.",
                                "Give each amount in mg. Nothing was saved."),
}


@pytest.mark.parametrize("send, message, fix", REFUSALS.values(), ids=REFUSALS)
def test_a_refusal_names_the_field_of_the_call_and_says_nothing_was_saved(s, me, monkeypatch, send, message, fix):  # noqa: F811
    monkeypatch.setattr(db, "utcnow", lambda: datetime.combine(TODAY, time(12), timezone.utc))  # a day 12 months back is said with its year
    asked = (s, me, monkeypatch) if send in (past_the_most_things, past_the_most_names) else (s, me)
    out, err = send(*asked)
    assert out is None and (err["message"], err["fix"]) == (message, fix)
