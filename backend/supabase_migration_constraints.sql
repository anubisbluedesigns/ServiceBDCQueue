-- Run this in the Supabase SQL Editor BEFORE deploying the PostgreSQL backend.
-- These constraints are required for INSERT ... ON CONFLICT in the upload and goals endpoints.

-- Unique constraint on records (vin, store_id) — enables ON CONFLICT upsert during CSV upload
ALTER TABLE records
    ADD CONSTRAINT records_vin_store_unique UNIQUE (vin, store_id);

-- Unique index on recall_reference — supports ON CONFLICT with COALESCE on NULL procedure_code
CREATE UNIQUE INDEX idx_rr_store_campaign_proc
    ON recall_reference (store_id, campaign_code, COALESCE(procedure_code, ''));

-- Goals: store-wide rows (agent_id IS NULL)
CREATE UNIQUE INDEX idx_goals_store_month_null
    ON goals (store_id, goal_month)
    WHERE agent_id IS NULL;

-- Goals: per-agent rows (agent_id IS NOT NULL)
CREATE UNIQUE INDEX idx_goals_store_month_agent
    ON goals (store_id, goal_month, agent_id)
    WHERE agent_id IS NOT NULL;
