# CivicPulse – Legislative Intelligence & District Data Explorer

CivicPulse is a public-facing platform where citizens, lawmakers, policy researchers and advocacy organizations explore legislative, electoral, demographic and environmental data. It combines a **legislative database**, an **interactive district map** and an **analytics dashboard**, and shows more or less data depending on who is signed in.

The repository has three parts:

1. **Web app (`/frontend`)**: React + TypeScript with a district explorer (map + table), district comparison with historical trends, bill search and bill pages, a cross-state comparison, and role-based dashboards.
2. **Backend API (`/backend/app`)**: Python + FastAPI. Public endpoints need no account; signed-in features use JWT and server-side role checks. Includes CSV import with validation and downloadable reports.
3. **Database (`/backend/db/schema.sql`)**: PostgreSQL with full-text search and **Row-Level Security** that hides advanced datasets and private user data at the database level.

> **Stack:** React 19 · TypeScript · Vite · Tailwind CSS · React Router · Leaflet (GeoJSON) · D3 (scales) · Recharts · Python 3.12 · FastAPI · SQLAlchemy · PostgreSQL 16 (RLS, `tsvector`) · Pandas · JWT · bcrypt · Pytest · Playwright · Docker · GitHub Actions · Google Cloud Run

Two ways to run it:

| Mode | What runs | Use it for |
| --- | --- | --- |
| **Docker** (recommended) | PostgreSQL + API + web app via `docker compose up` | Reviewers: one command, seeded with sample data and demo users |
| **Local dev** | `uvicorn` + `npm run dev` against your own PostgreSQL | Development with hot reload |

> **Data notice:** everything bundled is **sample data** from `backend/app/seed.py`. State names are real, but district boundaries are simplified grids and every legislator, bill and vote is fictional. Load real data (Census TIGER boundaries, ACS statistics, state legislature feeds) through the admin CSV import.

---

## Contents

- [Why I built this](#why-i-built-this)
- [Screenshots](#screenshots)
- [Features](#features)
- [Roles](#roles)
- [Backend API](#backend-api)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [State management](#state-management)
- [Getting started](#getting-started)
- [Scripts](#scripts)
- [Testing](#testing)
- [Data formats](#data-formats)
- [Project structure](#project-structure)
- [Security](#security)
- [Deployment](#deployment)
- [Configuration](#configuration)
- [Extending the project](#extending-the-project)
- [Future improvements](#future-improvements)
- [Further documentation](#further-documentation)

---

## Why I built this

I built CivicPulse to practise the kind of product civic-data and climate-policy organizations publish: a public tool that turns district and legislative records into something anyone can explore. I wanted it to show:

- **Public by default, private where it matters**: anyone can browse without an account, while saved work and advanced datasets are protected by the database, not just hidden in the UI.
- **Geographic data done properly**: districts are GeoJSON polygons, shaded by any statistic, with an accessible table that offers the same information without the map.
- **Legislative data people can follow**: full-text search, status timelines, roll-call votes, cross-state comparison and tracking with update counts.
- **Data management**: admins import new statistics and bills from CSV with a dry run, row-level errors and an update history.
- **Quality you can verify**: API tests against a real PostgreSQL, browser tests on desktop and mobile, CI and Docker.

---

## Screenshots

| District explorer | District comparison + trends |
| --- | --- |
| ![Explorer](docs/screenshots/explorer.png) | ![Compare](docs/screenshots/compare.png) |

| Bill search | Bill detail: timeline, votes, sponsors |
| --- | --- |
| ![Bills](docs/screenshots/bills.png) | ![Bill detail](docs/screenshots/bill-detail.png) |

| Compare legislation across states | Admin dashboard (advanced data, imports, users) | Mobile |
| --- | --- | --- |
| ![States](docs/screenshots/states.png) | ![Admin](docs/screenshots/admin-dashboard.png) | ![Mobile](docs/screenshots/mobile.png) |

> Map tiles come from OpenStreetMap and load in a normal browser. They are blank in the screenshots because the capture environment had no internet access.

---

## Features

| Area | Features |
| --- | --- |
| **Interactive district explorer** | Leaflet map of state house districts from **GeoJSON** · shaded with a **D3 quantize scale** for any statistic and year · state filter · tooltip per district · ranked, keyboard-accessible district table · district panel with population, income, transportation, energy, environmental and electoral statistics · representative and their sponsored bills |
| **District comparison** | Queue up to 6 districts from anywhere in the app · **historical trend** line chart over a chosen year range · latest-value bar chart · side-by-side table of every statistic · **downloadable CSV report** |
| **Legislative intelligence** | **Full-text search** (`tsvector` + `websearch_to_tsquery`) over title, number and summary · filters for state, category, status and introduction date · pagination · bill page with summary, sponsors, **status timeline** and **roll-call votes** by legislator · **CSV export** of any search |
| **Cross-state comparison** | Bills by stage per state (stacked chart) · enactment rate · bill lists per state · filter by policy area |
| **Tracking & updates** | Researchers track bills · the dashboard shows the **number of new actions** since each bill was last opened · status changes from data imports create those updates |
| **Role-based dashboards** | One dashboard whose sections depend on the role: tracked bills and saved comparisons (researcher) · advanced datasets ranked by district (analyst) · imports, update history, users and audit log (admin) |
| **Data management** | Admin CSV import for **district statistics** and **bills** · **validate-only dry run** · row-level errors · all-or-nothing imports · bill upserts by state, session and number · **update history** · public REST API documented at `/docs` |
| **Security** | JWT auth · self sign-up always creates a researcher · **role re-read from the database on every request** · deactivation takes effect immediately · **PostgreSQL RLS** for advanced data, saved work, imports and audit log · append-only audit log |

## Roles

| Role | Access |
| --- | --- |
| **Public visitor** (no account) | Map, district statistics, bills, cross-state comparison, district comparison, CSV reports |
| **Researcher** (self sign-up) | + track bills with updates · save comparisons |
| **Policy analyst** | + advanced datasets: energy burden, flood risk, per-capita emissions, voter turnout |
| **Administrator** | + CSV imports · update history · user roles and activation · audit log |

---

## Backend API

| Concern | Implementation |
| --- | --- |
| **Public access** | `get_viewer` returns a *public* viewer when there is no token, so the same endpoints serve visitors and signed-in users · an **invalid** token is rejected, never silently downgraded |
| **Auth** | bcrypt + JWT · sign-up and sign-in run through two **`SECURITY DEFINER`** functions, so anonymous callers can never read the `users` table |
| **Authorization** | `require_role("researcher" / "analyst" / "admin")` on protected endpoints · the role comes from the database each request, not from the token · admins cannot change their own role |
| **Row-Level Security** | API connects as `civicpulse_app` (`NOBYPASSRLS`) · each transaction sets `app.user_id` and `app.role` · advanced-tier rows are invisible below analyst · tracked bills and saved comparisons are owner-only · imports and audit log are admin-only |
| **Reports** | CSV reports are generated server-side from RLS-filtered queries, so a report can never include data the caller couldn't see |
| **Search** | Generated `tsvector` column with weights (title and number above summary) and a GIN index |
| **Imports** | Pandas parsing · per-row validation (unknown district/state, year, category, status, date format, duplicates) · up to 50 row errors returned · `ON CONFLICT` upserts · history in `data_imports` |
| **Audit** | Logins, registrations, imports and user changes are logged · API role has no `UPDATE`/`DELETE` on `audit_log` |

### Main endpoints

| Method | Path | Who |
| --- | --- | --- |
| `GET` | `/api/districts/geojson`, `/api/districts/{id}` | public |
| `GET` | `/api/districts/compare/table`, `/api/districts/compare/trend` | public |
| `GET` | `/api/bills`, `/api/bills/{id}`, `/api/bills/compare-states` | public |
| `GET` | `/api/reports/districts.csv`, `/api/reports/bills.csv` | public (filtered by role) |
| `POST/DELETE` | `/api/bills/{id}/track`, `GET /api/me/tracked` | researcher+ |
| `GET/POST/DELETE` | `/api/me/comparisons` | researcher+ |
| `GET` | `/api/advanced/rankings` | analyst+ |
| `POST/GET` | `/api/admin/imports` | admin |
| `GET/PATCH` | `/api/admin/users`, `GET /api/admin/audit` | admin |

---

## How it works

### 1. System overview

```mermaid
flowchart LR
    V[Visitor] --> W[React app]
    R[Researcher / analyst / admin] -->|JWT| W
    W -->|/api| A[FastAPI]
    A -->|"SET app.user_id, app.role<br/>as civicpulse_app"| P[(PostgreSQL<br/>RLS + full-text search)]
    ADM[Admin CSV upload] --> A
```

### 2. What a user does

```mermaid
flowchart TD
    O[Open CivicPulse - no account needed] --> M[District explorer: pick statistic, year, state]
    M --> D[District panel: stats, representative, sponsored bills]
    D --> Q[Add to compare]
    Q --> C[Compare: trends, table, CSV report]
    O --> B[Bill search with filters]
    B --> BD[Bill page: timeline, votes, sponsors]
    O --> S[Compare states by policy area]
    BD --> L{Signed in?}
    L -->|no| LI[Sign in or register as researcher]
    L -->|yes| T[Track bill]
    T --> DB[My dashboard: tracked bills with new-update counts]
    C --> SV[Save comparison]
    SV --> DB
```

### 3. How the same request returns different data

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as FastAPI
    participant DB as PostgreSQL
    B->>API: GET /api/districts/12 (no token / researcher / analyst)
    API->>API: get_viewer: role = public, researcher or analyst
    API->>DB: set_config('app.role', role)
    API->>DB: SELECT ... FROM district_stats WHERE district_id = 12
    Note over DB: policy: tier = 'public' OR app_role() IN ('analyst','admin')
    DB-->>API: public rows (+ advanced rows for analysts)
    API-->>B: statistics the caller is allowed to see
```

### 4. Bill lifecycle

```mermaid
stateDiagram-v2
    [*] --> introduced
    introduced --> in_committee
    in_committee --> failed: postponed indefinitely
    in_committee --> passed_chamber: floor vote
    passed_chamber --> passed_legislature: second chamber vote
    passed_legislature --> signed
    passed_legislature --> vetoed
    signed --> [*]
    vetoed --> [*]
    failed --> [*]
```

Each transition is a row in `bill_actions`, which drives the timeline on the bill page and the update counts on tracked bills.

### 5. Admin import and tracker updates

```mermaid
sequenceDiagram
    participant A as Admin
    participant API as FastAPI
    participant DB as PostgreSQL
    participant R as Researcher
    A->>API: POST /api/admin/imports (bills.csv, dry_run=true)
    API-->>A: valid rows + row-level errors
    A->>API: POST /api/admin/imports (bills.csv)
    API->>DB: upsert bills, and on a status change INSERT bill_actions
    API->>DB: INSERT data_imports + audit_log
    R->>API: GET /api/me/tracked
    API->>DB: count actions newer than last_seen_at
    API-->>R: "1 new" badge on the bill
```

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        P[Explorer · Compare · Bills · States · Dashboard · Login]
        S[SessionProvider: user, role, compare queue]
        P --> S
    end
    subgraph API[FastAPI]
        A1[auth] --- A2[districts] --- A3[bills] --- A4[workspace]
        SEC[security.py: get_viewer + require_role]
        IMP[services/importer.py]
    end
    subgraph PG[PostgreSQL]
        D1[(states · districts · district_stats)]
        D2[(legislators · bills · bill_sponsors · bill_actions · votes · vote_records)]
        D3[(users · tracked_bills · saved_comparisons · data_imports · audit_log)]
    end
    P -->|/api| API
    A4 --> IMP
    API --> PG
```

```mermaid
erDiagram
    states ||--o{ districts : contains
    districts ||--o{ district_stats : measured_by
    districts ||--o| legislators : represented_by
    states ||--o{ bills : considers
    bills ||--o{ bill_sponsors : has
    legislators ||--o{ bill_sponsors : sponsors
    bills ||--o{ bill_actions : timeline
    bills ||--o{ votes : has
    votes ||--o{ vote_records : records
    users ||--o{ tracked_bills : tracks
    users ||--o{ saved_comparisons : saves
    users ||--o{ data_imports : runs
```

---

## State management

| State | Where it lives | Why |
| --- | --- | --- |
| User and role | `lib/session.tsx` (React context) | Decides navigation and dashboard sections |
| District comparison queue | Session context, persisted to `sessionStorage` | Built up across the map, bill pages and dashboard |
| Bill search filters and page | The URL (`?state=CO&status=signed&page=2`) | Shareable, bookmarkable, survives reloads and the back button |
| Server data | `useApi` hook per component | Each view fetches only what it shows |
| Tracked bills, saved comparisons | PostgreSQL (owner-only rows) | Available on any device after sign-in |

---

## Getting started

### Docker

```bash
cp .env.example .env
docker compose up --build
```

Open http://localhost:8080. Browsing needs no account. API docs: http://localhost:8000/docs

| Email (password `Password123!`) | Role |
| --- | --- |
| researcher@civicpulse.dev | Researcher |
| analyst@civicpulse.dev | Policy analyst |
| admin@civicpulse.dev | Administrator |

### Local development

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

---

## Scripts

| Command | Description |
| --- | --- |
| `python -m app.migrate` | Create the API role, apply the schema, RLS policies and grants |
| `python -m app.seed` | Load sample states, districts, statistics, bills, votes and demo users |
| `uvicorn app.main:app --reload` | Start the API with hot reload |
| `pytest -q` | Run the 12 backend tests against PostgreSQL |
| `npm run dev` | Start the web app |
| `npm run build` | Type-check and build into `frontend/dist/` |
| `npm run preview` | Serve the production build |
| `npx playwright test` | End-to-end tests on desktop and mobile |
| `docker compose up --build` | Run the full stack |

---

## Testing

| Layer | Tool | What is covered |
| --- | --- | --- |
| API | **Pytest** against PostgreSQL with the real schema and RLS | public browsing · invalid tokens rejected · district detail, comparison, trend and report · **advanced data hidden from public and researchers, including in CSV reports** · bill search, filters and detail · cross-state comparison · **tracked bills and saved comparisons private between researchers** · only admins can import · import validation, dry run and history · **bill import creates updates for trackers** · admin user management and audit log · **deactivated users lose access immediately** |
| Browser | **Playwright** on Desktop Chrome and Pixel 7 | public visitor explores and compares districts · bill search and detail · analyst vs admin dashboards |
| CI | **GitHub Actions** | backend tests → frontend build → Playwright against the running stack |

---

## Data formats

**District statistics:** `district_code, year, category, metric, value, unit[, tier]`
`category` is one of population, transportation, energy, environment, electoral; `tier` is `public` (default) or `advanced`.

**Bills:** `state, number, title, summary, category, status, session_year, introduced_on`
`status` is one of introduced, in_committee, passed_chamber, passed_legislature, signed, vetoed, failed. Dates are `YYYY-MM-DD`.

---

## Project structure

```
civicpulse/
├── backend/
│   ├── app/
│   │   ├── core/          # config, RLS-aware sessions, JWT + roles, audit
│   │   ├── routers/       # auth, districts, bills, workspace (researcher / analyst / admin)
│   │   ├── services/      # importer.py: CSV validation and upserts
│   │   ├── main.py · migrate.py · seed.py
│   ├── db/schema.sql      # tables, full-text index, RLS policies, auth functions
│   └── tests/
├── frontend/
│   ├── src/
│   │   ├── components/    # Layout, StatusBadge, UI primitives
│   │   ├── lib/           # api client, session context, data hook
│   │   └── pages/         # Explorer, Compare, Bills (+ BillDetail), States, Dashboard, Login
│   └── e2e/
├── docs/screenshots/
├── .github/workflows/     # ci.yml, deploy.yml
└── docker-compose.yml
```

---

## Security

The API is built so that data access is enforced by the database as well as by the application code:

- **Row-Level Security.** `backend/db/schema.sql` enables PostgreSQL Row-Level Security, and the API connects as a non-owner role (`APP_DB_ROLE`) so the policies apply. Migrations and seeding use a separate owner connection.
- **Passwords** are hashed with **bcrypt**.
- **Tokens** are signed JWTs (HS256) that expire after `JWT_EXPIRE_MINUTES` (default 12 hours); invalid or expired tokens get a 401.
- **Role checks** are applied per route (`require_role`) on top of the row-level policies.
- **CORS** is an allow-list from `CORS_ORIGINS`, not a wildcard.
- **Headers:** the API sends `X-Content-Type-Options: nosniff` and `X-Frame-Options: DENY`; the web container's nginx also sends `Referrer-Policy: strict-origin-when-cross-origin`.
- **Audit log:** sensitive actions are recorded through `backend/app/core/audit.py`.
- **Uploads** are limited by `MAX_UPLOAD_BYTES` (5 MB by default). Imports are all-or-nothing: an invalid row rejects the file and returns row-level errors.
- **Secrets** come from the environment. The built-in default `JWT_SECRET` (`change-me-in-production`) is only for local use and **must be replaced**; the deploy workflow reads it from Google Secret Manager.
- **Not implemented:** login rate limiting or account lockout.

## Deployment

`docker-compose.yml` starts the whole stack: PostgreSQL 16, a one-shot `migrate` service (migrations and seed data), the API on port 8000 and the web app (nginx) on port 8080.

```bash
docker compose up --build
# Web → http://localhost:8080   API → http://localhost:8000/docs
```

**CI** (`.github/workflows/ci.yml`) runs the backend tests, builds the frontend and runs the Playwright end-to-end tests against the running stack.

**Cloud Run:** `.github/workflows/deploy.yml` builds the images and deploys the API and web app to Google Cloud Run. It is a manual workflow (`workflow_dispatch`) that needs these repository secrets: `GCP_PROJECT_ID`, `GCP_REGION`, `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_SERVICE_ACCOUNT`, and Secret Manager entries `civicpulse-database-url` and `civicpulse-jwt-secret`.

## Configuration

Settings are read from environment variables in `backend/app/core/config.py` (see `.env.example`).

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://civicpulse_app:...@localhost:5432/civicpulse` | Runtime connection, made as a non-owner role so Row-Level Security applies |
| `ADMIN_DATABASE_URL` | `postgresql+psycopg://postgres:...@localhost:5432/civicpulse` | Owner connection used only for migrations and seeding |
| `APP_DB_ROLE` / `APP_DB_PASSWORD` | `civicpulse_app` | Role the API connects as |
| `JWT_SECRET` | `change-me-in-production` | Signing key for access tokens. **Must be replaced** |
| `JWT_EXPIRE_MINUTES` | `720` | Token lifetime (12 hours) |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins |
| `MAX_UPLOAD_BYTES` | 5 MB | Upload size limit |

## Extending the project

- **New API area:** add a router module under `backend/app/routers/` and include it in `backend/app/main.py`.
- **New table:** add it to `backend/db/schema.sql` together with its Row-Level Security policy, then cover it in `backend/tests/`.
- **New screen:** add a feature under `frontend/src/` and a Playwright test under `frontend/e2e/`.

## Future improvements

1. **Real boundaries and data**: load Census TIGER district shapes and ACS statistics, and store geometry in **PostGIS**.
2. **Live legislative feeds** (e.g. state legislature APIs) on a schedule instead of CSV uploads.
3. **Email and push notifications** for tracked bills, not only in-app counts.
4. **Senate districts** and multi-member chambers.
5. **Map accessibility**: keyboard navigation between district polygons, not only through the table.
6. **Vector tiles** for faster maps with thousands of districts.
7. **Alembic migrations** and **OpenTelemetry** tracing.

## Further documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): layers, data flow and how the pieces fit together
- [`CONTRIBUTING.md`](CONTRIBUTING.md): workflow, conventions and the pull request checklist
- [`CHANGELOG.md`](CHANGELOG.md)
