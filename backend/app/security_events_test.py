"""Tests for writing the audit record of security events."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.log_context import request_id_var
from app.models import (
    MAX_SECURITY_EVENT_REQUEST_ID,
    AppendOnlyError,
    SecurityEvent,
    User,
)
from app.security_events import record_event, record_refusal


def _rows(db: Session) -> list[SecurityEvent]:
    return list(db.scalars(select(SecurityEvent).order_by(SecurityEvent.id)))


def _count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(SecurityEvent)) or 0


class TestRecordingAnEvent:
    def test_it_says_who_did_what_to_which_account(
        self, db_session: Session, test_user: User, test_admin: User
    ) -> None:
        record_event(
            db_session, "password_change", actor=test_admin, subject=test_user
        )

        (row,) = _rows(db_session)
        assert row.action == "password_change"
        assert row.outcome == "success"
        assert row.reason is None
        assert row.actor_user_id == test_admin.id
        assert row.subject_user_id == test_user.id
        assert row.created_at is not None

    def test_it_can_name_nobody(self, db_session: Session) -> None:
        """A sign-in that names no account has nobody to point at."""
        record_event(db_session, "sign_in", refused_for="unknown_username")

        (row,) = _rows(db_session)
        assert row.actor_user_id is None
        assert row.subject_user_id is None

    def test_a_reason_makes_it_a_refusal(
        self, db_session: Session, test_user: User
    ) -> None:
        record_event(
            db_session,
            "sign_in",
            subject=test_user,
            refused_for="wrong_password",
        )

        (row,) = _rows(db_session)
        assert row.outcome == "refused"
        assert row.reason == "wrong_password"

    def test_it_goes_when_the_request_is_rolled_back(
        self, db_session: Session, test_user: User
    ) -> None:
        """It lands with the change it records, or not at all."""
        record_event(
            db_session, "password_change", actor=test_user, subject=test_user
        )
        db_session.rollback()

        assert _count(db_session) == 0


class TestRecordingARefusal:
    def test_it_outlasts_the_rollback_that_follows(
        self, db_session: Session, test_user: User
    ) -> None:
        """The route raises after a refusal, which rolls back."""
        record_refusal(
            db_session, "sign_in", "wrong_password", subject=test_user
        )
        db_session.rollback()

        (row,) = _rows(db_session)
        assert row.outcome == "refused"
        assert row.reason == "wrong_password"
        assert row.subject_user_id == test_user.id


class TestTheRequestId:
    def test_it_is_the_id_of_the_request_being_served(
        self, db_session: Session
    ) -> None:
        token = request_id_var.set("abc123def456")

        try:
            record_event(db_session, "sign_in", refused_for="wrong_password")
        finally:
            request_id_var.reset(token)

        assert _rows(db_session)[0].request_id == "abc123def456"

    def test_one_a_caller_sent_too_long_is_cut(
        self, db_session: Session
    ) -> None:
        """The id can come from a header, so its length is not trusted."""
        token = request_id_var.set("x" * 500)

        try:
            record_event(db_session, "sign_in", refused_for="wrong_password")
        finally:
            request_id_var.reset(token)

        stored = _rows(db_session)[0].request_id
        assert stored == "x" * MAX_SECURITY_EVENT_REQUEST_ID

    def test_there_is_none_outside_a_request(
        self, db_session: Session
    ) -> None:
        record_event(db_session, "sign_in", refused_for="wrong_password")

        assert _rows(db_session)[0].request_id is None


class TestTheShapeOfARow:
    def test_an_unknown_action_is_refused(self, db_session: Session) -> None:
        with pytest.raises(ValueError, match="Unknown security action"):
            SecurityEvent(action="made_tea", outcome="success")

    def test_an_unknown_reason_is_refused(self, db_session: Session) -> None:
        with pytest.raises(ValueError, match="Unknown security reason"):
            SecurityEvent(
                action="sign_in", outcome="refused", reason="felt_like_it"
            )

    def test_a_refusal_must_say_why(self, db_session: Session) -> None:
        db_session.add(SecurityEvent(action="sign_in", outcome="refused"))

        with pytest.raises(IntegrityError):
            db_session.flush()

        db_session.rollback()

    def test_a_success_gives_no_reason(self, db_session: Session) -> None:
        db_session.add(
            SecurityEvent(
                action="sign_in", outcome="success", reason="wrong_code"
            )
        )

        with pytest.raises(IntegrityError):
            db_session.flush()

        db_session.rollback()

    def test_an_unknown_outcome_is_refused(self, db_session: Session) -> None:
        db_session.add(SecurityEvent(action="sign_in", outcome="perhaps"))

        with pytest.raises(IntegrityError):
            db_session.flush()

        db_session.rollback()

    def test_it_has_no_column_for_a_secret_or_an_address(self) -> None:
        """What it cannot hold, it cannot leak."""
        assert set(SecurityEvent.__table__.columns.keys()) == {
            "id",
            "action",
            "outcome",
            "reason",
            "actor_user_id",
            "subject_user_id",
            "request_id",
            "created_at",
        }


class TestARowIsOnlyEverAdded:
    def test_a_row_cannot_be_changed(
        self, db_session: Session, test_user: User
    ) -> None:
        row = record_event(
            db_session, "sign_in", actor=test_user, subject=test_user
        )
        db_session.commit()
        row.outcome = "refused"
        row.reason = "wrong_password"

        with pytest.raises(AppendOnlyError):
            db_session.flush()

        db_session.rollback()
        assert _rows(db_session)[0].outcome == "success"

    def test_a_row_cannot_be_removed(
        self, db_session: Session, test_user: User
    ) -> None:
        row = record_event(
            db_session, "sign_in", actor=test_user, subject=test_user
        )
        db_session.commit()
        db_session.delete(row)

        with pytest.raises(AppendOnlyError):
            db_session.flush()

        db_session.rollback()
        assert _count(db_session) == 1
