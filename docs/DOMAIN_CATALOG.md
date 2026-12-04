# AKC canonical domain and entity catalogue

This document defines the proposed canonical vocabulary. It does not assert that every listed entity or organization already exists in the fictional canon.

## Core modelling rule

Use one globally unique entity identity. Do not create separate person records for the same person in family, school, company and hospital contexts. Domain-specific details are facts attached to that entity; relationships connect entities; timeline events record changes; memories capture owned experiences; reference knowledge stores external/product documentation.

## Domain catalogue

| Domain key | Chinese label | Primary entity types | Main records |
|---|---|---|---|
| identity | 身份 | PERSON, PROFILE | identity facts, aliases, stable profile |
| personality | 人格 | PERSON | traits, behavioral rules, boundaries, style examples |
| life | 人生 | PERSON, EVENT, LOCATION | life timeline, education, work, interests, daily-life events |
| memory | 记忆 | PERSON, EVENT | episodic memories, semantic notes, commitments, learned lessons |
| relationship | 关系 | PERSON, HOUSEHOLD, GROUP | kinship, marriage, friendship, colleague, social graph |
| corporate | 企业 | ORGANIZATION, DEPARTMENT, POSITION, PROJECT | group structure, employees, authority, projects, governance, decisions |
| healthcare | 医疗 | HOSPITAL, FACILITY, CLINICAL_DEPARTMENT, CLINICIAN, WORKFLOW, RESEARCH_PROJECT | facility structure, clinical workflows, research and quality records |
| finance | 金融 | BANK, BRANCH, FINANCIAL_PRODUCT, BUSINESS_RELATIONSHIP | institutions, branches, product terms, corporate banking relationships |
| product | 产品 | PRODUCT, VERSION, FEATURE | product profile, release notes, roadmap, support status |
| public_product_knowledge | 公共产品知识 | DOCUMENT, FAQ, ISSUE, PROCEDURE | sourced FAQs, troubleshooting, source date, review date, freshness |
| schedule | 日程 | SCHEDULE, CALENDAR_EVENT | recurrence, timezone, exception, execution policy |
| operations | 运行 | JOB, ASSET, DELIVERY | async work, leases, media references, delivery outcomes |
| world | 世界知识 | LOCATION, EVENT, ORGANIZATION, CONCEPT | world facts and reference context |

## Canonical entity types

Minimum initial set:
- PERSON
- HOUSEHOLD
- GROUP
- ORGANIZATION
- DEPARTMENT
- POSITION
- SCHOOL
- CLASS
- HOSPITAL
- FACILITY
- CLINICAL_DEPARTMENT
- CLINICIAN
- BANK
- BRANCH
- FINANCIAL_PRODUCT
- PRODUCT
- PRODUCT_VERSION
- PROJECT
- RESEARCH_PROJECT
- EVENT
- LOCATION
- DOCUMENT
- FAQ
- ACCOUNT_REFERENCE (metadata/reference only; never credentials)

Entity types are extensible through reviewed schema evolution, not arbitrary per-plugin strings.

## Relationship vocabulary

People:
- PARENT_OF, CHILD_OF, SPOUSE_OF, SIBLING_OF, GRANDPARENT_OF, GRANDCHILD_OF
- AUNT_UNCLE_OF, NIECE_NEPHEW_OF, COUSIN_OF, FRIEND_OF, CLASSMATE_OF
- TEACHER_OF, STUDENT_OF, COLLEAGUE_OF, REPORTS_TO, MANAGES

Organizations:
- FOUNDED, OWNS, SUBSIDIARY_OF, MEMBER_OF, EMPLOYED_BY
- BELONGS_TO, LEADS, RESPONSIBLE_FOR, PARTNERS_WITH
- DEVELOPS, MAINTAINS, DISTRIBUTES, FUNDED_BY
- OPERATES, LOCATED_AT, AFFILIATED_WITH, RESEARCHES

Healthcare:
- HAS_FACILITY, HAS_CLINICAL_DEPARTMENT, WORKS_AT, TREATS (requires strict medical authorization and must not expose patient data through general graph retrieval)
- PARTICIPATES_IN_RESEARCH, CLINICALLY_VALIDATES, REFERS_TO

Finance:
- HAS_BRANCH, OFFERS_PRODUCT, BANKING_PARTNER_OF, HAS_CREDIT_RELATIONSHIP
- OWNS_EQUITY_IN (only when explicitly evidenced/confirmed)

Every edge carries source, verification, confidence, visibility, mutability, valid-time interval and recorded-time metadata. Reciprocal edges should be derived or validated, not independently guessed.

## Record semantics

- Entity: who/what something is.
- Fact: an assertion about an entity (predicate/value).
- Relationship: typed edge between two entities.
- Timeline event: a dated or precision-qualified change/event involving entities.
- Memory: a recollection/experience owned by a person, with participants and temporal clarity.
- Knowledge document: sourced reference material such as product FAQ, manuals, policies and research documents.
- Decision record: proposal, decision owner, evidence, approval, effective time and execution status.
- Schedule: recurrence and action definition; runtime scheduler executes only authorized/confirmed schedules.

## Temporal precision

Support YEAR, TERM, MONTH, DAY, DATETIME and RANGE. Store the precision explicitly. Do not turn a year-only recollection into a fabricated exact date. Keep valid time separate from recorded time.

## Verification and source states

Retain the existing canonical verification states in DATA_MODEL.md. Add source freshness independently from truth verification:
- CURRENT
- NEEDS_REVIEW
- NEEDS_VERIFICATION
- STALE
- RETIRED

A source being stale does not automatically mean its content was false when written. Keep original source date and last-reviewed date.

## Visibility and sensitive domains

- PUBLIC: public product/FAQ information.
- GROUP: content explicitly available to an approved group scope.
- RELATIONSHIP: relationship-scoped context.
- PRIVATE: owner/private context.
- MEDICAL_RESTRICTED: patient/clinical sensitive records, accessible only through a separately authorized clinical workflow. This must not be treated as equivalent to ordinary PRIVATE.
- FINANCIAL_RESTRICTED: account/transaction/credential-sensitive records, separately authorized.
- FOUNDATION: protected partition; this is a mutability partition, not a visibility level.

Medical and financial domains require additional row-level scope and audit checks. A company affiliation does not grant access to patient charts, personal bank accounts, credentials or transaction execution. Knowledge retrieval is not an authorization to perform a medical or financial action.

## Fictional canon versus real-world reference

Store a `reality_mode` / source classification:
- REAL_WORLD_SOURCE
- FICTIONAL_CANON
- FICTIONAL_PROPOSAL
- USER_ASSERTED
- TOOL_OBSERVED

Never silently copy real-world High-Flyer/幻方量化 assets, people, funds, results or infrastructure into 智慧幻方科技集团. Use public High-Flyer information only as design reference unless the user explicitly establishes a fictional counterpart.
