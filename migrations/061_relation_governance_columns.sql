-- 061：关系模块补列——relation_transitions / relation_record_revisions 的治理列。
--
-- 060 给这两张表挂了容量记账（account_knowledge_storage）与 foundation 保护
-- （reject_foundation_mutation）触发器，但建表时漏了 partition / visibility 列：
-- account_knowledge_storage() 读 NEW.partition、reject_foundation_mutation()
-- 读 NEW.partition / OLD.mutability，缺列会让写入直接报
-- record "new" has no field "partition"。本迁移幂等补齐，与 060 其余表同构。

ALTER TABLE relation_transitions
    ADD COLUMN IF NOT EXISTS partition text NOT NULL DEFAULT 'GROWTH'
    CHECK (partition IN ('FOUNDATION','GROWTH'));
ALTER TABLE relation_transitions
    ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'PRIVATE'
    CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC'));

ALTER TABLE relation_record_revisions
    ADD COLUMN IF NOT EXISTS partition text NOT NULL DEFAULT 'GROWTH'
    CHECK (partition IN ('FOUNDATION','GROWTH'));
ALTER TABLE relation_record_revisions
    ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'PRIVATE'
    CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC'));