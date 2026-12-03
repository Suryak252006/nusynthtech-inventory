"""Export the current Supabase state to CSV snapshots."""

from pathlib import Path
from typing import Dict, Iterable, List, Optional

import pandas as pd

from app_server import load_state_from_db
from config import OUTPUT_DIR


INVENTORY_COLUMNS = [
    "Item Code",
    "Item Name",
    "Category",
    "Unit",
    "Book_SOH",
    "Usable_SOH",
    "Open_PO_Qty",
    "Effective_SOH",
    "Reorder_Level",
    "Reorder_Qty",
    "Preferred_Vendor",
    "Vendor Name",
    "Last_Price",
    "Min Order Value (Rs)",
    "Expired_Flag",
]

TRANSACTION_COLUMNS = [
    "txn_id",
    "time",
    "type",
    "item_code",
    "item_name",
    "qty",
    "unit",
    "project",
    "by",
]

REQUEST_COLUMNS = [
    "msg_id",
    "requester",
    "item_code",
    "item_name",
    "qty_stock_unit",
    "stock_unit",
    "project",
    "status",
    "can_fulfill_now",
    "human_check",
    "time",
]

QUOTE_COLUMNS = [
    "Item Code",
    "Item Name",
    "Stock Unit",
    "Quote",
    "Vendor",
    "Raw Quote",
    "Rate_Ex_GST",
    "Rate_Incl_GST",
    "Landed_Ex_GST_StdOrder",
    "Last_Price_Ex_GST",
    "Vs_Last_Price_Pct",
    "MOQ_Pack",
    "Lead_Time_Days",
    "Payment",
]

PO_COLUMNS = [
    "po_id",
    "vendor_code",
    "vendor_name",
    "item_code",
    "item_name",
    "qty",
    "received_qty",
    "pending_qty",
    "unit",
    "rate_ex_gst",
    "total_ex_gst",
    "expected_date",
    "days_overdue",
    "status",
    "reason",
    "mov",
]


def _write_csv(
    output_dir: Path, filename: str, rows: Iterable[Dict], columns: List[str]
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    pd.DataFrame(list(rows), columns=columns).to_csv(path, index=False)
    return path


def export_level1(
    state: Optional[dict] = None, output_dir: Path = OUTPUT_DIR
) -> List[Path]:
    state = state or load_state_from_db()
    return [
        _write_csv(
            output_dir, "level1_stock_on_hand.csv", state["inventory"], INVENTORY_COLUMNS
        ),
        _write_csv(
            output_dir,
            "level1_cleaned_ledger.csv",
            state["live_txns"],
            TRANSACTION_COLUMNS,
        ),
    ]


def _draft_po_summary(draft_pos: Iterable[dict]) -> List[dict]:
    groups = {}
    for po in draft_pos:
        key = (po.get("vendor_code", ""), po.get("vendor_name", ""))
        row = groups.setdefault(
            key,
            {
                "Vendor Code": key[0],
                "Vendor Name": key[1],
                "Line_Count": 0,
                "Total_Ex_GST": 0.0,
                "PO_IDs": set(),
            },
        )
        row["Line_Count"] += 1
        row["Total_Ex_GST"] += float(po.get("total_ex_gst") or 0)
        if po.get("po_id"):
            row["PO_IDs"].add(po["po_id"])

    return [
        {
            "Vendor Code": row["Vendor Code"],
            "Vendor Name": row["Vendor Name"],
            "Draft_PO_Count": len(row["PO_IDs"]),
            "Line_Count": row["Line_Count"],
            "Total_Ex_GST": round(row["Total_Ex_GST"], 2),
        }
        for _, row in sorted(groups.items())
    ]


def export_level2(
    state: Optional[dict] = None, output_dir: Path = OUTPUT_DIR
) -> List[Path]:
    state = state or load_state_from_db()
    draft_pos = state["draft_pos"]
    return [
        _write_csv(
            output_dir,
            "level2_draft_po_summary.csv",
            _draft_po_summary(draft_pos),
            ["Vendor Code", "Vendor Name", "Draft_PO_Count", "Line_Count", "Total_Ex_GST"],
        ),
        _write_csv(
            output_dir, "level2_draft_po_lines.csv", draft_pos, PO_COLUMNS
        ),
        _write_csv(
            output_dir, "level2_full_inventory_position.csv", state["inventory"], INVENTORY_COLUMNS
        ),
    ]


def export_level3(
    state: Optional[dict] = None, output_dir: Path = OUTPUT_DIR
) -> List[Path]:
    state = state or load_state_from_db()
    return [
        _write_csv(
            output_dir,
            "level3_lab_requests_parsed.csv",
            state["requests"],
            REQUEST_COLUMNS,
        ),
        _write_csv(
            output_dir,
            "level3_vendor_quotes_comparison.csv",
            state["quotes"],
            QUOTE_COLUMNS,
        ),
    ]


def export_all(output_dir: Path = OUTPUT_DIR) -> List[Path]:
    state = load_state_from_db()
    return (
        export_level1(state, output_dir)
        + export_level2(state, output_dir)
        + export_level3(state, output_dir)
    )


if __name__ == "__main__":
    for report in export_all():
        print("Exported {}".format(report))
