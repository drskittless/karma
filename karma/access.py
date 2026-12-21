"""M01 Access: exactly three roles (D27). Every API endpoint checks one of these actions on the server.

ADMIN   — examinations, official documents (question paper, Official Answer Key, marking scheme), users,
          assignments, statistics, result publication, exports, audit, settings. Never marks.
TEACHER — uploads Student Answer Sheets, verifies scans, requests rescans, evaluates (all marking decisions),
          resolves flagged questions and OR choices, finalises (signs off) evaluations. Reads official documents.
SCANNER — scans/imports Student Answer Sheets, checks quality, completes rescans, submits booklets to teachers.
          Never sees the Official Answer Key, marking scheme, marks or results.
Teacher and scanner access is further limited to the examinations they are assigned to (karma_web).
"""
from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    ADMIN = "admin"
    TEACHER = "teacher"
    SCANNER = "scanner"


PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.ADMIN: frozenset({"configure", "manage_users", "upload_reference", "activate_scheme", "request_rescan",
                           "view_answer_key", "review_answers", "view_stats", "publish_results",
                           "export_results", "view_audit", "manage_settings"}),
    Role.TEACHER: frozenset({"capture", "confirm_blank", "release", "request_rescan", "view_answer_key",
                             "initiate_ai", "review_answers", "mark", "relink", "refer", "adjudicate", "sign_off",
                             "view_stats"}),
    Role.SCANNER: frozenset({"capture", "confirm_blank", "release", "rescan"}),
}


class PermissionDenied(Exception):
    pass


def require(role: Role, action: str) -> None:
    if action not in PERMISSIONS[role]:
        raise PermissionDenied(f"{role.value} may not {action}")
