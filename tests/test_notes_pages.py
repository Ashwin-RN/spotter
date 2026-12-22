"""Notes on every entry, T12: the pages. Every entry a day shows its note, each entry's edit form changes or clears it,
and the Private notes page takes a note with no kind and no subject and gives the rule to save in an assistant. All of
it with every store switched; a surface with a store not switched draws and takes what it did. Synthetic data only;
no network; in-process clients only."""

import functools
import re

import pytest

from app import agent_text, db, fitness_store, measure_store, rules, services, web, weight_store
from app.services import memory
from tests.test_css import CSS_PATH, Sheet
from tests.test_notes_entries import _mixed_person, climb, eat, edit, log_run, log_waist, log_water, log_weight
from tests.test_pages_text import Node, claude_hits, parse
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, choose, notes, ok, save, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory_surfaces import note_row
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

NOTE, OTHER = "slept badly\nleft knee stiff", "felt strong"
TODAY = DAY.isoformat()
LABEL = "Your assistant sees this note with the entry."
HELP = "Keep the notes to 2,000 characters or fewer."
SESSION_HELP = "Those notes were not saved: keep them to 2,000 characters or fewer."
TOO_LONG = "x" * (rules.TEXT_MAX + 1)
SCRIPT = "<script>alert('note')</script> & <b>bold</b>"
CLIMBING, PRIVATE = "/settings/climbing", "/settings/context"
MODELS = {"bodyweight": weight_store.Weight, "measurement": measure_store.Event, "food_entry": fitness_store.FoodLog,
          "climb": fitness_store.ActivityClimb, "lift_session": fitness_store.ActivitySession,
          "cardio_entry": fitness_store.ActivityCardio}
KINDS = tuple(MODELS)
NEW_KINDS = ("bodyweight", "measurement", "food_entry")  # the edit pages that gain the field
WHERE = "Save this in your AI app's own instructions."
ENTRY_NOTES = ("Notes on an entry are part of the entry. Your assistant sees them with it, whatever you choose here.")
RULE_FACTS = (agent_text.REMEMBER_RULE, WHERE, ENTRY_NOTES)


# ---------------------------------------------------------------- helpers

def made(uid, kind, note="") -> int:
    """A new entry of the kind on DAY with this note, by its id."""
    more = {"notes": note} if note else {}
    if kind == "bodyweight":
        return ok(log_weight(uid, **more))["id"]
    if kind == "measurement":
        return ok(log_waist(uid, **more))["id"]
    if kind == "food_entry":
        return ok(eat(uid, {"description": "Rice", "kcal": 500, "meal": "lunch", **more}))["ids"][0]
    if kind == "cardio_entry":
        return ok(log_run(uid, **more))["id"]
    if kind == "lift_session":
        return ok(services.log_lifts(uid, {"sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 8}], **more},
                                     "claude"))["id"]
    entry_id = climb(uid)
    if note:
        ok(edit(uid, kind, entry_id, notes=note))
    return entry_id


def kept(kind, entry_id):
    with db.new_session() as s:
        return s.get(MODELS[kind], entry_id)


def address(kind, entry_id) -> str:
    return CLIMBING if kind == "climb" else f"/entries/{kind}/{entry_id}/edit"


def form_of(page: str, kind, entry_id) -> Node:
    """The entry's own edit form on its page."""
    dom = parse(page)
    if kind != "climb":
        [form] = [f for f in dom.find_all("form") if f.attrs.get("action") == address(kind, entry_id)]
        return form
    [form] = [f for f in dom.find_all("form", "climb")
              if any(i.attrs.get("name") == "id" and i.attrs.get("value") == str(entry_id) for i in f.find_all("input"))]
    return form


def raw(node: Node) -> str:
    return "".join(c for c in node.children if isinstance(c, str))


def note_boxes(node: Node) -> list[Node]:
    return [t for t in node.find_all("textarea") if t.attrs["name"] == "notes"]


def as_sent(form: Node) -> dict:
    """What a browser sends for the form as drawn: a textarea's line breaks as CRLF, a box only when ticked, a select's
    chosen option or its first. No button."""
    out = {}
    for field in form.iter():
        name = field.attrs.get("name")
        if not name or field.tag == "button" or name == "csrf_token":
            continue
        if field.tag == "textarea":
            out[name] = raw(field).replace("\n", "\r\n")
        elif field.tag == "select":
            options = field.find_all("option")
            out[name] = next((o for o in options if "selected" in o.attrs), options[0]).attrs["value"]
        elif field.attrs.get("type") != "checkbox" or "checked" in field.attrs:
            out[name] = field.attrs.get("value", "")
    return out


def send(client, kind, entry_id, page=None, leave=(), **fields):
    """The entry's form as drawn, posted with these fields in their place and those of leave taken out."""
    drawn = as_sent(form_of(page or page_of(client, address(kind, entry_id)), kind, entry_id))
    more = {"action": "edit"} if kind == "climb" else {}
    return post(client, address(kind, entry_id),
                **{k: v for k, v in {**drawn, **more, **fields}.items() if k not in leave})


def described(form: Node, box: Node) -> list[str]:
    """The words the field is described by: its error, then its label's line."""
    ids = (box.attrs.get("aria-describedby") or "").split()
    return [n.text() for i in ids for n in form.iter() if n.attrs.get("id") == i]


# ---------------------------------------------------------------- the edit forms

@pytest.mark.parametrize("kind", KINDS)
def test_each_edit_form_draws_the_note_with_its_label(site, kind):
    client, _, uid, _ = site
    entry_id = made(uid, kind, NOTE)
    form = form_of(page_of(client, address(kind, entry_id)), kind, entry_id)
    [box] = note_boxes(form)
    assert raw(box) == NOTE and box.attrs["maxlength"] == str(rules.TEXT_MAX)
    assert described(form, box) == [LABEL]
    [label] = [n for n in form.find_all("label") if n.attrs.get("for") == box.attrs["id"]]
    assert label.text() == "Notes"


@pytest.mark.parametrize("kind", KINDS)
def test_a_note_is_added_changed_left_and_cleared_from_the_page(site, kind):
    client, _, uid, _ = site
    entry_id = made(uid, kind)
    assert raw(note_boxes(form_of(page_of(client, address(kind, entry_id)), kind, entry_id))[0]) == ""
    # A browser sends CRLF: stored as LF
    assert send(client, kind, entry_id, notes="slept badly\r\nleft knee stiff").status_code == 303
    assert kept(kind, entry_id).notes == NOTE
    revision = kept(kind, entry_id).revision
    # The form as drawn changes nothing, line break and all
    same = send(client, kind, entry_id)
    assert same.status_code == 303 and "unchanged" in same.headers["location"]
    assert kept(kind, entry_id).revision == revision
    # An empty field clears it, and one of spaces too
    for nothing in ("", " \r\n "):
        assert send(client, kind, entry_id, notes=nothing).status_code == 303
        assert kept(kind, entry_id).notes == ""
        assert send(client, kind, entry_id, notes=OTHER).status_code == 303
        assert kept(kind, entry_id).notes == OTHER


CHANGE = {"bodyweight": {"kg": "80.4"}, "measurement": {"value": "81"}, "food_entry": {"portion": "a bowl"},
          "climb": {"grade": "V5"}, "lift_session": {"date": "2026-12-16"}, "cardio_entry": {"minutes": "32"}}
STORED = {"bodyweight": ("kg", 80.4), "measurement": ("value", 81), "food_entry": ("portion", "a bowl"),
          "climb": ("grade", "V5"), "lift_session": ("notes", NOTE), "cardio_entry": ("minutes", 32)}


@pytest.mark.parametrize("kind", KINDS)
def test_a_post_without_the_field_leaves_the_note(site, kind):
    """A page opened before the release draws no such field: what it sends changes the rest and wipes nothing."""
    client, _, uid, _ = site
    entry_id = made(uid, kind, NOTE)
    assert send(client, kind, entry_id, leave=("notes",), **CHANGE[kind]).status_code == 303
    row = kept(kind, entry_id)
    field, value = STORED[kind]
    assert getattr(row, field) == value and row.notes == NOTE and row.revision > 1


@pytest.mark.parametrize("kind", KINDS)
def test_an_edit_of_another_field_from_the_drawn_form_keeps_the_note(site, kind):
    client, _, uid, _ = site
    entry_id = made(uid, kind, NOTE)
    assert send(client, kind, entry_id, **CHANGE[kind]).status_code == 303
    row = kept(kind, entry_id)
    assert getattr(row, STORED[kind][0]) == STORED[kind][1] and row.notes == NOTE


@pytest.mark.parametrize("kind, bad", [("bodyweight", {"kg": "7"}), ("measurement", {"value": "900"}),
                                       ("food_entry", {"kcal": "9000"}), ("cardio_entry", {"minutes": "700"}),
                                       ("lift_session", {"date": "2027-01-01"}), ("climb", {"attempts": "0"})])
def test_a_refused_post_without_the_field_draws_the_stored_note_so_the_next_save_keeps_it(site, kind, bad):
    client, _, uid, _ = site
    entry_id = made(uid, kind, NOTE)
    refused = send(client, kind, entry_id, leave=("notes",), **bad)
    assert refused.status_code == 400
    assert raw(note_boxes(form_of(refused.text, kind, entry_id))[0]) == NOTE
    good = {"kcal": "500"} if kind == "food_entry" else {}  # what was typed wrong, put right
    assert send(client, kind, entry_id, page=refused.text, **CHANGE[kind], **good).status_code == 303
    assert kept(kind, entry_id).notes == NOTE


@pytest.mark.parametrize("kind", KINDS)
def test_a_note_too_long_says_so_beside_its_own_field_and_keeps_what_was_typed(site, kind):
    client, _, uid, _ = site
    entry_id = made(uid, kind, NOTE)
    before = kept(kind, entry_id).revision
    refused = send(client, kind, entry_id, notes=TOO_LONG, **CHANGE[kind])
    assert refused.status_code == 400
    form = form_of(refused.text, kind, entry_id)
    [box] = note_boxes(form)
    assert described(form, box) == [SESSION_HELP if kind == "lift_session" else HELP, LABEL]
    assert raw(box) == TOO_LONG and box.attrs["aria-invalid"] == "true"
    assert [p.text() for p in form.find_all("p", "error")] == described(form, box)[:1]  # no other field is blamed
    [(field, typed)] = CHANGE[kind].items()
    assert as_sent(form)[field] == typed
    row = kept(kind, entry_id)
    assert row.notes == NOTE and row.revision == before
    assert send(client, kind, entry_id, notes="x" * rules.TEXT_MAX).status_code == 303
    assert len(kept(kind, entry_id).notes) == rules.TEXT_MAX


def test_a_weight_and_a_note_both_wrong_blame_the_weight_and_a_wrong_weight_never_blames_the_note(site):
    client, _, uid, _ = site
    entry_id = made(uid, "bodyweight")
    refused = send(client, "bodyweight", entry_id, kg="7", notes=OTHER)
    form = form_of(refused.text, "bodyweight", entry_id)
    assert refused.status_code == 400 and described(form, note_boxes(form)[0]) == [LABEL]
    assert raw(note_boxes(form)[0]) == OTHER and "That weight was not saved" in form.text()


def test_a_refused_climb_note_is_drawn_on_its_own_climb_alone(site):
    client, _, uid, _ = site
    first = climb(uid)
    second = climb(uid, key="climb-key-two")
    refused = send(client, "climb", first, notes=TOO_LONG)
    other = form_of(refused.text, "climb", second)
    assert raw(note_boxes(other)[0]) == "" and described(other, note_boxes(other)[0]) == [LABEL]


def test_a_refused_climb_note_never_lets_the_next_save_write_over_a_change_made_elsewhere(site):
    client, _, uid, _ = site
    entry_id = climb(uid)
    page = page_of(client, CLIMBING)
    ok(edit(uid, "climb", entry_id, grade="V7"))
    refused = send(client, "climb", entry_id, page=page, notes=TOO_LONG)
    assert refused.status_code == 400
    assert send(client, "climb", entry_id, page=refused.text, notes=OTHER).status_code == 409
    assert (kept("climb", entry_id).grade, kept("climb", entry_id).notes) == ("V7", "")


# ---------------------------------------------------------------- where the note shows

def day_notes(page: str) -> list[str]:
    """Each entry's note on a day page, its line breaks kept, without the word in front."""
    return [raw(p).strip() for p in parse(page).find_all("p", "entry-note")]


def test_the_day_shows_the_note_of_every_entry_that_has_one(site):
    client, _, uid, _ = site
    kinds = [k for k in KINDS if k != "climb"]
    ids = {kind: made(uid, kind) for kind in kinds}
    assert day_notes(page_of(client, f"/day/{TODAY}")) == []  # none is said to be missing
    for kind in kinds:
        ok(edit(uid, kind, ids[kind], notes=f"{kind}\n{NOTE}"))
    ok(log_water(uid, 500, notes="first glass"))
    ok(log_water(uid, 300))
    ok(log_water(uid, 250, notes="with salt"))
    page = page_of(client, f"/day/{TODAY}")
    assert sorted(day_notes(page)) == sorted([*(f"{kind}\n{NOTE}" for kind in kinds), "first glass", "with salt"])
    for note in parse(page).find_all("p", "entry-note"):  # each on the line of its own entry
        line = next(n for n in note.ancestors() if n.is_("", "entry-line") or n.is_("", "session"))
        kind = raw(note).split()[0]
        assert ("noted" in line.classes) == (kind in ("food_entry", "cardio_entry"))  # the lines that carry a tag
        if kind in ids:
            assert any(a.attrs.get("href") == address(kind, ids[kind]) for a in line.find_all("a")), kind


def test_a_note_keeps_its_line_breaks_on_the_screen_and_the_entrys_buttons_at_the_top():
    css = Sheet(CSS_PATH.read_text(encoding="utf-8"))
    assert css.value("p.entry-note", "white-space") == "pre-line"
    assert css.value(".entry-line.noted", "grid-template-rows") == "auto 1fr"


@pytest.mark.parametrize("kind", KINDS)
def test_script_text_in_a_note_is_drawn_as_text(site, kind):
    client, _, uid, _ = site
    entry_id = made(uid, kind, SCRIPT)
    for path in {address(kind, entry_id), CLIMBING if kind == "climb" else f"/day/{TODAY}"}:
        page = page_of(client, path)
        assert "alert(&#39;note&#39;)" in page and "alert('note')" not in page and "<b>bold" not in page
    dom = parse(page_of(client, CLIMBING if kind == "climb" else f"/day/{TODAY}"))
    assert [raw(p).strip() for p in dom.find_all("p", "entry-note")] == [SCRIPT]


def test_the_climbing_page_shows_a_climbs_note_and_the_add_form_takes_none(site):
    client, _, uid, _ = site
    first, second = climb(uid), climb(uid, key="climb-key-two")
    ok(edit(uid, "climb", first, notes=NOTE))
    dom = parse(page_of(client, CLIMBING))
    assert [raw(p).strip() for p in dom.find_all("p", "entry-note")] == [NOTE]
    [add] = [f for f in dom.find_all("form", "card") if f.attrs.get("action") == CLIMBING]
    assert note_boxes(add) == [] and LABEL not in add.text()
    r = post(client, CLIMBING, date=TODAY, scale="V", grade="V6", attempts="1", confirmed="yes", notes=OTHER,
             key="climb-key-three")
    assert r.status_code == 303
    with db.new_session() as s:
        assert [c.notes for c in s.query(fitness_store.ActivityClimb).order_by(fitness_store.ActivityClimb.id)] == \
            [NOTE, "", ""]


def test_no_form_that_logs_an_entry_takes_a_note(site):
    client, _, uid, _ = site
    for kind in KINDS:
        made(uid, kind, NOTE)
    page = page_of(client, f"/day/{TODAY}")
    assert note_boxes(parse(page)) == []
    adds = [f.attrs["action"].split("#")[0].rsplit("/", 1)[-1] for f in parse(page).find_all("form")
            if f.attrs.get("action", "").startswith(f"/day/{TODAY}/")]
    assert sorted(adds) == ["cardio", "food", "measurement", "weigh-in"]


# ---------------------------------------------------------------- a surface with a store not switched

@pytest.mark.parametrize("mixed", MIXED, indirect=True)
def test_mixed_the_edit_pages_are_as_they_were(mixed):
    client = mixed[0]
    uid = _mixed_person(mixed)
    for kind in NEW_KINDS:
        entry_id = made(uid, kind)
        path = address(kind, entry_id)
        page = page_of(client, path)
        assert note_boxes(parse(page)) == [] and LABEL not in page, kind
        same = post(client, path, **{**as_sent(form_of(page, kind, entry_id)), "notes": OTHER})
        assert same.status_code == 303 and "unchanged" in same.headers["location"], kind  # never read
        assert "notes" not in services.get_entry(uid, kind, entry_id)["entry"], kind
    for kind, rows in (("lift_session", "3"), ("cardio_entry", "2")):
        entry_id = made(uid, kind, NOTE)
        page = page_of(client, address(kind, entry_id))
        box = f'<textarea id="edit-notes" name="notes" rows="{rows}">{NOTE}</textarea>'
        assert box in page and LABEL not in page, kind
        # The one change on every surface: a post with no notes field leaves the note
        assert send(client, kind, entry_id, leave=("notes",), **CHANGE[kind]).status_code == 303
        assert services.get_entry(uid, kind, entry_id)["entry"]["notes"] == NOTE, kind
        assert send(client, kind, entry_id, notes="").status_code == 303
        assert services.get_entry(uid, kind, entry_id)["entry"]["notes"] == "", kind


@pytest.mark.parametrize("mixed", ["five, no notes", "notes, no food"], indirect=True)
def test_mixed_the_climbing_page_draws_and_takes_no_note(mixed):
    client = mixed[0]
    entry_id = climb(_mixed_person(mixed))
    page = page_of(client, CLIMBING)
    assert note_boxes(parse(page)) == [] and LABEL not in page and "entry-note" not in page
    assert send(client, "climb", entry_id, notes=OTHER, grade="V5").status_code == 303
    assert (kept("climb", entry_id).grade, kept("climb", entry_id).notes) == ("V5", "")


# ---------------------------------------------------------------- the Private notes page

def note_form(page: str, note_id=None) -> Node:
    """The form of a listed note, or with no id the form of a new one."""
    held = ("action", "add") if note_id is None else ("id", str(note_id))
    [form] = [f for f in parse(page).find_all("form")
              if any((i.attrs.get("name"), i.attrs.get("value")) == held for i in f.find_all("input"))]
    return form


def choices_of(form: Node, name: str) -> tuple[tuple[str, str], str]:
    """(the select's first choice, the value it holds)."""
    [select] = [n for n in form.find_all("select") if n.attrs["name"] == name]
    first = select.find_all("option")[0]
    return (first.attrs["value"], first.text()), as_sent(form)[name]


@pytest.mark.parametrize("keep, share", [(False, False), (True, False), (True, True)])
def test_the_rule_its_line_and_the_word_on_entry_notes_show_whatever_is_chosen(site, keep, share):
    client, _, uid, _ = site
    choose(uid, keep, share)
    page = page_of(client, PRIVATE)
    dom = parse(page)
    [block] = dom.find_all("code", "link-box")
    assert raw(block) == agent_text.REMEMBER_RULE  # word for word, nothing added inside what a click selects
    assert not [n for n in block.ancestors() if n.tag == "form"]
    assert WHERE in dom.text()
    [choices] = [f for f in dom.find_all("form") if as_sent(f).get("action") == "choices"]
    assert ENTRY_NOTES in choices.text()  # beside the two choices
    assert claude_hits(PRIVATE, page) == []


def test_a_click_on_the_rule_selects_it_whole_and_it_wraps():
    css = Sheet(CSS_PATH.read_text(encoding="utf-8"))
    assert css.value("code.link-box", "user-select") == css.value("code.link-box", "-webkit-user-select") == "all"
    assert css.value("code.link-box.wraps", "white-space") == "normal"


@pytest.mark.parametrize("mixed", ["notes, no food"], indirect=True)
def test_mixed_the_private_notes_page_is_as_it_was(mixed):
    client = mixed[0]
    uid = _mixed_person(mixed)
    for keep in (False, True):
        choose(uid, keep, False)
        text = parse(page_of(client, PRIVATE)).text()
        for words in (*RULE_FACTS, "No kind", "No subject", "instructions"):
            assert words not in text, (keep, words)
    note_id = ok(save(uid, NOTE, by="web"))["id"]
    page = page_of(client, PRIVATE)
    assert choices_of(note_form(page), "kind") == (("fact", "Fact"), "fact")
    assert choices_of(note_form(page), "subject")[0] == ("", "Choose one")
    assert choices_of(note_form(page, note_id), "kind") == (("fact", "Fact"), "constraint")
    # An empty kind or subject, sent by hand, still leaves each as it is
    r = post(client, PRIVATE, action="edit", id=str(note_id), revision="1", text=OTHER, kind="", subject="")
    assert r.status_code == 303 and "saved=edited" in r.headers["location"]
    row = note_row(uid, note_id)
    assert (row.text, row.kind, row.subject) == (OTHER, "constraint", "body")


def _heard(monkeypatch, name) -> list:
    """Every call of a memory service the page makes, each answered as saved. It keeps the service's own signature, by
    which a form's key tells one change from another."""
    calls = []

    @functools.wraps(getattr(memory, name))
    def service(*args):
        calls.append(args)
        return {"id": 1, "revision": 2}
    monkeypatch.setattr(memory, name, service)
    return calls


def test_a_new_note_starts_with_no_kind_and_no_subject_and_sends_neither(site, monkeypatch):
    client, _, uid, _ = site
    choose(uid, True, False)
    form = note_form(page_of(client, PRIVATE))
    assert choices_of(form, "kind") == (("", "No kind"), "")
    assert choices_of(form, "subject")[0] == ("", "No subject") and as_sent(form)["subject"] == ""
    calls = _heard(monkeypatch, "save")
    assert post(client, PRIVATE, **{**as_sent(form), "text": OTHER}).status_code == 303
    assert calls == [(uid, {"text": OTHER}, "web")]


def test_an_emptied_kind_or_subject_is_sent_as_null_and_one_not_posted_is_not_sent(site, monkeypatch):
    client, _, uid, _ = site
    choose(uid, True, False)
    note_id = ok(save(uid, OTHER, by="web"))["id"]
    form = note_form(page_of(client, PRIVATE), note_id)
    assert choices_of(form, "kind") == (("", "No kind"), "constraint")
    assert choices_of(form, "subject") == (("", "No subject"), "body")
    calls = _heard(monkeypatch, "edit")
    drawn = {**as_sent(form), "action": "edit"}
    assert post(client, PRIVATE, **{**drawn, "kind": "", "subject": ""}).status_code == 303
    assert post(client, PRIVATE, **{**drawn, "subject": ""}).status_code == 303
    assert post(client, PRIVATE, **{**{k: v for k, v in drawn.items() if k not in ("kind", "subject")},
                                    "text": "x"}).status_code == 303
    assert post(client, PRIVATE, **{**drawn, "date": ""}).status_code == 303  # a note always has its day
    assert [sent[2] for sent in calls] == [{"note_kind": None, "subject": None, "revision": 1},
                                           {"subject": None, "revision": 1}, {"text": "x", "revision": 1},
                                           {"revision": 1}]


def test_a_stored_note_with_neither_is_drawn_in_words_with_the_button_that_ends_it(site, monkeypatch):
    client, _, uid, _ = site
    choose(uid, True, False)
    note_id = ok(save(uid, OTHER, by="web"))["id"]
    as_it_is = memory.own_notes(uid)
    held = as_it_is["active"][0]
    monkeypatch.setattr(memory, "own_notes", lambda user_id: {
        "active": [{**held, "kind": None, "subject": None}], "history": [], "deleted": []})
    form = note_form(page_of(client, PRIVATE), note_id)
    facts = dict(zip((n.text() for n in form.find_all("dt")), (n.text() for n in form.find_all("dd"))))
    assert (facts["Kind"], facts["Subject"]) == ("No kind", "No subject")
    assert "None" not in (facts["Kind"], facts["Subject"])
    assert choices_of(form, "kind")[1] == "" == choices_of(form, "subject")[1]
    assert [b.attrs["value"] for b in form.find_all("button")] == ["edit", "resolved", "delete"]


def test_a_note_with_no_kind_and_no_subject_is_saved_shown_cleared_and_ended_from_the_page(site):
    """The page and the note store together."""
    client, _, uid, _ = site
    choose(uid, True, False)
    form = note_form(page_of(client, PRIVATE))
    r = post(client, PRIVATE, **{**as_sent(form), "text": OTHER})
    assert r.status_code == 303 and "saved=note" in r.headers["location"]
    kinded = ok(save(uid, NOTE, by="web"))["id"]
    form = note_form(page_of(client, PRIVATE), kinded)
    r = post(client, PRIVATE, **{**as_sent(form), "action": "edit", "text": NOTE, "kind": "", "subject": ""})
    assert r.status_code == 303 and "saved=edited" in r.headers["location"]
    row = note_row(uid, kinded)
    assert (row.kind, row.subject, row.text) == (None, None, NOTE)
    page = page_of(client, PRIVATE)
    assert page.count("<dd>No kind</dd>") == page.count("<dd>No subject</dd>") == 2 and notes(uid) == 2
    form = note_form(page, kinded)
    assert "resolved" in [b.attrs["value"] for b in form.find_all("button")]
    r = post(client, PRIVATE, action="resolved", id=str(kinded), revision=str(row.revision))
    assert r.status_code == 303 and note_row(uid, kinded).state == "resolved"


def test_the_fields_a_form_reads_are_the_fields_it_draws(site):
    client, _, uid, _ = site
    for kind in web.EDIT_FIELDS:
        entry_id = made(uid, kind)
        form = form_of(page_of(client, address(kind, entry_id)), kind, entry_id)
        drawn = set(as_sent(form)) - {"updated_at", "revision", "key"}
        assert drawn == set(web.edit_fields(kind)), kind
    assert web.edit_fields("saved_food") == web.FOOD_FIELDS
