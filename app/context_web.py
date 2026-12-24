import re
from functools import partial
from uuid import uuid4

from sqlalchemy import select
from starlette.datastructures import UploadFile
from starlette.requests import Request

from app import db, fitness_store, import_store, rules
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
NOTE_KEPT = ("date",)  # a note always has one: left empty, it stays as it is
NOTE_KEPT_MIXED = ("kind", "subject", "date")  # the same with a store not switched, where a note has a kind and a subject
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
    out, always = {}, NOTE_KEPT if import_store.folded() else NOTE_KEPT_MIXED
    for name, (field, shown) in NOTE_EDIT.items():
        if name not in form:
            continue
        value = str(form.get(name))
        if name != "text":
            value = value.strip() or None
            if value is None and name in always:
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
    from app import agent_text, web

    found = await web._db(_choices_of, user.id)
    listed = await web._db(memory.own_notes, user.id)
    params = request.query_params
    saved = NOTE_SAVED.get(params.get("saved")) if not error else None
    return web.page(request, "memory_notes.html", user=user, choices=found, notes=listed, error=error,
                    saved=saved, deleted=NOTE_DELETED if params.get("deleted") == "1" and not error else None,
                    keep_warning=KEEP_WARNING, kinds=KIND_WORDS, subjects=SUBJECT_WORDS,
                    regions=tuple((r, r) for r in memory.REGIONS), ends=memory.ENDS, current_tab="settings",
                    folded=import_store.folded(), remember_rule=agent_text.REMEMBER_RULE, status_code=status_code)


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
CLIMB_REFUSED = "Spotter could not save that climb. Check the fields and try again."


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
            "grade": row.grade, "attempts": row.attempts, "completed": bool(row.completed), "notes": row.notes}


def own_climb(user_id: int, ident: int) -> dict | None:
    """One of the person's live climbs on the switched store, as the page lists it, or None."""
    model = fitness_store.climb_model()
    with db.new_session() as s:
        row = s.scalar(select(model).where(model.user_id == user_id, model.id == ident, model.deleted_at.is_(None)))
        return None if row is None else climb_fields(row)


async def change_climb(request: Request, user, form, today):
    """A listed climb's edit or delete (Stage 4), through edit_entry and delete_entry with its revision, as the page
    drew it. A Response, or for a refusal the page's error words, or, for its note alone, the climb as typed with the
    words beside the note (words, and the fields its form draws, its revision among them): nothing is written then."""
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
            on, err = rules.changed_date(form.get("date"), today)  # a blank is no date: the climb has its day
            texts = {name: rules.required_text(form.get(name), name, limit=most) for name, most in CLIMB_TEXT.items()}
            if err or any(bad for _, bad in texts.values()):
                raise ValueError
            sent = dict(date=on.isoformat(), scale=texts["scale"][0], grade=texts["grade"][0],
                        attempts=whole(form.get("attempts"), *ATTEMPTS), completed=form.get("completed") == "yes")
            current = await web._db(own_climb, user.id, ident)
            if current is None:
                return web.not_found_page(request)
            changes = {name: value for name, value in sent.items() if value != current[name]}
            if common.takes_notes("climb"):
                noted = web.changed_fields(web.posted_fields(("notes",), form), current, form)
                if common.entry_notes(noted)[1]:
                    return {**sent, **noted, "id": ident, "revision": revision, "words": web.NOTES_HELP}
                changes.update(noted)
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
        return CLIMB_REFUSED
    return web.redirect("/settings/climbing?" + ("deleted=1" if action == "delete" else "saved=1"))


async def climbing_page(request: Request):
    from app import web

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    today = web.users.today_for(user)
    error = refused = None
    switched = fitness_store.active("activity")
    form = await web.posted_form(request) if request.method == "POST" else None  # a line break read as LF
    if form is not None and switched and form.get("action") in CLIMB_ACTIONS:
        answer = await change_climb(request, user, form, today)
        if isinstance(answer, dict):
            refused, answer = answer, CLIMB_REFUSED
        if not isinstance(answer, str):
            return answer
        error = answer
    elif form is not None:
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
                error = CLIMB_REFUSED
            else:
                return web.redirect("/settings/climbing?saved=1")
        except (ValueError, OverflowError):
            error = "Check the date, grade and number of attempts, then confirm the climb."
    climbs = await web._db(recent_climbs, user.id) if switched else None
    return web.page(request, "athlete_climbing.html", user=user, today=today.isoformat(), error=error,
                    saved=request.query_params.get("saved") == "1", climbs=climbs,
                    deleted=switched and request.query_params.get("deleted") == "1",
                    unchanged=switched and request.query_params.get("unchanged") == "1",
                    climb_words=web.climb_words, today_date=today, refused=refused,
                    notes_on=common.takes_notes("climb"), notes_box=web.notes_box(), status_code=400 if error else 200)


async def weight_page(request: Request):
    from app import context_precision, web

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    error = None
    exits = await web.exits_of(request, user, "bodyweight", None)
    if request.method == "POST":
        form = await request.form()
        if web.weight_store.active():
            data = {"action": str(form.get("action") or ""), "proposal": reference(form.get("proposal"))}
            result = await web.write(user, "log_bodyweight", web.services.log_bodyweight, user.id, data, "web")
            if result.get("cancelled"):
                return exits.go(None, None, "/today")
        else:
            result = await web._db(context_precision.confirm, user.id, reference(form.get("proposal")))
        if "error" not in result:
            kept = result.get("after") or result.get("weigh_in") or {}
            exits = await web.exits_of(request, user, "bodyweight", result.get("id"))
            return exits.go(kept.get("date"), web.saved_mark("bodyweight", result), "/settings/weigh-in-confirm?saved=1")
        error = result.get("message") or "Spotter could not save that weigh-in. Reload the page and try again."
    pending = None if web.weight_store.active() else await web._db(context_precision.pending, user.id)
    return web.page(request, "athlete_weight_confirm.html", user=user, proposal=pending,
                    error=error, saved=request.query_params.get("saved") == "1", back=exits.back,
                    status_code=400 if error else 200)


async def import_page(request: Request):
    from app import import_store, web
    from app.services import context_import

    if import_store.folded():  # every store switched: the page where the browser reads the file (Stage 9)
        return await import_file_page(request)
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


def _text(form, name: str) -> str | None:
    value = form.get(name)
    return value if isinstance(value, str) else None


async def import_file_page(request: Request):
    """/settings/import on the folded surface: the file is read in the browser (app/static/import.js), only the
    mapped rows are posted, staged and previewed, and one yes publishes them (app/services/import_file.py). Every post
    that changes a batch answers with a redirect to the batch's own address, so a reload shows its status and never
    sends it again. Stage 9, package P5: the empty page lists the person's imports; a published batch's address says
    what it wrote and offers its undo, two steps (?undo=1 draws what an undo would do and its yes, bound by the
    service's code), and an undone one says what the undo did (app/services/import_history.py). P6: a large send is
    stored and checked by the runner, its page saying so; a preview whose token ended is offered again (again); an
    accepted import being written in parts draws its progress, each day left for the person with Keep yours (keep),
    and Stop and undo through the undo above."""
    from app import web
    from app.services import import_file, import_history

    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    error, batch_id = None, request.query_params.get("batch")
    review = request.query_params.get("review") == "1"
    if request.method == "POST":
        form = await request.form()
        action, batch = _text(form, "action"), _text(form, "batch")
        result, back = None, _text(form, "back") == "review"
        review = review or back
        if action == "undo":
            # A second click of the page's own undo form (it carries the form's key): done once, said so. A send with
            # no form key is no click of that form, and is refused as before (nothing to undo).
            if common.is_key(web._FORM_KEY.get()) and await web._db(import_file.undone_already, user.id, batch):
                return web.redirect(f"/settings/import?batch={common_id(batch)}&done=undo")
            done = await web.write(user, IMPORT_FUNCTION, import_history.undo, user.id, batch, _text(form, "code"))
            if "too_many_writes" in web.codes(done):
                return web.too_many(request, done)
            if "error" not in done:
                return web.redirect(f"/settings/import?batch={done['batch']['id']}")
            if done["error"] == "not_found":
                return _no_import(web, request)
            error, batch_id = done.get("message") or "Spotter could not undo that import. Reload the page.", batch
        elif action in ("stage", "paste"):
            # Up to 8 MiB of rows (P6) read in a worker thread, as the database calls are: never on the event loop
            if action == "stage":
                data, error = await web._db(import_file.posted, _text(form, "rows"))
            else:
                data, error = await web._db(import_file.pasted, _text(form, "pasted"),
                                            {f: _text(form, f) for f in import_file.UNIT_FIELDS})
            if data is not None:
                # No form key: the same rows sent again answer their one batch (import_file._stage), and another file
                # picked on the same page is a new send, never a key used twice
                held = web._FORM_KEY.set(None)
                try:
                    result = await web.write(user, IMPORT_FUNCTION, import_file.stage, user.id, data)
                finally:
                    web._FORM_KEY.reset(held)
        elif action == "choose":
            sent = (user.id, batch, _text(form, "version"), _text(form, "scope"), _text(form, "on"),
                    _text(form, "kind"), _text(form, "choice"), _text(form, "part"))
            if common.is_key(web._FORM_KEY.get()) and await web._db(partial(import_file.chosen_already, *sent)):
                # a second click of the page's own form: done once, said so
                return web.redirect(f"/settings/import?batch={common_id(batch)}" + ("&review=1" if back else "")
                                    + "&done=choose")
            result = await web.write(user, IMPORT_FUNCTION, import_file.choose, *sent)
        elif action == "confirm":
            result = await web.write(user, IMPORT_FUNCTION, import_file.confirm, user.id, batch,
                                     _text(form, "version"))
        elif action == "own":  # a preview waiting for room for the person's own exercises: their choice for each
            result = await web.write(user, IMPORT_FUNCTION, import_file.resolve, user.id, batch,
                                     _text(form, "version"), _picks(form))
        elif action == "cancel":
            result = await web.write(user, IMPORT_FUNCTION, import_file.cancel, user.id, batch)
        elif action == "again":  # P6: a preview whose token ended while its rows live, previewed afresh
            result = await web.write(user, IMPORT_FUNCTION, import_file.again, user.id, batch)
        elif action == "keep":  # P6: a day an import being written left for the person, kept as theirs
            result = await web.write(user, IMPORT_FUNCTION, import_file.keep_yours, user.id, batch,
                                     _text(form, "part"))
        elif action != "undo":
            error = "Spotter could not tell what that button was for. Reload the page."
        if result is not None and "too_many_writes" in web.codes(result):
            return web.too_many(request, result)
        if result is not None and "error" not in result:
            # A yes refused because Spotter changed: the batch is bound afresh, and its address says why (CHANGED)
            return web.redirect(f"/settings/import?batch={result['batch']}" + ("&review=1" if back else "")
                                + ("&changed=1" if result.get("changed") else ""))
        if result is not None:
            if result.get("error") == "not_found" and "batch" not in result and action in ("again", "keep"):
                return _no_import(web, request)
            error = result.get("message") or "Spotter could not do that. Reload the page."
            # A refusal of a choice, a yes or a cancel keeps the person on their batch: its preview drawn again
            batch_id = result.get("batch", batch if action in ("choose", "confirm", "cancel", "own", "again", "keep")
                                  else None)
    view = record = undo = None
    refused = error is not None
    if batch_id is not None:
        view = await web._db(import_file.view, user.id, batch_id, review)
        if view is None and error is None:
            return _no_import(web, request)
        if error is None and view["status"] in ("staged", "checking") and request.query_params.get("changed") == "1":
            error = IMPORT_CHANGED
        if error is None and view is not None and request.query_params.get("done") in IMPORT_DONE:
            error = IMPORT_DONE[request.query_params["done"]]
        if view is not None and view["status"] in import_history.LISTED:
            record = await web._db(import_history.record, user.id, batch_id)
            if view["status"] == "published" and request.query_params.get("undo") == "1":
                undo = await web._db(import_history.undo_view, user.id, batch_id)
    data = history = None
    if view is None:
        data = await web._db(import_file.page_data, user.id)
        history = await web._db(import_history.listing, user.id)
    elif view["status"] == "staged" and view.get("waiting"):  # the preview waits for room: its own page (resolve)
        return web.page(request, "import_cap.html", user=user, view=view, waiting=view["waiting"], error=error,
                        current_tab="settings", status_code=400 if refused else 200)
    # P6: a file being checked, or an import being written or undone, redraws itself every 3 seconds
    moving = view is not None and (view["status"] == "checking" or bool((view.get("progress") or {}).get("refresh")))
    return web.page(request, "import_file.html", user=user, view=view, data=data, error=error,
                    review=review, record=record, undo=undo, history=history, refresh=moving and undo is None,
                    current_tab="settings", status_code=400 if refused else 200)


# Said on the page a refused yes lands on: something it rested on changed in Spotter, so nothing was written
IMPORT_CHANGED = ("Nothing was imported: your entries in Spotter changed since that preview was drawn. This is the "
                  "preview as it stands now. Check it, then say yes again.")
# Said on the page a second click of the same form lands on: the first did it, and nothing was done twice
IMPORT_DONE = {"choose": "That choice was already made. Nothing was done a second time. This is the preview with it.",
               "undo": "This import was already undone. Nothing was done a second time."}
# The call-log name the import page's changes are written under: import_entries, the function that imports from the
# chat. So each staging, choice, yes, cancel and undo counts toward the one write limit, as every other web write does.
IMPORT_FUNCTION = "import_entries"


def _picks(form) -> dict:
    """A waiting preview's choices as posted (import_cap.html): {place: [pick, the exercise named for use]}, one
    pick_<place> and use_<place> a name, at most import_file.OWN_SENT of them. Anything else is left out."""
    from app.services import import_file
    picks = {}
    for field in form.keys():
        if not field.startswith("pick_") or not field[5:].isdigit() or len(picks) >= import_file.OWN_SENT:
            continue
        at, pick = int(field[5:]), _text(form, field)
        if pick in import_file.PICKS:
            picks[str(at)] = [pick, _text(form, f"use_{at}")]  # text keys: web.write fingerprints its arguments
    return picks


def common_id(value) -> str:
    """A batch id as sent, for an address: its digits, or nothing."""
    from app.services import common
    found = common.entry_id(value)
    return str(found) if found is not None else ""


def _no_import(web, request):
    """The one answer for an import that is not the person's: another's, a missing one and a malformed id alike."""
    return web.message(request, "Not found", "That import is not there.", "Start again from the file.",
                       status_code=404)


# ---------------------------------------------------------------- Your exercises (Stage 9, package PX-B)
# /settings/exercises on the folded surface: the person's own exercises, made, renamed, linked, hidden and shown
# again, and their own names for exercises, each taken off (app/services/exercises_own.py, by web). Anywhere else, 404.
# A change answers with a redirect to the page and its line (OWN_SAID), so a reload never sends it again; a refusal
# draws the page again with the service's words, said to the person.
OWN_PAGE = "/settings/exercises"
OWN_SAID = {"made": "Made. It is one of your own exercises now.", "renamed": "Renamed. Your routines follow it.",
            "linked": "The link is saved.", "unlinked": "It is linked to nothing on Spotter's list now.",
            "hidden": "Hidden. Its entries and bests stay as they are.",
            "deleted": "Deleted: nothing was logged with it.", "shown": "Shown again.",
            "unnamed": "That name is taken off."}
OWN_RECORDS = ("reps", "time", "distance and time")
ID_MAX = 2**31 - 1


def _own_words(message: str) -> str:
    """A service's refusal said to the person on their own page."""
    return message.replace("The person has", "You have").replace("the person's", "your")


OWN_FIELDS = ("action", "kind", "records", "name", "linked_to", "words", "exercise")
# The call-log name a change on the page is written under: log, the function that makes a person's own exercise from
# the chat (details.own). So the page's changes count toward the one write limit, as every other web write does.
OWN_FUNCTION = "log"


def _own_change(user_id: int, form: dict) -> dict:
    """One change on the page, by web: {said: a key of OWN_SAID} or a refusal. form: OWN_FIELDS as posted, each text
    or None."""
    from app.services import exercises_own

    action = form.get("action")
    if action == "make":
        kind = form.get("kind") if form.get("kind") in exercises_own.KINDS else "lift"
        records = form.get("records") if kind == "lift" and form.get("records") in OWN_RECORDS else None
        out = exercises_own.create(user_id, form.get("name") or "", records, form.get("linked_to") or None, "web",
                                   kind=kind)
        return out if "error" in out else {"said": "shown" if out.get("brought_back") else "made"}
    if action == "unname":
        out = exercises_own.alias(user_id, form.get("words") or "", None, "web")
        return out if "error" in out else {"said": "unnamed"}
    try:
        exercise = whole(form.get("exercise"), 1, ID_MAX)
    except ValueError:
        return {"error": "invalid_field", "message": "Choose one of your exercises first."}
    if action == "rename":
        out = exercises_own.rename(user_id, exercise, form.get("name") or "", "web")
        return out if "error" in out else {"said": "renamed"}
    if action == "link":
        out = exercises_own.link(user_id, exercise, form.get("linked_to") or None, "web")
        return out if "error" in out else {"said": "linked" if form.get("linked_to") else "unlinked"}
    if action == "hide":
        out = exercises_own.hide(user_id, exercise, "web")
        return out if "error" in out else {"said": "deleted" if out["exercise"].get("deleted") else "hidden"}
    if action == "show":
        held = next((e for e in exercises_own.listing(user_id)["exercises"] if e["id"] == exercise and e["hidden"]),
                    None)
        if held is None:
            return {"error": "not_found", "message": "That is not one of your hidden exercises."}
        out = exercises_own.create(user_id, held["name"], held["records"], None, "web", kind=held["kind"])
        return out if "error" in out else {"said": "shown"}
    return {"error": "invalid_field", "message": "Spotter could not tell what that button was for. Reload the page."}


async def own_exercises_page(request: Request):
    from app import import_store, web
    from app.services import exercises_own

    if not import_store.folded():  # no route before Stage 9: not found to everyone, signed in or out
        return web.not_found_page(request)
    user = await web.current_user(request)
    if user is None:
        return web.redirect(web.links.page("sign_in"))
    error = None
    if request.method == "POST":
        form = await request.form()
        out = await web.write(user, OWN_FUNCTION, _own_change, user.id, {f: _text(form, f) for f in OWN_FIELDS})
        if "too_many_writes" in web.codes(out):
            return web.too_many(request, out)
        if "error" not in out:
            return web.redirect(f"{OWN_PAGE}?saved={out['said']}")
        error = _own_words(out.get("message") or "Spotter could not do that. Reload the page.")
    listing = await web._db(exercises_own.listing, user.id)
    from app.services import import_file
    waiting = await web._db(import_file.waiting_imports, user.id)  # an import waiting for room: back to it from here
    pages = await web.lift_names(user.id)
    for item in listing["exercises"]:  # a lift shown on Spotter has its page, at its slug
        slug = web.links.slug(item["name"])
        item["page"] = f"/progress/{slug}" if item["kind"] == "lift" and not item["hidden"] \
            and pages.get(slug) == item["name"] else None
    return web.page(request, "own_exercises.html", user=user, listing=listing, error=error, waiting=waiting,
                    saved=OWN_SAID.get(request.query_params.get("saved", "")),
                    own_choices=[(e["id"], e["name"] + (" (hidden)" if e["hidden"] else "")) for e in listing["exercises"]],
                    current_tab="settings", status_code=400 if error else 200)
