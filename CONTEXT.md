# NuSynthTech Inventory & Purchase Automation — Living Context

## Reference Date
- **Today**: `2026-12-01` (per `Read Me`: "Treat 1-Dec-2026 as today.")

## Completed Levels
### Level 1: Current Stock (COMPLETED — Rules Locked)
- **Locked 20+ YOE Decisions**:
  1. Expired lots (`SOL-006`, `REA-008`, `REA-013`, `REA-020`) excluded from Usable SOH (`Usable_SOH = 0`) → triggers 4 critical replacement POs.
  2. `T00988` (`REA-018` Silica gel 26 kg): Kept flagged for physical verification; included in Draft POs (especially given `Lab Req #6` 25 kg demand).
  3. Reorder trigger: `Effective_SOH (Usable SOH + Open PO Pending) < Reorder_Level`; borderline `== RL` items (`CON-001`, `CON-003`, `CON-007`) tracked on Watchlist.
  4. Density conversions (`T00184`, `T00366`, `T00638`) kept exact per `Read Me` formula.

### Level 2: What to Order (COMPLETED)
- **Script**: `/home/user/nusynthtech/level2_procurement.py`
- **Outputs**: `outputs/level2_draft_po_lines.csv`, `outputs/level2_draft_po_summary.csv`, `outputs/level2_full_inventory_position.csv`
- **Draft POs**: **5 Vendor POs, 7 Line Items**, Total **Rs 1,17,650 ex-GST** (**Rs 1,38,827 incl-GST**).
  - `V07 Labmart India`: `SOL-006` (20 L), `REA-018` (25 kg) — Rs 14,400 ex-GST, Exp `03-Dec-2026` (Actual LT 2.0d), Meets MOV (0).
  - `V08 Vedant Specialty Chem`: `REA-013` (100 g) — Rs 85,000 ex-GST, Exp `13-Dec-2026` (Realistic `19–20 Dec`, Actual LT 18.5d!), Meets MOV (20k).
  - `V10 Prime Reagents LLP`: `REA-008` (2 kg), `REA-020` (5 L) — Rs 11,850 ex-GST, Exp `07-Dec-2026` (Actual LT 7.0d), Meets MOV (8k).
  - `V02 Deccan Lab Supplies`: `CON-006` (5 pack) — Rs 4,500 ex-GST, Exp `05-Dec-2026` (Actual LT 5.0d), **Below MOV by Rs 500**.
  - `V03 Rasayan Industrial Chemicals`: `REA-009` (5 L) — Rs 1,900 ex-GST, Exp `08-Dec-2026` (Actual LT 7.9d), **Below MOV by Rs 13,100** (164d cover → recommend bundling).
- **Open PO Escalations (No Duplicate POs)**:
  - `PO-26-067` (`SOL-007` Acetone 50 L, V01): **14 days overdue** (21.7d cover left).
  - `PO-26-068` (`CON-001` Nitrile gloves M 10/20 pending, V09): **8 days overdue**.
  - `PO-26-066` (`SOL-002` Methanol 50 L, V01): **2 days overdue** + **price spike Rs 98 vs Rs 82/L**.

### Level 3: Use AI on Messy Inputs (COMPLETED — Groq API Engine Ready)
- **Engine**: `/home/user/nusynthtech/groq_ai_engine.py` (`llama-3.3-70b-versatile`, `temperature=0`, `seed=42`, JSON mode, SHA-256 disk cache for 100% repeatability).
- **Outputs**: `outputs/level3_lab_requests_parsed.csv` (19 structured lines from 15 WhatsApp messages), `outputs/level3_vendor_quotes_comparison.csv` (16 normalized quote lines across 10 items).
- **Key Business Findings**:
  - **Lab Requests**: 11 Active lines (8 fulfillable now, 3 shortages: `REA-018` Silica 25 kg, `REA-013` Pd/C 50 g expired, `REA-020` Hydrazine 0.5 L expired), 2 Duplicates (`#8` = `#1`), 2 Cancelled (`#2`/`#15`), 4 Needs Clarification (`#3` Celite off-catalog, `#5` Sneha MeOH+EA no prior week RD-104 issue, `#12` CDCl3 off-catalog & count missing).
  - **Vendor Quotes**:
    - **Omkar (Q2, 200 L drums)** is **36%–53% cheaper** on Methanol (Rs 45.64/L), Toluene (Rs 58.78/L), n-Hexane (Rs 41.33/L) even after Rs 2,500/drum freight (+Rs 12.50/L), PLUS 30-day credit!
    - **Labmart (Q3)** is **13.1% cheaper** than Item Master on THF (`SOL-006`: Rs 277.97/L vs Rs 320/L → saves **Rs 841** on our Level 2 20 L PO!) and **12.6% cheaper** on ACN (`SOL-009`: Rs 559.32/L vs Rs 640/L).

### Level 4: A Working Tool (COMPLETED — Live Preview Running)
- **Server**: `/home/user/nusynthtech/app_server.py` + `/home/user/nusynthtech/static/index.html` running on `0.0.0.0:8080` (Live Preview active).
- **End-to-End Storekeeper Workflow**:
  1. **Executive Action Center**: Safety/expired alerts, 4 KPIs, 1-click Draft PO Approval, 1-click Open PO GRN Receipt.
  2. **WhatsApp Intake (Groq AI)**: Paste any lab message, optional `GROQ_API_KEY` (`llama-3.3-70b-versatile`, `temp=0`, `seed=42`, SHA-256 cached) with deterministic fallback, instant Usable SOH check, and **1-click Issue Material** (auto-drafts a PO if `Effective SOH` drops below `Reorder Level`!).
  3. **POs & Approvals**: Approve Draft POs → converts to Open PO & updates `Effective SOH`; Receive GRN → increments `Usable SOH`, clears `EXPIRED` flag, closes PO, and logs `GRN-LIVE-*`.
  4. **Live Inventory & Audit**: Searchable 55-item master table + live transaction log + Demo Reset button.
  5. **Vendor Quotes Comparison**: Full Level 3B normalized ex-GST & landed cost table.

## Next Level
- **Level 5: The bigger picture (one page at most)** — connecting stores, purchase, R&D project tracking, logistics, and partner manufacturing units (Months 1–3 roadmap & risk register).
