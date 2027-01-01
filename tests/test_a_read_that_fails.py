"""One thing that cannot be read leaves the rest of the answer whole. The read fails in the database itself: on Postgres such a failure ends
the transaction for all that is read in it, unless the thing stands in a savepoint. Synthetic data, no network."""
from sqlalchemy import select, text

from app import db, mcp_server
from app.models import User
from app.services import bears_on, memory, page_reads
from tests.test_cards import chat, food  # noqa: F401 - chat is a fixture
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def fail(s, *_):
    s.execute(text("SELECT nothing FROM no_table"))


def test_a_thing_that_cannot_be_read_leaves_the_other_things_as_they_are(chat, monkeypatch):  # noqa: F811
    chat.send(**food(("Rice", 400, {})))
    chat.send(**chat.lifts("Back Squat", 100))
    names = ["food", "lift:back-squat"]
    asked = lambda: {row["show"]: row["says"] for row in ok(mcp_server.figures_work(names, None, chat.uid))["results"]}  # noqa: E731
    whole, real = asked(), page_reads._wanted
    monkeypatch.setattr(page_reads, "_wanted", lambda m, want, page: fail(m.s) if want.name == "food" else real(m, want, page))
    broken = asked()
    assert broken["lift:back-squat"] == whole["lift:back-squat"] and broken["food"] != whole["food"]


def test_notes_that_cannot_be_read_leave_the_session_to_the_rest(chat, monkeypatch):  # noqa: F811
    monkeypatch.setattr(memory, "shared", fail)
    with db.reading() as s:
        assert bears_on._guarded("a test", chat.uid, lambda *_: "never") is None
        assert s.scalar(select(User.id).where(User.id == chat.uid)) == chat.uid


def test_a_shared_read_is_one_moment_and_can_write_nothing(chat):  # noqa: F811
    """Postgres itself is asked, since an option it was never sent would pass unseen. SQLite has neither word: its read is one
    open transaction."""
    with db.reading() as s:
        if s.get_bind().dialect.name == "postgresql":
            assert (s.scalar(text("SHOW transaction_isolation")), s.scalar(text("SHOW transaction_read_only"))) == ("repeatable read", "on")
        else:
            assert s.connection().connection.driver_connection.in_transaction
