-- Local lexical concept aliases. Query expansion is database-only and never
-- calls an embedding API, hosted search service or language model.
CREATE TABLE knowledge_local_terms (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    domain text NOT NULL,
    canonical_term text NOT NULL CHECK (length(trim(canonical_term)) > 0),
    alias_term text NOT NULL CHECK (length(trim(alias_term)) > 0),
    language_code text NOT NULL DEFAULT 'zh',
    weight numeric(5,4) NOT NULL DEFAULT 1.0 CHECK (weight > 0 AND weight <= 1),
    visibility text NOT NULL DEFAULT 'PUBLIC'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'FOUNDATION'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    source_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(domain, canonical_term, alias_term, visibility)
);
CREATE INDEX idx_knowledge_local_terms_lookup
    ON knowledge_local_terms(domain, lower(alias_term));
CREATE INDEX idx_knowledge_local_terms_canonical
    ON knowledge_local_terms(domain, lower(canonical_term));

CREATE TRIGGER account_knowledge_storage_terms
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_local_terms
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER immutable_knowledge_local_terms
BEFORE UPDATE OR DELETE ON knowledge_local_terms
FOR EACH ROW EXECUTE FUNCTION reject_knowledge_append_only_mutation();

CREATE TRIGGER protect_foundation_knowledge_local_terms
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_local_terms
FOR EACH ROW EXECUTE FUNCTION protect_world_knowledge_foundation();

COMMENT ON TABLE knowledge_local_terms IS
    'Locally maintained aliases and synonyms used for deterministic query expansion without LLM calls.';
