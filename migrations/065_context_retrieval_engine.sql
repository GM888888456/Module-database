-- 065_context_retrieval_engine.sql
-- Context Retrieval Engine（智慧体前置基础设施，模型无关）五类表落地。
--
-- 纯增量、幂等：全部 CREATE TABLE / ADD COLUMN / CREATE INDEX ... IF NOT EXISTS；
-- memory_events 的 event_type CHECK 扩展沿用 057 的“动态发现约束名后 DROP/ADD”
-- 模式，重跑本文件为 no-op。不修改 001-064 已建对象的既有列，不删除数据。
--
-- 五类表与消费方（src/amo_data/context_retrieval.py）的对应：
--   1. messages               原始聊天（说话人/接收对象/时间）——原文层，追加不改动。
--   2. conversation_summaries 会话阶段摘要——模型生成层；source_message_ids 回指原文，
--      generated_by 记录生成模型，state/stale 支持第⑤步“新对话入库后旧摘要失效”。
--      与 055 memory_consolidated_summaries 的区分：后者是长期记忆固化（跨会话、
--      带 SourcePointer 链），本表是“当前会话的阶段上下文摘要”，供组装器直接引用。
--   3. memory_events          已有（054/057），此处补全：occurred_at（事件时间 vs
--      入库时间）、conversation_id/message_id（回指）、topic/summary/importance；
--      event_type 扩三类上下文引擎事件（见下）。
--   4. entity_relations       人物身份/关系/称呼。001 已有通用 relationships 表
--      （from/to/relation_type），本表面向上下文引擎补人物域字段：称呼 appellation、
--      身份标签 identity_label、来源种类 source_kind（含“从 entities+facts 提炼”），
--      并以 source_relation_id 可空回指 relationships 保持溯源，不复制其数据。
--   5. memory_embeddings      语义向量 + 关联记录 ID（多态 target_table/target_id）。
--      不扩展 026 knowledge_chunk_embeddings：该表 FK 绑定 knowledge_document_chunks、
--      限 512 维知识语料且带 append-only/foundation 触发器；本表面向会话记忆
--      （messages/summaries/events/relations/retrieval_documents），并携带
--      target_kind 来源类别（RAW_MESSAGE vs MODEL_SUMMARY 分开，供来源保留）。
--      维度对齐平台现有本地 512 维向量模型；换模型=新 model_id 行（UNIQUE 含 model_id）。

-- ---------------------------------------------------------------------------
-- 1. messages —— 原始聊天。原文层：只追加，不改写（运行时角色本无 DELETE 权限）。
--    FTS 双通道与 001/053 retrieval_documents 同构：simple 分词 + zh_tokens
--    （Jieba 分词镜像，由写入方/回填工具维护，可空回退）。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id text NOT NULL CHECK (char_length(btrim(conversation_id)) > 0),
    turn_index integer NOT NULL CHECK (turn_index >= 0),
    -- 说话人：speaker_id 为 entities 实体（可空：外部渠道未映射时仅存名字）。
    speaker_id uuid REFERENCES entities(id),
    speaker_name text NOT NULL DEFAULT '',
    speaker_role text NOT NULL DEFAULT 'user'
        CHECK (speaker_role IN ('user', 'assistant', 'system', 'tool')),
    -- 接收对象：群键/频道/实体 id 文本；recipient_entity_id 为可选实体回指。
    recipient text NOT NULL DEFAULT '',
    recipient_entity_id uuid REFERENCES entities(id),
    content text NOT NULL,
    content_type text NOT NULL DEFAULT 'text'
        CHECK (content_type IN ('text', 'markdown', 'image_ref', 'audio_ref', 'system_note')),
    zh_tokens text,
    search_vector tsvector GENERATED ALWAYS AS (
        to_tsvector('simple', coalesce(content, ''))
    ) STORED,
    search_vector_zh tsvector GENERATED ALWAYS AS (
        to_tsvector('simple', coalesce(zh_tokens, ''))
    ) STORED,
    token_count integer CHECK (token_count IS NULL OR token_count >= 0),
    metadata jsonb NOT NULL DEFAULT '{}',
    occurred_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, turn_index)
);
-- 时间检索主路径：会话内按轮次/时间倒序（最近 20 轮、最近一天/一周）。
CREATE INDEX IF NOT EXISTS idx_messages_conversation_turn
    ON messages(conversation_id, turn_index DESC);
CREATE INDEX IF NOT EXISTS idx_messages_conversation_time
    ON messages(conversation_id, occurred_at DESC);
-- 跨会话时间检索（最近一天/一周，不限会话）。
CREATE INDEX IF NOT EXISTS idx_messages_occurred_at
    ON messages(occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_speaker_time
    ON messages(speaker_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_recipient
    ON messages(recipient, occurred_at DESC)
    WHERE recipient <> '';
CREATE INDEX IF NOT EXISTS idx_messages_fts
    ON messages USING gin(search_vector);
CREATE INDEX IF NOT EXISTS idx_messages_fts_zh
    ON messages USING gin(search_vector_zh);

COMMENT ON TABLE messages IS
    'Context Retrieval Engine: raw chat turns (speaker/recipient/time). Append-only original text; never rewritten by summarisation.';

-- ---------------------------------------------------------------------------
-- 2. conversation_summaries —— 会话阶段摘要（模型生成层）。
--    来源保留硬约束：generated_by/generator_kind 必填语义（生成者+种类），
--    source_message_ids 回指原文；检索组装时按 target_kind=MODEL_SUMMARY 与
--    原文分节渲染，摘要绝不冒充聊天记录。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversation_summaries (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id text NOT NULL CHECK (char_length(btrim(conversation_id)) > 0),
    stage text NOT NULL DEFAULT ''
        CHECK (char_length(stage) <= 200),
    summary text NOT NULL CHECK (char_length(btrim(summary)) > 0),
    -- 覆盖范围：轮次区间 + 时间窗（双口径，轮次优先）。
    start_turn integer CHECK (start_turn IS NULL OR start_turn >= 0),
    end_turn integer CHECK (end_turn IS NULL OR end_turn >= 0),
    window_start timestamptz,
    window_end timestamptz,
    source_message_ids uuid[] NOT NULL DEFAULT '{}',
    source_count integer NOT NULL DEFAULT 0 CHECK (source_count >= 0),
    -- 生成者溯源：哪个模型/什么种类生成（摘要≠原文的存储层证据）。
    generated_by text NOT NULL DEFAULT '',
    generator_kind text NOT NULL DEFAULT 'MODEL'
        CHECK (generator_kind IN ('MODEL', 'HUMAN', 'SYSTEM')),
    generation_notes text,
    supersedes uuid REFERENCES conversation_summaries(id),
    -- 第⑤步：新对话入库后，覆盖旧轮次的摘要置 stale/SUPERSEDED，重算后替换。
    state text NOT NULL DEFAULT 'ACTIVE'
        CHECK (state IN ('ACTIVE', 'STALE', 'SUPERSEDED', 'RETRACTED')),
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION', 'GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE', 'RELATIONSHIP', 'GROUP', 'PUBLIC')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    CHECK (end_turn IS NULL OR start_turn IS NULL OR end_turn >= start_turn),
    CHECK (window_end IS NULL OR window_start IS NULL OR window_end >= window_start)
);
CREATE INDEX IF NOT EXISTS idx_conversation_summaries_conversation
    ON conversation_summaries(conversation_id, state, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversation_summaries_window
    ON conversation_summaries(window_end DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS idx_conversation_summaries_stale
    ON conversation_summaries(conversation_id)
    WHERE state IN ('ACTIVE', 'STALE') AND deleted_at IS NULL;

COMMENT ON TABLE conversation_summaries IS
    'Context Retrieval Engine: per-conversation stage summaries. Model-generated layer; source_message_ids + generated_by keep provenance separate from raw messages.';

-- ---------------------------------------------------------------------------
-- 3. memory_events —— 已有表补全（054 建表、057 扩类型；此处补上下文引擎字段）。
-- ---------------------------------------------------------------------------
ALTER TABLE memory_events
    ADD COLUMN IF NOT EXISTS occurred_at timestamptz,
    ADD COLUMN IF NOT EXISTS conversation_id text,
    ADD COLUMN IF NOT EXISTS message_id uuid,
    ADD COLUMN IF NOT EXISTS topic text,
    ADD COLUMN IF NOT EXISTS summary text,
    ADD COLUMN IF NOT EXISTS importance smallint NOT NULL DEFAULT 50
        CHECK (importance BETWEEN 0 AND 100);

-- 存量行 occurred_at 回填为 created_at（幂等：仅更新 NULL）。
UPDATE memory_events SET occurred_at = created_at WHERE occurred_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_memory_events_occurred_at
    ON memory_events(occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_memory_events_conversation_time
    ON memory_events(conversation_id, occurred_at DESC);

-- event_type 扩三类（057 同款幂等模式）：上下文引擎第⑤步记忆更新的三种产出。
--   MessageReceived        新对话入库（messages 原文已存，事件驱动下游）
--   ConversationSummarized 会话摘要更新（旧摘要 stale、新摘要生成）
--   RelationExtracted      人物关系/称呼提炼（entity_relations 写入或候选）
DO $$
DECLARE
    constraint_name text;
BEGIN
    SELECT c.conname INTO constraint_name
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE t.relname = 'memory_events'
      AND n.nspname = 'public'
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) LIKE '%event_type%'
    LIMIT 1;

    IF constraint_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE memory_events DROP CONSTRAINT %I', constraint_name);
    END IF;

    ALTER TABLE memory_events
        ADD CONSTRAINT ck_memory_events_event_type
        CHECK (event_type IN (
            'ConversationTurn', 'TaskCompleted', 'DecisionMade', 'UserCorrection',
            'FileChanged', 'AgentHandoff', 'IncidentResolved',
            'InterestExpressed', 'ScheduleMentioned', 'EmotionTriggered', 'PromiseMade',
            'MessageReceived', 'ConversationSummarized', 'RelationExtracted'
        ));
END
$$;

-- ---------------------------------------------------------------------------
-- 4. entity_relations —— 人物身份/关系/称呼（面向上下文引擎的人物关系投影）。
--    与 001 relationships 的分工：relationships 是通用实体关系登记；本表承载
--    人物域称呼/身份标签与“从 entities+facts 提炼”的来源标记，供双检索的
--    关系一路直接消费。object_entity_id 可空：空表示主体自身的身份/称呼属性。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS entity_relations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_entity_id uuid NOT NULL REFERENCES entities(id),
    object_entity_id uuid REFERENCES entities(id),
    relation_type text NOT NULL CHECK (char_length(btrim(relation_type)) > 0),
    relation_label text NOT NULL DEFAULT '',
    -- 称呼：subject 对 object 的称呼（如“哥”“王老师”），或他人对 subject 的称呼。
    appellation text NOT NULL DEFAULT '',
    -- 身份标签：object 对 subject 的身份（如“母亲”“房东”“同事”）。
    identity_label text NOT NULL DEFAULT '',
    directionality text NOT NULL DEFAULT 'DIRECTED'
        CHECK (directionality IN ('DIRECTED', 'SYMMETRIC')),
    status text NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE', 'INACTIVE', 'PENDING', 'DISPUTED', 'ENDED')),
    -- 来源种类：直接陈述 / 从 entities+facts 提炼 / 模型推断 / 用户陈述。
    source_kind text NOT NULL DEFAULT 'DIRECT'
        CHECK (source_kind IN (
            'DIRECT', 'DERIVED_FROM_ENTITIES_FACTS', 'MODEL_INFERRED', 'USER_STATED'
        )),
    -- 溯源：若由 relationships 登记行派生，回指其 id（不复制其数据）。
    source_relation_id uuid REFERENCES relationships(id),
    source_ref text,
    confidence numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN (
            'CONFIRMED_BY_USER', 'CONFIRMED_BY_ADMIN', 'OBSERVED', 'PROPOSED',
            'UNCONFIRMED', 'INFERRED', 'DISPUTED', 'SUPERSEDED', 'REJECTED'
        )),
    valid_from timestamptz,
    valid_to timestamptz,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from),
    CHECK (id IS DISTINCT FROM object_entity_id)
);
CREATE INDEX IF NOT EXISTS idx_entity_relations_subject
    ON entity_relations(subject_entity_id, status);
CREATE INDEX IF NOT EXISTS idx_entity_relations_object
    ON entity_relations(object_entity_id, status)
    WHERE object_entity_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_entity_relations_type_status
    ON entity_relations(relation_type, status);
CREATE INDEX IF NOT EXISTS idx_entity_relations_appellation
    ON entity_relations USING gin (appellation gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_entity_relations_source
    ON entity_relations(source_relation_id)
    WHERE source_relation_id IS NOT NULL;

COMMENT ON TABLE entity_relations IS
    'Context Retrieval Engine: person-centric relations (identity/appellation). Complements 001 relationships; source_kind records DIRECT vs DERIVED_FROM_ENTITIES_FACTS provenance.';

-- ---------------------------------------------------------------------------
-- 5. memory_embeddings —— 语义向量 + 关联记录 ID（多态）。
--    target_kind 携带来源类别：RAW_MESSAGE（原文向量）与 MODEL_SUMMARY（摘要向量）
--    分开存储，语义检索命中后可按来源分节，支撑来源保留。
--    维度对齐 026 的本地 512 维模型；模型无关性由写入方保证（引擎接受任意
--    Embedder，存储层约束与当前本地模型一致；换模型走新 model_id + 新迁移）。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS memory_embeddings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    target_table text NOT NULL
        CHECK (target_table IN (
            'messages', 'conversation_summaries', 'memory_events',
            'entity_relations', 'retrieval_documents'
        )),
    target_id uuid NOT NULL,
    -- 来源类别（与 context_retrieval.SOURCE_* 常量一致）。
    target_kind text NOT NULL
        CHECK (target_kind IN (
            'RAW_MESSAGE', 'MODEL_SUMMARY', 'MEMORY_EVENT',
            'ENTITY_RELATION', 'RETRIEVAL_DOCUMENT'
        )),
    model_id text NOT NULL CHECK (char_length(btrim(model_id)) > 0),
    dimensions integer NOT NULL CHECK (dimensions = 512),
    embedding vector(512) NOT NULL,
    -- 被向量化的原文摘要哈希：向量与文本版本对应，文本变更后可识别过期向量。
    text_hash text NOT NULL,
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (target_table, target_id, model_id)
);
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_hnsw
    ON memory_embeddings USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_target
    ON memory_embeddings(target_table, target_id);
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_kind_time
    ON memory_embeddings(target_kind, created_at DESC);

COMMENT ON TABLE memory_embeddings IS
    'Context Retrieval Engine: semantic vectors keyed by polymorphic record id. target_kind keeps RAW_MESSAGE vs MODEL_SUMMARY provenance distinct.';