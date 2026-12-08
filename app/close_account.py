"""Close one account: python -m app.close_account <account number> (consent-and-policy.md, decisions 14 and 24).

For the owner, when an account must end (age, the terms). Run in the live service's own shell on the host, where
DATABASE_URL and WORKOS_API_KEY are set, as python -m app.exercises runs there. It takes the delete path of Delete
my account (decision 18): the mark, the sign-in at the provider, the rows in one transaction, the reason on the
owner's record cleared.

Two steps (security part 2, D36). A bare number is a dry run: it prints the account's number, joined date, last seen,
entry count and status, "Nothing done.", and the command with a code made from that account (confirm_code). Closing
needs the number, --confirm and that code. A wrong code closes nothing.

The close leaves one owner_action row, close, with no owner on it (D35): written in the mark's own transaction, or by
itself when the account was marked already and has no such row; never a second one (account.MARK_RECORD).

It refuses OWNER_USER_ID's own account. It prints the account number and the rows deleted, never an email or a name.
Exit 0 when the account is closed, or after a dry run. Exit 1 when the provider step or the rows step failed: the mark
stays, and the delete finishes at the next start, the daily clean-up or the person's next sign-in. Exit 2 when nothing
was done: no such account, the owner's own, a wrong code, no account number, or no database set. A fault is printed
by its type and frames.
"""

import hashlib
import sys

from sqlalchemy import func, select

from app import calllog
from app.config import get_settings
from app.db import DatabaseNotConfigured, dispose, new_session
from app.models import User
from app.services import account, owner

DONE, NOT_FINISHED, REFUSED = 0, 1, 2
CONFIRM = "--confirm"
USAGE = ("Give an account number to see the account: python -m app.close_account <account number>. Then close it "
         "with the code that shows: python -m app.close_account <account number> --confirm <code>")
CODE_LENGTH = 8


def _arguments(argv: list[str]) -> tuple[int, str | None] | None:
    """(account number, the code, or None for a dry run), or None for anything else."""
    if len(argv) not in (1, 3) or not argv[0].strip().isascii() or not argv[0].strip().isdigit():
        return None
    if len(argv) == 3 and argv[1] != CONFIRM:
        return None
    return int(argv[0].strip()), (argv[2].strip() if len(argv) == 3 else None)


def confirm_code(user: User) -> str:
    """CODE_LENGTH hex characters from the account's number, its sign-in id and when it joined: the same account row
    gives the same code, and another row, even one that later takes the same number, another. Not a secret: it stops
    a closing by a mistyped number, not a person."""
    made = f"{user.id}:{user.subject}:{user.created_at.isoformat()}"
    return hashlib.sha256(made.encode("utf-8")).hexdigest()[:CODE_LENGTH]


def _look(user: User) -> str:
    """The dry run's lines: what the owner's page shows of the account, never its email or name, then the command."""
    with new_session() as s:
        entries = sum(s.scalar(select(func.count()).select_from(model).where(model.user_id == user.id,
                                                                             model.deleted_at.is_(None)))
                      for _, model in owner.ENTRY_COUNTS)
    seen = user.last_seen_at.date().isoformat() if user.last_seen_at else "never"
    return (f"Account {user.id}: joined {user.created_at.date().isoformat()}, last seen {seen}, {entries} entries, "
            f"{user.status}. Nothing done.\n"
            f"To close it: python -m app.close_account {user.id} {CONFIRM} {confirm_code(user)}")


def close(account_id: int, code: str | None = None) -> tuple[int, str]:
    """With no code, a dry run: nothing changes. With the code the dry run gave, close this account. Returns (exit
    status, the lines to print)."""
    with new_session() as s:
        user = s.get(User, account_id)
        if user is not None:
            s.expunge(user)
    if user is None:
        return REFUSED, f"Nothing done: no account has the number {account_id}."
    owner_id = get_settings().owner_user_id
    if owner_id and user.subject == owner_id:
        return REFUSED, f"Nothing done: account {account_id} is the owner's own (OWNER_USER_ID)."
    if code is None:
        return DONE, _look(user)
    if code != confirm_code(user):
        return REFUSED, (f"Nothing done: that code is not account {account_id}'s. Run the command with the number "
                         f"alone to see its code.")
    held = account.MARK_RECORD.set("close")  # D35: the record row in the mark's own transaction
    try:
        marked = account.mark_delete(account_id)
    finally:
        account.MARK_RECORD.reset(held)
    if "error" in marked:
        return REFUSED, f"Nothing done: no account has the number {account_id}."
    result = account.finish_one(account_id, marked["subject"])
    if result.get("error") == "not_finished":
        stopped = "the sign-in provider" if result.get("step") == "provider" else "its rows"
        return NOT_FINISHED, (f"Account {account_id} is marked for delete and refused everywhere, but the delete "
                              f"stopped at {stopped}. Spotter finishes it at its next try.")
    if "error" in result:  # another try finished it first
        return DONE, f"Account {account_id} is closed."
    counts = ", ".join(f"{table} {n}" for table, n in result["rows"].items())
    return DONE, f"Account {account_id} is closed. Rows deleted: {counts}."


def main(argv: list[str] | None = None) -> int:
    parsed = _arguments(sys.argv[1:] if argv is None else argv)
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return REFUSED
    try:
        status, line = close(*parsed)
    except DatabaseNotConfigured as problem:  # a fixed sentence of Spotter's own: nothing was done
        print(f"FAILED: {problem}", file=sys.stderr)
        return REFUSED
    except Exception as exc:  # noqa: BLE001 - its type and frames, never its text; the mark may be set
        print(f"FAILED: {calllog.crash_text(exc)}", file=sys.stderr)
        return NOT_FINISHED
    finally:
        dispose()
    print(line, file=sys.stdout if status == DONE else sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main())
