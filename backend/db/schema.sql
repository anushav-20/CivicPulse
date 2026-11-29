-- CivicPulse schema with PostgreSQL Row-Level Security.
-- Public reference data (states, districts, public stats, bills) is readable by everyone.
-- Per-user rows, advanced datasets and admin tables are protected by policies.

CREATE OR REPLACE FUNCTION app_user_id() RETURNS int LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.user_id', true), '')::int $$;

CREATE OR REPLACE FUNCTION app_role() RETURNS text LANGUAGE sql STABLE AS
$$ SELECT COALESCE(NULLIF(current_setting('app.role', true), ''), 'public') $$;

CREATE TABLE IF NOT EXISTS users (
    id             serial PRIMARY KEY,
    email          text NOT NULL UNIQUE,
    password_hash  text NOT NULL,
    full_name      text NOT NULL,
    role           text NOT NULL DEFAULT 'researcher' CHECK (role IN ('researcher', 'analyst', 'admin')),
    active         boolean NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS states (
    id    serial PRIMARY KEY,
    code  char(2) NOT NULL UNIQUE,
    name  text NOT NULL
);

CREATE TABLE IF NOT EXISTS districts (
    id        serial PRIMARY KEY,
    state_id  int NOT NULL REFERENCES states(id),
    code      text NOT NULL UNIQUE,          -- e.g. CO-HD-03
    name      text NOT NULL,
    chamber   text NOT NULL CHECK (chamber IN ('house', 'senate')),
    geometry  jsonb NOT NULL                 -- GeoJSON Polygon / MultiPolygon
);

CREATE TABLE IF NOT EXISTS district_stats (
    id           bigserial PRIMARY KEY,
    district_id  int NOT NULL REFERENCES districts(id) ON DELETE CASCADE,
    year         int NOT NULL,
    category     text NOT NULL CHECK (category IN ('population', 'transportation', 'energy', 'environment', 'electoral')),
    metric       text NOT NULL,
    value        double precision NOT NULL,
    unit         text NOT NULL,
    tier         text NOT NULL DEFAULT 'public' CHECK (tier IN ('public', 'advanced')),
    import_id    int,
    UNIQUE (district_id, year, metric)
);
CREATE INDEX IF NOT EXISTS ix_stats_metric_year ON district_stats (metric, year);

CREATE TABLE IF NOT EXISTS legislators (
    id           serial PRIMARY KEY,
    name         text NOT NULL,
    party        text NOT NULL,
    state_id     int NOT NULL REFERENCES states(id),
    district_id  int REFERENCES districts(id)
);

CREATE TABLE IF NOT EXISTS bills (
    id             serial PRIMARY KEY,
    state_id       int NOT NULL REFERENCES states(id),
    number         text NOT NULL,
    title          text NOT NULL,
    summary        text NOT NULL,
    category       text NOT NULL,
    status         text NOT NULL CHECK (status IN ('introduced', 'in_committee', 'passed_chamber',
                                                    'passed_legislature', 'signed', 'vetoed', 'failed')),
    session_year   int NOT NULL,
    introduced_on  date NOT NULL,
    updated_at     timestamptz NOT NULL DEFAULT now(),
    search         tsvector GENERATED ALWAYS AS (
                     setweight(to_tsvector('english', coalesce(number, '') || ' ' || title), 'A') ||
                     setweight(to_tsvector('english', summary), 'B')) STORED,
    UNIQUE (state_id, session_year, number)
);
CREATE INDEX IF NOT EXISTS ix_bills_search ON bills USING gin (search);

CREATE TABLE IF NOT EXISTS bill_sponsors (
    bill_id        int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    legislator_id  int NOT NULL REFERENCES legislators(id),
    is_primary     boolean NOT NULL DEFAULT false,
    PRIMARY KEY (bill_id, legislator_id)
);

CREATE TABLE IF NOT EXISTS bill_actions (
    id           serial PRIMARY KEY,
    bill_id      int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    action_date  date NOT NULL,
    description  text NOT NULL,
    status       text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS votes (
    id         serial PRIMARY KEY,
    bill_id    int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    vote_date  date NOT NULL,
    chamber    text NOT NULL,
    motion     text NOT NULL,
    yes        int NOT NULL,
    no         int NOT NULL,
    absent     int NOT NULL DEFAULT 0,
    passed     boolean NOT NULL
);

CREATE TABLE IF NOT EXISTS vote_records (
    vote_id        int NOT NULL REFERENCES votes(id) ON DELETE CASCADE,
    legislator_id  int NOT NULL REFERENCES legislators(id),
    position       text NOT NULL CHECK (position IN ('yes', 'no', 'absent')),
    PRIMARY KEY (vote_id, legislator_id)
);

CREATE TABLE IF NOT EXISTS tracked_bills (
    user_id       int NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bill_id       int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, bill_id)
);

CREATE TABLE IF NOT EXISTS saved_comparisons (
    id            serial PRIMARY KEY,
    user_id       int NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name          text NOT NULL,
    district_ids  int[] NOT NULL,
    metric        text NOT NULL,
    notes         text,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS data_imports (
    id             serial PRIMARY KEY,
    user_id        int REFERENCES users(id),
    dataset_type   text NOT NULL CHECK (dataset_type IN ('district_stats', 'bills')),
    filename       text NOT NULL,
    rows_imported  int NOT NULL,
    rows_rejected  int NOT NULL,
    errors         jsonb NOT NULL DEFAULT '[]',
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          bigserial PRIMARY KEY,
    user_id     int REFERENCES users(id),
    action      text NOT NULL,
    entity      text NOT NULL,
    entity_id   int,
    detail      jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- Row-Level Security
ALTER TABLE users              ENABLE ROW LEVEL SECURITY;
ALTER TABLE district_stats     ENABLE ROW LEVEL SECURITY;
ALTER TABLE tracked_bills      ENABLE ROW LEVEL SECURITY;
ALTER TABLE saved_comparisons  ENABLE ROW LEVEL SECURITY;
ALTER TABLE data_imports       ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log          ENABLE ROW LEVEL SECURITY;
ALTER TABLE bills              ENABLE ROW LEVEL SECURITY;
ALTER TABLE bill_actions       ENABLE ROW LEVEL SECURITY;

-- Users see their own row; admins see and manage everyone.
DROP POLICY IF EXISTS users_self ON users;
CREATE POLICY users_self ON users
    USING (id = app_user_id() OR app_role() = 'admin')
    WITH CHECK (app_role() = 'admin');

-- Advanced-tier datasets are only visible to policy analysts and administrators.
DROP POLICY IF EXISTS stats_read ON district_stats;
CREATE POLICY stats_read ON district_stats FOR SELECT
    USING (tier = 'public' OR app_role() IN ('analyst', 'admin'));
DROP POLICY IF EXISTS stats_write ON district_stats;
CREATE POLICY stats_write ON district_stats FOR ALL
    USING (app_role() = 'admin') WITH CHECK (app_role() = 'admin');

-- Bills are public; only admins can write them (via CSV import).
DROP POLICY IF EXISTS bills_read ON bills;
CREATE POLICY bills_read ON bills FOR SELECT USING (true);
DROP POLICY IF EXISTS bills_write ON bills;
CREATE POLICY bills_write ON bills FOR ALL USING (app_role() = 'admin') WITH CHECK (app_role() = 'admin');
DROP POLICY IF EXISTS actions_read ON bill_actions;
CREATE POLICY actions_read ON bill_actions FOR SELECT USING (true);
DROP POLICY IF EXISTS actions_write ON bill_actions;
CREATE POLICY actions_write ON bill_actions FOR ALL USING (app_role() = 'admin') WITH CHECK (app_role() = 'admin');

-- Saved work is private to the user who created it.
DROP POLICY IF EXISTS tracked_owner ON tracked_bills;
CREATE POLICY tracked_owner ON tracked_bills
    USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
DROP POLICY IF EXISTS comparisons_owner ON saved_comparisons;
CREATE POLICY comparisons_owner ON saved_comparisons
    USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());

DROP POLICY IF EXISTS imports_admin ON data_imports;
CREATE POLICY imports_admin ON data_imports
    USING (app_role() = 'admin') WITH CHECK (app_role() = 'admin');

DROP POLICY IF EXISTS audit_read ON audit_log;
CREATE POLICY audit_read ON audit_log FOR SELECT USING (app_role() = 'admin');
DROP POLICY IF EXISTS audit_insert ON audit_log;
CREATE POLICY audit_insert ON audit_log FOR INSERT WITH CHECK (user_id IS NULL OR user_id = app_user_id());

-- Sign-up and sign-in happen before the caller has an identity, so they go through two narrow
-- SECURITY DEFINER functions instead of opening the users table to anonymous callers.
CREATE OR REPLACE FUNCTION register_user(p_email text, p_hash text, p_name text)
RETURNS int LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE new_id int;
BEGIN
    INSERT INTO users (email, password_hash, full_name, role)
    VALUES (lower(p_email), p_hash, p_name, 'researcher')   -- self-service accounts are always researchers
    RETURNING id INTO new_id;
    RETURN new_id;
END $$;

CREATE OR REPLACE FUNCTION login_lookup(p_email text)
RETURNS TABLE (id int, password_hash text, active boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT u.id, u.password_hash, u.active FROM users u WHERE u.email = lower(p_email)
$$;
