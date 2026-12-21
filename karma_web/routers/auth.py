"""Sign in, sign out and the current user."""

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException

from karma_web import auth
from karma_web.db import User
from karma_web.deps import Cfg, DB, Me
from karma_web.schemas import LoginIn
from karma_web.views import _user

router = APIRouter()


@router.post("/api/auth/login")
def login(body: LoginIn, s: DB, settings: Cfg):
    token = auth.login(s, body.username, body.password, settings.session_hours)
    if token is None:
        raise HTTPException(401, "wrong username or password")
    s.commit()
    u = s.query(User).filter_by(username=body.username).one()
    return {"token": token, "user": _user(u)}


@router.post("/api/auth/logout")
def logout(u: Me, s: DB, authorization: Annotated[str | None, Header()] = None):
    auth.logout(s, authorization[7:])
    s.commit()
    return {"ok": True}


@router.get("/api/me")
def me(u: Me):
    return _user(u)
