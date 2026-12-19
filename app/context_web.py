import re
from functools import partial
from uuid import uuid4

from sqlalchemy import select
from starlette.datastructures import UploadFile
from starlette.requests import Request

from app import db, fitness_store, rules
from app.services import athlete_context, common, context_activity, memory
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
    if memory.active():  # private notes on the switched store (Stage 7): the pilot's services are never called
        return await notes_page(request, user)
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


# ---------------------------------------------------------------- private notes, once memory has switched (Stage 7)

# The notes page: the two choices, then, with keep on, a new note, the person's notes (active first, history and the
# deleted ones apart) and the Markdown download. Every form posts here with its action, the revision it was drawn with
# (a note's, or the choices') and the hidden key. The person's own page needs keep only, never share. Each write goes
# through web.write under the function an assistant's call would name, so it is logged, limited and keyed as theirs.
NOTE_ENDS = ("resolved", "done", "cancelled")
NOTE_ACTIONS = ("edit", *NOTE_ENDS, "reopen", "delete", "restore")
NOTE_FIELDS = ("text", "kind", "subject", "exercise", "body_region", "date", "for_date", "until")
NOTE_SAVED = {"choices": "Choices saved.", "note": "Note saved.", "edited": "Note saved.", "ended": "Note ended.",
              "reopened": "Note open again.", "restored": "Note restored.",
              "same": "This note is already there, so nothing new was saved."}
# A listed note's edit form: each field by the name memory.edit takes it, and the name the note's view shows it by.
NOTE_EDIT = {"text": ("text", "text"), "kind": ("note_kind", "kind"), "subject": ("subject", "subject"),
             "exercise": ("exercise", "exercise"), "body_region": ("body_region", "body_region"),
             "date": ("date", "effective_on"), "for_date": ("for_date", "for_date"), "until": ("until", "until")}
NOTE_KEPT = ("kind", "subject", "date")  # a note always has one: left empty, it stays as it is
NOTE_DELETED = "Note deleted. Restore, under Deleted, brings it back."
NOTE_REFUSED = "That note was not saved. Check each field and try again."
NOTE_WHERE = "your notes"
PAGE_PATH = "/settings/context"
NOTE_DELETE_NOTE = "Delete hides it. Restore, on your notes page, brings it back."
KEEP_WARNING = "Turning keep off erases every note and its history for good."
KIND_WORDS = (("fact", "Fact"), ("constraint", "Constraint: something to work around"),
              ("preference", "Preference"), ("intention", "Intention: something you mean to do"))
SUBJECT_WORDS = (("aims", "Aims"), ("body", "Body"), ("food", "Food"), ("training", "Training"), ("life", "Life"),
                 ("gaps", "Gaps: what your log misses"))
MARKDOWN_NAME = "spotter-notes.md"


def _choose(user_id: int, keep: bool, share: bool, revision: int) -> dict:
    """memory.set_choices with its arguments by position, as web.write passes them."""
    return memory.set_choices(user_id, keep=keep, share=share, revision=revision)


def _sent_note(form) -> dict:
    """A new note's fields as typed: each one left empty is left out, so the service's default stands."""
    return {name: str(form.get(name)) for name in NOTE_FIELDS if str(form.get(name) or "").strip()}


def _edited(form, current: dict | None) -> dict:
    """A listed note's edit form as memory.edit takes it: only the fields the form holds and the person changed, so a
    field the form shows another way (a note about a family of lifts shows no lift) is never changed by being sent
    back. An empty optional field clears it. current: the note as own_note gives it, or None (then every field the
    form holds is sent, and memory.edit answers as it does for any note it cannot change)."""
    out = {}
    for name, (field, shown) in NOTE_EDIT.items():
        if name not in form:
            continue
        value = str(form.get(name))
        if name != "text":
            value = value.strip() or None
            if value is None and name in NOTE_KEPT:
                continue
        if current is not None and current.get(shown) == value:
            continue
        out[field] = value
    return out


def _revision(form) -> int | None:
    """The revision a form was drawn with, or None when it carries none that is a plain whole number."""
    try:
        return whole(form.get("revision"), 0, REVISION_MAX)
    except (ValueError, OverflowError):
        return None


async def change_note(request: Request, user, action: str, note_id, revision: int | None, form=None):
    """A listed note's edit, end, reopen, delete or restore, with the revision its form was drawn with. A Response;
    nothing is written on a refusal. No revision: the changed page for a note of the person's (a form drawn before
    the switch, or tampered with), else not found, as for any other kind."""
    from app import web

    if type(note_id) is not int:
        return web.not_found_page(request)
    if revision is None:
        mine = await web._db(_holds_note, user.id, note_id)
        return web.changed_page(request, "note", NOTE_WHERE) if mine else web.not_found_page(request)
    if action == "delete":
        result = await web.write(user, "delete_entry", memory.delete, user.id, note_id, "web", None, None, revision)
    elif action == "restore":
        result = await web.write(user, "restore_entry", memory.restore, user.id, note_id, "web", False, revision)
    else:
        if action == "edit":
            changes = _edited(form, await web._db(memory.own_note, user.id, note_id))
        else:
            changes = {"state": "active" if action == "reopen" else action}
        result = await web.write(user, "edit_entry", memory.edit, user.id, note_id, {**changes, "revision": revision},
                                 "web")
    codes = web.codes(result)
    if "too_many_writes" in codes:
        return web.too_many(request, result)
    if "not_found" in codes:
        return web.not_found_page(request)
    if "stale_revision" in codes:
        return web.changed_page(request, "note", NOTE_WHERE)
    if web.failed(result):
        return None
    if action == "delete":
        return web.redirect(PAGE_PATH + "?deleted=1")
    mark = {"edit": "edited", "reopen": "reopened", "restore": "restored"}.get(action, "ended")
    return web.redirect(PAGE_PATH + "?saved=" + mark)


def _holds_note(user_id: int, note_id: int) -> bool:
    """Whether this note id is one of the person's own, deleted or not. A read only."""
    with db.new_session() as s:
        return s.scalar(select(memory.MemoryNote.id).where(memory.MemoryNote.user_id == user_id,
                                                          memory.MemoryNote.id == note_id)) is not None


async def notes_page(request: Request, user):
    """GET: the notes page, or with view=markdown the download, built now and never stored. POST: one form's
    action. See the notes above NOTE_ENDS."""
    from app import web

    if request.method != "POST":
        if request.query_params.get("view") == "markdown":
            text = await web._db(memory.own_markdown, user.id)
            if text is None:
                return web.not_found_page(request)
            return web.Response(text, media_type="text/markdown; charset=utf-8",
                                headers={"Content-Disposition": f'attachment; filename="{MARKDOWN_NAME}"'})
        return await notes_view(request, user)
    form = await request.form()
    action = form.get("action")
    if action == "choices":
        revision = _revision(form)
        if revision is None:
            return web.changed_page(request, "choice", NOTE_WHERE)
        result = await web.write(user, "memory_choices", _choose, user.id, form.get("keep") == "yes",
                                 form.get("share") == "yes", revision)
        if "stale_revision" in web.codes(result):
            return web.changed_page(request, "choice", NOTE_WHERE)
        if web.failed(result):
            return await notes_view(request, user, "Spotter could not save these choices.", 400)
        return web.redirect(PAGE_PATH + "?saved=choices")
    if action == "add":
        result = await web.write(user, "log", memory.save, user.id, _sent_note(form), "web")
        if "too_many_writes" in web.codes(result):
            return web.too_many(request, result)
        if web.failed(result):
            return await notes_view(request, user, NOTE_REFUSED, 400)
        return web.redirect(PAGE_PATH + ("?saved=same" if result.get("duplicate") else "?saved=note"))
    if action in NOTE_ACTIONS:
        try:
            note_id = whole(form.get("id"), 1, REVISION_MAX)
        except (ValueError, OverflowError):
            return web.not_found_page(request)
        answer = await change_note(request, user, action, note_id, _revision(form), form)
        if answer is not None:
            return answer
    return await notes_view(request, user, NOTE_REFUSED, 400)


async def notes_view(request: Request, user, error: str | None = None, status_code: int = 200):
    from app import web

    found = await web._db(_choices_of, user.id)
    listed = await web._db(memory.own_notes, user.id)
    params = request.query_params
    saved = NOTE_SAVED.get(params.get("saved")) if not error else None
    return web.page(request, "memory_notes.html", user=user, choices=found, notes=listed, error=error,
                    saved=saved, deleted=NOTE_DELETED if params.get("deleted") == "1" and not error else None,
                    keep_warning=KEEP_WARNING, kinds=KIND_WORDS, subjects=SUBJECT_WORDS,
                    regions=tuple((r, r) for r in memory.REGIONS), ends=memory.ENDS, current_tab="settings",
                    status_code=status_code)


def _choices_of(user_id: int) -> dict:
    with db.new_session() as s:
        return memory.choices(s, user_id)


async def note_delete_page(request: Request, user, entry_id: str):
    """GET /entries/context/{id}/delete, the page a note's links.delete names (Stage 7): the note, what Delete does,
    then Delete and Keep it, on the delete page the other kinds share. Delete posts back to the same address
    (delete_note). Keep off, another person's, a deleted or a missing note: the one 404."""
    from app import web

    note = await web._db(memory.own_note, user.id, int(entry_id)) if web.plain_id(entry_id) else None
    if note is None:
        return web.not_found_page(request)
    return web.page(request, "delete_entry.html", kind="context", entry_id=note["id"], kind_name="note",
                    line=note["text"], items=[], note=NOTE_DELETE_NOTE, revision=note["revision"],
                    back_href=PAGE_PATH, current_tab="settings")


async def delete_note(request: Request, user, entry_id: str):
    """POST /entries/context/{id}/delete: the delete page's Delete, with the note's revision as the page drew it."""
    from app import web

    if not web.plain_id(entry_id):
        return web.not_found_page(request)
    answer = await change_note(request, user, "delete", int(entry_id), _revision(await request.form()))
    return answer if answer is not None else web.not_found_page(request)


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
