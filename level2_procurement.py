import pandas as pd
import numpy as np
from pathlib import Path

EXCEL_PATH = Path("/home/user/nusynthtech/raw/data_pack.xlsx")
OUT_DIR = Path("/home/user/nusynthtech/outputs")
TODAY = pd.Timestamp("2026-12-01")

items = pd.read_excel(EXCEL_PATH, sheet_name="Item Master")
vendors = pd.read_excel(EXCEL_PATH, sheet_name="Vendor Master")
pos = pd.read_excel(EXCEL_PATH, sheet_name="PO Register")
soh = pd.read_csv(OUT_DIR / "level1_stock_on_hand.csv")
ledger = pd.read_csv(OUT_DIR / "level1_cleaned_ledger.csv")

for df in [items, vendors, pos]:
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)

pos["PO Date"] = pd.to_datetime(pos["PO Date"])
pos["Expected Date"] = pd.to_datetime(pos["Expected Date"])
ledger["Date"] = pd.to_datetime(ledger["Date"])

# Normalize vendor names in PO Register
vendor_alias = {
    "Sai Chem": "V01",
    "Sai Chem Traders": "V01",
    "Deccan Lab": "V02",
    "Deccan Lab Supplies": "V02",
    "Rasayan Ind. Chem": "V03",
    "Rasayan Industrial Chemicals": "V03",
    "Krishna Scientific Co.": "V04",
    "Mehta Fine Chemicals": "V05",
    "Omkar Solvents": "V06",
    "Omkar Solvents Pvt Ltd": "V06",
    "Labmart India": "V07",
    "Vedant Specialty Chem": "V08",
    "Southern Safety Products": "V09",
    "Prime Reagents LLP": "V10",
}
pos["Vendor Code"] = pos["Vendor"].map(vendor_alias)

# 1. Calculate actual vendor lead times (GRN Date - PO Date)
grn_dates = ledger[(ledger["Type"] == "GRN") & (~ledger["Is_Duplicate_GRN"])].copy()
grn_dates["PO No"] = grn_dates["Ref (GRN / PO)"].apply(lambda x: str(x).split("/")[-1].strip() if pd.notna(x) and "PO-" in str(x) else None)
grn_first = grn_dates.dropna(subset=["PO No"]).groupby("PO No")["Date"].min().reset_index().rename(columns={"Date": "GRN Date"})
pos_lt = pos.merge(grn_first, on="PO No", how="left")
pos_lt["Actual_LT_Days"] = (pos_lt["GRN Date"] - pos_lt["PO Date"]).dt.days

lt_summary = pos_lt.dropna(subset=["Actual_LT_Days"]).groupby("Vendor Code")["Actual_LT_Days"].agg(["count", "mean", "max"]).reset_index()
lt_summary = vendors[["Vendor Code", "Vendor Name", "Stated Lead Time (days)", "Payment Terms", "Min Order Value (Rs)"]].merge(lt_summary, on="Vendor Code", how="left")
print("=== VENDOR LEAD TIME PERFORMANCE (STATED vs ACTUAL) ===")
print(lt_summary.to_string(index=False))

# 2. Open POs as of 1-Dec-2026
open_pos = pos[pos["Status"] != "Closed"].copy()
open_pos["Pending_Qty"] = open_pos["Qty"] - open_pos["Received Qty"]
open_pos["Days_Overdue"] = (TODAY - open_pos["Expected Date"]).dt.days
print("\n=== OPEN / PARTIALLY RECEIVED POs AS OF 1-DEC-2026 ===")
print(open_pos[["PO No", "PO Date", "Vendor Code", "Vendor", "Item Code", "Item Name", "Qty", "Received Qty", "Pending_Qty", "Unit", "Rate (Rs/unit, ex-GST)", "Expected Date", "Days_Overdue", "Status"]].to_string(index=False))

# 3. Compute 6-month burn rate (183 days: Jun 1 to Nov 30, 2026)
issues = ledger[ledger["Type"] == "ISSUE"].copy()
# Exclude T00988 outlier when computing normal daily burn for REA-018, or show both
burn = issues.groupby("Clean_Item_Code")["Clean_Qty"].sum().reset_index().rename(columns={"Clean_Item_Code": "Item Code", "Clean_Qty": "Total_Issued_6M"})
burn["Daily_Burn"] = burn["Total_Issued_6M"] / 183.0
burn["Monthly_Burn"] = burn["Total_Issued_6M"] / 6.0

# Merge open PO pending qty & burn rate into SOH
open_by_item = open_pos.groupby("Item Code")["Pending_Qty"].sum().reset_index().rename(columns={"Pending_Qty": "Open_PO_Qty"})
df = soh.merge(open_by_item, on="Item Code", how="left").merge(burn, on="Item Code", how="left")
df["Open_PO_Qty"] = df["Open_PO_Qty"].fillna(0.0)
df["Daily_Burn"] = df["Daily_Burn"].fillna(0.0)
df["Monthly_Burn"] = df["Monthly_Burn"].fillna(0.0)
df["Effective_SOH"] = df["Usable_SOH"] + df["Open_PO_Qty"]
df["Days_of_Cover_Usable"] = np.where(df["Daily_Burn"] > 0, (df["Usable_SOH"].clip(lower=0) / df["Daily_Burn"]).round(1), 999.0)

# Merge vendor info
df = df.merge(vendors[["Vendor Code", "Vendor Name", "Stated Lead Time (days)", "Payment Terms", "Min Order Value (Rs)"]],
              left_on="Preferred_Vendor", right_on="Vendor Code", how="left")

# 4. Identify items that need ordering:
# Rule (20+ YOE Chemical Lab Best Practice):
# Trigger PO if Effective_SOH < Reorder_Level
# ALSO check items where Usable_SOH == Reorder_Level AND Open_PO_Qty == 0 (watch/reorder candidates like CON-003 TLC plates)
# ALSO flag items where Usable_SOH < Reorder_Level BUT Open_PO_Qty covers it (Escalate Open PO, do NOT double-order)

to_order = df[df["Effective_SOH"] < df["Reorder_Level"]].copy()
escalate = df[(df["Usable_SOH"] < df["Reorder_Level"]) & (df["Effective_SOH"] >= df["Reorder_Level"])].copy()
at_rl_no_po = df[(df["Usable_SOH"] == df["Reorder_Level"]) & (df["Open_PO_Qty"] == 0)].copy()

print("\n=== ITEMS COVERED BY OVERDUE OPEN PO (ESCALATE, DO NOT DOUBLE-ORDER) ===")
print(escalate[["Item Code", "Item Name", "Usable_SOH", "Open_PO_Qty", "Effective_SOH", "Reorder_Level", "Days_of_Cover_Usable"]].to_string(index=False))

print("\n=== ITEMS TO ORDER (Effective_SOH < Reorder_Level) ===")
# Order Qty logic: use Item Master Reorder_Qty (standard pack/order size)
to_order["Order_Qty"] = to_order["Reorder_Qty"]
to_order["Rate_Ex_GST"] = to_order["Last_Price"]
to_order["Line_Total_Ex_GST"] = (to_order["Order_Qty"] * to_order["Rate_Ex_GST"]).round(2)
to_order["Line_Total_Incl_GST"] = (to_order["Line_Total_Ex_GST"] * 1.18).round(2)
to_order["Expected_Delivery"] = TODAY + pd.to_timedelta(to_order["Stated Lead Time (days)"], unit="D")

# Add Reason / Urgency
def get_reason(r):
    if r["Expired_Flag"] == "EXPIRED":
        return "CRITICAL: Only lot expired (0 usable)"
    if r["Item Code"] == "REA-018":
        return "VERIFY FIRST: Negative SOH (-3 kg) from T00988 (26 kg); Lab Req #6 also needs 25 kg"
    return f"Below RL ({r['Usable_SOH']} < {r['Reorder_Level']}); {r['Days_of_Cover_Usable']}d cover"

to_order["Reason"] = to_order.apply(get_reason, axis=1)

print(to_order[["Vendor Code", "Vendor Name", "Item Code", "Item Name", "Order_Qty", "Unit", "Rate_Ex_GST", "Line_Total_Ex_GST", "Expected_Delivery", "Reason"]].sort_values(["Vendor Code", "Item Code"]).to_string(index=False))

# 5. Group by Vendor and check Min Order Value (MOV)
po_grouped = to_order.groupby(["Vendor Code", "Vendor Name", "Stated Lead Time (days)", "Payment Terms", "Min Order Value (Rs)"]).agg(
    Items=("Item Code", "count"),
    Subtotal_Ex_GST=("Line_Total_Ex_GST", "sum"),
    Total_Incl_GST=("Line_Total_Incl_GST", "sum"),
    Expected_Delivery=("Expected_Delivery", "max")
).reset_index()
po_grouped["Meets_MOV"] = po_grouped["Subtotal_Ex_GST"] >= po_grouped["Min Order Value (Rs)"]
po_grouped["MOV_Shortfall"] = (po_grouped["Min Order Value (Rs)"] - po_grouped["Subtotal_Ex_GST"]).clip(lower=0)

print("\n=== DRAFT PO SUMMARY GROUPED BY VENDOR (MOV CHECK) ===")
print(po_grouped.to_string(index=False))
print(f"\nGrand Total Draft POs (Ex-GST):   Rs {po_grouped['Subtotal_Ex_GST'].sum():,.2f}")
print(f"Grand Total Draft POs (Incl-GST): Rs {po_grouped['Total_Incl_GST'].sum():,.2f}")

# Save outputs
to_order.to_csv(OUT_DIR / "level2_draft_po_lines.csv", index=False)
po_grouped.to_csv(OUT_DIR / "level2_draft_po_summary.csv", index=False)
df.to_csv(OUT_DIR / "level2_full_inventory_position.csv", index=False)
