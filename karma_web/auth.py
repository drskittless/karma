"""Password hashing (stdlib scrypt) and bearer session tokens. Roles come from karma.access."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from karma.access import Role
from karma_web.db import SessionToken, User, utcnow


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
    return salt, digest


def create_user(session: Session, username: str, password: str, role: Role, display_name: str = "") -> User:
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    salt, digest = hash_password(password)
    u = User(username=username, display_name=display_name or username, role=role.value, pw_salt=salt, pw_hash=digest)
    session.add(u)
    session.flush()
    return u


def login(session: Session, username: str, password: str, hours: int) -> str | None:
    u = session.query(User).filter_by(username=username, active=True).one_or_none()
    # hash even for unknown users so response time does not reveal which usernames exist
    salt = u.pw_salt if u else "00" * 16
    _, digest = hash_password(password, salt)
    if u is None or not hmac.compare_digest(digest, u.pw_hash):
        return None
    token = secrets.token_urlsafe(32)
    session.add(SessionToken(token_hash=hashlib.sha256(token.encode()).hexdigest(), user_id=u.id,
                             expires_at=utcnow() + timedelta(hours=hours)))
    return token


def user_for_token(session: Session, token: str) -> User | None:
    row = session.get(SessionToken, hashlib.sha256(token.encode()).hexdigest())
    if row is None:
        return None
    exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=utcnow().tzinfo)
    if exp < utcnow():
        session.delete(row)
        return None
    u = session.get(User, row.user_id)
    return u if u and u.active else None


def logout(session: Session, token: str) -> None:
    row = session.get(SessionToken, hashlib.sha256(token.encode()).hexdigest())
    if row:
        session.delete(row)
