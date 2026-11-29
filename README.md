# CivicPulse – Legislative Intelligence & District Data Explorer

CivicPulse is a public-facing platform where citizens, lawmakers, policy researchers and advocacy organizations explore legislative, electoral, demographic and environmental data. It combines an interactive district map, a searchable bill database with sponsors, votes and timelines, and analytics dashboards whose depth depends on the user's role.

> **Data notice:** everything bundled here is **sample data** from `backend/app/seed.py`. State names are real, but district boundaries are simplified grids and every legislator, bill and vote is fictional. Load real data (Census TIGER boundaries, ACS statistics, state legislature feeds) through the admin CSV import.

## Features

**1. Interactive district explorer**
- Leaflet map of state house districts drawn from GeoJSON, shaded with a D3 quantize scale for the selected statistic and year
- Click a district (or use the accessible table) to see population, income, transportation, energy, environmental and electoral statistics, its representative and their sponsored bills
- Queue up to six districts and compare them side by side

**2. Legislative intelligence**
- Full-text bill search (PostgreSQL `tsvector`) by title, number or summary, plus filters for state, category, status and introduction date, with pagination
- Bill pages with summary, sponsors, a status timeline and roll-call votes by legislator
- Track bills: the dashboard shows how many new actions each tracked bill has had since you last opened it
- Cross-state comparison: bill counts by stage, enactment rate and bill lists per state for any policy area

**3. Advanced data visualization**
- Recharts line charts for historical trends over a chosen year range, bar charts for comparisons, a stacked chart of legislative progress
- Downloadable CSV reports for district comparisons and bill searches, generated server-side so they contain only data the caller may see

**4. Role-based dashboards**

| Role | Access |
| --- | --- |
| Public visitor (no account) | Map, district statistics, bills, comparisons, CSV reports |
| Researcher (self sign-up) | + track bills with updates, save comparisons |
| Policy analyst | + advanced datasets: energy burden, flood risk, per-capita emissions, voter turnout |
| Administrator | + CSV imports, update history, user role and status management, audit log |

**5. Data management**
- Admin CSV import for district statistics and bills, with a validate-only dry run and row-level error messages; imports are all-or-nothing
- Bill imports upsert by state, session and number. A status change adds a timeline action, which is what notifies users tracking that bill
- Every import is recorded in the update history, and every sensitive action in the audit log
- Public REST API for districts and legislation, documented at `/docs`

## How security works

- **Authentication:** JWT bearer tokens. Self-registration always creates a *researcher*; only admins can grant analyst or admin.
- **Server-side authorization:** the role is read from the database on every request (never trusted from the token), so role changes and deactivation take effect immediately. `require_role()` guards each protected endpoint.
- **PostgreSQL Row-Level Security:** the API connects as `civicpulse_app` (`NOBYPASSRLS`) and sets `app.user_id` and `app.role` per transaction. Policies in [`backend/db/schema.sql`](backend/db/schema.sql) mean:
  - advanced-tier statistics are invisible to public visitors and researchers, including in reports
  - tracked bills and saved comparisons are visible only to their owner
  - import history and the audit log are admin-only; the audit log is append-only
  - only admins can write bills and statistics
- **Sign-up and sign-in** run through two narrow `SECURITY DEFINER` functions, so the `users` table is never readable by anonymous callers.

## Run locally

### Docker

```bash
cp .env.example .env
docker compose up --build
```

Open http://localhost:8080. Browsing needs no account. Demo accounts (password `Password123!`):

| Email | Role |
| --- | --- |
| researcher@civicpulse.dev | researcher |
| analyst@civicpulse.dev | policy analyst |
| admin@civicpulse.dev | administrator |

API docs: http://localhost:8000/docs

### Without Docker

Requires Python 3.12+, Node 22+ and PostgreSQL 16.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
createdb civicpulse
export ADMIN_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/civicpulse
python -m app.migrate && python -m app.seed
uvicorn app.main:app --reload

cd ../frontend
npm install
npm run dev        # http://localhost:5173
```

## Tests

```bash
cd backend && pytest -q              # 12 API tests against a real PostgreSQL
cd frontend && npx playwright test   # end-to-end on desktop and mobile viewports
```

The tests cover public access, rejection of invalid tokens, advanced-tier hiding by RLS, report filtering, bill search and detail, privacy of saved work between researchers, import validation and history, update notifications from bill imports, admin user management, and immediate loss of access after deactivation.

## CSV import formats

**District statistics:** `district_code, year, category, metric, value, unit[, tier]`
category is one of population, transportation, energy, environment, electoral; tier is `public` (default) or `advanced`.

**Bills:** `state, number, title, summary, category, status, session_year, introduced_on`
status is one of introduced, in_committee, passed_chamber, passed_legislature, signed, vetoed, failed; dates are `YYYY-MM-DD`.

## CI/CD

- `.github/workflows/ci.yml` runs backend tests with a PostgreSQL service, the frontend build, and Playwright tests against the running stack.
- `.github/workflows/deploy.yml` is a manual deploy of the API container to Google Cloud Run; configure the secrets listed in the file first.

## Structure

```
backend/app/core       config, RLS-aware sessions, JWT + RBAC, audit helper
backend/app/routers    auth, districts, bills, workspace (researcher/analyst/admin)
backend/app/services   CSV importer with validation
backend/db/schema.sql  tables, full-text index, RLS policies, auth functions
frontend/src/pages     Explorer, Compare, Bills + BillDetail, States, Dashboard, Login
```
