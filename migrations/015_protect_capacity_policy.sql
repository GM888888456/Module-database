-- Capacity budgets are control-plane policy, not plugin-writable data.
-- Runtime roles may read the budget and usage views but cannot change the limits.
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

CREATE TRIGGER protect_partition_capacity_policy
BEFORE INSERT OR UPDATE OR DELETE ON partition_capacity_policy
FOR EACH ROW
EXECUTE FUNCTION guard_partition_capacity_policy_mutation();
