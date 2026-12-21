"""Local pilot convenience (user request, 2026-12-19): password = role name for the accounts admin, teacher, scanner.

DEMO ONLY. Refuses to run without --local-demo and unless the database is a local sqlite file (not :memory:, not a
network/UNC path). Prints the account list to stdout and writes no file. Only acceptable while the server listens on
127.0.0.1 (scripts/start_karma.ps1). Creates missing accounts and assigns teacher/scanner to every exam. An existing
account that is disabled is skipped, never re-enabled. Every change is written to the audit log.
    python scripts/set_simple_passwords.py --local-demo
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from karma.access import Role                                              # noqa: E402
from karma_web import auth                                                 # noqa: E402
from karma_web.config import Settings                                      # noqa: E402
from karma_web.db import Exam, ExamAssignment, User, make_engine, make_sessionmaker  # noqa: E402
from karma_web.migrate import upgrade                                      # noqa: E402
from karma_web.state import audited                                        # noqa: E402

ACCOUNTS = [("admin", Role.ADMIN, "Exam administrator"), ("teacher", Role.TEACHER, "Teacher"),
            ("scanner", Role.SCANNER, "Scanning operator")]


def main() -> int:
    st = Settings()
    if "--local-demo" not in sys.argv[1:]:
        print("refused: this sets guessable demo passwords (admin/admin etc.). Pass --local-demo to confirm it is a "
              "local demo database.", file=sys.stderr)
        return 2
    url = st.db_url
    rest = url[len("sqlite:///"):]
    if (not url.startswith("sqlite:///") or rest.startswith(":memory:") or rest.startswith(("/", "\\"))):
        print(f"refused: database is not a local sqlite file ({url.split('@')[-1][:60]}).", file=sys.stderr)
        return 2
    upgrade(st.db_url)
    S = make_sessionmaker(make_engine(st.db_url))
    with S() as s, audited(s) as log:
        for name, role, display in ACCOUNTS:
            u = s.query(User).filter_by(username=name).first()
            if u is None:
                u = auth.create_user(s, name, "placeholder-" + name * 3, role, display)   # min-length rule; reset below
                s.flush()
                log.append("setup-script", "user_created", username=name, role=role.value)
            elif u.role != role.value:
                print(f"skipped {name}: it has role {u.role}, not {role.value}")
                continue
            if not u.active:
                print(f"skipped {name}: account is disabled")
                continue
            u.pw_salt, u.pw_hash = auth.hash_password(name)
            log.append("setup-script", "user_updated", username=name, password_reset=True,
                       note="simple local password (role name)")
            if role is not Role.ADMIN:
                have = {a.exam_id for a in s.query(ExamAssignment).filter_by(user_id=u.id)}
                for e in s.query(Exam).all():
                    if e.id not in have:
                        s.add(ExamAssignment(exam_id=e.id, user_id=u.id, assigned_by="setup-script"))
            print(f"{name:8s} password: {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
