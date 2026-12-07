-- 066_knowledge_cross_reference_graph.sql
-- 交叉知识图谱基础设施：让课本/行业黑话/生活常识/科学/人生抉择等知识，
-- 与人物/实体/事件/抉择互联、可顺着交叉引用多跳检索。
--
-- ① 交叉引用列（knowledge_documents / knowledge_document_chunks）：
--      related_entity_ids    -> entities(id)           人物/实体（PERSON/PLACE/...）
--      related_fact_ids      -> facts(id)              事实断言（含 bio_profile:school_knowledge、
--                                                     bio_profile:life_skill 等生活常识事实）
--      related_concept_ids   -> knowledge_concepts(id) 概念节点（概念图谱）
--      related_decision_ids  -> timeline_events(id)    抉择/转折事件（人生抉择时刻）
-- ② 概念图谱（knowledge_concepts）：新增 related_concept_ids 实现概念间互联
--    （如「算法复杂度」↔「离散数学」↔「她的抉择」）；同时补 entity/fact/decision
--    引用列，使概念节点可挂接人物、事实与抉择，成为图谱枢纽。
--    注意：knowledge_concepts 为 append-only（immutable_knowledge_concepts 触发器
--    拒绝 UPDATE/DELETE），概念图谱边必须在 INSERT 时给出；修订走 supersedes_id。
--
-- 有意不加 FOREIGN KEY：Postgres 数组列不支持 FK，且交叉引用允许指向后写入的
-- 行（图谱渐进生长）；解析端按 id 存在性容错（context_retrieval.cross_reference_hop）。
--
-- 全部语句幂等（ADD COLUMN IF NOT EXISTS / CREATE INDEX IF NOT EXISTS）。
-- 加列均带默认值，对既有路由与 INSERT 无破坏（现有写入均显式列名）。

-- ---------------------------------------------------------------------------
-- ① knowledge_documents：文档级交叉引用
-- ---------------------------------------------------------------------------
ALTER TABLE knowledge_documents
    ADD COLUMN IF NOT EXISTS related_entity_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_fact_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_concept_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_decision_ids uuid[] NOT NULL DEFAULT '{}';

CREATE INDEX IF NOT EXISTS idx_knowledge_documents_related_entity
    ON knowledge_documents USING gin (related_entity_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_documents_related_fact
    ON knowledge_documents USING gin (related_fact_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_documents_related_concept
    ON knowledge_documents USING gin (related_concept_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_documents_related_decision
    ON knowledge_documents USING gin (related_decision_ids);

COMMENT ON COLUMN knowledge_documents.related_entity_ids IS
'交叉引用：关联人物/实体 entities(id)；图谱跳转 知识<->实体。';
COMMENT ON COLUMN knowledge_documents.related_fact_ids IS
'交叉引用：关联事实 facts(id)（含生活常识/课本知识事实）。';
COMMENT ON COLUMN knowledge_documents.related_concept_ids IS
'交叉引用：关联概念 knowledge_concepts(id)；概念图谱入口。';
COMMENT ON COLUMN knowledge_documents.related_decision_ids IS
'交叉引用：关联抉择/转折事件 timeline_events(id)。';

-- ---------------------------------------------------------------------------
-- ① knowledge_document_chunks：块级交叉引用（检索命中粒度更细）
-- ---------------------------------------------------------------------------
ALTER TABLE knowledge_document_chunks
    ADD COLUMN IF NOT EXISTS related_entity_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_fact_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_concept_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_decision_ids uuid[] NOT NULL DEFAULT '{}';

CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_related_entity
    ON knowledge_document_chunks USING gin (related_entity_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_related_fact
    ON knowledge_document_chunks USING gin (related_fact_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_related_concept
    ON knowledge_document_chunks USING gin (related_concept_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_related_decision
    ON knowledge_document_chunks USING gin (related_decision_ids);

COMMENT ON COLUMN knowledge_document_chunks.related_entity_ids IS
'交叉引用：本块关联人物/实体 entities(id)；检索命中块后顺此多跳。';
COMMENT ON COLUMN knowledge_document_chunks.related_fact_ids IS
'交叉引用：本块关联事实 facts(id)。';
COMMENT ON COLUMN knowledge_document_chunks.related_concept_ids IS
'交叉引用：本块关联概念 knowledge_concepts(id)。';
COMMENT ON COLUMN knowledge_document_chunks.related_decision_ids IS
'交叉引用：本块关联抉择/转折事件 timeline_events(id)。';

-- ---------------------------------------------------------------------------
-- ② knowledge_concepts：概念图谱（concept 间 related_concept_ids 互联 +
--    entity/fact/decision 挂接列）
-- ---------------------------------------------------------------------------
ALTER TABLE knowledge_concepts
    ADD COLUMN IF NOT EXISTS related_concept_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_entity_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_fact_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS related_decision_ids uuid[] NOT NULL DEFAULT '{}';

CREATE INDEX IF NOT EXISTS idx_knowledge_concepts_related_concept
    ON knowledge_concepts USING gin (related_concept_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_concepts_related_entity
    ON knowledge_concepts USING gin (related_entity_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_concepts_related_fact
    ON knowledge_concepts USING gin (related_fact_ids);
CREATE INDEX IF NOT EXISTS idx_knowledge_concepts_related_decision
    ON knowledge_concepts USING gin (related_decision_ids);

COMMENT ON COLUMN knowledge_concepts.related_concept_ids IS
'概念图谱边：相邻概念 knowledge_concepts(id)（如 算法复杂度<->离散数学<->她的抉择）。本表 append-only，边须在 INSERT 时给出，修订走 supersedes_id。';
COMMENT ON COLUMN knowledge_concepts.related_entity_ids IS
'概念挂接：关联人物/实体 entities(id)。';
COMMENT ON COLUMN knowledge_concepts.related_fact_ids IS
'概念挂接：关联事实 facts(id)。';
COMMENT ON COLUMN knowledge_concepts.related_decision_ids IS
'概念挂接：关联抉择/转折事件 timeline_events(id)。';