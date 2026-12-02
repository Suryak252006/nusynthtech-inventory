# NuSynthTech — Lab Inventory & Purchase Automation (Levels 1–5)

**Level Reached:** Level 5 (All 5 levels completed & verified against `1-Dec-2026` baseline)  
**Stack:** Python 3 (stdlib `http.server` + `pandas` + `openpyxl`), Groq API (`llama-3.3-70b-versatile`, `temperature=0`, `seed=42`, JSON mode + SHA-256 disk cache), Zero-dependency HTML/JS SPA.

---

## 1. How to Run
```bash
cd /home/user/nusynthtech
# (Optional) Re-run Levels 1–3 deterministic pipeline:
python3 level1_audit_and_clean.py
python3 level2_procurement.py
python3 level3_run.py

# Launch Level 4 Live Storekeeper & Procurement Dashboard (port 8080):
python3 app_server.py
# Open http://localhost:8080
```
*Optional:* Paste a Groq API key (`gsk_...`) in Tab 2 for live LLM extraction; if left blank, the deterministic parser + cached outputs run with 100% repeatability.

---

## 2. Render Deployment
This app requires Supabase server configuration at startup. A temporary database outage does not terminate the web process; it never falls back to local JSON or CSV data.

1. In Supabase, open the project's API settings and copy the project URL into Render as `SUPABASE_URL`.
2. Copy the project's **service_role** (legacy) or **secret** key into Render as `SUPABASE_SERVICE_ROLE_KEY`. The existing `SUPABASE_KEY` name is also accepted for compatibility. Do not use the `anon`/publishable key.
3. In Render, open the web service's **Environment** settings, add both variables, save, and redeploy. If creating the service from `render.yaml`, Render requests these values because they are marked `sync: false`.
4. Check the deploy log. A successful process startup prints `NuSynthTech Storekeeper Dashboard running...`. `GET /healthz` checks process liveness; `GET /readyz` verifies all dashboard reads. `GET /api/state` returns 503 when Supabase is unavailable and logs the upstream failure on the server. Transient GET requests are retried once; writes are never retried automatically. The dashboard preserves its layout and provides a retry action.

Treat `SUPABASE_SERVICE_ROLE_KEY` as a password: keep it only in Render's server-side environment settings, never in `static/index.html`, browser storage, or a committed file. If the key was exposed, rotate it in Supabase and update Render.

## Regression checks

```bash
python -m unittest discover -s tests -p 'test_*.py'
node --test tests/dashboard_recovery.test.cjs
```

These tests mock upstream HTTP and do not modify the live database. The browser regression simulates a 503 followed by a successful refresh and distinguishes a rendering error from a database read failure.

## 3. Deliverable Map
| Level | Output Files |
|---|---|
| **Level 1** | `outputs/level1_stock_on_hand.csv`, `outputs/level1_cleaned_ledger.csv`, `DATA_AUDIT_REPORT.md` |
| **Level 2** | `outputs/level2_draft_po_summary.csv`, `outputs/level2_draft_po_lines.csv`, `outputs/level2_full_inventory_position.csv` |
| **Level 3** | `outputs/level3_lab_requests_parsed.csv`, `outputs/level3_vendor_quotes_comparison.csv`, `PROMPTS.md` |
| **Level 4** | `app_server.py`, `static/index.html`, `outputs/level4_live_state.json` (Live 5-tab dashboard) |
| **Level 5** | `outputs/level5_enterprise_architecture.html` (One-page visual architecture & 3-month roadmap) |

---

## 4. Key Business Assumptions
1. **Reference Date:** `1-Dec-2026` (all ledger movements are `01-Jun-2026` to `30-Nov-2026`).
2. **Usable vs. Book Stock:** 4 opening chemical lots expired before `1-Dec-2026` with zero fresh GRNs (`SOL-006` THF, `REA-008` NaBH4, `REA-013` Pd/C 10%, `REA-020` Hydrazine — ₹75,592 total). For lab safety, Usable SOH is forced to `0` while Book SOH remains visible.
3. **Open-PO Netting:** Draft POs are triggered only when `Effective SOH (Usable SOH + Open PO Qty) < Reorder Level`. Overdue open POs (`PO-26-067`, `PO-26-068`, `PO-26-066`) are escalated rather than duplicated.
4. **Density & GST:** Liquid `kg → L` conversions use `Item Master` density (`L = kg / density`). All vendor quotes are normalized to **₹ / Stock Unit (ex-GST)** and **Landed Cost** (18% GST + freight where stated).
5. **Ambiguous Requests:** Unclear containers (`"2 tins acetone"`) or missing project codes (`RD-101..104`) are gated for inline human confirmation before stock issue.

---

## 5. What Doesn't Work Yet (Known Limitations for Production)
- **Authentication & Multi-User Concurrency:** Currently uses a demo Role Switcher and local JSON state; production Month 1 migrates to Supabase Postgres with Row-Level Security (RLS) and optimistic locking.
- **Direct WhatsApp Webhook:** Currently copy-paste into Tab 2; Month 1 connects WhatsApp Business API.
- **Tally / Zoho Books Sync & Barcode Printing:** Planned in Month 2 alongside Bengaluru inter-lab transfers.
"# nusynthtech-inventory" 
