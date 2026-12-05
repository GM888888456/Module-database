-- Harden Foundation rows and add local lexical indexes for world/concept retrieval.

CREATE FUNCTION protect_world_knowledge_foundation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    target_partition text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        target_partition := OLD.partition;
    ELSE
        target_partition := NEW.partition;
    END IF;
    IF target_partition = 'FOUNDATION'
       AND NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'world and knowledge Foundation rows are bootstrap-managed';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

DO $$
DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'world_entity_profiles','knowledge_source_routes','knowledge_source_registry',
        'knowledge_concepts','knowledge_claims','knowledge_interpretations','knowledge_learning_logs'
    ] LOOP
        EXECUTE format(
            'CREATE TRIGGER protect_foundation_%I
             BEFORE INSERT OR UPDATE OR DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION protect_world_knowledge_foundation()',
            table_name, table_name
        );
    END LOOP;
END;
$$;

CREATE INDEX idx_knowledge_concepts_fts
    ON knowledge_concepts USING gin (
        to_tsvector('simple'::regconfig, coalesce(title,'') || ' ' || coalesce(definition,''))
    );
CREATE INDEX idx_knowledge_concepts_aliases
    ON knowledge_concepts USING gin (aliases);
CREATE INDEX idx_knowledge_claims_fts
    ON knowledge_claims USING gin (to_tsvector('simple'::regconfig, claim_text));
CREATE INDEX idx_knowledge_sources_fts
    ON knowledge_source_registry USING gin (to_tsvector('simple'::regconfig, coalesce(title,'') || ' ' || coalesce(publisher,'')));

COMMENT ON TABLE world_entity_profiles IS
    'Append-only, source-backed spatial and institutional profiles linked to canonical entities.';
COMMENT ON TABLE knowledge_source_routes IS
    'Discovery guidance only: where and how to acquire evidence; not a factual source itself.';
COMMENT ON TABLE knowledge_claims IS
    'Atomic, provenance-backed assertions; conflicting claims remain separately queryable.';
COMMENT ON TABLE knowledge_interpretations IS
    'Learner-authored synthesis kept separate from source claims and autobiographical memories.';
COMMENT ON TABLE knowledge_learning_logs IS
    'Auditable record of question decomposition, source search, synthesis and unresolved gaps.';
