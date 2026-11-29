"""Researcher saved comparisons, analyst advanced datasets, and admin data management."""
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import settings
from app.core.db import get_db
from app.core.security import Viewer, require_role
from app.services import importer

router = APIRouter(prefix="/api", tags=["workspace"])


# ------------------------------------------------------------------ researcher: saved comparisons
class ComparisonIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    district_ids: list[int] = Field(min_length=1, max_length=6)
    metric: str
    notes: str | None = Field(None, max_length=1000)


@router.get("/me/comparisons")
def comparisons(db: Session = Depends(get_db), _: Viewer = Depends(require_role("researcher"))):
    return [dict(r) for r in db.execute(text("SELECT * FROM saved_comparisons ORDER BY created_at DESC")).mappings()]


@router.post("/me/comparisons", status_code=201)
def save_comparison(body: ComparisonIn, db: Session = Depends(get_db), viewer: Viewer = Depends(require_role("researcher"))):
    cid = db.execute(
        text("""INSERT INTO saved_comparisons (user_id, name, district_ids, metric, notes)
                VALUES (:u, :n, :d, :m, :notes) RETURNING id"""),
        {"u": viewer.id, "n": body.name, "d": body.district_ids, "m": body.metric, "notes": body.notes},
    ).scalar_one()
    return {"id": cid}


@router.delete("/me/comparisons/{cid}", status_code=204)
def delete_comparison(cid: int, db: Session = Depends(get_db), _: Viewer = Depends(require_role("researcher"))):
    if not db.execute(text("DELETE FROM saved_comparisons WHERE id = :id RETURNING id"), {"id": cid}).first():
        raise HTTPException(404, "Comparison not found")


# ------------------------------------------------------------------ analyst: advanced datasets
@router.get("/advanced/rankings")
def advanced_rankings(metric: str = "energy_burden_pct", year: int = 2025, db: Session = Depends(get_db),
                      _: Viewer = Depends(require_role("analyst"))):
    """Districts ranked on an advanced-tier metric alongside public context metrics."""
    rows = db.execute(text("""
        SELECT d.id, d.code, d.name, a.value, a.unit,
               (SELECT value FROM district_stats p WHERE p.district_id = d.id AND p.metric = 'median_household_income' AND p.year = :y) AS income,
               (SELECT value FROM district_stats p WHERE p.district_id = d.id AND p.metric = 'population' AND p.year = :y) AS population
        FROM district_stats a JOIN districts d ON d.id = a.district_id
        WHERE a.metric = :m AND a.year = :y AND a.tier = 'advanced'
        ORDER BY a.value DESC"""), {"m": metric, "y": year})
    return [dict(r) for r in rows.mappings()]


# ------------------------------------------------------------------ admin: data management
@router.post("/admin/imports", status_code=201)
async def import_csv(dataset_type: Literal["district_stats", "bills"] = Form(...), dry_run: bool = Form(False),
                     file: UploadFile = File(...), db: Session = Depends(get_db),
                     admin: Viewer = Depends(require_role("admin"))):
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(413, "File is too large")
    try:
        result = importer.parse(dataset_type, content, db)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if dry_run:
        return {"dry_run": True, "valid_rows": len(result.rows), "errors": result.errors}
    if result.errors:
        raise HTTPException(422, {"message": "Validation failed; nothing was imported", "errors": result.errors})
    import_id = db.execute(
        text("""INSERT INTO data_imports (user_id, dataset_type, filename, rows_imported, rows_rejected)
                VALUES (:u, :t, :f, :n, 0) RETURNING id"""),
        {"u": admin.id, "t": dataset_type, "f": file.filename or "upload.csv", "n": len(result.rows)},
    ).scalar_one()
    importer.store(dataset_type, result.rows, import_id, db)
    audit(db, user_id=admin.id, action="import", entity=dataset_type, entity_id=import_id, detail={"rows": len(result.rows)})
    return {"id": import_id, "rows_imported": len(result.rows)}


@router.get("/admin/imports")
def import_history(db: Session = Depends(get_db), _: Viewer = Depends(require_role("admin"))):
    return [dict(r) for r in db.execute(text("""
        SELECT i.id, i.dataset_type, i.filename, i.rows_imported, i.rows_rejected, i.created_at, u.full_name AS imported_by
        FROM data_imports i LEFT JOIN users u ON u.id = i.user_id ORDER BY i.created_at DESC""")).mappings()]


@router.get("/admin/users")
def users(db: Session = Depends(get_db), _: Viewer = Depends(require_role("admin"))):
    return [dict(r) for r in db.execute(text(
        "SELECT id, email, full_name, role, active, created_at FROM users ORDER BY created_at")).mappings()]


class UserUpdate(BaseModel):
    role: Literal["researcher", "analyst", "admin"] | None = None
    active: bool | None = None


@router.patch("/admin/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db), admin: Viewer = Depends(require_role("admin"))):
    if user_id == admin.id:
        raise HTTPException(400, "Admins cannot change their own role or status")
    current = db.execute(text("SELECT role, active FROM users WHERE id = :id"), {"id": user_id}).mappings().first()
    if not current:
        raise HTTPException(404, "User not found")
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(422, "Nothing to update")
    sets = ", ".join(f"{k} = :{k}" for k in changes)
    db.execute(text(f"UPDATE users SET {sets} WHERE id = :id"), {**changes, "id": user_id})
    audit(db, user_id=admin.id, action="update_user", entity="user", entity_id=user_id,
          detail={"from": dict(current), "to": changes})
    return {"id": user_id, **changes}


@router.get("/admin/audit")
def audit_log(db: Session = Depends(get_db), _: Viewer = Depends(require_role("admin"))):
    return [dict(r) for r in db.execute(text("""
        SELECT a.id, a.action, a.entity, a.entity_id, a.detail, a.created_at, u.full_name AS actor
        FROM audit_log a LEFT JOIN users u ON u.id = a.user_id ORDER BY a.created_at DESC LIMIT 200""")).mappings()]
