-- Persistent life threads and cross-day continuity for life-history events.
CREATE TABLE life_history_threads (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 thread_key text NOT NULL,
 title text NOT NULL,
 goal text NOT NULL DEFAULT '',
 origin_event_id uuid REFERENCES timeline_events(id),
 status text NOT NULL DEFAULT 'UNKNOWN' CHECK(status IN ('NOT_STARTED','ACTIVE','BLOCKED','PAUSED','COMPLETED','CANCELLED','ABANDONED','UNKNOWN')),
 started_at date,
 ended_at date,
 participants uuid[] NOT NULL DEFAULT '{}',
 dependencies jsonb NOT NULL DEFAULT '[]',
 blocking_reason text,
 next_action text,
 success_criteria text,
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN' CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 partition text NOT NULL DEFAULT 'GROWTH' CHECK(partition IN ('FOUNDATION','GROWTH')),
 visibility text NOT NULL DEFAULT 'PRIVATE' CHECK(visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK(mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(owner_entity_id,thread_key),
 CHECK(ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at),
 CHECK(status <> 'COMPLETED' OR ended_at IS NOT NULL),
 CHECK(status <> 'BLOCKED' OR blocking_reason IS NOT NULL)
);
CREATE INDEX idx_life_history_threads_open ON life_history_threads(owner_entity_id,status,started_at) WHERE status IN ('ACTIVE','BLOCKED','PAUSED','UNKNOWN');

CREATE TABLE life_history_thread_updates (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 thread_id uuid NOT NULL REFERENCES life_history_threads(id),
 calendar_day_id uuid REFERENCES life_history_calendar_days(id),
 calendar_date date NOT NULL,
 sequence_no integer NOT NULL CHECK(sequence_no > 0),
 occurred_at timestamptz,
 previous_state_id uuid REFERENCES life_history_thread_updates(id),
 status_before text NOT NULL CHECK(status_before IN ('NOT_STARTED','ACTIVE','BLOCKED','PAUSED','COMPLETED','CANCELLED','ABANDONED','UNKNOWN')),
 status_after text NOT NULL CHECK(status_after IN ('NOT_STARTED','ACTIVE','BLOCKED','PAUSED','COMPLETED','CANCELLED','ABANDONED','UNKNOWN')),
 progress text NOT NULL DEFAULT '',
 blocker text,
 transition_reason text NOT NULL DEFAULT '',
 next_action text,
 related_event_ids uuid[] NOT NULL DEFAULT '{}',
 evidence_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN' CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(thread_id,calendar_date,sequence_no),
 CHECK(status_after <> 'BLOCKED' OR blocker IS NOT NULL),
 CHECK(status_before = status_after OR length(trim(transition_reason)) > 0),
 CHECK(status_after NOT IN ('COMPLETED','CANCELLED','ABANDONED') OR length(trim(progress)) > 0)
);
CREATE INDEX idx_life_history_thread_updates_date ON life_history_thread_updates(owner_entity_id,calendar_date,sequence_no,thread_id);
CREATE TABLE life_history_activity_segments (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 thread_id uuid NOT NULL REFERENCES life_history_threads(id),
 calendar_date date NOT NULL,
 sequence_no integer NOT NULL CHECK(sequence_no > 0),
 event_id uuid REFERENCES timeline_events(id),
 segment_kind text NOT NULL DEFAULT 'WORK' CHECK(segment_kind IN ('WORK','SOCIAL','TRAVEL','REST','CARE','STUDY','HOUSEHOLD','OTHER')),
 action text NOT NULL,
 started_at timestamptz,
 ended_at timestamptz,
 segment_status text NOT NULL DEFAULT 'UNKNOWN' CHECK(segment_status IN ('ACTIVE','PAUSED','RESUMED','COMPLETED','INTERRUPTED','UNKNOWN')),
 interruption_reason text,
 resumes_segment_id uuid REFERENCES life_history_activity_segments(id),
 parallel_group_key text,
 participants uuid[] NOT NULL DEFAULT '{}',
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN' CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at),
 CHECK(segment_status <> 'INTERRUPTED' OR interruption_reason IS NOT NULL),
 UNIQUE(owner_entity_id,calendar_date,sequence_no)
);
CREATE INDEX idx_life_history_activity_segments_thread ON life_history_activity_segments(owner_entity_id,thread_id,calendar_date,sequence_no);
CREATE INDEX idx_life_history_activity_segments_day ON life_history_activity_segments(owner_entity_id,calendar_date,started_at);
CREATE TABLE life_history_daily_activity_stream (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 calendar_day_id uuid REFERENCES life_history_calendar_days(id),
 calendar_date date NOT NULL,
 sequence_no integer NOT NULL CHECK(sequence_no > 0),
 activity_segment_id uuid NOT NULL REFERENCES life_history_activity_segments(id),
 stream_note text NOT NULL DEFAULT '',
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(owner_entity_id,calendar_date,sequence_no),
 UNIQUE(activity_segment_id)
);
CREATE INDEX idx_life_history_daily_activity_stream_day ON life_history_daily_activity_stream(owner_entity_id,calendar_date,sequence_no);

CREATE TABLE life_history_event_continuity (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_entity_id uuid NOT NULL REFERENCES entities(id),
 from_event_id uuid NOT NULL REFERENCES timeline_events(id),
 to_event_id uuid NOT NULL REFERENCES timeline_events(id),
 relation_type text NOT NULL CHECK(relation_type IN ('CONTINUES','DEPENDS_ON','BLOCKED_BY','RESUMES','RESULTS_IN','REPLACES','PARALLEL_WITH','CONTRADICTS')),
 rationale text NOT NULL,
 source_refs text[] NOT NULL DEFAULT '{}',
 verification text NOT NULL DEFAULT 'UNKNOWN' CHECK(verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(from_event_id <> to_event_id),
 UNIQUE(owner_entity_id,from_event_id,to_event_id,relation_type)
);
CREATE INDEX idx_life_history_event_continuity_to ON life_history_event_continuity(owner_entity_id,to_event_id);

CREATE FUNCTION validate_life_history_continuity_link() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source_owner uuid; target_owner uuid; source_start timestamptz; target_start timestamptz;
BEGIN
 SELECT owner_entity_id,start_at INTO source_owner,source_start FROM timeline_events WHERE id=NEW.from_event_id;
 SELECT owner_entity_id,start_at INTO target_owner,target_start FROM timeline_events WHERE id=NEW.to_event_id;
 IF source_owner IS DISTINCT FROM NEW.owner_entity_id OR target_owner IS DISTINCT FROM NEW.owner_entity_id THEN
  RAISE EXCEPTION 'continuity events must share the declared owner';
 END IF;
 IF NEW.relation_type IN ('CONTINUES','RESUMES','RESULTS_IN') AND source_start IS NOT NULL AND target_start IS NOT NULL AND target_start < source_start THEN
  RAISE EXCEPTION 'continuity target cannot precede its source event';
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER validate_life_history_continuity_link BEFORE INSERT OR UPDATE ON life_history_event_continuity FOR EACH ROW EXECUTE FUNCTION validate_life_history_continuity_link();

CREATE TRIGGER account_knowledge_storage_life_history_threads BEFORE INSERT OR UPDATE OR DELETE ON life_history_threads FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_thread_updates BEFORE INSERT OR UPDATE OR DELETE ON life_history_thread_updates FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_activity_segments BEFORE INSERT OR UPDATE OR DELETE ON life_history_activity_segments FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_daily_activity_stream BEFORE INSERT OR UPDATE OR DELETE ON life_history_daily_activity_stream FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_event_continuity BEFORE INSERT OR UPDATE OR DELETE ON life_history_event_continuity FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER protect_foundation_life_history_threads BEFORE UPDATE OR DELETE ON life_history_threads FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_thread_updates BEFORE UPDATE OR DELETE ON life_history_thread_updates FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_activity_segments BEFORE UPDATE OR DELETE ON life_history_activity_segments FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_daily_activity_stream BEFORE UPDATE OR DELETE ON life_history_daily_activity_stream FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_event_continuity BEFORE UPDATE OR DELETE ON life_history_event_continuity FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
