"""Check one Alembic head and fresh DB upgrade/downgrade/upgrade on a scratch file."""
from __future__ import annotations

import tempfile
from pathlib import Path

from alembic import command
from alembic.script import ScriptDirectory

from karma_web.migrate import _config


def main() -> None:
    cfg = _config("sqlite:///unused.db")
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    if len(heads) != 1:
        raise SystemExit(f"expected one Alembic head, found {heads}")
    with tempfile.TemporaryDirectory(prefix="karma-migrations-") as tmp:
        db = Path(tmp) / "migration-check.db"
        url = f"sqlite:///{db.as_posix()}"
        migration_cfg = _config(url)
        command.upgrade(migration_cfg, "head")
        command.downgrade(migration_cfg, "-1")
        command.upgrade(migration_cfg, "head")
    print("Alembic single-head and scratch upgrade/downgrade/upgrade passed.")


if __name__ == "__main__":
    main()
