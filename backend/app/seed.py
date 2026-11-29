"""Load sample states, districts, statistics, legislators, bills and demo users.

ALL legislative, electoral and statistical data here is SYNTHETIC SAMPLE DATA. State names are
real, but district boundaries are simplified grids and every legislator, bill and vote is
fictional. Load real data (e.g. Census TIGER boundaries, ACS statistics, state legislature
feeds) through the admin CSV import or by replacing this script.

Usage:  python -m app.seed
"""
import json
import random
from datetime import date, timedelta

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.core.security import hash_password

# code, name, (west, south, east, north), grid columns x rows
STATES = [
    ("CO", "Colorado", (-109.05, 37.0, -102.04, 41.0), (3, 2)),
    ("WY", "Wyoming", (-111.05, 41.0, -104.05, 45.0), (3, 2)),
    ("NM", "New Mexico", (-109.05, 31.8, -103.0, 37.0), (3, 2)),
]
YEARS = list(range(2016, 2026))

# metric, category, unit, tier, generator(rng, t)
METRICS = [
    ("population", "population", "people", "public", lambda r, t, b: b * 1000 * (1 + 0.011 * t)),
    ("median_household_income", "population", "USD", "public", lambda r, t, b: (52000 + b * 120) * (1 + 0.03 * t)),
    ("transit_commute_share", "transportation", "%", "public", lambda r, t, b: max(0.5, r.uniform(1, 9) - (2 if t in (4, 5) else 0) + 0.1 * t)),
    ("ev_registrations", "transportation", "vehicles", "public", lambda r, t, b: b * 4 * (1.38 ** t) * r.uniform(0.6, 1.4)),
    ("renewable_generation_share", "energy", "%", "public", lambda r, t, b: min(90, r.uniform(10, 35) + 3.1 * t)),
    ("avg_electricity_price", "energy", "cents/kWh", "public", lambda r, t, b: r.uniform(11, 14) * (1 + 0.028 * t)),
    ("pm25", "environment", "ug/m3", "public", lambda r, t, b: r.uniform(4, 11) * (1 - 0.015 * t)),
    ("extreme_heat_days", "environment", "days", "public", lambda r, t, b: r.uniform(5, 40) + 0.8 * t),
    ("energy_burden_pct", "energy", "% of income", "advanced", lambda r, t, b: r.uniform(2, 9) * (1 + 0.01 * t)),
    ("flood_risk_score", "environment", "0-100", "advanced", lambda r, t, b: r.uniform(5, 70) + 0.4 * t),
    ("emissions_per_capita", "environment", "t CO2e", "advanced", lambda r, t, b: r.uniform(9, 22) * (1 - 0.021 * t)),
    ("voter_turnout_pct", "electoral", "%", "advanced", lambda r, t, b: r.uniform(48, 74) + (8 if t % 4 == 0 else 0)),
]

FIRST = ["Maria", "James", "Aisha", "Daniel", "Elena", "Robert", "Priya", "Thomas", "Grace", "Luis", "Hannah",
         "Marcus", "Sofia", "Ethan", "Naomi", "Victor", "Claire", "Owen", "Rosa", "Kevin"]
LAST = ["Alvarez", "Brooks", "Chen", "Delgado", "Ellison", "Fontaine", "Garrison", "Holt", "Iverson", "Jaramillo",
        "Kessler", "Lindqvist", "Morales", "Nakamura", "Ortega", "Pruitt", "Quinlan", "Redbird", "Sandoval", "Whitaker"]

BILL_TEMPLATES = {
    "clean_energy": ["Community Solar Access Act", "Renewable Portfolio Standard Update", "Grid Modernization and Storage Act",
                     "Utility Wildfire Mitigation and Clean Energy Plan"],
    "transportation": ["Electric School Bus Grant Program", "Transit Fare Equity Act", "EV Charging Infrastructure Expansion",
                       "Clean Freight Corridors Act"],
    "buildings": ["Building Performance Standards Act", "Home Electrification Rebate Program", "Energy Code Modernization"],
    "climate_resilience": ["Wildfire Resilience Fund", "Drought and Water Conservation Act", "Extreme Heat Preparedness Act"],
    "environmental_justice": ["Cumulative Impacts Assessment Act", "Air Quality Monitoring in Disproportionately Impacted Communities"],
}
STATUS_PATH = ["introduced", "in_committee", "passed_chamber", "passed_legislature", "signed"]
DEMO_PASSWORD = "Password123!"


def grid(bbox, cols, rows):
    w, s, e, n = bbox
    dx, dy = (e - w) / cols, (n - s) / rows
    for row in range(rows):
        for col in range(cols):
            x0, y0 = w + col * dx, n - (row + 1) * dy
            ring = [[x0, y0], [x0 + dx, y0], [x0 + dx, y0 + dy], [x0, y0 + dy], [x0, y0]]
            yield {"type": "Polygon", "coordinates": [ring]}


def seed(admin_url: str | None = None) -> None:
    engine = create_engine(admin_url or settings.admin_database_url, future=True)
    rng = random.Random(7)
    with engine.begin() as conn:
        if conn.execute(text("SELECT count(*) FROM states")).scalar_one():
            print("Seed data already present; skipping.")
            return

        legislators_by_state: dict[int, list[int]] = {}
        stat_rows = []
        for code, name, bbox, (cols, rows) in STATES:
            state_id = conn.execute(text("INSERT INTO states (code, name) VALUES (:c, :n) RETURNING id"),
                                    {"c": code, "n": name}).scalar_one()
            legislators_by_state[state_id] = []
            for i, geom in enumerate(grid(bbox, cols, rows), start=1):
                dcode = f"{code}-HD-{i:02d}"
                did = conn.execute(
                    text("""INSERT INTO districts (state_id, code, name, chamber, geometry)
                            VALUES (:s, :c, :n, 'house', CAST(:g AS jsonb)) RETURNING id"""),
                    {"s": state_id, "c": dcode, "n": f"{name} House District {i}", "g": json.dumps(geom)},
                ).scalar_one()
                party = rng.choices(["Democratic", "Republican", "Independent"], weights=[45, 45, 10])[0]
                lid = conn.execute(
                    text("INSERT INTO legislators (name, party, state_id, district_id) VALUES (:n, :p, :s, :d) RETURNING id"),
                    {"n": f"{rng.choice(FIRST)} {rng.choice(LAST)}", "p": party, "s": state_id, "d": did},
                ).scalar_one()
                legislators_by_state[state_id].append(lid)

                base = rng.uniform(55, 180)  # thousand residents, also scales income a little
                for metric, category, unit, tier, gen in METRICS:
                    r = random.Random(f"{dcode}-{metric}")
                    for year in YEARS:
                        value = gen(r, year - 2016, base) * rng.uniform(0.98, 1.02)
                        stat_rows.append({"d": did, "y": year, "c": category, "m": metric,
                                          "v": round(value, 2), "u": unit, "t": tier})
                for year in (2018, 2020, 2022, 2024):
                    stat_rows.append({"d": did, "y": year, "c": "electoral", "m": "election_margin_pct",
                                      "v": round(rng.uniform(-30, 30), 1), "u": "% (D minus R)", "t": "public"})
        conn.execute(
            text("""INSERT INTO district_stats (district_id, year, category, metric, value, unit, tier)
                    VALUES (:d, :y, :c, :m, :v, :u, :t)"""),
            stat_rows,
        )

        bill_count = 0
        for state_id, legs in legislators_by_state.items():
            number = 100
            for category, titles in BILL_TEMPLATES.items():
                for title in titles:
                    if rng.random() < 0.25:
                        continue
                    number += rng.randint(3, 40)
                    session = rng.choice([2024, 2025])
                    introduced = date(session, 1, 10) + timedelta(days=rng.randint(0, 60))
                    depth = rng.choices(range(5), weights=[15, 25, 20, 15, 25])[0]
                    status = STATUS_PATH[depth]
                    if depth == 4 and rng.random() < 0.15:
                        status = "vetoed"
                    elif depth == 1 and rng.random() < 0.3:
                        status = "failed"
                    prefix = "HB" if rng.random() < 0.6 else "SB"
                    bill_id = conn.execute(
                        text("""INSERT INTO bills (state_id, number, title, summary, category, status, session_year, introduced_on)
                                VALUES (:s, :num, :t, :sum, :c, :st, :y, :d) RETURNING id"""),
                        {"s": state_id, "num": f"{prefix} {number}", "t": title, "c": category, "st": status, "y": session,
                         "d": introduced, "sum": f"Sample bill. {title} would direct state agencies to set targets, fund "
                                                f"programs and report progress on {category.replace('_', ' ')} goals."},
                    ).scalar_one()
                    bill_count += 1
                    for j, lid in enumerate(rng.sample(legs, k=rng.randint(1, 3))):
                        conn.execute(text("INSERT INTO bill_sponsors VALUES (:b, :l, :p)"), {"b": bill_id, "l": lid, "p": j == 0})

                    day = introduced
                    steps = STATUS_PATH[: depth + 1] if status not in ("vetoed", "failed") else STATUS_PATH[: depth + 1] + [status]
                    labels = {"introduced": "Introduced and referred to committee", "in_committee": "Committee hearing held",
                              "passed_chamber": "Passed first chamber", "passed_legislature": "Passed second chamber",
                              "signed": "Signed by the Governor", "vetoed": "Vetoed by the Governor", "failed": "Postponed indefinitely in committee"}
                    for step in steps:
                        conn.execute(text("INSERT INTO bill_actions (bill_id, action_date, description, status) VALUES (:b, :d, :t, :s)"),
                                     {"b": bill_id, "d": day, "t": labels[step], "s": step})
                        if step in ("passed_chamber", "passed_legislature"):
                            yes = rng.randint(len(legs) // 2 + 1, len(legs))
                            vote_id = conn.execute(
                                text("""INSERT INTO votes (bill_id, vote_date, chamber, motion, yes, no, absent, passed)
                                        VALUES (:b, :d, :c, 'Final passage', :y, :n, 0, true) RETURNING id"""),
                                {"b": bill_id, "d": day, "c": "House" if step == "passed_chamber" else "Senate",
                                 "y": yes, "n": len(legs) - yes},
                            ).scalar_one()
                            positions = ["yes"] * yes + ["no"] * (len(legs) - yes)
                            rng.shuffle(positions)
                            for lid, pos in zip(legs, positions):
                                conn.execute(text("INSERT INTO vote_records VALUES (:v, :l, :p)"), {"v": vote_id, "l": lid, "p": pos})
                        day += timedelta(days=rng.randint(7, 30))

        pw = hash_password(DEMO_PASSWORD)
        for email, full_name, role in [("researcher@civicpulse.dev", "Rita Researcher", "researcher"),
                                       ("researcher2@civicpulse.dev", "Ravi Second", "researcher"),
                                       ("analyst@civicpulse.dev", "Ana Analyst", "analyst"),
                                       ("admin@civicpulse.dev", "Adam Admin", "admin")]:
            conn.execute(text("INSERT INTO users (email, password_hash, full_name, role) VALUES (:e, :p, :f, :r)"),
                         {"e": email, "p": pw, "f": full_name, "r": role})
    engine.dispose()
    print(f"Seeded {len(STATES)} states, {sum(c * r for *_, (c, r) in STATES)} districts, {len(stat_rows)} statistics, "
          f"{bill_count} bills and demo users (password: {DEMO_PASSWORD}).")


if __name__ == "__main__":
    seed()
