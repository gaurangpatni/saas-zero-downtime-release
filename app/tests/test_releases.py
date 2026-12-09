"""The release table and the migration files must agree, or blue and green
cannot share one database during a release."""

import re
from pathlib import Path

import pytest

from casewren import create_app
from casewren.migrate import discover, plan
from casewren.releases import CURRENT_VERSION, RELEASES, get_release

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def _columns_after(version: int) -> set[tuple[str, str]]:
    """Very small SQL reader: enough for CREATE TABLE / ADD COLUMN / DROP COLUMN."""
    cols: set[tuple[str, str]] = set()
    for m in discover(MIGRATIONS):
        if m.version > version:
            break
        sql = re.sub(r"--[^\n]*", "", m.path.read_text())
        for table, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", sql, re.S):
            for line in body.strip().splitlines():
                cols.add((table, line.split()[0]))
        for table, col in re.findall(r"ALTER TABLE (\w+) ADD COLUMN (\w+)", sql):
            cols.add((table, col))
        for table, col in re.findall(r"ALTER TABLE (\w+) DROP COLUMN (\w+)", sql):
            cols.discard((table, col))
    return cols


def test_migration_files_are_numbered_and_only_0004_is_contract():
    ms = discover(MIGRATIONS)
    assert [m.version for m in ms] == [1, 2, 3, 4]
    assert [m.is_contract for m in ms] == [False, False, False, True]


def test_blue_works_on_baseline_and_both_work_after_expand():
    blue, green = RELEASES["1.4.0"], RELEASES["1.5.0"]
    assert set(blue.required_columns) <= _columns_after(1)
    assert not set(green.required_columns) <= _columns_after(1)
    for v in (2, 3):
        assert set(blue.required_columns) <= _columns_after(v)
        assert set(green.required_columns) <= _columns_after(v)


def test_contract_breaks_both_and_is_held_back():
    # 0004 drops workspaces.name, which 1.4.0 reads and 1.5.0 still writes.
    for r in RELEASES.values():
        assert not set(r.required_columns) <= _columns_after(4)
    pending = plan(discover(MIGRATIONS), applied={1}, to=None, allow_contract=False)
    assert [m.version for m in pending] == [2, 3]
    pending = plan(discover(MIGRATIONS), applied={1, 2, 3}, to=None, allow_contract=True)
    assert [m.version for m in pending] == [4]


def test_unknown_version_fails_at_startup():
    with pytest.raises(ValueError, match="unknown APP_VERSION"):
        get_release("9.9.9")
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app(version=CURRENT_VERSION)


def test_packaged_version_reads_the_version_file(tmp_path):
    from casewren.releases import packaged_version

    version_file = tmp_path / "VERSION"
    assert packaged_version(version_file) is None  # running from source: no file
    version_file.write_text("1.4.0\n", encoding="utf-8")
    assert packaged_version(version_file) == "1.4.0"
    assert get_release(packaged_version(version_file)).version == "1.4.0"
