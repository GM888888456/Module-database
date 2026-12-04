# 智慧幻方科技集团：企业、医院与银行统一模型

This is the AKC modelling blueprint for the fictional organization. It is not a claim that any unconfirmed subsidiary, hospital, bank, employee, patient or asset already exists.

## 1. One entity graph, separate security domains

Do not create a different database or plugin for every organization type. All organizations and people use the shared `entities` table; typed relationships connect them; facts describe stable attributes; timeline events record changes; projects and source documents retain provenance.

The domain label on each fact, relationship edge and retrieval projection controls which plugin may read or write it. A person can participate in multiple domains without duplicating their canonical entity identity.

## 2. Technology group

Root entity type: `ORGANIZATION`, domain: `corporate`.

Related entity types:
- `DEPARTMENT`: research institute, engineering, product, operations, finance, legal, audit, HR.
- `POSITION`: role, authority, reporting level and effective dates.
- `PERSON`: founder, executives, researchers, engineers, product staff.
- `PROJECT` / `RESEARCH_PROJECT`: objective, sponsor, owner, contributors, budget reference, stage, evidence and outcome.
- `PRODUCT` / `PRODUCT_VERSION`: AiopAmo, 读不舍手 and future products.
- `LOCATION`: office, campus, laboratory or data center.

Important relationships:
- `FOUNDED`, `LEADS`, `BELONGS_TO`, `EMPLOYED_BY`, `REPORTS_TO`, `MANAGES`, `RESPONSIBLE_FOR`.
- `DEVELOPS`, `MAINTAINS`, `DISTRIBUTES`, `PARTNERS_WITH`, `FUNDED_BY`, `RESEARCHES`.

Decision records should capture proposer, decision owner, evidence, approval, effective time, execution status and superseding decision. A proposal is not a completed action.

## 3. Hospital and medical research

Root entity type: `HOSPITAL`, domain: `healthcare`.

Related entity types:
- `FACILITY`: campus, building, ward, laboratory and diagnostic center.
- `CLINICAL_DEPARTMENT`: department, specialty, outpatient service and ward.
- `CLINICIAN`: doctor, nurse, pharmacist and allied health professional.
- `WORKFLOW`: triage, consultation, examination, medication, surgery, nursing, discharge and follow-up.
- `RESEARCH_PROJECT`: clinical research, medical AI validation, study protocol and outcome.
- `PRODUCT`: approved clinical software or device.

Important relationships:
- `HAS_FACILITY`, `HAS_CLINICAL_DEPARTMENT`, `WORKS_AT`, `TREATS`, `PARTICIPATES_IN_RESEARCH`, `CLINICALLY_VALIDATES`, `REFERS_TO`.

Medical boundary:
- General hospital descriptions, public opening information and public clinical policies may be public knowledge.
- Patient identity, medical records, diagnoses, prescriptions, lab results and clinician-patient relationships are restricted clinical data.
- A company affiliation or research partnership does not grant access to patient records.
- Medical retrieval requires both the healthcare domain grant and the separate `data:*:sensitive:medical` capability.
- AiopAmo can support research and workflow understanding; it does not replace licensed clinical judgement or authorize treatment.

## 4. Bank and financial institutions

Root entity type: `BANK`, domain: `finance`.

Related entity types:
- `BRANCH`: head office, regional branch, sub-branch and service center.
- `FINANCIAL_PRODUCT`: deposit, credit, settlement, financing and treasury product.
- `ORGANIZATION`: corporate customer, partner or shareholder.
- `PROJECT`: financing, procurement or investment project.
- `ACCOUNT_REFERENCE`: non-secret reference metadata only; never store passwords, PINs, API secrets or signing keys here.

Important relationships:
- `HAS_BRANCH`, `OFFERS_PRODUCT`, `BANKING_PARTNER_OF`, `HAS_CREDIT_RELATIONSHIP`, `OWNS_EQUITY_IN`.

Financial boundary:
- Public institution information and published product terms can be public knowledge with a source date.
- Account ownership, balances, transactions, credit files, personal financial information and payment instructions are restricted.
- Knowing an account exists does not authorize an operation.
- Financial retrieval requires both the finance domain grant and the separate `data:*:sensitive:finance` capability.
- Any payment, transfer, lending or investment action requires its own explicit approval and execution connector; knowledge retrieval alone is never authorization.

## 5. Cross-domain cooperation

Example: a fictional group research project partners with a hospital to validate an AI-assisted workflow and uses a bank for ordinary corporate settlement.

The graph can connect:
- group `PARTNERS_WITH` hospital;
- research project `CLINICALLY_VALIDATES` workflow/product;
- group `BANKING_PARTNER_OF` bank;
- bank `OFFERS_PRODUCT` financial product.

The shared graph does not mean shared unrestricted access. Each edge and source record has its own domain, visibility, provenance, verification, reality mode and valid-time interval.

## 6. Research culture inspired by public High-Flyer material

Use the publicly described research principles as organizational inspiration: high capability density, autonomy, long-term research investment, evidence-led decisions and low unnecessary micromanagement. Do not copy real-world High-Flyer people, assets, funds, performance, internal structure or private operating details into fictional canon.

## 7. Canon status

- Confirmed: group name `智慧幻方科技集团`; founder/CEO is 沈心沫; product/AI brand name `AiopAmo`; `读不舍手` is a group product.
- Not yet confirmed: subsidiary names, hospital names, bank names, branches, department rosters, staff, facilities, financial relationships, budgets and real-world assets.
- Unconfirmed items must be stored as `FICTIONAL_PROPOSAL` or left empty until approved. Never fabricate a completed business relationship.
