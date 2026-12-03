"""What the route that reads the audit record of security events gives.

For the screen where an operator reads who signed in, who failed to,
and who changed how an account is signed in to. See ``SecurityEvent``
in ``app.models`` and ``app.security_events_router``.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.models import SecurityAction, SecurityOutcome, SecurityReason

#: The most events one page may hold.
MAX_PAGE_SIZE = 100

#: The longest text the account search takes. A username is this long.
MAX_ACCOUNT_SEARCH = 150


class SecurityEventPersonOut(BaseModel):
    """One account an event names, as it is now.

    Attributes:
        user_id: The account's id, which outlives everything else.
        name: Their name, their username where there is no name, or
            "Deleted account" once the account has been emptied.
        username: Their username. None once the account is emptied.
        email: Their email address. None once the account is emptied.
    """

    user_id: int
    name: str
    username: str | None
    email: str | None


class SecurityEventOut(BaseModel):
    """One row of the audit record.

    Attributes:
        id: The row.
        action: What was done, or tried.
        outcome: Whether it succeeded or was refused.
        reason: Why it was refused. None when it succeeded.
        actor: Who did it, once they had proved who they are. None for a
            failed sign-in, and for a lockout, which Quill does itself.
        subject: The account it was done to. None for a sign-in with a
            username that belongs to nobody.
        request_id: The request's id, to find it in the server logs.
        created_at: When.
    """

    id: int
    action: SecurityAction
    outcome: SecurityOutcome
    reason: SecurityReason | None
    actor: SecurityEventPersonOut | None
    subject: SecurityEventPersonOut | None
    request_id: str | None
    created_at: datetime


class SecurityEventListOut(BaseModel):
    """One page of the audit record, newest first.

    Attributes:
        items: The events on this page.
        total: How many events match, across every page.
        page: Which page this is, counting from 1.
        page_size: How many events a page holds.
    """

    items: list[SecurityEventOut]
    total: int
    page: int
    page_size: int
