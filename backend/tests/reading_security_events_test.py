"""Reading the audit record of security events, through the API.

The rule under test crosses a route, the platform role and the record:
only an operator reads it, every filter narrows it, and an emptied
account is named by nothing but its id.

Signing the operator in writes a sign-in of their own, so a test that
counts rows asks for an action that signing in does not write.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    DELETED_ACCOUNT_NAME,
    SecurityAction,
    SecurityEvent,
    SecurityReason,
    User,
)

EVENTS = "/api/security-events"


def _person(db: Session, username: str, full_name: str | None = None) -> User:
    user = User(
        username=username,
        email=f"{username}@example.nhs.uk",
        password_hash="x",
        full_name=full_name,
    )
    db.add(user)
    db.flush()

    return user


def _event(
    db: Session,
    action: SecurityAction,
    *,
    actor: User | None = None,
    subject: User | None = None,
    refused_for: SecurityReason | None = None,
    at: datetime | None = None,
    request_id: str | None = None,
) -> SecurityEvent:
    row = SecurityEvent(
        action=action,
        outcome="refused" if refused_for else "success",
        reason=refused_for,
        actor_user_id=actor.id if actor else None,
        subject_user_id=subject.id if subject else None,
        request_id=request_id,
        created_at=at or datetime.now(UTC),
    )
    db.add(row)
    db.commit()

    return row


class TestWhoMayRead:
    def test_an_operator_reads_it(
        self, authenticated_superadmin_client: TestClient
    ) -> None:
        resp = authenticated_superadmin_client.get(EVENTS)

        assert resp.status_code == 200

    def test_an_administrator_of_a_place_is_refused(
        self, authenticated_admin_client: TestClient
    ) -> None:
        assert authenticated_admin_client.get(EVENTS).status_code == 403

    def test_a_signed_out_caller_is_refused(
        self, test_client: TestClient
    ) -> None:
        assert test_client.get(EVENTS).status_code == 401

    def test_reading_it_changes_nothing(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        count = select(func.count()).select_from(SecurityEvent)
        before = db_session.scalar(count)

        authenticated_superadmin_client.get(EVENTS)

        assert db_session.scalar(count) == before


class TestWhatARowSays:
    def test_it_names_both_accounts_and_the_request(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        ann = _person(db_session, "ann", "Ann Example")
        row = _event(
            db_session,
            "password_change",
            actor=ann,
            subject=ann,
            request_id="req-1",
        )

        body = authenticated_superadmin_client.get(
            EVENTS, params={"action": "password_change"}
        ).json()

        person = {
            "user_id": ann.id,
            "name": "Ann Example",
            "username": "ann",
            "email": "ann@example.nhs.uk",
        }
        assert body["items"] == [
            {
                "id": row.id,
                "action": "password_change",
                "outcome": "success",
                "reason": None,
                "actor": person,
                "subject": person,
                "request_id": "req-1",
                "created_at": body["items"][0]["created_at"],
            }
        ]

    def test_a_refusal_says_why_and_may_name_nobody(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        _event(db_session, "sign_in", refused_for="unknown_username")

        body = authenticated_superadmin_client.get(
            EVENTS, params={"outcome": "refused"}
        ).json()

        assert body["items"][0]["reason"] == "unknown_username"
        assert body["items"][0]["actor"] is None
        assert body["items"][0]["subject"] is None

    def test_an_emptied_account_is_named_by_its_id_alone(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        ann = _person(db_session, "ann", "Ann Example")
        ann.emptied_at = datetime.now(UTC)
        _event(db_session, "password_reset", actor=ann, subject=ann)

        body = authenticated_superadmin_client.get(
            EVENTS, params={"action": "password_reset"}
        ).json()

        assert body["items"][0]["subject"] == {
            "user_id": ann.id,
            "name": DELETED_ACCOUNT_NAME,
            "username": None,
            "email": None,
        }

    def test_the_newest_comes_first(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        first = _event(db_session, "email_change")
        second = _event(db_session, "email_change")

        body = authenticated_superadmin_client.get(
            EVENTS, params={"action": "email_change"}
        ).json()

        assert [item["id"] for item in body["items"]] == [
            second.id,
            first.id,
        ]


class TestFilters:
    def test_by_action_and_outcome(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        _event(db_session, "two_factor_disable")
        refused = _event(
            db_session, "two_factor_disable", refused_for="wrong_password"
        )
        _event(db_session, "password_change", refused_for="wrong_password")

        body = authenticated_superadmin_client.get(
            EVENTS,
            params={"action": "two_factor_disable", "outcome": "refused"},
        ).json()

        assert [item["id"] for item in body["items"]] == [refused.id]
        assert body["total"] == 1

    def test_an_unknown_action_is_refused(
        self, authenticated_superadmin_client: TestClient
    ) -> None:
        resp = authenticated_superadmin_client.get(
            EVENTS, params={"action": "read_a_patient"}
        )

        assert resp.status_code == 422

    def test_by_account_matches_either_account_in_any_case(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        ann = _person(db_session, "ann", "Ann Lovelace")
        bob = _person(db_session, "bob", "Bob Other")
        by_name = _event(db_session, "two_factor_lock", subject=ann)
        by_actor = _event(db_session, "two_factor_enable", actor=ann)
        _event(db_session, "two_factor_enable", actor=bob, subject=bob)

        body = authenticated_superadmin_client.get(
            EVENTS, params={"account": "LOVELACE"}
        ).json()

        assert [item["id"] for item in body["items"]] == [
            by_actor.id,
            by_name.id,
        ]

    def test_by_account_matches_a_username_or_an_email(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        ann = _person(db_session, "ann.smith")
        row = _event(db_session, "two_factor_lock", subject=ann)

        for term in ("ann.smith", "smith@example"):
            body = authenticated_superadmin_client.get(
                EVENTS, params={"account": term}
            ).json()

            assert [item["id"] for item in body["items"]] == [row.id]

    def test_a_wildcard_in_the_search_is_only_a_character(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        ann = _person(db_session, "ann")
        _event(db_session, "two_factor_lock", subject=ann)

        body = authenticated_superadmin_client.get(
            EVENTS, params={"account": "%"}
        ).json()

        assert body["items"] == []

    def test_by_dates_includes_the_first_and_last_day(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        _event(
            db_session,
            "email_change",
            at=datetime(2026, 3, 9, 23, 59, tzinfo=UTC),
        )
        first = _event(
            db_session, "email_change", at=datetime(2026, 3, 10, tzinfo=UTC)
        )
        last = _event(
            db_session,
            "email_change",
            at=datetime(2026, 3, 11, 23, 59, tzinfo=UTC),
        )
        _event(
            db_session, "email_change", at=datetime(2026, 3, 12, tzinfo=UTC)
        )

        body = authenticated_superadmin_client.get(
            EVENTS,
            params={
                "action": "email_change",
                "from_date": "2026-03-10",
                "to_date": "2026-03-11",
            },
        ).json()

        assert [item["id"] for item in body["items"]] == [last.id, first.id]

    def test_a_first_date_after_the_last_is_refused(
        self, authenticated_superadmin_client: TestClient
    ) -> None:
        resp = authenticated_superadmin_client.get(
            EVENTS,
            params={"from_date": "2026-03-11", "to_date": "2026-03-10"},
        )

        assert resp.status_code == 422


class TestPages:
    def test_a_page_says_how_many_match_in_all(
        self,
        authenticated_superadmin_client: TestClient,
        db_session: Session,
    ) -> None:
        rows = [_event(db_session, "password_reset") for _ in range(3)]

        body = authenticated_superadmin_client.get(
            EVENTS,
            params={"action": "password_reset", "page": 2, "page_size": 2},
        ).json()

        assert [item["id"] for item in body["items"]] == [rows[0].id]
        assert body["total"] == 3
        assert body["page"] == 2
        assert body["page_size"] == 2

    def test_a_page_holds_at_most_a_hundred(
        self, authenticated_superadmin_client: TestClient
    ) -> None:
        resp = authenticated_superadmin_client.get(
            EVENTS, params={"page_size": 101}
        )

        assert resp.status_code == 422

    def test_there_is_no_page_nought(
        self, authenticated_superadmin_client: TestClient
    ) -> None:
        resp = authenticated_superadmin_client.get(EVENTS, params={"page": 0})

        assert resp.status_code == 422
