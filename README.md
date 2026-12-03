# NuSynthTech Inventory & Procurement

The dashboard uses Supabase as the source of truth for inventory, saved lab requests, purchase orders, vendor quotes, and stock transactions. Groq is used only to extract structured fields from a pasted lab message. It receives the current inventory catalog, known saved project codes, and current date at request time.

## Run locally

Install dependencies and start the application from the repository root:

```powershell
py -3.12 -m pip install -r requirements.txt
py -3.12 app_server.py
```

By default, local configuration is loaded from the ignored `nusynthtech-inventory.env` file. Set `NUSYNTH_ENV_FILE` to use a different file. The file may contain `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (or `SUPABASE_KEY`), `GROQ_API_KEY`, and optional `GROQ_MODEL`. Environment variables already set by the shell or hosting platform take precedence.

The tested default Groq model is `openai/gpt-oss-20b`; configure `GROQ_MODEL` if the account uses a different model. If `GROQ_API_KEY` is absent or the AI call fails, the fallback matches only item names/codes present in the live catalog and asks for confirmation rather than relying on a bundled alias or pack-size list.

Open `http://localhost:8080`. Required Supabase configuration must be present for startup, but a temporary database outage does not terminate the web process. There is no local CSV/JSON fallback. `GET /healthz` checks process liveness, while `GET /readyz` verifies the dashboard's database reads. Transient reads retry once; writes are never automatically retried. The dashboard preserves its layout and offers a retry action when live data is unavailable.

## Data flow and current schema limits

- The application reads live rows from `inventory_position`, `lab_requests`, `purchase_orders`, `vendor_quotes`, and `stock_transactions`.
- Project suggestions are derived from non-empty project values in saved lab requests. There is no separate project-master table.
- The AI receives the live item codes, names, and stock units. There is no alias table; AI may match an alias, while the offline fallback intentionally requires an exact catalog-name/code match.
- Parsed AI results are shown for user confirmation and are not persisted by the parse endpoint. The current `lab_requests` table has no `needed_by` column, so requested dates are not part of saved dashboard state.
- The Projects section lets users select a saved project to inspect its request history, requesters, stock coverage, and supplier context. Preferred vendors and quotes are matched to requested items; the current schema does not link purchase orders directly to projects.
- Inventory > Vendors derives its directory from saved inventory vendor fields, quote vendors, and draft/open purchase orders. Vendor details show only recorded preferred items, quotes, and current POs; the app does not infer contact details or merge distinct vendor codes just because their names match.
- Vendor quote comparison displays the normalized values stored in `vendor_quotes`; there is currently no AI quote-import endpoint.
- Database writes use the existing `nusynth_*` RPCs. They remain disabled unless `NUSYNTH_ENABLE_UNAUTHENTICATED_DEMO_WRITES=true` is explicitly set. This demo switch is not an authentication system and should not be enabled on an internet-facing deployment.

No Supabase schema or hosted data is changed by the application refactor or test suite.

## Export current database reports

Run one live database read and export CSV snapshots:

```powershell
py -3.12 database_reports.py
```

The outputs go to `outputs/` by default; `NUSYNTH_OUTPUT_DIR` can override the directory. The `level1_audit_and_clean.py`, `level2_procurement.py`, and `level3_run.py` commands remain as focused exports from the same current database state. They no longer read the old spreadsheet or synthesize request/quote records. For compatibility, the Level 1 `level1_cleaned_ledger.csv` filename is retained, but its rows now mirror the available `stock_transactions` table; it is not a reconstructed historical ledger.

Previously generated audit documents and CSV, JSON, and HTML files in `outputs/` are historical snapshots, not runtime inputs. Running the export commands replaces the corresponding CSVs with current database values.

## Render deployment

The web service requires:

1. `SUPABASE_URL`
2. The project's server-only service role/secret key as `SUPABASE_SERVICE_ROLE_KEY` (the compatibility name `SUPABASE_KEY` is also accepted)
3. Optionally, `GROQ_API_KEY` and `GROQ_MODEL`

In Render, set the values in the web service's Environment settings and redeploy. Keep the Supabase secret server-side; never put it in `static/index.html`, browser storage, or a committed file. If a key has been exposed, rotate it in Supabase.

## Tests

Run offline unit, HTTP integration, and report-export tests:

```powershell
py -3.12 -m unittest discover -s tests -v
node --test tests/dashboard_recovery.test.cjs tests/project_overview.test.cjs
```

These tests do not call Groq or mutate Supabase. The Node tests cover browser recovery, selected-project rendering, and the Inventory vendor directory/detail flow. An optional read-only database check is restricted to a loopback/local Supabase URL. Start a local Supabase stack, set `NUSYNTH_TEST_SUPABASE_URL` and `NUSYNTH_TEST_SUPABASE_SERVICE_ROLE_KEY` in the shell, then opt in:

```powershell
$env:NUSYNTH_RUN_SUPABASE_INTEGRATION = "1"
py -3.12 -m unittest discover -s tests -p test_supabase_integration.py -v
```

The integration test expects the existing tables and `inventory_position` relation to be present locally. It performs GET requests only. Mutation RPC behavior is covered with mocked responses, not against a production database.
