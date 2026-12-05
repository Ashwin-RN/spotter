"""A deleted account whose sign-in is still held: the eval seed of consent-and-policy.md, K8.

The seed consent_first_call and consent_deleted_token start from (evals/cases.json, {"service": "account_gone"}).
It lives here, outside app/, as four_weeks does: Spotter itself never adds it, and app/ never imports from evals/.

account_gone(user_id)
    Deletes the account through services.delete_account, the rows step of a delete: the user row and every row the
    person owns go. LocalServer.new_person has already signed the person's token, and the runner keeps it, so the
    run calls with the sign-in of an account that is no longer there, as an assistant does after a delete. No
    provider step: the evals' sign-in is a fake. Returns delete_account's {deleted, rows} or {error, message, fix}.
"""

from app import services


def account_gone(user_id: int) -> dict:
    """Returns {deleted: true, rows} or {error, message, fix}. See the module notes."""
    return services.delete_account(user_id)
