"""Weight cutover protects issued IDs, stale authority and the original occurrence."""
from datetime import timedelta
from sqlalchemy import select, text

from app import db, services, weight_store as store
from app.services import account, consent, weight, export
import pytest

from tests.live import brought_in
from tests.test_rebirth_weight import switched, person, DAY, weigh

pytestmark = pytest.mark.usefixtures("older_entries")  # 2026-12-28, undo that: what is deleted here is no fresh log


def test_time_and_unit_survive_edit_undo_export_and_zone_changes(person):
    raw = DAY + "T13:15:00+05:30"
    result = services.log_bodyweight(person, {"date": DAY, "lb": "180.55", "mode": "reading",
                                              "occurred_at": raw}, "web")
    before = result["weigh_in"]
    assert before["original_time"] == raw and before["original_value"] == "180.55"
    services.update_settings(person, {"time_zone": "America/New_York"}, "web")
    edited = services.edit_entry(person, "bodyweight", before["id"], {"kg": 82, "revision": 1}, "web")
    assert edited["after"]["original_time"] == raw
    restored = services.restore_entry(person, "bodyweight", before["id"], "web", undo_edit=True, revision=2)
    assert restored["entry"]["original_time"] == raw
    assert raw in export.export_data(person)["files"]["weight_metadata.csv"]


def test_import_preserves_explicit_time_on_travel_day(person):
    stamp = "2016-12-16T23:42:00-08:00"
    rows = [{"kind": "bodyweight", "weight": 77, "date": stamp}]
    result = brought_in(person, {"rows": rows, "weight_unit": "kg"})
    assert result["row_outcomes"]["written"] == 1
    day = services.get_log(person, "2016-12-16")["days"][0]
    assert day["weigh_in"]["original_time"] == stamp
    assert day["weigh_in"]["occurred_at"].startswith("2016-12-17T07:42:00")
    entry = day["weigh_in"]["id"]
    changed = services.edit_entry(person, "bodyweight", entry, {"kg": 78, "revision": 1}, "web")
    assert changed["after"]["date"] == "2016-12-16"
    assert services.restore_entry(person, "bodyweight", entry, "web", undo_edit=True, revision=2)["entry"]["kg"] == 77


def test_delete_preview_cannot_outlive_a_permission_change(person):
    entry = weigh(person, 80)["id"]
    account.set_delete_in_chat(person, True)
    preview = services.delete_entry(person, "bodyweight", entry, "claude")
    consent.take_back(person, "assistant")
    consent.agree(person, consent.BOXES)
    again = services.delete_entry(person, "bodyweight", entry, "claude", confirm=preview["confirm"])
    assert again["dry_run"] and not again["deleted"] and again["confirm"] != preview["confirm"]


def test_cancel_scrubs_held_reply(person):
    weigh(person, 80)
    def attempt():
        return weight.atomic(person, "log", "propose-80", {"kg": 93}, lambda: weigh(person, 93))
    held = attempt()
    assert weight.resolve(person, held["proposal"], "cancel", "claude")["cancelled"]
    assert attempt()["error"] == "proposal_expired"
    with db.new_session() as s:
        assert not s.execute(select(store.pending)).first()
        assert all(not r.answer or "93" not in r.answer for r in s.execute(select(store.receipts)))
