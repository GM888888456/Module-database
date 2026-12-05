# Life-history schema and memory curation rules

## Purpose

The 0–25 life history is a structured, source-backed knowledge graph, not a generated biography paragraph. The canonical store remains the shared PostgreSQL data platform. This schema adds life-stage, track, category and age coordinates to the existing timeline/memory records, plus a separate age-band × track coverage ledger.

## User-defined timeline precision

| Stage | Required precision |
|---|---|
| Before primary school | YEAR |
| Primary school | TERM |
| Middle school | TERM |
| High school | TERM |
| University | MONTH |
| After age 25 | DAY |
| Ages 23–25 | Not specified; do not infer |

A stage's required precision is a capture rule, not permission to invent a date. If only a school sequence is known, store the school sequence without fabricated attendance dates.

## Canonical classification

- Life stage: PRE_PRIMARY, PRIMARY, MIDDLE, HIGH, UNIVERSITY, EARLY_ADULT, POST_25, UNKNOWN.
- Life track: FAMILY_HOME, EDUCATION, FRIENDS_SOCIAL, INTERESTS_SKILLS, WORK_INDEPENDENCE, RELATIONSHIPS, DAILY_LIFE, HEALTH_DEVELOPMENT, MAJOR_TURNING_POINTS.
- Event category: IDENTITY, EDUCATION_TRANSITION, ACADEMIC_EXPERIENCE, FRIENDSHIP, FAMILY, INTEREST, SKILL, WORK, RELATIONSHIP, HEALTH, MILESTONE, DAILY_LIFE, OTHER.
- Coverage state: UNKNOWN, NOT_APPLICABLE, PARTIAL, SOURCED, USER_CONFIRMED.

The coverage ledger is not the biography. UNKNOWN means evidence has not yet been collected. NOT_APPLICABLE requires an explicit reason. A populated placeholder never counts as an event.

## Confirmed initial profile

The machine-readable seed at seed/life_history/shen_xinmo.json contains only the currently confirmed profile, Japanese proficiency, education sequence, university and computer-related major direction, and the organization/product relationship. It deliberately leaves dates, class numbers, teachers, classmates, best friends, family member names and the official major name empty.

Do not reintroduce superseded persona details or any background the user explicitly removed from the current沈心沫 canon. Do not store an identity-number string that was previously described as fabricated.

## Chat-to-memory write pipeline

1. **Extract** a candidate fact, event, person or relationship from a conversation. Do not store every utterance.
2. **Resolve entities** using canonical names and aliases. If identity resolution is ambiguous, keep the candidate unresolved.
3. **Classify** life stage, track, event category, temporal precision and visibility.
4. **Anchor time** only from explicit dates, ages, school terms or unambiguous user statements. Do not calculate school years from a birth date unless the user confirms the mapping.
5. **Attach provenance**: source type, source reference, recorded time, source wording and whether the information is first-hand recollection, user confirmation, tool observation or inference.
6. **Detect duplicates and conflicts** before writing. A new value that contradicts an active singleton fact becomes DISPUTED and opens a conflict; it does not overwrite the old value.
7. **Set lifecycle**: explicit user confirmation → CONFIRMED_BY_USER; traceable recollection not yet confirmed → UNCONFIRMED/SOURCED; model-generated possibility → PROPOSED; derivation → INFERRED with links.
8. **Write transactionally**: append the memory/event, participant links, retrieval projection, audit event and coverage update in one transaction. A failed sub-step must roll back the whole write.
9. **Revise append-only**: corrections create a new revision linked by supersedes_id. Preserve old content and verification history.
10. **Retrieve narrowly**: select only relevant memories by stage/time, people, school, track, visibility and verification. Do not inject the entire biography into every turn.

## High-risk and identity facts

Identity documents, exact identifiers, health details, legal matters, family identity, school records and intimate relationships must not be inferred. Keep the minimum necessary data, respect visibility, and require explicit user confirmation before elevating a candidate into the confirmed canon.

## Coverage reporting

Report coverage per age band × life track and separately report actual event counts by verification state, provenance completeness, temporal precision and unresolved conflicts. A band is complete only when every applicable track has adequate sourced/confirmed evidence and there are no unresolved conflicts. Do not report a percentage based on placeholder rows.


## API surface

- `POST /v1/life-history/coverage/initialize` creates the 63 UNKNOWN coverage cells idempotently for an existing owner entity.
- `GET /v1/life-history/coverage/{owner_entity_id}` reads the private coverage matrix.
- `PUT /v1/life-history/coverage` updates one age-band × track cell with provenance/reason validation and an append-only history entry.
- `POST /v1/context/retrieve` accepts optional life_stages, life_tracks, event_categories, age_month_from and age_month_to filters.

Coverage reads require private read scope and the life_history domain read scope. Writes require timeline write scope plus the life_history domain write scope. USER_CONFIRMED coverage additionally requires the explicit verification and user-confirmation scopes. Confirmed coverage cannot be downgraded by an ordinary runtime principal. Coverage rows cannot be deleted; use NOT_APPLICABLE with a reason or an authorized revision.


## Controlled seed bootstrap

`python -m amo_data.bootstrap_life_history` loads the confirmed JSON seed through the migration/bootstrap database credential. It checks bootstrap-role membership, writes FOUNDATION entities/facts/relationships and retrieval projections in one transaction, initializes the 63 coverage cells and marks the seed's USER_CONFIRMED cells (currently 4), and records an audit event. It is idempotent and fails closed on seed drift. It deliberately creates no timeline event where a date or actual remembered event is unknown. The CI integration test runs it twice against PostgreSQL 16 and verifies no duplicate records and no invented timeline events.


## Relationship, shared reading and marriage memory

The relationship seed `seed/life_history/shen_xinmo_relationship.json` records the user-confirmed childhood-friends-to-spouses arc:
- They grew up together and shared reading.
- After middle school, the user entered a vocational school while Shen Xinmo continued to Tongren No. 1 High School.
- Shen Xinmo later studied a computer-related subject at Ochanomizu University.
- At age 25 she returned to China and married the user.

The exact first-meeting scene, book titles, vocational-school name, contact pattern during the years apart, romance start date, return date and marriage date remain unresolved. Do not fabricate them.

## Interests and skills

`seed/life_history/shen_xinmo_interests.json` separates confirmed reading/language/education/entrepreneurship facts from unknown hobby domains. Studying computer science does not automatically prove a particular programming language or hobby. Founding a company does not establish a specific technical skill stack.

## Full Chinese wedding memory

`seed/life_history/shen_xinmo_wedding.json` stores the confirmed wedding style and a complete traditional ceremony framework: pre-wedding six-rites-inspired stages, wedding-day迎亲/出阁/敬茶/拜堂/结发合卺/婚宴/洞房礼, and post-wedding回门/anniversary memory. The framework is explicitly PROPOSED until the exact customs and lived details are supplied. Local Tujia/Dejiang customs are not assumed. Keep the wedding date, venue, outfits, participants, vows, menu, gifts, ritual choices, photos and emotional details as first-class retrievable memories once confirmed.


## 0–25 detailed timeline scaffold

`seed/life_history/shen_xinmo_timeline_0_25.json` contains 81 chronological capture slots:
- 6 annual slots before primary school;
- 12 primary-school semester slots;
- 6 middle-school semester slots;
- 6 high-school semester slots;
- 48 university month slots;
- 2 age-23/24 slots whose precision remains unspecified, plus an age-25 slot using day-level capture precision.

Every period has nine life-track subslots (729 in total) for family/home, education, friends/social, interests/skills, work/independence, relationships, daily life, health/development and turning points. These are capture slots, not fabricated memories. School names and the university major direction are attached only where confirmed. Each event must later be linked to a source-backed record.


## Current confirmed relationship and memory scope

The current seed contains five confirmed relationship milestones: childhood friendship, shared reading, post-middle-school education divergence, Japanese university study and age-25 return/marriage. It also contains one confirmed complete-Chinese-wedding style memory and a separate PROPOSED ceremony framework. The interests file records Japanese proficiency, computer-related education, entrepreneurship and shared reading; all other interest/habit/cooking categories remain UNKNOWN.

The 0–25 scaffold contains 81 periods and 729 life-track subslots. The seed-side 63-cell age-band ledger has 4 USER_CONFIRMED cells (0–2 and 3–5 FAMILY_HOME; age-25 RELATIONSHIPS and MAJOR_TURNING_POINTS); 59 cells remain UNKNOWN. The bootstrap reads this ledger and persists all four confirmations, so a freshly bootstrapped database reports the same 4 confirmed / 59 UNKNOWN. This is a capture framework, not a claim that 0–25 memories are complete.


## Expanded life texture and experience capture

`seed/life_history/shen_xinmo_life_texture.json` expands the biography beyond identity and school chronology. It defines structured capture domains for family/village life, school relationships, reading culture, language learning, computing, arts/media, sports/nature, food/cooking, daily routines, aesthetics, social behavior, romantic history, wedding/marriage, travel, entrepreneurship, housing, pets, games, gifts and festivals.

This file contains eleven source-backed identity/life anchors and domain-level capture prompts. It is **not** a biography and does not assert that any UNKNOWN activity occurred. In particular:
- Tujia identity and Dejiang hometown do not prove participation in any particular custom or village activity.
- Computer-related education does not establish a programming-language stack, awards or independent technical proficiency.
- A regional food culture does not establish personal likes, dislikes or cooking ability.
- One observed action does not establish a stable habit or personality trait.
- The wedding's complete Chinese style is confirmed; individual rites, guests, clothes, vows and menu remain unconfirmed until supplied.
- Interests require concrete works, repeated behavior or specific experiences; empty domain prompts are not memories.

The record contract separates event facts from first-person recollection, requires source/time/participant/visibility metadata, distinguishes learning from independent skill and proficiency, and preserves append-only revisions and conflicts. Retrieval is intent-routed: inject only a small set of relevant domains and evidence rather than the full biography. When no evidence exists, answer naturally that the detail is not yet known; never turn UNKNOWN into a negative claim.


## Family, village and school-network capture models

Two additional structured capture models are provided:
- `seed/life_history/shen_xinmo_family_network.json` covers the subject, parents, four grandparents, paternal/maternal aunts and uncles, cousins, in-laws, village kin and neighbors. It distinguishes blood relatives, in-laws, village kin and social ties. Only the ordinary-family/only-child/Tujia/hometown context is currently confirmed; individual relatives remain unknown.
- `seed/life_history/shen_xinmo_school_network.json` preserves the confirmed sequence 梅子小学 → 复兴中学 → 铜仁一中 → 御茶水女子大学. It specifies term-level capture for primary/middle/high school and month-level capture for university, including class, teachers, desk mates, classmates, close friends, coursework, clubs and campus life. No roster names or school events are invented.

These files are structured capture models, not completed family trees or school yearbooks. A missing relative, teacher, classmate or best friend must remain UNKNOWN until supported by a source. The only-child fact specifically prohibits creating sibling entities. Paternal cousins and maternal cousins are distinct relationship paths; village neighbors are not automatically relatives.


## Confirmed experience ledger

`seed/life_history/shen_xinmo_experience_ledger.json` consolidates 23 already-confirmed experience/background records (EXP-001–EXP-023) from the identity, relationship and interests seeds plus later family/childhood context. The nine core entries are:
1. Childhood friendship and growing up with 墨辞烟.
2. Shared reading with 墨辞烟.
3. Different education paths after middle school.
4. Study at 御茶水女子大学 in the information-science/computing direction.
5. Japanese proficiency.
6. Founding 智慧幻方科技集团.
7. 智慧幻方 developing the reading software 读不舍手.
8. Returning to China at age 25 and marrying 墨辞烟 in a complete Chinese-style wedding.
9. Strong academic performance during her studies; exact scores, rankings and school-by-school differences remain unknown.

The remaining fourteen records (EXP-010–EXP-023) add birth/growth context, the four school stages and family/childhood care and relative-visit background; EXP-008 is a compound summary and EXP-015/EXP-016 are its separately retrievable age-25 components. This is a retrieval-oriented projection. Each item points back to its source seed and conversation provenance; it does not replace those records. The age-25 marriage is EARLY_ADULT with UNKNOWN exact date; it is not a POST_25 day-precision event. The ledger deliberately leaves dates and concrete details unknown when the user has not supplied them. It must not be treated as permission to invent first-meeting scenes, book titles, class rosters, technical stacks, business milestones or wedding details.


## Persisted 81-period / 729-cell grid

The timeline scaffold is no longer only a JSON template. Migration 016 creates:
- `life_history_periods`: the 81 ordered age/school/university period definitions, stored in immutable FOUNDATION with the exact period precision and institution labels.
- `life_history_period_coverage`: 9 track cells for each period (729 total), stored as auditable GROWTH metadata so new evidence can update coverage without rewriting the fixed period structure.
- `life_history_period_coverage_history`: append-only before/after audit records for every cell creation or update.

The controlled bootstrap imports the grid idempotently. Existing cell progress is never reset on rerun. All 729 cells start UNKNOWN; the bootstrap then marks the two age-25 cells (RELATIONSHIPS and MAJOR_TURNING_POINTS) USER_CONFIRMED when the confirmed anchors are loaded. The cells themselves are not autobiographical memories. The coarse 63-cell age-band ledger remains as a summary layer. After age 25, actual events are appended at day precision; the system does not generate thousands of empty daily placeholders.


### Temporal placement and age-25 mapping

Only memories known to belong to the 0–25 life history enter FOUNDATION. Undated current capabilities or company/product milestones stay in append-only GROWTH until their age/period is sourced; this prevents the storage partition from implying an unconfirmed date. The 25-year-old return/marriage anchor is mapped to the EARLY-ADULT-25 capture period, whose scaffold precision is UNSPECIFIED. The event itself is EARLY_ADULT with UNKNOWN exact date; it is not a post-25 daily event. Only RELATIONSHIPS and MAJOR_TURNING_POINTS are marked USER_CONFIRMED for that period. The other seven tracks for that period and all cells in the other periods remain UNKNOWN unless separately sourced.


Each persisted period row now retains the complete original capture-slot object in `period_data`, not just its label. That preserves the stage-specific metadata (school-year/term or relative university month, institution, major direction, evidence placeholders, track labels and capture note) alongside the normalized indexed columns. The 729 coverage cells remain separate mutable Growth metadata. This avoids losing the school/university capture contract when the JSON seed is bootstrapped into PostgreSQL.


## Multi-perspective memory, event people, time, and causality

A life-history memory is not restricted to an event the subject personally experienced. Store the event or claim separately from the path by which the subject learned it.

- `life_history_knowledge_sources` records people, web pages, books, news, official records, photos/videos/audio, direct observations, and personal experiences as sources.
- `life_history_memory_acquisitions` records how and when the subject learned the information: personal experience, direct observation, a person telling them, web search, reading, news, documents, messages, or later synthesis/inference.
- `perspective` distinguishes first-person, second-hand, third-party report, public information, documentary, inferred, mixed, and unknown perspectives.
- `life_history_event_source_links` and `life_history_fact_source_links` allow multiple sources to support, contradict, contextualize, corroborate, or derive a memory/fact. Conflicting sources remain traceable; do not silently overwrite them.
- A person who informed the subject is stored as an informant entity. Do not claim the subject attended or witnessed an event merely because they remember being told about it.
- Web research should retain canonical URL, publisher/author when known, source date, access/capture time, content hash where available, and a short excerpt or summary. Do not treat search snippets as equivalent to reading the full source.
- `life_history_event_people` stores event roles such as subject, participant, initiator, witness, teacher, friend, and affected person.
- `life_history_event_time_bounds` stores uncertain date windows and natural-language time expressions. Missing timestamps remain missing; do not invent clock times.
- `life_history_event_causality` stores typed causal, enabling, preventing, temporal, contextual, and contradictory relations. Correlation or sequence alone is not proof of causation.
- Each claim's verification/confidence is separate from the source reliability and acquisition channel. A high-reliability source does not automatically make every interpretation true.

Retrieval should present the memory content together with its perspective and provenance, so the model can phrase it correctly (e.g. “I was there”, “X told me”, “I read about it”, “I found a public record”, or “I infer this from several clues”).


## Confirmed experience-ledger ingestion

`seed/life_history/shen_xinmo_experience_ledger.json` is the source-backed event index for the confirmed 0–25 biography anchors. The bootstrap now projects each record into `timeline_events` and its derived retrieval document, then links:

- event time bounds in `life_history_event_time_bounds`;
- person-only participation roles in `life_history_event_people` (organizations/products remain ordinary event participants);
- chronology/context relations in `life_history_event_causality`, with `causal_strength=UNKNOWN` unless actual causal evidence is supplied;
- chat source records in `life_history_knowledge_sources`;
- per-event, per-source acquisition records in `life_history_memory_acquisitions`;
- support links in `life_history_event_source_links`.

The 23 current ledger records include one compound summary (EXP-008) plus its two separately retrievable age-25 components (EXP-015 return, EXP-016 marriage) and seven family/childhood context records (EXP-017–EXP-023). This is a record count, not 23 independent real-world occurrences. Chat-sourced information is SECOND_HAND relative to 沈心沫; the informant is not automatically a witness, and no first-person recollection is fabricated. Source reliability and user-confirmation status remain separate dimensions.

The bootstrap is idempotent and rejects seed drift rather than silently overwriting existing event/source records. Unknown dates remain null; age-only milestones retain an age label. The 034 migration makes causal-cycle validation safe for INSERT and UPDATE operations.

知识归属另有独立字段：`knowledge_holder=PROJECT` 与 `acquisition_context=PROJECT_INGESTION` 表示 Amo/项目从用户聊天获得这条资料，不代表沈心沫本人当时知道或经历了“被告知”。将来只有在确认她本人从朋友处获知、自己搜索或阅读资料时，才建立 `knowledge_holder=SUBJECT` 的相应 acquisition；信息提供者、事件见证者和主体本人必须分别标记。
已知精确日期的经历（当前为出生日期）会在日历行建立 `life_history_day_event_links` 关联；年龄级、学期级或日期未知的经历不会被强行挂到某一天。公开网页研究同样标记为 `knowledge_holder=PROJECT` / `PROJECT_INGESTION`，不代表主体本人搜索、阅读或知道这些资料。

### Acquisition scope examples

- Friend tells Shen Xinmo: `knowledge_holder=SUBJECT`, `acquisition_context=SUBJECT_LEARNING`, `acquisition_channel=TOLD_BY_PERSON`, `informant_entity_id=<friend entity>`, `perspective=SECOND_HAND`.
- Shen Xinmo searches the web herself: `knowledge_holder=SUBJECT`, `acquisition_context=SUBJECT_LEARNING`, `acquisition_channel=WEB_SEARCH`; record whether the result was only seen in search snippets or the full page was opened/read in source metadata.
- Amo/project researches a public source: `knowledge_holder=PROJECT`, `acquisition_context=PROJECT_INGESTION`, `acquisition_channel=WEB_SEARCH`, `perspective=PUBLIC_INFORMATION`. This must never be rendered as “she searched/read/knew it”.
- User provides a biography fact to the project: `knowledge_holder=PROJECT`, `acquisition_context=PROJECT_INGESTION`, `acquisition_channel=CHAT_MESSAGE`, `perspective=SECOND_HAND`; source contributor and witness status are separate.

These distinctions describe who acquired the information, not whether the underlying claim is true. Claim verification, source reliability, source independence and knowledge-holder scope remain separate fields.


0–5岁另有专门的逐年龄采集矩阵：6个年龄年度 × 19个生活领域 = 114个采集单元，每个单元按领域细分采集维度，当前共720个待核实提示。它们全部是UNKNOWN采集位置，不是114条真实经历；bootstrap只将其作为检索模板写入，不会生成个人事实。

此外，bootstrap会索引规范事实注册表、事件去重图、三代家庭网络、兴趣清单、生活质感目录和校园人物/学期合同共6份参考文档。它们是事实分类与采集路由，不会自动把未知亲属、爱好、老师或同学变成真实人物/经历。

规范事实注册表现为26条：23条与经历账本事件一一对应，另有3条无事件ID的背景属性（土家族、普通家庭、独生女）。这3条只作为未定年背景事实，不伪装成某一天或某个年龄发生的事件。

年龄范围边界：青梅竹马关系、共同阅读和童年期间偶尔参加亲戚家酒席目前均只确认属于童年/成长背景，具体年龄范围未知；不得自动归入0—5岁或任何具体年龄年。该记录保留在全局经历账本，并通过家庭事件来源映射去重。

## Authorized fictional biography dataset (B11, 2026-12-06)

`seed/life_history/authorized_biography/` holds the user-authorized fictional biography, separate from the evidence-backed seeds. Entities become `PERSON`/`PLACE`/`ORGANIZATION`/`SOFTWARE_PRODUCT` rows in GROWTH partition with `reality_mode=FICTIONAL_CANON` or `USER_ASSERTED`; events become `timeline_events` plus `life_history_event_people`, `life_history_event_time_bounds` and `life_history_day_event_links`; memories become `memory_items`; every record also gets a `retrieval_documents` projection with `source_type` `LIFE_HISTORY_EVENT`/`LIFE_HISTORY_MEMORY`/`ENTITY`/`PLACE`/`BIOGRAPHY_DOCUMENT`. Coverage cells are only upgraded one way (`UNKNOWN/PARTIAL` → `PARTIAL/SOURCED`), never silently downgraded. The loader is `python -m amo_data.bootstrap_authorized_biography` and is idempotent. See `seed/life_history/authorized_biography/SCHEMA.md` and `memory_decay_model.json` for the distance- and time-decay rules.
