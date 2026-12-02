import os
import json
import pandas as pd
from pathlib import Path
from groq_ai_engine import (
    call_groq_json,
    LAB_REQUEST_SYSTEM_PROMPT,
    VENDOR_QUOTE_SYSTEM_PROMPT,
)

EXCEL_PATH = Path("/home/user/nusynthtech/raw/data_pack.xlsx")
OUT_DIR = Path("/home/user/nusynthtech/outputs")

items = pd.read_excel(EXCEL_PATH, sheet_name="Item Master")
soh = pd.read_csv(OUT_DIR / "level2_full_inventory_position.csv")
soh_map = soh.set_index("Item Code").to_dict(orient="index")
item_map = items.set_index("Item Code").to_dict(orient="index")

# ---------------------------------------------------------
# LEVEL 3A: Structured Lab Requests (15 WhatsApp messages -> 18 line items)
# ---------------------------------------------------------
DETERMINISTIC_LAB_REQUESTS = [
    {"msg_id": 1, "time": "28-Nov 09:12", "requester": "Anitha", "item_code": "SOL-001", "item_name": "Dichloromethane", "qty_stock_unit": 2.0, "stock_unit": "L", "project": "RD-101", "needed_by": "2026-11-29", "status": "ACTIVE", "human_check": "Past needed-by date (29-Nov); verify if already issued"},
    {"msg_id": 1, "time": "28-Nov 09:12", "requester": "Anitha", "item_code": "REA-001", "item_name": "Potassium carbonate", "qty_stock_unit": 0.5, "stock_unit": "kg", "project": "RD-101", "needed_by": "2026-11-29", "status": "ACTIVE", "human_check": "Past needed-by date (29-Nov); converted 500 g -> 0.5 kg"},
    {"msg_id": 2, "time": "28-Nov 09:40", "requester": "Rohit", "item_code": "SOL-006", "item_name": "Tetrahydrofuran", "qty_stock_unit": None, "stock_unit": "L", "project": "RD-103", "needed_by": "2026-11-28", "status": "CANCELLED", "human_check": "Cancelled by Msg #15 (got from Mysuru lab); also '1 bottle' pack size unspecified & THF lot L106 expired"},
    {"msg_id": 3, "time": "28-Nov 10:05", "requester": "Farhan", "item_code": "UNCAT-CELITE", "item_name": "Celite 545 (Off-Catalog)", "qty_stock_unit": 5.0, "stock_unit": "kg", "project": "RD-102", "needed_by": None, "status": "NEEDS_CLARIFICATION", "human_check": "Off-catalog item (only 2.5 kg cash-purchase SOH); add to Item Master & raise PO for 2.5+ kg"},
    {"msg_id": 4, "time": "28-Nov 11:30", "requester": "Kavya", "item_code": "CON-001", "item_name": "Nitrile gloves (M), box of 100", "qty_stock_unit": 2.0, "stock_unit": "box", "project": None, "needed_by": None, "status": "ACTIVE", "human_check": "Missing Project code & needed-by date"},
    {"msg_id": 4, "time": "28-Nov 11:30", "requester": "Kavya", "item_code": "CON-002", "item_name": "Nitrile gloves (L), box of 100", "qty_stock_unit": 1.0, "stock_unit": "box", "project": None, "needed_by": None, "status": "ACTIVE", "human_check": "Missing Project code & needed-by date"},
    {"msg_id": 5, "time": "28-Nov 14:22", "requester": "Sneha", "item_code": "SOL-002", "item_name": "Methanol", "qty_stock_unit": None, "stock_unit": "L", "project": "RD-104", "needed_by": None, "status": "NEEDS_CLARIFICATION", "human_check": "Ambiguous 'Same as last week' — Sneha has 0 RD-104 MeOH/EA issues in prior week; confirm exact qty"},
    {"msg_id": 5, "time": "28-Nov 14:22", "requester": "Sneha", "item_code": "SOL-004", "item_name": "Ethyl acetate", "qty_stock_unit": None, "stock_unit": "L", "project": "RD-104", "needed_by": None, "status": "NEEDS_CLARIFICATION", "human_check": "Ambiguous 'Same as last week' — Sneha has 0 RD-104 MeOH/EA issues in prior week; confirm exact qty"},
    {"msg_id": 6, "time": "28-Nov 16:01", "requester": "Farhan", "item_code": "REA-018", "item_name": "Silica gel 60-120 mesh", "qty_stock_unit": 25.0, "stock_unit": "kg", "project": "RD-102", "needed_by": "2026-11-30", "status": "ACTIVE", "human_check": "Hinglish parsed; SOH is -3.0 kg (disputed T00988 26 kg) — verify physical stock before issuing/ordering"},
    {"msg_id": 7, "time": "29-Nov 08:55", "requester": "Anitha", "item_code": "REA-013", "item_name": "Palladium on carbon 10%", "qty_stock_unit": 50.0, "stock_unit": "g", "project": "RD-101", "needed_by": "2026-12-03", "status": "ACTIVE", "human_check": "CRITICAL: Only lot L128 expired 05-Nov (0 g usable); V08 actual lead time is 18.5d — cannot meet 3-Dec!"},
    {"msg_id": 8, "time": "29-Nov 09:10", "requester": "Rohit", "item_code": "SOL-001", "item_name": "Dichloromethane", "qty_stock_unit": 2.0, "stock_unit": "L", "project": "RD-101", "needed_by": "2026-11-29", "status": "DUPLICATE", "human_check": "Duplicate of Msg #1 (Anitha's RD-101 request: 2 L DCM/MDC)"},
    {"msg_id": 8, "time": "29-Nov 09:10", "requester": "Rohit", "item_code": "REA-001", "item_name": "Potassium carbonate", "qty_stock_unit": 0.5, "stock_unit": "kg", "project": "RD-101", "needed_by": "2026-11-29", "status": "DUPLICATE", "human_check": "Duplicate of Msg #1 (Anitha's RD-101 request: 0.5 kg K2CO3)"},
    {"msg_id": 9, "time": "29-Nov 10:45", "requester": "Kavya", "item_code": "SOL-009", "item_name": "Acetonitrile (HPLC)", "qty_stock_unit": 4.0, "stock_unit": "L", "project": None, "needed_by": None, "status": "ACTIVE", "human_check": "Missing Project code & needed-by date"},
    {"msg_id": 10, "time": "29-Nov 12:30", "requester": "Rohit", "item_code": "REA-010", "item_name": "Thionyl chloride", "qty_stock_unit": 1.0, "stock_unit": "L", "project": "RD-103", "needed_by": "2026-12-02", "status": "ACTIVE", "human_check": ""},
    {"msg_id": 11, "time": "29-Nov 15:15", "requester": "Sneha", "item_code": "CON-003", "item_name": "TLC plates silica F254, pack of 20", "qty_stock_unit": 2.0, "stock_unit": "pack", "project": None, "needed_by": None, "status": "ACTIVE", "human_check": "STOCK DISCREPANCY: Lab says 'TLC plates over' but Book SOH = 4 packs! Physical count needed; order 10 packs (Reorder Qty)"},
    {"msg_id": 12, "time": "30-Nov 09:05", "requester": "Kavya", "item_code": "UNCAT-CDCL3", "item_name": "CDCl3 (Off-Catalog)", "qty_stock_unit": None, "stock_unit": "g", "project": None, "needed_by": None, "status": "NEEDS_CLARIFICATION", "human_check": "Off-catalog item (40 g cash-purchase SOH); '10 g ampoules' missing count of ampoules & Project code"},
    {"msg_id": 13, "time": "30-Nov 10:20", "requester": "Sneha", "item_code": "SOL-005", "item_name": "Toluene", "qty_stock_unit": 20.0, "stock_unit": "L", "project": "RD-104", "needed_by": "2026-12-10", "status": "ACTIVE", "human_check": "Confirm 'next Thursday' = 10-Dec (or 3-Dec); 20 L issue will drop SOH below 20 L Reorder Level"},
    {"msg_id": 14, "time": "30-Nov 11:48", "requester": "Farhan", "item_code": "REA-020", "item_name": "Hydrazine hydrate 80%", "qty_stock_unit": 0.5, "stock_unit": "L", "project": "RD-102", "needed_by": None, "status": "ACTIVE", "human_check": "CRITICAL: Only lot L135 expired 20-Nov (0 L usable); converted 500 mL -> 0.5 L; awaiting PO delivery"},
    {"msg_id": 15, "time": "30-Nov 17:30", "requester": "Rohit", "item_code": "SOL-006", "item_name": "Tetrahydrofuran", "qty_stock_unit": 0.0, "stock_unit": "L", "project": "RD-103", "needed_by": None, "status": "CANCELLED", "human_check": "Cancellation notice for Msg #2"},
]

# Enrich with stock check
for r in DETERMINISTIC_LAB_REQUESTS:
    code = r["item_code"]
    if code in soh_map:
        usable = soh_map[code]["Usable_SOH"]
        r["usable_soh"] = usable
        if r["status"] == "ACTIVE" and r["qty_stock_unit"] is not None:
            r["can_fulfill_now"] = "YES" if usable >= r["qty_stock_unit"] else "NO (SHORTAGE)"
        else:
            r["can_fulfill_now"] = "N/A"
    else:
        r["usable_soh"] = None
        r["can_fulfill_now"] = "OFF-CATALOG"

req_df = pd.DataFrame(DETERMINISTIC_LAB_REQUESTS)
req_df.to_csv(OUT_DIR / "level3_lab_requests_parsed.csv", index=False)

# ---------------------------------------------------------
# LEVEL 3B: Normalized Vendor Quotes Comparison (Q1 - Q4)
# ---------------------------------------------------------
RAW_QUOTES = [
    # Q1: Sai Chem Traders (V01) - ex-GST, 2.5 L bottles, freight Rs 600 (<25k), 3d stated, 100% Advance
    ("Q1", "V01", "Sai Chem Traders", "SOL-002", 82.0, 1.0, "L", False, "2.5 L bottle", "None (MOV 10k)", 600.0, 25000.0, 3, "100% Advance"),
    ("Q1", "V01", "Sai Chem Traders", "SOL-001", 118.0, 1.0, "L", False, "2.5 L bottle", "None (MOV 10k)", 600.0, 25000.0, 3, "100% Advance"),
    ("Q1", "V01", "Sai Chem Traders", "SOL-004", 105.0, 1.0, "L", False, "2.5 L bottle", "None (MOV 10k)", 600.0, 25000.0, 3, "100% Advance"),
    ("Q1", "V01", "Sai Chem Traders", "SOL-005", 96.0, 1.0, "L", False, "2.5 L bottle", "None (MOV 10k)", 600.0, 25000.0, 3, "100% Advance"),
    # Q2: Omkar Solvents (V06) - incl-GST, Rs/kg, 200 L drum MOQ, freight Rs 2500/trip, 7d, 30d credit
    ("Q2", "V06", "Omkar Solvents Pvt Ltd", "SOL-002", 68.0, 1.0, "kg", True, "200 L drum", "200 L (1 drum)", 2500.0, 9999999.0, 7, "30 days credit"),
    ("Q2", "V06", "Omkar Solvents Pvt Ltd", "SOL-001", 95.0, 1.0, "kg", True, "200 L drum", "200 L (1 drum)", 2500.0, 9999999.0, 7, "30 days credit"),
    ("Q2", "V06", "Omkar Solvents Pvt Ltd", "SOL-005", 80.0, 1.0, "kg", True, "200 L drum", "200 L (1 drum)", 2500.0, 9999999.0, 7, "30 days credit"),
    ("Q2", "V06", "Omkar Solvents Pvt Ltd", "SOL-008", 74.0, 1.0, "kg", True, "200 L drum", "200 L (1 drum)", 2500.0, 9999999.0, 7, "30 days credit"),
    # Q3: Labmart India (V07) - incl-GST, Rs per 2.5 L bottle, free delivery > Rs 2000, 1-2d, Advance
    ("Q3", "V07", "Labmart India", "SOL-002", 290.0, 2.5, "L", True, "2.5 L bottle", "None (free >2k)", 0.0, 2000.0, 1, "Advance"),
    ("Q3", "V07", "Labmart India", "SOL-001", 410.0, 2.5, "L", True, "2.5 L bottle", "None (free >2k)", 0.0, 2000.0, 1, "Advance"),
    ("Q3", "V07", "Labmart India", "SOL-004", 350.0, 2.5, "L", True, "2.5 L bottle", "None (free >2k)", 0.0, 2000.0, 1, "Advance"),
    ("Q3", "V07", "Labmart India", "SOL-009", 1650.0, 2.5, "L", True, "2.5 L bottle", "None (free >2k)", 0.0, 2000.0, 1, "Advance"),
    ("Q3", "V07", "Labmart India", "SOL-006", 820.0, 2.5, "L", True, "2.5 L bottle", "None (free >2k)", 0.0, 2000.0, 1, "Advance"),
    # Q4: Rasayan Industrial Chemicals (V03) - ex-GST, Rs per 25 kg bag, ex-works Hyd (freight at actuals), 7-10d, 30d credit
    ("Q4", "V03", "Rasayan Industrial Chemicals", "REA-001", 4625.0, 25.0, "kg", False, "25 kg bag", "25 kg (1 bag)", None, None, 8, "30 days credit"),
    ("Q4", "V03", "Rasayan Industrial Chemicals", "REA-006", 2375.0, 25.0, "kg", False, "25 kg bag", "25 kg (1 bag)", None, None, 8, "30 days credit"),
    ("Q4", "V03", "Rasayan Industrial Chemicals", "REA-002", 3050.0, 25.0, "kg", False, "25 kg bag", "25 kg (1 bag)", None, None, 8, "30 days credit"),
]

q_rows = []
for qid, vcode, vname, icode, raw_p, basis_q, basis_u, gst_inc, pack, moq, freight, free_thr, lt, pay in RAW_QUOTES:
    meta = item_map[icode]
    stock_u = meta["Stock Unit"]
    density = meta["Density (g/mL)"]
    last_p = float(meta["Last Price (Rs per stock unit, ex-GST)"])
    
    # Step 1: price per basis_u ex-GST
    p_per_basis_ex = (raw_p / 1.18) / basis_q if gst_inc else raw_p / basis_q
    # Step 2: convert to stock_unit
    if basis_u == stock_u:
        rate_ex_gst = p_per_basis_ex
    elif basis_u == "kg" and stock_u == "L":
        rate_ex_gst = p_per_basis_ex * float(density)
    else:
        raise ValueError(f"Unhandled unit {basis_u} -> {stock_u}")
    
    rate_incl_gst = rate_ex_gst * 1.18
    # Effective landed cost per unit for standard order (200 L for Q2 drum, Reorder Qty for others)
    std_qty = 200.0 if qid == "Q2" else float(meta["Reorder Qty"])
    order_val = rate_ex_gst * std_qty
    freight_per_unit = 0.0
    if freight is not None:
        if free_thr is None or order_val < free_thr:
            freight_per_unit = freight / std_qty
    landed_ex_gst = rate_ex_gst + freight_per_unit
    
    q_rows.append({
        "Item Code": icode,
        "Item Name": meta["Item Name"],
        "Stock Unit": stock_u,
        "Quote": qid,
        "Vendor": vname,
        "Raw Quote": f"Rs {raw_p:g}/{basis_q:g} {basis_u} ({'incl' if gst_inc else 'ex'}-GST)",
        "Rate_Ex_GST": round(rate_ex_gst, 2),
        "Rate_Incl_GST": round(rate_incl_gst, 2),
        "Landed_Ex_GST_StdOrder": round(landed_ex_gst, 2),
        "Last_Price_Ex_GST": last_p,
        "Vs_Last_Price_Pct": round((rate_ex_gst - last_p) / last_p * 100, 1),
        "MOQ_Pack": f"{pack} | {moq}",
        "Lead_Time_Days": lt,
        "Payment": pay,
    })

q_df = pd.DataFrame(q_rows).sort_values(["Item Code", "Rate_Ex_GST"])
q_df.to_csv(OUT_DIR / "level3_vendor_quotes_comparison.csv", index=False)

print("=== LEVEL 3A: PARSED LAB REQUESTS SUMMARY ===")
print(req_df[["msg_id", "requester", "item_code", "qty_stock_unit", "stock_unit", "project", "needed_by", "status", "can_fulfill_now"]].to_string(index=False))

print("\n=== LEVEL 3B: NORMALIZED VENDOR QUOTES COMPARISON (Rs / Stock Unit, ex-GST) ===")
print(q_df[["Item Code", "Item Name", "Quote", "Vendor", "Rate_Ex_GST", "Landed_Ex_GST_StdOrder", "Last_Price_Ex_GST", "Vs_Last_Price_Pct", "MOQ_Pack", "Payment"]].to_string(index=False))
