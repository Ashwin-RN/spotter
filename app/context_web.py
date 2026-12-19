import re
from functools import partial
from uuid import uuid4

from sqlalchemy import select
from starlette.datastructures import UploadFile
from starlette.requests import Request

from app import db, fitness_store, rules
from app.services import athlete_context, common, context_activity
from app.services.athlete_context import ContextError


KINDS = ("aim", "priority", "constraint", "food", "training", "schedule", "coverage", "source", "intention")
ERRORS = {
    "not_allowed": "Your current settings do not allow this.",
    "invalid_permission": "Turn on keeping context before sharing it.",
    "revision_conflict": "This record changed. Review the current version before editing.",
    "key_reused": "This form was already used for a different change. Reload the page.",
    "revision_not_found": "That earlier version is not available.",
    "invalid_expiry": "Use a date and time with its timezone offset.",
}
CONFIRM = "Confirm this change before submitting."
REVISION_MAX = 2**31 - 1
ATTEMPTS = (1, 1000)  # context_activity.record_climb takes at most 1000
CLIMB_TEXT = {"scale": 32, "grade": 24}  # the most characters record_climb takes, as the page's maxlength says


def form_key(form) -> str:
    """The posted form's key (the hidden field web.form_key() filled). A missing or malformed one: a new key of the
    request's own, so the write runs once with no earlier one to match, as a house form's does without a key."""
    key = form.get("key")
    return key if common.is_key(key) else uuid4().hex


REFERENCE = re.compile(r"[A-Za-z0-9_-]{1,64}", re.ASCII)


def reference(value) -> str:
    """A posted note id or approval token as the services make them: letters, digits, - and _ only. Anything else is
    "", which no row matches, so a character the database cannot compare never reaches it."""
    return value if isinstance(value, str) and REFERENCE.fullmatch(value) else ""


def whole(value, low: int, high: int) -> int:
    """A whole number from low to high in the number grammar the house forms take (rules.to_float), so "1_0",
    "٨٠" and "８０" are refused, not read as 10 and 80. Anything else raises ValueError."""
    number = rules.to_float(value) if isinstance(value, str) else None
    if number is None or not number.is_integer() or not low <= number <= high:
        raise ValueError("not a whole number in range")
    return int(number)


async def context_page(request: Request):
    from app import web

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    error = None
    if request.method == "POST":
        form = await request.form()
        action = form.get("action")
        try:
            if action == "permissions":
                retain, share = form.get("retain") == "yes", form.get("share") == "yes"
                if form.get("confirmed") != "yes":
                    raise ContextError(CONFIRM)
                await web._db(partial(athlete_context.set_permissions, user.id, retain=retain, share=share,
                                      key=form_key(form)))
            else:
                if form.get("confirmed") != "yes":
                    raise ContextError(CONFIRM)
                key = form_key(form)
                payload = {field: str(form.get(field) or "") for field in
                           ("kind", "scope", "text", "source_domain", "expires_at")}
                if action == "create":
                    await web._db(partial(athlete_context.create, user.id, key=key, confirmed=True, **payload))
                else:
                    ident = reference(form.get("id"))
                    prior = whole(form.get("revision"), 0, REVISION_MAX)
                    args = dict(key=key, expected_revision=prior, confirmed=True)
                    if action == "edit":
                        await web._db(partial(athlete_context.edit, user.id, ident, **args, **payload))
                    elif action == "restore":
                        restore = whole(form.get("restore_revision"), 1, REVISION_MAX)
                        await web._db(partial(athlete_context.restore, user.id, ident, restore_revision=restore, **args))
                    elif action == "erase":
                        await web._db(partial(athlete_context.erase, user.id, ident, **args))
                    else:
                        raise ContextError("invalid_action")
            return web.redirect("/settings/context?saved=1")
        except ContextError as exc:
            error = CONFIRM if str(exc) == CONFIRM else ERRORS.get(str(exc), "Check the fields and try again.")
        except (ValueError, OverflowError):
            error = "Check the fields and try again."
    permissions = await web._db(athlete_context.permissions, user.id)
    records = await web._db(athlete_context.list_records, user.id)
    return web.page(request, "athlete_context.html", user=user, permissions=permissions,
                    records=records, kinds=KINDS, saved=request.query_params.get("saved") == "1",
                    error=error, status_code=400 if error else 200)


RECENT_CLIMBS = 20  # the climbs the page lists, newest first, once activities have switched
CLIMB_ACTIONS = ("edit", "delete")


def recent_climbs(user_id: int) -> list[dict]:
    """The person's live climbs on the switched store, newest first: what the page lists with an edit and a delete
    each. Only once activities have switched (Stage 4): the old table's climbs are never edited."""
    model = fitness_store.climb_model()
    with db.new_session() as s:
        rows = s.scalars(select(model).where(model.user_id == user_id, model.deleted_at.is_(None))
                         .order_by(model.date.desc(), model.id.desc()).limit(RECENT_CLIMBS)).all()
        return [climb_fields(r) for r in rows]


def climb_fields(row) -> dict:
    return {"id": row.id, "revision": row.revision, "date": row.date.isoformat(), "scale": row.scale,
            "grade": row.grade, "attempts": row.attempts, "completed": bool(row.completed)}


def own_climb(user_id: int, ident: int) -> dict | None:
    """One of the person's live climbs on the switched store, as the page lists it, or None."""
    model = fitness_store.climb_model()
    with db.new_session() as s:
        row = s.scalar(select(model).where(model.user_id == user_id, model.id == ident, model.deleted_at.is_(None)))
        return None if row is None else climb_fields(row)


async def change_climb(request: Request, user, form, today):
    """A listed climb's edit or delete (Stage 4), through edit_entry and delete_entry with its revision, as the page
    drew it. A Response, or the page's error words for a refusal: nothing is written then."""
    from app import web

    action = form.get("action")
    try:
        ident = whole(form.get("id"), 1, REVISION_MAX)
        revision = whole(form.get("revision"), 1, REVISION_MAX)
        if action == "delete":
            result = await web.write(user, "delete_entry", web.services.delete_entry, user.id, "climb", ident, "web",
                                     None, None, revision)
        else:
            # The house checks, as for a new climb: then the five fields as edit_entry takes them.
            on, err = rules.entry_date(form.get("date"), today)
            texts = {name: rules.required_text(form.get(name), name, limit=most) for name, most in CLIMB_TEXT.items()}
            if err or any(bad for _, bad in texts.values()):
                raise ValueError
            sent = dict(date=on.isoformat(), scale=texts["scale"][0], grade=texts["grade"][0],
                        attempts=whole(form.get("attempts"), *ATTEMPTS), completed=form.get("completed") == "yes")
            current = await web._db(own_climb, user.id, ident)
            if current is None:
                return web.not_found_page(request)
            changes = {name: value for name, value in sent.items() if value != current[name]}
            if not changes:  # nothing differs: marked, but never as saved
                return web.redirect("/settings/climbing?unchanged=1")
            result = await web.write(user, "edit_entry", web.services.edit_entry, user.id, "climb", ident,
                                     {**changes, "revision": revision}, "web")
    except (ValueError, OverflowError):
        return "Check the date, grade and number of attempts, then save the climb."
    codes = web.codes(result)
    if "too_many_writes" in codes:
        return web.too_many(request, result)
    if "not_found" in codes:
        return web.not_found_page(request)
    if "stale_revision" in codes:
        return web.changed_page(request, "climb", "the climbing page")
    if web.failed(result):
        return "Spotter could not save that climb. Check the fields and try again."
    return web.redirect("/settings/climbing?" + ("deleted=1" if action == "delete" else "saved=1"))


async def climbing_page(request: Request):
    from app import web

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    today = web.users.today_for(user)
    error = None
    switched = fitness_store.active("activity")
    if request.method == "POST" and switched and (await request.form()).get("action") in CLIMB_ACTIONS:
        answer = await change_climb(request, user, await request.form(), today)
        if not isinstance(answer, str):
            return answer
        error = answer
    elif request.method == "POST":
        form = await request.form()
        try:
            if form.get("confirmed") != "yes":
                raise ValueError
            # The house checks: an entry's date (YYYY-MM-DD, not after today, not over 2 years back), text with no
            # control character and within its limit, and a whole number of attempts.
            on, err = rules.entry_date(form.get("date"), today)
            texts = {name: rules.required_text(form.get(name), name, limit=most) for name, most in CLIMB_TEXT.items()}
            if err or any(bad for _, bad in texts.values()):
                raise ValueError
            args = dict(on=on, scale=texts["scale"][0], grade=texts["grade"][0],
                        attempts=whole(form.get("attempts"), *ATTEMPTS), completed=form.get("completed") == "yes",
                        key=form_key(form), approved=True)
            outcome = await web._db(partial(context_activity.record_climb, user.id, **args))
            if outcome.get("status") != "recorded":
                error = "Spotter could not save that climb. Check the fields and try again."
            else:
                return web.redirect("/settings/climbing?saved=1")
        except (ValueError, OverflowError):
            error = "Check the date, grade and number of attempts, then confirm the climb."
    climbs = await web._db(recent_climbs, user.id) if switched else None
    return web.page(request, "athlete_climbing.html", user=user, today=today.isoformat(), error=error,
                    saved=request.query_params.get("saved") == "1", climbs=climbs,
                    deleted=switched and request.query_params.get("deleted") == "1",
                    unchanged=switched and request.query_params.get("unchanged") == "1",
                    climb_words=web.climb_words, today_date=today, status_code=400 if error else 200)


async def weight_page(request: Request):
    from app import context_precision, web

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    error = None
    if request.method == "POST":
        form = await request.form()
        if web.weight_store.active():
            data = {"action": str(form.get("action") or ""), "proposal": reference(form.get("proposal"))}
            result = await web.write(user, "log_bodyweight", web.services.log_bodyweight, user.id, data, "web")
            if result.get("cancelled"):
                return web.redirect("/today")
        else:
            result = await web._db(context_precision.confirm, user.id, reference(form.get("proposal")))
        if "error" not in result:
            return web.redirect("/settings/weigh-in-confirm?saved=1")
        error = result.get("message") or "Spotter could not save that weigh-in. Reload the page and try again."
    pending = None if web.weight_store.active() else await web._db(context_precision.pending, user.id)
    return web.page(request, "athlete_weight_confirm.html", user=user, proposal=pending,
                    error=error, saved=request.query_params.get("saved") == "1", status_code=400 if error else 200)


async def import_page(request: Request):
    from app import web
    from app.services import context_import

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    result = None
    if request.method == "POST":
        form = await request.form()
        action = form.get("action")
        if action == "confirm":
            result = await web._db(context_import.confirm, user.id, reference(form.get("token")))
        elif action == "cancel":
            await web._db(context_import.cancel, user.id, reference(form.get("token")))
            return web.redirect("/settings/import")
        else:
            uploaded = form.get("csv")
            if not isinstance(uploaded, UploadFile):
                result = {"error": "missing_file", "message": "Choose a CSV file."}
            else:
                try:
                    content = await uploaded.read(1024 * 1024 + 1)
                finally:
                    await uploaded.close()
                def option(name):
                    return str(form.get(name) or "") or None
                result = await web._db(partial(context_import.preview, user.id, content,
                                               source=option("source") or "generic",
                                               distance_unit=option("distance_unit"),
                                               weight_unit=option("weight_unit"), length_unit=option("length_unit")))
    return web.page(request, "athlete_import.html", user=user, result=result,
                    status_code=400 if result and "error" in result else 200)
