# AKC unified knowledge center architecture

## Confirmed requirements

The user requires one knowledge center for personality, life history, relationships, company, hospital, bank and reusable general knowledge. The shared PostgreSQL data platform is the single source of truth. Amo's runtime prompt must not carry the complete biography or all domain data; it retains a small set of retrieval hooks and fetches only relevant records.

The confirmed ecosystem anchors are:

- Group: 智慧幻方科技集团
- Model brand: AiopAmo
- Reading software: 读不舍手
- Architecture reference: 幻方量化 / 梁文锋, as design inspiration only

See seed/ecosystem/amo_knowledge_center_architecture.json and knowledge/products/aiopamo.md for the source-backed records.

## Storage allocation

The current target is 1,000 MB total:

| Partition | Budget | Role |
|---|---:|---|
| FOUNDATION | 300 MB | stable identity, persona, 0–25 life history, family/relationship graph, education and other explicitly confirmed anchors |
| GROWTH | 700 MB | post-25 daily memories, ongoing chat increments, status/events, general knowledge and changing company/hospital/bank data |

New data is appended to GROWTH first. Promotion to FOUNDATION is a separate, authorized and audited operation; no ordinary plugin write can mutate Foundation.

## Shared model and domain namespaces

All domains share the same entity, fact, relationship, memory, timeline, personality, provenance, verification, revision, audit and retrieval model.

Recommended namespaces:

- persona
- life_history
- relationships
- company
- healthcare
- banking
- knowledge.general
- module.terminal / module.finance / module.relationship / module.medical / module.market

Domain isolation is enforced with scopes and visibility labels. Cross-domain links use stable entity IDs and explicit relationships; they do not duplicate authoritative facts into multiple databases.

## Domain responsibilities

### Company

The company domain starts with 智慧幻方科技集团, AiopAmo and 读不舍手. Future business entities, products, departments, personnel and operating records are added only when supported by user-provided or verified sources.

### Healthcare / hospital

The healthcare domain is reserved and integrated into the shared model. No hospital name, staff, department, patient record or clinical workflow is invented here. Health-related records are PRIVATE by default and require explicit authorization and narrow scopes.

### Banking / finance

The banking domain is reserved and integrated into the shared model. No bank name, account, balance, transaction or product is invented here. Financial records are PRIVATE by default and require explicit authorization and narrow scopes.

## Runtime and retrieval

Amo retains only:
1. entity/domain resolution hooks;
2. topic-to-domain retrieval routing;
3. permission and visibility checks;
4. a small context budget and source/verification labels.

Full persona text, life-history files, company records, hospital records, bank records and general knowledge are not permanently injected into the system prompt. Retrieval is query-driven, domain-scoped and privacy-aware. Unconfirmed knowledge is explicitly labeled and must not be stated as established fact.

## Non-goals and safety boundaries

- No parallel SQLite/PostgreSQL sources of truth.
- No cross-module unrestricted table access.
- No group-to-private or private-to-group context leakage.
- No invented hospital or bank entities.
- No implication that 幻方量化 owns, partners with or is affiliated with 智慧幻方科技集团.
- No implication that AiopAmo and 读不舍手 are the same product.
