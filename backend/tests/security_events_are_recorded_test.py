"""Each sign-in, and each change to how an account is signed in to,
leaves a row in the audit record.

Driven through the routes, because the rule is about what a request
leaves behind: the row for a change lands with the change, and the row
for a refusal outlasts the rollback that answers it.
"""

from typing import Any

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import main
from app.models import SecurityEvent, User
from app.security import (
    create_email_change_token,
    create_password_reset_token,
    generate_totp_secret,
)

PASSWORD = "TestPassword123!"

#: One row, as the tests compare it: what, how it went, why, who did it
#: and whose account.
Row = tuple[str, str, str | None, int | None, int | None]


def _rows(db: Session) -> list[Row]:
    return [
        (
            row.action,
            row.outcome,
            row.reason,
            row.actor_user_id,
            row.subject_user_id,
        )
        for row in db.scalars(select(SecurityEvent).order_by(SecurityEvent.id))
    ]


def _sign_in(client: TestClient, **extra: str) -> Any:
    return client.post(
        "/api/auth/login",
        json={"username": "testuser", "password": PASSWORD, **extra},
    )


def _csrf(client: TestClient) -> dict[str, str]:
    """The header a page sends with a request that changes something."""
    return {"X-CSRF-Token": client.cookies.get("XSRF-TOKEN", "")}


def _with_two_factor(db: Session, user: User) -> pyotp.TOTP:
    user.totp_secret = generate_totp_secret()
    user.is_totp_enabled = True
    db.commit()

    return pyotp.TOTP(user.totp_secret)


def _wrong(totp: pyotp.TOTP) -> str:
    """A code that is not the right one just now."""
    return str((int(totp.now()) + 500_000) % 1_000_000).zfill(6)


@pytest.fixture
def no_email(monkeypatch: pytest.MonkeyPatch) -> None:
    """Send nothing, so a route that emails does not reach a provider."""
    monkeypatch.setattr(main, "send_email", lambda **_kwargs: None)


class TestSigningIn:
    def test_a_sign_in_is_recorded(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        assert _sign_in(test_client).status_code == 200

        assert _rows(db_session) == [
            ("sign_in", "success", None, test_user.id, test_user.id)
        ]

    def test_it_carries_the_id_of_the_request(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        response = _sign_in(test_client)

        row = db_session.scalars(select(SecurityEvent)).one()
        assert row.request_id == response.headers["X-Request-ID"]

    def test_a_wrong_password_is_recorded_against_the_account(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        response = test_client.post(
            "/api/auth/login",
            json={"username": "testuser", "password": "not-it"},
        )

        assert response.status_code == 400
        assert _rows(db_session) == [
            ("sign_in", "refused", "wrong_password", None, test_user.id)
        ]

    def test_an_unknown_username_is_recorded_and_names_nobody(
        self, test_client: TestClient, db_session: Session
    ) -> None:
        """The name typed is not kept: people type passwords there."""
        response = test_client.post(
            "/api/auth/login",
            json={"username": "MyPassword99!", "password": "a guess"},
        )

        assert response.status_code == 400
        assert _rows(db_session) == [
            ("sign_in", "refused", "unknown_username", None, None)
        ]

    def test_a_closed_account_is_recorded(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        test_user.is_active = False
        db_session.commit()

        assert _sign_in(test_client).status_code == 400
        assert _rows(db_session) == [
            ("sign_in", "refused", "account_closed", None, test_user.id)
        ]

    def test_an_unconfirmed_address_is_recorded(
        self,
        test_client: TestClient,
        test_user: User,
        db_session: Session,
        no_email: None,
    ) -> None:
        test_user.email_verified = False
        db_session.commit()

        assert _sign_in(test_client).status_code == 403
        assert _rows(db_session) == [
            ("sign_in", "refused", "email_not_verified", None, test_user.id)
        ]

    def test_waiting_for_the_code_is_not_a_failure(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        """The first half of an ordinary two-factor sign-in."""
        _with_two_factor(db_session, test_user)

        assert _sign_in(test_client).status_code == 400
        assert _rows(db_session) == []

    def test_a_wrong_code_is_recorded(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        totp = _with_two_factor(db_session, test_user)

        _sign_in(test_client, totp_code=_wrong(totp))

        assert _rows(db_session) == [
            ("sign_in", "refused", "wrong_code", None, test_user.id)
        ]

    def test_the_third_wrong_code_records_the_lockout(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        totp = _with_two_factor(db_session, test_user)
        wrong_code: Row = (
            "sign_in",
            "refused",
            "wrong_code",
            None,
            test_user.id,
        )

        for _ in range(3):
            _sign_in(test_client, totp_code=_wrong(totp))

        assert _rows(db_session) == [
            wrong_code,
            wrong_code,
            wrong_code,
            ("two_factor_lock", "success", None, None, test_user.id),
        ]

    def test_a_sign_in_while_locked_is_recorded(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        totp = _with_two_factor(db_session, test_user)

        for _ in range(3):
            _sign_in(test_client, totp_code=_wrong(totp))

        locked = _sign_in(test_client, totp_code=totp.now())

        assert locked.status_code == 429
        assert _rows(db_session)[-1] == (
            "sign_in",
            "refused",
            "two_factor_locked",
            None,
            test_user.id,
        )


class TestTwoFactor:
    def test_turning_it_on_is_recorded(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
    ) -> None:
        authenticated_client.post(
            "/api/auth/totp/setup", headers=_csrf(authenticated_client)
        )
        db_session.refresh(test_user)
        code = pyotp.TOTP(test_user.totp_secret or "").now()

        response = authenticated_client.post(
            "/api/auth/totp/verify",
            json={"code": code},
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 200
        assert _rows(db_session)[-1] == (
            "two_factor_enable",
            "success",
            None,
            test_user.id,
            test_user.id,
        )

    def test_a_wrong_code_while_turning_it_on_is_recorded(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
    ) -> None:
        authenticated_client.post(
            "/api/auth/totp/setup", headers=_csrf(authenticated_client)
        )
        db_session.refresh(test_user)
        totp = pyotp.TOTP(test_user.totp_secret or "")

        response = authenticated_client.post(
            "/api/auth/totp/verify",
            json={"code": _wrong(totp)},
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 400
        assert _rows(db_session)[-1] == (
            "two_factor_enable",
            "refused",
            "wrong_code",
            test_user.id,
            test_user.id,
        )

    def test_turning_it_off_is_recorded(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
    ) -> None:
        response = authenticated_client.post(
            "/api/auth/totp/disable",
            json={"password": PASSWORD},
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 200
        assert _rows(db_session)[-1] == (
            "two_factor_disable",
            "success",
            None,
            test_user.id,
            test_user.id,
        )

    def test_a_wrong_password_turning_it_off_is_recorded(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
    ) -> None:
        response = authenticated_client.post(
            "/api/auth/totp/disable",
            json={"password": "not-it"},
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 400
        assert _rows(db_session)[-1] == (
            "two_factor_disable",
            "refused",
            "wrong_password",
            test_user.id,
            test_user.id,
        )


class TestPasswords:
    def test_a_change_is_recorded(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
    ) -> None:
        response = authenticated_client.post(
            "/api/auth/change-password",
            json={
                "current_password": PASSWORD,
                "new_password": "AnotherPassword456!",
            },
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 200
        assert _rows(db_session)[-1] == (
            "password_change",
            "success",
            None,
            test_user.id,
            test_user.id,
        )

    def test_a_wrong_current_password_is_recorded(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
    ) -> None:
        response = authenticated_client.post(
            "/api/auth/change-password",
            json={
                "current_password": "not-it",
                "new_password": "AnotherPassword456!",
            },
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 400
        assert _rows(db_session)[-1] == (
            "password_change",
            "refused",
            "wrong_password",
            test_user.id,
            test_user.id,
        )

    def test_a_reset_is_recorded(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        token = create_password_reset_token(
            test_user.email, test_user.token_version
        )

        response = test_client.post(
            "/api/auth/reset-password",
            json={"token": token, "new_password": "AnotherPassword456!"},
        )

        assert response.status_code == 200
        assert _rows(db_session) == [
            ("password_reset", "success", None, test_user.id, test_user.id)
        ]

    def test_a_reset_that_is_refused_records_nothing(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        """Nothing changed, and a bad link proves nobody."""
        response = test_client.post(
            "/api/auth/reset-password",
            json={"token": "not-a-link", "new_password": "AnotherPass456!"},
        )

        assert response.status_code == 400
        assert _rows(db_session) == []


class TestEmailAddresses:
    def test_a_confirmed_change_is_recorded(
        self, test_client: TestClient, test_user: User, db_session: Session
    ) -> None:
        test_user.pending_email = "new@example.com"
        db_session.commit()
        token = create_email_change_token(
            test_user.id, "new@example.com", test_user.token_version
        )

        response = test_client.post(
            "/api/auth/verify-email", json={"token": token}
        )

        assert response.status_code == 200
        assert _rows(db_session) == [
            ("email_change", "success", None, test_user.id, test_user.id)
        ]

    def test_asking_for_a_change_is_not_the_change(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
        no_email: None,
    ) -> None:
        """The address moves when the link is followed, and not before."""
        response = authenticated_client.patch(
            "/api/auth/profile",
            json={"email": "new@example.com", "current_password": PASSWORD},
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 200
        assert [row[0] for row in _rows(db_session)] == ["sign_in"]

    def test_a_wrong_password_asking_for_a_change_is_recorded(
        self,
        authenticated_client: TestClient,
        test_user: User,
        db_session: Session,
        no_email: None,
    ) -> None:
        response = authenticated_client.patch(
            "/api/auth/profile",
            json={"email": "new@example.com", "current_password": "not-it"},
            headers=_csrf(authenticated_client),
        )

        assert response.status_code == 400
        assert _rows(db_session)[-1] == (
            "email_change",
            "refused",
            "wrong_password",
            test_user.id,
            test_user.id,
        )
