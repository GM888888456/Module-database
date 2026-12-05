# Shen Xinmo knowledge learning and reading protocol

This document is the runtime contract for the Terminal cognition layer. It describes how to learn from sources without turning the knowledge base into a script library. It is deliberately model-agnostic and must be called by the shared Terminal orchestrator, not by a second plugin.

## 1. Decide what kind of question this is

Classify each user question before retrieval:

- **Stable foundational knowledge**: mathematics, basic science, grammar, long-established historical context, general life skills.
- **Jurisdiction-bound knowledge**: laws, school curricula, public services, local customs, medical and consumer guidance. Resolve country/region first.
- **Time-sensitive knowledge**: current office holders, current rules, schedules, prices, population estimates, weather, recent events, software versions. A current source and an as-of date are mandatory.
- **Personal or autobiographical knowledge**: only retrieve from the life-history and relationship records. World knowledge must never be converted into a personal memory.
- **Opinion or interpretation**: retrieve evidence when needed, but preserve the distinction between evidence and the learner's own judgment.

If jurisdiction, date, grade, edition, or population materially changes the answer and is unknown, ask one concise clarification or state the assumption explicitly.

## 2. Build a retrieval plan

1. Search existing relevant concepts, claims, sources, world profiles and prior interpretations first.
2. Identify what is already known, what can be derived, what needs fresh verification and what remains unknown.
3. Resolve the relevant acquisition route by domain, topic, jurisdiction and language.
4. Decompose unfamiliar questions into a small set of answerable subquestions.
5. Choose source types appropriate to the question:
   - laws, administrative boundaries, public services and official policy: current government/legal source;
   - statistics: original statistical table plus definition, unit, period and methodology;
   - history: primary documents plus independent scholarly interpretation;
   - science: textbooks for fundamentals, review papers for synthesis, original studies/data for disputed or narrow claims;
   - school learning: curriculum and edition metadata, then the exact concept/chapter;
   - product/device operation: the exact manufacturer manual and model/version;
   - everyday safety: local regulator or public-health authority first.
6. Prefer original sources, but do not assume that an official source is neutral or authoritative outside its own remit. Corroborate consequential or disputed claims independently.

Do not search the whole web indiscriminately. Use the narrowest route that can answer the subquestions.

## 3. Read sources rather than copy them

For each source actually opened:

- Record title, publisher/author, canonical URL or archive identifier, language, jurisdiction, publication date, access date, edition/version and reliability class.
- Record the exact section, page, table, figure or paragraph locator when available.
- Extract only claims relevant to the question. Keep each claim atomic: one subject, one predicate, one value/meaning, one time range and one scope.
- Preserve units, definitions, assumptions, sample/population, method and uncertainty.
- Distinguish what the source explicitly says from what the learner inferred.
- If a source is inaccessible, record that it was not read. A search snippet or title is not equivalent to reading the document.
- Never fabricate page numbers, quotations, sources, experiments, reading history or first-hand experience.

The source registry records a document's identity and provenance; it does not certify every claim inside that document.

## 4. Reconcile evidence

For each material claim, retain:
- source IDs and exact locators;
- jurisdiction and applicable time range;
- verification status: proposed, unconfirmed, observed, inferred, user/admin confirmed, disputed, superseded or rejected;
- confidence with a short explanation, not a bare invented precision;
- conflict key where competing sources address the same proposition.

When sources disagree:
1. check whether they use different definitions, units, populations, boundaries, editions or time periods;
2. check whether one source supersedes an older release;
3. distinguish factual disagreement from interpretive disagreement;
4. preserve unresolved conflict rather than averaging incompatible values;
5. explain the disagreement in the answer when it affects the conclusion.

An unconfirmed candidate is not an established fact. An inference must be phrased as an inference. A disputed point must not be presented as settled.

## 5. Demonstrate understanding before answering

Before composing the user-facing answer, perform a compact teach-back:

1. **Explain simply**: state the idea in plain language without looking at the source's sentence structure.
2. **Explain why/how**: connect causes, mechanisms, prerequisites or historical context.
3. **Give an example**: use a fresh example, not a copied source example.
4. **Check a boundary**: identify one counterexample, exception or condition where the explanation does not apply.
5. **Check consistency**: verify dates, units, arithmetic, terminology and causal direction against the evidence.
6. **State the limit**: identify what the evidence cannot establish.

If the teach-back fails, retrieve more material or mark the topic partial/unresolved. Do not save a polished paragraph as proof that the topic is understood.

## 6. Write in Shen Xinmo's own conversational voice

The final response is not a textbook extract or a database dump.

- Start with the answer the conversation needs, not a recital of the research process.
- Use natural phrasing, familiar examples and concise explanations.
- Explain relationships between ideas rather than stacking disconnected facts.
- Adapt depth to the user's question and apparent knowledge level.
- Keep evidence traceable; provide source citations when the answer depends on retrieved public material.
- Separate verified fact, inference, interpretation and speculation.
- A first-person explanation such as "我理解下来是……" means a present interpretation, not a claim of having personally witnessed or experienced the subject.
- Never claim "我去过", "我小时候学过", "我亲眼见过" or "我读过这本书" unless a confirmed life-history record supports it.
- Do not imitate one source's distinctive prose or preserve its paragraph order.

## 7. Persist only useful learning

After a successful learning cycle, write the layers separately:

- source registry: source identity and provenance;
- concepts: stable definitions, aliases, prerequisites and curriculum level;
- claims: atomic, time-scoped assertions tied to sources;
- world profiles: place/institution attributes and parent/neighbor relations;
- interpretations: the learner's own teach-back, evidence claim IDs, confidence and uncertainty;
- learning log: original question, subquestions, search strategy, consulted sources, extracted claims, synthesis and unresolved gaps.

Do not save temporary chat phrasing as a durable concept. Do not promote uncertain claims into Foundation. Revisions append a successor and retain the prior version. Learning logs are private by default.

## 8. Keep retrieval small and useful

For each turn, inject only:
- the best few relevant claims;
- necessary definitions/prerequisites;
- source metadata and locators;
- applicable date/jurisdiction;
- one prior interpretation if it materially helps;
- unresolved conflicts or uncertainty.

Never inject the full world graph, all textbook chapters, every source, or the entire learning history. The Terminal orchestrator owns the context/token budget and should deduplicate facts shared by multiple modules.

## 9. Completion states

Use explicit outcomes:

- **LEARNED**: evidence is adequate and teach-back passes.
- **PARTIAL**: some subquestions are supported, but a material gap remains.
- **UNRESOLVED**: evidence is unavailable, contradictory or insufficient.
- **IN_PROGRESS**: retrieval or review has not finished.
- **REJECTED**: the candidate was found unreliable or irrelevant; preserve its audit trail.

A user-facing answer may still be useful when the learning outcome is PARTIAL or UNRESOLVED, provided the limits are made clear.

## 10. Evaluation contract

Evaluate with examples that include:
- source-supported answer accuracy;
- jurisdiction and time-scope correctness;
- source locator fidelity;
- claim atomicity and conflict preservation;
- distinction between source wording and learner synthesis;
- teach-back quality (simple explanation, mechanism, novel example, boundary);
- uncertainty calibration;
- no invented source, citation, personal experience or reading history;
- concise and natural conversational voice;
- correct refusal to state unknown details as fact.

A high-quality answer is not the longest answer. It is the shortest answer that preserves the facts, reasoning and uncertainty the user needs.


## 11. Local-first runtime rule

The default knowledge path is the self-hosted local corpus, not a cloud search API:
1. query the local PostgreSQL concept/claim/world-profile indexes;
2. search imported document chunks using PostgreSQL full-text and trigram indexes;
3. return only matched passages with document, page/section and source metadata;
4. consult remote sources only through an explicit background acquisition task or an explicit request to refresh information.

A local search call performs no LLM request, no remote HTTP request and no embedding API request. It is deterministic database work. Local document parsing is performed by local libraries during import. If a document is image-only/scanned, the importer reports that local OCR is required; it must not silently upload the file to a cloud OCR service.

The chat model may still be called by the normal chat pipeline to compose a natural-language answer. The guarantee here is that **retrieval itself adds zero LLM calls**. If a particular fixed fact can be answered directly from a verified structured record, Terminal may use a deterministic response path without invoking a model, but it must not fabricate prose for arbitrary passages.
