-- Mainline DB merge: port of akc/48h-unification 013_reality_provenance.sql.
-- Preserve real-world versus fictional-canon provenance on every core cognitive
-- record. Existing rows default to USER_ASSERTED; no historical record is
-- silently reclassified.
--
-- Idempotent by design: the world-model mainline has no reality_mode column yet,
-- so the column is added with ADD COLUMN IF NOT EXISTS and a named CHECK
-- constraint is only created when it is absent. Re-running this file is a no-op.
DO $$
DECLARE
    target_table text;
    constraint_name text;
BEGIN
    FOREACH target_table IN ARRAY ARRAY[
        'entities',
        'facts',
        'relationships',
        'timeline_events',
        'memory_items',
        'personality_traits',
        'style_examples',
        'schedules'
    ] LOOP
        EXECUTE format(
            'ALTER TABLE %I ADD COLUMN IF NOT EXISTS reality_mode text NOT NULL DEFAULT ''USER_ASSERTED''',
            target_table
        );

        constraint_name := format('ck_%s_reality_mode', target_table);
        IF NOT EXISTS (
            SELECT 1
              FROM pg_constraint c
              JOIN pg_class t ON t.oid = c.conrelid
              JOIN pg_namespace n ON n.oid = t.relnamespace
             WHERE c.conname = constraint_name
               AND t.relname = target_table
               AND n.nspname = 'public'
        ) THEN
            EXECUTE format(
                'ALTER TABLE %I ADD CONSTRAINT %I CHECK (reality_mode IN ('
                '''REAL_WORLD_SOURCE'',''FICTIONAL_CANON'',''FICTIONAL_PROPOSAL'','
                '''USER_ASSERTED'',''TOOL_OBSERVED''))',
                target_table,
                constraint_name
            );
        END IF;
    END LOOP;
END;
$$;
