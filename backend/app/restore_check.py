"""Check that a restored copy of the core database came back whole.

The yearly restore test restores the newest backup into a throwaway
instance, then runs the admin job's ``restore-check`` action against it.
This module does that check. It compares the copy with the live database
and answers each question with yes or no.

It never prints a count, a row or a name. The copy holds real people's
data, and the job's output lands in logs that more people can read than
the database. A table's row count is also business information. So the
counts are compared here and only the verdict leaves.

Both connections are read only. Nothing here writes to either database.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import (
    Engine,
    and_,
    column,
    exists,
    func,
    inspect,
    select,
    table,
    text,
)
from sqlalchemy.engine import URL, make_url

#: The most a table's row count may differ between the copy and the live
#: database, as a share of the live count. The backup is up to a day old,
#: so the live database has moved on since.
COUNT_MARGIN_SHARE = 0.05

#: The same margin as a number of rows, for small tables, where 5% of a
#: handful would refuse one new row.
COUNT_MARGIN_ROWS = 50

ALEMBIC_TABLE = "alembic_version"


@dataclass(frozen=True)
class Snapshot:
    """What the check needs to know about one database, and no more."""

    head: str | None
    counts: dict[str, int]
    orphan_rows: int = 0
    invalid_constraints: int = 0


@dataclass(frozen=True)
class CheckResult:
    """One check: its name, whether it passed, and a note without data."""

    name: str
    passed: bool
    note: str = ""


@dataclass
class Report:
    """Every check, in order."""

    results: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True only when every check passed."""
        return bool(self.results) and all(r.passed for r in self.results)

    def lines(self) -> list[str]:
        """The report as lines: each check with yes or no, then a total."""
        out: list[str] = []

        for result in self.results:
            verdict = "yes" if result.passed else "no"
            line = f"{result.name}: {verdict}"
            if result.note:
                line = f"{line} ({result.note})"
            out.append(line)

        passed = sum(1 for r in self.results if r.passed)
        out.append(f"{passed} of {len(self.results)} checks passed")

        return out


def copy_url(live_url: str, host: str) -> URL:
    """The live database's URL with only the host changed.

    A restored instance carries the users and passwords of the backup, so
    the same user and password sign in to the copy.
    """
    return make_url(live_url).set(host=host)


def read_only_connect_args(url: URL) -> dict[str, str]:
    """Connection arguments that make every transaction read only.

    PostgreSQL then refuses any write on the connection, whatever the
    code asks for. Other databases, such as SQLite in tests, get none.
    """
    if url.get_backend_name() != "postgresql":
        return {}

    return {"options": "-c default_transaction_read_only=on"}


def _count_orphans(engine: Engine, tables: list[str]) -> int:
    """Rows whose foreign key points at nothing, across every table.

    A row counts when every column of the key is set and no row in the
    referred table matches it.
    """
    inspector = inspect(engine)
    total = 0

    with engine.connect() as conn:
        for name in tables:
            for fk in inspector.get_foreign_keys(name):
                local = fk["constrained_columns"]
                remote = fk["referred_columns"]
                if not local or len(local) != len(remote):
                    continue

                child = table(name, *(column(c) for c in local)).alias("c")
                parent = table(
                    fk["referred_table"], *(column(r) for r in remote)
                ).alias("p")
                matches = and_(
                    *(
                        parent.c[r] == child.c[c]
                        for c, r in zip(local, remote, strict=True)
                    )
                )
                query = (
                    select(func.count())
                    .select_from(child)
                    .where(*(child.c[c].is_not(None) for c in local))
                    .where(~exists().where(matches))
                )
                total += int(conn.execute(query).scalar_one())

    return total


def _count_invalid_constraints(engine: Engine) -> int:
    """Constraints PostgreSQL has not validated. None on other databases."""
    if engine.dialect.name != "postgresql":
        return 0

    sql = (
        "SELECT COUNT(*) FROM pg_constraint c "
        "JOIN pg_namespace n ON n.oid = c.connamespace "
        "WHERE n.nspname = 'public' AND NOT c.convalidated"
    )
    with engine.connect() as conn:
        return int(conn.execute(text(sql)).scalar_one())


def read_snapshot(engine: Engine, *, deep: bool = False) -> Snapshot:
    """Read the head revision and each table's row count.

    With ``deep``, also count orphaned rows and unvalidated constraints.
    The copy is read deeply; the live database needs only its counts.
    """
    tables = sorted(
        t for t in inspect(engine).get_table_names() if t != ALEMBIC_TABLE
    )
    counts: dict[str, int] = {}
    head: str | None = None

    with engine.connect() as conn:
        for name in tables:
            query = select(func.count()).select_from(table(name))
            counts[name] = int(conn.execute(query).scalar_one())
        if inspect(engine).has_table(ALEMBIC_TABLE):
            version = table(ALEMBIC_TABLE, column("version_num"))
            head = conn.execute(
                select(version.c.version_num)
            ).scalar_one_or_none()

    if not deep:
        return Snapshot(head=head, counts=counts)

    return Snapshot(
        head=head,
        counts=counts,
        orphan_rows=_count_orphans(engine, tables),
        invalid_constraints=_count_invalid_constraints(engine),
    )


def counts_are_close(live: int, copy: int) -> bool:
    """True when the copy's count is within the margin of the live one."""
    margin = max(COUNT_MARGIN_ROWS, math.ceil(live * COUNT_MARGIN_SHARE))

    return abs(live - copy) <= margin


def compare(
    live: Snapshot,
    copy: Snapshot,
    parent_of: Callable[[str], str | None],
) -> list[CheckResult]:
    """Compare a restored copy with the live database.

    ``parent_of`` gives a revision's parent, so a copy one migration
    behind, because a migration ran after the backup, still passes.
    """
    results: list[CheckResult] = []

    if copy.head is not None and copy.head == live.head:
        results.append(CheckResult("The migration head matches", True))
    elif (
        copy.head is not None
        and live.head is not None
        and parent_of(live.head) == copy.head
    ):
        results.append(
            CheckResult(
                "The migration head matches",
                True,
                "one migration behind, run since the backup",
            )
        )
    else:
        results.append(CheckResult("The migration head matches", False))

    same_tables = set(live.counts) == set(copy.counts)
    results.append(CheckResult("Every table is there", same_tables))

    came_back_empty = [
        t
        for t, n in live.counts.items()
        if n > 0 and copy.counts.get(t, 0) == 0
    ]
    results.append(
        CheckResult("No table came back empty", not came_back_empty)
    )

    far_apart = [
        t
        for t, n in live.counts.items()
        if t in copy.counts and not counts_are_close(n, copy.counts[t])
    ]
    results.append(CheckResult("The counts are close", not far_apart))

    results.append(CheckResult("Foreign keys hold", copy.orphan_rows == 0))
    results.append(
        CheckResult("Constraints are valid", copy.invalid_constraints == 0)
    )

    return results


def run_check(
    live_engine: Engine,
    copy_engine: Engine,
    parent_of: Callable[[str], str | None],
) -> Report:
    """Run every check, starting with whether the copy answers at all."""
    report = Report()

    try:
        with copy_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        report.results.append(CheckResult("The copy answers", False))
        return report

    report.results.append(CheckResult("The copy answers", True))

    live = read_snapshot(live_engine)
    copy = read_snapshot(copy_engine, deep=True)
    report.results.extend(compare(live, copy, parent_of))

    return report
