-- World model, source-acquisition registry and independent interpretation layer.
-- All records are append-only Growth knowledge. No autobiographical claims are inferred.

CREATE TABLE world_entity_profiles (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_id uuid NOT NULL REFERENCES entities(id),
    entity_kind text NOT NULL CHECK (entity_kind IN (
        'CONTINENT','OCEAN','COUNTRY','ADMIN_REGION','CITY','SETTLEMENT',
        'MOUNTAIN','RIVER','LAKE','SEA','ISLAND','CLIMATE_ZONE','LANDMARK',
        'INSTITUTION','INFRASTRUCTURE','OTHER'
    )),
    parent_entity_id uuid REFERENCES entities(id),
    administrative_level text,
    country_code text,
    latitude double precision CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision CHECK (longitude BETWEEN -180 AND 180),
    elevation_m numeric,
    timezone text,
    valid_from date,
    valid_to date,
    attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
    source_ids uuid[] NOT NULL DEFAULT '{}',
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN ('PROPOSED','UNCONFIRMED','OBSERVED','INFERRED','CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','DISPUTED','SUPERSEDED','REJECTED')),
    confidence numeric CHECK (confidence BETWEEN 0 AND 1),
    visibility text NOT NULL DEFAULT 'PUBLIC'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    source_ref text NOT NULL,
    supersedes_id uuid UNIQUE REFERENCES world_entity_profiles(id),
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE INDEX idx_world_profiles_entity_time ON world_entity_profiles(entity_id, created_at DESC);
CREATE INDEX idx_world_profiles_parent ON world_entity_profiles(parent_entity_id);
CREATE INDEX idx_world_profiles_country ON world_entity_profiles(country_code, administrative_level);

CREATE TABLE knowledge_source_routes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    domain text NOT NULL,
    topic_pattern text NOT NULL,
    source_class text NOT NULL CHECK (source_class IN (
        'GOVERNMENT','OFFICIAL_STATISTICS','PRIMARY_SOURCE','TEXTBOOK',
        'UNIVERSITY','PEER_REVIEWED','LIBRARY_CATALOG','MAP_DATASET',
        'SCIENTIFIC_AGENCY','REFERENCE_WORK','OTHER'
    )),
    recommended_sources jsonb NOT NULL DEFAULT '[]'::jsonb,
    search_strategy jsonb NOT NULL DEFAULT '{}'::jsonb,
    verification_rules jsonb NOT NULL DEFAULT '{}'::jsonb,
    jurisdiction text,
    language_codes text[] NOT NULL DEFAULT '{}',
    priority smallint NOT NULL DEFAULT 50 CHECK (priority BETWEEN 0 AND 100),
    active boolean NOT NULL DEFAULT true,
    partition text NOT NULL DEFAULT 'FOUNDATION' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PUBLIC' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    source_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(domain, topic_pattern, source_class, jurisdiction)
);
CREATE INDEX idx_knowledge_source_routes_domain ON knowledge_source_routes(domain, active, priority DESC);

CREATE TABLE knowledge_source_registry (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    domain text NOT NULL,
    source_type text NOT NULL CHECK (source_type IN (
        'TEXTBOOK','OFFICIAL_DOCUMENT','PRIMARY_SOURCE','ACADEMIC_PAPER',
        'BOOK','MAP','DATASET','REFERENCE','WEB_PAGE','OTHER'
    )),
    title text NOT NULL,
    publisher text,
    canonical_uri text,
    language_code text,
    jurisdiction text,
    published_at date,
    accessed_at timestamptz NOT NULL DEFAULT now(),
    reliability text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (reliability IN ('PRIMARY','OFFICIAL','PEER_REVIEWED','EDITORIAL','COMMUNITY','UNKNOWN')),
    applicability jsonb NOT NULL DEFAULT '{}'::jsonb,
    checksum text,
    source_ref text NOT NULL,
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN ('PROPOSED','UNCONFIRMED','OBSERVED','INFERRED','CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','DISPUTED','SUPERSEDED','REJECTED')),
    visibility text NOT NULL DEFAULT 'PUBLIC'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key text,
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(created_by, idempotency_key)
);
CREATE INDEX idx_knowledge_sources_domain ON knowledge_source_registry(domain, source_type, reliability);
CREATE INDEX idx_knowledge_sources_uri ON knowledge_source_registry(canonical_uri) WHERE canonical_uri IS NOT NULL;

CREATE TABLE knowledge_concepts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    domain text NOT NULL,
    subject text NOT NULL,
    concept_key text NOT NULL,
    title text NOT NULL,
    definition text NOT NULL,
    aliases text[] NOT NULL DEFAULT '{}',
    prerequisites text[] NOT NULL DEFAULT '{}',
    education_level text,
    parent_concept_id uuid REFERENCES knowledge_concepts(id),
    source_ids uuid[] NOT NULL DEFAULT '{}',
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN ('PROPOSED','UNCONFIRMED','OBSERVED','INFERRED','CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','DISPUTED','SUPERSEDED','REJECTED')),
    visibility text NOT NULL DEFAULT 'PUBLIC'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    source_ref text NOT NULL,
    supersedes_id uuid UNIQUE REFERENCES knowledge_concepts(id),
    idempotency_key text,
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(domain, concept_key, id),
    UNIQUE(created_by, idempotency_key)
);
CREATE INDEX idx_knowledge_concepts_subject ON knowledge_concepts(domain, subject, concept_key);

CREATE TABLE knowledge_claims (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    domain text NOT NULL,
    concept_id uuid REFERENCES knowledge_concepts(id),
    claim_kind text NOT NULL CHECK (claim_kind IN (
        'FACT','DEFINITION','DATE','STATISTIC','CAUSAL','INTERPRETATION','CONTESTED'
    )),
    claim_text text NOT NULL,
    normalized_key text,
    source_ids uuid[] NOT NULL DEFAULT '{}',
    valid_from date,
    valid_to date,
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN ('PROPOSED','UNCONFIRMED','OBSERVED','INFERRED','CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','DISPUTED','SUPERSEDED','REJECTED')),
    confidence numeric CHECK (confidence BETWEEN 0 AND 1),
    conflict_key text,
    visibility text NOT NULL DEFAULT 'PUBLIC'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    source_ref text NOT NULL,
    supersedes_id uuid UNIQUE REFERENCES knowledge_claims(id),
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE INDEX idx_knowledge_claims_concept ON knowledge_claims(concept_id, created_at DESC);
CREATE INDEX idx_knowledge_claims_conflict ON knowledge_claims(domain, conflict_key) WHERE conflict_key IS NOT NULL;

CREATE TABLE knowledge_interpretations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    learner_entity_id uuid NOT NULL REFERENCES entities(id),
    concept_id uuid REFERENCES knowledge_concepts(id),
    domain text NOT NULL,
    interpretation text NOT NULL,
    reasoning_summary text NOT NULL DEFAULT '',
    evidence_claim_ids uuid[] NOT NULL DEFAULT '{}',
    epistemic_status text NOT NULL DEFAULT 'TENTATIVE'
        CHECK (epistemic_status IN ('UNDERSTOOD','TENTATIVE','UNKNOWN','DISPUTED')),
    confidence numeric CHECK (confidence BETWEEN 0 AND 1),
    uncertainty text NOT NULL DEFAULT '',
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    source_ref text NOT NULL,
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    supersedes_id uuid UNIQUE REFERENCES knowledge_interpretations(id),
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_knowledge_interpretations_learner ON knowledge_interpretations(learner_entity_id, domain, created_at DESC);

CREATE TABLE knowledge_learning_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    learner_entity_id uuid NOT NULL REFERENCES entities(id),
    query_text text NOT NULL,
    topic text NOT NULL,
    subquestions jsonb NOT NULL DEFAULT '[]'::jsonb,
    search_strategy jsonb NOT NULL DEFAULT '{}'::jsonb,
    source_ids uuid[] NOT NULL DEFAULT '{}',
    extracted_claim_ids uuid[] NOT NULL DEFAULT '{}',
    synthesis text NOT NULL DEFAULT '',
    unresolved_questions jsonb NOT NULL DEFAULT '[]'::jsonb,
    outcome text NOT NULL DEFAULT 'IN_PROGRESS'
        CHECK (outcome IN ('IN_PROGRESS','LEARNED','PARTIAL','UNRESOLVED','REJECTED')),
    source_ref text NOT NULL,
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_knowledge_learning_learner ON knowledge_learning_logs(learner_entity_id, created_at DESC);

-- The acquisition registry itself is structured knowledge and counts against the agreed partition budgets.
DO $$
DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'world_entity_profiles','knowledge_source_routes','knowledge_source_registry',
        'knowledge_concepts','knowledge_claims','knowledge_interpretations','knowledge_learning_logs'
    ] LOOP
        EXECUTE format(
            'CREATE TRIGGER account_knowledge_storage_%I
             BEFORE INSERT OR UPDATE OR DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage()',
            table_name, table_name
        );
    END LOOP;
END;
$$;

CREATE FUNCTION reject_knowledge_append_only_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; create a superseding revision instead', TG_TABLE_NAME;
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
            'CREATE TRIGGER immutable_%I
             BEFORE UPDATE OR DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION reject_knowledge_append_only_mutation()',
            table_name, table_name
        );
    END LOOP;
END;
$$;

-- Seed discovery paths, not factual content. These tell the learner where/how to look;
-- each acquired document still needs its own source-registry record and evidence review.
INSERT INTO knowledge_source_routes(
    domain, topic_pattern, source_class, recommended_sources,
    search_strategy, verification_rules, jurisdiction, language_codes, priority, source_ref
) VALUES
('world.geography','country_admin_boundaries','GOVERNMENT',
 '[{"name":"国家统计局","url":"https://www.stats.gov.cn/"},{"name":"民政部","url":"https://www.mca.gov.cn/"}]'::jsonb,
 '{"steps":["search current administrative division name/code","check effective date","compare official statistical and civil-affairs sources"]}'::jsonb,
 '{"require":["jurisdiction","effective_date","official_source"],"historical_boundaries_must_be_time_scoped":true}'::jsonb,
 'CN',ARRAY['zh-CN'],95,'seed:world-model:source-routes:v1'),
('world.geography','global_geography','MAP_DATASET',
 '[{"name":"UN Geospatial","url":"https://www.un.org/geospatial/"},{"name":"Natural Earth","url":"https://www.naturalearthdata.com/"}]'::jsonb,
 '{"steps":["identify feature type and scale","compare authoritative map layers","retain coordinate reference and dataset version"]}'::jsonb,
 '{"require":["dataset_version","license","coordinate_reference"],"coordinates_are_not_administrative_truth":true}'::jsonb,
 'GLOBAL',ARRAY['en','zh-CN'],85,'seed:world-model:source-routes:v1'),
('world.history','historical_events','PRIMARY_SOURCE',
 '[{"name":"中国国家图书馆","url":"https://www.nlc.cn/"},{"name":"日本国立国会图书馆","url":"https://www.ndl.go.jp/"}]'::jsonb,
 '{"steps":["search primary documents and scholarly synthesis separately","record period and source perspective","compare independent scholarship"]}'::jsonb,
 '{"require":["author_or_institution","publication_or_archive_date","historical_context"],"separate_fact_from_interpretation":true}'::jsonb,
 'GLOBAL',ARRAY['zh-CN','ja','en'],90,'seed:world-model:source-routes:v1'),
('education.curriculum','school_textbook_knowledge','TEXTBOOK',
 '[{"name":"国家中小学智慧教育平台","url":"https://basic.smartedu.cn/"},{"name":"日本文部科学省","url":"https://www.mext.go.jp/"}]'::jsonb,
 '{"steps":["identify country, grade, subject and curriculum version","locate official syllabus or textbook metadata","retrieve only the relevant chapter/topic"]}'::jsonb,
 '{"require":["country_or_region","grade_or_level","subject","edition_or_effective_year"],"textbook_content_is_not_assumed_current":true}'::jsonb,
 'CN;JP',ARRAY['zh-CN','ja'],95,'seed:world-model:source-routes:v1'),
('science.general','scientific_concepts','SCIENTIFIC_AGENCY',
 '[{"name":"NASA","url":"https://www.nasa.gov/"},{"name":"USGS","url":"https://www.usgs.gov/"},{"name":"NOAA","url":"https://www.noaa.gov/"}]'::jsonb,
 '{"steps":["identify scientific discipline and concept","prefer review papers or agency explainers for overview","trace key claims to studies or datasets"]}'::jsonb,
 '{"require":["publication_date","method_or_evidence","scope_and_uncertainty"],"correlation_is_not_causation":true}'::jsonb,
 'GLOBAL',ARRAY['en','zh-CN'],85,'seed:world-model:source-routes:v1'),
('law.current','current_law_and_policy','GOVERNMENT',
 '[{"name":"中国政府网","url":"https://www.gov.cn/"},{"name":"日本 e-Gov 法令检索","url":"https://elaws.e-gov.go.jp/"}]'::jsonb,
 '{"steps":["identify jurisdiction and legal level","retrieve current consolidated text and amendment history","check effective and transitional provisions"]}'::jsonb,
 '{"require":["jurisdiction","promulgation_or_revision_date","effective_date","current_validity"],"never_generalize_law_across_jurisdictions":true}'::jsonb,
 'CN;JP',ARRAY['zh-CN','ja'],100,'seed:world-model:source-routes:v1'),
('economics.statistics','official_statistics','OFFICIAL_STATISTICS',
 '[{"name":"国家统计局","url":"https://www.stats.gov.cn/"},{"name":"世界银行","url":"https://www.worldbank.org/"}]'::jsonb,
 '{"steps":["record indicator definition and unit","check statistical period and revision","compare methodology before cross-country comparison"]}'::jsonb,
 '{"require":["indicator_definition","unit","period","methodology","revision_date"],"do_not_mix_nominal_and_real_values":true}'::jsonb,
 'GLOBAL',ARRAY['zh-CN','en'],90,'seed:world-model:source-routes:v1'),
('culture.language','language_and_culture','LIBRARY_CATALOG',
 '[{"name":"中国国家图书馆","url":"https://www.nlc.cn/"},{"name":"日本国立国会图书馆","url":"https://www.ndl.go.jp/"}]'::jsonb,
 '{"steps":["identify region, community and historical period","prefer community-authored or scholarly sources","avoid treating a group as culturally uniform"]}'::jsonb,
 '{"require":["region_or_community","period","author_perspective"],"avoid_stereotype_generalization":true}'::jsonb,
 'GLOBAL',ARRAY['zh-CN','ja','en'],80,'seed:world-model:source-routes:v1');

-- Existing rows are not modified or reclassified. New tables are tracked from first insert.
