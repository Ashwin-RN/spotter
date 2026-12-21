"""A guide file is the same guide whatever line endings its checkout gave it: the guides list and the plateau guide
answer with the same text, and the plateau guide keeps the same version, from a file with CRLF line endings as from
the same file with LF. Found by a clean export made on Windows, where git wrote the files with CRLF. Synthetic files
only; no network."""

from hashlib import sha256

from app import context_api, context_pilot, mcp_server, services
from app.services import progress
from tests.test_rebirth_memory import ok, person, switched  # noqa: F401 - fixtures

LF = b"# Plateau\n\nFirst words.\n\n| Guide | File |\n|---|---|\n| one | two |\n"
CRLF = LF.replace(b"\n", b"\r\n")


def swapped(tmp_path, monkeypatch, data: bytes):
    playbook, listing = tmp_path / "plateau.md", tmp_path / "CONTEXT.md"
    playbook.write_bytes(data)
    listing.write_bytes(data)
    monkeypatch.setattr(context_pilot, "_CONTRACT", playbook)
    monkeypatch.setattr(mcp_server, "GUIDES_FILE", listing)


def answers(person):
    return (mcp_server.guide_work({"topic": "guides"}, person), mcp_server.guide_work({"topic": "plateau"}, person),
            progress.guide_version())


def test_a_guide_reads_the_same_from_a_file_with_crlf_line_endings(person, tmp_path, monkeypatch):
    swapped(tmp_path, monkeypatch, LF)
    plain = answers(person)
    swapped(tmp_path, monkeypatch, CRLF)
    listing, plateau, version = answers(person)
    assert (listing, plateau, version) == plain
    assert listing["how"] == LF.decode() and plateau["how"] == LF.decode()
    assert plateau["note"] == version == "sha256:" + sha256(LF).hexdigest()


def test_the_plateau_review_takes_the_version_guide_gave_from_a_crlf_file(person, tmp_path, monkeypatch):
    swapped(tmp_path, monkeypatch, CRLF)
    for day in ("2026-12-03", "2026-12-10", "2026-12-15"):
        ok(services.log_lifts(person, {"date": day, "sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 8}]},
                              "claude"))
    version = mcp_server.guide_work({"topic": "plateau"}, person)["note"]
    assert version == "sha256:" + sha256(LF).hexdigest()
    assert context_api.review(person, job="plateau", exercise="Bench Press", version=version)["job"] == "plateau"


def test_a_lone_carriage_return_inside_a_line_is_kept(person, tmp_path, monkeypatch):
    """Only a line ending is read as one: a carriage return that ends no line is the file's own text."""
    swapped(tmp_path, monkeypatch, b"a\rb\r\nc\n")
    assert mcp_server.guide_work({"topic": "plateau"}, person)["how"] == "a\rb\nc\n"
