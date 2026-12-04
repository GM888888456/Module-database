-- Logical capacity budget requested for the 1 GB AKC knowledge store.
CREATE TABLE partition_capacity_policy (
    partition text PRIMARY KEY CHECK (partition IN ('FOUNDATION','GROWTH')),
    budget_bytes bigint NOT NULL CHECK (budget_bytes > 0),
    warning_percent smallint NOT NULL DEFAULT 80
        CHECK (warning_percent BETWEEN 1 AND 100),
    enforce_hard_limit boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO partition_capacity_policy(partition, budget_bytes, warning_percent, enforce_hard_limit)
VALUES
    ('FOUNDATION', 300000000, 80, false),
    ('GROWTH', 700000000, 80, false);

CREATE VIEW partition_logical_usage AS
SELECT partition, SUM(row_bytes)::bigint AS used_bytes
FROM (
    SELECT partition, pg_column_size(e)::bigint AS row_bytes FROM entities e
    UNION ALL
    SELECT partition, pg_column_size(f)::bigint FROM facts f
    UNION ALL
    SELECT partition, pg_column_size(r)::bigint FROM relationships r
    UNION ALL
    SELECT partition, pg_column_size(t)::bigint FROM timeline_events t
    UNION ALL
    SELECT partition, pg_column_size(m)::bigint FROM memory_items m
    UNION ALL
    SELECT partition, pg_column_size(p)::bigint FROM personality_traits p
    UNION ALL
    SELECT partition, pg_column_size(s)::bigint FROM style_examples s
    UNION ALL
    SELECT partition, pg_column_size(k)::bigint FROM knowledge_sources k
    UNION ALL
    SELECT partition, pg_column_size(c)::bigint FROM knowledge_chunks c
) logical_rows
GROUP BY partition;

CREATE VIEW partition_capacity_status AS
SELECT
    p.partition,
    p.budget_bytes,
    COALESCE(u.used_bytes, 0)::bigint AS used_bytes,
    GREATEST(p.budget_bytes - COALESCE(u.used_bytes, 0), 0)::bigint AS remaining_bytes,
    ROUND((COALESCE(u.used_bytes, 0)::numeric / p.budget_bytes) * 100, 2) AS used_percent,
    p.warning_percent,
    (COALESCE(u.used_bytes, 0)::numeric / p.budget_bytes * 100 >= p.warning_percent) AS warning,
    p.enforce_hard_limit
FROM partition_capacity_policy p
LEFT JOIN partition_logical_usage u USING (partition);
