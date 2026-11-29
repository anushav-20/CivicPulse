"""Password hashing, JWT handling and role-based access control.

Roles: public (anonymous) < researcher < analyst < admin.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db, set_context

ROLE_RANK = {"public": 0, "researcher": 1, "analyst": 2, "admin": 3}
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=settings.jwt_expire_minutes)},
                      settings.jwt_secret, algorithm=settings.jwt_algorithm)


@dataclass
class Viewer:
    """The caller: an anonymous public visitor or a signed-in user."""
    id: int | None
    role: str
    email: str | None = None
    full_name: str | None = None

    @property
    def is_authenticated(self) -> bool:
        return self.id is not None

    def has_role(self, minimum: str) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[minimum]


def get_viewer(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> Viewer:
    """Resolve the caller. Missing token = public visitor; an invalid token is rejected."""
    if creds is None:
        set_context(db, user_id=None, role="public")
        return Viewer(None, "public")
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    # The role comes from the database on every request, never from the token.
    set_context(db, user_id=user_id, role="public")
    row = db.execute(text("SELECT id, email, full_name, role, active FROM users WHERE id = :id"),
                     {"id": user_id}).mappings().first()
    if row is None or not row["active"]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is not active")
    set_context(db, user_id=user_id, role=row["role"])
    return Viewer(row["id"], row["role"], row["email"], row["full_name"])


def require_role(minimum: str):
    def checker(viewer: Viewer = Depends(get_viewer)) -> Viewer:
        if not viewer.is_authenticated:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
        if not viewer.has_role(minimum):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {minimum} role or higher")
        return viewer

    return checker
