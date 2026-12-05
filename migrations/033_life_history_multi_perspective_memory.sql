-- Multi-perspective memory acquisition and source provenance.
-- Memory may be personally experienced, told by people, observed, researched,
-- read, received from records, or inferred. Acquisition channel is not truth status.

CREATE TABLE life_history_knowledge_sources (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 source_kind text NOT NULL CHECK(source_kind IN (
  'PERSON','WEBSITE','WEB_PAGE','BOOK','PAPER','NEWS','OFFICIAL_RECORD',
  'PHOTO','VIDEO','AUDIO','CHAT','EMAIL','SOCIAL_POST','DATABASE',
  'DIRECT_OBSERVATION','PERSONAL_EXPERIENCE','OTHER','UNKNOWN'
 )),
 source_entity_id uuid REFERENCES entities(id),
 display_name text NOT NULL DEFAULT '',
 canonical_uri text,
 publisher text NOT NULL DEFAULT '',
 author_label text NOT NULL DEFAULT '',
 source_date date,
 accessed_at timestamptz,
 captured_at timestamptz,
 content_hash text,
 excerpt_or_summary text NOT NULL DEFAULT '',
 source_metadata jsonb NOT NULL DEFAULT '{}',
 reliability_band text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(reliability_band IN ('HIGH','MEDIUM','LOW','UNKNOWN','CONTESTED')),
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED','UNKNOWN')),
 source_ref text,
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(source_entity_id IS NULL OR source_entity_id <> owner_entity_id)
);
CREATE INDEX idx_life_history_knowledge_sources_owner_kind
 ON life_history_knowledge_sources(owner_entity_id,source_kind,reliability_band);
CREATE INDEX idx_life_history_knowledge_sources_uri
 ON life_history_knowledge_sources(owner_entity_id,canonical_uri)
 WHERE canonical_uri IS NOT NULL;

CREATE TABLE life_history_memory_acquisitions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 source_id uuid NOT NULL REFERENCES life_history_knowledge_sources(id),
 acquisition_channel text NOT NULL CHECK(acquisition_channel IN (
  'PERSONAL_EXPERIENCE','DIRECT_OBSERVATION','TOLD_BY_PERSON','WITNESSED_BY_OTHER',
  'WEB_SEARCH','READING','NEWS_MEDIA','OFFICIAL_DOCUMENT','PHOTO_VIDEO_AUDIO',
  'CHAT_MESSAGE','SOCIAL_MEDIA','DATABASE_LOOKUP','LLM_INFERENCE',
  'CROSS_SOURCE_SYNTHESIS','UNKNOWN'
 )),
 perspective text NOT NULL CHECK(perspective IN (
  'FIRST_PERSON','SECOND_HAND','THIRD_PARTY_REPORT','PUBLIC_INFORMATION',
  'DOCUMENTARY','INFERRED','MIXED','UNKNOWN'
 )),
 learned_at timestamptz,
 learned_at_precision text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(learned_at_precision IN ('DATETIME','DAY','MONTH','YEAR','RANGE','UNKNOWN')),
 informant_entity_id uuid REFERENCES entities(id),
 informant_role text NOT NULL DEFAULT '',
 original_event_time_known boolean NOT NULL DEFAULT false,
 acquisition_note text NOT NULL DEFAULT '',
 source_excerpt text NOT NULL DEFAULT '',
 source_location text NOT NULL DEFAULT '',
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED','UNKNOWN')),
 confidence numeric(4,3) CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK((acquisition_channel <> 'TOLD_BY_PERSON' AND informant_entity_id IS NULL)
    OR (acquisition_channel = 'TOLD_BY_PERSON' AND informant_entity_id IS NOT NULL))
);
CREATE INDEX idx_life_history_acquisitions_owner_channel
 ON life_history_memory_acquisitions(owner_entity_id,acquisition_channel,learned_at);
CREATE INDEX idx_life_history_acquisitions_informant
 ON life_history_memory_acquisitions(owner_entity_id,informant_entity_id)
 WHERE informant_entity_id IS NOT NULL;

-- One memory claim/event can have multiple independent sources and acquisition paths.
CREATE TABLE life_history_event_source_links (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 event_id uuid NOT NULL REFERENCES timeline_events(id),
 acquisition_id uuid NOT NULL REFERENCES life_history_memory_acquisitions(id),
 support_role text NOT NULL DEFAULT 'SUPPORTS'
  CHECK(support_role IN ('SUPPORTS','CONTRADICTS','CONTEXT','DERIVED_FROM','CORROBORATES')),
 claim_scope text NOT NULL DEFAULT '',
 notes text NOT NULL DEFAULT '',
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(event_id,acquisition_id,support_role)
);
CREATE INDEX idx_life_history_event_sources_event
 ON life_history_event_source_links(owner_entity_id,event_id);
CREATE INDEX idx_life_history_event_sources_acquisition
 ON life_history_event_source_links(owner_entity_id,acquisition_id);

CREATE TABLE life_history_fact_source_links (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 fact_id uuid NOT NULL REFERENCES facts(id),
 acquisition_id uuid NOT NULL REFERENCES life_history_memory_acquisitions(id),
 support_role text NOT NULL DEFAULT 'SUPPORTS'
  CHECK(support_role IN ('SUPPORTS','CONTRADICTS','CONTEXT','DERIVED_FROM','CORROBORATES')),
 claim_scope text NOT NULL DEFAULT '',
 notes text NOT NULL DEFAULT '',
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(fact_id,acquisition_id,support_role)
);
CREATE INDEX idx_life_history_fact_sources_fact
 ON life_history_fact_source_links(owner_entity_id,fact_id);
CREATE INDEX idx_life_history_fact_sources_acquisition
 ON life_history_fact_source_links(owner_entity_id,acquisition_id);

CREATE OR REPLACE FUNCTION validate_life_history_acquisition_owner()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source_owner uuid; acquisition_owner uuid; event_owner uuid; fact_owner uuid; informant_owner uuid;
BEGIN
 IF TG_TABLE_NAME='life_history_memory_acquisitions' THEN
  SELECT owner_entity_id INTO source_owner FROM life_history_knowledge_sources WHERE id=NEW.source_id;
  IF source_owner IS DISTINCT FROM NEW.owner_entity_id THEN
   RAISE EXCEPTION 'memory acquisition and knowledge source owner mismatch';
  END IF;
  IF NEW.informant_entity_id IS NOT NULL THEN
   SELECT id INTO informant_owner FROM entities WHERE id=NEW.informant_entity_id AND deleted_at IS NULL;
   IF informant_owner IS NULL THEN RAISE EXCEPTION 'memory informant entity does not exist'; END IF;
  END IF;
 ELSIF TG_TABLE_NAME='life_history_event_source_links' THEN
  SELECT owner_entity_id INTO event_owner FROM timeline_events WHERE id=NEW.event_id;
  SELECT owner_entity_id INTO acquisition_owner FROM life_history_memory_acquisitions WHERE id=NEW.acquisition_id;
  IF event_owner IS DISTINCT FROM NEW.owner_entity_id OR acquisition_owner IS DISTINCT FROM NEW.owner_entity_id THEN
   RAISE EXCEPTION 'event source links must share owner';
  END IF;
 ELSE
  SELECT subject_id INTO fact_owner FROM facts WHERE id=NEW.fact_id;
  SELECT owner_entity_id INTO acquisition_owner FROM life_history_memory_acquisitions WHERE id=NEW.acquisition_id;
  IF acquisition_owner IS DISTINCT FROM NEW.owner_entity_id OR fact_owner IS NULL THEN
   RAISE EXCEPTION 'fact source link acquisition owner mismatch or fact missing';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM entities WHERE id=fact_owner AND id=NEW.owner_entity_id) THEN
   RAISE EXCEPTION 'fact subject must be the memory owner for life-history fact links';
  END IF;
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_memory_acquisition_owner
 BEFORE INSERT OR UPDATE ON life_history_memory_acquisitions
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_acquisition_owner();
CREATE TRIGGER validate_life_history_event_source_link_owner
 BEFORE INSERT OR UPDATE ON life_history_event_source_links
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_acquisition_owner();
CREATE TRIGGER validate_life_history_fact_source_link_owner
 BEFORE INSERT OR UPDATE ON life_history_fact_source_links
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_acquisition_owner();

CREATE TRIGGER account_knowledge_storage_life_history_knowledge_sources
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_knowledge_sources FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_memory_acquisitions
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_memory_acquisitions FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_event_source_links
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_event_source_links FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_fact_source_links
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_fact_source_links FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_life_history_knowledge_sources
 BEFORE UPDATE OR DELETE ON life_history_knowledge_sources FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_memory_acquisitions
 BEFORE UPDATE OR DELETE ON life_history_memory_acquisitions FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_event_source_links
 BEFORE UPDATE OR DELETE ON life_history_event_source_links FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_fact_source_links
 BEFORE UPDATE OR DELETE ON life_history_fact_source_links FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

COMMENT ON TABLE life_history_knowledge_sources IS 'External or personal sources: people, web pages, books, documents, media, direct experience and observations.';
COMMENT ON TABLE life_history_memory_acquisitions IS 'How and when the subject learned something; distinguishes first-person experience from hearsay, public information and inference.';
COMMENT ON TABLE life_history_event_source_links IS 'Many-to-many evidence links from event memories to acquisition records; contradictory sources are retained.';
COMMENT ON TABLE life_history_fact_source_links IS 'Many-to-many evidence links from facts to acquisition records; facts can be corroborated or disputed by independent sources.';
