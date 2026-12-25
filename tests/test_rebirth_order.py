"""Every selector must use the same occurrence order through a page boundary."""
from app import services
from app.services import export
from tests.test_rebirth_weight import DAY, person, switched, weigh


def test_occurrence_order_across_page_boundaries(person):
    untimed = weigh(person, 80)
    late = weigh(person, 81, occurred_at=DAY + "T19:20:00+05:30")
    early = weigh(person, 80.3, occurred_at=DAY + "T07:00:00+05:30")
    tied = weigh(person, 81.2, occurred_at=DAY + "T19:20:00+05:30")
    ordered = [r["id"] for r in (untimed, tied, late, early)]
    assert [r["id"] for r in services.get_log(person)["days"][0]["readings"]] == ordered[::-1]
    assert services.get_data(person, {"area": "weigh_ins", "fields": ["id"]})["rows"] == [[i] for i in ordered]
    seen, sent = [], {"area": "weigh_ins", "fields": ["id"], "limit": 1}
    while sent:
        page = services.get_data(person, sent)
        seen += page["rows"]
        sent = {**sent, "cursor": page["more"]} if page.get("more") else None
    assert seen == [[i] for i in ordered]


def test_unconfirmed_payload_and_replay_keys_are_private(person):
    from app.services import weight
    weigh(person, 80)
    held = weight.atomic(person, "log", "private-key", {"kg": 98}, lambda: weigh(person, 98))
    archive = export.export_data(person)["files"]
    assert "weight_proposal.csv" not in archive and "fitness_receipt.csv" not in archive
    assert held["proposal"] not in str(archive) and "private-key" not in str(archive)
    assert "weight_metadata.csv" in archive and "weight_revisions.csv" in archive
