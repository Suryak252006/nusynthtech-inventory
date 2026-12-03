# Runtime Context

## Sources of truth

- Supabase `inventory_position` supplies the live catalog, units, and stock figures.
- `lab_requests` supplies saved request history; the project suggestions are derived from its non-empty project values.
- `purchase_orders`, `vendor_quotes`, and `stock_transactions` supply the procurement and audit views.
- The Groq parser receives a snapshot of the live inventory catalog, known saved projects, and the current Asia/Kolkata date for each parse request.

There is no separate project, vendor, item-alias, or pack-size master in the current database schema. Do not add business records to code or prompts to compensate. The AI may interpret natural-language aliases against the provided catalog; the no-key fallback matches only live item names/codes and requires confirmation for unrecognized items, units, and container sizes.

## Request and write behavior

AI parsing returns a transient response for user review. The parse endpoint does not save requests. The current `lab_requests` schema has no `needed_by` column, so requested dates are not available in saved dashboard rows. Issue, draft-PO, approve-PO, and receive-GRN operations call existing database RPCs; writes are disabled unless an operator explicitly enables demo writes.

## Exports and historical artifacts

`database_reports.py` exports CSV snapshots from one current Supabase state read. The `level1_audit_and_clean.py`, `level2_procurement.py`, and `level3_run.py` entry points export their respective subsets from the same database-backed report functions.

Documents and CSV, JSON, and HTML files already present in `outputs/`, including the original data audit and architecture report, are historical artifacts. They are not read by the dashboard and are not the current database state. The compatibility-named `level1_cleaned_ledger.csv` export now contains only rows available from `stock_transactions`; it is not a reconstructed historical ledger.

## Local configuration

The app loads environment settings from the ignored `nusynthtech-inventory.env` file by default. `NUSYNTH_ENV_FILE`, `NUSYNTH_OUTPUT_DIR`, `GROQ_CACHE_DIR`, and `GROQ_MODEL` may override local paths or the model. Hosted deployments should provide secrets through the platform's environment settings.
