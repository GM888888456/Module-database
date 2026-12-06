-- 058：retrieval_traces 双 schema 收敛（GPT 审计 P1 · Agent4）。
--
-- 背景：054 建的 retrieval_traces 字段为
--   id/request_id/query/mode/recalled_ids/evidence_pack/abstained/latency_ms/created_at；
-- 而 memory_retrieval.write_retrieval_trace 写入的是
--   request_id/principal_id/query_text/intent/domains/path_stats/fused_count/
--   evidence_count/abstain_reason/abstained/latency_ms。
-- 列名不一致（query_text≠query；intent/domains/path_stats/principal_id 等表里没有）
-- → UndefinedColumnError → 结构化检索审计降级写 audit_events，retrieval_traces 落空。
--
-- 修法：保留 054 全部原字段，补齐 write_retrieval_trace 需要的扩展列（写入侧同步
-- 改用 054 的 query/mode/recalled_ids/evidence_pack 字段名）。全部
-- ADD COLUMN IF NOT EXISTS，幂等可重跑；ALTER 不改表级权限，grant_runtime 已授的
-- runtime 角色 SELECT/INSERT/UPDATE 继续有效。

ALTER TABLE retrieval_traces
    ADD COLUMN IF NOT EXISTS principal_id uuid,
    ADD COLUMN IF NOT EXISTS intent text,
    ADD COLUMN IF NOT EXISTS domains jsonb NOT NULL DEFAULT '[]',
    ADD COLUMN IF NOT EXISTS path_stats jsonb NOT NULL DEFAULT '[]',
    ADD COLUMN IF NOT EXISTS fused_count integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS evidence_count integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS abstain_reason text;

-- 请求级审计查找：路由响应回传 request_id，按它回溯单次召回。
CREATE INDEX IF NOT EXISTS idx_retrieval_traces_request_id
    ON retrieval_traces(request_id);