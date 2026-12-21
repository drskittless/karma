"""User administration (admin only)."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from karma.access import Role
from karma_web import auth
from karma_web.db import User
from karma_web.deps import _404, DB, Me, need
from karma_web.schemas import UserIn, UserPatchIn
from karma_web.state import audited
from karma_web.views import _user_admin

router = APIRouter()


@router.get("/api/users")
def list_users(u: Me, s: DB):
    need(u, "manage_users")
    return [_user_admin(s, x) for x in s.scalars(select(User).order_by(User.id)).all()]


@router.post("/api/users")
def add_user(body: UserIn, u: Me, s: DB):
    need(u, "manage_users")
    if s.query(User).filter_by(username=body.username).first():
        raise HTTPException(409, "username already exists")
    with audited(s) as log:
        x = auth.create_user(s, body.username, body.password, Role(body.role), body.display_name)
        s.flush()
        log.append(u.username, "user_created", username=x.username, role=x.role)
    return _user_admin(s, x)


@router.patch("/api/users/{uid}")
def patch_user(uid: int, body: UserPatchIn, u: Me, s: DB):
    need(u, "manage_users")
    x = s.get(User, uid) or _404("user")
    if x.role == Role.ADMIN.value and (body.role or body.active is False):
        raise HTTPException(409, "administrator accounts cannot be demoted or disabled here")
    changes = {k: v for k, v in body.model_dump().items() if v is not None and k not in ("password", "clear_review")}
    with audited(s) as log:
        for k, v in changes.items():
            setattr(x, k, v)
        if body.password:
            x.pw_salt, x.pw_hash = auth.hash_password(body.password)
        if body.clear_review:
            x.needs_review = False
        log.append(u.username, "user_updated", username=x.username, changes=changes,
                   password_reset=bool(body.password), review_cleared=body.clear_review)
    return _user_admin(s, x)
