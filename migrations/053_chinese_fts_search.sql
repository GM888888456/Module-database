-- Chinese-aware full-text search for retrieval_documents.
--
-- The default `simple` tsvector tokenizer keeps a contiguous CJK run as a single
-- token, so a multi-word Chinese query (plainto_tsquery ANDs the tokens) misses
-- documents whose text is not punctuation-delimited. This migration adds a
-- Jieba-segmented mirror column and a second tsvector + GIN index over it. The
-- retrieve endpoint matches the raw query against `search_vector` OR the
-- Jieba-segmented query against `search_vector_zh`, so natural Chinese recall
-- works while existing single-token/English behaviour is preserved.
--
-- `zh_tokens` is populated by the Jieba backfill
-- (`python -m amo_data.backfill_zh_tokens`) and by the loaders on insert. It is
-- nullable: rows without it simply fall back to `search_vector` matching.

ALTER TABLE retrieval_documents ADD COLUMN IF NOT EXISTS zh_tokens text;

ALTER TABLE retrieval_documents DROP COLUMN IF EXISTS search_vector_zh;
ALTER TABLE retrieval_documents ADD COLUMN search_vector_zh tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', coalesce(zh_tokens, ''))) STORED;

CREATE INDEX IF NOT EXISTS idx_retrieval_fts_zh
    ON retrieval_documents USING gin(search_vector_zh);
