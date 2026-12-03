#!/usr/bin/env python3
"""Non-interactive admin CLI for Cloud Run Job execution.

This script provides administrative operations (user creation, permission
updates, role assignment) driven entirely by environment variables, making
it suitable for execution as a Cloud Run Job where interactive prompts are
not available.

Environment Variables:
    ADMIN_ACTION:     Required.  One of: create-superadmin, add-role,
                      verify-email, run-migrations, show-migration,
                      check-competency-seeding, delete-passport,
                      send-newsletter, accessibility-reminder,
                      apply-retention, send-teaching-reminders,
                      finish-exams-out-of-time, set-records-kept,
                      sync-teaching, sync-frameworks, restore-check.
    ADMIN_USERNAME:   Required.  Target username.
    ADMIN_EMAIL:      Required for create-superadmin.
    ADMIN_PASSWORD:   Required for create-superadmin.
    ADMIN_ROLE:       Required for add-role (e.g. "System Administrator").
    CONFIRM:          delete-passport and send-newsletter. What a dry
                      run printed, pasted back. Without it the action
                      only reports.
    RECORDS_ORG_UNIT_ID, RECORDS_KEPT_MONTHS, RECORDS_APPLY:
                      set-records-kept. The organisation's org unit id,
                      the months (or "none"), and "true" to change it.
    NEWSLETTER_CAMPAIGN:  Required for send-newsletter. The campaign's
                      name, a template under app/email/templates/campaigns/.
    NEWSLETTER_ONLY_TO:   send-newsletter only. One address, for a trial.
    NEWSLETTER_LIMIT:     send-newsletter only. The most people to reach in
                      one run, for sending in batches.
    ACCESSIBILITY_RECIPIENT, ACCESSIBILITY_REVIEWED, ACCESSIBILITY_DUE_BY:
                      Required for accessibility-reminder. Who is
                      reminded, and the two dates in words.

    delete-passport also reads PASSPORT_DELETABLE_USERNAMES, a
    comma-separated list of usernames set in Terraform, and
    PASSPORT_ARCHIVE_GCS_BUCKET. See delete_passport().

    run-migrations takes no ADMIN_* variables - it runs `alembic upgrade
    head` against the standard CORE_DB_* connection settings, as a
    pre-deploy step run once against the shared database before the new
    app revision is created (see docs/docs/backend/alembic-migration-safety.md).
    It then runs the framework sync from the framework repositories, as
    sync-frameworks does, and carries on if that fails.
    show-migration takes none either - it prints the revision the database
    is at (`alembic current`) and changes nothing.
    restore-check reads RESTORE_DB_HOST, the private address of a restored
    copy of the core database, and compares it with the live one. It
    prints each check with yes or no, never a count, and changes nothing.
    See restore_check().

Usage (Cloud Run Job):
    gcloud run jobs execute quill-admin-staging \\
      --region europe-west2 \\
      --update-env-vars \\
        ADMIN_ACTION=create-superadmin,\\
        ADMIN_USERNAME=mark,\\
        ADMIN_EMAIL=mark@example.com,\\
        ADMIN_PASSWORD=SecurePass123 \\
      --wait

Usage (local dev container):
    ADMIN_ACTION=create-superadmin \\
    ADMIN_USERNAME=mark \\
    ADMIN_EMAIL=mark@example.com \\
    ADMIN_PASSWORD=password \\
    python scripts/admin_cli.py
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable
from typing import NoReturn

proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if proj_root not in sys.path:
    sys.path.insert(0, proj_root)


def _require_env(*names: str) -> dict[str, str]:
    """Read required environment variables, exiting on any missing."""
    values: dict[str, str] = {}
    missing: list[str] = []

    for name in names:
        val = os.environ.get(name, "").strip()
        if not val:
            missing.append(name)
        else:
            values[name] = val
    if missing:
        print(
            f"ERROR: Missing required environment variable(s): "
            f"{', '.join(missing)}",
            file=sys.stderr,
        )
        sys.exit(1)

    return values


def create_superadmin() -> int:
    """Create a user and grant superadmin + System Administrator role."""
    env = _require_env("ADMIN_USERNAME", "ADMIN_EMAIL", "ADMIN_PASSWORD")
    username = env["ADMIN_USERNAME"]
    email = env["ADMIN_EMAIL"]
    password = env["ADMIN_PASSWORD"]

    from app.cbac.base_professions import (
        SUPERADMIN_PROFESSION,
        get_profession_base_competencies,
    )
    from app.cbac.grants import sync_competency_rows
    from app.db.core_db import CoreSessionLocal
    from app.models import Role, User
    from app.security import hash_password

    db = CoreSessionLocal()

    try:
        user = db.query(User).filter(User.username == username).first()
        is_new = user is None
        if user:
            user.email = email
            user.password_hash = hash_password(password)
            print(f"Updated existing user: {username}")
        else:
            user = User(
                username=username,
                email=email,
                password_hash=hash_password(password),
            )
            db.add(user)
            db.flush()
            print(f"Created new user: {username}")

        user.platform_role = "superadmin"
        user.email_verified = True

        # Operating Quill grants its competencies through a profession,
        # like every other role, rather than by a rank check inside each
        # gate - `/admin` now asks for `manage_users`, not for a
        # permission level. This used to set `consultant`, which is both
        # too much and too little: a pile of clinical competencies an
        # operator has no business holding, and not the one the gates
        # actually ask for.
        if is_new:
            user.base_profession = SUPERADMIN_PROFESSION
            # Seeds the profession's competencies as rows. Nobody is
            # signed in to be named as granting them.
            sync_competency_rows(
                user, additional=[], removed=[], source="bootstrap"
            )
        else:
            # An existing user keeps the profession they practise under -
            # overwriting it would strip a clinician's clinical
            # competencies - so the operator ones are added alongside.
            granted = set(user.additional_competency_ids)
            granted.update(
                get_profession_base_competencies(SUPERADMIN_PROFESSION)
            )
            # Nobody is signed in to be named as granting them.
            sync_competency_rows(
                user,
                additional=sorted(granted),
                removed=user.removed_competency_ids,
                source="bootstrap",
            )

        # Add System Administrator role if it exists and not already assigned
        role = (
            db.query(Role).filter(Role.name == "System Administrator").first()
        )
        if role and role not in user.roles:
            user.roles.append(role)
            print("Assigned role: System Administrator")
        elif not role:
            print(
                "WARNING: 'System Administrator' role not found in database "
                "(roles may not be seeded yet)",
                file=sys.stderr,
            )

        db.commit()
        print(f"✓ User '{username}' is now a superadmin")
        return 0

    except Exception as exc:
        db.rollback()
        print(f"✗ Database error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


def add_role() -> int:
    """Add a role to an existing user."""
    env = _require_env("ADMIN_USERNAME", "ADMIN_ROLE")
    username = env["ADMIN_USERNAME"]
    role_name = env["ADMIN_ROLE"]

    from app.db.core_db import CoreSessionLocal
    from app.models import Role, User

    db = CoreSessionLocal()

    try:
        user = db.query(User).filter(User.username == username).first()
        if not user:
            print(f"✗ User '{username}' not found", file=sys.stderr)
            return 1

        role = db.query(Role).filter(Role.name == role_name).first()
        if not role:
            available = [r.name for r in db.query(Role).all()]
            print(
                f"✗ Role '{role_name}' not found. "
                f"Available: {', '.join(available)}",
                file=sys.stderr,
            )
            return 1

        if role in user.roles:
            print(f"ℹ User '{username}' already has role '{role_name}'")
            return 0

        user.roles.append(role)
        db.commit()
        print(f"✓ Added role '{role_name}' to user '{username}'")
        return 0

    except Exception as exc:
        db.rollback()
        print(f"✗ Database error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


def verify_email() -> int:
    """Mark an existing user's email as verified."""
    env = _require_env("ADMIN_USERNAME")
    username = env["ADMIN_USERNAME"]

    from app.db.core_db import CoreSessionLocal
    from app.models import User

    db = CoreSessionLocal()

    try:
        user = db.query(User).filter(User.username == username).first()
        if not user:
            print(f"✗ User '{username}' not found", file=sys.stderr)
            return 1

        if user.email_verified:
            print(f"ℹ User '{username}' email is already verified")
            return 0

        user.email_verified = True
        db.commit()
        print(f"✓ Marked '{username}' email as verified")
        return 0

    except Exception as exc:
        db.rollback()
        print(f"✗ Database error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


def run_migrations() -> int:
    """Apply all pending Alembic migrations (`alembic upgrade head`).

    Run as the pre-deploy step against the shared core database, before the
    new app revision is created - see
    docs/docs/backend/alembic-migration-safety.md.
    """
    from alembic.config import Config

    from alembic import command

    config_path = os.path.join(proj_root, "alembic.ini")
    cfg = Config(config_path)

    try:
        command.upgrade(cfg, "head")
        print("✓ Migrations applied successfully")
    except Exception as exc:
        print(f"✗ Migration failed: {exc}", file=sys.stderr)
        return 1

    if grant_framework_sync_role() != 0:
        return 1

    # The framework tables, caught up from the framework repositories, as
    # the framework sync job does. So a deploy heals a sync the pipeline
    # missed. Here rather than at start-up, because several instances start
    # at once and this job runs once, before any of them serve.
    #
    # A failure does not stop the deploy. The frameworks are content that
    # lives in their own repositories, not part of this build, so a
    # framework repository's problem is no reason to keep a new revision
    # from serving. The run is recorded, and /admin/passport shows it.
    if sync_frameworks() != 0:
        print(
            "⚠ The framework sync failed, so the frameworks are as they "
            "were. The deploy carries on.",
            file=sys.stderr,
        )

    return 0


#: A Cloud SQL IAM database user for a service account: its email
#: without ".gserviceaccount.com". Checked before it is put into SQL,
#: where a name cannot be passed as a parameter.
_IAM_DATABASE_USER = re.compile(r"^[a-z][a-z0-9-]*@[a-z][a-z0-9-]*\.iam$")


def grant_framework_sync_role() -> int:
    """Grant the framework_sync role to the framework sync job's user.

    Run after the migrations on every deploy, so it does not matter
    whether Terraform made that user before or after the migration that
    made the role. Granting a role already held changes nothing. Where
    ``FRAMEWORK_SYNC_DB_USER`` is unset, as in CI and on a laptop, there
    is no such user and nothing is done. Where the user does not exist
    yet, it says so and carries on, and the next deploy grants it.
    """
    from sqlalchemy import text

    from app.config import settings
    from app.db.core_db import CoreSessionLocal

    user = settings.FRAMEWORK_SYNC_DB_USER

    if not user:
        return 0

    if not _IAM_DATABASE_USER.match(user):
        print(
            f"✗ FRAMEWORK_SYNC_DB_USER is not an IAM database user: {user!r}",
            file=sys.stderr,
        )
        return 1

    db = CoreSessionLocal()

    try:
        exists = db.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :name"),
            {"name": user},
        ).first()

        if exists is None:
            print(f"! {user} does not exist yet; the next deploy grants it.")
            return 0

        # A role name cannot be a parameter. It was checked against
        # _IAM_DATABASE_USER above, which no quote or space passes.
        grant = f'GRANT framework_sync TO "{user}"'  # noqa: S608  # nosec B608
        db.execute(text(grant))
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"✗ Could not grant framework_sync: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    print(f"✓ {user} holds framework_sync")

    return 0


def show_migration() -> int:
    """Print the revision the core database is at (`alembic current`).

    A read, for checking what a deploy left behind, or what a squash must
    reproduce, without changing anything.
    """
    from alembic.config import Config

    from alembic import command

    config_path = os.path.join(proj_root, "alembic.ini")
    cfg = Config(config_path)

    try:
        command.current(cfg, verbose=True)
        return 0
    except Exception as exc:
        print(f"✗ Could not read the revision: {exc}", file=sys.stderr)
        return 1


def _alembic_parent(revision: str) -> str | None:
    """The revision a migration follows, or None for the first one."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(
        Config(os.path.join(proj_root, "alembic.ini"))
    )
    found = script.get_revision(revision)
    if found is None:
        return None

    down = found.down_revision
    if down is None or isinstance(down, str):
        return down

    return down[0] if len(down) == 1 else None


def restore_check() -> int:
    """Check a restored copy of the core database against the live one.

    The yearly restore test restores the newest backup into a throwaway
    instance and runs this with RESTORE_DB_HOST set to its private
    address. The copy carries the backup's users, so the live user and
    password sign in to it. Both connections are read only.

    Refuses when RESTORE_DB_HOST is the live host, so the check can never
    be pointed at production twice over and report a copy that does not
    exist.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from app.config import settings
    from app.restore_check import copy_url, read_only_connect_args, run_check

    env = _require_env("RESTORE_DB_HOST")
    copy_host = env["RESTORE_DB_HOST"]

    if copy_host.lower() == settings.CORE_DB_HOST.strip().lower():
        print(
            "ERROR: RESTORE_DB_HOST is the live database's host. "
            "Point it at the restored copy.",
            file=sys.stderr,
        )
        return 1

    live_url = make_url(settings.CORE_DATABASE_URL)
    restored_url = copy_url(settings.CORE_DATABASE_URL, copy_host)
    live_engine = create_engine(
        live_url, connect_args=read_only_connect_args(live_url)
    )
    copy_engine = create_engine(
        restored_url, connect_args=read_only_connect_args(restored_url)
    )

    try:
        report = run_check(live_engine, copy_engine, _alembic_parent)
    finally:
        live_engine.dispose()
        copy_engine.dispose()

    for line in report.lines():
        print(line)

    return 0 if report.passed else 1


def accessibility_reminder() -> int:
    """Email the yearly reminder to review the accessibility statement.

    Run by the accessibility-review workflow when the review is due, so
    that the app sends the email and GitHub holds no mail credential.
    Reads ``ACCESSIBILITY_RECIPIENT``, ``ACCESSIBILITY_REVIEWED`` and
    ``ACCESSIBILITY_DUE_BY``. See ``app.email.accessibility_reminder``.
    """
    from app.email.accessibility_reminder import main as reminder_main

    return reminder_main()


def apply_retention() -> int:
    """Delete what the privacy policy says is no longer kept.

    Run each night by Cloud Scheduler (infra/scheduled-jobs.tf). A report unless
    ``RETENTION_APPLY`` is ``true``. See ``app.retention``.
    """
    from app.retention import main as retention_main

    return retention_main()


def set_records_kept() -> int:
    """Set how long an organisation keeps a closed account's records.

    The sponsor's instruction, in months, which ``apply-retention`` then
    carries out. Reads ``RECORDS_ORG_UNIT_ID`` and ``RECORDS_KEPT_MONTHS``.
    A report unless ``RECORDS_APPLY`` is ``true``. See ``app.retention``.
    """
    from app.retention import set_records_kept as set_records_kept_main

    return set_records_kept_main()


def send_teaching_reminders() -> int:
    """Send the teaching reminders that are due.

    Two kinds: to somebody enrolled on a module who has not finished an
    attempt, on the schedule the module sets, and to somebody whose pass
    is due to be repeated. Run each morning by Cloud Scheduler
    (infra/scheduled-jobs.tf). A report unless ``REMINDERS_APPLY`` is ``true``. See
    ``app.features.teaching.reminders``.
    """
    from app.features.teaching.reminders import main as reminders_main

    return reminders_main()


def finish_exams_out_of_time() -> int:
    """Finish every teaching exam whose time has run out.

    For the attempts nobody came back to: each is marked on the answers
    given in time, recorded as finished when its time ended, and a pass
    is written to as any other is. Run on a schedule, and safe to run
    twice. See ``app.features.teaching.out_of_time``.
    """
    from app.features.teaching.out_of_time import main as out_of_time_main

    return out_of_time_main()


def sync_teaching() -> int:
    """Sync every teaching bank into the database from where it is held.

    Started by the teaching pipeline once a teaching repository's content
    is in the bucket, in place of the pipeline calling an endpoint with a
    token. GitHub signs in to Google Cloud and starts this job; it holds
    no credential the app accepts.

    The sync is committed whatever happened, as the endpoint's was: a
    bank that synced stays synced when another is rejected. Any rejected
    bank is printed with its reason and the job fails, so the pipeline
    run goes red and says which bank and why.
    """
    from app.db.core_db import CoreSessionLocal
    from app.features.teaching.ci_sync import sync_every_bank

    db = CoreSessionLocal()

    try:
        outcome = sync_every_bank(db)
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"✗ The sync did not run: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    if outcome.message:
        print(f"✓ {outcome.message}")

    for bank in outcome.synced:
        print(f"✓ {bank.bank_id} synced at version {bank.version}")

    for failed in outcome.errors:
        print(f"✗ {failed.bank_id}: {failed.error}", file=sys.stderr)

    return 1 if outcome.errors else 0


def sync_frameworks() -> int:
    """Store every passport framework version the framework repositories
    hold and the tables lack.

    Started by the framework pipeline once a framework repository merges,
    as ``sync-teaching`` is by the teaching pipeline. It reads every
    repository in ``FRAMEWORK_REPOSITORIES`` from GitHub, not only the one
    that merged, so a run that was missed is caught up by the next. Every
    new version is written or none is, so a refusal fails the job and
    names the version, and the pipeline run goes red.
    """
    from app.config import settings
    from app.db.core_db import CoreSessionLocal
    from app.features.passport.sync import sync_from_repositories

    repositories = settings.FRAMEWORK_REPOSITORIES

    if not repositories:
        print("✗ FRAMEWORK_REPOSITORIES is not set.", file=sys.stderr)
        return 1

    db = CoreSessionLocal()

    try:
        result = sync_from_repositories(db, repositories)
        # Commits the run record whether or not the sync succeeded.
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"✗ The framework sync did not run: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    if not result.succeeded:
        print(f"✗ Framework sync failed: {result.error}", file=sys.stderr)
        return 1

    print(f"✓ Framework sync: {result.versions_written} version(s) written.")

    return 0


def send_newsletter() -> int:
    """Send a newsletter to everybody who said yes, or report who would get it.

    Reads ``NEWSLETTER_CAMPAIGN``. Without ``CONFIRM`` it is a dry run,
    and prints the value to pass back. ``NEWSLETTER_ONLY_TO`` sends a
    trial to one address. See ``app.marketing.newsletter``.
    """
    from app.marketing.newsletter import main as newsletter_main

    return newsletter_main()


def smoke_test() -> int:
    """Check a URL returns 200, from inside the VPC.

    Exists so the deploy can health-check a revision that is not reachable
    from a GitHub runner. A Cloud Run service set to
    INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER accepts same-project VPC
    traffic, so this job can reach a tagged revision's URL while the
    public internet cannot, provided the job's `vpc_egress` is
    ALL_TRAFFIC rather than the default.

    Environment:
        SMOKE_URL:      Required. The URL to check.
        SMOKE_RETRIES:  Attempts before giving up (default 5).
        SMOKE_INTERVAL: Seconds between attempts (default 10).
    """
    import time
    import urllib.error
    import urllib.request

    env = _require_env("SMOKE_URL")
    url = env["SMOKE_URL"]
    retries = int(os.environ.get("SMOKE_RETRIES", "5"))
    interval = float(os.environ.get("SMOKE_INTERVAL", "10"))

    for attempt in range(1, retries + 1):
        try:
            # SMOKE_URL is the job's own configuration, never a user's.
            with urllib.request.urlopen(  # nosec B310
                url, timeout=10
            ) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        except Exception as exc:
            # Connection refused, DNS failure, timeout. Worth retrying:
            # a revision that has just been created may not be serving yet.
            print(f"Attempt {attempt}/{retries}: {type(exc).__name__}: {exc}")
            status = None

        if status == 200:
            print(f"✓ Health check passed: {url}")
            return 0

        if status is not None:
            print(f"Attempt {attempt}/{retries}: got {status}")

        if attempt < retries:
            time.sleep(interval)

    print(
        f"✗ Health check failed after {retries} attempts: {url}",
        file=sys.stderr,
    )

    return 1


def check_competency_seeding() -> int:
    """List users who hold a competency only through their profession.

    The check to run before the resolver stops reading the profession's
    template: anybody listed would lose those competencies when it does.
    Prints user ids and competency ids only, never names. Exits 1 when
    anybody is listed, so a job run fails visibly.
    """
    from app.cbac.audit import unseeded_profession_competencies
    from app.db.core_db import CoreSessionLocal

    db = CoreSessionLocal()

    try:
        found = unseeded_profession_competencies(db)
    except Exception as exc:
        print(f"✗ Database error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    if not found:
        print("✓ Every user's profession competencies are rows")
        return 0

    print(
        f"✗ {len(found)} user(s) hold competencies only through their "
        "profession:",
        file=sys.stderr,
    )
    for user_id, competency_ids in sorted(found.items()):
        print(
            f"  user {user_id}: {', '.join(competency_ids)}", file=sys.stderr
        )

    return 1


def _deletable_usernames() -> set[str]:
    """The holders whose passports may be deleted, from Terraform.

    Unset or empty means nobody. Each entry is an exact username. One
    holding a wildcard or a space is refused rather than skipped, so a
    pattern such as ``mark.bailey.*`` stops the command instead of being
    mistaken for a name.
    """
    raw = os.environ.get("PASSPORT_DELETABLE_USERNAMES", "").strip()

    if not raw:
        return set()

    names: set[str] = set()

    for part in raw.split(","):
        part = part.strip()
        if not part or any(c in part for c in "*?[] "):
            raise ValueError(
                f"PASSPORT_DELETABLE_USERNAMES holds {part!r}, which is "
                "not an exact username."
            )
        names.add(part)

    return names


def _passport_counts(passport_id: str) -> dict[str, int]:
    """How many of each record a passport holds, for the dry run."""
    from pathlib import PurePosixPath

    from app.features.passport import layout, paths
    from app.passport_storage import get_passport_store

    store = get_passport_store()

    def entries(folder: PurePosixPath) -> int:
        return len(store.list_dir(passport_id, folder))

    def nested(folder: PurePosixPath) -> int:
        return sum(entries(sub) for sub in store.list_dir(passport_id, folder))

    return {
        "sign-offs": len(layout.sign_off_ids(store, passport_id)),
        "logbook entries": sum(
            entries(logbook)
            for _, logbook in layout.logbook_dirs(store, passport_id)
        ),
        "certificates": entries(paths.CERTIFICATES),
        "CPD entries": nested(paths.CPD),
        "reflections": entries(paths.REFLECTIONS),
    }


def delete_passport() -> int:
    """Delete one test holder's passport, archiving it for 30 days.

    For testing on teaching, where a holder needs to start again. Never
    reachable from the web application, and guarded four ways:

    - **Only holders named in Terraform.** ``PASSPORT_DELETABLE_USERNAMES``
      lists exact usernames, so adding somebody is a reviewed change to
      ``infra/``. Unset means nobody.
    - **A dry run first.** Without ``CONFIRM`` it reports what it would
      delete and stops. With it, ``CONFIRM`` must equal the passport id.
    - **One passport per run**, named by its holder's username.
    - **Archived, not destroyed.** The repository and evidence are copied
      to the archive bucket, which clears itself after 30 days, before
      anything is removed.

    See Phases 6 to 9 of docs/docs/plans/2026-09-26-passport-specialties-plan.md.
    """
    env = _require_env("ADMIN_USERNAME")
    username = env["ADMIN_USERNAME"]
    confirm = os.environ.get("CONFIRM", "").strip()

    from datetime import UTC, datetime

    from sqlalchemy import delete, func, select

    from app.db.core_db import CoreSessionLocal
    from app.features.passport.models import (
        Passport,
        PassportAssessorInvite,
        PassportSignOffRequest,
    )
    from app.models import User
    from app.passport_storage import archive_passport

    try:
        deletable = _deletable_usernames()
    except ValueError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1

    db = CoreSessionLocal()

    try:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            print(f"✗ User '{username}' not found", file=sys.stderr)
            return 1

        passport = db.scalar(
            select(Passport).where(Passport.user_id == user.id)
        )
        if passport is None:
            print(
                f"✗ '{username}' (user {user.id}) has no passport",
                file=sys.stderr,
            )
            return 1

        listed = user.username in deletable
        open_requests = db.scalar(
            select(func.count())
            .select_from(PassportSignOffRequest)
            .where(
                PassportSignOffRequest.passport_id == passport.id,
                PassportSignOffRequest.status == "open",
            )
        )

        if not confirm:
            print(f"Holder:   {username} (user {user.id})")
            print(f"Passport: {passport.id}")
            from app.features.passport.layout import OutdatedPassportError

            # A passport in an older layout is refused by the module the
            # counts read through. It is still named, because deleting
            # one is exactly what this is for.
            try:
                counts = _passport_counts(passport.id)
            except OutdatedPassportError:
                print("  In an older layout, so its records were not counted")
            else:
                for label, count in counts.items():
                    print(f"  {count:4d} {label}")
            print(f"  {open_requests or 0:4d} open sign-off requests")
            print(
                "Deletable: "
                + (
                    "yes"
                    if listed
                    else "no, not in PASSPORT_DELETABLE_USERNAMES"
                )
            )
            print(
                "Nothing was changed. To delete it, run again with "
                f"CONFIRM={passport.id}"
            )
            return 0

        if not listed:
            print(
                f"✗ '{username}' (user {user.id}) is not in "
                "PASSPORT_DELETABLE_USERNAMES. Holders are added in "
                "Terraform, in infra/.",
                file=sys.stderr,
            )
            return 1

        if confirm != passport.id:
            print(
                f"✗ CONFIRM does not match '{username}''s passport. Nothing "
                "was changed.",
                file=sys.stderr,
            )
            return 1

        # The rows go in the same transaction the archive runs inside, and
        # are committed only once the archive has succeeded, so a failed
        # archive leaves both the files and the rows where they were. The
        # requests and invitations are deleted by name rather than left to
        # the foreign keys' cascade, so the command does not depend on the
        # database enforcing it.
        passport_id = passport.id
        for model in (PassportSignOffRequest, PassportAssessorInvite):
            db.execute(delete(model).where(model.passport_id == passport_id))
        db.delete(passport)
        db.flush()

        day = datetime.now(UTC).date()
        moved = archive_passport(
            passport_id,
            day,
            archive_bucket=os.environ.get("PASSPORT_ARCHIVE_GCS_BUCKET"),
            archive_root=os.environ.get("PASSPORT_ARCHIVE_LOCAL_ROOT"),
        )

        try:
            db.commit()
        except Exception as exc:
            # The one gap copy-then-remove cannot close: the files have
            # moved and the row has not. Said plainly, with where to find
            # them, rather than as "nothing was deleted".
            db.rollback()
            print(
                f"✗ The passport was archived under deleted/{day} but its "
                f"row could not be removed: {exc}. Copy it back to "
                "restore it.",
                file=sys.stderr,
            )
            return 1

        print(
            f"✓ Deleted {username}'s passport {passport_id}: {len(moved)} "
            "objects archived for 30 days"
        )
        return 0

    except Exception as exc:
        db.rollback()
        print(f"✗ Nothing was deleted: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


ACTIONS: dict[str, tuple[Callable[[], int], str]] = {
    "accessibility-reminder": (
        accessibility_reminder,
        "Email the accessibility statement review reminder",
    ),
    "apply-retention": (
        apply_retention,
        "Delete data past its retention period (a report without "
        "RETENTION_APPLY=true)",
    ),
    "set-records-kept": (
        set_records_kept,
        "Set how long an organisation keeps a closed account's training "
        "records (a report without RECORDS_APPLY=true)",
    ),
    "send-teaching-reminders": (
        send_teaching_reminders,
        "Send enrolment reminders and renewal notices (a report without "
        "REMINDERS_APPLY=true)",
    ),
    "sync-teaching": (
        sync_teaching,
        "Sync every teaching bank from the bucket into the database",
    ),
    "sync-frameworks": (
        sync_frameworks,
        "Store every new passport framework version, read from GitHub",
    ),
    "finish-exams-out-of-time": (
        finish_exams_out_of_time,
        "Finish every teaching exam whose time has run out",
    ),
    "send-newsletter": (
        send_newsletter,
        "Send a newsletter campaign (a dry run without CONFIRM)",
    ),
    "check-competency-seeding": (
        check_competency_seeding,
        "List users who would lose a competency when only rows count",
    ),
    "create-superadmin": (
        create_superadmin,
        "Create user with superadmin permissions",
    ),
    "add-role": (
        add_role,
        "Add a role to an existing user",
    ),
    "verify-email": (
        verify_email,
        "Mark a user's email as verified",
    ),
    "run-migrations": (
        run_migrations,
        "Apply all pending Alembic migrations (alembic upgrade head)",
    ),
    "show-migration": (
        show_migration,
        "Print the revision the core database is at (alembic current)",
    ),
    "delete-passport": (
        delete_passport,
        "Delete a test holder's passport, archived for 30 days",
    ),
    "restore-check": (
        restore_check,
        "Check a restored copy of the database at RESTORE_DB_HOST (yes or "
        "no only)",
    ),
    "smoke-test": (
        smoke_test,
        "Check SMOKE_URL returns 200, from inside the VPC",
    ),
}


def main() -> NoReturn:
    """Dispatch to the requested admin action."""
    action = os.environ.get("ADMIN_ACTION", "").strip()

    if not action:
        print("ERROR: ADMIN_ACTION environment variable is required")
        print("\nAvailable actions:")
        for name, (_, desc) in ACTIONS.items():
            print(f"  {name:25s} {desc}")
        sys.exit(1)

    if action not in ACTIONS:
        print(f"ERROR: Unknown action '{action}'")
        print("\nAvailable actions:")
        for name, (_, desc) in ACTIONS.items():
            print(f"  {name:25s} {desc}")
        sys.exit(1)

    handler, _ = ACTIONS[action]
    sys.exit(handler())


if __name__ == "__main__":
    main()
