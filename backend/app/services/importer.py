"""CSV import with validation for district statistics and bills.

Imports are all-or-nothing: any invalid row rejects the file and returns row-level errors.
Bill imports upsert by (state, session, number); a status change adds a timeline action, which
is what surfaces as an update for users tracking that bill.
"""
import io
from dataclasses import dataclass, field
from datetime import date

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

STAT_COLUMNS = ["district_code", "year", "category", "metric", "value", "unit"]
BILL_COLUMNS = ["state", "number", "title", "summary", "category", "status", "session_year", "introduced_on"]
CATEGORIES = {"population", "transportation", "energy", "environment", "electoral"}
STATUSES = {"introduced", "in_committee", "passed_chamber", "passed_legislature", "signed", "vetoed", "failed"}
MAX_ROWS = 20_000


@dataclass
class Parsed:
    rows: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _frame(content: bytes, required: list[str]) -> pd.DataFrame:
    try:
        df = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    except Exception:
        raise ValueError("Could not parse the file as CSV")
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(missing)}")
    if df.empty:
        raise ValueError("File contains no data rows")
    if len(df) > MAX_ROWS:
        raise ValueError(f"Too many rows; limit is {MAX_ROWS}")
    return df


def _add(result: Parsed, line: int, problems: list[str], row: dict | None) -> None:
    if problems:
        if len(result.errors) < 50:
            result.errors.append(f"Row {line}: " + "; ".join(problems))
    elif row is not None:
        result.rows.append(row)


def parse(dataset_type: str, content: bytes, db: Session) -> Parsed:
    if dataset_type == "district_stats":
        return _parse_stats(_frame(content, STAT_COLUMNS), db)
    return _parse_bills(_frame(content, BILL_COLUMNS), db)


def _parse_stats(df: pd.DataFrame, db: Session) -> Parsed:
    districts = {c.upper(): i for i, c in db.execute(text("SELECT id, code FROM districts"))}
    result, seen = Parsed(), set()
    for line, rec in enumerate(df.to_dict("records"), start=2):
        p = []
        did = districts.get(rec["district_code"].strip().upper())
        if did is None:
            p.append(f"unknown district '{rec['district_code']}'")
        try:
            year = int(rec["year"])
            assert 1990 <= year <= 2100
        except (ValueError, AssertionError):
            p.append(f"invalid year '{rec['year']}'")
            year = None
        category = rec["category"].strip().lower()
        if category not in CATEGORIES:
            p.append(f"invalid category '{rec['category']}'")
        metric = rec["metric"].strip().lower().replace(" ", "_")
        if not metric:
            p.append("metric is empty")
        try:
            value = float(rec["value"])
        except ValueError:
            p.append(f"invalid value '{rec['value']}'")
            value = None
        tier = (rec.get("tier") or "public").strip().lower()
        if tier not in ("public", "advanced"):
            p.append(f"invalid tier '{tier}'")
        if not rec["unit"].strip():
            p.append("unit is empty")
        if not p and (did, year, metric) in seen:
            p.append("duplicate district/year/metric")
        seen.add((did, year, metric))
        _add(result, line, p, {"district_id": did, "year": year, "category": category, "metric": metric,
                               "value": value, "unit": rec["unit"].strip(), "tier": tier})
    return result


def _parse_bills(df: pd.DataFrame, db: Session) -> Parsed:
    states = {c.strip().upper(): i for i, c in db.execute(text("SELECT id, code FROM states"))}
    result, seen = Parsed(), set()
    for line, rec in enumerate(df.to_dict("records"), start=2):
        p = []
        sid = states.get(rec["state"].strip().upper())
        if sid is None:
            p.append(f"unknown state '{rec['state']}'")
        number = rec["number"].strip().upper()
        if not number:
            p.append("number is empty")
        title = rec["title"].strip()
        if not 3 <= len(title) <= 300:
            p.append("title must be 3-300 characters")
        status = rec["status"].strip().lower()
        if status not in STATUSES:
            p.append(f"invalid status '{rec['status']}'")
        try:
            session = int(rec["session_year"])
        except ValueError:
            p.append(f"invalid session_year '{rec['session_year']}'")
            session = None
        try:
            introduced = date.fromisoformat(rec["introduced_on"].strip())
        except ValueError:
            p.append(f"introduced_on must be YYYY-MM-DD, got '{rec['introduced_on']}'")
            introduced = None
        if not p and (sid, session, number) in seen:
            p.append("duplicate bill in file")
        seen.add((sid, session, number))
        _add(result, line, p, {"state_id": sid, "number": number, "title": title, "summary": rec["summary"].strip() or title,
                               "category": rec["category"].strip().lower() or "other", "status": status,
                               "session_year": session, "introduced_on": introduced})
    return result


def store(dataset_type: str, rows: list[dict], import_id: int, db: Session) -> None:
    if dataset_type == "district_stats":
        db.execute(text("""
            INSERT INTO district_stats (district_id, year, category, metric, value, unit, tier, import_id)
            VALUES (:district_id, :year, :category, :metric, :value, :unit, :tier, :import_id)
            ON CONFLICT (district_id, year, metric) DO UPDATE
               SET value = EXCLUDED.value, unit = EXCLUDED.unit, category = EXCLUDED.category,
                   tier = EXCLUDED.tier, import_id = EXCLUDED.import_id"""),
            [{**r, "import_id": import_id} for r in rows])
        return

    for r in rows:
        existing = db.execute(text("""SELECT id, status FROM bills WHERE state_id = :state_id
                                      AND session_year = :session_year AND number = :number"""), r).mappings().first()
        if existing is None:
            bill_id = db.execute(text("""
                INSERT INTO bills (state_id, number, title, summary, category, status, session_year, introduced_on)
                VALUES (:state_id, :number, :title, :summary, :category, :status, :session_year, :introduced_on)
                RETURNING id"""), r).scalar_one()
            db.execute(text("""INSERT INTO bill_actions (bill_id, action_date, description, status)
                               VALUES (:b, :d, 'Introduced (imported)', :s)"""),
                       {"b": bill_id, "d": r["introduced_on"], "s": r["status"]})
            continue
        db.execute(text("""UPDATE bills SET title = :title, summary = :summary, category = :category, status = :status,
                           updated_at = now() WHERE id = :id"""), {**r, "id": existing["id"]})
        if existing["status"] != r["status"]:
            db.execute(text("""INSERT INTO bill_actions (bill_id, action_date, description, status)
                               VALUES (:b, current_date, :t, :s)"""),
                       {"b": existing["id"], "s": r["status"],
                        "t": f"Status changed from {existing['status'].replace('_', ' ')} to {r['status'].replace('_', ' ')}"})
