# NuSynthTech — Data Audit Report, Assumptions & Questions

> **Historical snapshot:** This report describes a previously supplied sample dataset, not the current Supabase database. The live application does not load this report or its assumptions as operational data. Use the database-backed dashboard and CSV export for current values.

**Dataset Audited:** 6 months (`01-Jun-2026` to `30-Nov-2026`), Reference Date: `01-Dec-2026`  
**Scope:** 55 Item Master SKUs · 10 Vendors · 1,002 Stock Ledger rows · 68 PO Register rows · 15 Lab Requests · 4 Vendor Quotes

---

## 1. Data Problems Found & Actions Taken (Full Audit Trail)

| # | Issue Category | Exact Rows / Records Found | Action Taken (Transparent, Never Silent) |
|---|---|---|---|
| 1 | **Missing Item Codes (172 rows)** | 165 rows used informal aliases (`DCM`, `MDC`, `EtOAc`, `MeOH`, `K2CO3`, `Toluol`, `NaBH4`, etc.); 7 rows were **off-catalog** (`Celite 545`, `Molecular sieves 4A`, `CDCl3`). | Mapped 165 rows deterministically to `Item Master` codes (logged in `level1_cleaned_ledger.csv`). Flagged 7 off-catalog rows separately (`UNCAT-CELITE` 2.5 kg, `UNCAT-MOLSIEVES` 0.75 kg, `UNCAT-CDCL3` 40 g) so they never pollute the 55-SKU master. |
| 2 | **Duplicate GRN Entries (4 rows)** | `T00176` (= `T00175`), `T00177` (= `T00174`), `T00619` (= `T00618`), `T00637` (= `T00636`) — identical PO, item, qty, lot, and date. | Excluded from SOH calculation and flagged `EXCLUDED_DUPLICATE_GRN` in the cleaned ledger. |
| 3 | **10× Quantity Typo (1 row)** | `T00365` (`PO-26-026`, `SOL-002` Methanol): logged as `500 L` against a `50 L` PO. | Corrected to `50 L` (matching `PO-26-026`) and flagged `CORRECTED_10X_TYPO`. |
| 4 | **Weight-vs-Volume Unit Mismatch (3 GRNs)** | `T00184` (DCM in kg), `T00366` (Toluene in kg), `T00638` (Acetone in kg) — stocked in `L`. | Converted using `Item Master` density (`L = kg / density`): `50.076 L`, `50.058 L`, `50.000 L`. |
| 5 | **Sub-Unit Issues (99 rows)** | `74` issues in `g` for `kg`-stocked items; `25` issues in `mL` for `L`-stocked items. | Normalized deterministically (`÷ 1000`) to match `Item Master` unit. |
| 6 | **Negative Book Balance (1 item)** | `REA-018` Silica gel 60–120 mesh = **`-3.0 kg`** on `1-Dec-2026`, driven by `T00988` (`26 kg` issue — likely a `2.6 kg` typo). | Kept `-3.0 kg` visible (never floored silently); flagged for **mandatory physical count** before releasing the 25 kg Draft PO. |
| 7 | **Expired Opening Lots (4 items, ₹75,592)** | `SOL-006` THF (25 L, exp `15-Oct`, peroxide former), `REA-008` NaBH4 (2.15 kg, exp `30-Sep`), `REA-013` Pd/C 10% (65 g, exp `05-Nov`), `REA-020` Hydrazine hydrate (4.8 L, exp `20-Nov`) — 0 fresh GRNs. | Separated **Book SOH** from **Usable SOH (forced to 0)** and triggered replacement Draft POs. |
| 8 | **Physical vs. Book Discrepancy** | `CON-003` TLC plates: Book SOH = `4 boxes` (at RL), but `Lab Req #11` reports **0 boxes on shelf**. | Flagged for cycle count & reconciliation. |
| 9 | **Vendor Lead-Time Reality Gap** | `V08 Vedant`: stated `12d` vs. actual **`18.5d`** (max `19d`); `V01 Sai Chem`: stated `3d` vs. actual **`7.2d`**; `V05`: stated `10d` vs. actual **`14.0d`**. | Highlighted realistic ETA in Level 2 & flagged that `REA-013` (Pd/C) will miss `Lab Req #7`'s `03-Dec` deadline. |
| 10 | **Overdue Open POs & Rate Spike** | `PO-26-067` (Acetone, 14d overdue), `PO-26-068` (Gloves, 8d overdue, 10/20 pending), `PO-26-066` (Methanol, 2d overdue, rate spiked to `₹98/L` vs `₹82/L`). | Netted open POs to prevent duplicate ordering; flagged `PO-26-066` rate variance for Purchasing. |
| 11 | **Ambiguous / Duplicate / Cancelled Lab Requests** | `#8` duplicates `#1`; `#2`/`#15` cancelled; `#5` (Sneha: *"same as last week"*) has **0 Nov RD-104 MeOH/EA issues**; `#3` (Celite) & `#12` (CDCl3) off-catalog; `"2 tins acetone"` ambiguous (`5 L` vs `20 L`). | Preserved original text, flagged every exception for human review, and added inline Pack-Size & Project gates in Level 4. |

---

## 2. Questions We Would Ask NuSynthTech
1. **Silica Gel (`REA-018`) & `T00988`:** Was `26 kg` a decimal typo for `2.6 kg`? (If yes, true stock is `20.4 kg` and no PO is needed.)
2. **Expired Lots (₹75,592):** Should `SOL-006` (THF), `REA-008` (NaBH4), `REA-013` (Pd/C), and `REA-020` (Hydrazine) be scrapped immediately or sent for QC re-certification?
3. **Off-Catalog Items (`Celite 545`, `Mol Sieves 4A`, `CDCl3`):** Should these be formally added to `Item Master` with reorder levels and preferred vendors?
4. **MOV Failures (`V02` -₹500, `V03` -₹13,100):** Can we hold `REA-009` POCl3 (164 days of cover left) to bundle with other `V03` reagents, and add 1 consumable pack to `V02` to clear MOV?
5. **Bulk Drum Quote (`Q2 Omkar` 200 L drums):** Does Mysuru lab have hazmat storage & grounding capacity for 200 L drums to capture the 36–53% solvent savings?
