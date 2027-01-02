"""Food: what a person ate, the foods they keep, and finding a food to log.

log_food(user_id, data, by)
    data: entries [{description, meal?, kcal?, estimated?, portion?, protein_g?, carbs_g?, fat_g?, macros_estimated?,
    saved_food_id?, servings?, usda_fdc_id?, grams?}] (1 to 30), date? (one date for the call: blank = the person's
    today; never after today; at most two years back), allow_repeat?
    - The tag is the server's (rule 13): saved_food when a saved_food_id is given, usda when a
      usda_fdc_id is given, claude_estimate when estimated is true, else you_said. source is never
      an input.
    - A number and an id never travel together (rule 14): kcal with either id is invalid_field. A
      saved food is logged by id and servings (default 1); a USDA food by id and grams. The app works
      out kcal, stored as a whole number and held to the same 0 to 5,000 a stated number is.
    - description is optional with saved_food_id or usda_fdc_id: it defaults to the saved food's
      name, or the USDA food's description (decision 14). The count goes in servings or grams.
    - USDA ids are looked up before the user row is locked: no network call under the lock. Every check that needs
      no lookup runs first, and with one failing USDA is asked nothing (security part 2, D9: _refused_unlooked).
    - The cached USDA foods the write uses are share-locked after the user row, until it commits (security part 2,
      D32: usda.hold_foods), so the clean-up cannot delete one under it. A food gone between the lookup and the lock
      rolls the write back; the foods are looked up again outside the lock, a second request to USDA counted in
      both budgets as any is, and the write runs once more, going on with whatever that second lookup gave.
    - Macros (contract macros-and-asking.md): protein_g, carbs_g and fat_g in grams, each null when not logged, never
      0 g. With a number they go as sent, kept at 1 dp, marked macros_estimated: false only when sent false, left out
      true (an estimate the person can confirm), and null when the entry holds no macro, whatever was sent. Never
      with an id: a saved food's are its grams a serving times the servings, a USDA food's its grams a 100 g times
      the grams, marked false, and a macro the food has no figure for is null. A worked-out macro is held to the
      range a sent one is, as a worked-out kcal is.
    - portion: how much was eaten, in the person's words, 1 to 64 characters, kept on any entry. An estimate needs
      it: one with none is refused with missing_field (rules.portion_missing), its fix asking the person once, and
      nothing is written. A blank portion on any other entry is left out.
    - notes: free text, on an entry or for the whole log (then on its first entry, before that entry's own, a line
      each), up to rules.TEXT_MAX characters joined.
    - The duplicate guard's entry_tuple leaves out macros, portion and notes: the import's keys are built from it and
      match the rows they wrote. A repeat whose notes are on none of its rows says so in its
      summary (common.note_left_out).
    - The call log: a call whose checks pass notes the bare marker atwater=ran when any entry sent kcal above 0 and
      all three macros. No ratio, no value, no food. Noted here, so a log call of kind food notes it too.
    - A meal slot not given comes from the person's clock (users.now_for): 04:00 to 11:00 breakfast,
      11:00 to 16:00 lunch, 16:00 to 22:00 dinner, 22:00 to 04:00 snack.
    - All or nothing: every entry is checked first, every problem comes back at once.
    - The duplicate guard compares the whole set: the same date and the same
      entries within 10 minutes return the first set with duplicate true.

save_food(user_id, data, by[, drawn_at, food_id, revision])
    data: name, serving_label, kcal_per_serving, grams_per_serving?. The same name (casefolded)
    updates the saved food; a deleted one comes back live.
    - food_id, from the web's edit form only: an edit of that one food, live and at that revision, found under the lock it
      is written in, whatever name was sent: its name stays. One deleted since is not_found and one changed since
      stale_revision; an edit never brings a food back or makes one.
    - A save that changes a food that exists keeps the food as it stood (common.keep_version, contract
      edit-history.md): restore_entry with undo_edit puts it back. A save that changes nothing writes nothing.
    - drawn_at, from the web's edit form only: the food's updated_at as its page drew it. A food that changed
      since is refused with entry_changed, and nothing is saved.

find_food(user_id, query, limit=8)
    A read. The person's saved foods whose name holds the query, most logged first, then by name;
    their own you_said and claude_estimate entries whose description holds it, grouped by the
    casefolded description, most frequent first (an imported entry never: logged_by "import");
    then USDA when the key is set.
    Throttled (decision 13): more than 120 find_food calls in 10 minutes, counted on the person's own
    call-log rows as the write limit counts, is too_many_reads, before any other work.

list_saved_foods(user_id)
    A read for the Foods page: every saved food, live first by name, then the deleted ones, each with
    times_logged and last_logged worked out as find_food does (_usage), so the two agree.

save_food with items (a saved meal, contract macros-and-asking.md): 2 to 30 items, each a saved food (saved_food_id,
    servings), a USDA food (usda_fdc_id, grams) or the person's own (description, kcal, the macros), checked as a food
    entry is. A meal inside a meal, or an item sent with estimated true, is refused. Stored as JSON, each item as
    resolved: description, kcal, the three macros, source and its ids and amounts. kcal_per_serving and the macros a
    serving are the sums, sent by no one: a macro is null when any item lacks it. serving_label defaults to "1 meal".
    A meal is logged by its id as one saved food. A plain save over a saved food keeps a macro a serving left out,
    and one sent as null clears it. grams_per_serving goes the same way: left out of a plain save, a saved food keeps
    its grams and a new one has none; sent as null or "", they are cleared. A save with items clears grams left out:
    a meal's numbers come from its items. A save of a live meal's name with no items is refused with nothing
    written: the meal is changed by sending its items. A deleted food brought back by a plain save takes only the
    macros and grams sent.

day_numbers(user, food_rows, cardio_rows)
    One day's numbers: total, estimated, estimated share, target, remaining, net. log_food and
    get_log both use it. net_kcal only with add_back_exercise_kcal on: food minus each cardio
    entry's estimate, or its machine number when it has no estimate. macros, only when an entry of the day holds a
    macro or a daily macro target is set: {protein, carbs, fat}, each {g: the sum over the entries that hold it, or
    null when none does, entries_without: the day's entries with it null, target_g: the daily target (the user's
    protein_target_g, carbs_target_g, fat_target_g) or null, left_g: target_g minus g, g counted as 0 while null,
    below 0 past it, or null with no target}. The summary's sentence a macro is said only while g is held.

entry_dict and food_dict carry the row's revision, and a write refuses an account without authority (weight._allowed),
before any USDA lookup and again under the lock. A saved food brought back unchanged keeps no version but still moves to
its next revision.

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit), before any other read or work.
"""

import json
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import object_session

from app import calllog, db, fitness_store, formatting, links, metrics, rules, users, whole
from migrations import guess_v1
from app.fitness_store import ActivityCardio as CardioEntry, FoodLog as FoodEntry, FoodSaved as SavedFood
from app.models import IMPORTED, UsdaFood, User
from app.services import amounts, common, holding, targets, usda, weight
from app.services.amounts import Told
from app.thing_store import replace as replace_amounts
from app.services.targets import settings as targets_now  # by a name of its own: targets is what a day's functions are handed
from app.services.common import (
    check_by, check_data, check_read_limit, check_write_limit, dedupe_key, duplicate_note, entry_changed, entry_id,
    keep_version, logged_under, no_account, not_authorized, not_found, opened, owned, truthy,
)

KIND = "food_entry"
ENTRIES = (1, 30)
NUMBER_AND_ID = "the app supplies the number for a saved or USDA food"
SOURCES_SHOWN = {"you_said": "you said", "saved_food": "saved food", "usda": "USDA", "claude_estimate": "estimate"}
ENTRY_FIELDS = ("description", "meal", "kcal", "estimated", "portion", "protein_g", "carbs_g", "fat_g",
                "macros_estimated", "saved_food_id", "servings", "usda_fdc_id", "grams", "holds", "per", "like", "times")
# What a food that is some of an earlier one can be sent with: how much of it, and what is no number of its own.
SIZES = ("times", "servings", "grams")
LIKE_TAKES = ("like", *SIZES, "meal", "description", "portion", "notes", "holds", "per")
MOST_TIMES = 100
ADDS = ("id", "holds", "per")  # what is sent of a food that is there: more of what it holds
MACRO_NAMES = {"protein_g": "protein", "carbs_g": "carbs", "fat_g": "fat"}  # a macro's column, and its key in macros
TARGET_OF = {thing: targets.OF[thing].column for thing in ("food", *MACRO_NAMES.values())}
SIDE_OF = {thing: targets.OF[thing].side for thing in TARGET_OF}  # what each is by itself
MACRO_WORDS = {"protein_g": "Protein", "carbs_g": "Carbs", "fat_g": "Fat"}
# A macro's column, and the user's daily target for it in grams (macros-and-asking.md, decision 2 A).
MACRO_TARGETS = {"protein_g": "protein_target_g", "carbs_g": "carbs_target_g", "fat_g": "fat_target_g"}
PER_SERVING = tuple(f"{m}_per_serving" for m in rules.MACROS)  # a saved food's macros a serving
ATWATER = "atwater"  # the call log's key for the ratios of the macros' kcal to the kcal sent
ATWATER_KCAL = {"protein_g": 4, "carbs_g": 4, "fat_g": 9}  # kcal a gram
MARKS = guess_v1.MARKS  # which numbers are an estimate, of an entry and of a saved food alike: its kcal, its macros
SAVE_FIELDS = ("name", "serving_label", "kcal_per_serving", "estimated", "grams_per_serving", *PER_SERVING,
               "macros_estimated", "items", "holds")
# What a meal's item takes: a saved food, a USDA food, or its own number and macros, stated or estimated.
ITEM_FIELDS = ("description", "kcal", "estimated", "portion", "protein_g", "carbs_g", "fat_g", "macros_estimated",
               "saved_food_id", "servings", "usda_fdc_id", "grams")
A_SERVING = ("serving_label", "grams_per_serving", "kcal_per_serving", *PER_SERVING)  # what 1 serving of a saved food is
MEAL_LABEL = "1 meal"  # a meal's serving_label when none is sent


def entry_fields() -> tuple:
    """The fields a food entry takes: its own, and its note."""
    return (*ENTRY_FIELDS, "notes")


def meal_for(now: datetime) -> str:
    """The meal slot for a local time: 04:00 to 11:00 breakfast, 11:00 to 16:00 lunch, 16:00 to 22:00
    dinner, 22:00 to 04:00 snack (so 00:30 is a late snack, not breakfast)."""
    if now.hour < 4:
        return "snack"
    if now.hour < 11:
        return "breakfast"
    if now.hour < 16:
        return "lunch"
    if now.hour < 22:
        return "dinner"
    return "snack"


def entry_dict(e: FoodEntry) -> dict:
    return {"id": e.id, "date": e.date.isoformat(), "meal": e.meal, "description": e.description,
            "kcal": int(e.kcal), "source": e.source, "estimated": e.estimated, "saved_food_id": e.saved_food_id,
            "servings": e.servings, "usda_fdc_id": e.usda_fdc_id, "grams": e.grams, "protein_g": e.protein_g,
            "carbs_g": e.carbs_g, "fat_g": e.fat_g, "macros_estimated": e.macros_estimated, "portion": e.portion,
            **({"notes": e.notes} if e.notes else {}), "revision": e.revision}


def meal_items(f: SavedFood) -> list[dict] | None:
    """A saved meal's items as stored, or None for a plain food."""
    if f.items is None:
        return None
    try:
        items = json.loads(f.items)
    except ValueError:
        return None
    return items if isinstance(items, list) else None


def food_dict(f: SavedFood) -> dict:
    return {"id": f.id, "name": f.name, "serving_label": f.serving_label, "kcal_per_serving": f.kcal_per_serving,
            "grams_per_serving": f.grams_per_serving, **{column: getattr(f, column) for column in PER_SERVING},
            "items": meal_items(f), **{mark: True for mark in MARKS if getattr(f, mark)}, "revision": f.revision}


def serving_of(e: FoodEntry) -> SavedFood | None:
    """The saved food that says what 1 serving of an entry is. None where a serving was another when the entry was logged, by its words,
    its grams or its figures, or where the versions kept of the food do not tell."""
    saved = e.saved_food if e.saved_food_id is not None else None
    was = common.as_it_stood(object_session(e), saved, e.created_at) if saved is not None else None
    now = common.version_of(saved) if was is not None else {}
    return saved if was is not None and all(was.get(name) == now.get(name) for name in A_SERVING) else None


def saved_parts(e: FoodEntry) -> dict:
    """The saved food an entry came from, by name and serving, for showing it as "Roti × 2" with its
    serving (decision 14). Both null for an entry not logged from a saved food, and the serving where it is not known (serving_of)."""
    food, serving = e.saved_food if e.saved_food_id is not None else None, serving_of(e)
    return {"saved_food_name": food.name if food else None, "serving_label": serving.serving_label if serving else None}


def entry_key(on, rows: list[tuple]) -> str:
    """What makes two food logs the same: the date and the whole set of entries, in any order."""
    return dedupe_key(on, sorted(rows, key=repr))


def entry_tuple(e) -> tuple:
    """The values of one entry that define it: meal, casefolded description, kcal, source and the ids."""
    get = e.get if isinstance(e, dict) else lambda k: getattr(e, k)
    return (get("meal"), get("description").casefold(), int(get("kcal")), get("source"), get("saved_food_id"),
            get("servings"), get("usda_fdc_id"), get("grams"))


def times(per: float | None, amount: float, of: float = 1) -> float | None:
    """What an amount of a food comes to, of its kcal and its macros alike: a serving's or a 100 g's, times the amount, worked in decimals
    so 0.3 x 1.5 is 0.45. of: what the figure is for, where that is not 1, such as 100 g. It divides last, so nothing is lost on the way. It is not rounded here: the field it goes into rounds it once (rules.bounded). Null stays null."""
    return None if per is None else float(Decimal(repr(float(per))) * Decimal(repr(float(amount))) / Decimal(repr(float(of))))


def day_sums(food_rows: list) -> dict[str, whole.Sum]:
    """What the entries come to in kcal and in each macro, by its column: how much of it is an estimate, and how many of them
    have no figure."""
    return {"kcal": whole.added((int(e.kcal), bool(e.estimated)) for e in food_rows),
            **{m: whole.added((getattr(e, m), bool(e.macros_estimated)) for e in food_rows) for m in rules.MACROS}}


def day_macros(user, food_rows: list, targets: dict | None = None, known: bool = True) -> dict | None:
    """The day's macros (FoodDay.macros), or None when no entry of the day holds one and no daily macro target is set:
    so such a day answers as before. Each macro's g is the sum over the entries that hold it, at 1 dp, null when none
    does; target_g the person's daily target or null; left_g the target minus g (g as 0 while null), at 1 dp, or null with
    no target. targets and known: of that day, as day_numbers takes them."""
    sums = day_sums(food_rows)
    targets = targets_now(user) if targets is None else targets
    goals = {m: targets[MACRO_TARGETS[m]] for m in rules.MACROS}
    if all(sums[m].value is None and goals[m] is None for m in rules.MACROS):
        return None
    out = {}
    for m in rules.MACROS:
        held, goal = sums[m], goals[m]
        g = None if held.value is None else rules.keep(held.value, 1)
        out[MACRO_NAMES[m]] = {"g": g, "target_g": goal,
                               "left_g": rules.keep(goal - (g or 0), 1) if goal is not None and known else None,
                               "entries_without": held.without, **({"estimated_g": rules.keep(held.estimated, 1)} if held.estimated else {}),
                               **_side(targets, MACRO_NAMES[m])}
    return out


def day_numbers(user, food_rows: list, cardio_rows: list, targets: dict | None = None, known: bool = True) -> dict:
    """See the module notes. targets: the targets the person had that day (targets.Held.on), in place of today's. known:
    False for a day said to have all its food logged and none is: what was eaten, what is left and the net are then not
    known, and not_known names the total, 0 since a number has to be there."""
    kcal = day_sums(food_rows)["kcal"]
    total, estimated = kcal.value or 0, kcal.estimated
    targets = targets_now(user) if targets is None else targets
    target = targets["calorie_target_kcal"]
    net = None
    if user.add_back_exercise_kcal and known:
        burned = sum(int(c.estimated_kcal if c.estimated_kcal is not None else (c.machine_kcal or 0))
                     for c in cardio_rows)
        net = total - burned
    out = {"total_kcal": total, "estimated_kcal": estimated,
           "estimated_share_pct": round(100 * estimated / total) if total else 0,
           "target_kcal": target, "remaining_kcal": target - total if target is not None and known else None,
           "net_kcal": net, **_side(targets, "food"),
           **({} if known else {"not_known": ["total_kcal"]})}
    macros = day_macros(user, food_rows, targets, known)
    if macros is not None:
        out["macros"] = macros
    return out


def rows_on(s, user_id: int, days) -> list:
    """The foods of some days."""
    return list(s.scalars(select(FoodEntry).where(FoodEntry.user_id == user_id, FoodEntry.date.in_(days),
                                                  FoodEntry.deleted_at.is_(None)).order_by(FoodEntry.id)))


def _day_rows(s, user_id: int, on, today=None, together=None) -> tuple[list, list]:
    """The foods and the cardio that count on a day: what is dated after today is today's (metrics.on_or_before). today: that of a
    whole answer. Left out, it is theirs now. together: as measure.counted has it."""
    today = today or users.today_for(s.get(User, user_id))
    day = metrics.on_or_before(on, today)
    first, last = (metrics.on_or_before(end, today) for end in together or (day, day))
    return tuple([row for row in s.scalars(select(model).where(
        model.user_id == user_id, model.deleted_at.is_(None), model.date >= first, *([model.date <= last] if last < today else []))
        .order_by(model.id)) if metrics.on_or_before(row.date, today) == day] for model in (FoodEntry, CardioEntry))


def _check_entry(s, user_id: int, raw, where: str, default_meal: str,
                 resolved: dict, estimates: bool = False) -> tuple[dict | None, list[dict]]:
    """One entry, checked: its stored values, or the errors. The tag is decided here. estimates: whoever sends it may
    send an estimate of their own, and the refusal of an entry with no kcal says so."""
    if not isinstance(raw, dict):
        return None, [rules.error("invalid_field", f"{where}: an entry must be an object of named fields.",
                                  "Send each entry with description and either kcal, saved_food_id or usda_fdc_id.")]
    errors = [rules.error("invalid_field", f"{where}: '{rules.quote(k)}' is not a field of a food entry.",
                          f"Use: {', '.join(entry_fields())}. source is decided by the server.")
              for k in raw if k not in entry_fields()]
    if not errors and any(common.sent(raw.get(k)) for k in ("like", "times")):
        return _like(s, user_id, raw, where)
    present = lambda k: raw.get(k) not in (None, "")  # noqa: E731
    out = {"saved_food_id": None, "servings": None, "usda_fdc_id": None, "grams": None, "estimated": False,
           **dict.fromkeys(rules.MACROS), "macros_estimated": None}
    if present("meal"):
        out["meal"], err = rules.match_meal(raw["meal"], where)
        errors += [err] if err else []
    else:
        out["meal"] = default_meal
    description = None
    if present("description") or not (present("saved_food_id") or present("usda_fdc_id")):
        description, err = rules.required_text(raw.get("description"), "description", where)
        errors += [err] if err else []
    estimated = truthy(raw.get("estimated"))
    ids = [k for k in ("saved_food_id", "usda_fdc_id") if present(k)]
    if ids and present("kcal"):
        errors.append(rules.error("invalid_field", f"{where}: kcal was sent with {ids[0]}.",
                                  f"Leave kcal out: {NUMBER_AND_ID}."))
    if len(ids) == 2:
        errors.append(rules.error("invalid_field", f"{where}: both saved_food_id and usda_fdc_id were sent.",
                                  "Send one of them."))
    if ids and estimated:
        errors.append(rules.error("invalid_field", f"{where}: estimated was sent with {ids[0]}.",
                                  f"Leave estimated out: {NUMBER_AND_ID}."))
    macros = {}
    for macro in (*rules.MACROS, "macros_estimated"):
        if ids and present(macro):
            errors.append(rules.error("invalid_field", f"{where}: {macro} was sent with {ids[0]}.",
                                      f"Leave {macro} out: {NUMBER_AND_ID}."))
        elif present(macro) and macro != "macros_estimated":
            macros[macro], err = rules.bounded(macro, raw[macro], where)
            errors += [err] if err else []
    portion, err = rules.portion(raw.get("portion"), where)  # nothing, a blank or invisible characters: no portion
    refused = err is not None
    errors += [err] if err else []
    if estimated and not ids and portion is None and not refused:  # decision 6: ask the person, never guess
        errors.append(rules.portion_missing(where))
    notes, err = common.entry_notes(raw)
    errors += [{**err, "message": f"{where}: {err['message']}"}] if err else []
    for wrong, right in (("grams", "saved_food_id"), ("servings", "usda_fdc_id")):
        if present(wrong) and right in ids:
            errors.append(rules.error("invalid_field", f"{where}: {wrong} does not go with {right}.",
                                      "A saved food takes servings. A USDA food takes grams."))
    # An amount with no food to measure it by is refused, never dropped (inputs.md, the fix round).
    for amount, food_id, food in (("servings", "saved_food_id", "a saved food's"), ("grams", "usda_fdc_id",
                                                                                     "a USDA food's")):
        if present(amount) and not ids:
            errors.append(rules.error("invalid_field", f"{where}: {amount} goes only with {food_id}.",
                                      f"Send {amount} with {food} id, or leave it out and send kcal for the amount "
                                      "eaten."))
    told, wrong = amounts.sent(raw.get("holds"), raw.get("per"))
    errors += [{**err, "message": f"{where}: {err['message']}"} for err in wrong]
    if errors:
        return None, errors

    if "saved_food_id" in ids:
        food = owned(s, SavedFood, user_id, raw["saved_food_id"])
        if food is None:
            return None, [{**not_found("saved_food"), "message": f"{where}: " + not_found("saved_food")["message"]}]
        servings, err = rules.bounded("servings", raw.get("servings", 1), where)
        if err:
            return None, [err]
        what = f"{formatting.show(servings, 'servings')} servings of {food.name}"
        kcal, err = _worked(times(food.kcal_per_serving, servings), where, what, "Give fewer servings")
        worked, errs = _worked_macros({m: times(getattr(food, f"{m}_per_serving"), servings) for m in rules.MACROS},
                                      where, what, "Give fewer servings", food.macros_estimated)
        if err or errs:
            return None, ([err] if err else []) + errs
        out.update(source="saved_food", estimated=food.estimated, saved_food_id=food.id, servings=servings, kcal=kcal,
                   description=description or food.name, **worked)
    elif "usda_fdc_id" in ids:
        fdc_id = entry_id(raw["usda_fdc_id"])
        if fdc_id is None:
            return None, [rules.error("invalid_field", f"{where}: usda_fdc_id '{rules.quote(raw['usda_fdc_id'])}' "
                                      "is not an id.", "Use an fdc_id from find_food.")]
        grams, err = rules.bounded("grams", raw.get("grams"), where)
        if err:
            return None, [err]
        found, err = resolved.get(fdc_id, (None, usda.unavailable()))
        if err:
            return None, [err]
        what = f"{formatting.show(grams, 'grams')} of {found['description']}"
        kcal, err = _worked(times(found["kcal_per_100g"], grams, 100), where, what, "Give fewer grams")
        worked, errs = _worked_macros({m: times(found.get(f"{m}_per_100g"), grams, 100) for m in rules.MACROS},
                                      where, what, "Give fewer grams")
        if err or errs:
            return None, ([err] if err else []) + errs
        out.update(source="usda", usda_fdc_id=fdc_id, grams=grams, kcal=kcal,
                   description=description or found["description"][:rules.TEXT_LIMITS["description"]], **worked)
    else:
        kcal, err = rules.bounded("kcal", raw.get("kcal"), where)
        if err and estimates and err["error"] == "missing_field":
            from app import agent_text
            err = {**err, "fix": f"{agent_text.NO_KCAL} {err['fix']}"}
        if err:
            return None, [err]
        out.update(source="claude_estimate" if estimated else "you_said", estimated=estimated, kcal=kcal,
                   description=description, **macros)
        if macros:  # left out, the mark is true: a slip shows as an estimate, never as the person's own number
            out["macros_estimated"] = truthy(raw["macros_estimated"]) if present("macros_estimated") else True
    out["portion"] = portion
    if notes:  # no key without text: an import compares a row with what it read in before by these values
        out["notes"] = notes
    if told:  # the same
        out["holds"] = told
    return out, []


def _like(s, user_id: int, raw: dict, where: str) -> tuple[dict | None, list[dict]]:
    """An entry that is some of a food logged before: every number and mark is that entry's own, by how much of it there is now, and
    not those of a saved food as it is now. Its meal too, unless one is sent. like in the answer: that entry, and how much of it."""
    def refused(field: str, why: str, fix: str) -> tuple[None, list[dict]]:
        return None, [rules.error("invalid_field", f"{where}: {why}", f"{holding.things.WROTE_NOTHING} {fix}", field=field)]

    sizes = [k for k in SIZES if common.sent(raw.get(k))]
    if not common.sent(raw.get("like")):
        return refused("times", "times was sent with no like.", "Send like, the id of the food it is some of.")
    if more := [k for k in raw if k not in LIKE_TAKES and common.sent(raw[k])]:
        return refused(more[0], f"{more[0]} was sent with like.", "like takes every number from the food logged before. If this one "
                                "differs in more than how much, leave like out.")
    if len(sizes) > 1:
        return refused(sizes[1], f"{sizes[0]} and {sizes[1]} were both sent.", "Send one of them.")
    was = owned(s, FoodEntry, user_id, raw["like"])
    if was is None:
        return None, [{**not_found(KIND), "message": f"{where}: {not_found(KIND)['message']}"}]
    size, part, errors = sizes[0] if sizes else None, (1.0, 1), []  # part: how much of it, of how much there was
    if size == "times":
        much = rules.to_float(raw["times"])
        if much is None or not 0 < much <= MOST_TIMES:
            return refused("times", f"times '{rules.as_sent(raw['times'])}' is not a number above 0 and up to {MOST_TIMES}.",
                           "Send how much of it there was, such as 0.5.")
        part = (much, 1)
    elif size:
        if not getattr(was, size):
            return refused(size, f"{rules.quote(was.description)} (id {was.id}) was not logged in {size}.", "Send times, such as 0.5 for half of it.")
        now, err = rules.bounded(size, raw[size], where)
        if err:
            return None, [err]
        part = (now, getattr(was, size))
    much = times(1, *part)
    out = {k: getattr(was, k) for k in ("saved_food_id", "usda_fdc_id", "estimated", "source", "macros_estimated", "description",
                                        "meal", "portion", "kcal", *rules.MACROS, "servings", "grams")} | {"like": (was, much)}
    if serving_of(was) is None:
        out["saved_food_id"] = None  # what 1 serving was is not known any more, so nothing new is said or worked out by it
    if much != 1:
        from app.services import places  # here, not above: places reads the food
        what = f"{formatting.show(much, 'servings')} × {was.description}"
        for field in ("kcal", *rules.MACROS):
            if out[field] is not None:
                out[field], err = _worked(times(out[field], *part), where, what, "", field)
                errors += [{**err, "fix": "Give less of it."}] if err else []
        for field in ("servings", "grams"):
            if out[field] is not None:
                out[field], err = rules.bounded(field, times(out[field], *part), where)
                errors += [err] if err else []
        out["portion"] = was.portion and places.cut(f"{formatting.show(much, 'servings')} × {was.portion}", rules.TEXT_LIMITS["portion"])
    for field, read in (("meal", rules.match_meal), ("description", lambda value, at: rules.required_text(value, "description", at)),
                        ("portion", rules.portion)):
        value = raw[field] if common.sent(raw.get(field)) else out[field]
        out[field], err = (None, None) if value is None else read(value, where)
        errors += [err] if err else []
    notes, err = common.entry_notes(raw)
    told, wrong = amounts.sent(raw.get("holds"), raw.get("per"))
    errors += [{**err, "message": f"{where}: {err['message']}"} for err in ([err] if err else []) + wrong]
    return (None, errors) if errors else (out | ({"notes": notes} if notes else {}) | ({"holds": told} if told else {}), [])


def _worked(value: float, where: str, what: str, fewer: str, field: str = "kcal") -> tuple[int | None, dict | None]:
    """A kcal (or a macro) the app worked out, held to the same range a stated number is."""
    number, err = rules.bounded(field, value, where)
    if err is None:
        return number, None
    lo, hi, _ = rules.NUMBERS[field]
    quantity = rules.NUMBER_QUANTITIES[field]
    unit = "" if field == "kcal" else f" of {MACRO_NAMES[field]}"
    return None, rules.error("invalid_field", f"{where}: {rules.quote(what)} works out at "
                             f"{formatting.show(value, quantity)}{unit}, outside {rules.span(lo, hi, quantity)} "
                             "for one entry.", f"{fewer}: the app supplies the number for a saved or USDA food.")


def _worked_macros(values: dict, where: str, what: str, fewer: str, guess=False) -> tuple[dict, list[dict]]:
    """A saved or USDA food's macros for the amount, each held to its range ({} of errors when they fit), and its
    mark: the food's own, guess, when it holds any, else null."""
    out, errors = {}, []
    for m, value in values.items():
        if value is None:
            out[m] = None
            continue
        out[m], err = _worked(value, where, what, fewer, m)
        errors += [err] if err else []
    out["macros_estimated"] = guess if any(out[m] is not None for m in rules.MACROS) else None
    return out, errors


# What an entry of a food is measured in: its amount's column, the food's id, the food's table, the food's numbers for how
# much, and what a caller sends less of when a number goes past its range.
AMOUNTS = (("servings", "saved_food_id", SavedFood, "per_serving", 1), ("grams", "usda_fdc_id", UsdaFood, "per_100g", 100))


def amount_of(row) -> tuple | None:
    """The row of AMOUNTS an entry's numbers were worked out by, whether or not it still names the food, or None for one whose numbers were
    said or estimated."""
    return next((of for of in AMOUNTS if getattr(row, of[0])), None)


def _its_food(s, row, of: tuple):
    at = getattr(row, of[1])
    return None if at is None else s.get(of[2], at)


def measured(row, told: list[Told], new: dict | None = None) -> tuple[float, dict | None]:
    """(how many servings or grams of a food were eaten, for a figure that is per some of them, None), or an error where such a
    figure came and nobody knows. new: what an edit makes of the food."""
    of = amount_of(row)
    if of is not None:
        return (new or {}).get(of[0], getattr(row, of[0])), None
    return 1, rules.error(
        "invalid_field", f"per was sent, and how many servings or grams of {rules.quote(row.description)} there were is not known.",
        f"{holding.things.WROTE_NOTHING} Send each amount for the whole portion, with no per.", field="per") if any(
            one.per is not None for one in told) else None


def _for_it(found, of: tuple, field: str, much: float) -> float | None:
    """What this much of a food comes to. of: its row of AMOUNTS."""
    each = found and getattr(found, f"{field}_{of[3]}")
    return times(each, much, of[4])


def _as_its_food(row, found, of: tuple, field: str) -> bool:
    """Whether a number of an entry is what its food comes to for the amount it has."""
    stored, worked = getattr(row, field), _for_it(found, of, field, getattr(row, of[0]))
    return stored == worked if None in (stored, worked) else rules.bounded(field, worked)[0] == stored


def by_its_food(s, row) -> bool:
    """Whether the food an entry is of is still the one it was logged from, by its kcal."""
    of = amount_of(row)
    found = _its_food(s, row, of)
    return found is not None and _as_its_food(row, found, of, "kcal")


def reworked(s, row, amount: float) -> tuple[dict, list[str], list[dict]]:
    """(an entry's kcal and macros for another amount of the same food, the macros that stay since the person stated them,
    errors). No network: from the food as it is held here, as a log works them out. Where that is not the food the entry was
    logged from, as it was changed or is gone since, from the entry's own numbers, by how much the amount moved. So is a number
    whose mark is not the food's: the person confirmed it here, or the food's became a guess, or a stated one, later."""
    of = was, *_ = amount_of(row)
    held, found = getattr(row, was), _its_food(s, row, of)
    fields = ("kcal", *rules.MACROS)

    def alike(field: str) -> bool:
        mark = "estimated" if field == "kcal" else "macros_estimated"
        return bool(getattr(row, mark)) == bool(getattr(found, mark, False))
    by_food = by_its_food(s, row)
    stays = [f for f in rules.MACROS if by_food and not _as_its_food(row, found, of, f)]
    values = {f: _for_it(found, of, f, amount) if by_food and alike(f) else times(getattr(row, f), amount, held) for f in fields if f not in stays}
    out, errors = {}, []
    what = f"{formatting.show(amount, was)}{' servings' if was == 'servings' else ''} of {row.description}"
    for f, value in values.items():
        if value is not None:
            out[f], err = _worked(value, "The new amount", what, f"Give {'fewer' if amount > held else 'more'} {was}", f)
            errors += [err] if err else []
    return out, stays, errors


def _usda_ids(raw) -> list[int]:
    """The USDA ids log_food will need, read from the entries before anything is locked."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and item.get("usda_fdc_id") not in (None, "") \
                and item.get("kcal") in (None, "") and item.get("saved_food_id") in (None, ""):
            fdc_id = entry_id(item["usda_fdc_id"])
            if fdc_id is not None and fdc_id not in out:
                out.append(fdc_id)
    return out


def whose(entry, words: dict = SOURCES_SHOWN) -> list[str]:
    """Who supplied an entry's kcal, in words by its source, and that it is an estimate where the food it came from is one."""
    get = entry.get if isinstance(entry, dict) else lambda k: getattr(entry, k)
    guess = [words["claude_estimate"]] if get("estimated") else []
    return list(dict.fromkeys([words.get(get("source"), get("source")), *guess]))


def _summary(on, today, rows: list[FoodEntry], day: dict, holds: str) -> str:
    """'Tue 10 Nov. Lunch: Roti, 240 kcal, saved food. Day total 2,430 kcal, 980 kcal of it estimated.
    430 kcal over the 2,000 kcal target.' One sentence an entry, its tag in its own slot."""
    kcal = lambda n: formatting.show(n, "kcal")  # noqa: E731
    return f"{formatting.day(on, today)}." + "".join(
        f" {e.meal.capitalize()}: {e.description}, {kcal(e.kcal)}, {', '.join(whose(e))}." for e in rows
    ) + (f" {holds}" if holds else "") + day_text(day)


def _side(aims, thing: str) -> dict:
    """{target_side: the side of a target that is not what the thing is by itself}, {} where it is or where there is no target."""
    other = aims.other(thing) if aims[TARGET_OF[thing]] is not None else None
    return {"target_side": other} if other else {}


def least(held: dict, thing: str) -> bool:
    """Whether a day's target of a thing is one to reach. held: the day for food, its macro for the 3 others."""
    return held.get("target_side", SIDE_OF[thing]) == "or more"


def reached(held: dict, thing: str) -> bool:
    """Whether a day has as much as a target to reach asks for. One to stay under is never reached."""
    left = held.get("remaining_kcal" if thing == "food" else "left_g")
    return least(held, thing) and left is not None and left <= 0


def total_text(day: dict) -> str:
    """What was eaten in a day, and how much of it is a guess: "Day total 2,430 kcal, 980 kcal of it estimated." """
    guess = f", {formatting.show(day['estimated_kcal'], 'kcal')} of it estimated" if day["estimated_kcal"] else ""
    return f"Day total {formatting.show(day['total_kcal'], 'kcal')}{guess}."


def day_text(day: dict) -> str:
    """The day's own sentences of a food log's summary, each with a space before it: ' Day total 2,430 kcal, 980 kcal
    of it estimated. 430 kcal over the 2,000 kcal target.', then the macros'."""
    kcal = lambda n: formatting.show(n, "kcal")  # noqa: E731
    text = f" {total_text(day)}"
    if day["remaining_kcal"] is not None:
        left, target = formatting.show(day["remaining_kcal"], "kcal_left"), kcal(day["target_kcal"])
        text += (f" The {target} {targets.WORD} is reached." if reached(day, "food") else
                 f" {left} {'the' if day['remaining_kcal'] < 0 else 'of the'} {target} {targets.WORD}.")
    return text + macros_text(day.get("macros"))


def macros_text(macros: dict | None) -> str:
    """The day's macros in words, one sentence a macro that an entry holds: " Protein 92 g so far, 30 g of it estimated, 1 entry with none,
    58 g left of the 150 g target." "so far" only while an entry of the day has none; the target's part only with a target
    set, worded as the calorie target's is: "the 150 g target is reached.", and "12 g over the 150 g target." of one they said to stay
    under. "" for a day with no macro."""
    out = ""
    for m, word in MACRO_WORDS.items():
        held = (macros or {}).get(MACRO_NAMES[m])
        if not held or held["g"] is None:
            continue
        out += f" {word} {formatting.show(held['g'], 'grams')}"
        n, guess = held["entries_without"], whole.guessed(held["g"], held.get("estimated_g", 0), lambda g: formatting.show(g, "grams"))
        out += (" so far" if n else "") + (f", {guess.lower()}" if guess else "")
        if n:
            out += f", {formatting.show(n, 'count')} {'entry' if n == 1 else 'entries'} with none"
        if held.get("left_g") is not None:
            left, target = held["left_g"], formatting.show(held["target_g"], "grams")
            if reached(held, MACRO_NAMES[m]):
                out += f", the {target} {targets.WORD} is reached"
            else:
                out += f", {formatting.show(abs(left), 'grams')} {'over the' if left < 0 else 'left of the'} {target} {targets.WORD}"
        out += "."
    return out


def atwater_items(checked: list[dict]) -> list[str]:
    """The call log's atwater ratios: each entry that sent kcal above 0 and all three macros, its 4 x protein + 4 x
    carbs + 9 x fat over its kcal, at 2 dp. No value of the food itself."""
    items = []
    for entry in checked:
        if entry["source"] not in ("you_said", "claude_estimate") or not entry["kcal"]:
            continue
        if all(entry[m] is not None for m in rules.MACROS):
            kcal_of = sum(ATWATER_KCAL[m] * entry[m] for m in rules.MACROS)
            items.append(str(formatting.shown_number(kcal_of / entry["kcal"], "rate")))
    return items


def note_atwater(items: list[str]) -> None:
    """The bare marker atwater=ran on the call's row when any entry has a ratio, as the per-hand check's pair=ran is.
    No ratio is written (consent-and-policy.md, D22). Nothing when no entry has one."""
    if items:
        calllog.note(ATWATER, "ran")


class Foods(dict):
    """The USDA foods a call names, looked up before its lock: {fdc_id: (the food, None) or (None, its refusal)}. again:
    whether a food that has left the cache since raises usda.FoodGone, so the call is taken back and looked up again:
    once, so not on its second run, which goes on with what it was given (D32)."""
    again = True


def unlooked(user_id: int, data: dict, by: str, foods: dict | None = None) -> dict | None:
    """The refusal of a food log by every check that needs no lookup and no lock, or None (D9). With foods, looked up
    since: by those of the foods themselves too."""
    if _adds(data):
        return None  # its checks are of a food that is there, under the lock
    return _refused_unlooked(user_id, data, _usda_ids(data.get("entries"))[:ENTRIES[1]], lambda s, user, resolved:
                             _entries(s, user, data, resolved if foods is None else foods, by)[2], by)


def log_food(user_id: int, data: dict | None, by: str, foods: dict | None = None) -> dict:
    """Log one or more food entries. Returns {kind: "food_entry", ids, duplicate, entries, day, summary,
    links {day, foods}[, note][, new][, held_note]} or {error, message, fix}. See the module notes. held_note: what the note says of
    what the foods hold, for an answer of several. A food sent by the id of one that is there is not logged (_added).

    foods: the USDA foods the entries name, looked up already (items.looked_up). Nothing is fetched then, and the
    checks that come before a lookup are left to the ones under the lock: the way in for a caller that holds the
    person's lock, where a lookup would hold it for as long as USDA takes."""
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    if _adds(data):
        return holding.whole_write(user_id, data, by, _added)
    if foods is not None:
        return _log_food_locked(user_id, data, by, foods, getattr(foods, "again", True))
    # USDA first, outside any transaction: a lookup is a network call and may write the cache,
    # and neither may happen while this person's row is locked. A caller already at the write limit
    # is refused before any lookup (an unlocked count; the locked check below is the real one), so a
    # throttled loop never spends the USDA quota.
    wanted = _usda_ids(data.get("entries"))[:ENTRIES[1]]
    if wanted:
        with db.new_session() as s:
            limited = check_write_limit(s, user_id)
        if limited:
            return limited
        # D9: every check that needs no lookup first; with one failing, USDA is asked nothing.
        refused = unlooked(user_id, data, by)
        if refused:
            return refused
    try:
        return _log_food_locked(user_id, data, by, _looked_up(wanted), True)
    except usda.FoodGone:  # D32: a cached food went between the lookup and the lock: looked up again, once
        _claim_open_again()
    return _log_food_locked(user_id, data, by, _looked_up(wanted), False)


def _looked_up(wanted: list) -> Foods:
    """{fdc_id: usda.food's answer} for the wanted ids, outside any lock. The first that fails ends them: the call is
    refused on it; an id left out is unavailable."""
    resolved = Foods()
    for fdc_id in wanted:
        resolved[fdc_id] = usda.food(fdc_id)
        if resolved[fdc_id][1] is not None:
            break
    return resolved


def _claim_open_again() -> None:
    """D32: the write's transaction rolled back, and with it the key row lock_user wrote for a keyed call: the claim
    is open again, so the write's second run claims the key anew under its own lock (common.lock_user)."""
    claim = common._CLAIM.get()
    if claim is not None:
        claim["row"] = None


def _log_food_locked(user_id: int, data: dict, by: str, resolved: dict, again: bool) -> dict:
    """log_food's transaction, under the person's lock. again: usda.hold_foods raises FoodGone for a cached food gone
    since the lookup (the first run); False on the second run."""
    with db.session_scope() as s:
        user, err = opened(s, user_id, by)
        if err:
            return err
        today = users.today_for(user)
        on, checked, errors = _entries(s, user, data, resolved, by)
        if errors:
            return rules.combine(errors)
        usda.hold_foods(s, resolved, again)  # D32: the cached foods this write names stay until it commits
        note_atwater(atwater_items(checked))

        key = entry_key(on, [entry_tuple(e) for e in checked])
        rows = None
        if not truthy(data.get("allow_repeat")):
            rows = _first_set(s, user.id, on, key, checked)
        duplicate = rows is not None
        had = holding.before(s, user.id)
        sent = [e.get("holds", []) for e in checked]
        if not duplicate:
            rows = [FoodEntry(user_id=user.id, date=on, meal=e["meal"], description=e["description"], kcal=e["kcal"],
                              source=e["source"], estimated=e["estimated"], saved_food_id=e["saved_food_id"],
                              servings=e["servings"], usda_fdc_id=e["usda_fdc_id"], grams=e["grams"],
                              protein_g=e["protein_g"], carbs_g=e["carbs_g"], fat_g=e["fat_g"],
                              macros_estimated=e["macros_estimated"], portion=e["portion"],
                              notes=e.get("notes", ""), logged_by=by, dedupe_key=key) for e in checked]
            elsewhere, err = amounts.whole_or_none(s, _logged, rows, sent, [e.get("like") for e in checked])
            if err:
                return err
        day = day_numbers(user, *_day_rows(s, user.id, on), targets.held(s, user, today).on(on))
        out = {"kind": KIND, "ids": [r.id for r in rows], "duplicate": duplicate,
               "entries": [entry_dict(r) for r in rows], "day": day,
               "summary": ("Already logged: " if duplicate else "") + _summary(on, today, rows, day, holding.of_foods(s, rows)),
               "links": {"day": links.page("day", date=on), "foods": links.page("foods")}}
        guesses = sum(1 for r in rows if r.estimated)
        if duplicate:
            out["summary"] += common.note_left_out([(entry_tuple(e), e.get("notes", "")) for e in checked],
                                                   [(entry_tuple(r), r.notes) for r in rows])
            out["note"] = duplicate_note("meal")
            held_note = holding.unsaved_of(s, [(row, told, measured(row, told)[0]) for row, e in _paired(rows, checked)
                                               for told in [e.get("holds", [])]])
            return out | _notes(out, held_note)
        news, made = holding.news(s, user.id, had)
        whose_figures = [f"{rules.quote(row.description)} has the figures of {formatting.day(e['like'][0].date, today)} (id {e['like'][0].id})."
                         for row, e in zip(rows, checked, strict=True) if "like" in e]
        held_note = holding.said(*whose_figures, holding.not_known(s, rows, today), *elsewhere, news).get("note", "")
        out |= {"new": made} if made else {}
        if asking := asked(rows, day):
            out["note"] = asking
        elif guesses:
            out["note"] = (f"{formatting.show(guesses, 'count')} {'entry is' if guesses == 1 else 'entries are'} the assistant's "
                           f"{'estimate' if guesses == 1 else 'estimates'}: the person can confirm or correct "
                           f"{'it' if guesses == 1 else 'them'}, and the day total says how much of it is estimated.")
        return out | _notes(out, held_note)


def _notes(out: dict, held_note: str) -> dict:
    """The note of an answer with what it says of what the foods hold, and that alone beside it."""
    return {**holding.said(out.get("note", ""), held_note), "held_note": held_note} if held_note else {}


def _paired(rows: list[FoodEntry], checked: list[dict]) -> list[tuple[FoodEntry, dict]]:
    """Each food of a set that was there already, with the one sent that it is."""
    left = list(checked)
    return [(row, left.pop(next(n for n, e in enumerate(left) if entry_tuple(e) == entry_tuple(row)))) for row in rows]


def _logged(s, rows: list[FoodEntry], sent: list[list[Told]], likes: list[tuple | None]) -> tuple[list[str] | None, dict | None]:
    """New foods written with what each holds: what is said of the amounts that are numbers of a food itself. likes: the earlier food
    each is some of, and how much of it."""
    s.add_all(rows)
    s.flush()
    elsewhere = []
    for n, (row, told, like) in enumerate(zip(rows, sent, likes, strict=True), 1):
        count, err = measured(row, told)
        wrote, err = (None, err) if err else (
            amounts.first(s, row, told, count=count, like=like) if told or like or row.saved_food_id else (None, None))
        if err:
            return None, {**err, "message": f"Entry {n}: {err['message']}"}
        elsewhere += [holding.left_out(row, told, wrote.elsewhere)] if wrote else []
    return elsewhere, None


def _adds(data: dict) -> bool:
    """Whether a call is of a food that is there, by its id, and logs none."""
    raw = data.get("entries")
    return isinstance(raw, list) and any(isinstance(one, dict) and common.sent(one.get("id")) for one in raw)


def _added(s, user: User, data: dict, by: str) -> tuple[dict | None, dict | None]:
    """What a food that is there holds beside what is known, added and nothing written over. The answer of a log with changed in it."""
    raw, today = data["entries"], users.today_for(user)
    if len(raw) != 1:
        return None, rules.error("invalid_field", "id was sent among several foods.", f"{holding.things.WROTE_NOTHING} id is that of a food "
                                 "logged before. Send it with holds alone, 1 food an item.", field="id")
    one = raw[0]
    more = [*(k for k in one if k not in ADDS and common.sent(one[k])), *(k for k in ("date", "notes") if common.sent(data.get(k)))]
    told, errors = amounts.sent(one.get("holds"), one.get("per"))
    if more:
        errors = [rules.error("invalid_field", f"{rules.quote(more[0])} was sent with id, which is that of a food logged before.",
                              f"{holding.things.WROTE_NOTHING} Send id with holds alone. edit_entry changes anything else of that food. A new "
                              "food takes no id, and a saved food goes by saved_food_id.", field="id")]
    elif not told and not errors:
        errors = [rules.error("missing_field", "id was sent with no holds.", f"{holding.things.WROTE_NOTHING} Send holds: name, amount, unit "
                              "and from for each thing the food holds.", field="holds")]
    if errors:
        return None, rules.combine(errors)
    row = owned(s, FoodEntry, user.id, one["id"])
    if row is None:
        return None, not_found(KIND)
    count, err = measured(row, told)
    if err:
        return None, err
    had = holding.before(s, user.id)
    wrote, err = amounts.add(s, row, told, by, count=count)
    err = err or amounts.there_already(s, row, told, wrote.kept, "food", row.description)
    if err:
        return None, err
    news, made = holding.news(s, user.id, had)
    held = holding.in_words(s, row)
    day = day_numbers(user, *_day_rows(s, user.id, row.date), targets.held(s, user, today).on(row.date))
    return {"kind": KIND, "ids": [row.id], "duplicate": False, "changed": ["holds"] if wrote.written else [], "entries": [entry_dict(row)],
            "day": day, "summary": f"Nothing more was logged. {holding.start(row.description)} (id {row.id}) holds {held or 'nothing with a figure'}.",
            "links": {"day": links.page("day", date=row.date), "foods": links.page("foods")},
            **_notes({}, holding.said(holding.not_known(s, [row], today), holding.left_out(row, told, wrote.elsewhere), news).get("note", "")),
            **({"new": made} if made else {})}, None


def asked(rows: list[FoodEntry], day: dict) -> str:
    """What the assistant is asked for when the person keeps to an amount of a macro and the food just logged has no figure for
    it: its own estimate, marked as one, as a food's calories are. Spotter makes none up. A saved or USDA food is not asked for,
    its numbers being its own. "" with nothing missing."""
    rows = [row for row in rows if row.source in ("you_said", "claude_estimate")]
    kept = {m: held["target_g"] for m in rules.MACROS if (held := (day.get("macros") or {}).get(MACRO_NAMES[m])) and held["target_g"]}
    lacks = {m: [row.id for row in rows if getattr(row, m) is None] for m in kept}
    lacks = {m: ids for m, ids in lacks.items() if ids}
    if not lacks:
        return ""
    ids = sorted({id_ for some in lacks.values() for id_ in some})
    return (f"They keep to a day's {' and '.join(MACRO_NAMES[m] for m in lacks)}, and food {', '.join(map(str, ids))} has none. "
            f"Now send your estimate: edit_entry with {', '.join(lacks)} and estimated true. Tell them it is one.")


def _entries(s, user: User, data: dict, resolved: dict, by: str) -> tuple:
    """log_food's checks of the date and every entry: (the date, the checked entries, every error). An assistant
    is told once that it may estimate."""
    errors, estimates = [], by == "claude"
    on, err = rules.entry_date(data.get("date"), users.today_for(user), "meals")
    errors += [err] if err else []
    raw = data.get("entries")
    lo, hi = ENTRIES
    if not isinstance(raw, list) or not lo <= len(raw) <= hi:
        count = len(raw) if isinstance(raw, list) else 0
        errors.append(rules.error("invalid_field", f"entries holds {count}. It needs {lo} to {hi}.",
                                  "Send entries as a list: one object per food, each with a description."))
        raw = raw[:hi] if isinstance(raw, list) else []
    default_meal = meal_for(users.now_for(user))
    checked = []
    for n, item in enumerate(raw, start=1):
        entry, errs = _check_entry(s, user.id, item, f"Entry {n}", default_meal, resolved, estimates)
        estimates = estimates and not any(e["error"] == "missing_field" and "kcal" in e["message"] for e in errs)
        errors += errs
        checked.append(entry)
    return on, checked, errors + _top_note(data, checked)


def _top_note(data: dict, checked: list) -> list[dict]:
    """The note sent for the whole log, put on its first entry: before that entry's own, on a line of its own. The
    errors: the note's, or the two past the limit together. Run with the checks that need no lookup, so a note that is
    too long asks USDA nothing."""
    note, err = common.entry_notes(data)
    if err:
        return [err]
    if not note or not checked or checked[0] is None:
        return []
    joined = "\n".join(text for text in (note, checked[0].get("notes")) if text)
    if len(joined) > rules.TEXT_MAX:
        return [rules.error("invalid_field", f"The log's notes and Entry 1's would be "
                            f"{formatting.show(len(joined), 'count')} characters together, and the most is "
                            f"{formatting.show(rules.TEXT_MAX, 'count')}.",
                            "The log's notes go on its first entry. Send shorter notes.")]
    checked[0]["notes"] = joined
    return []


# D9: what a USDA food is taken to be while the checks that need no lookup run first: no kcal and no macro, so no
# worked-out number is refused on it.
STAND_IN = {"description": "", "kcal_per_100g": 0, **dict.fromkeys(usda.MACRO_COLUMNS)}


def _refused_unlooked(user_id: int, data: dict, wanted: list, check, by: str) -> dict | None:
    """D9: before any USDA lookup, the refusal of every check that needs none, run with STAND_IN for each wanted
    food and no lock; None when they all pass. check(s, user, resolved) gives the errors. No account: no_account.
    An account without authority is refused here too, so it never sets off a lookup; the
    check under the lock is the one that counts."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        refused = not_authorized(s, user, by)
        if refused:
            return refused
        errors = check(s, user, dict.fromkeys(wanted, (STAND_IN, None)))
    return rules.combine(errors) if errors else None


def _first_set(s, user_id: int, on, key: str, checked: list[dict]) -> list | None:
    """A live entry for each food of this meal, among those logged as this same set in the last 10 minutes, each as it
    stands now and none counted twice; or None when any food has none. The key alone is no proof: several logs can
    share it, and any of their foods may have been deleted or changed since."""
    held: dict[str, list] = {}
    for row in logged_under(s, FoodEntry, user_id, on, key):
        held.setdefault(entry_key(on, [entry_tuple(row)]), []).append(row)
    rows = []
    for entry in checked:
        same = held.get(entry_key(on, [entry_tuple(entry)]))
        if not same:
            return None
        rows.append(same.pop(0))
    return sorted(rows, key=lambda r: r.id)


# ---------------------------------------------------------------- saved foods

def save_food(user_id: int, data: dict | None, by: str, drawn_at=None, food_id=None, revision=None) -> dict:
    """Keep a food for logging by id, or, with food_id, edit that one at this revision. Returns {kind: "saved_food", id, created, food, summary, links {foods}}
    or {error, message, fix}."""
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    meal = data.get("items") is not None
    # A meal's USDA items are looked up before the lock, as log_food's are: no network call under it.
    wanted = _usda_ids(data.get("items"))[:rules.MEAL_ITEMS[1]] if meal else []
    if wanted:
        with db.new_session() as s:
            limited = check_write_limit(s, user_id)
        if limited:
            return limited
        # D9: every check that needs no lookup first (the meal's sums need the foods: not added up here).
        refused = _refused_unlooked(user_id, data, wanted,
                                    lambda s, user, resolved: _save_values(s, user, data, resolved, meal, False)[0],
                                    by)
        if refused:
            return refused
    try:
        return _save_food_locked(user_id, data, by, drawn_at, meal, _looked_up(wanted), True, food_id, revision)
    except usda.FoodGone:  # D32: as log_food
        _claim_open_again()
    return _save_food_locked(user_id, data, by, drawn_at, meal, _looked_up(wanted), False, food_id, revision)


def _save_food_locked(user_id: int, data: dict, by: str, drawn_at, meal: bool, resolved: dict, again: bool,
                      food_id=None, revision=None) -> dict:
    """save_food's transaction, under the person's lock; again as in _log_food_locked."""
    with db.session_scope() as s:
        user, err = opened(s, user_id, by)
        if err:
            return err
        food = None
        if food_id is not None:  # an edit: of a live row, by its id and its revision
            food = owned(s, SavedFood, user.id, food_id)
            refused = not_found("saved_food") if food is None else fitness_store.stale(food, revision)
            if refused:
                return refused
            data = {**data, "name": food.name}
        errors, values = _save_values(s, user, data, resolved, meal, True)
        if errors:
            return rules.combine(errors)
        usda.hold_foods(s, resolved, again)  # D32: as log_food
        name_key = " ".join(values["name"].split()).casefold()
        if food is None:
            food = s.scalar(select(SavedFood).where(SavedFood.user_id == user.id, SavedFood.name_key == name_key))
        created = food is None
        if created:
            food = SavedFood(user_id=user.id, name_key=name_key)
        else:
            stale = entry_changed(food, drawn_at)
            if stale:
                return stale
        was_deleted = not created and food.deleted_at is not None
        if not meal:
            values.update(_marks(food, values, data))
        if not meal and not created and food.items is not None and not was_deleted:
            return meal_name_taken(food.name)  # a plain save would drop the meal's foods
        if not meal and was_deleted:  # one brought back plain starts from what is sent, never a meal's sums
            values.update({field: None for field in (*PER_SERVING, "grams_per_serving") if field not in values})
        told, had = values.pop("holds", []), holding.before(s, user.id)
        wrote, err = amounts.whole_or_none(s, _kept, food, values, told, by, created)
        if err:
            return err
        news, made = holding.news(s, user.id, had)
        held = holding.in_words(s, food)
        grams = f", {formatting.show(food.grams_per_serving, 'grams')} a serving" if food.grams_per_serving else ""
        verb = "Saved" if created else ("Brought back and updated" if was_deleted else "Updated")
        items = meal_items(food)
        foods = f", from {formatting.show(len(items), 'count')} foods" if items else ""
        return {"kind": "saved_food", "id": food.id, "created": created, "food": {**food_dict(food), **holding.of_each(s, [food])[food.id]},
                "summary": (f"{verb} {food.name}: {food.serving_label} is "
                            f"{formatting.show(food.kcal_per_serving, 'kcal_per_serving')}"
                            f"{', an estimate' if food.estimated else ''}{grams}{foods}."
                            + serving_macros_text(food) + (f" A serving holds {held}." if held else "")),
                "links": {"foods": links.page("foods")},
                **holding.said(holding.stays(s, wrote.kept), holding.left_out(food, told, wrote.elsewhere), news),
                **({"new": made} if made else {})}


def _kept(s, food: SavedFood, values: dict, told: list[Told], by: str, created: bool) -> tuple[amounts.Wrote | None, dict | None]:
    """A saved food written, with what a serving of it holds. One that was deleted holds what is sent and nothing else."""
    def put():
        for field, value in values.items():
            setattr(food, field, value)
        food.deleted_at = None
    if created:
        put()
        s.add(food)
        s.flush()
        return amounts.first(s, food, told)
    was_deleted = food.deleted_at is not None
    plan, err = amounts.planned(s, food, told, anew=was_deleted)
    if err:
        return None, err
    holds = bool(plan.gone or plan.new)
    differs = holds or any(getattr(food, field) != value for field, value in values.items())
    if differs:
        keep_version(s, food, by, of_amounts=holds)  # the food as it stands, before it changes
    elif was_deleted:
        common.turn(food)  # brought back as it was: no version kept, still a change of the food
    if differs or was_deleted:  # a save that changes nothing writes nothing, and updated_at stays
        put()
        s.flush()
        replace_amounts(s, food, plan.gone, plan.new)
    return plan.wrote, None


def _marks(food: SavedFood, values: dict, data: dict) -> dict:
    """Which of a plain food's numbers are an estimate: as the save says. Where it says nothing, a number that stays as it was
    stays what it was, a new kcal is the person's, and new macros are what the kcal is."""
    said = {mark: truthy(data[mark]) for mark in MARKS if data.get(mark) not in (None, "")}

    def moved(*fields) -> bool:
        return any(f in values and values[f] != getattr(food, f) for f in fields)
    kcal = said.get("estimated", bool(food.estimated) and not moved("kcal_per_serving"))
    macros = said.get("macros_estimated", kcal if moved(*PER_SERVING) else bool(food.macros_estimated))
    held = [f for f in PER_SERVING if values.get(f, getattr(food, f)) is not None]
    if not macros and not all(f in values for f in held):  # one mark for the three: the person's own only together, as an entry's
        macros = bool(food.macros_estimated)
    return {"estimated": kcal, "macros_estimated": macros and bool(held)}


def _save_values(s, user: User, data: dict, resolved: dict, meal: bool, add_up: bool) -> tuple[list, dict]:
    """save_food's checks: (every error, the values to save). add_up: a meal's items added up into its numbers (only
    with the foods looked up)."""
    errors, values = [], {}
    values["name"], err = rules.required_text(data.get("name"), "name")
    errors += [err] if err else []
    if meal and data.get("serving_label") in (None, ""):
        values["serving_label"] = MEAL_LABEL
    else:
        values["serving_label"], err = rules.required_text(data.get("serving_label"), "serving_label")
        errors += [err] if err else []
    if meal:
        sent = [f for f in ("kcal_per_serving", *PER_SERVING) if data.get(f) not in (None, "")]
        errors += [rules.error("invalid_field", f"{f} was sent with items.",
                               f"Leave {f} out: Spotter adds up a meal's numbers from its items.") for f in sent]
        errors += [rules.error("invalid_field", f"{mark} was sent with items.",
                               f"Send {mark} on each item that is an estimate.") for mark in MARKS if truthy(data.get(mark))]
        items, errs = _meal_items(s, user.id, data["items"], resolved)
        errors += errs
        if items is not None and not errs and add_up:
            sums, errs = _meal_sums(items)
            errors += errs
            values.update(sums, items=json.dumps(items), **{mark: any(one.get(mark) for one in items) for mark in MARKS})
    else:
        values["kcal_per_serving"], err = rules.bounded("kcal_per_serving", data.get("kcal_per_serving"))
        errors += [err] if err else []
        for field in (f for f in PER_SERVING if f in data):  # left out: a saved one is kept, a new food has none
            values[field] = None
            if data[field] not in (None, ""):
                values[field], err = rules.bounded(field, data[field])
                errors += [err] if err else []
        values["items"] = None
    if meal or "grams_per_serving" in data:  # left out of a plain save: a saved one is kept, a new food has none
        values["grams_per_serving"] = None
        if data.get("grams_per_serving") not in (None, ""):
            values["grams_per_serving"], err = rules.bounded("grams_per_serving", data["grams_per_serving"])
            errors += [err] if err else []
    values["holds"], wrong = amounts.sent(data.get("holds"))
    errors += wrong
    unknown = [k for k in data if k not in SAVE_FIELDS]
    errors += [rules.error("invalid_field", f"'{rules.quote(k)}' is not a field of a saved food.",
                           f"Use: {', '.join(SAVE_FIELDS)}.") for k in unknown]
    return errors, values


def meal_name_taken(name: str) -> dict:
    """A plain save of a live saved meal's name: refused, so the meal keeps its foods (the web's MEAL_NAME_TAKEN)."""
    return rules.error("invalid_field", f"name '{rules.quote(name)}' is a saved meal.",
                       "Send the meal's foods as items to change it, or give another name. Nothing was saved.")


def serving_macros_text(f: SavedFood) -> str:
    """A saved food's macros a serving in words: " Protein 3 g, carbs 18 g and fat 0.4 g a serving." "" with none."""
    held = [f"{MACRO_NAMES[m]} {formatting.show(getattr(f, f'{m}_per_serving'), 'grams')}" for m in rules.MACROS
            if getattr(f, f"{m}_per_serving") is not None]
    if not held:
        return ""
    words = held[0] if len(held) == 1 else ", ".join(held[:-1]) + " and " + held[-1]
    return f" {words[:1].upper()}{words[1:]} a serving{', an estimate' if f.macros_estimated else ''}."


def _meal_items(s, user_id: int, raw, resolved: dict) -> tuple[list[dict] | None, list[dict]]:
    """A meal's items, each checked as a food entry is (_check_entry) and kept as resolved: {description, kcal,
    protein_g, carbs_g, fat_g, source, saved_food_id, servings, usda_fdc_id, grams}, with its portion and its marks where it
    has them, and a false one of macros beside a guessed kcal, so that an item sent back as it was given stays as it is. Or the errors, every one at once. A saved food that is a meal itself is refused (decision 10)."""
    lo, hi = rules.MEAL_ITEMS
    if not isinstance(raw, list) or not lo <= len(raw) <= hi:
        count = len(raw) if isinstance(raw, list) else 0
        return None, [rules.error("invalid_field", f"items holds {count}. A meal needs {lo} to {hi}.",
                                  f"Send items as a list: one object per food of the meal, {lo} to {hi}.")]
    items, errors = [], []
    for n, item in enumerate(raw, start=1):
        where = f"Item {n}"
        if not isinstance(item, dict):
            errors.append(rules.error("invalid_field", f"{where}: an item must be an object of named fields.",
                                      "Send each item with saved_food_id, usda_fdc_id, or description and kcal."))
            continue
        unknown = [k for k in item if k not in ITEM_FIELDS]
        if unknown:
            errors += [rules.error("invalid_field", f"{where}: '{rules.quote(k)}' is not a field of a meal's item.",
                                   f"Use: {', '.join(ITEM_FIELDS)}.") for k in unknown]
            continue
        entry, errs = _check_entry(s, user_id, _marked(item), where, "lunch", resolved)
        if errs:
            errors += errs
            continue
        if entry["saved_food_id"] is not None and s.get(SavedFood, entry["saved_food_id"]).items is not None:
            errors.append(rules.meal_in_a_meal(where))
            continue
        items.append({**{k: entry[k] for k in ("description", "kcal", *rules.MACROS, "source", "saved_food_id",
                                               "servings", "usda_fdc_id", "grams")},
                      **{k: entry[k] for k in ("portion", *MARKS)
                         if entry[k] or k == "macros_estimated" and entry["estimated"] and entry[k] is not None}})
    return (None if errors else items), errors


def _marked(item: dict) -> dict:
    """An item whose macros come with no mark: they are what its kcal is, as a plain food's are (_marks)."""
    sent = any(item.get(m) not in (None, "") for m in rules.MACROS)
    mark = {"macros_estimated": truthy(item.get("estimated"))} if sent and item.get("macros_estimated") is None else {}
    return {**item, **mark}


def _meal_sums(items: list[dict]) -> tuple[dict, list[dict]]:
    """A meal's kcal and macros a serving: the sums of its items, a macro null when any item lacks it, each held to
    the range one sent for a saved food is."""
    totals = {"kcal_per_serving": sum(i["kcal"] for i in items),
              **{f"{m}_per_serving": (None if any(i[m] is None for i in items) else sum(i[m] for i in items))
                 for m in rules.MACROS}}
    out, errors = {}, []
    for field, value in totals.items():
        if value is None:
            out[field] = None
            continue
        out[field], err = rules.bounded(field, value)
        if err:
            lo, hi, _ = rules.NUMBERS[field]
            quantity = rules.NUMBER_QUANTITIES[field]
            errors.append(rules.error("invalid_field", f"The meal's {field} works out at "
                                      f"{formatting.show(value, quantity)}, outside {rules.span(lo, hi, quantity)}.",
                                      "Save fewer foods or smaller amounts in the meal."))
    return out, errors


# ---------------------------------------------------------------- finding a food

def find_food(user_id: int, query, limit=8) -> dict:
    """Saved and recent first, then USDA. Returns {query, saved, recent, usda, usda_note, summary} or an error."""
    text, err = rules.text(query, "query", 100)
    if err:
        return err
    if not text:
        return rules.error("missing_field", "query is missing.", "Give the food's name, such as banana.")
    count, err = _limit(limit)
    if err:
        return err
    needle = " ".join(text.split()).casefold()
    with db.new_session() as s:
        if s.get(User, user_id) is None:
            return no_account()
        limited = check_read_limit(s, user_id, "find_food")
        if limited:
            return limited
        used = _usage(s, user_id)
        foods = [f for f in s.scalars(select(SavedFood).where(SavedFood.user_id == user_id,
                                                              SavedFood.deleted_at.is_(None)))
                 if needle in f.name_key]
        foods.sort(key=lambda f: (-used.get(f.id, (0, None))[0], f.name_key))
        holds = holding.of_each(s, foods[:count])
        saved = [{**food_dict(f), **holds[f.id], "times_logged": used.get(f.id, (0, None))[0],
                  "last_logged": used[f.id][1].isoformat() if f.id in used else None} for f in foods[:count]]

        groups: dict[str, dict] = {}
        # An imported entry is the other app's record, often a meal's or a day's total: never offered back.
        for e in s.scalars(select(FoodEntry).where(
                FoodEntry.user_id == user_id, FoodEntry.deleted_at.is_(None), FoodEntry.logged_by != IMPORTED,
                FoodEntry.source.in_(("you_said", "claude_estimate"))).order_by(FoodEntry.date, FoodEntry.id)):
            folded = " ".join(e.description.split()).casefold()
            if needle not in folded:
                continue
            g = groups.setdefault(folded, {"times": 0})
            g.update(id=e.id, description=e.description, kcal=int(e.kcal), source=e.source, last_logged=e.date.isoformat())
            g["times"] += 1
        # Most frequent first; between equals, the one logged most recently.
        recent = sorted(sorted(groups.values(), key=lambda g: g["last_logged"], reverse=True),
                        key=lambda g: -g["times"])[:count]
        recent = [{k: g[k] for k in ("id", "description", "kcal", "source", "last_logged", "times")} for g in recent]

    found, err = usda.search(text)
    if err is None:
        found, usda_note = found[:count], None
    else:
        found = None
        usda_note = ("USDA lookup is off: no key is set." if err["error"] == "usda_off"
                     else err["message"].removesuffix(".") + ": use a saved food or the person's own number.")
    count = lambda n: formatting.show(n, "count")  # noqa: E731
    summary = f"For '{rules.quote(text)}': {count(len(saved))} saved, {count(len(recent))} recent"
    summary += f", {count(len(found))} from USDA." if found is not None else ". " + usda_note
    return {"query": text, "saved": saved, "recent": recent, "usda": found, "usda_note": usda_note,
            "summary": summary}


def _usage(s, user_id: int) -> dict[int, tuple[int, object]]:
    """{saved food id: (times logged, last date logged)} over the person's live entries. find_food and
    list_saved_foods both read it, so the Foods page and Claude see the same counts."""
    return {fid: (n, last) for fid, n, last in s.execute(
        select(FoodEntry.saved_food_id, func.count(), func.max(FoodEntry.date)).where(
            FoodEntry.user_id == user_id, FoodEntry.deleted_at.is_(None), FoodEntry.saved_food_id.is_not(None))
        .group_by(FoodEntry.saved_food_id))}


def list_saved_foods(user_id: int) -> dict:
    """Every saved food the person has, for the Foods page: live ones first by name, then the deleted.

    Returns {foods [{id, name, serving_label, kcal_per_serving, grams_per_serving, times_logged,
    last_logged, deleted_at}], summary} or {error, message, fix}. A read: no lock."""
    with db.new_session() as s:
        if s.get(User, user_id) is None:
            return no_account()
        used = _usage(s, user_id)
        rows = sorted(s.scalars(select(SavedFood).where(SavedFood.user_id == user_id)),
                      key=lambda f: (f.deleted_at is not None, f.name_key, f.id))
        foods = [{**food_dict(f), "times_logged": used.get(f.id, (0, None))[0],
                  "last_logged": used[f.id][1].isoformat() if f.id in used else None,
                  "deleted_at": f.deleted_at.isoformat() if f.deleted_at else None} for f in rows]
    live = sum(1 for f in foods if f["deleted_at"] is None)
    summary = f"{formatting.show(live, 'count')} saved food{'s' if live != 1 else ''}"
    summary += f", {formatting.show(len(foods) - live, 'count')} deleted." if len(foods) > live else "."
    return {"foods": foods, "summary": summary}


def _limit(value) -> tuple[int | None, dict | None]:
    if value is None:
        return 8, None
    number = rules.to_float(value)
    if number is None or number != int(number) or not 1 <= number <= 25:
        return None, rules.error("invalid_field", f"limit '{rules.quote(value)}' is not a whole number from 1 to 25.",
                                 "Give limit from 1 to 25, or leave it out for 8.")
    return int(number), None


# ---------------------------------------------------------------- a food logged before: find_food's repeat

REPEAT_DAYS = 366  # the history repeat reads: the 366 days ending today, the longest range that read takes


def repeat(user_id: int, name, food_id=None, servings=None) -> dict:
    """Whether the person logged this food before, from their own saved-food entries over the REPEAT_DAYS ending
    today, and the serving it was logged on: repeat_food_history's answer as it gives it (status, and a question, the
    options to confirm, or the serving basis; with food_id and servings, the kcal at that basis)."""
    from decimal import InvalidOperation
    from app.services import context_activity
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = users.today_for(user)
    try:
        amount = None if servings is None else Decimal(str(servings))
        found = context_activity.repeat_food_history(
            user_id, name=name, start=today - timedelta(days=REPEAT_DAYS - 1), end=today,
            confirmed_food_id=food_id, amount=amount, unit="servings" if amount is not None else None)
    except (ValueError, TypeError, InvalidOperation):
        return rules.error("invalid_field", "repeat reads a saved food by its name, up to 128 characters, and "
                                            "servings as a number above 0.",
                           "Send query as the saved food's name, and servings above 0, or leave servings out.")
    if found.get("status") == "not_allowed":
        return weight._refused()
    return found


def find_food_repeat(user_id: int, query, limit=None, *, food_id=None, servings=None) -> dict:
    """find_food, with repeat added: what repeat gives for the query."""
    out = find_food(user_id, query, **({} if limit is None else {"limit": limit}))
    if "error" in out:
        return out
    again = repeat(user_id, query, food_id, servings)
    if "error" in again:
        return again
    return {**out, "repeat": again}
