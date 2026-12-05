-- Event time, people, causality, dependency, and progress semantics.
-- Adds structure only; it does not invent or backfill biographical facts.

ALTER TABLE timeline_events
 ADD COLUMN IF NOT EXISTS time_zone text,
 ADD COLUMN IF NOT EXISTS time_source text NOT NULL DEFAULT 'UNSPECIFIED'
   CHECK (time_source IN ('UNSPECIFIED','USER_STATEMENT','DOCUMENT','CALENDAR','SYSTEM_OBSERVATION','INFERRED')),
 ADD COLUMN IF NOT EXISTS time_confidence numeric(4,3)
   CHECK (time_confidence IS NULL OR time_confidence BETWEEN 0 AND 1),
 ADD COLUMN IF NOT EXISTS location_label text,
 ADD COLUMN IF NOT EXISTS location_precision text NOT NULL DEFAULT 'UNKNOWN'
   CHECK (location_precision IN ('EXACT','VENUE','CITY','REGION','COUNTRY','UNKNOWN'));

COMMENT ON COLUMN timeline_events.start_at IS 'Known or representative event start; do not fabricate when only a date/range is known.';
COMMENT ON COLUMN timeline_events.end_at IS 'Known event end; for uncertain durations use event time bounds instead of a guessed timestamp.';
COMMENT ON COLUMN timeline_events.time_label IS 'Human-readable temporal expression, e.g. early summer, winter break, around age 10.';
COMMENT ON COLUMN timeline_events.time_zone IS 'IANA timezone only when known; never infer from current user location.';

CREATE TABLE life_history_event_time_bounds (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 event_id uuid NOT NULL REFERENCES timeline_events(id),
 bound_kind text NOT NULL CHECK(bound_kind IN ('START','END','OCCURRED')),
 earliest_at timestamptz,
 latest_at timestamptz,
 precision text NOT NULL CHECK(precision IN ('YEAR','TERM','MONTH','WEEK','DAY','DATETIME','RANGE','UNKNOWN')),
 expression text NOT NULL DEFAULT '',
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(earliest_at IS NULL OR latest_at IS NULL OR earliest_at <= latest_at),
 UNIQUE(event_id,bound_kind)
);
CREATE INDEX idx_life_history_event_time_bounds ON life_history_event_time_bounds(owner_entity_id,event_id);

CREATE TABLE life_history_event_people (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 event_id uuid NOT NULL REFERENCES timeline_events(id),
 person_entity_id uuid NOT NULL REFERENCES entities(id),
 role text NOT NULL CHECK(role IN (
  'SUBJECT','PARTICIPANT','INITIATOR','DECISION_MAKER','WITNESS','CAREGIVER',
  'FAMILY_MEMBER','FRIEND','TEACHER','CLASSMATE','COLLEAGUE','ORGANIZER',
  'RECIPIENT','AFFECTED_PERSON','OPPONENT','UNKNOWN_ROLE'
 )),
 role_label text NOT NULL DEFAULT '',
 involvement text NOT NULL DEFAULT '',
 is_primary boolean NOT NULL DEFAULT false,
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(event_id,person_entity_id,role)
);
CREATE INDEX idx_life_history_event_people_person ON life_history_event_people(owner_entity_id,person_entity_id,event_id);

CREATE TABLE life_history_event_causality (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 cause_event_id uuid NOT NULL REFERENCES timeline_events(id),
 effect_event_id uuid NOT NULL REFERENCES timeline_events(id),
 relation_type text NOT NULL CHECK(relation_type IN (
  'DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES','PREVENTS',
  'LEADS_TO','RESULTS_IN','PART_OF','PRECEDES','CO_OCCURS_WITH',
  'CONTEXT_FOR','CORRELATED_WITH','CONTRADICTS'
 )),
 causal_strength text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(causal_strength IN ('NECESSARY','SUFFICIENT','CONTRIBUTORY','POSSIBLE','UNKNOWN')),
 explanation text NOT NULL DEFAULT '',
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 confidence numeric(4,3) CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(cause_event_id <> effect_event_id),
 UNIQUE(owner_entity_id,cause_event_id,effect_event_id,relation_type)
);
CREATE INDEX idx_life_history_event_causality_effect ON life_history_event_causality(owner_entity_id,effect_event_id);
CREATE INDEX idx_life_history_event_causality_cause ON life_history_event_causality(owner_entity_id,cause_event_id);

CREATE OR REPLACE FUNCTION validate_life_history_event_link_owners()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_a uuid; owner_b uuid; person_exists boolean;
BEGIN
 IF TG_TABLE_NAME = 'life_history_event_people' THEN
  SELECT owner_entity_id INTO owner_a FROM timeline_events WHERE id=NEW.event_id;
  SELECT EXISTS(
   SELECT 1 FROM entities WHERE id=NEW.person_entity_id AND deleted_at IS NULL
  ) INTO person_exists;
  IF owner_a IS DISTINCT FROM NEW.owner_entity_id OR NOT person_exists THEN
   RAISE EXCEPTION 'event participant link must reference an event owned by the subject and an existing person entity';
  END IF;
 ELSE
  SELECT owner_entity_id INTO owner_a FROM timeline_events WHERE id=NEW.cause_event_id;
  SELECT owner_entity_id INTO owner_b FROM timeline_events WHERE id=NEW.effect_event_id;
  IF owner_a IS DISTINCT FROM NEW.owner_entity_id OR owner_b IS DISTINCT FROM NEW.owner_entity_id THEN
   RAISE EXCEPTION 'life history event causality links must share owner';
  END IF;
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_event_people_owner
 BEFORE INSERT OR UPDATE ON life_history_event_people
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_event_link_owners();
CREATE TRIGGER validate_life_history_event_causality_owner
 BEFORE INSERT OR UPDATE ON life_history_event_causality
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_event_link_owners();

-- Causal/temporal ordering edges must not form directed cycles.
CREATE OR REPLACE FUNCTION prevent_life_history_event_causal_cycle()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE creates_cycle boolean;
BEGIN
 IF NEW.relation_type NOT IN ('DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES','PREVENTS','LEADS_TO','RESULTS_IN','PRECEDES') THEN
  RETURN NEW;
 END IF;
 WITH RECURSIVE reachable(event_id) AS (
  SELECT NEW.effect_event_id
  UNION
  SELECT c.effect_event_id
   FROM life_history_event_causality c
   JOIN reachable r ON c.cause_event_id=r.event_id
   WHERE c.owner_entity_id=NEW.owner_entity_id
    AND c.relation_type IN ('DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES','PREVENTS','LEADS_TO','RESULTS_IN','PRECEDES')
    AND NOT (TG_OP='UPDATE' AND c.id=OLD.id)
 )
 SELECT EXISTS(SELECT 1 FROM reachable WHERE event_id=NEW.cause_event_id) INTO creates_cycle;
 IF creates_cycle THEN RAISE EXCEPTION 'causal or temporal event graph cannot contain a directed cycle'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER prevent_life_history_event_causal_cycle
 BEFORE INSERT OR UPDATE ON life_history_event_causality
 FOR EACH ROW EXECUTE FUNCTION prevent_life_history_event_causal_cycle();

CREATE TABLE life_history_thread_dependencies (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 prerequisite_thread_id uuid NOT NULL REFERENCES life_history_threads(id),
 dependent_thread_id uuid NOT NULL REFERENCES life_history_threads(id),
 relation_type text NOT NULL CHECK(relation_type IN (
  'BLOCKS','DEPENDS_ON','ENABLES','PARALLEL_WITH','JOINT_COMPLETION','RELATED_TO'
 )),
 condition_type text NOT NULL DEFAULT 'MUST_COMPLETE'
  CHECK(condition_type IN ('MUST_COMPLETE','MUST_REACH_STATUS','MUST_PROGRESS','SOFT')),
 required_status text CHECK(required_status IN ('NOT_STARTED','ACTIVE','BLOCKED','PAUSED','COMPLETED','CANCELLED','ABANDONED','UNKNOWN')),
 required_progress numeric(5,2) CHECK(required_progress IS NULL OR required_progress BETWEEN 0 AND 100),
 is_hard_blocker boolean NOT NULL DEFAULT false,
 rationale text NOT NULL DEFAULT '',
 valid_from date,
 valid_to date,
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(prerequisite_thread_id <> dependent_thread_id),
 CHECK(valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from),
 CHECK(condition_type <> 'MUST_REACH_STATUS' OR required_status IS NOT NULL),
 CHECK(condition_type <> 'MUST_PROGRESS' OR required_progress IS NOT NULL),
 UNIQUE(owner_entity_id,prerequisite_thread_id,dependent_thread_id,relation_type)
);
CREATE INDEX idx_life_history_thread_dependencies_dependent
 ON life_history_thread_dependencies(owner_entity_id,dependent_thread_id);
CREATE INDEX idx_life_history_thread_dependencies_prerequisite
 ON life_history_thread_dependencies(owner_entity_id,prerequisite_thread_id);

CREATE OR REPLACE FUNCTION validate_life_history_thread_dependency()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prerequisite_owner uuid; dependent_owner uuid; cycle_found boolean;
BEGIN
 SELECT owner_entity_id INTO prerequisite_owner FROM life_history_threads WHERE id=NEW.prerequisite_thread_id;
 SELECT owner_entity_id INTO dependent_owner FROM life_history_threads WHERE id=NEW.dependent_thread_id;
 IF prerequisite_owner IS DISTINCT FROM NEW.owner_entity_id OR dependent_owner IS DISTINCT FROM NEW.owner_entity_id THEN
  RAISE EXCEPTION 'thread dependencies must share owner';
 END IF;
 IF NEW.is_hard_blocker AND NEW.relation_type IN ('BLOCKS','DEPENDS_ON') THEN
  WITH RECURSIVE reachable(thread_id) AS (
   SELECT NEW.dependent_thread_id
   UNION
   SELECT d.dependent_thread_id
    FROM life_history_thread_dependencies d
    JOIN reachable r ON d.prerequisite_thread_id=r.thread_id
    WHERE d.owner_entity_id=NEW.owner_entity_id
     AND d.is_hard_blocker=true
     AND d.relation_type IN ('BLOCKS','DEPENDS_ON')
     AND NOT (TG_OP='UPDATE' AND d.id=OLD.id)
  )
  SELECT EXISTS(SELECT 1 FROM reachable WHERE thread_id=NEW.prerequisite_thread_id) INTO cycle_found;
  IF cycle_found THEN RAISE EXCEPTION 'hard thread dependency graph cannot contain a cycle'; END IF;
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_thread_dependency
 BEFORE INSERT OR UPDATE ON life_history_thread_dependencies
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_thread_dependency();

ALTER TABLE life_history_thread_updates
 ADD COLUMN IF NOT EXISTS progress_percent numeric(5,2)
  CHECK(progress_percent IS NULL OR progress_percent BETWEEN 0 AND 100),
 ADD COLUMN IF NOT EXISTS progress_state text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(progress_state IN ('NOT_STARTED','IN_PROGRESS','PARTIAL','READY_FOR_REVIEW','DONE','UNKNOWN')),
 ADD COLUMN IF NOT EXISTS progress_units jsonb NOT NULL DEFAULT '{}',
 ADD COLUMN IF NOT EXISTS completion_override_reason text NOT NULL DEFAULT '';

COMMENT ON COLUMN life_history_thread_updates.progress_percent IS 'Optional evidence-backed progress; NULL means not quantifiable, never estimate.';
COMMENT ON COLUMN life_history_thread_updates.progress_units IS 'Optional structured completed/total/unit values when source evidence supports them.';
COMMENT ON COLUMN life_history_thread_updates.completion_override_reason IS 'Explicit explanation when a terminal outcome cannot be represented as 100 percent.';

CREATE OR REPLACE FUNCTION validate_life_history_progress_batch_thread()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE batch_owner uuid; batch_date date; batch_event uuid; thread_owner uuid; update_owner uuid;
 update_thread uuid; update_date date; update_batch uuid; segment_owner uuid; segment_date date; segment_batch uuid;
BEGIN
 SELECT owner_entity_id,calendar_date,outcome_event_id INTO batch_owner,batch_date,batch_event
  FROM life_history_progress_batches WHERE id=NEW.progress_batch_id;
 SELECT owner_entity_id INTO thread_owner FROM life_history_threads WHERE id=NEW.thread_id;
 SELECT owner_entity_id,thread_id,calendar_date,progress_batch_id
  INTO update_owner,update_thread,update_date,update_batch
  FROM life_history_thread_updates WHERE id=NEW.update_id;
 IF batch_owner IS DISTINCT FROM NEW.owner_entity_id OR thread_owner IS DISTINCT FROM NEW.owner_entity_id
  OR update_owner IS DISTINCT FROM NEW.owner_entity_id OR update_thread IS DISTINCT FROM NEW.thread_id
  OR update_date IS DISTINCT FROM batch_date OR update_batch IS DISTINCT FROM NEW.progress_batch_id THEN
  RAISE EXCEPTION 'progress batch, thread, update owner/date/batch mismatch';
 END IF;
 RETURN NEW;
END; $$;
CREATE OR REPLACE FUNCTION validate_life_history_activity_segment_batch()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE batch_owner uuid; batch_date date; thread_owner uuid;
BEGIN
 IF NEW.progress_batch_id IS NULL THEN RETURN NEW; END IF;
 SELECT owner_entity_id,calendar_date INTO batch_owner,batch_date
  FROM life_history_progress_batches WHERE id=NEW.progress_batch_id;
 SELECT owner_entity_id INTO thread_owner FROM life_history_threads WHERE id=NEW.thread_id;
 IF batch_owner IS DISTINCT FROM NEW.owner_entity_id OR thread_owner IS DISTINCT FROM NEW.owner_entity_id
  OR batch_date IS DISTINCT FROM NEW.calendar_date THEN
  RAISE EXCEPTION 'activity segment and progress batch owner/date mismatch';
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_activity_segment_batch
 BEFORE INSERT OR UPDATE ON life_history_activity_segments
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_activity_segment_batch();

CREATE OR REPLACE FUNCTION validate_life_history_event_time_bounds_owner()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE event_owner uuid;
BEGIN
 SELECT owner_entity_id INTO event_owner FROM timeline_events WHERE id=NEW.event_id;
 IF event_owner IS DISTINCT FROM NEW.owner_entity_id THEN
  RAISE EXCEPTION 'event time bounds must share event owner';
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_event_time_bounds_owner
 BEFORE INSERT OR UPDATE ON life_history_event_time_bounds
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_event_time_bounds_owner();

CREATE TRIGGER account_knowledge_storage_life_history_event_time_bounds
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_event_time_bounds FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_event_people
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_event_people FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_event_causality
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_event_causality FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_thread_dependencies
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_thread_dependencies FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_life_history_event_time_bounds
 BEFORE UPDATE OR DELETE ON life_history_event_time_bounds FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_event_people
 BEFORE UPDATE OR DELETE ON life_history_event_people FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_event_causality
 BEFORE UPDATE OR DELETE ON life_history_event_causality FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_thread_dependencies
 BEFORE UPDATE OR DELETE ON life_history_thread_dependencies FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

COMMENT ON TABLE life_history_event_people IS 'Normalized event-person roles; names resolve through entities and are never guessed.';
COMMENT ON TABLE life_history_event_causality IS 'Typed, evidence-backed causal and temporal graph between events; association is not automatically causation.';
COMMENT ON TABLE life_history_event_time_bounds IS 'Uncertain event time windows and natural-language expressions without fabricated timestamps.';
COMMENT ON TABLE life_history_thread_dependencies IS 'Explicit prerequisite/dependent edges; satisfying a dependency never auto-completes another thread.';
