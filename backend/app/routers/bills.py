"""Legislative intelligence: search, detail, cross-state comparison, tracking and updates."""
import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Viewer, get_viewer, require_role

router = APIRouter(prefix="/api", tags=["bills"])

SORTS = {"recent": "b.updated_at DESC, b.introduced_on DESC", "introduced": "b.introduced_on DESC",
         "number": "s.code, b.number"}


def _search(db: Session, q, state, category, status, start, end, sort, limit, offset):
    where, params = ["1=1"], {}
    if q:
        where.append("(b.search @@ websearch_to_tsquery('english', :q) OR b.number ILIKE :like)")
        params.update(q=q, like=f"%{q}%")
    for key, col, val in (("state", "s.code", state), ("category", "b.category", category), ("status", "b.status", status)):
        if val:
            where.append(f"{col} = :{key}")
            params[key] = val
    if start:
        where.append("b.introduced_on >= :start")
        params["start"] = start
    if end:
        where.append("b.introduced_on <= :end")
        params["end"] = end
    order = SORTS.get(sort, SORTS["recent"])
    if q and sort == "relevance":
        order = "ts_rank(b.search, websearch_to_tsquery('english', :q)) DESC"
    sql = f"""SELECT b.id, s.code AS state, b.number, b.title, b.category, b.status, b.session_year, b.introduced_on,
                     (SELECT string_agg(l.name, ', ') FROM bill_sponsors bs JOIN legislators l ON l.id = bs.legislator_id
                       WHERE bs.bill_id = b.id) AS sponsors,
                     count(*) OVER () AS total
              FROM bills b JOIN states s ON s.id = b.state_id
              WHERE {' AND '.join(where)} ORDER BY {order} LIMIT :limit OFFSET :offset"""
    return [dict(r) for r in db.execute(text(sql), {**params, "limit": limit, "offset": offset}).mappings()]


@router.get("/bills")
def search_bills(q: str | None = Query(None, max_length=200), state: str | None = None, category: str | None = None,
                 status: str | None = None, start: date | None = None, end: date | None = None,
                 sort: str = "recent", limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                 db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    rows = _search(db, q, state, category, status, start, end, sort, limit, offset)
    total = rows[0]["total"] if rows else 0
    for r in rows:
        r.pop("total")
    return {"total": total, "results": rows}


@router.get("/bills/facets")
def facets(db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    return {
        "categories": db.execute(text("SELECT DISTINCT category FROM bills ORDER BY 1")).scalars().all(),
        "statuses": ["introduced", "in_committee", "passed_chamber", "passed_legislature", "signed", "vetoed", "failed"],
        "states": [dict(r) for r in db.execute(text("SELECT code, name FROM states ORDER BY name")).mappings()],
    }


@router.get("/bills/compare-states")
def compare_states(category: str | None = None, db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    """Counts of bills per state and status, plus pass rate, for cross-state comparison."""
    rows = db.execute(
        text("""SELECT s.code AS state, s.name, b.status, count(*) AS bills
                FROM bills b JOIN states s ON s.id = b.state_id
                WHERE CAST(:c AS text) IS NULL OR b.category = :c
                GROUP BY s.code, s.name, b.status ORDER BY s.code"""),
        {"c": category},
    ).mappings().all()
    summary: dict[str, dict] = {}
    for r in rows:
        s = summary.setdefault(r["state"], {"state": r["state"], "name": r["name"], "total": 0, "enacted": 0, "by_status": {}})
        s["by_status"][r["status"]] = r["bills"]
        s["total"] += r["bills"]
        if r["status"] == "signed":
            s["enacted"] += r["bills"]
    for s in summary.values():
        s["enactment_rate"] = round(s["enacted"] / s["total"], 2) if s["total"] else 0
    examples = db.execute(
        text("""SELECT s.code AS state, b.id, b.number, b.title, b.status FROM bills b JOIN states s ON s.id = b.state_id
                WHERE CAST(:c AS text) IS NULL OR b.category = :c ORDER BY s.code, b.introduced_on DESC"""),
        {"c": category},
    ).mappings().all()
    return {"states": list(summary.values()), "bills": [dict(e) for e in examples]}


@router.get("/bills/{bill_id}")
def bill_detail(bill_id: int, db: Session = Depends(get_db), viewer: Viewer = Depends(get_viewer)):
    bill = db.execute(
        text("""SELECT b.*, s.code AS state, s.name AS state_name FROM bills b JOIN states s ON s.id = b.state_id
                WHERE b.id = :id"""), {"id": bill_id},
    ).mappings().first()
    if not bill:
        raise HTTPException(404, "Bill not found")
    bill = {k: v for k, v in dict(bill).items() if k != "search"}
    sponsors = db.execute(
        text("""SELECT l.id, l.name, l.party, d.code AS district, bs.is_primary FROM bill_sponsors bs
                JOIN legislators l ON l.id = bs.legislator_id LEFT JOIN districts d ON d.id = l.district_id
                WHERE bs.bill_id = :id ORDER BY bs.is_primary DESC, l.name"""), {"id": bill_id},
    ).mappings().all()
    timeline = db.execute(text("SELECT action_date, description, status FROM bill_actions WHERE bill_id = :id ORDER BY action_date, id"),
                          {"id": bill_id}).mappings().all()
    votes = []
    for v in db.execute(text("SELECT * FROM votes WHERE bill_id = :id ORDER BY vote_date"), {"id": bill_id}).mappings():
        records = db.execute(
            text("""SELECT l.name, l.party, vr.position FROM vote_records vr JOIN legislators l ON l.id = vr.legislator_id
                    WHERE vr.vote_id = :v ORDER BY vr.position DESC, l.name"""), {"v": v["id"]},
        ).mappings().all()
        votes.append({**dict(v), "records": [dict(r) for r in records]})
    tracked = viewer.is_authenticated and db.execute(
        text("SELECT 1 FROM tracked_bills WHERE bill_id = :b"), {"b": bill_id}).first() is not None
    return {**bill, "sponsors": [dict(s) for s in sponsors], "timeline": [dict(t) for t in timeline],
            "votes": votes, "tracked": tracked}


@router.get("/reports/bills.csv")
def bills_report(q: str | None = None, state: str | None = None, category: str | None = None, status: str | None = None,
                 db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    rows = _search(db, q, state, category, status, None, None, "number", 1000, 0)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["state", "number", "title", "category", "status", "session_year",
                                             "introduced_on", "sponsors"], extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="civicpulse-bills.csv"'})


# ------------------------------------------------------------------ tracking (researcher+)
@router.post("/bills/{bill_id}/track", status_code=201)
def track(bill_id: int, db: Session = Depends(get_db), viewer: Viewer = Depends(require_role("researcher"))):
    if not db.execute(text("SELECT 1 FROM bills WHERE id = :b"), {"b": bill_id}).first():
        raise HTTPException(404, "Bill not found")
    db.execute(text("INSERT INTO tracked_bills (user_id, bill_id) VALUES (:u, :b) ON CONFLICT DO NOTHING"),
               {"u": viewer.id, "b": bill_id})
    return {"tracked": True}


@router.delete("/bills/{bill_id}/track", status_code=204)
def untrack(bill_id: int, db: Session = Depends(get_db), _: Viewer = Depends(require_role("researcher"))):
    db.execute(text("DELETE FROM tracked_bills WHERE bill_id = :b"), {"b": bill_id})


@router.get("/me/tracked")
def tracked(db: Session = Depends(get_db), _: Viewer = Depends(require_role("researcher"))):
    """Tracked bills with the number of actions since the user last looked at each one."""
    rows = db.execute(text("""
        SELECT b.id, s.code AS state, b.number, b.title, b.status, t.last_seen_at,
               (SELECT count(*) FROM bill_actions a WHERE a.bill_id = b.id AND a.created_at > t.last_seen_at) AS new_updates,
               (SELECT a.description FROM bill_actions a WHERE a.bill_id = b.id ORDER BY a.action_date DESC, a.id DESC LIMIT 1) AS latest_action
        FROM tracked_bills t JOIN bills b ON b.id = t.bill_id JOIN states s ON s.id = b.state_id
        ORDER BY new_updates DESC, b.updated_at DESC"""))
    return [dict(r) for r in rows.mappings()]


@router.post("/me/tracked/{bill_id}/seen")
def mark_seen(bill_id: int, db: Session = Depends(get_db), _: Viewer = Depends(require_role("researcher"))):
    db.execute(text("UPDATE tracked_bills SET last_seen_at = now() WHERE bill_id = :b"), {"b": bill_id})
    return {"ok": True}
