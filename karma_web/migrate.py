"""Apply Alembic migrations programmatically (on app start) or from the command line:
    python -m karma_web.migrate            # upgrade the configured database to head
    python -m karma_web.migrate revision "message"   # autogenerate a new migration (developers)
"""
from __future__ import annotations

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

HERE = Path(__file__).resolve().parent


def _config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(HERE / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def upgrade(url: str) -> None:
    """Upgrade to head. A SQLite database that is behind head is copied first (karma.db.bak-<rev>-<time>)."""
    backup_if_behind(url)
    command.upgrade(_config(url), "head")


def backup_sqlite(url: str, tag: str) -> Path | None:
    """Consistent copy of a SQLite database next to it: karma.db.bak-<tag>-<time>. None for other databases."""
    if not url.startswith("sqlite:///"):
        return None
    import shutil
    import sqlite3
    from datetime import datetime
    db = Path(url.removeprefix("sqlite:///"))
    dest = db.with_name(f"{db.name}.bak-{tag}-{datetime.now():%Y%m%d-%H%M%S}")
    src, out = sqlite3.connect(db), sqlite3.connect(dest)
    with out:
        src.backup(out)
    src.close(); out.close()
    shutil.copystat(db, dest)
    return dest


def backup_if_behind(url: str) -> Path | None:
    if not url.startswith("sqlite:///"):
        return None                                          # PostgreSQL: use pg_dump before upgrading
    db = Path(url.removeprefix("sqlite:///"))
    if not db.exists() or db.stat().st_size == 0:
        return None
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine
    eng = create_engine(url)
    with eng.connect() as c:
        current = MigrationContext.configure(c).get_current_revision()
    eng.dispose()
    head = ScriptDirectory.from_config(_config(url)).get_current_head()
    if current is None or current == head:
        return None
    import shutil
    import sqlite3
    from datetime import datetime
    dest = db.with_name(f"{db.name}.bak-{current}-{datetime.now():%Y%m%d-%H%M%S}")
    src, out = sqlite3.connect(db), sqlite3.connect(dest)    # online backup API: consistent even in WAL mode
    with out:
        src.backup(out)
    src.close(); out.close()
    shutil.copystat(db, dest)
    return dest


def main() -> None:
    from karma_web.config import Settings
    s = Settings()
    s.app_dir.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 2 and sys.argv[1] == "revision":
        command.revision(_config(s.db_url), message=sys.argv[2], autogenerate=True)
    else:
        upgrade(s.db_url)
        print(f"database at head: {s.db_url}")


if __name__ == "__main__":
    main()
