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

- `life_history/shen_xinmo.json` contains the current confirmed profile and education sequence only.
- `life_history/shen_xinmo_coverage.json` is a 63-cell age-band × life-track checklist; all cells begin UNKNOWN and do not represent events.
- Load only through a reviewed bootstrap process. Do not treat an absent field as false or an empty list as proof that no person/event exists.
- Never add generated classmates, teachers, close friends, relatives, dates or ID numbers as facts.


## Controlled bootstrap command

After migration 012 has been applied, an operator with the `amo_data_bootstrap` database role can load the confirmed profile seed:

    AMO_DATA_MIGRATION_DATABASE_URL=postgresql://... python -m amo_data.bootstrap_life_history

The command is transactional and idempotent. It creates the person, school, organization and product entities; confirmed facts; education/founder/developer relationships; retrieval projections; and 63 UNKNOWN coverage cells. It creates no dated timeline events because attendance dates and specific memories have not been supplied. Re-running against unchanged data creates no duplicates; conflicting foundation data stops with an error and requires a reviewed revision. This command is not run automatically and has not been executed against production.
