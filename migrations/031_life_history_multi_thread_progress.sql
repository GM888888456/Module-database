-- One activity may advance multiple threads; one milestone batch may
-- transition several threads together without inventing a sequential order.
CREATE TABLE life_history_progress_batches (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 calendar_date date NOT NULL,
 batch_key text NOT NULL,
 outcome_event_id uuid REFERENCES timeline_events(id),
 outcome_summary text NOT NULL DEFAULT '',
 completion_reason text NOT NULL DEFAULT '',
 evidence_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(owner_entity_id,calendar_date,batch_key)
);

ALTER TABLE life_history_thread_updates
 ADD COLUMN IF NOT EXISTS progress_batch_id uuid REFERENCES life_history_progress_batches(id);

ALTER TABLE life_history_activity_segments
 ADD COLUMN IF NOT EXISTS progress_batch_id uuid REFERENCES life_history_progress_batches(id);

CREATE TABLE life_history_activity_segment_threads (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 activity_segment_id uuid NOT NULL REFERENCES life_history_activity_segments(id),
 thread_id uuid NOT NULL REFERENCES life_history_threads(id),
 relation_role text NOT NULL DEFAULT 'ADVANCES'
  CHECK(relation_role IN ('PRIMARY','ADVANCES','SUPPORTS','BLOCKS','COMPLETES','AFFECTS')),
 contribution text NOT NULL DEFAULT '',
 resulting_status text CHECK(resulting_status IN ('NOT_STARTED','ACTIVE','BLOCKED','PAUSED','COMPLETED','CANCELLED','ABANDONED','UNKNOWN')),
 evidence_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(activity_segment_id,thread_id)
);
CREATE INDEX idx_life_history_segment_threads_thread
 ON life_history_activity_segment_threads(owner_entity_id,thread_id,activity_segment_id);

CREATE TABLE life_history_progress_batch_threads (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 progress_batch_id uuid NOT NULL REFERENCES life_history_progress_batches(id),
 thread_id uuid NOT NULL REFERENCES life_history_threads(id),
 update_id uuid NOT NULL REFERENCES life_history_thread_updates(id),
 outcome_role text NOT NULL DEFAULT 'PROGRESSED'
  CHECK(outcome_role IN ('PROGRESSED','COMPLETED','CANCELLED','ABANDONED','UNBLOCKED','BLOCKED')),
 outcome_note text NOT NULL DEFAULT '',
 evidence_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN'
  CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(progress_batch_id,thread_id),
 UNIQUE(update_id)
);

CREATE OR REPLACE FUNCTION validate_life_history_segment_thread_link()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE segment_owner uuid; thread_owner uuid;
BEGIN
 SELECT owner_entity_id INTO segment_owner FROM life_history_activity_segments WHERE id=NEW.activity_segment_id;
 SELECT owner_entity_id INTO thread_owner FROM life_history_threads WHERE id=NEW.thread_id;
 IF segment_owner IS DISTINCT FROM NEW.owner_entity_id OR thread_owner IS DISTINCT FROM NEW.owner_entity_id THEN
  RAISE EXCEPTION 'activity-to-thread link must share owner';
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_segment_thread_link
 BEFORE INSERT OR UPDATE ON life_history_activity_segment_threads
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_segment_thread_link();

CREATE OR REPLACE FUNCTION validate_life_history_progress_batch_thread()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE batch_owner uuid; batch_date date; thread_owner uuid; update_owner uuid; update_thread uuid; update_date date;
BEGIN
 SELECT owner_entity_id,calendar_date INTO batch_owner,batch_date FROM life_history_progress_batches WHERE id=NEW.progress_batch_id;
 SELECT owner_entity_id INTO thread_owner FROM life_history_threads WHERE id=NEW.thread_id;
 SELECT owner_entity_id,thread_id,calendar_date INTO update_owner,update_thread,update_date
  FROM life_history_thread_updates WHERE id=NEW.update_id;
 IF batch_owner IS DISTINCT FROM NEW.owner_entity_id OR thread_owner IS DISTINCT FROM NEW.owner_entity_id
    OR update_owner IS DISTINCT FROM NEW.owner_entity_id OR update_thread IS DISTINCT FROM NEW.thread_id
    OR update_date IS DISTINCT FROM batch_date THEN
  RAISE EXCEPTION 'progress batch, thread, update owner/date mismatch';
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_progress_batch_thread
 BEFORE INSERT OR UPDATE ON life_history_progress_batch_threads
 FOR EACH ROW EXECUTE FUNCTION validate_life_history_progress_batch_thread();

CREATE TRIGGER account_knowledge_storage_life_history_progress_batches
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_progress_batches
 FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_activity_segment_threads
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_activity_segment_threads
 FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_progress_batch_threads
 BEFORE INSERT OR UPDATE OR DELETE ON life_history_progress_batch_threads
 FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER protect_foundation_life_history_progress_batches
 BEFORE UPDATE OR DELETE ON life_history_progress_batches FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_activity_segment_threads
 BEFORE UPDATE OR DELETE ON life_history_activity_segment_threads FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_progress_batch_threads
 BEFORE UPDATE OR DELETE ON life_history_progress_batch_threads FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

COMMENT ON TABLE life_history_activity_segment_threads IS
'Many-to-many bridge: one real-world activity segment may advance, support, block, or complete multiple life threads.';
COMMENT ON TABLE life_history_progress_batches IS
'An atomic same-day outcome batch; multiple thread updates can share one completion or milestone without a fabricated order.';
COMMENT ON TABLE life_history_progress_batch_threads IS
'Associates every thread transition in a shared outcome batch with its own update and outcome role.';
