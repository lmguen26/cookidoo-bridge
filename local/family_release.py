"""Verify and back up an existing SQLite database before additive V0.8 migrations."""
from pathlib import Path

import family_access
import family_calendar
import family_catalog
import family_cooklang
import family_memory as mem
import family_needs
import family_planner
import family_supply
import family_sync
import family_supper

MIGRATIONS = (
    (1,family_catalog.SCHEMA),(2,family_catalog.DETAIL_SCHEMA),
    (3,family_planner.PROFILE_SCHEMA),(4,family_access.SCHEMA),
    (5,family_planner.CHOICE_SCHEMA),(6,family_calendar.SCHEMA),
    (7,family_calendar.COMPONENT_SCHEMA),(8,family_sync.SCHEMA),
    (9,family_needs.SCHEMA),(10,family_supply.SCHEMA),(11,family_cooklang.SCHEMA),(12,family_supper.SCHEMA),
)


def prepare(path):
    path=Path(path).expanduser().resolve()
    was_existing=path.is_file()
    if not was_existing:
        mem.initialize(path)
    mem.verify(path)
    with mem.connection(path,True) as c:
        versions = {r[0] for r in c.execute("SELECT version FROM bridge_migration")} if c.execute(
            "SELECT 1 FROM sqlite_master WHERE name='bridge_migration'").fetchone() else set()
    if {n for n,_ in MIGRATIONS} <= versions:
        return None
    backup = None
    if was_existing:
        backup = path.with_name(path.name+(".before-suppers.sqlite3" if 11 in versions else ".before-v080.sqlite3"))
        try:
            mem.backup(path,backup)
        except FileExistsError:
            mem.verify(backup)
    with mem.write(path) as c:
        for version,statements in MIGRATIONS:
            family_catalog.migrate(c,version,statements)
    mem.verify(path)
    return backup
