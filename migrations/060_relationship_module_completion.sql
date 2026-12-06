-- 060：关系模块补全（关系图谱权重 / 人物档案 / 关系权限·分组 / 群记忆 / 关系变迁）。
--
-- 对照 astrbot_plugin_private_companion 的 pages/关系与记忆 + pages/关系与权限
-- 两页的后端结构，把关系模块从「简易版」（relationships 平表 + 画像 relation 字段）
-- 补成完整版：
--
--   relation_records            关系理解记录（repo RelationshipMemory）：
--                               kind=CONTEXT|EMOTION_EPISODE，状态机
--                               PROPOSED→REVIEWED→ADOPTED→RETRACTED，
--                               revise 回到 PROPOSED 并升 revision。
--   relation_record_revisions   修订对照组（只追加；对应 repo revise + 记忆修订组）。
--   relation_transitions        关系变迁 / 审阅回执（只追加；对应 repo operation
--                               receipts 与 reviewed_by/adopted_by/retracted_by）。
--                               同时承接 relationships 状态/权重变迁，供「关系变迁」视图。
--   relationships.weight 等     关系边权重 / 互动计数 / 最近互动时间（repo
--                               group_network 的边权重 + 衰减模型的数据面）。
--   relation_interactions       互动历史（只追加；repo fold_event 的输入源，
--                               source_event_id 幂等锚点）。
--   relation_grants             关系权限（repo private_access 的 grant：一人一条
--                               活跃授权为唯一事实源；is_default=新用户默认权限）。
--   group_memory_items          群公共记忆（repo 群记忆页：成员陈述 + 安全审阅 +
--                               撤回；state=PENDING|REVIEWED|DISMISSED|RETRACTED）。
--
-- 治理列与 052/059 同构（partition / visibility / verification / mutability /
-- reality_mode / source_type / source_ref）；容量记账与 foundation 保护触发器
-- 沿用 040/050 的通用函数；grant_runtime 的 ALL TABLES 授权自动覆盖。

-- ── 1. 关系理解记录 ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS relation_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    from_entity_id uuid NOT NULL REFERENCES entities(id),
    to_entity_id uuid NOT NULL REFERENCES entities(id),
    kind text NOT NULL DEFAULT 'CONTEXT'
        CHECK (kind IN ('CONTEXT','EMOTION_EPISODE')),
    emotion_subject text
        CHECK (emotion_subject IS NULL OR emotion_subject IN ('ROLE','HUMAN')),
    interpretation text NOT NULL
        CHECK (char_length(interpretation) BETWEEN 1 AND 16384),
    state text NOT NULL DEFAULT 'PROPOSED'
        CHECK (state IN ('PROPOSED','REVIEWED','ADOPTED','RETRACTED')),
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    sources jsonb NOT NULL DEFAULT '[]',
    domain text NOT NULL DEFAULT 'relationship',
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    observed_at timestamptz NOT NULL DEFAULT now(),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'TOOL_OBSERVED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_by uuid REFERENCES principals(id),
    CHECK (from_entity_id <> to_entity_id),
    CHECK (kind <> 'EMOTION_EPISODE' OR emotion_subject IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_relation_records_pair
    ON relation_records(from_entity_id, to_entity_id);
CREATE INDEX IF NOT EXISTS idx_relation_records_to_state
    ON relation_records(to_entity_id, state);
CREATE INDEX IF NOT EXISTS idx_relation_records_state
    ON relation_records(state, recorded_at DESC);

-- ── 2. 修订对照组（只追加） ──────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS relation_record_revisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    record_id uuid NOT NULL REFERENCES relation_records(id),
    revision integer NOT NULL CHECK (revision >= 1),
    kind text NOT NULL DEFAULT 'CONTEXT'
        CHECK (kind IN ('CONTEXT','EMOTION_EPISODE')),
    interpretation text NOT NULL,
    observed_at timestamptz,
    reason text,
    source_ref text,
    mutability text NOT NULL DEFAULT 'IMMUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'TOOL_OBSERVED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    revised_by uuid REFERENCES principals(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (record_id, revision)
);
CREATE INDEX IF NOT EXISTS idx_relation_record_revisions_record
    ON relation_record_revisions(record_id, revision DESC);

-- ── 3. 关系变迁 / 审阅回执（只追加） ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS relation_transitions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    target_type text NOT NULL CHECK (target_type IN (
        'RECORD','RELATIONSHIP','GRANT','GROUP_MEMORY')),
    target_id uuid NOT NULL,
    from_state text,
    to_state text,
    action text NOT NULL CHECK (action IN (
        'propose','review','adopt','revise','retract',
        'status_change','weight_change','grant','revoke',
        'flag_safety','clear_safety','dismiss','create','interaction')),
    actor text NOT NULL DEFAULT '',
    reason text,
    source_ref text,
    mutability text NOT NULL DEFAULT 'IMMUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'TOOL_OBSERVED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    metadata jsonb NOT NULL DEFAULT '{}',
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_relation_transitions_target
    ON relation_transitions(target_type, target_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_relation_transitions_recent
    ON relation_transitions(occurred_at DESC);

-- ── 4. 关系边权重（关系图谱：人物 / 关系 / 权重） ────────────────────────────
ALTER TABLE relationships
    ADD COLUMN IF NOT EXISTS weight numeric(6,3) NOT NULL DEFAULT 1.0;
ALTER TABLE relationships
    ADD COLUMN IF NOT EXISTS interaction_count integer NOT NULL DEFAULT 0;
ALTER TABLE relationships
    ADD COLUMN IF NOT EXISTS last_interacted_at timestamptz;

-- ── 5. 互动历史（只追加；群互动带 group_key） ────────────────────────────────
CREATE TABLE IF NOT EXISTS relation_interactions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    from_entity_id uuid NOT NULL REFERENCES entities(id),
    to_entity_id uuid NOT NULL REFERENCES entities(id),
    relationship_id uuid REFERENCES relationships(id),
    channel text NOT NULL DEFAULT 'PRIVATE'
        CHECK (channel IN ('PRIVATE','GROUP','SYSTEM')),
    group_key text,
    excerpt text CHECK (excerpt IS NULL OR char_length(excerpt) <= 2000),
    weight_delta numeric(6,3) NOT NULL DEFAULT 0.1,
    source_event_id text,
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'OBSERVED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'TOOL_OBSERVED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (from_entity_id <> to_entity_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_relation_interactions_source
    ON relation_interactions(source_event_id)
    WHERE source_event_id IS NOT NULL AND source_event_id <> '';
CREATE INDEX IF NOT EXISTS idx_relation_interactions_pair
    ON relation_interactions(from_entity_id, to_entity_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_relation_interactions_group
    ON relation_interactions(group_key, recorded_at DESC);

-- ── 6. 关系权限（grant：一人一条活跃授权 = 唯一事实源） ─────────────────────
CREATE TABLE IF NOT EXISTS relation_grants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grantee_entity_id uuid NOT NULL REFERENCES entities(id),
    grant_level text NOT NULL DEFAULT 'CUSTOM'
        CHECK (grant_level IN (
            'DEFAULT','INNER','FAMILY','FRIEND','ACQUAINTANCE','STRANGER','CUSTOM')),
    scopes text[] NOT NULL DEFAULT '{}',
    is_default boolean NOT NULL DEFAULT false,
    reason text,
    source_ref text,
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    revoked_at timestamptz,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id)
);
-- 唯一事实源：同一人只允许一条未撤回授权（repo private_access 的 grant 语义）。
CREATE UNIQUE INDEX IF NOT EXISTS uq_relation_grants_active
    ON relation_grants(grantee_entity_id)
    WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_relation_grants_default
    ON relation_grants(is_default) WHERE is_default;

-- ── 7. 群公共记忆（陈述 + 安全审阅 + 撤回回执） ──────────────────────────────
CREATE TABLE IF NOT EXISTS group_memory_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    group_key text NOT NULL CHECK (char_length(group_key) BETWEEN 1 AND 200),
    author_entity_id uuid REFERENCES entities(id),
    statement text NOT NULL
        CHECK (char_length(statement) BETWEEN 1 AND 16384),
    state text NOT NULL DEFAULT 'PENDING'
        CHECK (state IN ('PENDING','REVIEWED','DISMISSED','RETRACTED')),
    safety_flag boolean NOT NULL DEFAULT false,
    safety_note text,
    sources jsonb NOT NULL DEFAULT '[]',
    importance smallint NOT NULL DEFAULT 50 CHECK (importance BETWEEN 0 AND 100),
    observed_at timestamptz NOT NULL DEFAULT now(),
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'GROUP'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'TOOL_OBSERVED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    created_by uuid REFERENCES principals(id)
);
CREATE INDEX IF NOT EXISTS idx_group_memory_group_state
    ON group_memory_items(group_key, state, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_group_memory_safety
    ON group_memory_items(safety_flag, recorded_at DESC)
    WHERE safety_flag;

-- ── 容量记账 + foundation 保护（与 052/059 同一套通用触发器函数） ────────────
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'relation_records','relation_record_revisions','relation_transitions',
        'relation_interactions','relation_grants','group_memory_items'
    ] LOOP
        EXECUTE format(
            'CREATE TRIGGER account_knowledge_storage_%I BEFORE INSERT OR UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage()', t, t);
        EXECUTE format(
            'CREATE TRIGGER protect_foundation_%I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation()', t, t);
    END LOOP;
END;
$$;