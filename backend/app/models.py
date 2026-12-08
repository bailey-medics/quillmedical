"""SQLAlchemy ORM models for core database.

This module defines the database schema for user authentication, role-based
access control (RBAC), and messaging. All models use SQLAlchemy 2.0
declarative style with Mapped type hints for enhanced type safety.

The schema includes:
- User: User accounts with credentials and TOTP settings
- Role: Role definitions for RBAC
- user_role: Many-to-many association table linking users to roles
- PatientMetadata: Application-specific patient metadata (activation status, etc.)
- Conversation: Messaging thread about a patient
- ConversationParticipant: Who is in a conversation
- Message: SQL projection of FHIR Communication resources
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, Literal, get_args

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    delete,
    event,
    text,
    update,
)
from sqlalchemy.engine import Connection
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Mapper,
    mapped_column,
    relationship,
    validates,
)

from app.cbac.base_professions import get_profession_base_competencies
from app.cbac.competencies import validate_competency_ids
from app.org_units.relations import validate_org_unit_relation
from app.registrations import validate_registration_authority


class Base(DeclarativeBase):
    """Base class for all database models."""

    pass


user_role = Table(
    "user_role",
    Base.metadata,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("role_id", ForeignKey("roles.id"), primary_key=True),
)
"""Association table for many-to-many relationship between users and roles."""


class Role(Base):
    """Role definition for role-based access control.

    Attributes:
        id: Primary key.
        name: Unique role name (e.g., "Clinician", "Administrator").
        users: List of users assigned to this role.
    """

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)

    # Many-to-many back-reference to users
    users: Mapped[list[User]] = relationship(
        secondary=user_role,
        back_populates="roles",
    )


#: What the app shows in place of a name for an emptied account. See
#: ``User.display_name``.
DELETED_ACCOUNT_NAME = "Deleted account"


class User(Base):
    """User account with authentication credentials and settings.

    Attributes:
        id: Primary key.
        username: Unique username for login (indexed).
        full_name: User's full display name (optional).
        email: Unique email address.
        password_hash: Argon2 password hash.
        totp_secret: Base32-encoded TOTP secret (optional for 2FA).
        is_totp_enabled: Whether two-factor authentication is enabled.
        is_active: Whether the account is active (for soft delete).
        roles: List of roles assigned to this user.
        base_profession: Base profession template (e.g., "consultant", "patient").
        competency_grants: Every competency granted to this person, one
            ``user_competency`` row each, current and closed.
        registrations: Professional registrations declared, one
            ``professional_registration`` row each.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(
        String(150), unique=True, index=True, nullable=False
    )
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False
    )

    @property
    def display_name(self) -> str:
        """Who to say this is, wherever the app shows who did something.

        Their full name, or their username where the account has none.
        An emptied account has neither: it is a blank row kept so that
        other people's records have something to point at, and it is
        shown as ``DELETED_ACCOUNT_NAME``, never as its placeholder
        username.
        """
        if self.emptied_at is not None:
            return DELETED_ACCOUNT_NAME

        return self.full_name or self.username

    @validates("is_active")
    def _record_when_closed(self, _key: str, value: bool) -> bool:
        """Keep ``deactivated_at`` in step with ``is_active``.

        Here, on the model, and not in the route that deactivates
        somebody: a script or a later route that sets ``is_active`` would
        otherwise close an account with no date, and a retention period
        counted from that date would never end.

        Closing an account that is already closed keeps the first date.
        Reopening one clears it, so that closing it again starts a new
        period.
        """
        if value:
            self.deactivated_at = None
        elif self.deactivated_at is None:
            self.deactivated_at = datetime.now(UTC)

        return value

    @validates("email")
    def _email_as_held(self, _key: str, value: str) -> str:
        """Hold every address trimmed and in lower case.

        On the model so that it covers every write there is, the
        scripts and seeds included, and any route added later. The
        column is unique, so this is also what refuses a second account
        differing only by capitals: both arrive here as the same string.
        """
        return normalise_email(value)

    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # TOTP (optional) - base32 secret string
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    #: The 30-second step of the last two-factor code accepted, so the
    #: same code, or an older one, is refused after it: each code is used
    #: once (RFC 6238 section 5.2). Null until a code is first accepted,
    #: and again once two-factor is turned off. See
    #: ``app.users.totp.use_totp_code``.
    totp_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Wrong two-factor codes entered in a row since the last right one
    #: or the last lockout. See ``app.users.totp``.
    totp_failed_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    #: Until when two-factor codes are refused for this account, after
    #: too many wrong ones in a row. Null when not locked.
    totp_locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    #: When the account was closed or deactivated. Null while it is
    #: active, and for an account closed before this column existed. The
    #: privacy policy keeps an account, and a sponsor's records about its
    #: owner, for a period counted from here. Set and cleared by
    #: ``_record_when_closed`` below, never by a route.
    deactivated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: When the account was emptied: everything its owner held deleted,
    #: and everything on this row that said who they were wiped. The row
    #: stays, as an id other people's records can go on pointing at. Set
    #: by ``app.users.emptying.empty_account`` and never cleared: an
    #: emptied account cannot sign in, be opened again or be found.
    emptied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    email_verified: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    #: An address the account holder asked to move to, held until they
    #: follow the link sent to it. ``email`` stays as it was until then,
    #: so password resets keep going to the address already proven. Null
    #: when no change is waiting. See ``update_profile`` in ``main``.
    pending_email: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )

    # Token version - incremented on password change to invalidate sessions
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    #: Whether this person is sent news and updates. The current answer;
    #: ``marketing_preference_change`` holds how it came to be. False by
    #: default on purpose: the opt-out is offered at registration, and an
    #: account made any other way (by an admin, by a seed script) was never
    #: offered it, so must not be sent news on the strength of a default.
    #: Registration sets it true explicitly. Changed only through
    #: ``app.marketing.preferences.set_marketing_preference``.
    marketing_emails: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    # FHIR patient ID link (for patient users)
    fhir_patient_id: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True
    )

    # System Permissions: Administrative and system-level access control.
    #: Whether this person operates Quill itself. One value and its
    #: absence, because that is the only question the old four-level
    #: ``system_permissions`` column asked that was not about an org_unit.
    #:
    #: That column is gone. ``admin`` and ``staff`` described a person
    #: *somewhere* and became membership plus competencies; only
    #: ``superadmin`` stood alone, and it is this. See
    #: docs/docs/plans/2026-09-09-platform-role-plan.md.
    platform_role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="standard",
        server_default="standard",
    )

    # CBAC: Competency-Based Access Control fields
    #: The profession the account was given, as a seed of competencies.
    #: Empty only on an emptied account, where what kind of work its owner
    #: did could help identify them: every live account has one, and the
    #: constructor gives a new one "patient" when none is passed.
    base_profession: Mapped[str | None] = mapped_column(
        String(100), nullable=True, default="patient"
    )

    roles: Mapped[list[Role]] = relationship(
        secondary=user_role,
        back_populates="users",
        lazy="joined",
    )

    #: Every competency this person has been granted, one row each,
    #: current and closed alike. Loaded with the user rather
    #: than on demand because ``get_final_competencies`` takes no
    #: session, and ``selectin`` loads a whole list of users' rows in one
    #: query rather than one per user.
    competency_grants: Mapped[list[UserCompetency]] = relationship(
        foreign_keys="UserCompetency.user_id",
        back_populates="user",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    #: Every professional registration this person has declared, current
    #: and closed alike. Loaded with the user for the reason
    #: ``competency_grants`` is: the passport reads them wherever it
    #: describes somebody. Replaced a ``professional_registrations`` JSON
    #: column, now dropped.
    registrations: Mapped[list[ProfessionalRegistration]] = relationship(
        back_populates="user",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    #: Every change to ``marketing_emails``, oldest first. Not loaded with
    #: the user: only the marketing module reads it. The cascade is here
    #: as well as on the foreign key, and without ``passive_deletes``, so
    #: the ORM deletes the rows itself. Leaving it to the database would
    #: leave them behind under SQLite, which does not enforce the key in
    #: the unit tests.
    marketing_preference_changes: Mapped[list[MarketingPreferenceChange]] = (
        relationship(
            order_by="MarketingPreferenceChange.id",
            cascade="all, delete-orphan",
        )
    )

    def __init__(self, **kwargs: Any) -> None:
        """Create a user, holding what their base profession grants.

        The profession is a starting point, not a template read on every
        request: its competencies are written as ``profession`` rows here,
        once, and from then on only the rows count. Seeding in the
        constructor rather than in each route is what makes it true of every
        way a user comes to exist - the admin routes, self-registration, an
        accepted invite, the command-line scripts and the seed data alike.
        A route that removes some of those competencies at creation closes
        the rows straight after, which records honestly that the profession
        gave them and an administrator took them away.
        """
        super().__init__(**kwargs)
        if self.base_profession is None:
            self.base_profession = "patient"

        now = datetime.now(UTC)

        for competency_id in get_profession_base_competencies(
            self.base_profession
        ):
            self.competency_grants.append(
                UserCompetency(
                    competency_id=competency_id,
                    starts_on=now,
                    source="profession",
                )
            )

    @property
    def current_registrations(self) -> list[ProfessionalRegistration]:
        """The registrations this person holds now, oldest declared first.

        Current means no end, or an end still in the future. A closed row
        records a number they once held and no longer do.
        """
        now = datetime.now(UTC)

        return sorted(
            (row for row in self.registrations if row.is_current(now)),
            key=lambda row: (row.authority, row.number),
        )

    def _current_grant_ids(self) -> list[str]:
        """Competency ids with a current grant row, sorted."""
        now = datetime.now(UTC)

        return sorted(
            {
                row.competency_id
                for row in self.competency_grants
                if row.is_current(now)
            }
        )

    @property
    def additional_competency_ids(self) -> list[str]:
        """What this person holds that their profession does not grant.

        Their current grant rows, less the profession's template as it
        stands in ``shared/base-professions.yaml`` now. A comparison, worked
        out when asked, so the edit page can show where somebody differs
        from their profession.
        """
        template = set(get_profession_base_competencies(self.base_profession))

        return [
            competency_id
            for competency_id in self._current_grant_ids()
            if competency_id not in template
        ]

    @property
    def removed_competency_ids(self) -> list[str]:
        """What their profession grants that this person does not hold.

        The profession's template as it stands now, less their current
        grant rows. After the template gains a competency, it appears here
        for everybody who already had the profession, because none of them
        was given it. Nobody need have removed anything.
        """
        held = set(self._current_grant_ids())

        return sorted(
            set(get_profession_base_competencies(self.base_profession)) - held
        )

    def get_final_competencies(self) -> list[str]:
        """Compute final competencies for this user.

        Their current grant rows, and nothing else. The profession is not
        consulted: it seeded rows when they were given it, so an edit to
        ``shared/base-professions.yaml`` changes only people given the
        profession afterwards. A grant whose ``ends_on`` has passed is not
        held, which is how ``passport_write`` lapses.

        Returns:
            List of competency IDs this user has.
        """
        return self._current_grant_ids()


class PatientMetadata(Base):
    """Application-specific metadata for patients.

    This table stores metadata about patients that is specific to the Quill Medical
    application, separate from clinical data stored in FHIR. The patient_id field
    links to the FHIR Patient resource ID.

    Attributes:
        id: Primary key.
        patient_id: FHIR Patient resource ID (unique).
        is_active: Whether the patient is active in the system.
                   Deactivated patients are hidden from clinical views but
                   visible in admin pages.
    """

    __tablename__ = "patient_metadata"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )


org_unit_patient_member = Table(
    "org_unit_patient_member",
    Base.metadata,
    Column("org_unit_id", ForeignKey("org_unit.id"), primary_key=True),
    Column("patient_id", String(255), primary_key=True),
)
"""Association table: which patients an org_unit is responsible for.

The org_unit is an organisation's own row in the tree. Whether a patient
list may ever hang below a root is a product decision rather than a
schema one; nothing stops it here.
"""


class OrgUnitFeature(Base):
    """Feature flag for an organisation.

    Row existence = feature is enabled. Deleting the row disables the
    feature. No separate ``enabled`` boolean - avoids ambiguity between
    "row exists but disabled" and "row absent".

    Attributes:
        id: Primary key.
        org_unit_id: FK to the org_unit the feature is enabled at, which is
            an organisation's own row in the tree. Nullable in the column
            type only: the check constraint requires it, which is how a
            required column is added to a populated table without a
            server default that would make no sense for an id.
        feature_key: Feature identifier (e.g. "epr", "teaching").
        enabled_at: When the feature was enabled.
        enabled_by: FK to the user who enabled it.
    """

    __tablename__ = "org_unit_feature"
    __table_args__ = (
        UniqueConstraint(
            "org_unit_id",
            "feature_key",
            name="uq_org_unit_feature",
        ),
        CheckConstraint(
            "org_unit_id IS NOT NULL",
            name="ck_org_unit_feature_place_required",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_unit_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("org_unit.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    feature_key: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )
    enabled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    enabled_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    org_unit: Mapped[OrgUnit | None] = relationship()
    enabled_by_user: Mapped[User | None] = relationship(
        foreign_keys=[enabled_by],
        lazy="joined",
    )


message_org_unit = Table(
    "message_org_unit",
    Base.metadata,
    Column(
        "conversation_id",
        ForeignKey("conversations.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "org_unit_id",
        ForeignKey("org_unit.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)
"""Association table linking conversations to org_units.

The org_unit is an organisation's own row in the tree. The column was
renamed rather than repointed in silence: it holds a different number
than it used to, and a call site that had not been moved across would
otherwise have matched a different org_unit without saying so.
"""


class ExternalPatientAccess(Base):
    """Per-patient access grant for external HCPs and patient advocates.

    Links an external user (external_hcp or patient_advocate) to a specific
    patient they have been granted access to. Access is granted via invite
    and can only be revoked by an admin.

    Attributes:
        id: Primary key.
        user_id: FK to the external user.
        patient_id: FHIR Patient resource ID.
        granted_by_user_id: FK to the user (patient or admin) who granted access.
        granted_at: When access was granted.
        revoked_at: When access was revoked (nullable; null = active).
        access_level: Access granularity (default "full").
    """

    __tablename__ = "external_patient_access"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "patient_id", name="uq_external_user_patient"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[str] = mapped_column(
        String(255), nullable=False, index=True
    )
    granted_by_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    access_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default="full"
    )

    user: Mapped[User] = relationship(foreign_keys=[user_id], lazy="joined")
    granted_by: Mapped[User] = relationship(
        foreign_keys=[granted_by_user_id], lazy="joined"
    )


class Conversation(Base):
    """Messaging thread about a patient.

    Each conversation belongs to exactly one patient (identified by FHIR
    patient UUID). Staff and patients are added as participants.
    Thread metadata (status, subject) lives here; message content is the
    source of truth in FHIR Communication resources and projected into
    the ``Message`` table for fast reads.

    Attributes:
        id: Primary key.
        fhir_conversation_id: UUID used in FHIR extensions to group
            Communication resources into a thread.
        patient_id: FHIR Patient resource UUID this thread is about.
        subject: Optional human-readable thread topic.
        status: Conversation lifecycle state.
        created_at: When the conversation was started.
        updated_at: When the last activity occurred.
        participants: Joined participants (via ConversationParticipant).
        messages: Messages in this thread (via Message).
    """

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fhir_conversation_id: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    patient_id: Mapped[str] = mapped_column(
        String(255), index=True, nullable=False
    )
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="new"
    )
    include_patient_as_participant: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    participants: Mapped[list[ConversationParticipant]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
    )
    # The org_units a conversation belongs to: an organisation's own row in
    # the tree. Named ``org_units`` rather than ``organisations`` because the
    # rows hold an org_unit id now, and a name that still said organisation
    # would be a set of numbers that do not mean what the name says.
    places: Mapped[list[OrgUnit]] = relationship(
        secondary=message_org_unit,
    )


class ConversationParticipant(Base):
    """Records a user's membership in a conversation.

    Attributes:
        id: Primary key.
        conversation_id: FK to conversation.
        user_id: FK to users table.
        role: How the user joined (initiator / participant / tagged).
        joined_at: When the user was added.
        last_read_at: Timestamp of the last time the user viewed the
            conversation - used to calculate unread counts.
    """

    __tablename__ = "conversation_participants"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "user_id", name="uq_conv_participant"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default="participant"
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    last_read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    conversation: Mapped[Conversation] = relationship(
        back_populates="participants"
    )
    user: Mapped[User] = relationship(lazy="joined")


class Message(Base):
    """SQL projection of a FHIR Communication resource.

    Each row mirrors a Communication stored in HAPI FHIR. The FHIR
    resource is the source of truth; this table provides fast SQL queries
    for threading, unread counts, and search.

    Messages are append-only: no editing or deletion.  Corrections are
    handled via the ``amends_id`` self-referential FK (amendment model).
    Redaction fields are placeholders for a future two-person sign-off
    workflow.

    Attributes:
        id: Primary key.
        fhir_communication_id: FHIR resource ID (unique).
        conversation_id: FK to conversations table.
        sender_id: FK to users table.
        body: Message text (markdown supported).
        amends_id: Self-FK to the message this one corrects (nullable).
        redacted_at: Future - when the message was redacted.
        redacted_by_id: Future - FK to user who performed redaction.
        created_at: Immutable creation timestamp.
    """

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fhir_communication_id: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    conversation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("conversations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sender_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(String, nullable=False)
    amends_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("messages.id"), nullable=True
    )
    redacted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    redacted_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    conversation: Mapped[Conversation] = relationship(
        back_populates="messages"
    )
    sender: Mapped[User] = relationship(
        foreign_keys=[sender_id], lazy="joined"
    )
    amended_message: Mapped[Message | None] = relationship(
        remote_side="Message.id",
        foreign_keys=[amends_id],
    )


class PushSubscription(Base):
    """Web Push notification subscription.

    Stores browser push subscription details so notifications survive
    container restarts and deployments.

    Attributes:
        id: Primary key.
        user_id: FK to User who subscribed.
        endpoint: Push service endpoint URL (browser-specific).
        keys_p256dh: Public key for message encryption (Base64).
        keys_auth: Authentication secret for message encryption (Base64).
        created_at: When the subscription was registered.
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        UniqueConstraint("user_id", "endpoint", name="uq_push_user_endpoint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    endpoint: Mapped[str] = mapped_column(String, nullable=False)
    keys_p256dh: Mapped[str] = mapped_column(String, nullable=False)
    keys_auth: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    user: Mapped[User] = relationship(foreign_keys=[user_id])

    # ------------------------------------------------------------------
    # Sites
    # ------------------------------------------------------------------


# In what capacity someone is at an org_unit, whether that org_unit is an
# organisation or a site. Deliberately open-ended: more are expected -
# volunteer, contractor, honorary, visiting - so this is a string validated
# against a list in code rather than a database enum, which would need a
# migration to extend. A free string is not the alternative; that repeats the
# mistake competency ids made.
#
# **One list, not one per table.** An organisation and a site are different
# org_units, but a trainee is the same kind of member at either. Two lists would
# be two meanings of one word waiting to drift apart, which is exactly what
# `site_staff_member.role` did.
#
# **Not a ranking, and never a permission check.** A trainee on placement and
# a substantive staff member are different relationships to an org_unit, not rungs
# of a ladder. What someone may *do* there is a practising competency; if a
# rule ever needs "contractors cannot do X", that belongs there, not here, or
# this column becomes the access-control-shaped field its predecessor was.
#: What a person is to Quill itself, as opposed to at an org_unit.
#:
#: Two values, not a ladder. ``superadmin`` operates the platform;
#: ``standard`` is everyone else, and says nothing about what they may do -
#: that is competencies, and where they may do it is membership. The
#: previous column ranked four values, which invited the reading that
#: ``superadmin`` subsumes clinical access. It does not.
#:
#: ``standard`` rather than ``member``: membership already means belonging
#: to an organisation or a site, with its own tables and its own capacity
#: column. Reusing the word here would have put two unrelated ideas behind
#: one term, which is the mistake this column exists to undo.
#: Where a change to somebody's marketing preference came from.
#: ``registration``, ``invite`` and ``settings`` are pages the person
#: answered on: registering themselves, first setting a password on an
#: account somebody made for them, and the Settings switch.
#: ``unsubscribe_link`` is the link in a newsletter Quill sends, which
#: opens Quill's own page or is pressed for the person by their mailbox.
#: ``mailing_list`` is an answer carried across from the mailing list of
#: people with no account, when one of them is found to hold an account.
#: ``bounce`` and ``complaint`` are Amazon's word that an address no
#: longer works, or that its owner reported a newsletter as spam.
#: ``resend`` is the mailing service telling Quill, after an unsubscribe
#: link in an email it sent; kept while rows written with it exist.
#: Validated in code, as ``PLATFORM_ROLES`` is, so a new source needs no
#: migration.
MARKETING_PREFERENCE_SOURCES: tuple[str, ...] = (
    "registration",
    "invite",
    "settings",
    "unsubscribe_link",
    "mailing_list",
    "bounce",
    "complaint",
    "resend",
)


def validate_marketing_preference_source(value: str) -> str:
    """Return the source unchanged, or raise naming the known ones.

    Args:
        value: The source to check.

    Returns:
        The same value.

    Raises:
        ValueError: If it is not a known source.
    """
    if value not in MARKETING_PREFERENCE_SOURCES:
        raise ValueError(
            f"Unknown marketing preference source: {value}. Known sources "
            "are " + ", ".join(MARKETING_PREFERENCE_SOURCES) + "."
        )

    return value


class MarketingPreferenceChange(Base):
    """One change to whether somebody is sent news and updates.

    The evidence behind ``User.marketing_emails``: what the person was
    shown, what they chose and when. One row per change, never updated,
    so "what did they agree to in March?" is answered by a row. The column
    on the user is only the latest of them.

    A table, not a list on the user, because each entry needs its own
    date, source and wording.

    Attributes:
        id: Primary key.
        user_id: The person. Their rows go when they do.
        wants_marketing: The answer after this change.
        source: Where the change came from, one of
            ``MARKETING_PREFERENCE_SOURCES``.
        wording_version: Which wording of the question they answered. Null
            when no page asked: Resend told Quill.
        created_at: When.
    """

    __tablename__ = "marketing_preference_change"
    __table_args__ = (Index("ix_marketing_preference_change_user", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    wants_marketing: Mapped[bool] = mapped_column(Boolean, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    wording_version: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    @validates("source")
    def _source_is_known(self, _key: str, value: str) -> str:
        """Reject a source that is not in ``MARKETING_PREFERENCE_SOURCES``."""
        return validate_marketing_preference_source(value)


class NewsletterSubscriber(Base):
    """Somebody on the mailing list who has no Quill account.

    Not a user: they did not register, cannot log in, and hold nothing
    in Quill but a wish to be sent news, or not to be. Kept apart from
    ``users`` so that a list of people who signed up for a newsletter is
    never mistaken for a list of accounts.

    Somebody who unsubscribes stays, with ``subscribed`` off, so the
    refusal is held and a later import cannot subscribe them again.

    Attributes:
        id: Primary key.
        email: Their address, held lower case and unique.
        name: Their name, where one came with the address.
        subscribed: Whether they are sent newsletters.
        unsubscribed_at: When they last unsubscribed. Null if they never
            have, or have since subscribed again.
        created_at: When the row was made.
    """

    __tablename__ = "newsletter_subscriber"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False
    )
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subscribed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    unsubscribed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    @validates("email")
    def _email_is_lower_case(self, _key: str, value: str) -> str:
        """Hold the address as Quill holds every address."""
        return normalise_email(value)


class NewsletterSend(Base):
    """One newsletter sent to one person.

    Written as each email leaves, so a send that stops half way can be
    run again and reaches only the people it missed. A newsletter cannot
    be unsent, and without this a second run would email the first half
    twice.

    A table, not a list on the campaign, because each row is a
    relationship between a person and a campaign with its own date, and
    "who was sent this?" and "what was this person sent?" are both asked.

    The person is an account holder or a mailing-list subscriber, and
    exactly one of the two columns says which.

    Attributes:
        id: Primary key.
        campaign: The campaign's name: its template's file name under
            ``app/email/templates/campaigns/``, less the ending.
        user_id: The account holder it was sent to, if it was one. Their
            rows go when they do.
        subscriber_id: The subscriber it was sent to, if it was one.
            Their rows go when they do.
        sent_at: When the mail provider accepted it.
    """

    __tablename__ = "newsletter_send"
    __table_args__ = (
        UniqueConstraint(
            "campaign", "user_id", name="uq_newsletter_send_campaign_user"
        ),
        UniqueConstraint(
            "campaign",
            "subscriber_id",
            name="uq_newsletter_send_campaign_subscriber",
        ),
        CheckConstraint(
            "(user_id IS NULL) <> (subscriber_id IS NULL)",
            name="ck_newsletter_send_one_recipient",
        ),
        Index("ix_newsletter_send_user", "user_id"),
        Index("ix_newsletter_send_subscriber", "subscriber_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign: Mapped[str] = mapped_column(String(100), nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    subscriber_id: Mapped[int | None] = mapped_column(
        ForeignKey("newsletter_subscriber.id", ondelete="CASCADE"),
        nullable=True,
    )
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )


def normalise_email(value: str) -> str:
    """Return an email address as Quill holds it: trimmed and lower case.

    Every address is held in lower case, whoever typed it and wherever.
    The part before the ``@`` may be case-sensitive by the letter of the
    standard, but no mail provider anybody uses treats it so, and people
    do not remember which letters they capitalised: somebody who
    registered as ``Jane.Smith@nhs.net`` and later asked for a new
    verification link as ``jane.smith@nhs.net`` was told one had been
    sent, and never received it.

    ``User`` calls this on every write to ``email``, so no route, script
    or seed can store capitals. A route that looks somebody up by an
    address it was given must call it too, or it compares what was typed
    against a column that is always lower case.

    Args:
        value: The address as it was typed or received.

    Returns:
        str: The address with surrounding space removed, in lower case.
    """
    return value.strip().lower()


PLATFORM_ROLES: tuple[str, ...] = ("standard", "superadmin")


def validate_platform_role(value: str) -> str:
    """Return the platform role unchanged, or raise naming the known ones.

    Validated in code rather than as a database enum, so adding a value
    needs no migration - the same choice ``MEMBER_CAPACITIES`` made, and
    for the same reason.

    Args:
        value: The platform role to check.

    Returns:
        The same value.

    Raises:
        ValueError: If it is not a known platform role.
    """
    if value not in PLATFORM_ROLES:
        raise ValueError(
            f"Unknown platform role: {value}. Known roles are "
            + ", ".join(PLATFORM_ROLES)
            + "."
        )

    return value

    #: What relationship a person has to an org_unit. Never a ranking and never a
    #: permission check: what somebody may do comes from their competencies,
    #: and this says only how they come to be here at all.
    #:
    #: ``external`` is for somebody who belongs to another org_unit entirely and
    #: is here for one purpose - a consultant from another trust invited to
    #: sign off a trainee's competency. It has to be its own word rather than
    #: reusing ``staff``: ``staff`` carries a live behavioural check, letting
    #: a member self-join a conversation in ``messaging.py``, and a visiting
    #: assessor should not gain that.
    #:
    #: ``patient`` is added alongside because the membership plan already
    #: anticipates it. What it means in business logic is settled there, not
    #: here - this only reserves the word so the two plans cannot each invent
    #: a different one.


MEMBER_CAPACITIES: tuple[str, ...] = (
    "staff",
    "trainee",
    "external",
    "patient",
)

# Kept as the name the site code already uses.
SITE_CAPACITIES: tuple[str, ...] = MEMBER_CAPACITIES


def validate_member_capacity(value: str) -> str:
    """Return the capacity unchanged, or raise naming the known ones.

    Args:
        value: The capacity to check.

    Returns:
        The same value.

    Raises:
        ValueError: If it is not a known capacity.
    """
    if value not in MEMBER_CAPACITIES:
        raise ValueError(
            f"Unknown member capacity: {value}. Known capacities are "
            + ", ".join(MEMBER_CAPACITIES)
            + "."
        )

    return value


org_unit_member = Table(
    "org_unit_member",
    Base.metadata,
    Column(
        "org_unit_id",
        ForeignKey("org_unit.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "user_id",
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    # Least privilege, carried across from the organisation membership
    # table as the two merged. An insert that forgets to say gets the narrower
    # capacity, not the wider one: a row wrongly marked trainee loses
    # access and someone complains; a row wrongly marked staff keeps
    # access nobody notices, which is the failure that does not announce
    # itself. This table had no default at all, so the merge would have
    # quietly lost that behaviour.
    Column("capacity", String(50), nullable=False, server_default="trainee"),
)
"""Association table: who is at an org_unit, and in what capacity.

Keyed on an org_unit in the tree, so a membership at an organisation is a row
against that organisation's own row - the root - and a membership at a
ward is a row against the ward. One table for both, because a trainee is
the same kind of member at either, and two tables were two meanings of
one word waiting to drift apart.

Named for membership rather than staff because a third of its rows were
never staff: ``register``, the public self-registration route, inserts
teaching delegates, who are not employed by the org_unit.

Membership answers *where is this person*. What they may do there is a
practising competency, and who holds a post is a ``Position`` - clinical
lead among them, which is why ``clinical_lead`` is no longer a capacity.
"""


class OrgUnit(Base):
    """Physical or virtual location within the healthcare system.

    Sites form a self-referential hierarchy (organisation > hospital >
    building > ward > room). Each sits beneath exactly one parent, and can
    serve both teaching (clinical lead governance) and clinical (EPR/trust)
    use cases.

    **One owner, not many.** A site used to be linked to any number of
    organisations, which left three questions with no single answer: whose
    features apply here, who the clinical lead is, and which admins may edit
    it. Ownership is now the parent column alone, and a relationship that is
    not ownership - a medical school teaching on a trust's wards - becomes a
    typed link rather than a second owner.

    **Organisations are rows in this table too**, carrying
    ``type = "organisation"`` and no parent. What a row is comes from its
    type and never from its position, so a body sitting above today's
    organisations would need no schema change. The accountable organisation
    for any org_unit is found by walking up to the root; see
    ``app/org_units/tree.py``.

    Attributes:
        id: Primary key.
        name: Site name (e.g. "Faroff Hospital").
        type: Site type (hospital, building, ward, room, clinic,
            department, virtual).
        parent_id: FK to parent site (nullable for top-level sites).
        location: Optional free-text address or description.
        created_at: Timestamp when site was created.
        updated_at: Timestamp when site was last updated.
    """

    __tablename__ = "org_unit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("org_unit.id", ondelete="SET NULL"),
        nullable=True,
        # Every walk up or down the tree goes through this column, and
        # scoping now walks it on every admin request. Only the name
        # column was indexed, so a walk scanned the whole table.
        index=True,
    )
    location: Mapped[str | None] = mapped_column(String(500), nullable=True)
    #: How many months this organisation's training records are kept
    #: after an account closes, before the nightly retention run lists
    #: them for a decision. None means they are never listed. On the
    #: org_unit and not on its teaching settings, so that it can be set
    #: for any organisation, whether or not it teaches.
    records_kept_months_after_closure: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    #: The number this org_unit's media objects are filed under in the
    #: bucket, when it is not the org_unit's own id.
    #:
    #: Media lives at ``{prefix}/{module}/{asset}`` and the signed
    #: cookie covers that path, so every object of one module at one
    #: organisation has to share a prefix - a second number for the same
    #: organisation would need a second cookie nobody issues. The prefix
    #: in use was the organisation's own id, which is going, so it is
    #: recorded here instead of being derived from a table that will not
    #: be there.
    #:
    #: Null for an org_unit created since, which files under its own id.
    #: Read through :func:`app.organisations.media_prefix_of` rather than
    #: directly, so the fallback is in one org_unit.
    media_prefix_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    parent: Mapped[OrgUnit | None] = relationship(
        remote_side="OrgUnit.id",
        foreign_keys=[parent_id],
    )


class OrgUnitLink(Base):
    """A relationship between two org_units that is not ownership.

    Ownership is the parent column: one parent each, no cycles, and one
    answer to who is accountable. A medical school teaching on a trust's
    wards is a real relationship and not ownership, so it lives here
    rather than becoming a second parent and splitting every governance
    question into two answers.

    Plays the part ``OrganizationAffiliation`` plays in FHIR and the
    relationship codes play in NHS ODS. **A link confers no membership and
    no admin rights.** What a relation may confer is declared beside it in
    ``app/org_units/relations.py``, so a route asks the relation rather
    than matching on its name.

    Both ends point at ``org_unit``, the one table the tree lives in.
    Organisations are rows there too, so a school-to-trust link is
    expressible without this table changing.

    **Direction matters.** ``teaches_at`` from a school to a trust is not
    the same fact as the reverse, so the pair is ordered and the same two
    org_units may hold a link each way.

    Attributes:
        id: Primary key.
        source_id: The org_unit the relationship is *from*.
        target_id: The org_unit the relationship is *to*.
        relation: A relation id from ``app/org_units/relations.py``.
        created_by: Who recorded the link. Null once that user is deleted,
            so the fact that somebody recorded it outlives the person.
        created_at: When the link was recorded.
    """

    __tablename__ = "org_unit_link"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "target_id",
            "relation",
            name="uq_org_unit_link_triple",
        ),
        CheckConstraint(
            "source_id <> target_id",
            name="ck_org_unit_link_not_self",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("org_unit.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("org_unit.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    relation: Mapped[str] = mapped_column(String(50), nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    @validates("relation")
    def _relation_known(self, _key: str, value: str) -> str:
        """Refuse a relation the code does not define.

        The list is in code rather than a database enum so it can grow
        without a migration, which means the model is the only org_unit that
        can refuse an unknown value before it is stored.
        """
        return validate_org_unit_relation(value)

        # ------------------------------------------------------------------
        # Every organisation is a row in the tree as well
        # ------------------------------------------------------------------
        #
        # An organisation is the root of its own tree: the row every org_unit beneath
        # it walks up to, and the thing that answers "who is accountable here". An
        # organisation without one is invisible to the whole permission system -
        # its sites reach no root, so nobody can administer them and nothing can be
        # scoped to them.
        #
        # That is exactly the failure the plan warns about, so the invariant is
        # held by the mapper rather than by remembering to call something. The two
        # tables become one when the merge finishes, at which point this goes: a
        # row cannot fail to be itself.


@event.listens_for(OrgUnit, "before_delete")
def _clear_what_hangs_off_an_org_unit(
    _mapper: Mapper[OrgUnit],
    connection: Connection,
    target: OrgUnit,
) -> None:
    """Take everything that hangs off an org_unit away with it.

    Its members, its features, its patient list, its conversations, who
    may practise there, the posts it holds and the links it made.

    The org_units beneath it are detached rather than deleted, which is
    what deleting an organisation did before the tree existed. The
    delete route refuses an org_unit that still has children, so this is the
    net rather than the rule.

    All of it is written out rather than left to the foreign keys, which
    would do the same job in Postgres. The unit-test database does not
    enforce foreign keys, so leaving it to the database would make the
    behaviour true only in production, which is the half of a delete
    nobody notices is missing.

    This was a listener on ``Organisation`` until that table went. It
    already did its work through the org_unit the organisation stood for,
    so moving it here asks the same of the row that actually holds the
    rest.
    """
    org_unit_id = target.id

    connection.execute(
        update(OrgUnit)
        .where(OrgUnit.parent_id == org_unit_id)
        .values(parent_id=None)
    )
    for table in (
        org_unit_member,
        org_unit_patient_member,
        message_org_unit,
    ):
        connection.execute(
            table.delete().where(table.c.org_unit_id == org_unit_id)
        )
    connection.execute(
        delete(OrgUnitFeature).where(OrgUnitFeature.org_unit_id == org_unit_id)
    )
    connection.execute(
        delete(PractisingCompetency).where(
            PractisingCompetency.org_unit_id == org_unit_id
        )
    )
    connection.execute(
        delete(Position).where(Position.org_unit_id == org_unit_id)
    )
    connection.execute(
        delete(OrgUnitLink).where(
            (OrgUnitLink.source_id == org_unit_id)
            | (OrgUnitLink.target_id == org_unit_id)
        )
    )


class PractisingCompetency(Base):
    """Whether a person may practise a competency at certain org_unit.

    Named as the question it answers: can this person practise this
    competency here? Deliberately not a "grant" - the organisation does not
    confer the competency. That is held by the person, earned through
    training and sign-off. A row here only records that they are authorised
    to exercise it at this org_unit.

    Healthcare draws the same line as credentialing versus privileging:
    verifying what someone is qualified for, then authorising specific work
    at a specific site. A person's *ceiling* stays on the user, resolved by
    ``get_final_competencies`` from base profession plus additions minus
    removals. This table is the second half.

    A row means authorised. There is no boolean: absence is the unauthorised
    state, so practice cannot be silently withdrawn without removing the row
    that says who authorised it.

    **One org_unit column, and it is required**, enforced by
    ``ck_practising_competency_place_required``. It used to be a pair of
    columns with exactly one of them set, because organisations and sites
    were different tables. They are one table now, so the pair, the check
    that policed it and the two partial unique indexes it forced all go.

    The objection once raised against a shared "org_units" table - that it
    would need a row for every organisation and site forever, and a missed
    one makes that org_unit invisible to the whole permission system - does
    not apply: every org_unit is a row by construction, because there is
    nowhere else for it to be.

    Nothing is inherited. A row at an organisation says nothing about its
    wards, and one at a ward says nothing about its organisation - so a ward
    manager can administer their ward without trust-wide authority, and "why
    could this person do that?" is answered by one row rather than by
    replaying a hierarchy.

    Attributes:
        id: Primary key.
        user_id: The person.
        org_unit_id: The org_unit. An organisation's org_unit is its own row in
            the tree. Nullable in the column type only: the check
            constraint requires it, which is how a required column is
            added to a populated table without a server default that would
            make no sense for an id.
        competency: A competency id from ``shared/competency-definitions/``.
        authorised_by: Who authorised practice here. Null once that user is
            deleted, so the fact it was authorised outlives the person who
            did it.
        authorised_at: When practice here was authorised.
    """

    __tablename__ = "practising_competency"
    __table_args__ = (
        CheckConstraint(
            "org_unit_id IS NOT NULL",
            name="ck_practising_competency_place_required",
        ),
        # One ordinary unique constraint now that there is one org_unit
        # column. It used to be two partial unique indexes, because one of
        # the two org_unit columns was always NULL and SQL treats NULLs as
        # distinct, so a constraint over all of them never fired.
        UniqueConstraint(
            "user_id",
            "org_unit_id",
            "competency",
            name="uq_practising_competency_org_unit",
        ),
        # Both directions the resolver asks: what may this person practise
        # here, and who here may practise this.
        Index(
            "ix_practising_competency_org_unit",
            "org_unit_id",
            "competency",
        ),
        Index("ix_practising_competency_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    org_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("org_unit.id", ondelete="CASCADE"), nullable=True
    )
    competency: Mapped[str] = mapped_column(String(100), nullable=False)
    authorised_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    authorised_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    @validates("competency")
    def _competency_exists(self, _key: str, value: str) -> str:
        """Reject a competency id that is not in the catalogue.

        No foreign key can do this: the catalogue is
        ``shared/competency-definitions/``, deliberately kept out of the database
        because it is code-generated into the frontend's types. So the check
        lives on the attribute instead, covering every path that writes a
        row rather than one endpoint's schema.
        """
        validate_competency_ids([value])

        return value

        # The positions the application itself reasons about. A free string would
        # repeat the competency-id mistake - a bare value nothing validates - and a
        # YAML catalogue is not earned yet at this size. Display names live on the
        # row, so an organisation can call its clinical lead something else without
        # the code losing track of what the post is.


#: How a ``user_competency`` row came to exist. Checked in code rather than
#: by a database enum or check constraint, so a new way of granting needs no
#: migration - the choice ``validate_org_unit_type`` made for org unit types.
COMPETENCY_GRANT_SOURCES: tuple[str, ...] = (
    # A holder of `manage_users`, through the user editor or by adding
    # somebody to an org_unit.
    "admin",
    # An operator editing their own competencies.
    "operator",
    # The command-line scripts that create the first superadmin, where
    # nobody is signed in to be `granted_by`.
    "bootstrap",
    # Seeded from the person's base profession when they were given it, so
    # what they hold no longer depends on the profession's template.
    "profession",
    # A term of `passport_write` paid for by an organisation, or bought by
    # the person. The two values the retired `passport_write_entitlement`
    # table used.
    "organisation",
    "individual",
    # A passport holder asked this existing account to sign off one of
    # their competencies, which is what lets it open the request. Someone
    # new to Quill gets the same by accepting the invitation, as the
    # `passport_external_assessor` profession.
    "sign_off_request",
    # Copied from the JSON columns and the entitlement table when this
    # table was introduced.
    "migrated",
)


class UserCompetency(Base):
    """One grant, or one removal, of a competency to one person.

    Replaced ``User.additional_competencies`` and
    ``User.removed_competencies``, two JSON lists of ids that could say
    nothing about an entry beyond its name: not when it started, not when
    it ends, not who made it. See
    ``docs/docs/plans/2026-09-23-user-competency-table-plan.md``.

    **Every row is a grant.** Not holding a competency is having no
    current row for it, so taking one away closes its row. There were once
    removal rows as well, marked by a ``granted`` column, while the base
    profession was added to everybody's rows on every request; they and
    the column went once the profession only seeded rows.

    **No foreign key on ``competency_id``.** The catalogue is
    ``shared/competency-definitions/``, not a table, and a retired
    competency has to stay readable on the rows that name it - the position
    ``PassportSignOffRequest.competency_id`` takes for the same reason.
    Validation happens at the write boundary, in the request schemas.

    **No unique constraint on the person and competency.** Somebody may
    hold ``passport_write`` from their trust and from a subscription of
    their own at once, with different end dates, and losing one must not
    end the other. The question asked is whether *any* row is current.

    **Rows are inserted or closed, never deleted.** Taking a competency
    away sets ``ends_on``, so what somebody could do last year stays
    answerable.

    Attributes:
        id: Primary key.
        user_id: The person.
        competency_id: A competency id from
            ``shared/competency-definitions/``.
        starts_on: When it took effect. Null on rows copied from the JSON
            lists, which never recorded it.
        ends_on: When it stops, or stopped. Null for a grant with no end.
        source: How it came to exist, one of ``COMPETENCY_GRANT_SOURCES``.
        org_unit_id: The org_unit it was granted through, where there was
            one. Null once that org_unit is deleted.
        granted_by: Who made it. Null for a migrated or scripted row, and
            once that user is deleted.
        created_at: When the row was written.
    """

    __tablename__ = "user_competency"
    __table_args__ = (
        CheckConstraint(
            "ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on",
            name="ck_user_competency_ends_after_start",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    competency_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )
    starts_on: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ends_on: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    org_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("org_unit.id", ondelete="SET NULL"), nullable=True
    )
    granted_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    user: Mapped[User] = relationship(
        foreign_keys=[user_id], back_populates="competency_grants"
    )

    def is_current(self, now: datetime) -> bool:
        """Whether this row is still in force at ``now``.

        Current means no end, or an end still in the future. SQLite hands
        back naive datetimes where Postgres hands back aware ones, so a
        naive value is read as UTC, which is what every writer stores.

        Args:
            now: An aware datetime to check against.

        Returns:
            True while the row is in force.
        """
        if self.ends_on is None:
            return True

        ends_on = self.ends_on

        if ends_on.tzinfo is None:
            ends_on = ends_on.replace(tzinfo=UTC)

        return ends_on > now

    @validates("source")
    def _source_known(self, _key: str, value: str) -> str:
        """Reject a source outside ``COMPETENCY_GRANT_SOURCES``."""
        if value not in COMPETENCY_GRANT_SOURCES:
            raise ValueError(
                f"Unknown competency grant source: {value}. Known sources "
                "are " + ", ".join(COMPETENCY_GRANT_SOURCES) + "."
            )

        return value


class ProfessionalRegistration(Base):
    """One registration a person has declared with a professional body.

    Replaced ``User.professional_registrations``, a JSON object of body to
    number with nowhere to record when it was declared or when it lapsed.
    See ``docs/docs/plans/2026-09-23-professional-registrations-plan.md``.

    **Rows are never edited in place.** A changed number is a new row and
    the old one is closed by setting ``ends_on``, so a row always means the
    registration it was written as.

    **Declared, not checked.** Quill queries no register, and records
    nothing claiming that somebody did.

    Attributes:
        id: Primary key.
        user_id: The person.
        authority: The registering body, one of the default jurisdiction's
            in ``shared/jurisdiction-config.yaml``, such as ``GMC``.
        number: The registration number, as the person gave it.
        declared_at: When they declared it to Quill.
        ends_on: When it stopped being theirs, or None while it is.
        created_at: When the row was written.
    """

    __tablename__ = "professional_registration"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    authority: Mapped[str] = mapped_column(String(50), nullable=False)
    number: Mapped[str] = mapped_column(String(50), nullable=False)
    declared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    ends_on: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    user: Mapped[User] = relationship(back_populates="registrations")

    def is_current(self, now: datetime) -> bool:
        """Whether this registration is still held at ``now``.

        A naive ``ends_on``, as SQLite hands back, is read as UTC.
        """
        if self.ends_on is None:
            return True

        ends_on = self.ends_on

        if ends_on.tzinfo is None:
            ends_on = ends_on.replace(tzinfo=UTC)

        return ends_on > now

    @validates("authority")
    def _authority_known(self, _key: str, value: str) -> str:
        """Reject a body the jurisdiction config does not list."""
        return validate_registration_authority(value)


POSITION_KINDS: tuple[str, ...] = (
    "clinical_lead",
    "caldicott_guardian",
    "clinical_safety_officer",
    "data_protection_officer",
)


class Position(Base):
    """A slot an org_unit has, which may be vacant.

    The test that separates this from a competency is **can it be vacant?**
    "This site has no clinical lead" is a real and actionable state; a
    competency nobody holds is simply absent, which is fine. One needs
    chasing, the other does not.

    A competency says what a person can do. A position says what the
    organisation is required to have, filled by name:

    - **Accountability.** After an incident, "who was the clinical lead?"
      needs one name, even if five people were eligible.
    - **Routing.** Escalations go to the post, not to everyone qualified.
    - **Statutory duty.** A Caldicott Guardian is something the organisation
      must have, not a fact about a person.

    Holding is recorded separately, in ``PositionHolding``, so the slot
    outlives whoever fills it and the post's history is queryable.

    **One org_unit column, and it is required**, matching
    ``PractisingCompetency`` and enforced the same way.

    Attributes:
        id: Primary key.
        org_unit_id: The org_unit. An organisation's org_unit is its own row in
            the tree.
        kind: One of ``POSITION_KINDS``.
        title: What this organisation calls it, for display.
        requires_competency: A competency the holder must have authorised at
            this org_unit, or None where the post needs no particular one.
        max_holders: How many people may hold it at once, or None for
            no limit. A fact about this org_unit - one site may job-share a post
            another treats as singular - so it lives here rather than on the
            kind.
    """

    __tablename__ = "position"
    __table_args__ = (
        CheckConstraint(
            "org_unit_id IS NOT NULL",
            name="ck_position_place_required",
        ),
        CheckConstraint(
            "max_holders IS NULL OR max_holders > 0",
            name="ck_position_max_holders_positive",
        ),
        UniqueConstraint(
            "org_unit_id",
            "kind",
            name="uq_position_org_unit_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("org_unit.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    requires_competency: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    max_holders: Mapped[int | None] = mapped_column(Integer, nullable=True)

    @validates("kind")
    def _kind_is_known(self, _key: str, value: str) -> str:
        """Reject a position kind the application does not reason about."""
        if value not in POSITION_KINDS:
            raise ValueError(
                f"Unknown position kind: {value}. Known kinds are "
                + ", ".join(POSITION_KINDS)
                + "."
            )

        return value

    @validates("requires_competency")
    def _competency_exists(self, _key: str, value: str | None) -> str | None:
        """Reject a competency id that is not in the catalogue."""
        if value is not None:
            validate_competency_ids([value])

        return value


class PositionHolding(Base):
    """Who holds a position, and for how long.

    Separate from ``Position`` so that a vacancy is a real state - a post
    with no current holding - rather than a missing row nobody can ask
    about. It also makes the post's history queryable: "who was Caldicott
    Guardian in March?" is a question about the slot over time, which a
    single holder column on the position could not answer.

    Attributes:
        id: Primary key.
        position_id: The post being held.
        user_id: The holder.
        started_on: When they took it up.
        ended_on: When they gave it up, or None while current.
        appointed_by: Who appointed them. Null once that user is deleted, so
            the fact an appointment was made outlives the person who made it.
    """

    __tablename__ = "position_holding"
    __table_args__ = (
        CheckConstraint(
            "ended_on IS NULL OR ended_on >= started_on",
            name="ck_position_holding_dates_ordered",
        ),
        Index("ix_position_holding_position", "position_id"),
        Index("ix_position_holding_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    position_id: Mapped[int] = mapped_column(
        ForeignKey("position.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    started_on: Mapped[date] = mapped_column(Date, nullable=False)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    appointed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


# ------------------------------------------------------------------
# Feedback
# ------------------------------------------------------------------


#: Where a piece of feedback has got to. A closed set, because each state
#: is a step in reading and closing a report rather than a label that grows:
#: a fifth one means rethinking the admin page, not extending a list.
#: What has been decided about one set of records past their period.
#: ``undecided`` is where every row starts and may stay.
RETENTION_DECISIONS: tuple[str, ...] = ("undecided", "deleted", "kept")

#: What a ``RetentionReview`` row asks about: somebody's training records
#: at one organisation, or the closed account itself.
RETENTION_SUBJECTS: tuple[str, ...] = ("records", "account")

#: Why an account marked to be emptied was not emptied by the nightly
#: run. ``failed``: an error while emptying, tried again each night.
#: ``opened_again`` and ``has_records``: left alone, because emptying it
#: would wipe somebody in use. Shown under "Exceptions" on the record
#: retention screen.
NOT_EMPTIED_REASONS: tuple[str, ...] = (
    "failed",
    "opened_again",
    "has_records",
)


class RetentionReview(Base):
    """Something of a closed account's, past the period it is kept for.

    Either one person's training records at one organisation, or the
    account itself once no records are left: ``subject`` says which.

    The nightly retention run deletes neither. It writes a row here and a
    person decides: delete, keep, or leave undecided. Neither can be
    undone once the backups have turned over, so a timer does not do it.

    **A row is never removed.** Once decided it is the record of what was
    done, by whom and why, and outlives the records it was about.

    **At most one undecided row for a person at an organisation, and
    one about their account**, each held by a partial unique index, so a
    run every night does not write the same question every night.

    **A row about an account that says deleted is a decision, not a
    deed.** The account is emptied by the nightly run that follows, which
    alone can move a passport's files to the archive.

    Attributes:
        subject: One of ``RETENTION_SUBJECTS``.
        user_id: Whose records, or whose account.
        org_unit_id: The organisation holding the records. Null for a
            row about an account, which belongs to no one place.
        closed_at: When their account was closed.
        due_on: When the period ended.
        attempts: How many attempts were found when the row was written.
        enrolments: How many enrolments were found then.
        decision: One of ``RETENTION_DECISIONS``.
        note: Why. Needed to keep, optional to delete.
        decided_by: Who decided. Null while undecided.
        decided_at: When. Null while undecided.
        ask_again_on: For a row that was kept, when to ask again.
        announced_at: When somebody was last told this row is waiting.
    """

    __tablename__ = "retention_review"
    __table_args__ = (
        CheckConstraint(
            "decision IN ("
            + ", ".join(f"'{d}'" for d in RETENTION_DECISIONS)
            + ")",
            name="ck_retention_review_decision",
        ),
        CheckConstraint(
            "subject IN ("
            + ", ".join(f"'{s}'" for s in RETENTION_SUBJECTS)
            + ")",
            name="ck_retention_review_subject",
        ),
        # Records are somewhere; an account is not.
        CheckConstraint(
            "(subject = 'records') = (org_unit_id IS NOT NULL)",
            name="ck_retention_review_records_have_a_place",
        ),
        # The predicate is given for both databases: without
        # ``sqlite_where`` the unit-test database would make this a full
        # unique index and refuse a second row once the first is decided.
        Index(
            "uq_retention_review_one_undecided",
            "user_id",
            "org_unit_id",
            unique=True,
            postgresql_where=text("decision = 'undecided'"),
            sqlite_where=text("decision = 'undecided'"),
        ),
        # Its own index: the one above compares the organisation, and no
        # two nulls are equal, so it would let any number of these in.
        Index(
            "uq_retention_review_one_undecided_account",
            "user_id",
            unique=True,
            postgresql_where=text(
                "decision = 'undecided' AND subject = 'account'"
            ),
            sqlite_where=text(
                "decision = 'undecided' AND subject = 'account'"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="records",
        server_default="records",
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    org_unit_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("org_unit.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    closed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    due_on: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    enrolments: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(
        String(20), nullable=False, default="undecided", index=True
    )
    note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    decided_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ask_again_on: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    announced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: When the nightly run last did not empty an account marked to be
    #: emptied, and why: one of ``NOT_EMPTIED_REASONS``. Null when it has
    #: not happened, and cleared when the account is emptied.
    not_emptied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    not_emptied_reason: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )
    #: For ``failed``, what went wrong, in words written for a reader
    #: and naming nobody. Never the text of an exception, which may hold
    #: data: only a refusal's own fixed words, or a general sentence.
    not_emptied_detail: Mapped[str | None] = mapped_column(
        String(200), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )


FEEDBACK_STATUSES: tuple[str, ...] = (
    "new",
    "acknowledged",
    "resolved",
    "wont_fix",
)

#: What the sender said it was about, when they said. Validated in the
#: request schema rather than the database, because the plan expects this
#: set to change once real submissions show which options earn a place.
FEEDBACK_CATEGORIES: tuple[str, ...] = (
    "broken",
    "inaccurate",
    "suggestion",
    "other",
)


class Feedback(Base):
    """One message a signed-in user sent about the application.

    A table rather than a log line, because the question asked of feedback
    is "what is still outstanding?", and a log line cannot be marked
    resolved. ``status`` is what makes this a workflow rather than a pile.

    **``message`` may contain patient data.** Somebody describing a bug
    pastes what they were looking at. It is stored as typed, since
    redacting prose destroys the report, so the controls are on who may
    read it and on never logging it. See
    ``docs/docs/plans/2026-09-20-user-feedback-plan.md``.

    Attributes:
        id: Primary key.
        user_id: Who sent it, from the session rather than the request
            body. Null once that user is deleted.
        category: One of ``FEEDBACK_CATEGORIES``, or None if not chosen.
        message: What they typed.
        route: The matched route pattern they were on, never a resolved
            URL.
        release: The frontend build they were running.
        viewport: Width by height, as ``390x844``.
        user_agent: The browser's user agent, bounded.
        breadcrumbs: The recent route changes, API calls and sign-in
            events, as the error reports carry them. A snapshot read back
            whole, which is why it is JSON rather than a table.
        error_name: The error just reported, when sent from the error
            boundary.
        error_code: That error's code, when it had one.
        status: One of ``FEEDBACK_STATUSES``.
        operator_comment: What an operator wrote back, shown to the sender
            beside the status. None until somebody writes one. It may
            quote the message, so it is never logged either.
        operator_comment_at: When the comment was last written or
            changed. None while there is none.
        comment_seen_at: When the sender last opened their feedback page.
            A reply is waiting on them while there is a comment written
            since then, or never seen at all.
        created_at: When it was sent.
    """

    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint(
            "status IN ("
            + ", ".join(f"'{s}'" for s in FEEDBACK_STATUSES)
            + ")",
            name="ck_feedback_status_known",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    message: Mapped[str] = mapped_column(String(5000), nullable=False)
    route: Mapped[str] = mapped_column(String(200), nullable=False)
    release: Mapped[str] = mapped_column(String(100), nullable=False)
    viewport: Mapped[str] = mapped_column(String(20), nullable=False)
    user_agent: Mapped[str] = mapped_column(String(300), nullable=False)
    breadcrumbs: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=lambda: []
    )
    error_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="new", index=True
    )
    operator_comment: Mapped[str | None] = mapped_column(
        String(2000), nullable=True
    )
    operator_comment_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    comment_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    user: Mapped[User | None] = relationship(foreign_keys=[user_id])


#: What somebody did, or tried to do, that the audit record keeps.
#: Validated in code, as ``PLATFORM_ROLES`` is, so a new one needs no
#: migration. Each is named for the act, and ``outcome`` says how it went.
SecurityAction = Literal[
    "sign_in",
    "two_factor_lock",
    "two_factor_enable",
    "two_factor_disable",
    "password_change",
    "password_reset",
    "email_change",
]

SECURITY_ACTIONS: tuple[str, ...] = get_args(SecurityAction)

#: How an act went. Two values, held by a constraint.
SecurityOutcome = Literal["success", "refused"]

SECURITY_OUTCOMES: tuple[str, ...] = get_args(SecurityOutcome)

#: Why an act was refused. Validated in code, so a new one needs no
#: migration.
SecurityReason = Literal[
    "unknown_username",
    "wrong_password",
    "account_closed",
    "email_not_verified",
    "two_factor_locked",
    "wrong_code",
]

SECURITY_REASONS: tuple[str, ...] = get_args(SecurityReason)

#: The longest request id a row holds. A caller may send its own, so
#: what is stored is cut to this.
MAX_SECURITY_EVENT_REQUEST_ID = 64


class AppendOnlyError(Exception):
    """A row that is only ever added was about to be changed or removed."""


class SecurityEvent(Base):
    """One security event: who did what to which account, and when.

    The audit record. A row for each sign-in and failed sign-in, each
    two-factor lockout, and each change to how an account is signed in
    to. It answers "who signed in, and who changed this account?" after
    the request logs have gone.

    **A row is only ever added.** Nothing in the application changes or
    removes one: the listeners below refuse both. The one exception is
    the retention run, which deletes rows past the period they are kept
    for, with a statement the listeners do not see.

    **It holds no secret and no network address.** No password, code,
    token or typed username is stored, and no address the request came
    from. ``request_id`` finds the request in the server logs, which
    hold the address for as long as they are kept.

    Written through ``app.security_events``, never directly.

    Attributes:
        id: Primary key.
        action: One of ``SECURITY_ACTIONS``.
        outcome: One of ``SECURITY_OUTCOMES``.
        reason: Why it was refused, one of ``SECURITY_REASONS``. Null
            when it was not refused.
        actor_user_id: Who did it, once they had proved who they are.
            Null when nobody had: a failed sign-in, or the application
            acting by itself, as a lockout is. Null too once that
            account is deleted.
        subject_user_id: The account it was done to. Null when there is
            none, as with a sign-in naming no account, and once that
            account is deleted.
        request_id: The id of the request, as the server logs carry it.
            Null when no request was being served.
        created_at: When.
    """

    __tablename__ = "security_event"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ("
            + ", ".join(f"'{o}'" for o in SECURITY_OUTCOMES)
            + ")",
            name="ck_security_event_outcome",
        ),
        # A refusal says why, and nothing else gives a reason.
        CheckConstraint(
            "(outcome = 'refused') = (reason IS NOT NULL)",
            name="ck_security_event_refusal_has_a_reason",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    subject_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    request_id: Mapped[str | None] = mapped_column(
        String(MAX_SECURITY_EVENT_REQUEST_ID), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )

    @validates("action")
    def _action_is_known(self, _key: str, value: str) -> str:
        """Reject an action that is not in ``SECURITY_ACTIONS``."""
        if value not in SECURITY_ACTIONS:
            raise ValueError(
                f"Unknown security action: {value}. Known actions are "
                + ", ".join(SECURITY_ACTIONS)
                + "."
            )

        return value

    @validates("reason")
    def _reason_is_known(self, _key: str, value: str | None) -> str | None:
        """Reject a reason that is not in ``SECURITY_REASONS``."""
        if value is not None and value not in SECURITY_REASONS:
            raise ValueError(
                f"Unknown security reason: {value}. Known reasons are "
                + ", ".join(SECURITY_REASONS)
                + "."
            )

        return value


@event.listens_for(SecurityEvent, "before_update")
def _a_security_event_is_never_changed(
    _mapper: Mapper[SecurityEvent],
    _connection: Connection,
    _target: SecurityEvent,
) -> None:
    """Refuse a change to a row of the audit record."""
    raise AppendOnlyError("A security event is never changed.")


@event.listens_for(SecurityEvent, "before_delete")
def _a_security_event_is_never_removed(
    _mapper: Mapper[SecurityEvent],
    _connection: Connection,
    _target: SecurityEvent,
) -> None:
    """Refuse the removal of a row of the audit record."""
    raise AppendOnlyError(
        "A security event is removed only by the retention run."
    )
