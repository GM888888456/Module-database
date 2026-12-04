-- Preserve explicitly unknown event dates instead of inventing a coarser date.
ALTER TABLE timeline_events
    DROP CONSTRAINT IF EXISTS timeline_events_precision_check;
ALTER TABLE timeline_events
    ADD CONSTRAINT timeline_events_precision_check
    CHECK (precision IN ('YEAR','TERM','MONTH','DAY','DATETIME','RANGE','UNKNOWN'));

ALTER TABLE memory_items
    DROP CONSTRAINT IF EXISTS memory_items_event_precision_check;
ALTER TABLE memory_items
    ADD CONSTRAINT memory_items_event_precision_check
    CHECK (event_precision IN ('YEAR','TERM','MONTH','DAY','DATETIME','RANGE','UNKNOWN'));
