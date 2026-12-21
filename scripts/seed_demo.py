"""Create demo users and synthetic demo files for a local KARMA pilot. No real student data.

    python scripts/seed_demo.py            # users + demo files in <app_dir>/demo
Demo passwords are random, printed once to stdout and written to no file.
The exam, scheme and booklet are created through the website so every step is audited the normal way.
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from karma.access import Role                                              # noqa: E402
from karma_web import auth, demo                                           # noqa: E402
from karma_web.config import Settings                                      # noqa: E402
from karma_web.db import User, make_engine, make_sessionmaker              # noqa: E402
from karma_web.migrate import upgrade                                      # noqa: E402

# Teachers and scanners must be assigned to an exam by the admin (Users page) before they can see it.

USERS = [("admin", Role.ADMIN, "Exam administrator"), ("teacher", Role.TEACHER, "Teacher"),
         ("scanner", Role.SCANNER, "Scanning operator")]


def main() -> None:
    st = Settings()
    st.app_dir.mkdir(parents=True, exist_ok=True)
    upgrade(st.db_url)
    S = make_sessionmaker(make_engine(st.db_url))
    lines = []
    with S() as s:
        for name, role, display in USERS:
            if s.query(User).filter_by(username=name).first():
                lines.append(f"{name:10s} (exists, password unchanged)")
                continue
            pw = secrets.token_urlsafe(9)
            auth.create_user(s, name, pw, role, display)
            lines.append(f"{name:10s} {role.value:10s} {pw}")
        s.commit()
    out = st.app_dir / "demo"
    out.mkdir(exist_ok=True)
    (out / "question_paper_SYNTHETIC.pdf").write_bytes(demo.question_paper_pdf())
    (out / "marking_scheme_SYNTHETIC.pdf").write_bytes(demo.scheme_pdf())
    for i in (1, 2):
        (out / f"booklet_BK000{i}_SYNTHETIC.pdf").write_bytes(demo.booklet_pdf(f"BK000{i}", seed=i))
    import json
    (out / "scheme_Q21_Q22.json").write_text(json.dumps(demo.scheme_doc(), indent=1), encoding="utf-8")
    print("Demo users (local synthetic pilot only):")
    print("\n".join(lines))
    print(f"\nDemo files: {out}")


if __name__ == "__main__":
    main()
