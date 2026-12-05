"""Close one account: python -m app.close_account <account number> (consent-and-policy.md, decisions 14 and 24).

For the owner, when an account must end (age, the terms). Run in the live service's own shell on the host, where
DATABASE_URL and WORKOS_API_KEY are set, as python -m app.exercises runs there. It takes the delete path of Delete
my account (decision 18): the mark, the sign-in at the provider, the rows in one transaction, the reason on the
owner's record cleared. No owner_action row is written.

It refuses OWNER_USER_ID's own account. It prints the account number and the rows deleted, never an email or a name.
Exit 0 when the account is closed. Exit 1 when the provider step or the rows step failed: the mark stays, and the
delete finishes at the next start, the daily clean-up or the person's next sign-in. Exit 2 when nothing was done: no
such account, the owner's own, no account number, or no database set. A fault is printed by its type and frames.
"""

import sys

from app import calllog
from app.config import get_settings
from app.db import DatabaseNotConfigured, dispose, new_session
from app.models import User
from app.services import account

DONE, NOT_FINISHED, REFUSED = 0, 1, 2
USAGE = "Give one account number: python -m app.close_account <account number>"


def _account_number(argv: list[str]) -> int | None:
    if len(argv) != 1 or not argv[0].strip().isascii() or not argv[0].strip().isdigit():
        return None
    return int(argv[0].strip())


def close(account_id: int) -> tuple[int, str]:
    """Close this account. Returns (exit status, the one line to print)."""
    with new_session() as s:
        user = s.get(User, account_id)
        subject = user.subject if user is not None else None
    if subject is None:
        return REFUSED, f"Nothing done: no account has the number {account_id}."
    owner = get_settings().owner_user_id
    if owner and subject == owner:
        return REFUSED, f"Nothing done: account {account_id} is the owner's own (OWNER_USER_ID)."
    marked = account.mark_delete(account_id)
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
    account_id = _account_number(sys.argv[1:] if argv is None else argv)
    if account_id is None:
        print(USAGE, file=sys.stderr)
        return REFUSED
    try:
        status, line = close(account_id)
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
