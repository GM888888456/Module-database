# Local knowledge engine

## Non-negotiable execution rule

Normal retrieval is local-only. A search request must not call a hosted search engine, remote embedding endpoint, browser fetcher or LLM. The document bytes, extracted text, chunks, lexical indexes and synonym lexicon are stored in the self-hosted Amo data database.

Chinese segmentation uses the bundled Jieba dictionary locally; it does not download dictionaries or call a remote service at query time.

The local corpus is an index and evidence store, not a replacement for the learner's autobiographical memory. Personal life-history records remain in their dedicated tables and permissions.

## Data flow

1. An authorized operator uploads a file as the raw HTTP request body to `POST /v1/knowledge/local-documents`.
2. The API enforces a 25 MiB compressed/input limit, computes SHA-256, parses the file in a worker thread and deterministically chunks the extracted text.
3. The original bytes, parser metadata, source record and chunks are committed in one database transaction.
4. Duplicate imports with the same domain, checksum and visibility return the existing record.
5. PostgreSQL GIN full-text and trigram indexes serve `GET /v1/knowledge/local-search`.
6. Optional aliases are expanded from `knowledge_local_terms`, never from a model call.
7. `GET /v1/knowledge/local-documents/{id}/chunks` returns source excerpts with page, section and character offsets for verification.

## Supported formats and limits

- Text: TXT, Markdown, CSV, JSON, XML.
- Documents: PDF (text layer), DOCX, EPUB.
- Web archive: HTML/HTM.
- Maximum uploaded file size: 25 MiB; DOCX/EPUB expanded archive size is capped at 100 MiB and archive entries at 5,000; PDF pages are capped at 10,000.
- Chunk target: 1,800 characters with 180 characters of overlap.
- PDF page numbers and EPUB section filenames are retained where available.
- Scanned/image-only PDFs are not OCR'd yet. They fail explicitly rather than silently storing an empty index. A later local OCR worker can be added without changing the retrieval API.
- Parser name/version and source SHA-256 are retained so re-indexing is reproducible.

## API examples

Upload raw bytes; do not JSON/base64-wrap the document:

```bash
curl -X POST 'http://127.0.0.1:8000/v1/knowledge/local-documents?domain=education.history&title=World%20History&file_name=world-history.pdf&visibility=PRIVATE' \
  -H 'Authorization: Bearer …' \
  -H 'Content-Type: application/pdf' \
  --data-binary @world-history.pdf
```

Search locally:

```bash
curl 'http://127.0.0.1:8000/v1/knowledge/local-search?q=工业革命&domain=education.history&limit=8' \
  -H 'Authorization: Bearer …'
```

Download the exact original source bytes:

```bash
curl -L 'http://127.0.0.1:8000/v1/knowledge/local-documents/<document-uuid>/download' \
  -H 'Authorization: Bearer …' -o original-source.pdf
```

Read the original indexed chunks:

```bash
curl 'http://127.0.0.1:8000/v1/knowledge/local-documents/<document-uuid>/chunks?offset=0&limit=50' \
  -H 'Authorization: Bearer …'
```

Add a sourced alias (for example, a synonym or historical name):

```json
{
  "domain": "world.geography",
  "canonical_term": "长江",
  "alias_term": "扬子江",
  "language_code": "zh",
  "weight": 0.95,
  "visibility": "PRIVATE",
  "source_ref": "local://verified-glossary/yangtze"
}
```

Send that JSON to `POST /v1/knowledge/local-terms` with the knowledge-write scope. The source reference is provenance metadata; it is not automatically proof that the alias is correct.

## Search behavior and Chinese-language note

The engine uses local Jieba search-mode segmentation, PostgreSQL full-text search (`simple` configuration), trigram similarity and substring matching. Chunk text is segmented at import time and the query is segmented at retrieval time. A local alias table expands matching canonical/alias terms before the chunk query. No hosted NLP service or LLM is called.

This improves Chinese recall over raw PostgreSQL tokenization, but lexical search is still not neural semantic search: paraphrases with no shared tokens or curated aliases may be missed. A future optional local embedding model may improve recall, but must run on the user's own server, be downloaded once, and never send query text outside the server.

## Security and provenance

- Import and read routes enforce domain scopes and visibility envelopes.
- Every chunk inherits the document's visibility; private content must not leak through public/group retrieval.
- Original files and chunks are append-only and participate in knowledge storage accounting.
- Duplicate content is scoped by domain, checksum and visibility.
- A local import is marked `UNCONFIRMED` by default. Parsing a file does not verify its claims.
- Search results include source reliability and verification metadata. The LLM must not silently turn unconfirmed material into fact.
- The query result returns `llm_calls: 0` and `remote_fetches: 0` as explicit execution-contract indicators.

## Local semantic retrieval

Semantic retrieval is an optional local-only layer over the lexical index. It uses `BAAI/bge-small-zh-v1.5` (512 dimensions) through the `semantic` extra and PostgreSQL `pgvector`. The model must be provisioned as a local directory on the same server and configured with `AMO_DATA_LOCAL_EMBEDDING_MODEL_PATH`; the runtime loads it with `local_files_only=True` and CPU execution. If the path or package is missing, semantic endpoints fail closed with HTTP 503; they do not download a model or fall back to a hosted API.

Apply migration `026_local_semantic_embeddings.sql` on a PostgreSQL instance with the pgvector extension package installed. Existing immutable chunks are indexed in batches with `POST /v1/knowledge/local-semantic-index?domain=...&batch_size=32`. Repeat the request until `indexed` is zero. Search with `GET /v1/knowledge/local-semantic-search?q=...&domain=...`. Vectors live in a separate append-only table so source chunks are never mutated. Both endpoints report zero LLM calls and zero remote fetches.

The lexical endpoint remains available as a fast complementary path. The semantic model adds vector storage and CPU inference; it is not a generative model and does not compose answers.

## What still needs to be built

- Local OCR worker for scanned PDFs and images.
- Local language-aware Chinese segmentation and ranking evaluation.
- Provision the BAAI/bge-small-zh-v1.5 model directory on each host and validate offline model loading (code, migration 026 and the semantic endpoints are implemented).
- Batch import/indexing UI and source management panel in Terminal.
- Corpus integrity checks and backup/restore drills.
- (Done) End-to-end PostgreSQL 16 migration and API tests passed on the validated 001–051 chain; remaining work is host-level model provisioning and Terminal UI.
