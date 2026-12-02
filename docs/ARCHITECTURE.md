# Architecture

This document collects the architecture sections of the [README](../README.md) in one place for someone about to change CivicPulse.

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

## Data formats

**District statistics:** `district_code, year, category, metric, value, unit[, tier]`
`category` is one of population, transportation, energy, environment, electoral; `tier` is `public` (default) or `advanced`.

**Bills:** `state, number, title, summary, category, status, session_year, introduced_on`
`status` is one of introduced, in_committee, passed_chamber, passed_legislature, signed, vetoed, failed. Dates are `YYYY-MM-DD`.

---
