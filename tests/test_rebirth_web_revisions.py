"""The web sends an entry's revision with every Undo, restore and Confirm on the switched stores (2026-12-19).

The strip after a save or a delete carries the entry's revision, as the write left it. Its Undo acts only on the entry
as that strip saw it: an entry changed since by another client is left alone, a strip with no revision writes nothing,
and another person's id is not found.
"""
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from app import services
from tests.test_rebirth_activity_surfaces import CHANGED, REVISION, page_of, site  # noqa: F401 - fixtures
from tests.test_rebirth_food import DAY, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

UNDO = re.compile(r'<div class="ok undo">.*?</form>', re.S)


def _made(uid, kind):
    """(id, a change the edit page takes as form fields, the same change through the service)."""
    if kind == "lift_session":
        made = services.log_lifts(uid, {"date": DAY, "sets": [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}]},
                                  "claude")
        return made["id"], dict(date=DAY, notes="heavy"), {"notes": "from chat"}
    if kind == "cardio_entry":
        made = services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, "date": DAY}, "claude")
        return made["id"], dict(date=DAY, exercise="Outdoor Run", minutes="30", notes="easy"), {"notes": "from chat"}
    if kind == "food_entry":
        made = services.log_food(uid, {"date": DAY, "entries": [{"description": "Idli", "kcal": 80,
                                                                 "meal": "breakfast"}]}, "claude")
        return made["ids"][0], dict(date=DAY, meal="lunch"), {"meal": "dinner"}
    if kind == "measurement":
        made = services.log_measurement(uid, {"kind": "waist", "value": 84, "date": DAY}, "claude")
        return made["id"], dict(date=DAY, value="85"), {"value": 86}
    made = services.log_bodyweight(uid, {"kg": 80, "date": DAY}, "claude")
    return made["id"], dict(date=DAY, kg="80.5"), {"kg": 81}


def _mark(response, name):
    assert response.status_code == 303, (response.status_code, response.text[-300:])
    return parse_qs(urlsplit(response.headers["location"]).query)[name][0]


def _edit(client, kind, item, fields):
    form = page_of(client, f"/entries/{kind}/{item}/edit")
    hidden = dict(re.findall(r'<input type="hidden" name="(updated_at|revision)" value="([^"]*)">', form))
    kept = dict(re.findall(r'name="(exercise|minutes|description|kcal)"[^>]*value="([^"]*)"', form))
    return post(client, f"/entries/{kind}/{item}/edit", **{**kept, **hidden, **fields})


def _revision(uid, kind, item):
    return services.get_entry(uid, kind, item)["entry"]["revision"]


KINDS = ["lift_session", "cardio_entry", "food_entry", "measurement", "bodyweight"]


@pytest.mark.parametrize("kind", KINDS)
def test_an_edits_undo_carries_the_revision_and_spares_a_later_change(site, kind):
    client, _, uid, _ = site
    item, fields, later = _made(uid, kind)
    mark = _mark(_edit(client, kind, item, fields), "saved")
    now = _revision(uid, kind, item)
    assert mark == f"{kind}:{item}:{now}"
    strip = UNDO.search(page_of(client, f"/day/{DAY}?saved={mark}")).group(0)
    assert REVISION.search(strip).group(1) == str(now) and 'name="undo_edit"' in strip
    assert "error" not in services.edit_entry(uid, kind, item, later, "claude")  # another client, since the strip
    newer = services.get_entry(uid, kind, item)["entry"]
    stale = post(client, f"/entries/{kind}/{item}/restore", undo_edit="1", revision=str(now))
    assert stale.status_code == 409 and CHANGED in stale.text
    bare = post(client, f"/entries/{kind}/{item}/restore", undo_edit="1")
    assert bare.status_code == 409 and CHANGED in bare.text
    assert services.get_entry(uid, kind, item)["entry"] == newer  # the later change stands
    fresh = post(client, f"/entries/{kind}/{item}/restore", undo_edit="1", revision=str(newer["revision"]))
    assert fresh.status_code == 303  # the strip that saw it as it is may undo it


@pytest.mark.parametrize("kind", KINDS)
def test_a_deletes_undo_carries_the_revision(site, kind, make_user):
    client, _, uid, _ = site
    item, _, _ = _made(uid, kind)
    mark = _mark(post(client, f"/entries/{kind}/{item}/delete", revision=str(_revision(uid, kind, item))), "deleted")
    kind_sent, item_sent, revision = mark.split(":")
    assert (kind_sent, item_sent) == (kind, str(item))
    strip = UNDO.search(page_of(client, f"/day/{DAY}?deleted={mark}")).group(0)
    assert REVISION.search(strip).group(1) == revision
    bare = post(client, f"/entries/{kind}/{item}/restore")
    assert bare.status_code == 409 and CHANGED in bare.text
    wrong = post(client, f"/entries/{kind}/{item}/restore", revision=str(int(revision) + 5))
    assert wrong.status_code == 409 and CHANGED in wrong.text
    assert "error" in services.get_entry(uid, kind, item)  # still deleted
    assert post(client, f"/entries/{kind}/{item}/restore", revision=revision).status_code == 303
    assert "error" not in services.get_entry(uid, kind, item)


@pytest.mark.parametrize("kind", KINDS)
def test_another_persons_entry_is_not_found_with_or_without_a_revision(site, kind, make_user):
    client, _, _, _ = site
    other = make_user(time_zone="UTC").id
    item, _, _ = _made(other, kind)
    for extra in ({}, {"revision": "1"}, {"undo_edit": "1"}, {"undo_edit": "1", "revision": "1"}):
        assert post(client, f"/entries/{kind}/{item}/restore", **extra).status_code == 404, extra


def test_a_saved_foods_undo_carries_the_revision(site):
    client, _, uid, _ = site
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120},
                              "claude")["food"]
    mark = _mark(post(client, f"/foods/{food['id']}/delete", revision="1"), "deleted")
    revision = mark.split(":")[2]
    strip = UNDO.search(page_of(client, f"/foods?deleted={mark}")).group(0)
    assert REVISION.search(strip).group(1) == revision
    bare = post(client, f"/foods/{food['id']}/restore")
    assert bare.status_code == 409 and CHANGED in bare.text
    wrong = post(client, f"/foods/{food['id']}/restore", revision="9")
    assert wrong.status_code == 409 and CHANGED in wrong.text
    assert services.find_food(uid, "roti")["saved"] == []
    assert post(client, f"/foods/{food['id']}/restore", revision=revision).status_code == 303
    assert [f["name"] for f in services.find_food(uid, "roti")["saved"]] == ["Roti"]


def test_confirm_sends_the_food_entrys_revision(site):
    client, _, uid, _ = site
    made = services.log_food(uid, {"date": DAY, "entries": [{"description": "Dosa", "kcal": 160, "estimated": True, "portion": "one",
                                                             "meal": "breakfast"}]}, "claude")
    assert "error" not in made, made
    item = made["ids"][0]
    day = page_of(client, f"/day/{DAY}")
    form = re.search(rf'<form method="post" action="/entries/food_entry/{item}/confirm".*?</form>', day, re.S).group(0)
    assert REVISION.search(form).group(1) == "1"
    assert "error" not in services.edit_entry(uid, "food_entry", item, {"meal": "lunch"}, "claude")
    stale = post(client, f"/entries/food_entry/{item}/confirm", revision="1")
    assert stale.status_code == 409 and CHANGED in stale.text
    bare = post(client, f"/entries/food_entry/{item}/confirm")
    assert bare.status_code == 409 and CHANGED in bare.text
    assert services.get_entry(uid, "food_entry", item)["entry"]["source"] == "claude_estimate"
    assert post(client, f"/entries/food_entry/{item}/confirm", revision="2").status_code == 303
    assert services.get_entry(uid, "food_entry", item)["entry"]["source"] == "you_said"
