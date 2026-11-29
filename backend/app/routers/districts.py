"""Public district explorer API: boundaries, statistics, comparisons and trends.

Advanced-tier statistics are filtered by PostgreSQL RLS, so public visitors and researchers
simply never receive those rows; analysts and admins do.
"""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Viewer, get_viewer

router = APIRouter(prefix="/api", tags=["districts"])


def parse_ids(raw: str, limit: int = 6) -> list[int]:
    try:
        ids = [int(x) for x in raw.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(422, "district_ids must be comma-separated integers")
    if not 1 <= len(ids) <= limit:
        raise HTTPException(422, f"Choose between 1 and {limit} districts")
    return ids


@router.get("/states")
def states(db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    return [dict(r) for r in db.execute(text("""
        SELECT s.id, s.code, s.name, count(DISTINCT d.id) AS districts, count(DISTINCT b.id) AS bills
        FROM states s LEFT JOIN districts d ON d.state_id = s.id LEFT JOIN bills b ON b.state_id = s.id
        GROUP BY s.id ORDER BY s.name""")).mappings()]


@router.get("/metrics")
def metrics(db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    rows = db.execute(text("""SELECT metric, category, min(unit) AS unit, min(tier) AS tier,
                                     min(year) AS min_year, max(year) AS max_year
                              FROM district_stats GROUP BY metric, category ORDER BY category, metric"""))
    return [dict(r) for r in rows.mappings()]


@router.get("/districts/geojson")
def districts_geojson(metric: str = "population", year: int = 2025, state: str | None = None,
                      db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    """District boundaries as a GeoJSON FeatureCollection, each with the chosen metric's value."""
    rows = db.execute(
        text("""SELECT d.id, d.code, d.name, s.code AS state, d.geometry, st.value, st.unit,
                       l.name AS legislator, l.party
                FROM districts d JOIN states s ON s.id = d.state_id
                LEFT JOIN district_stats st ON st.district_id = d.id AND st.metric = :m AND st.year = :y
                LEFT JOIN legislators l ON l.district_id = d.id
                WHERE (CAST(:state AS text) IS NULL OR s.code = :state)
                ORDER BY d.code"""),
        {"m": metric, "y": year, "state": state},
    ).mappings()
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "id": r["id"], "geometry": r["geometry"],
             "properties": {k: r[k] for k in ("id", "code", "name", "state", "value", "unit", "legislator", "party")}}
            for r in rows
        ],
    }


@router.get("/districts/{district_id}")
def district(district_id: int, year: int = 2025, db: Session = Depends(get_db), viewer: Viewer = Depends(get_viewer)):
    d = db.execute(
        text("""SELECT d.id, d.code, d.name, s.code AS state, s.name AS state_name,
                       l.id AS legislator_id, l.name AS legislator, l.party
                FROM districts d JOIN states s ON s.id = d.state_id
                LEFT JOIN legislators l ON l.district_id = d.id WHERE d.id = :id"""),
        {"id": district_id},
    ).mappings().first()
    if not d:
        raise HTTPException(404, "District not found")
    stats = db.execute(
        text("""SELECT DISTINCT ON (metric) metric, category, value, unit, tier, year
                FROM district_stats WHERE district_id = :id AND year <= :y
                ORDER BY metric, year DESC"""),
        {"id": district_id, "y": year},
    ).mappings().all()
    sponsored = db.execute(
        text("""SELECT b.id, b.number, b.title, b.status FROM bill_sponsors bs JOIN bills b ON b.id = bs.bill_id
                WHERE bs.legislator_id = :l ORDER BY b.introduced_on DESC LIMIT 10"""),
        {"l": d["legislator_id"]},
    ).mappings().all()
    return {**dict(d), "year": year, "statistics": [dict(s) for s in stats],
            "sponsored_bills": [dict(b) for b in sponsored], "advanced_access": viewer.has_role("analyst")}


def _compare_rows(db: Session, ids: list[int], year: int):
    stmt = text("""SELECT DISTINCT ON (st.district_id, st.metric) d.id AS district_id, d.code, d.name,
                          st.metric, st.category, st.value, st.unit, st.tier, st.year
                   FROM district_stats st JOIN districts d ON d.id = st.district_id
                   WHERE st.district_id IN :ids AND st.year <= :y
                   ORDER BY st.district_id, st.metric, st.year DESC""").bindparams(bindparam("ids", expanding=True))
    return [dict(r) for r in db.execute(stmt, {"ids": ids, "y": year}).mappings()]


@router.get("/districts/compare/table")
def compare(district_ids: str, year: int = 2025, db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    return _compare_rows(db, parse_ids(district_ids), year)


@router.get("/districts/compare/trend")
def trend(district_ids: str, metric: str, start: int = 2016, end: int = 2025,
          db: Session = Depends(get_db), _: Viewer = Depends(get_viewer)):
    stmt = text("""SELECT d.id AS district_id, d.code, st.year, st.value, st.unit
                   FROM district_stats st JOIN districts d ON d.id = st.district_id
                   WHERE st.district_id IN :ids AND st.metric = :m AND st.year BETWEEN :s AND :e
                   ORDER BY st.year, d.code""").bindparams(bindparam("ids", expanding=True))
    return [dict(r) for r in db.execute(stmt, {"ids": parse_ids(district_ids), "m": metric, "s": start, "e": end}).mappings()]


@router.get("/reports/districts.csv")
def district_report(district_ids: str = Query(...), year: int = 2025, db: Session = Depends(get_db),
                    _: Viewer = Depends(get_viewer)):
    """Downloadable comparison report. Contains only rows the caller is allowed to see."""
    rows = _compare_rows(db, parse_ids(district_ids), year)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["code", "name", "category", "metric", "value", "unit", "year", "tier"],
                            extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="civicpulse-districts-{year}.csv"'})
