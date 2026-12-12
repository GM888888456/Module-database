# WebUI / module repository recovery audit — 2026-12-12

## Scope and safety

This is a read-only audit of the current `main` trees of:

- `GM888888456/Module-database`
- `GM888888456/Core-module`

No production database was accessed. No live data, backup, migration, or existing source file was modified as part of this audit. The recovery work must preserve the existing UI and API contracts until each replacement is verified.

## Findings

### P0 — backup inventory does not match the snapshot manifest

`db-snapshots/20261212/README.md` describes four SQLite database files (`data_v4.db`, `memory.db`, `relationship.db`, `amo_forever.db`) as the surviving memory/data snapshot. The committed snapshot directory currently contains only `README.md` and `schema.sql`; the four database files are not present in the repository tree.

The README also says the previous PostgreSQL deployment/volume is no longer present and that the surviving API is a SQLite reconstruction. Meanwhile, the platform README describes PostgreSQL as the production source of truth. These statements may describe different deployment stages, but they are not enough to establish the currently authoritative data store.

**Action:** do not run destructive migrations, restore, seed, or database replacement. First locate the four actual SQLite files and independently export/verify them; identify the currently running API and its backing store; record row counts, integrity checks, and checksums in a private backup manifest. Never commit live database files or secrets to Git.

### P1 — the platform `/panel` is a monolithic SPA embedded in Python

`src/amo_data/webui.py` is approximately 7,984 lines / 438 KB. It embeds the panel configuration, the complete HTML document, CSS, and multiple JavaScript modules in one Python source file. The page includes the navigation shell, API request layer, operation forms, home view, lazy business views, relationship views, graph rendering, and terminal host status.

Observed front-end risks include:

- global functions and inline `onclick` handlers mixed with module-specific scripts;
- multiple independently initialized modules and event listeners;
- DOM construction through large `innerHTML` templates;
- request errors and form validation handled inconsistently;
- bearer token and owner ID persisted in `localStorage`;
- raw JSON parse failure is converted into a synthetic `{__raw_error: ...}` body and still sent, rather than stopping locally with a validation message.

The last item is a concrete correctness bug in `buildBody()`: malformed raw JSON should block the request and identify the input error.

### P1 — two separate platform consoles exist

The database service exposes both `/ui` and `/panel`. The `/panel` page itself links back to `/ui` as the old console. These are distinct entry points and should not be silently conflated during redesign.

**Action:** retain `/ui` as a compatibility/index route. Make `/panel` the modern console, with a stable API client, shared design tokens, explicit view lifecycle, and isolated feature modules.

### P1 — duplicate and divergent dashboard assets in the unified module

The unified plugin has dashboard assets in both:

- `plugins/DeepSeek_Harness_Amo/views/dashboard/`
- `plugins/DeepSeek_Harness_Amo/amo_terminal/views/dashboard/`

The two trees share the same `index.html` and many `page-*.js` / `page-*.css` files byte-for-byte, but their `shell.js` and `dashboard-base.css` differ. This is a source-of-truth ambiguity, not a safe opportunity for blind deletion.

Relationship UI is also duplicated between `views/relationship/` and `amo_relationship/views/dashboard/`; their current files are byte-identical. Finance, Market, and Medical each carry copies of shared terminal theme/base/overlay/tweak styles. The repeated shared styles have identical blob hashes in several locations, but some copies (notably the relationship base style) have diverged.

**Action:** trace the actual AstrBot page registration and `content_path` returned by the live plugin before choosing a canonical tree. Then move shared styles to one canonical asset location and preserve per-domain overrides. Keep compatibility paths or thin forwarding copies until runtime verification proves they are unused.

### P2 — migration numbering needs a documented policy, but duplicate prefixes are not automatically a defect

The migration directory has multiple files sharing numeric prefixes (including 059, 060, and 062). The current migration runner uses the complete filename as the ledger version and sorts the filenames lexicographically; it does not key the ledger by the three-digit prefix alone. Therefore, repeated prefixes do not by themselves prove a migration is skipped.

**Action:** document the full-filename identity rule, verify dependency order for each same-prefix group, and require future migrations to use a unique monotonically increasing prefix starting after the current maximum. Do not rename already-applied migrations: the runner checksum-protects their full filenames and contents.

### P2 — backup and scratch artifacts are mixed into the platform source tree

The database repository contains multiple timestamped `.bak` / `.pre_*.bak` source files alongside active modules. They are not automatically harmful, but they make it harder to identify the production implementation and can accidentally be imported or packaged.

**Action:** inventory references and package inclusion first; move historical source snapshots to a clearly excluded archive or Git history only after proving no runtime import depends on them.

## Recovery sequence

1. Establish the authoritative live data store and verify private backups. No destructive database operation before this gate.
2. Record the exact deployed plugin page registration and determine whether the root dashboard or `amo_terminal` dashboard is served.
3. Fix raw JSON validation and request lifecycle behavior in the existing panel before visual changes.
4. Extract `/panel` into static, versioned assets without changing its route, API paths, operation definitions, auth behavior, or deep links.
5. Split the UI into shell, API client, shared components, and feature modules. Migrate one feature at a time behind compatibility checks.
6. Consolidate duplicate dashboard assets only after runtime path verification; preserve compatibility paths during transition.
7. Add smoke tests for route registration, API contract parity, mobile layout, theme switching, navigation, and every write operation's confirmation/error path.
8. Run the full test suite and deploy to a disposable/staging environment before production rollout.

## Acceptance gates

- Existing `/ui`, `/panel`, Swagger, and OpenAPI entry points remain reachable.
- Every existing panel operation maps to the same method/path and required fields.
- Malformed JSON is rejected client-side; network failures, non-2xx responses, and timeouts are visible and recoverable.
- No bearer token or personal data is written to Git or diagnostic logs.
- Every feature view initializes once, tears down listeners on disposal, and can be reopened without duplicate handlers.
- Shared dashboard assets have one declared source of truth, with compatibility aliases where needed.
- Database backup verification is complete before any schema or data mutation.

## Explicit non-actions

This audit does not claim that the current SQLite files have been recovered, that PostgreSQL is running, or that the root dashboard is the active production page. It does not rename migrations, delete duplicate assets, change production data, or replace the current UI.
