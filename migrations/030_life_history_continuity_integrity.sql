-- Repair metadata required by the shared storage-accounting triggers and
-- enforce owner/date/state-chain integrity for parallel daily activity records.
ALTER TABLE life_history_thread_updates
 ADD COLUMN IF NOT EXISTS partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
 ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 ADD COLUMN IF NOT EXISTS mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

ALTER TABLE life_history_activity_segments
 ADD COLUMN IF NOT EXISTS calendar_day_id uuid REFERENCES life_history_calendar_days(id),
 ADD COLUMN IF NOT EXISTS partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
 ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 ADD COLUMN IF NOT EXISTS mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

ALTER TABLE life_history_daily_activity_stream
 ADD COLUMN IF NOT EXISTS partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
 ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 ADD COLUMN IF NOT EXISTS mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

ALTER TABLE life_history_event_continuity
 ADD COLUMN IF NOT EXISTS partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
 ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
 ADD COLUMN IF NOT EXISTS mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

CREATE OR REPLACE FUNCTION validate_life_history_thread_update()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
 thread_owner uuid;
 previous_row life_history_thread_updates%ROWTYPE;
 day_owner uuid;
 day_date date;
BEGIN
 SELECT owner_entity_id INTO thread_owner FROM life_history_threads WHERE id = NEW.thread_id;
 IF thread_owner IS NULL OR thread_owner <> NEW.owner_entity_id THEN
  RAISE EXCEPTION 'thread update owner must match its thread owner';
 END IF;
 IF NEW.calendar_day_id IS NOT NULL THEN
  SELECT owner_entity_id, calendar_date INTO day_owner, day_date
   FROM life_history_calendar_days WHERE id = NEW.calendar_day_id;
  IF day_owner IS DISTINCT FROM NEW.owner_entity_id OR day_date IS DISTINCT FROM NEW.calendar_date THEN
   RAISE EXCEPTION 'thread update calendar day owner/date mismatch';
  END IF;
 END IF;
 IF NEW.previous_state_id IS NOT NULL THEN
  SELECT * INTO previous_row FROM life_history_thread_updates WHERE id = NEW.previous_state_id;
  IF previous_row.id IS NULL OR previous_row.thread_id <> NEW.thread_id THEN
   RAISE EXCEPTION 'previous state must belong to the same thread';
  END IF;
  IF (previous_row.calendar_date, previous_row.sequence_no) >= (NEW.calendar_date, NEW.sequence_no) THEN
   RAISE EXCEPTION 'previous state must precede the current state';
  END IF;
  IF previous_row.status_after <> NEW.status_before THEN
   RAISE EXCEPTION 'status_before must equal previous state status_after';
  END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER validate_life_history_thread_update
BEFORE INSERT OR UPDATE ON life_history_thread_updates
FOR EACH ROW EXECUTE FUNCTION validate_life_history_thread_update();

CREATE OR REPLACE FUNCTION validate_life_history_activity_segment()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
 thread_owner uuid;
 event_owner uuid;
 prior_segment life_history_activity_segments%ROWTYPE;
 day_owner uuid;
 day_date date;
BEGIN
 SELECT owner_entity_id INTO thread_owner FROM life_history_threads WHERE id = NEW.thread_id;
 IF thread_owner IS NULL OR thread_owner <> NEW.owner_entity_id THEN
  RAISE EXCEPTION 'activity segment owner must match its thread owner';
 END IF;
 IF NEW.event_id IS NOT NULL THEN
  SELECT owner_entity_id INTO event_owner FROM timeline_events WHERE id = NEW.event_id;
  IF event_owner IS DISTINCT FROM NEW.owner_entity_id THEN
   RAISE EXCEPTION 'activity segment event owner mismatch';
  END IF;
 END IF;
 IF NEW.calendar_day_id IS NOT NULL THEN
  SELECT owner_entity_id, calendar_date INTO day_owner, day_date
   FROM life_history_calendar_days WHERE id = NEW.calendar_day_id;
  IF day_owner IS DISTINCT FROM NEW.owner_entity_id OR day_date IS DISTINCT FROM NEW.calendar_date THEN
   RAISE EXCEPTION 'activity segment calendar day owner/date mismatch';
  END IF;
 END IF;
 IF NEW.resumes_segment_id IS NOT NULL THEN
  SELECT * INTO prior_segment FROM life_history_activity_segments WHERE id = NEW.resumes_segment_id;
  IF prior_segment.id IS NULL OR prior_segment.thread_id <> NEW.thread_id
     OR prior_segment.owner_entity_id <> NEW.owner_entity_id THEN
   RAISE EXCEPTION 'resumed segment must belong to the same thread and owner';
  END IF;
  IF (prior_segment.calendar_date, prior_segment.sequence_no) >= (NEW.calendar_date, NEW.sequence_no) THEN
   RAISE EXCEPTION 'resumed segment must precede the resuming segment';
  END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER validate_life_history_activity_segment
BEFORE INSERT OR UPDATE ON life_history_activity_segments
FOR EACH ROW EXECUTE FUNCTION validate_life_history_activity_segment();

CREATE OR REPLACE FUNCTION validate_life_history_daily_stream_entry()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
 segment_owner uuid;
 segment_date date;
BEGIN
 SELECT owner_entity_id, calendar_date INTO segment_owner, segment_date
  FROM life_history_activity_segments WHERE id = NEW.activity_segment_id;
 IF segment_owner IS DISTINCT FROM NEW.owner_entity_id OR segment_date IS DISTINCT FROM NEW.calendar_date THEN
  RAISE EXCEPTION 'daily stream entry owner/date must match its activity segment';
 END IF;
 IF NEW.calendar_day_id IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM life_history_calendar_days d
  WHERE d.id = NEW.calendar_day_id
    AND d.owner_entity_id = NEW.owner_entity_id
    AND d.calendar_date = NEW.calendar_date
 ) THEN
  RAISE EXCEPTION 'daily stream calendar day owner/date mismatch';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER validate_life_history_daily_stream_entry
BEFORE INSERT OR UPDATE ON life_history_daily_activity_stream
FOR EACH ROW EXECUTE FUNCTION validate_life_history_daily_stream_entry();

CREATE OR REPLACE FUNCTION sync_life_history_thread_latest_state()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE latest life_history_thread_updates%ROWTYPE;
BEGIN
 SELECT * INTO latest FROM life_history_thread_updates
 WHERE thread_id = NEW.thread_id
 ORDER BY calendar_date DESC, sequence_no DESC LIMIT 1;
 UPDATE life_history_threads
 SET status = latest.status_after,
     ended_at = CASE WHEN latest.status_after IN ('COMPLETED','CANCELLED','ABANDONED')
                     THEN latest.calendar_date ELSE NULL END,
     updated_at = now()
 WHERE id = NEW.thread_id;
 RETURN NEW;
END;
$$;
CREATE TRIGGER sync_life_history_thread_latest_state
AFTER INSERT OR UPDATE ON life_history_thread_updates
FOR EACH ROW EXECUTE FUNCTION sync_life_history_thread_latest_state();

CREATE OR REPLACE FUNCTION prevent_terminal_thread_reopen()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE latest_status text;
BEGIN
 SELECT status_after INTO latest_status FROM life_history_thread_updates
 WHERE thread_id = NEW.thread_id
 ORDER BY calendar_date DESC, sequence_no DESC LIMIT 1;
 IF latest_status IN ('COMPLETED','CANCELLED','ABANDONED')
    AND NEW.status_before = latest_status
    AND NEW.status_after NOT IN ('COMPLETED','CANCELLED','ABANDONED') THEN
  RAISE EXCEPTION 'terminal thread requires an explicit new thread or reviewed correction';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER prevent_terminal_thread_reopen
BEFORE INSERT ON life_history_thread_updates
FOR EACH ROW EXECUTE FUNCTION prevent_terminal_thread_reopen();

COMMENT ON TABLE life_history_activity_segments IS
'An ordered activity segment within a day. Multiple segments may belong to one thread; interruptions and resumptions never imply thread completion.';
COMMENT ON TABLE life_history_daily_activity_stream IS
'Unbounded ordered daily activity stream. Sequence is narrative order when exact timestamps are unknown; separate threads may interleave or overlap.';
COMMENT ON TABLE life_history_thread_updates IS
'Appendable per-thread state snapshots; multiple updates per thread/date are allowed and chained with previous_state_id.';
