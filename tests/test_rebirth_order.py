"""Every selector must use the same occurrence order through a page boundary."""
from datetime import date
from app import services
from app.services import context_timeline, export
from tests.test_rebirth_weight import DAY, person, switched, weigh


def test_occurrence_order_across_page_boundaries(person):
    untimed = weigh(person, 80)
    late = weigh(person, 81, occurred_at=DAY + "T19:20:00+05:30")
    early = weigh(person, 80.3, occurred_at=DAY + "T07:00:00+05:30")
    tied = weigh(person, 81.2, occurred_at=DAY + "T19:20:00+05:30")
    ordered = [r["id"] for r in (untimed, tied, late, early)]
    day = date.fromisoformat(DAY)
    assert [r["id"] for r in services.get_log(person)["days"][0]["readings"]] == ordered[::-1]
    assert services.get_data(person, {"area": "weigh_ins", "fields": ["id"]})["rows"] == [[i] for i in ordered]
    cursor = None
    for i, entry_id in enumerate(ordered):
        page = context_timeline.read_timeline(person, start=day, end=day, limit=1, before=cursor)
        assert len(page["entries"]) == 1 and page["entries"][0]["id"] == entry_id
        assert page["has_more"] == (i < 3)
        cursor = page["next_before"]
    assert cursor is None


def test_unconfirmed_payload_and_replay_keys_are_private(person):
    from app.services import weight
    weigh(person, 80)
    held = weight.atomic(person, "log", "private-key", {"kg": 98}, lambda: weigh(person, 98))
    for legacy in (False, True):
        archive = export.export_data(person, legacy=legacy)["files"]
        assert "weight_proposal.csv" not in archive and "fitness_receipt.csv" not in archive
        assert held["proposal"] not in str(archive) and "private-key" not in str(archive)
        assert ("weight_metadata.csv" in archive) != legacy and ("weight_revisions.csv" in archive) != legacy

