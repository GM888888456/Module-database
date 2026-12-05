-- Align persistent memory source/acquisition vocabularies with the
-- pre-primary intake protocol and canonical evidence model. Legacy values stay
-- valid so existing records and runtime callers remain compatible.

ALTER TABLE life_history_knowledge_sources
    DROP CONSTRAINT life_history_knowledge_sources_source_kind_check,
    ADD CONSTRAINT life_history_knowledge_sources_source_kind_check
    CHECK (source_kind IN (
        'PERSON','WEBSITE','WEB_PAGE','BOOK','PAPER','NEWS','OFFICIAL_RECORD',
        'PHOTO','VIDEO','AUDIO','CHAT','EMAIL','SOCIAL_POST','DATABASE',
        'DIRECT_OBSERVATION','PERSONAL_EXPERIENCE','OTHER','UNKNOWN',
        'SUBJECT_RECOLLECTION','FAMILY_ORAL_ACCOUNT','FRIEND_ORAL_ACCOUNT',
        'OTHER_PERSON_ACCOUNT','LETTER_OR_DIARY','SCHOOL_OR_OFFICIAL_DOCUMENT',
        'PUBLIC_RECORD','BOOK_OR_PUBLICATION','THIRD_PARTY_MESSAGE',
        'PROJECT_EXISTING_RECORD','INFERENCE_NOTE'
    ));

ALTER TABLE life_history_memory_acquisitions
    DROP CONSTRAINT life_history_memory_acquisitions_acquisition_channel_check,
    ADD CONSTRAINT life_history_memory_acquisitions_acquisition_channel_check
    CHECK (acquisition_channel IN (
        'PERSONAL_EXPERIENCE','DIRECT_OBSERVATION','TOLD_BY_PERSON','WITNESSED_BY_OTHER',
        'WEB_SEARCH','READING','NEWS_MEDIA','OFFICIAL_DOCUMENT','PHOTO_VIDEO_AUDIO',
        'CHAT_MESSAGE','SOCIAL_MEDIA','DATABASE_LOOKUP','LLM_INFERENCE',
        'CROSS_SOURCE_SYNTHESIS','UNKNOWN',
        'SELF_RECOLLECTION','FRIEND_TOLD','FAMILY_TOLD','OTHER_PERSON_TOLD',
        'PHOTO_VIDEO_REVIEW','AUDIO_REVIEW','DOCUMENT_REVIEW','PUBLIC_RECORD',
        'THIRD_PARTY_MESSAGE','USER_SUPPLIED_ACCOUNT','INFERENCE'
    ));

-- Legacy TOLD_BY_PERSON rows still require a resolved informant entity. The
-- normalized FAMILY/FRIEND/OTHER_PERSON_TOLD channels can preserve testimony
-- when the speaker is not yet resolved; if an ID is supplied it remains linked.
ALTER TABLE life_history_memory_acquisitions
    DROP CONSTRAINT life_history_memory_acquisitions_check,
    ADD CONSTRAINT life_history_memory_acquisitions_informant_channel_check
    CHECK (
        (acquisition_channel = 'TOLD_BY_PERSON' AND informant_entity_id IS NOT NULL)
        OR acquisition_channel IN ('FAMILY_TOLD','FRIEND_TOLD','OTHER_PERSON_TOLD')
        OR (
            acquisition_channel NOT IN (
                'TOLD_BY_PERSON','FAMILY_TOLD','FRIEND_TOLD','OTHER_PERSON_TOLD'
            )
            AND informant_entity_id IS NULL
        )
    );

COMMENT ON COLUMN life_history_knowledge_sources.source_kind IS
'Supports both legacy source kinds and normalized evidence source types from the life-history intake contract.';

COMMENT ON COLUMN life_history_memory_acquisitions.acquisition_channel IS
'Supports legacy acquisition channels and normalized intake channels; knowledge_holder and acquisition_context remain separately constrained.';
