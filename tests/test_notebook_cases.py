"""The test chats of the notebook, the one read and the first chat (contracts notebook.md, one-read.md, first-chat.md): the file
loads, shares no id with the others, and the notes each starts with go in as they are written. A run is asked for by hand:

    python -m evals.run --switched --cases evals/notebook_cases.json"""
import json

import pytest

from app.services import memory
from evals import figures, judge, run, switched

CASES_FILE = figures.CASES_FILE.parent / "notebook_cases.json"
CASES = switched.load_cases(CASES_FILE)


def test_the_file_shares_no_id_with_the_others():
    ids = [c["id"] for c in CASES]
    others = {c["id"] for name in ("cases.json", "switched_cases.json", "figures_cases.json", "setup_cases.json")
              for c in json.loads((CASES_FILE.parent / name).read_text(encoding="utf-8"))}
    assert len(set(ids)) == len(ids) and not others & set(ids)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_the_notes_each_starts_with_go_in(make_user, case):
    user, wanted = make_user(time_zone="Asia/Kolkata"), judge.resolve(case["notes"], run.dates_for("Asia/Kolkata"))
    switched.seed_notes(user.id, wanted)
    held = {note["text"]: note for note in switched.note_rows(user.id)}
    assert set(held) == {note["text"] for note in wanted.get("saved", ())}
    for note in wanted.get("saved", ()):
        kept = held[note["text"]]
        assert kept["kind"] == note["kind"] and len([n for n in json.loads(kept["about"]) if not n.startswith("unsaid:")]) == \
            len(note["about"]) and ("unsaid" in note) == ("unsaid:" in kept["about"])
    assert memory.kept(user.id) is True
