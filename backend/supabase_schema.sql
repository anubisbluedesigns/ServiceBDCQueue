-- ============================================================
-- Service BDC Queue -- PostgreSQL schema for Supabase
-- Converted from actual Snowflake CALL_LOGGER_DB.SERVICE_BDC columns
-- ============================================================

-- STORES
CREATE TABLE IF NOT EXISTS stores (
    store_id    INTEGER PRIMARY KEY,
    store_name  TEXT NOT NULL,
    store_code  TEXT,
    is_active   BOOLEAN DEFAULT TRUE,
    created_at  TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- AGENTS
CREATE TABLE IF NOT EXISTS agents (
    agent_id    INTEGER PRIMARY KEY,
    store_id    INTEGER REFERENCES stores(store_id),
    first_name  TEXT,
    last_name   TEXT,
    email       TEXT,
    role        TEXT DEFAULT 'agent',
    is_spanish  BOOLEAN DEFAULT FALSE,
    is_active   BOOLEAN DEFAULT TRUE,
    created_at  TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- LIST TYPE CONFIG
CREATE TABLE IF NOT EXISTS list_type_config (
    list_type_id            INTEGER PRIMARY KEY,
    store_id                INTEGER REFERENCES stores(store_id),
    list_name               TEXT NOT NULL,
    list_code               TEXT,
    priority_order          INTEGER DEFAULT 99,
    min_days_between_calls  INTEGER DEFAULT 0,
    is_active               BOOLEAN DEFAULT TRUE,
    updated_by              INTEGER,
    updated_at              TIMESTAMPTZ,
    header_fingerprint      TEXT,
    append_only             BOOLEAN DEFAULT FALSE,
    is_append_only          BOOLEAN DEFAULT FALSE
);

-- RECORDS
CREATE TABLE IF NOT EXISTS records (
    record_id           BIGSERIAL PRIMARY KEY,
    store_id            INTEGER REFERENCES stores(store_id),
    vin                 TEXT,
    customer_first      TEXT,
    customer_last       TEXT,
    phone_primary       TEXT,
    phone_cell          TEXT,
    phone_evening       TEXT,
    email               TEXT,
    vehicle_year        INTEGER,
    vehicle_make        TEXT,
    vehicle_model       TEXT,
    vehicle_mileage     INTEGER,
    is_spanish          BOOLEAN DEFAULT FALSE,
    is_dnc              BOOLEAN DEFAULT FALSE,
    is_suppressed       BOOLEAN DEFAULT FALSE,
    suppression_reason  TEXT,
    extra_fields        JSONB,
    first_seen_at       TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    last_updated_at     TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_records_vin_store ON records(vin, store_id);

-- LIST UPLOADS
CREATE TABLE IF NOT EXISTS list_uploads (
    upload_id       BIGSERIAL PRIMARY KEY,
    store_id        INTEGER REFERENCES stores(store_id),
    list_type_id    INTEGER REFERENCES list_type_config(list_type_id),
    uploaded_by     INTEGER REFERENCES agents(agent_id),
    uploaded_at     TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    filename        TEXT,
    row_count       INTEGER,
    status          TEXT DEFAULT 'pending',
    error_message   TEXT,
    column_mappings JSONB
);

-- RECORD LIST MEMBERSHIP
CREATE TABLE IF NOT EXISTS record_list_membership (
    membership_id       BIGSERIAL PRIMARY KEY,
    record_id           BIGINT REFERENCES records(record_id),
    upload_id           BIGINT REFERENCES list_uploads(upload_id),
    list_type_id        INTEGER REFERENCES list_type_config(list_type_id),
    is_active           BOOLEAN DEFAULT TRUE,
    list_specific_data  JSONB,
    added_at            TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    store_id            INTEGER REFERENCES stores(store_id),
    UNIQUE (record_id, list_type_id)
);

CREATE INDEX IF NOT EXISTS idx_rlm_record ON record_list_membership(record_id);
CREATE INDEX IF NOT EXISTS idx_rlm_active ON record_list_membership(list_type_id, is_active);

-- AUTO SUPPRESSIONS
CREATE TABLE IF NOT EXISTS auto_suppressions (
    suppression_id  BIGSERIAL PRIMARY KEY,
    record_id       BIGINT REFERENCES records(record_id),
    store_id        INTEGER REFERENCES stores(store_id),
    reason          TEXT NOT NULL,
    suppressed_until DATE,
    suppressed_at   TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    source          TEXT,
    is_active       BOOLEAN DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_suppression_record ON auto_suppressions(record_id);
CREATE INDEX IF NOT EXISTS idx_suppression_until ON auto_suppressions(suppressed_until);

-- QUEUE CLAIMS
CREATE TABLE IF NOT EXISTS queue_claims (
    record_id   BIGINT NOT NULL UNIQUE REFERENCES records(record_id),
    agent_id    INTEGER REFERENCES agents(agent_id),
    store_id    INTEGER REFERENCES stores(store_id),
    claimed_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- CONTACT LOG
CREATE TABLE IF NOT EXISTS contact_log (
    log_id                  BIGSERIAL PRIMARY KEY,
    record_id               BIGINT REFERENCES records(record_id),
    agent_id                INTEGER REFERENCES agents(agent_id),
    store_id                INTEGER REFERENCES stores(store_id),
    list_type_id            INTEGER REFERENCES list_type_config(list_type_id),
    logged_at               TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    disposition             TEXT,
    is_spanish              BOOLEAN DEFAULT FALSE,
    notes                   TEXT,
    is_auto                 BOOLEAN DEFAULT FALSE,
    call_direction          TEXT CHECK (call_direction IN ('inbound', 'outbound')),
    customer_name_override  TEXT,
    phone_override          TEXT,
    email_override          TEXT,
    is_primary_log          BOOLEAN DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_log_record ON contact_log(record_id);
CREATE INDEX IF NOT EXISTS idx_log_agent ON contact_log(agent_id);
CREATE INDEX IF NOT EXISTS idx_log_store_date ON contact_log(store_id, logged_at);
CREATE INDEX IF NOT EXISTS idx_log_primary ON contact_log(is_primary_log, logged_at);

-- APPOINTMENTS
CREATE TABLE IF NOT EXISTS appointments (
    appointment_id  BIGSERIAL PRIMARY KEY,
    log_id          BIGINT REFERENCES contact_log(log_id),
    record_id       BIGINT REFERENCES records(record_id),
    agent_id        INTEGER REFERENCES agents(agent_id),
    store_id        INTEGER REFERENCES stores(store_id),
    appointment_dt  TIMESTAMP,
    appt_type       TEXT,
    show_status     TEXT,
    marked_by       INTEGER REFERENCES agents(agent_id),
    marked_at       TIMESTAMP,
    notes           TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- GOALS
CREATE TABLE IF NOT EXISTS goals (
    goal_id         BIGSERIAL PRIMARY KEY,
    store_id        INTEGER REFERENCES stores(store_id),
    agent_id        INTEGER REFERENCES agents(agent_id),
    goal_month      DATE,
    outbound_goal   INTEGER,
    appt_set_goal   INTEGER,
    appt_show_goal  INTEGER,
    created_by      INTEGER REFERENCES agents(agent_id),
    updated_at      TIMESTAMP
);

-- RECALL REFERENCE
CREATE TABLE IF NOT EXISTS recall_reference (
    recall_ref_id       BIGSERIAL PRIMARY KEY,
    store_id            INTEGER REFERENCES stores(store_id),
    campaign_code       TEXT,
    procedure_code      TEXT,
    recall_type         TEXT,
    recall_status       TEXT,
    description         TEXT,
    time_estimate       TEXT,
    scheduling_notes    TEXT,
    other_notes         TEXT,
    updated_by          INTEGER,
    updated_at          TIMESTAMPTZ
);

-- DNC
CREATE TABLE IF NOT EXISTS dnc (
    dnc_id          BIGSERIAL PRIMARY KEY,
    store_id        INTEGER REFERENCES stores(store_id),
    vin             TEXT,
    phone           TEXT,
    customer_name   TEXT,
    reason          TEXT,
    verified        BOOLEAN DEFAULT FALSE,
    marked_in_cc    BOOLEAN DEFAULT FALSE,
    marked_in_vin   BOOLEAN DEFAULT FALSE,
    added_by        INTEGER,
    added_at        TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    removed_by      INTEGER,
    removed_at      TIMESTAMPTZ,
    is_active       BOOLEAN DEFAULT TRUE
);

-- VINSOLUTIONS IMPORT
CREATE TABLE IF NOT EXISTS vinsolutions_import (
    import_row_id       BIGSERIAL PRIMARY KEY,
    store_id            INTEGER REFERENCES stores(store_id),
    imported_at         TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    import_date         DATE,
    vin                 TEXT,
    vehicle_year        INTEGER,
    vehicle_make        TEXT,
    vehicle_model       TEXT,
    customer_first      TEXT,
    customer_last       TEXT,
    phone               TEXT,
    email               TEXT,
    lead_id             TEXT,
    lead_source         TEXT,
    lead_status         TEXT,
    sales_rep           TEXT,
    lead_created_at     TIMESTAMPTZ,
    ro_opened           TIMESTAMPTZ,
    ro_closed           TIMESTAMPTZ,
    service_advisor     TEXT,
    ro_amount_total     NUMERIC,
    ro_amount_customer  NUMERIC,
    ro_amount_warranty  NUMERIC,
    raw_row             JSONB
);

CREATE INDEX IF NOT EXISTS idx_vs_vin ON vinsolutions_import(vin, store_id);
