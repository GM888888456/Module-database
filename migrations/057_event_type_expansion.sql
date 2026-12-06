-- 057：深化事件捕获——memory_events.event_type 从 054 的七类扩到十一类。
--
-- 新增四类（插件侧 event_client 路由产生，Agent3 事件管线深化）：
--   InterestExpressed   兴趣/偏好表达
--   ScheduleMentioned   未来安排/计划
--   EmotionTriggered    情绪触发（情景记录，记忆写入保守）
--   PromiseMade         承诺
--
-- 幂等：命名约束动态发现后 DROP/ADD（047 同模式）；存量行不受影响；
-- 重跑本文件为 no-op（旧定义被替换后，再跑时找到的是新约束，DROP/ADD 等价）。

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
            'InterestExpressed', 'ScheduleMentioned', 'EmotionTriggered', 'PromiseMade'
        ));
END
$$;

-- drain writer 的 content_hash 去重查找加速（memory_items，部分索引）。
CREATE INDEX IF NOT EXISTS idx_memory_items_content_hash
    ON memory_items(content_hash)
    WHERE content_hash IS NOT NULL;