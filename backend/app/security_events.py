"""Writing the audit record of security events.

Who signed in, who failed to, whose two-factor step locked, and who
changed how an account is signed in to. The rows are ``SecurityEvent``
in ``app.models``; this is the only way one is written.

**An event is written in the transaction of the change it records.**
``record_event`` flushes and leaves the commit to the request, so a
password cannot change without its row, and a row cannot land for a
change that was rolled back.

**A refusal is the exception.** A route answers one by raising, which
rolls the request's transaction back, and the row would go with it. So
``record_refusal`` commits.

Nothing here takes a password, a code, a token or a typed username, so
none can reach a row.
"""

from sqlalchemy.orm import Session

from app.log_context import request_id_var
from app.models import (
    MAX_SECURITY_EVENT_REQUEST_ID,
    SecurityAction,
    SecurityEvent,
    SecurityReason,
    User,
)


def _request_id() -> str | None:
    """The id of the request being served, cut to what a row holds.

    A caller may send its own id in a header, of any length, so it is
    cut and never trusted to fit.
    """
    request_id = request_id_var.get()

    if not request_id:
        return None

    return request_id[:MAX_SECURITY_EVENT_REQUEST_ID]


def record_event(
    db: Session,
    action: SecurityAction,
    *,
    actor: User | None = None,
    subject: User | None = None,
    refused_for: SecurityReason | None = None,
) -> SecurityEvent:
    """Add one row to the audit record.

    The row is flushed, not committed: it lands, or is rolled back, with
    whatever else the request does.

    Args:
        db: Core database session.
        action: What was done, or tried.
        actor: Who did it, once they have proved who they are. None when
            nobody has, or when the application acted by itself.
        subject: The account it was done to, when there is one.
        refused_for: Why it was refused. None when it was not.

    Returns:
        The row.
    """
    row = SecurityEvent(
        action=action,
        outcome="refused" if refused_for is not None else "success",
        reason=refused_for,
        actor_user_id=actor.id if actor is not None else None,
        subject_user_id=subject.id if subject is not None else None,
        request_id=_request_id(),
    )
    db.add(row)
    db.flush()

    return row


def record_refusal(
    db: Session,
    action: SecurityAction,
    reason: SecurityReason,
    *,
    actor: User | None = None,
    subject: User | None = None,
) -> None:
    """Add a row for something refused, and save it at once.

    This commits, deliberately: the route is about to raise, which rolls
    the request's transaction back, and the row would go with it. Call
    it only where nothing else is pending, as is so wherever a route
    refuses before it has changed anything.

    Args:
        db: Core database session. Committed here.
        action: What was tried.
        reason: Why it was refused.
        actor: Who tried, when they were signed in.
        subject: The account it was tried on, when there is one.
    """
    record_event(db, action, actor=actor, subject=subject, refused_for=reason)
    # A deliberate checkpoint: the row must outlast the rollback that
    # follows the refusal it records.
    db.commit()
