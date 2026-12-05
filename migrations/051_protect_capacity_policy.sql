-- Mainline DB merge: port of akc/48h-unification 015_protect_capacity_policy.sql.
--
-- The akc branch guarded partition_capacity_policy with
-- guard_partition_capacity_policy_mutation(), which only allows the bootstrap
-- role to change budgets. In the mainline the canonical budget table is
-- knowledge_partition_usage (see 050); migration 015 originally guarded it with
-- protect_knowledge_storage_policy(), which enforces the same bootstrap-only
-- rule but raises a different message.
--
-- To land the akc protection semantics as the single capacity guard, this
-- migration:
--   1. creates the akc guard function (CREATE OR REPLACE, idempotent);
--   2. re-points the existing protect_knowledge_partition_usage trigger at that
--      guard (trigger name kept for continuity; behaviour stays bootstrap-only).
-- There is exactly one row-level guard on the budget table, so there is no
-- double-trigger ambiguity. The partition_capacity_policy / status views are
-- simple projections and therefore inherit the same protection for writes.
CREATE OR REPLACE FUNCTION guard_partition_capacity_policy_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'runtime role cannot mutate partition capacity policy';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS protect_knowledge_partition_usage ON knowledge_partition_usage;
CREATE TRIGGER protect_knowledge_partition_usage
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_partition_usage
FOR EACH ROW
EXECUTE FUNCTION guard_partition_capacity_policy_mutation();

COMMENT ON FUNCTION guard_partition_capacity_policy_mutation() IS
'Mainline merge of akc capacity policy guard: only the bootstrap role may mutate the Foundation/Growth budget.';
