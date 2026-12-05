-- Structured source lineage prevents copied, quoted, retold or same-witness
-- accounts from being counted as independent evidence.

CREATE TABLE life_history_source_lineage_edges (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    source_id uuid NOT NULL REFERENCES life_history_knowledge_sources(id),
    related_source_id uuid NOT NULL REFERENCES life_history_knowledge_sources(id),
    relation_type text NOT NULL CHECK (relation_type IN (
        'COPIED_FROM','QUOTED_FROM','RETOLD_FROM','DERIVED_FROM',
        'SAME_ORIGINAL_WITNESS_AS','SAME_SOURCE_OBJECT_AS'
    )),
    independence_assessment text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (independence_assessment IN (
            'INDEPENDENT_ORIGIN','PARTIALLY_DEPENDENT','DERIVED_FROM_SAME_SOURCE',
            'SAME_WITNESS_REPEAT','UNKNOWN'
        )),
    independence_rationale text NOT NULL DEFAULT '',
    evidence_refs text[] NOT NULL DEFAULT '{}',
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (source_id <> related_source_id),
    UNIQUE(owner_entity_id,source_id,related_source_id,relation_type)
);

CREATE INDEX idx_life_history_source_lineage_source
    ON life_history_source_lineage_edges(owner_entity_id,source_id);
CREATE INDEX idx_life_history_source_lineage_related
    ON life_history_source_lineage_edges(owner_entity_id,related_source_id);

CREATE UNIQUE INDEX uq_life_history_source_lineage_symmetric
    ON life_history_source_lineage_edges(
        owner_entity_id,
        LEAST(source_id,related_source_id),
        GREATEST(source_id,related_source_id),
        relation_type
    )
    WHERE relation_type IN ('SAME_ORIGINAL_WITNESS_AS','SAME_SOURCE_OBJECT_AS');

CREATE FUNCTION validate_life_history_source_lineage_edge()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    source_owner uuid;
    related_owner uuid;
    source_partition text;
    related_partition text;
    source_visibility text;
    related_visibility text;
    requested_visibility_rank integer;
    source_visibility_rank integer;
    related_visibility_rank integer;
BEGIN
    SELECT owner_entity_id,partition,visibility
      INTO source_owner,source_partition,source_visibility
      FROM life_history_knowledge_sources
     WHERE id = NEW.source_id;

    SELECT owner_entity_id,partition,visibility
      INTO related_owner,related_partition,related_visibility
      FROM life_history_knowledge_sources
     WHERE id = NEW.related_source_id;

    IF source_owner IS NULL OR related_owner IS NULL THEN
        RAISE EXCEPTION 'source lineage endpoints must reference existing knowledge sources';
    END IF;
    IF source_owner <> NEW.owner_entity_id OR related_owner <> NEW.owner_entity_id THEN
        RAISE EXCEPTION 'source lineage endpoints must share the declared owner';
    END IF;
    IF source_partition <> related_partition THEN
        RAISE EXCEPTION 'source lineage endpoints must share a storage partition';
    END IF;

    requested_visibility_rank := CASE NEW.visibility
        WHEN 'PRIVATE' THEN 1
        WHEN 'RELATIONSHIP' THEN 2
        WHEN 'GROUP' THEN 3
        WHEN 'PUBLIC' THEN 4
        ELSE 0
    END;
    source_visibility_rank := CASE source_visibility
        WHEN 'PRIVATE' THEN 1
        WHEN 'RELATIONSHIP' THEN 2
        WHEN 'GROUP' THEN 3
        WHEN 'PUBLIC' THEN 4
        ELSE 0
    END;
    related_visibility_rank := CASE related_visibility
        WHEN 'PRIVATE' THEN 1
        WHEN 'RELATIONSHIP' THEN 2
        WHEN 'GROUP' THEN 3
        WHEN 'PUBLIC' THEN 4
        ELSE 0
    END;

    IF requested_visibility_rank = 0
       OR requested_visibility_rank > LEAST(source_visibility_rank,related_visibility_rank) THEN
        RAISE EXCEPTION 'source lineage visibility cannot exceed either endpoint visibility';
    END IF;

    NEW.partition := source_partition;
    RETURN NEW;
END;
$$;

-- Validation must run before storage accounting so the trigger accounts the
-- authoritative parent partition, not the caller's default partition value.
CREATE TRIGGER a_validate_life_history_source_lineage_edge
BEFORE INSERT OR UPDATE ON life_history_source_lineage_edges
FOR EACH ROW EXECUTE FUNCTION validate_life_history_source_lineage_edge();

CREATE TRIGGER account_knowledge_storage_life_history_source_lineage_edges
BEFORE INSERT OR UPDATE OR DELETE ON life_history_source_lineage_edges
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_life_history_source_lineage_edges
BEFORE INSERT OR UPDATE OR DELETE ON life_history_source_lineage_edges
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

COMMENT ON TABLE life_history_source_lineage_edges IS
'Directed source-dependency edges and symmetric same-origin links; used to assess evidence independence without multiplying copied or retold accounts.';
