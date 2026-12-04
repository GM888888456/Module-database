# Seed data policy

Only explicitly approved initial records belong here.

- Every record must carry its source and verification status.
- User-confirmed facts use CONFIRMED_BY_USER.
- Assistant-generated proposals use PROPOSED and must not be returned as confirmed facts.
- Unknown relatives, classmates, teachers, school details, recipes and life events remain absent until supplied or explicitly accepted.
- Foundation data is loaded with the bootstrap credential, never through a plugin runtime token.
- Never put live chat logs, API credentials, raw media, production database dumps or backups in this directory.

A future seed manifest should be versioned JSON/YAML with stable IDs and schema validation. Large or changing runtime memory belongs in PostgreSQL, not Git.


## Reader app FAQ source

- Original source: `seed/sources/reader_app_faq_2023-12-26.md` (byte-for-byte content copy of the uploaded `question.md`).
- Manifest: `seed/manifests/reader_app_faq.json`.
- Product association: `读不舍手` is a fictional-canon product of `智慧幻方科技集团`, as explicitly accepted by the user.
- Source facts remain `USER_ASSERTED` / `UNCONFIRMED`; the company-product relationship is separately `FICTIONAL_CANON` / `CONFIRMED_BY_USER`.
- The source is dated 2023-12-26. Prices, support channels, store availability, current platform support, development plans, advertising rules and version-sensitive troubleshooting are not current facts until reviewed.
- The original FAQ is split by heading during ingestion. Every chunk retains the source ID and source date. The FAQ is globally visible, but only when a relevant product question is detected.
- Suggestions from group members are stored as `PROPOSED`; they never overwrite source-backed material automatically.

The source file is preserved in Git for provenance. It has **not** yet been inserted into the live PostgreSQL database; that requires the validated importer and bootstrap/runtime deployment.


## Confirmed fictional canon graph

`seed/canon/wisdom_huantu_core.json` contains only the confirmed core canon: 沈心沫, 墨辞烟, 智慧幻方科技集团, AiopAmo and 读不舍手, plus their confirmed relationships. It intentionally does not invent subsidiaries, hospitals, banks, departments, employees, facilities, accounts or financial assets.

Import the canon graph before the FAQ so the FAQ chunks can reference the canonical 读不舍手 product entity:

```bash
AMO_DATA_MIGRATION_DATABASE_URL='postgresql://<bootstrap-user>:<secret>@<host>:5432/amo_data' \
  python -m amo_data.seed_graph_import seed/canon/wisdom_huantu_core.json
```

The graph importer uses deterministic UUIDs, writes FOUNDATION/IMMUTABLE records, checks for name/ID conflicts and refuses to overwrite a changed manifest under the same source key. It is safe to rerun unchanged input.

## Import

After applying all migrations to the target PostgreSQL database, run the importer from the repository root with the trusted migration/bootstrap DSN:

```bash
AMO_DATA_MIGRATION_DATABASE_URL='postgresql://<bootstrap-user>:<secret>@<host>:5432/amo_data' \
  python -m amo_data.seed_import seed/manifests/reader_app_faq.json
```

The importer is idempotent for an unchanged source hash. If the same `source_id` is presented with different source bytes, it refuses to overwrite; create a new source version instead. It stores the complete original document, splits level-three headings into chunks, writes provenance/freshness fields and creates retrieval projections in the same transaction.

The importer requires `src` on the Python path (for example, after `pip install -e .` from the repository root). It intentionally refuses to use the runtime DSN.
