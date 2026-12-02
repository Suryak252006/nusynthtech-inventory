import pandas as pd
import numpy as np
import json
from pathlib import Path

EXCEL_PATH = Path("/home/user/nusynthtech/raw/data_pack.xlsx")
OUT_DIR = Path("/home/user/nusynthtech/outputs")
OUT_DIR.mkdir(parents=True, exist_ok=True)

TODAY = pd.Timestamp("2026-12-01")

# Load sheets
items = pd.read_excel(EXCEL_PATH, sheet_name="Item Master")
vendors = pd.read_excel(EXCEL_PATH, sheet_name="Vendor Master")
ledger = pd.read_excel(EXCEL_PATH, sheet_name="Stock Ledger")
pos = pd.read_excel(EXCEL_PATH, sheet_name="PO Register")

print("=== SHAPE SUMMARY ===")
print(f"Item Master:   {items.shape}")
print(f"Vendor Master: {vendors.shape}")
print(f"Stock Ledger:  {ledger.shape}")
print(f"PO Register:   {pos.shape}")

# Clean whitespace
for df in [items, vendors, ledger, pos]:
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)

ledger["Date"] = pd.to_datetime(ledger["Date"])
ledger["Expiry"] = pd.to_datetime(ledger["Expiry"], errors="coerce")
pos["PO Date"] = pd.to_datetime(pos["PO Date"])
pos["Expected Date"] = pd.to_datetime(pos["Expected Date"])

# 1. Check all unique (Item Code, Item Name (as entered)) pairs in Stock Ledger
print("\n=== UNIQUE NAMES WITH MISSING ITEM CODE ===")
missing_code = ledger[ledger["Item Code"].isna()]
print(f"Total rows with missing Item Code: {len(missing_code)} (GRN: {(missing_code['Type']=='GRN').sum()}, ISSUE: {(missing_code['Type']=='ISSUE').sum()})")
print(missing_code["Item Name (as entered)"].value_counts().to_string())

# Build canonical name -> code map from Item Master + verified aliases
name_to_code = {row["Item Name"].lower(): row["Item Code"] for _, row in items.iterrows()}

# Also check all existing non-null (Item Code, Item Name) mappings in ledger to discover aliases
existing_aliases = ledger.dropna(subset=["Item Code"]).groupby(["Item Name (as entered)", "Item Code"]).size().reset_index(name="cnt")
for _, r in existing_aliases.iterrows():
    nm = r["Item Name (as entered)"].lower()
    if nm not in name_to_code:
        name_to_code[nm] = r["Item Code"]

# Explicit verified chemical/consumable aliases for any remaining missing codes
manual_aliases = {
    "dcm": "SOL-001",
    "mdc": "SOL-001",
    "methylene chloride": "SOL-001",
    "meoh": "SOL-002",
    "methyl alcohol": "SOL-002",
    "ethanol": "SOL-003",
    "etoac": "SOL-004",
    "ea": "SOL-004",
    "toluol": "SOL-005",
    "thf": "SOL-006",
    "hexane": "SOL-008",
    "hexanes": "SOL-008",
    "acn": "SOL-009",
    "acetonitrile": "SOL-009",
    "dmf": "SOL-010",
    "dmso": "SOL-011",
    "ipa": "SOL-012",
    "2-propanol": "SOL-012",
    "chcl3": "SOL-013",
    "mtbe": "SOL-014",
    "dioxane": "SOL-015",
    "k2co3": "REA-001",
    "pot. carbonate": "REA-001",
    "naoh": "REA-002",
    "caustic soda": "REA-002",
    "nahco3": "REA-003",
    "soda bicarb": "REA-003",
    "hcl": "REA-004",
    "conc. hcl": "REA-004",
    "h2so4": "REA-005",
    "na2so4": "REA-006",
    "sodium sulfate": "REA-006",
    "et3n": "REA-007",
    "tea": "REA-007",
    "nabh4": "REA-008",
    "pocl3": "REA-009",
    "socl2": "REA-010",
    "ac2o": "REA-011",
    "acoh": "REA-012",
    "acetic acid": "REA-012",
    "pd/c": "REA-013",
    "pd-c 10%": "REA-013",
    "nbs": "REA-014",
    "naome": "REA-015",
    "nh4cl": "REA-016",
    "mgso4": "REA-017",
    "silica": "REA-018",
    "silica gel": "REA-018",
    "charcoal": "REA-019",
    "p-chlorobenzaldehyde": "KSM-002",
    "dem": "KSM-003",
    "m-nitrotoluene": "KSM-004",
    "br2": "KSM-005",
    "nitrile gloves m": "CON-001",
    "gloves nitrile medium": "CON-001",
    "gloves nitrile large": "CON-002",
    "tlc": "CON-003",
    "tlc plates": "CON-003",
    "whatman 1": "CON-004",
    "nmr tubes": "CON-010",
    "hplc vials": "CON-011",
    "al foil": "CON-012",
    "foil": "CON-012",
    "parafilm": "CON-013",
    "tissue": "CON-014",
    "kimwipes": "CON-014",
    "weighing boats": "CON-015",
}
name_to_code.update(manual_aliases)

# Off-catalog items
off_catalog_map = {
    "celite 545": "UNCAT-CELITE",
    "celite": "UNCAT-CELITE",
    "molecular sieves 4a": "UNCAT-MOLSIEVES",
    "mol sieves 4a": "UNCAT-MOLSIEVES",
    "cdcl3 (deuterated chloroform)": "UNCAT-CDCL3",
    "cdcl3": "UNCAT-CDCL3",
}

def resolve_code(row):
    if pd.notna(row["Item Code"]) and str(row["Item Code"]).strip() != "":
        return str(row["Item Code"]).strip(), "original"
    nm = str(row["Item Name (as entered)"]).strip().lower()
    if nm in name_to_code:
        return name_to_code[nm], "mapped_alias"
    if nm in off_catalog_map:
        return off_catalog_map[nm], "off_catalog"
    return "UNKNOWN", "unresolved"

res = ledger.apply(resolve_code, axis=1)
ledger["Clean_Item_Code"] = [r[0] for r in res]
ledger["Code_Resolution"] = [r[1] for r in res]

print("\n=== CODE RESOLUTION SUMMARY ===")
print(ledger["Code_Resolution"].value_counts().to_string())
unresolved = ledger[ledger["Code_Resolution"] == "unresolved"]
if len(unresolved) > 0:
    print("UNRESOLVED ROWS:", unresolved[["Txn ID", "Item Name (as entered)"]])

# 2. Check Duplicate GRNs
grns = ledger[ledger["Type"] == "GRN"].copy()
dup_mask = grns.duplicated(subset=["Date", "Clean_Item_Code", "Qty", "Lot No", "Ref (GRN / PO)"], keep="first")
dup_grns = grns[dup_mask]
print(f"\n=== DUPLICATE GRNs ({len(dup_grns)}) ===")
print(dup_grns[["Txn ID", "Date", "Clean_Item_Code", "Item Name (as entered)", "Qty", "Unit", "Lot No", "Ref (GRN / PO)", "Entered By"]].to_string())

# Mark duplicates in ledger
ledger["Is_Duplicate_GRN"] = ledger["Txn ID"].isin(dup_grns["Txn ID"])

# 3. Cross-check GRN Qty & Unit vs PO Register
item_meta = items.set_index("Item Code").to_dict(orient="index")
po_map = pos.set_index("PO No").to_dict(orient="index")

print("\n=== GRN vs PO RECONCILIATION ===")
grn_anomalies = []
for idx, row in ledger[(ledger["Type"] == "GRN") & (~ledger["Is_Duplicate_GRN"])].iterrows():
    ref = str(row["Ref (GRN / PO)"]) if pd.notna(row["Ref (GRN / PO)"]) else ""
    code = row["Clean_Item_Code"]
    if "PO-" in ref:
        po_no = ref.split("/")[-1].strip()
        po = po_map.get(po_no)
        if po:
            if float(row["Qty"]) != float(po["Received Qty"]) or str(row["Unit"]) != str(po["Unit"]):
                grn_anomalies.append({
                    "Txn ID": row["Txn ID"],
                    "PO No": po_no,
                    "Item Code": code,
                    "Ledger Qty": row["Qty"],
                    "Ledger Unit": row["Unit"],
                    "PO Recv Qty": po["Received Qty"],
                    "PO Unit": po["Unit"],
                    "Density": item_meta[code]["Density (g/mL)"] if code in item_meta else None
                })
print(pd.DataFrame(grn_anomalies).to_string())

# 4. Unit conversion & Qty cleaning
def clean_qty(row):
    code = row["Clean_Item_Code"]
    qty = float(row["Qty"])
    unit = str(row["Unit"]).strip()
    txn = row["Txn ID"]
    
    # Skip duplicate GRN
    if row["Is_Duplicate_GRN"]:
        return 0.0, "excluded_duplicate_grn"
    
    # Off-catalog
    if code not in item_meta:
        return qty, "off_catalog_as_is"
    
    master_unit = str(item_meta[code]["Stock Unit"]).strip()
    density = item_meta[code]["Density (g/mL)"]
    
    # Known 10x typo on T00365 (PO-26-019 = 50 L)
    if txn == "T00365":
        return 50.0, "corrected_10x_typo_per_PO-26-019"
    
    if unit == master_unit:
        return qty, "exact_unit"
    if unit == "mL" and master_unit == "L":
        return qty / 1000.0, "converted_mL_to_L"
    if unit == "g" and master_unit == "kg":
        return qty / 1000.0, "converted_g_to_kg"
    if unit == "kg" and master_unit == "L" and pd.notna(density):
        return round(qty / float(density), 4), f"converted_kg_to_L_via_density_{density}"
    return qty, f"UNHANDLED_UNIT_{unit}_to_{master_unit}"

cq = ledger.apply(clean_qty, axis=1)
ledger["Clean_Qty"] = [c[0] for c in cq]
ledger["Qty_Note"] = [c[1] for c in cq]

print("\n=== UNIT / QTY CONVERSION SUMMARY ===")
print(ledger["Qty_Note"].value_counts().to_string())

# Signed qty
def signed_qty(row):
    t = row["Type"]
    q = row["Clean_Qty"]
    if t in ("OPENING", "GRN", "RETURN"):
        return q
    elif t == "ISSUE":
        return -q
    elif t == "ADJUST":
        return q  # already signed (-2)
    else:
        raise ValueError(f"Unknown type: {t}")

ledger["Signed_Qty"] = ledger.apply(signed_qty, axis=1)

# 5. Check Project code messiness
print("\n=== PROJECT CODE VARIATIONS (ISSUE / RETURN) ===")
print(ledger[ledger["Type"].isin(["ISSUE", "RETURN"])]["Project"].fillna("<BLANK>").value_counts().to_string())

# 6. Check Expiry status as of 1-Dec-2026
print("\n=== EXPIRED LOTS AS OF 1-DEC-2026 ===")
lots = ledger[ledger["Type"].isin(["OPENING", "GRN"]) & (~ledger["Is_Duplicate_GRN"])].copy()
expired_lots = lots[lots["Expiry"].notna() & (lots["Expiry"] < TODAY)]
print(expired_lots[["Txn ID", "Date", "Type", "Clean_Item_Code", "Item Name (as entered)", "Clean_Qty", "Lot No", "Expiry"]].to_string())

# Check if any expired item received a fresh GRN
expired_codes = set(expired_lots["Clean_Item_Code"])
fresh_grns_for_expired = lots[(lots["Clean_Item_Code"].isin(expired_codes)) & (lots["Type"] == "GRN")]
print(f"\nFresh GRNs for expired items: {len(fresh_grns_for_expired)}")

# 7. Compute Stock on Hand for all 55 Item Master items
stock_summary = []
for _, item in items.iterrows():
    code = item["Item Code"]
    sub = ledger[ledger["Clean_Item_Code"] == code]
    opening = sub[sub["Type"] == "OPENING"]["Signed_Qty"].sum()
    grn = sub[sub["Type"] == "GRN"]["Signed_Qty"].sum()
    ret = sub[sub["Type"] == "RETURN"]["Signed_Qty"].sum()
    iss = sub[sub["Type"] == "ISSUE"]["Signed_Qty"].sum()  # negative
    adj = sub[sub["Type"] == "ADJUST"]["Signed_Qty"].sum()
    book_soh = round(opening + grn + ret + iss + adj, 4)
    
    # Check if all stock is expired (only opening lot exists and it is expired)
    is_expired = code in expired_codes and len(fresh_grns_for_expired[fresh_grns_for_expired["Clean_Item_Code"] == code]) == 0
    usable_soh = 0.0 if is_expired else book_soh
    
    reorder_lvl = float(item["Reorder Level"])
    below_book = book_soh < reorder_lvl
    below_usable = usable_soh < reorder_lvl
    
    stock_summary.append({
        "Item Code": code,
        "Item Name": item["Item Name"],
        "Category": item["Category"],
        "Unit": item["Stock Unit"],
        "Opening": round(opening, 3),
        "GRN": round(grn, 3),
        "Returns": round(ret, 3),
        "Issues": round(-iss, 3),
        "Adjust": round(adj, 3),
        "Book_SOH": round(book_soh, 3),
        "Expired_Flag": "EXPIRED" if is_expired else "OK",
        "Usable_SOH": round(usable_soh, 3),
        "Reorder_Level": reorder_lvl,
        "Reorder_Qty": float(item["Reorder Qty"]),
        "Below_Reorder_Book": below_book,
        "Below_Reorder_Usable": below_usable,
        "Preferred_Vendor": item["Preferred Vendor"],
        "Last_Price": float(item["Last Price (Rs per stock unit, ex-GST)"]),
    })

soh_df = pd.DataFrame(stock_summary)
soh_df.to_csv(OUT_DIR / "level1_stock_on_hand.csv", index=False)
ledger.to_csv(OUT_DIR / "level1_cleaned_ledger.csv", index=False)

print("\n=== ITEMS BELOW REORDER LEVEL (BOOK SOH < REORDER LEVEL) ===")
b_book = soh_df[soh_df["Below_Reorder_Book"]][["Item Code", "Item Name", "Unit", "Book_SOH", "Reorder_Level", "Usable_SOH", "Expired_Flag"]]
print(b_book.to_string(index=False))
print(f"Count (Book SOH < Reorder Level): {len(b_book)}")

print("\n=== ADDITIONAL ITEMS BELOW REORDER LEVEL WHEN EXCLUDING EXPIRED STOCK ===")
b_exp = soh_df[(~soh_df["Below_Reorder_Book"]) & (soh_df["Below_Reorder_Usable"])][["Item Code", "Item Name", "Unit", "Book_SOH", "Reorder_Level", "Usable_SOH", "Expired_Flag"]]
print(b_exp.to_string(index=False))
print(f"Total Count (Usable SOH < Reorder Level): {soh_df['Below_Reorder_Usable'].sum()}")

# Check items AT reorder level (SOH == Reorder Level)
at_rl = soh_df[soh_df["Usable_SOH"] == soh_df["Reorder_Level"]][["Item Code", "Item Name", "Unit", "Usable_SOH", "Reorder_Level"]]
print(f"\n=== ITEMS EXACTLY AT REORDER LEVEL ({len(at_rl)}) ===")
if len(at_rl) > 0:
    print(at_rl.to_string(index=False))

# Check off-catalog items SOH
print("\n=== OFF-CATALOG ITEMS SOH ===")
for oc_code in ["UNCAT-CELITE", "UNCAT-MOLSIEVES", "UNCAT-CDCL3"]:
    sub = ledger[ledger["Clean_Item_Code"] == oc_code]
    print(f"{oc_code}: GRN={sub[sub['Type']=='GRN']['Signed_Qty'].sum()}, ISSUE={-sub[sub['Type']=='ISSUE']['Signed_Qty'].sum()}, SOH={sub['Signed_Qty'].sum()}")

# Check REA-018 sensitivity (T00988 = 26 kg vs 2.6 kg)
rea18 = soh_df[soh_df["Item Code"] == "REA-018"].iloc[0]
print(f"\n=== REA-018 (Silica gel) SENSITIVITY ===")
print(f"With T00988 = 26.0 kg: Book_SOH = {rea18['Book_SOH']} kg (Reorder Level = {rea18['Reorder_Level']} kg)")
print(f"If   T00988 =  2.6 kg: Book_SOH = {round(rea18['Book_SOH'] + 23.4, 3)} kg (Reorder Level = {rea18['Reorder_Level']} kg)")
