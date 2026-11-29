from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db, set_context
from app.core.security import Viewer, create_token, get_viewer, hash_password, require_role, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    """Self-service sign-up always creates a researcher; admins grant analyst/admin roles."""
    try:
        user_id = db.execute(text("SELECT register_user(:e, :h, :n)"),
                             {"e": body.email, "h": hash_password(body.password), "n": body.full_name}).scalar_one()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    set_context(db, user_id=user_id, role="researcher")
    audit(db, user_id=user_id, action="register", entity="user", entity_id=user_id)
    return {"access_token": create_token(user_id), "token_type": "bearer"}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    row = db.execute(text("SELECT * FROM login_lookup(:e)"), {"e": body.email}).mappings().first()
    if not row or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    if not row["active"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated")
    set_context(db, user_id=row["id"], role="researcher")
    audit(db, user_id=row["id"], action="login", entity="user", entity_id=row["id"])
    return {"access_token": create_token(row["id"]), "token_type": "bearer"}


@router.get("/me")
def me(viewer: Viewer = Depends(require_role("researcher"))):
    return {"id": viewer.id, "email": viewer.email, "full_name": viewer.full_name, "role": viewer.role}


@router.get("/whoami")
def whoami(viewer: Viewer = Depends(get_viewer)):
    """Works for anonymous visitors too; the UI uses it to pick the right dashboard."""
    return {"authenticated": viewer.is_authenticated, "role": viewer.role}
