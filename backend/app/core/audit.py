"""Audit log helper. The API role may insert and (for admins) read entries, never modify them."""
import json

from sqlalchemy import text
from sqlalchemy.orm import Session


def audit(db: Session, *, user_id: int | None, action: str, entity: str,
          entity_id: int | None = None, detail: dict | None = None) -> None:
    db.execute(
        text("""INSERT INTO audit_log (user_id, action, entity, entity_id, detail)
                VALUES (:uid, :action, :entity, :eid, CAST(:detail AS jsonb))"""),
        {"uid": user_id, "action": action, "entity": entity, "eid": entity_id, "detail": json.dumps(detail or {})},
    )
