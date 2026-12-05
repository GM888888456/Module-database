-- Mainline DB merge: port of akc/48h-unification 014_partition_capacity_budget.sql.
--
-- The akc branch created a separate partition_capacity_policy table plus
-- partition_logical_usage / partition_capacity_status views. The world-model
-- mainline already owns the authoritative budget table and enforcement:
--   knowledge_partition_usage(partition, limit_bytes, used_bytes, updated_at)
-- seeded at FOUNDATION=300,000,000 / GROWTH=700,000,000 by migration 015, with
-- account_knowledge_storage() enforcing the limit on every tracked write.
--
-- To keep a single source of truth for the budget this migration does NOT create
-- a second budget table or re-seed the amounts (they are already identical). It
-- only adds the akc policy knobs the mainline lacked, and exposes the akc view
-- names as read compatibility projections over the canonical accounting table.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS plus CREATE OR REPLACE VIEW.
ALTER TABLE knowledge_partition_usage
    ADD COLUMN IF NOT EXISTS warning_percent smallint NOT NULL DEFAULT 80
        CHECK (warning_percent BETWEEN 1 AND 100),
    ADD COLUMN IF NOT EXISTS enforce_hard_limit boolean NOT NULL DEFAULT false;

-- akc partition_capacity_policy: budget_bytes is the mainline limit_bytes.
-- This projection is a simple one-table view, so it stays auto-updatable for
-- bootstrap callers and any write still passes through the row-level guard on
-- the canonical table.
CREATE OR REPLACE VIEW partition_capacity_policy AS
SELECT
    partition,
    limit_bytes AS budget_bytes,
    warning_percent,
    enforce_hard_limit,
    updated_at
FROM knowledge_partition_usage;

-- akc partition_logical_usage: logical bytes are the mainline's authoritative
-- accounting counter (account_knowledge_storage), not an ad-hoc physical sum.
CREATE OR REPLACE VIEW partition_logical_usage AS
SELECT partition, used_bytes
FROM knowledge_partition_usage;

-- akc partition_capacity_status: keep the akc column contract for readers.
CREATE OR REPLACE VIEW partition_capacity_status AS
SELECT
    u.partition,
    u.limit_bytes AS budget_bytes,
    u.used_bytes,
    GREATEST(u.limit_bytes - u.used_bytes, 0)::bigint AS remaining_bytes,
    ROUND((u.used_bytes::numeric / u.limit_bytes) * 100, 2) AS used_percent,
    u.warning_percent,
    ((u.used_bytes::numeric / u.limit_bytes) * 100 >= u.warning_percent) AS warning,
    u.enforce_hard_limit
FROM knowledge_partition_usage u;

COMMENT ON VIEW partition_capacity_policy IS
'Mainline compatibility projection of knowledge_partition_usage for akc partition_capacity_policy readers.';
COMMENT ON VIEW partition_logical_usage IS
'Mainline compatibility projection of knowledge_partition_usage.used_bytes (authoritative accounting).';
COMMENT ON VIEW partition_capacity_status IS
'Mainline compatibility projection of the akc partition_capacity_status contract.';
