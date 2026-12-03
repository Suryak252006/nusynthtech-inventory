# Refactor Notes: Dynamic Inventory and Procurement

This note records what the application was like before the dynamic-data refactor, what changed, and why. It complements [README.md](./README.md), which documents how to run the application.

## What existed before

- The application had a working dashboard and Supabase-backed operational data, but parts of its behavior still assumed fixed catalog aliases, project values, dates, and sample data.
- The AI parsing prompt included static business context. The fallback parser also relied on fixed assumptions instead of consistently using the current database catalog.
- The Level 1, Level 2, and Level 3 scripts were spreadsheet-oriented pipelines. Their input spreadsheets were not part of the repository, and some paths were specific to a different operating environment.
- The browser UI contained prefilled/example values and repeated request-handling code. Some views and summaries were based on assumptions that did not reflect the live database schema.
- Existing audit documents and files under `outputs/` described earlier sample data. They could be mistaken for current operational state.

## What changed and why

### Supabase is the runtime source of truth

The server now loads inventory, lab requests, purchase orders, vendor quotes, and stock transactions from the existing Supabase tables. Dashboard data is no longer silently replaced with local fixture files when the database is unavailable; connection and request failures are surfaced to the user.

This removes conflicting copies of operational data and makes it clear when live data cannot be loaded.

### AI context and fallback behavior use live data

The lab-request prompt is built with the current date, live inventory catalog, and project values derived from saved lab requests. The fallback parser matches against the live catalog instead of maintaining a second hard-coded item list or assuming pack sizes.

This reduces drift between what the parser can identify and what the database actually contains. AI output remains subject to user review; parsing is transient and does not itself save a lab request.

### Browser views follow the available records

Project suggestions and quote comparisons are populated from available database records. Example requester/message defaults were removed, shared JSON request helpers were added, and dynamic values are escaped when rendered. Cancelled and duplicate parsed requests do not offer stock-issue or purchase-order actions.

This keeps the UI aligned with the records that exist and avoids presenting sample values as real operations.

The Projects section now drills into a selected project, showing its saved request history, requesters, active stock coverage, and supplier context. Vendor quotes, preferred vendors, and purchase orders are matched by requested item; the existing schema does not establish a direct project-to-vendor or project-to-PO relationship, so the interface labels that context rather than implying a direct link.

### Temporary database-outage recovery

The web process now starts when Supabase configuration is present even if the database is temporarily unreachable. `/healthz` reports process liveness independently of Supabase, and `/readyz` checks whether dashboard reads succeed. Transient GET failures retry once; mutation requests are never retried automatically because an earlier attempt may already have committed. On the browser side, failed or malformed data clears stale state, retains the dashboard layout, and exposes a retry action.

This makes temporary outages recoverable without substituting local or stale stock data or risking duplicate writes.

### Exports read a shared database snapshot

The Level 1/2/3 scripts now use shared report functions backed by the current database state rather than missing spreadsheet inputs or embedded sample records. The existing CSV filenames are retained for compatibility. In particular, `level1_cleaned_ledger.csv` now contains available `stock_transactions` rows; it is not a reconstructed historical ledger.

This preserves the existing export entry points while ensuring exported values come from the same operational source as the dashboard.

### Configuration and documentation were clarified

Configuration now loads from the ignored `nusynthtech-inventory.env` file by default, supports environment overrides, uses repository-relative output/cache paths, and permits model selection through `GROQ_MODEL`. The previous configured Groq model returned a 404 for the available key during testing; `openai/gpt-oss-20b` was verified and is now the default.

The README and runtime-context documents describe the actual data flow and schema limitations. The existing audit report and output files are identified as historical snapshots, not runtime inputs.

Database and browser recovery behavior is covered by targeted regression tests.

## Existing schema constraints and deliberate non-changes

The refactor uses the existing schema; it does not add tables, columns, migrations, or hosted data. The inspected schema has no separate project, vendor, item-alias, or pack-size master, and `lab_requests` has no `needed_by` column. Accordingly:

- Project suggestions are derived from saved lab requests.
- The fallback parser does not claim to know aliases or pack sizes absent from the catalog.
- Parsed requests and requested dates are not persisted by the parse endpoint.
- Vendor quotes are read from existing normalized rows; AI quote ingestion is not implemented.
- Database mutation routes stay disabled unless the explicit unauthenticated demo-write setting is enabled. That setting is not authentication and is unsuitable for an internet-facing deployment.

## Validation performed

- `py -3.12 -m unittest discover -s tests -v`: 35 tests passed; the opt-in local Supabase read test was skipped because it was not enabled.
- `node --test tests/dashboard_recovery.test.cjs`: 1 browser recovery test passed.
- Python modules compiled successfully with `compileall`.
- The inline browser JavaScript passed Node syntax validation.
- `git diff --check` passed.

The final validation did not call Groq or perform hosted Supabase reads or writes. The optional Supabase integration test is restricted to a local/loopback project and performs reads only.
