-- 054_active_memory_system.sql
-- Amo 主动记忆系统：数据模型落地（规格 §5 数据模型、§2.1 事件管线、§2.5 证据包/检索审计、§3 observability）。
--
-- 纯增量、幂等：所有语句均使用 CREATE TABLE / ADD COLUMN / CREATE INDEX 的 IF NOT EXISTS，
-- 不触碰 001–053 已建对象，不修改任何现有列类型，不删除数据。
--
-- 与现有 schema 的冲突核查（已对照 information_schema 实际列逐一核对）：
--   * memory_items / facts / retrieval_documents 上均不存在本文件新增的任何列名。
--   * memory_events、retrieval_traces 此前不存在，此处新建。
--   * 有意的“语义重叠但非冲突”项（保留现状，另加规格字段，供后续收敛）：
--       - facts.confidence 已存在为 numeric(4,3) CHECK (0..1)。下方 ADD COLUMN IF NOT EXISTS
--         confidence real 为**有记录的 no-op**（列已存在即跳过），现有 numeric 列原样保留。
--       - memory_items.supersedes_id（011）已提供带外键的 supersedes 链接；规格 §5 的字段名是
--         supersedes，本文件按规格补一个普通 uuid 列（不加外键），与 supersedes_id 并存。
--       - memory_items.revision（011）、facts.recorded_at / valid_from / valid_to 已存在；
--         新增 version、recorded_time、valid_time 以显式落实“valid time vs recorded time”区分。

-- ---------------------------------------------------------------------------
-- 1. memory_events —— §2.1 对话/任务事件可靠队列。
--    至少一次投递 + 幂等消费（§6）。列结构与事件管线（Agent 3 / memory_events.py）对齐：
--      * ingest  : INSERT ... ON CONFLICT (dedup_key) DO NOTHING RETURNING id, task_state
--      * claim   : SELECT ... FOR UPDATE SKIP LOCKED + UPDATE attempts=attempts+1
--      * recover : task_state='running' AND (lease_until IS NULL OR lease_until < now())
--    dedup_key 采用普通 UNIQUE（非部分索引）：实测 PostgreSQL 对裸 `ON CONFLICT (dedup_key)`
--    只从普通唯一索引/约束推断仲裁索引，部分唯一索引需显式 WHERE 才能命中；dedup_key 为
--    NOT NULL，普通 UNIQUE 与“唯一部分索引 WHERE dedup_key IS NOT NULL”语义等价。
--    owner_entity_id 为裸 uuid（不加到 entities 的外键），与事件管线解耦。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS memory_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type text NOT NULL
        CHECK (event_type IN (
            'ConversationTurn', 'TaskCompleted', 'DecisionMade', 'UserCorrection',
            'FileChanged', 'AgentHandoff', 'IncidentResolved'
        )),
    source text NOT NULL DEFAULT '',
    dedup_key text NOT NULL,
    owner_entity_id uuid,
    entity_ids uuid[] NOT NULL DEFAULT '{}',
    payload jsonb NOT NULL DEFAULT '{}',
    task_state text NOT NULL DEFAULT 'queued'
        CHECK (task_state IN ('queued', 'running', 'retry', 'succeeded', 'failed', 'dead_letter')),
    attempts integer NOT NULL DEFAULT 0,
    max_attempts integer NOT NULL DEFAULT 5,
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_owner text,
    lease_until timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
-- 幂等去重仲裁索引：供 ingest 的裸 ON CONFLICT (dedup_key) DO NOTHING 推断。
CREATE UNIQUE INDEX IF NOT EXISTS uq_memory_events_dedup_key
    ON memory_events(dedup_key);
-- 规格 §2.1 要求的时间序索引。
CREATE INDEX IF NOT EXISTS idx_memory_events_state_time
    ON memory_events(task_state, created_at);
CREATE INDEX IF NOT EXISTS idx_memory_events_type_time
    ON memory_events(event_type, created_at);
-- 事件管线 claim 队列索引（Agent 3）。
CREATE INDEX IF NOT EXISTS idx_memory_events_queue
    ON memory_events(task_state, available_at);

-- ---------------------------------------------------------------------------
-- 2. memory_items —— §5 记忆文档字段增补。
-- ---------------------------------------------------------------------------
ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS content_hash text,
    ADD COLUMN IF NOT EXISTS normalized_hash text,
    ADD COLUMN IF NOT EXISTS version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    ADD COLUMN IF NOT EXISTS trust_level text,
    ADD COLUMN IF NOT EXISTS sensitivity text NOT NULL DEFAULT 'NORMAL'
        CHECK (sensitivity IN ('NORMAL', 'SENSITIVE', 'CONFIDENTIAL', 'RESTRICTED')),
    ADD COLUMN IF NOT EXISTS acl jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS valid_from timestamptz,
    ADD COLUMN IF NOT EXISTS valid_until timestamptz,
    ADD COLUMN IF NOT EXISTS supersedes uuid,
    ADD COLUMN IF NOT EXISTS conflict_group text,
    ADD COLUMN IF NOT EXISTS token_count integer,
    ADD COLUMN IF NOT EXISTS byte_count bigint,
    ADD COLUMN IF NOT EXISTS embedding_status text NOT NULL DEFAULT 'PENDING'
        CHECK (embedding_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')),
    ADD COLUMN IF NOT EXISTS indexed_at timestamptz,
    ADD COLUMN IF NOT EXISTS source_uri text,
    ADD COLUMN IF NOT EXISTS source_timestamp timestamptz,
    ADD COLUMN IF NOT EXISTS epistemic_status text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (epistemic_status IN ('USER_STATED', 'SOURCE_VERIFIED', 'DERIVED', 'INFERRED', 'UNKNOWN'));

-- ---------------------------------------------------------------------------
-- 3. facts —— §5 原子事实字段增补；显式区分 valid time 与 recorded time。
-- ---------------------------------------------------------------------------
ALTER TABLE facts
    ADD COLUMN IF NOT EXISTS valid_time tstzrange,
    ADD COLUMN IF NOT EXISTS recorded_time timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN IF NOT EXISTS source_span text,
    -- facts.confidence 已存在为 numeric(4,3) CHECK (0..1)；此句为幂等 no-op，保留规格字段清单完整。
    ADD COLUMN IF NOT EXISTS confidence real,
    ADD COLUMN IF NOT EXISTS epistemic_status text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (epistemic_status IN ('USER_STATED', 'SOURCE_VERIFIED', 'DERIVED', 'INFERRED', 'UNKNOWN'));

-- ---------------------------------------------------------------------------
-- 4. retrieval_traces —— §2.5 证据包 / 检索审计 + §3 observability。
--    记录每次 pre-answer 召回的查询、模式、召回 id、证据包、是否 abstain 与延迟。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS retrieval_traces (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id text NOT NULL DEFAULT '',
    query text NOT NULL DEFAULT '',
    mode text NOT NULL DEFAULT 'pre_answer',
    recalled_ids uuid[] NOT NULL DEFAULT '{}',
    evidence_pack jsonb NOT NULL DEFAULT '{}',
    abstained boolean NOT NULL DEFAULT false,
    latency_ms integer,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_retrieval_traces_created_at
    ON retrieval_traces(created_at);

-- ---------------------------------------------------------------------------
-- 5. retrieval_documents —— 溯源 / 索引字段与 memory_items 对齐。
-- ---------------------------------------------------------------------------
ALTER TABLE retrieval_documents
    ADD COLUMN IF NOT EXISTS content_hash text,
    ADD COLUMN IF NOT EXISTS normalized_hash text,
    ADD COLUMN IF NOT EXISTS trust_level text,
    ADD COLUMN IF NOT EXISTS sensitivity text NOT NULL DEFAULT 'NORMAL'
        CHECK (sensitivity IN ('NORMAL', 'SENSITIVE', 'CONFIDENTIAL', 'RESTRICTED')),
    ADD COLUMN IF NOT EXISTS embedding_status text NOT NULL DEFAULT 'PENDING'
        CHECK (embedding_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')),
    ADD COLUMN IF NOT EXISTS indexed_at timestamptz,
    ADD COLUMN IF NOT EXISTS source_uri text;