# Seed data policy

Only explicitly approved initial records belong here.

- Every record must carry its source and verification status.
- User-confirmed facts use CONFIRMED_BY_USER.
- Assistant-generated proposals use PROPOSED and must not be returned as confirmed facts.
- Unknown relatives, classmates, teachers, school details, recipes and life events remain absent until supplied or explicitly accepted.
- Foundation data is loaded with the bootstrap credential, never through a plugin runtime token.
- Never put live chat logs, API credentials, raw media, production database dumps or backups in this directory.

A future seed manifest should be versioned JSON/YAML with stable IDs and schema validation. Large or changing runtime memory belongs in PostgreSQL, not Git.


## Life-history seed

- `life_history/shen_xinmo.json` contains the confirmed profile, education sequence, company/product relationship and relationship pointer.
- `life_history/shen_xinmo_relationship.json`, `shen_xinmo_interests.json` and `shen_xinmo_wedding.json` hold the confirmed relationship arc, confirmed interests/skills and wedding framework.
- `life_history/shen_xinmo_timeline_0_25.json` defines 81 capture periods and 729 life-track subslots; empty slots are not events.
- `life_history/shen_xinmo_coverage.json` is a 63-cell age-band × life-track ledger: two age-25 cells are USER_CONFIRMED and the other 61 begin UNKNOWN.
- Load only through a reviewed bootstrap process. Do not treat an absent field as false or an empty list as proof that no person/event exists.
- Never add generated classmates, teachers, close friends, relatives, dates or ID numbers as facts.


## Controlled bootstrap command

After migrations 001–013 have been applied, an operator with the `amo_data_bootstrap` database role can load the confirmed profile seed:

    AMO_DATA_MIGRATION_DATABASE_URL=postgresql://... python -m amo_data.bootstrap_life_history

The command is transactional and idempotent. It creates the person/spouse/school/company/product entities; confirmed facts and relationship edges; six confirmed memories plus one PROPOSED wedding-ceremony framework; retrieval projections; and 63 coverage cells (two confirmed, 61 UNKNOWN). It does not create fabricated dated timeline_events; relationship memories retain the supplied age/stage anchors and unknown date fields. Re-running against unchanged data creates no duplicates; conflicting foundation data stops with an error and requires a reviewed revision. This command is not run automatically and has not been executed against production.
