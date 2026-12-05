-- Distinguish what the subject knows from what the project has learned about the subject.
-- A chat message supplied to Amo is not evidence that Shen Xinmo herself learned the fact then.
ALTER TABLE life_history_memory_acquisitions
    ADD COLUMN knowledge_holder text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (knowledge_holder IN ('SUBJECT','PROJECT','INFORMANT','UNKNOWN')),
    ADD COLUMN acquisition_context text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (acquisition_context IN (
            'SUBJECT_LEARNING','PROJECT_INGESTION','INFORMANT_REPORT','OTHER','UNKNOWN'
        )),
    ADD COLUMN knowledge_holder_note text NOT NULL DEFAULT '';

CREATE INDEX idx_life_history_acquisition_holder
    ON life_history_memory_acquisitions(owner_entity_id, knowledge_holder, acquisition_context);
