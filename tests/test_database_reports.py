import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database_reports


class DatabaseReportTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "today": "2032-03-04",
            "inventory": [
                {
                    "Item Code": "SKU-1",
                    "Item Name": "Catalog Item",
                    "Category": "Reagent",
                    "Unit": "kg",
                    "Book_SOH": 4,
                    "Usable_SOH": 3,
                    "Open_PO_Qty": 2,
                    "Effective_SOH": 5,
                    "Reorder_Level": 4,
                    "Reorder_Qty": 10,
                    "Preferred_Vendor": "V-1",
                    "Vendor Name": "Vendor One",
                    "Last_Price": 25,
                    "Min Order Value (Rs)": 100,
                    "Expired_Flag": "OK",
                }
            ],
            "live_txns": [],
            "draft_pos": [
                {
                    "po_id": "DRAFT-1",
                    "vendor_code": "V-1",
                    "vendor_name": "Vendor One",
                    "item_code": "SKU-1",
                    "item_name": "Catalog Item",
                    "qty": 2,
                    "received_qty": 0,
                    "pending_qty": 2,
                    "unit": "kg",
                    "rate_ex_gst": 25,
                    "total_ex_gst": 50,
                    "expected_date": "2032-03-05",
                    "days_overdue": 0,
                    "status": "DRAFT",
                    "reason": "Low stock",
                    "mov": 100,
                },
                {
                    "po_id": "DRAFT-2",
                    "vendor_code": "V-1",
                    "vendor_name": "Vendor One",
                    "item_code": "SKU-2",
                    "item_name": "Another Item",
                    "qty": 3,
                    "received_qty": 0,
                    "pending_qty": 3,
                    "unit": "L",
                    "rate_ex_gst": 10,
                    "total_ex_gst": 30,
                    "expected_date": "2032-03-05",
                    "days_overdue": 0,
                    "status": "DRAFT",
                    "reason": "Low stock",
                    "mov": 100,
                },
            ],
            "open_pos": [],
            "requests": [],
            "quotes": [],
            "projects": [],
        }

    def test_export_all_uses_database_snapshot_and_groups_drafts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            with patch(
                "database_reports.load_state_from_db", return_value=self.state
            ) as load_state:
                paths = database_reports.export_all(output_dir)

            self.assertEqual(len(paths), 7)
            load_state.assert_called_once_with()
            self.assertTrue(all(path.exists() for path in paths))

            with (output_dir / "level1_stock_on_hand.csv").open(
                newline="", encoding="utf-8"
            ) as csv_file:
                inventory = list(csv.DictReader(csv_file))
            self.assertEqual(inventory[0]["Item Code"], "SKU-1")

            with (output_dir / "level2_draft_po_summary.csv").open(
                newline="", encoding="utf-8"
            ) as csv_file:
                summary = list(csv.DictReader(csv_file))
            self.assertEqual(summary[0]["Draft_PO_Count"], "2")
            self.assertEqual(summary[0]["Line_Count"], "2")
            self.assertEqual(float(summary[0]["Total_Ex_GST"]), 80.0)

            with (output_dir / "level3_lab_requests_parsed.csv").open(
                newline="", encoding="utf-8"
            ) as csv_file:
                requests = list(csv.DictReader(csv_file))
            self.assertEqual(requests, [])


if __name__ == "__main__":
    unittest.main()
