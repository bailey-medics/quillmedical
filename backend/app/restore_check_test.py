"""Tests for the restore check, against two SQLite databases.

One database stands in for the live core database, the other for the
restored copy. Each test breaks the copy in one way and checks that the
matching check, and only it, says no.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, text

from app.restore_check import (
    Snapshot,
    compare,
    copy_url,
    counts_are_close,
    read_only_connect_args,
    run_check,
)

HEAD = "bbbb"
PARENT = "aaaa"


def _parent_of(revision: str) -> str | None:
    """A two-migration history: aaaa, then bbbb."""
    return PARENT if revision == HEAD else None


def _make_database(
    path: Path,
    *,
    users: int = 120,
    notes: int = 30,
    head: str = HEAD,
    orphan: bool = False,
    tables: tuple[str, ...] = ("users", "notes"),
) -> Engine:
    """A small database with a parent table, a child table and a head."""
    engine = create_engine(f"sqlite:///{path}")

    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE alembic_version (version_num TEXT)"))
        conn.execute(
            text("INSERT INTO alembic_version VALUES (:v)"), {"v": head}
        )
        if "users" in tables:
            conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
            for i in range(1, users + 1):
                conn.execute(text("INSERT INTO users VALUES (:i)"), {"i": i})
        if "notes" in tables:
            conn.execute(
                text(
                    "CREATE TABLE notes (id INTEGER PRIMARY KEY, "
                    "user_id INTEGER REFERENCES users(id))"
                )
            )
            for i in range(1, notes + 1):
                conn.execute(
                    text("INSERT INTO notes VALUES (:i, 1)"), {"i": i}
                )
            if orphan:
                conn.execute(text("INSERT INTO notes VALUES (9999, 8888)"))

    return engine


@pytest.fixture
def live(tmp_path: Path) -> Engine:
    """The live database."""
    return _make_database(tmp_path / "live.db")


def _verdicts(live: Engine, copy: Engine) -> dict[str, bool]:
    """Each check's name and whether it passed."""
    report = run_check(live, copy, _parent_of)

    return {r.name: r.passed for r in report.results}


def test_a_faithful_copy_passes_every_check(
    live: Engine, tmp_path: Path
) -> None:
    copy = _make_database(tmp_path / "copy.db")

    report = run_check(live, copy, _parent_of)

    assert report.passed
    assert report.lines()[-1] == "7 of 7 checks passed"


def test_a_copy_that_does_not_answer_fails_and_stops(
    live: Engine, tmp_path: Path
) -> None:
    missing = create_engine(f"sqlite:///{tmp_path / 'no' / 'such.db'}")

    report = run_check(live, missing, _parent_of)

    assert not report.passed
    assert [r.name for r in report.results] == ["The copy answers"]


def test_a_different_head_fails(live: Engine, tmp_path: Path) -> None:
    copy = _make_database(tmp_path / "copy.db", head="zzzz")

    verdicts = _verdicts(live, copy)

    assert verdicts["The migration head matches"] is False
    assert verdicts["Every table is there"] is True


def test_a_copy_one_migration_behind_passes_and_says_so(
    live: Engine, tmp_path: Path
) -> None:
    copy = _make_database(tmp_path / "copy.db", head=PARENT)

    report = run_check(live, copy, _parent_of)

    assert report.passed
    assert any("one migration behind" in line for line in report.lines())


def test_a_missing_table_fails(live: Engine, tmp_path: Path) -> None:
    copy = _make_database(tmp_path / "copy.db", tables=("users",))

    verdicts = _verdicts(live, copy)

    assert verdicts["Every table is there"] is False


def test_a_table_that_came_back_empty_fails(
    live: Engine, tmp_path: Path
) -> None:
    copy = _make_database(tmp_path / "copy.db", notes=0)

    verdicts = _verdicts(live, copy)

    assert verdicts["No table came back empty"] is False


def test_counts_far_apart_fail(tmp_path: Path) -> None:
    live = _make_database(tmp_path / "live.db", users=400)
    copy = _make_database(tmp_path / "copy.db", users=200)

    verdicts = _verdicts(live, copy)

    assert verdicts["The counts are close"] is False
    assert verdicts["No table came back empty"] is True


def test_an_orphaned_row_fails_the_foreign_key_check(
    live: Engine, tmp_path: Path
) -> None:
    copy = _make_database(tmp_path / "copy.db", orphan=True)

    verdicts = _verdicts(live, copy)

    assert verdicts["Foreign keys hold"] is False


def test_the_output_holds_no_count(tmp_path: Path) -> None:
    live = _make_database(tmp_path / "live.db", users=123, notes=47)
    copy = _make_database(tmp_path / "copy.db", users=121, notes=47)

    report = run_check(live, copy, _parent_of)
    output = "\n".join(report.lines())

    for count in ("123", "121", "47"):
        assert count not in output
    assert "users" not in output
    assert "notes" not in output


def test_an_invalid_constraint_fails() -> None:
    live = Snapshot(head=HEAD, counts={"users": 1})
    copy = Snapshot(head=HEAD, counts={"users": 1}, invalid_constraints=1)

    results = {r.name: r.passed for r in compare(live, copy, _parent_of)}

    assert results["Constraints are valid"] is False


@pytest.mark.parametrize(
    ("live_count", "copy_count", "close"),
    [
        (0, 0, True),
        (10, 60, True),
        (10, 61, False),
        (10_000, 9_500, True),
        (10_000, 9_499, False),
    ],
)
def test_the_margin_is_fifty_rows_or_five_percent(
    live_count: int, copy_count: int, close: bool
) -> None:
    assert counts_are_close(live_count, copy_count) is close


def test_the_copy_url_changes_only_the_host() -> None:
    live = "postgresql+psycopg://core_user:pa%40ss@10.0.0.5:5432/quill_core"

    url = copy_url(live, "10.0.0.9")

    assert url.host == "10.0.0.9"
    assert url.username == "core_user"
    assert url.password == "pa@ss"
    assert url.database == "quill_core"


def test_postgres_connections_are_read_only() -> None:
    url = copy_url("postgresql+psycopg://u:p@10.0.0.5/quill_core", "h")

    args = read_only_connect_args(url)

    assert args == {"options": "-c default_transaction_read_only=on"}


def test_other_databases_get_no_read_only_argument() -> None:
    url = copy_url("sqlite:///live.db", "h")

    assert read_only_connect_args(url) == {}
