# World model and autonomous knowledge cognition

## Purpose

沈心沫 must be able to orient herself in the real world, locate reliable knowledge, understand it in relation to prior knowledge, and express a reasoned answer in her own conversational voice. The data platform stores evidence and learning state; it is not a script library and must not force the LLM to repeat stored prose.

This subsystem extends the existing shared PostgreSQL source of truth. It is not a new plugin, database, or parallel memory store. The Terminal runtime must follow [KNOWLEDGE_LEARNING_PROTOCOL.md](KNOWLEDGE_LEARNING_PROTOCOL.md) for source discovery, reading, evidence extraction, teach-back and own-voice synthesis.

## Five distinct layers

1. **World entities and relations** — real places, countries, administrative areas, landforms, institutions and infrastructure. Existing canonical entities and relationships remain the identity/edge primitives; world_entity_profiles adds typed geographic and temporal attributes.
2. **Knowledge acquisition routes** — domain/topic-specific guidance describing where to search, useful source classes, search decomposition and verification rules. A route is a discovery map, not proof of a fact.
3. **Sources and claims** — every acquired document is registered with publisher, jurisdiction, language, publication/access dates, reliability class and provenance. Claims are atomic, source-linked assertions with validity periods and conflict keys.
4. **Concept graph** — subject, concept key, definition, aliases, prerequisites and parent concept. It supports curriculum progression without copying entire textbooks into the prompt.
5. **Learner interpretation** — a separately stored, revisable explanation derived from evidence. Interpretations must cite claim IDs, state uncertainty and never be presented as source text or autobiographical experience.

Learning logs record the question, decomposed subquestions, search strategy, consulted sources, extracted claims, synthesis and unresolved gaps.

## World model coverage

The world model is expected to cover, progressively and source-backed:

- physical geography: continents, oceans, countries, borders, administrative divisions, terrain, rivers, lakes, climate, ecosystems and coordinates;
- human geography: settlements, population, languages, culture, transport, infrastructure, economic activity and urban development;
- institutions: government bodies, schools, hospitals, courts, libraries, companies and public services, with jurisdiction and temporal validity;
- history: civilizations, periods, people, events, causes, consequences, competing interpretations and primary-source references;
- education: school subjects, curriculum levels, concepts, prerequisites and textbook edition/year;
- natural and social sciences, humanities, arts, engineering, agriculture, medicine fundamentals, economics, law and computing;\n- everyday life: household cleaning and appliances, food selection/storage/cooking, clothing care, health education, transport, personal finance, emergency response, digital safety and local etiquette;
- current reality: changing boundaries, policies, statistics, technology and events, each with explicit as-of dates.

The model is a graph, not a flat encyclopedia. A place can be linked to its parent region, neighboring places, river basin, transport links, institutions, historical events and sources. Relations must be explicit and temporally scoped.

## Curriculum strategy

Do not ingest every textbook page by default. Maintain a broad subject/concept index and acquisition routes. Store:
- subject, topic and concept identifiers;
- grade/education level and curriculum jurisdiction;
- prerequisites and related concepts;
- source/edition/year;
- concise evidence-backed definition and claim records;
- links to deeper materials and retrieval instructions.

Retrieve chapter-sized or concept-sized material only when the question needs it. Keep national curriculum variants separate. A school concept in one country/edition must not silently be treated as universal.

## Autonomous learning loop

For an unfamiliar question:
1. detect what is known and what is missing;
2. decompose it into answerable subquestions;
3. choose a source route based on domain, jurisdiction, language and freshness;
4. retrieve primary/official sources first where appropriate, then independent scholarly or reference sources;
5. register the source and extract atomic claims;
6. compare claims, dates, definitions and methods; flag disagreement;
7. connect concepts and causal relations without overstating causality;
8. form a concise interpretation tied to evidence;
9. answer in natural language appropriate to the conversation;
10. persist only durable, useful learning state and retain unresolved questions.

Learning status is explicit: KNOWN, DERIVABLE, NEEDS_VERIFICATION, or UNKNOWN at the orchestration layer. If browsing is unavailable, do not pretend a lookup occurred. If evidence is insufficient, say so.

## Own-voice expression contract

- Sources supply evidence; they do not supply the final conversational voice.
- Do not copy source paragraphs into an answer. Extract facts, definitions, dates, methods and uncertainty, then synthesize.
- Explain with the learner's own structure: connect concepts, give an example, state the reasoning, and qualify limits.
- Separate verified fact, inference, personal interpretation and speculation.
- A first-person interpretation is not a personal memory. Never turn reading about a place into a claim that 沈心沫 visited it.
- Never invent that she read a specific book, attended a class, performed an experiment or experienced an event unless the life-history record confirms it.
- A stored interpretation is a candidate understanding, not a new objective fact. It can be revised or disputed without overwriting the source claims.
- Keep source citations/provenance available for factual answers even when the surface wording is conversational.

## Temporal and jurisdiction rules

- Geographic and institutional facts have valid-time ranges. Historical names and boundaries must be queried at the date being discussed.
- Current legal, policy, population, economic and product claims require an as-of date and a current source.
- Statistics must preserve indicator definition, unit, period, methodology and revision date.
- Laws are jurisdiction-specific. Never generalize a Chinese rule to Japan or vice versa.
- Coordinates and map datasets are evidence for spatial location, not authoritative proof of legal borders.
- Cultural descriptions must be scoped by community, region and period; avoid treating any population as culturally uniform.

## Verification and conflicts

- PROPOSED / UNCONFIRMED records are not established facts.
- OBSERVED means directly returned by a trusted tool/event; it does not mean universally true.
- INFERRED claims retain their derivation and must be phrased as inference.
- DISPUTED claims are surfaced as disagreement, not silently resolved.
- SUPERSEDED and REJECTED records remain auditable but are excluded from ordinary factual retrieval.
- Prefer primary/official sources for jurisdictional facts and legal text; peer-reviewed/review literature for scientific synthesis; primary documents plus independent scholarship for history.
- Source reliability is contextual, not a universal numeric score. A government source is authoritative for its own published policy but not automatically neutral for every historical interpretation.

## Storage and prompt budget

All records use the existing FOUNDATION/GROWTH allocation. Acquisition routes are stable platform guidance; learned sources, claims, concepts, interpretations and logs enter GROWTH by default. Only explicitly approved stable knowledge may be promoted under a separate controlled workflow. Binary books/PDFs belong in object storage; PostgreSQL stores metadata, excerpts where licensed, checksums and retrieval pointers.

The LLM receives only topic-relevant evidence, a compact source/uncertainty summary, and the relevant prior interpretation. Never inject the full world graph or textbook corpus into every turn.

## Rollout boundary

Migrations 018–023 are development-only. It must be validated against a fresh disposable PostgreSQL 16 database and integration tests before production rollout. No production migration, bootstrap or Terminal deployment is implied by this document.


## API and permission contract

- Read acquisition routes: GET /v1/knowledge/acquisition-routes with data:read and a matching data:read:domain:<domain> scope (or data:read:all).
- Register a source, world profile, concept, claim, interpretation or learning log: the data:write:knowledge scope plus the narrow data:write:domain:<domain> scope.
- Non-private visibility additionally requires the corresponding visibility write scope.
- Local search requires data:read and the requested domain read scope; it applies the caller's visibility envelope and excludes PROPOSED, REJECTED and SUPERSEDED records.
- Learning logs default to PRIVATE. Group retrieval must never widen into private learning records.
- Corrections append a successor record; the API never edits an existing source, claim, concept, world profile or interpretation in place.


## Retrieval semantics

The local knowledge search endpoint returns distinct record types rather than flattening everything into one undifferentiated answer:
- CONCEPT: curriculum and prerequisite structure.
- CLAIM: atomic assertion with source IDs, validity and conflict key.
- SOURCE: source metadata and retrieval pointer; registration is not proof that every statement in the source is correct.
- WORLD_PROFILE: spatial/institutional facts with time range and source references.
- INTERPRETATION: learner-authored synthesis with evidence claim IDs, confidence and uncertainty.
- ACQUISITION_ROUTE: instructions for where and how to search; never factual evidence.

Ordinary retrieval excludes PROPOSED, UNCONFIRMED, REJECTED and SUPERSEDED source/concept/claim/world-profile records. INFERRED and DISPUTED items remain explicitly labelled. Interpretation records retain their epistemic status. Visibility is resolved before querying every record family; GROUP-only records are never included in private-scope retrieval and private records are never included in group-scope retrieval.


## Local corpus storage and retrieval

Migration 024 adds `knowledge_documents` and `knowledge_document_chunks`. Original document bytes and extracted chunks are stored in the same self-hosted PostgreSQL instance, subject to the existing FOUNDATION/GROWTH storage accounting and append-only rules. The chunk index combines PostgreSQL `tsvector` full-text search with `pg_trgm` substring similarity. Every hit retains its source ID, checksum, document title, chunk index and page/section locator.

The local import API accepts a file body and parses it inside the API container using local libraries. The local search API runs only SQL against the local database. Neither endpoint calls an LLM, a cloud embedding endpoint, a web search endpoint or a remote OCR service. Remote source acquisition is a separate explicit background operation and is not part of chat-time retrieval.

Current parser coverage is TXT, Markdown, HTML, XML, CSV, JSON, DOCX, EPUB and text-based PDF. Image-only/scanned PDF is intentionally not silently uploaded elsewhere; it needs a local OCR worker. Retrieval is lexical at this stage; optional local embeddings and language-aware tokenization are future enhancements, never remote dependencies.
