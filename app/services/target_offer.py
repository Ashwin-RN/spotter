"""The daily calorie and protein target Spotter offers a person with a goal for their body weight and no target yet.

It is an offer: a target is set by update_settings, on the person's yes, and never here. No figure is a formula's guess from
height, age or sex. Each stands on the person's own record, or on what is named beside it:

calories    what keeps their weight steady (metrics.maintenance, from 21 days of their own food and weigh-ins), and the pace of
            their goal, at 7,700 kcal a kilo (worked.for_rate). The pace is the one the goal needs by its date. A loss with no
            date, or one that needs over 1% of body weight a week, goes by GENTLE. A gain with no date has no pace, so no figure.
            With too little logged the offer says what is still needed, and there is none under worked.DOCTORS a day.
protein     PER_KG for each kilo of the lower of body weight now and the goal, to the nearest 5 g. In lb the same.

made(s, user, today) -> Offer | None
    None with no such goal, a calorie target already set, no weigh-in, for a figure the person never wants brought up, or with
    a limit of theirs about targets or protein.
question(s, user, today, part) -> Offer | None
    The one for services/asks.py, which asks it beside a log: part CALORIES once there is a calorie figure, PROTEIN for protein
    alone while there is none, and never once the two were offered together.
at_goal(s, user, today) -> str | None
    The same for set_goal's answer, kept as asked, so that a log just after does not ask it again.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import func, select

from app import formatting, metrics, shape_store, users, worked
from app.fitness_store import FoodLog as FoodEntry
from app.models import User
from app.services import memory, subjects, targets

CALORIES, PROTEIN = "calorie_target", "protein_target"
GENTLE = 0.007  # of body weight a week: athletes who lost this much kept their muscle, at 1% they did not (library, 36)
LIMITED = {"target", "targets", "protein"}  # what a limit of the person's is about that stops the offer
PER_KG = 1.6    # g of protein a kilo a day, inside the 1.4 to 2.0 for people who train (library, 28)
NOT_FOR = ("Do not offer it to a person you know to be under 18, pregnant or breastfeeding, to have had an eating disorder, or to "
           "have a kidney disease or diabetes: a doctor or a dietitian sets it for them.")
HOW = ("An offer, not a step. If it fits the talk, say it once, with where the numbers come from. Set nothing without their yes. "
       "On a yes send update_settings with {settings}. If they want other numbers, send theirs. No answer or a no needs nothing. "
       + NOT_FOR)


@dataclass(frozen=True)
class Offer:
    """settings: what update_settings takes, {} with no figure for now. says: the sentences of where each figure comes from, or of
    what is still needed."""
    settings: dict = field(default_factory=dict)
    says: tuple[str, ...] = ()

    @property
    def question(self) -> str:
        """Where it comes from, then what to answer."""
        kcal, protein = (self.settings.get(name) for name in ("calorie_target_kcal", "protein_target_g"))
        what = " and ".join(filter(None, (kcal and formatting.show(kcal, "kcal"),
                                          protein and f"{formatting.show(protein, 'grams')} of protein")))
        return " ".join((*self.says, f"Do you want {what} as your daily target?"))

    @property
    def how(self) -> str:
        return HOW.format(settings=" and ".join(f"{name} {value}" for name, value in self.settings.items()))


def _declined(s, user: User, today: date) -> bool:
    """Whether a limit the person keeps is about one of these: no targets for now, little protein."""
    return any(note.kind == "limit" and {name.partition(":")[2] for name in memory.subjects_of(note)} & LIMITED
               for note in memory.shared(s, user.id, today))


def goal(s, user: User, today: date) -> dict | None:
    """The open goal of body weight to go by, the newest, while it is not reached."""
    from app.services import goals  # here, not above: set_goal's answer is made with this
    held = [g for g in goals.open_numbers(s, user, today) if g["kind"] == "bodyweight" and g["latest"] is not None
            and g["status"] != "reached"]
    return held[-1] if held else None


def _may_have_enough(s, user: User, today: date) -> bool:
    """Whether as many days have food as maintenance takes: a look at the dates alone, before get_trends' whole read."""
    first = today - timedelta(days=metrics.MAINTENANCE_DAYS - 1)
    return s.scalar(select(func.count(func.distinct(FoodEntry.date))).where(
        FoodEntry.user_id == user.id, FoodEntry.deleted_at.is_(None), FoodEntry.date >= first)) >= metrics.MAINTENANCE_MIN_LOGGED


def _asked(s, user: User, part: str) -> bool:
    Asked = shape_store.QuestionAsked
    return s.scalar(select(Asked.id).where(Asked.user_id == user.id, Asked.name == part).limit(1)) is not None


class Pace(NamedTuple):
    """The pace a goal of body weight goes by. kg: a week, under 0 to lose, None for a gain with no usable date. says: what it
    does, "loses 0.3 kg a week". too_fast: that the goal's own date needs more than is safe, "" where it does not. there: the
    day a gentle pace gets there, None for the goal's own."""
    kg: float | None
    says: str = ""
    too_fast: str = ""
    there: date | None = None


def pace(g: dict, today: date, units) -> Pace:
    now, target = g["latest"], g["target_value"]
    needed = metrics.needed_per_week(now, target, date.fromisoformat(g["target_date"]), today, target < now) if (
        g["target_date"]) else None
    show = lambda kg: formatting.show(abs(kg), "weigh_in", units=units)  # noqa: E731
    if needed and abs(needed) <= now / worked.FASTEST:
        return Pace(needed, f"{'loses' if needed < 0 else 'gains'} the {show(needed)} a week your goal needs")
    if target > now:
        return Pace(None)
    gentle = -now * GENTLE
    return Pace(gentle, f"loses {show(gentle)} a week, 0.7% of your weight",
                "Your goal's date needs over 1% of your weight a week, which is too fast." if needed else "",
                today + timedelta(weeks=(target - now) / gentle))


def _calories(s, user: User, g: dict, today: date) -> tuple[int | None, str]:
    """(the calorie target to offer, where it comes from), or (None, why there is none yet)."""
    from app.services import trends  # its whole read, only when it is needed
    held = trends.read(user.id, today=today, session=s).answer
    steady, by = held["maintenance"], pace(g, today, users.units_for(user))
    if steady is None:
        return None, f"A calorie target can be worked out from your own days once there are enough. {held['maintenance_note']}"
    if by.kg is None:
        return None, "A calorie target for a gain needs a date on the goal that is not too soon."
    rate = worked.for_rate(steady, g["latest"], by.kg)
    kcal = rate.kcal and int(formatting.rounded(rate.kcal, "maintenance"))
    if not kcal or kcal < worked.DOCTORS:
        return None, (f"At the pace of your goal a calorie target comes out under {formatting.show(worked.DOCTORS, 'kcal')} a day, "
                      "and Spotter offers none that low. A later date makes room for one.")
    level = int(formatting.rounded(steady["kcal"], "maintenance"))
    apart = f"{formatting.show(abs(level - kcal), 'kcal')} {'less' if kcal < level else 'more'}"
    there = by.there and f"At that pace you are there around {formatting.day(by.there, today)}."
    return kcal, " ".join(filter(None, (
        f"About {formatting.show(level, 'kcal')} a day keeps your weight steady, by your own last "
        f"{formatting.show(steady['window_days'], 'count')} days, and {apart} {by.says}.", by.too_fast, there)))


def _protein(g: dict) -> tuple[int, str]:
    by_goal = g["target_value"] < g["latest"]
    grams = 5 * round(min(g["latest"], g["target_value"]) * PER_KG / 5)
    return grams, (f"{formatting.show(grams, 'grams')} of protein is {PER_KG} g for each kilo of your "
                   f"{'goal' if by_goal else 'body'} weight, inside the 1.4 to 2.0 advised for people who train.")


def made(s, user: User, today: date) -> Offer | None:
    if targets.aim(user, "food") is not None:
        return None
    unsaid = memory.unsaid(s, user.id, today)
    if subjects.quiet("body weight", unsaid) or _declined(s, user, today):
        return None
    g = goal(s, user, today)
    if g is None:
        return None
    settings, says = {}, []
    if not subjects.quiet("calories", unsaid):
        kcal, said = _calories(s, user, g, today)
        settings |= {"calorie_target_kcal": kcal} if kcal else {}
        says.append(said)
    if targets.aim(user, "protein") is None and not subjects.quiet("protein", unsaid):
        settings["protein_target_g"], said = _protein(g)
        says.append(said)
    return Offer(settings, tuple(says)) if says else None


def may_say(s, user: User, today: date, words: str | None) -> str | None:
    """The words, None where the person asked never to hear of what they are about."""
    return words if words and not subjects.quiet(words, memory.unsaid(s, user.id, today)) else None


def question(s, user: User, today: date, part: str) -> Offer | None:
    if targets.aim(user, "food") is not None or (targets.aim(user, "protein") is not None or _asked(s, user, CALORIES) if part == PROTEIN
                                                else not _may_have_enough(s, user, today)):
        return None
    offer = made(s, user, today)
    ready = offer is not None and "calorie_target_kcal" in offer.settings
    return offer if offer and offer.settings and ready == (part == CALORIES) else None


def at_goal(s, user: User, today: date) -> str | None:
    from app.services import asks
    if not asks.choice(s, user.id)[0]:
        return None
    offer = made(s, user, today)
    if offer is None:
        return None
    if not offer.settings:
        return f"No daily target to offer yet. {' '.join(offer.says)}"
    asks.asked(s, user, CALORIES if "calorie_target_kcal" in offer.settings else PROTEIN)
    return f"{offer.question} {offer.how}"
