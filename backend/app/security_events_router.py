"""Reading the audit record of security events.

Who signed in, who failed to, whose two-factor step locked, and who
changed how an account is signed in to. ``app.security_events`` writes
the rows; this reads them back for the screen.

Everything here is for an operator of Quill itself. The record spans
every organisation and names accounts that may belong to none, which is
the test for the platform role. :data:`MAY_READ` is the one gate.

Nothing here writes. A row is only ever added, by the code that records
it, and removed by the retention run.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.db import get_core_db
from app.deps import DEP_REQUIRE_OPERATOR
from app.models import (
    SecurityAction,
    SecurityEvent,
    SecurityOutcome,
    User,
)
from app.schemas.security_events import (
    MAX_ACCOUNT_SEARCH,
    MAX_PAGE_SIZE,
    SecurityEventListOut,
    SecurityEventOut,
    SecurityEventPersonOut,
)

logger = logging.getLogger(__name__)

#: Who may read. The single gate for every route in this router.
MAY_READ = DEP_REQUIRE_OPERATOR

#: How many events a page holds when the caller does not say.
DEFAULT_PAGE_SIZE = 50

router = APIRouter(
    prefix="/security-events",
    tags=["security-events"],
    dependencies=[MAY_READ],
)

_DEP_SESSION = Depends(get_core_db, scope="function")


def _start_of(day: date) -> datetime:
    """Midnight at the start of a day, in UTC, as the rows are written."""
    return datetime.combine(day, time.min, tzinfo=UTC)


def _matching(
    action: SecurityAction | None,
    outcome: SecurityOutcome | None,
    account: str | None,
    from_date: date | None,
    to_date: date | None,
) -> Select[SecurityEvent]:
    """The events the filters ask for, in no order yet.

    The account search matches the name, username or email address of
    either account an event names, the one who acted or the one acted
    on, anywhere in the text and whatever the case.
    """
    query = select(SecurityEvent)

    if action is not None:
        query = query.where(SecurityEvent.action == action)

    if outcome is not None:
        query = query.where(SecurityEvent.outcome == outcome)

    if from_date is not None:
        query = query.where(SecurityEvent.created_at >= _start_of(from_date))

    # To the end of the day named, so a range of one day holds that day.
    if to_date is not None:
        query = query.where(
            SecurityEvent.created_at < _start_of(to_date + timedelta(days=1))
        )

    term = (account or "").strip()

    if term:
        actor = aliased(User)
        subject = aliased(User)
        query = (
            query.outerjoin(actor, actor.id == SecurityEvent.actor_user_id)
            .outerjoin(subject, subject.id == SecurityEvent.subject_user_id)
            .where(
                or_(
                    *(
                        column.icontains(term, autoescape=True)
                        for person in (actor, subject)
                        for column in (
                            person.username,
                            person.full_name,
                            person.email,
                        )
                    )
                )
            )
        )

    return query


def _person(user: User | None) -> SecurityEventPersonOut | None:
    """An account as the screen shows it, or None where there is none.

    An emptied account keeps its id and its placeholder name, and is
    shown by those alone: its username and email are placeholders too,
    and say nothing about who it was.
    """
    if user is None:
        return None

    emptied = user.emptied_at is not None

    return SecurityEventPersonOut(
        user_id=user.id,
        name=user.display_name,
        username=None if emptied else user.username,
        email=None if emptied else user.email,
    )


@router.get("", response_model=SecurityEventListOut)
def list_security_events(
    action: SecurityAction | None = None,
    outcome: SecurityOutcome | None = None,
    account: str | None = Query(default=None, max_length=MAX_ACCOUNT_SEARCH),
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    operator: User = MAY_READ,
    db: Session = _DEP_SESSION,
) -> SecurityEventListOut:
    """One page of the audit record, newest first.

    Every filter is optional, and those given must all match. Dates are
    whole days in UTC, the first and last included.

    Ordered by id, which is the order the rows were written in, so a
    page does not shift when two events share a time.
    """
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=422,
            detail="The first date is after the last.",
        )

    query = _matching(action, outcome, account, from_date, to_date)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.order_by(SecurityEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    # Every account the page names, in one query rather than one each.
    # ``unique()`` because a user's roles are loaded with a join.
    ids = {
        user_id
        for row in rows
        for user_id in (row.actor_user_id, row.subject_user_id)
        if user_id is not None
    }
    people = {
        user.id: user
        for user in db.scalars(select(User).where(User.id.in_(ids)))
        .unique()
        .all()
    }

    # Validated rather than built, because the columns are plain strings
    # and the schema checks each against its vocabulary.
    items = [
        SecurityEventOut.model_validate(
            {
                "id": row.id,
                "action": row.action,
                "outcome": row.outcome,
                "reason": row.reason,
                "actor": _person(people.get(row.actor_user_id or 0)),
                "subject": _person(people.get(row.subject_user_id or 0)),
                "request_id": row.request_id,
                "created_at": row.created_at,
            }
        )
        for row in rows
    ]

    # Who read it, and never what they looked for: the search may be
    # somebody's name.
    logger.info("Security events read by user %s", operator.id)

    return SecurityEventListOut(
        items=items, total=total or 0, page=page, page_size=page_size
    )
