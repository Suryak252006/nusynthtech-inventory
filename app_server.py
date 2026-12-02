"""
NuSynthTech — Level 4 Business-First Storekeeper & Procurement App
Backend API + Static UI Server (0.0.0.0:8080)
Workflow: Request -> Groq AI Parse -> Stock Check -> Issue OR Draft PO -> Approve PO -> Receive GRN -> Live Stock Update
"""

import json
import os
import re
import urllib.request
import urllib.error
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
from groq_ai_engine import call_groq_json, LAB_REQUEST_SYSTEM_PROMPT

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "outputs"
STATIC_DIR = BASE_DIR / "static"
STATE_FILE = OUT_DIR / "level4_live_state.json"

TODAY_STR = "2026-12-01"

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")


def sb_request(method: str, table: str, query: str = "", payload=None):
    """Lightweight Supabase PostgREST client (stdlib only, zero extra deps)."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return None
    url = f"{SUPABASE_URL}/rest/v1/{table}{('?' + query) if query else ''}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("apikey", SUPABASE_KEY)
    req.add_header("Authorization", f"Bearer {SUPABASE_KEY}")
    req.add_header("Content-Type", "application/json")
    req.add_header("Prefer", "return=representation")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else []
    except Exception as e:
        print(f"[Supabase Sync Warning] {method} {table}: {e}")
        return None


def sync_item_to_sb(item: dict):
    sb_request("PATCH", "inventory_position", f"item_code=eq.{item['Item Code']}", {
        "book_soh": item["Book_SOH"],
        "usable_soh": item["Usable_SOH"],
        "open_po_qty": item["Open_PO_Qty"],
        "effective_soh": item["Effective_SOH"],
        "expired_flag": item["Expired_Flag"],
    })


def sync_txn_to_sb(txn: dict):
    sb_request("POST", "stock_transactions", "", {
        "txn_id": txn["txn_id"],
        "txn_type": txn["type"],
        "item_code": txn["item_code"],
        "item_name": txn["item_name"],
        "qty": txn["qty"],
        "unit": txn["unit"],
        "project_or_po": txn["project"],
        "actor": txn["by"],
    })


def sync_po_to_sb(po: dict, is_new: bool = False):
    row = {
        "po_id": po["po_id"],
        "vendor_code": po.get("vendor_code"),
        "vendor_name": po.get("vendor_name"),
        "item_code": po.get("item_code"),
        "item_name": po.get("item_name"),
        "qty": po.get("qty", 0),
        "received_qty": po.get("received_qty", 0),
        "pending_qty": po.get("pending_qty", po.get("qty", 0)),
        "unit": po.get("unit"),
        "rate_ex_gst": po.get("rate_ex_gst", 0),
        "total_ex_gst": po.get("total_ex_gst", round(float(po.get("qty", 0)) * float(po.get("rate_ex_gst", 0)), 2)),
        "expected_date": po.get("expected_date"),
        "days_overdue": po.get("days_overdue", 0),
        "status": po.get("status", "DRAFT"),
        "reason": po.get("reason", ""),
    }
    if is_new:
        sb_request("POST", "purchase_orders", "", row)
    else:
        sb_request("PATCH", "purchase_orders", f"po_id=eq.{po['po_id']}", row)


def init_state() -> dict:
    """Initialize live operational state from verified Level 1-3 outputs."""
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))

    inv_df = pd.read_csv(OUT_DIR / "level2_full_inventory_position.csv")
    po_lines_df = pd.read_csv(OUT_DIR / "level2_draft_po_lines.csv")
    req_df = pd.read_csv(OUT_DIR / "level3_lab_requests_parsed.csv")
    quotes_df = pd.read_csv(OUT_DIR / "level3_vendor_quotes_comparison.csv")

    # Build clean JSON-serializable state
    inventory = json.loads(inv_df.to_json(orient="records"))
    requests = json.loads(req_df.to_json(orient="records"))
    quotes = json.loads(quotes_df.to_json(orient="records"))

    # Draft POs from Level 2
    draft_pos = []
    for idx, row in po_lines_df.iterrows():
        draft_pos.append({
            "po_id": f"DRAFT-{idx+1:03d}",
            "vendor_code": row["Vendor Code"],
            "vendor_name": row["Vendor Name"],
            "item_code": row["Item Code"],
            "item_name": row["Item Name"],
            "qty": float(row["Order_Qty"]),
            "unit": row["Unit"],
            "rate_ex_gst": float(row["Rate_Ex_GST"]),
            "total_ex_gst": float(row["Line_Total_Ex_GST"]),
            "expected_date": str(row["Expected_Delivery"])[:10],
            "mov": float(row["Min Order Value (Rs)"]),
            "status": "DRAFT",
            "reason": row["Reason"],
        })

    # Existing Open POs from PO Register
    open_pos = [
        {"po_id": "PO-26-067", "vendor_code": "V01", "vendor_name": "Sai Chem Traders", "item_code": "SOL-007", "item_name": "Acetone", "qty": 50.0, "received_qty": 0.0, "pending_qty": 50.0, "unit": "L", "rate_ex_gst": 75.75, "expected_date": "2026-11-17", "days_overdue": 14, "status": "OPEN"},
        {"po_id": "PO-26-068", "vendor_code": "V09", "vendor_name": "Southern Safety Products", "item_code": "CON-001", "item_name": "Nitrile gloves (M), box of 100", "qty": 20.0, "received_qty": 10.0, "pending_qty": 10.0, "unit": "box", "rate_ex_gst": 424.20, "expected_date": "2026-11-23", "days_overdue": 8, "status": "PARTIAL"},
        {"po_id": "PO-26-066", "vendor_code": "V01", "vendor_name": "Sai Chem Traders", "item_code": "SOL-002", "item_name": "Methanol", "qty": 50.0, "received_qty": 0.0, "pending_qty": 50.0, "unit": "L", "rate_ex_gst": 98.00, "expected_date": "2026-11-29", "days_overdue": 2, "status": "OPEN"},
    ]

    state = {
        "today": TODAY_STR,
        "inventory": inventory,
        "draft_pos": draft_pos,
        "open_pos": open_pos,
        "requests": requests,
        "quotes": quotes,
        "live_txns": [],
        "audit_stats": {
            "total_ledger_rows": 1002,
            "missing_codes_resolved": 165,
            "off_catalog_rows": 7,
            "duplicate_grns_removed": 4,
            "qty_typos_fixed": 1,
            "density_conversions": 3,
            "subunit_normalizations": 99,
            "expired_lots_quarantined": 4,
        },
    }
    save_state(state)
    return state


def save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


PACK_SIZE_RULES = {
    "bottle": {"options": [2.5], "unit": "L", "ambiguous": False},
    "bottles": {"options": [2.5], "unit": "L", "ambiguous": False},
    "drum": {"options": [200.0], "unit": "L", "ambiguous": False},
    "drums": {"options": [200.0], "unit": "L", "ambiguous": False},
    "bag": {"options": [25.0], "unit": "kg", "ambiguous": False},
    "bags": {"options": [25.0], "unit": "kg", "ambiguous": False},
    "carboy": {"options": [25.0], "unit": "L", "ambiguous": False},
    "tin": {"options": [5.0, 20.0], "unit": "L", "ambiguous": True},
    "tins": {"options": [5.0, 20.0], "unit": "L", "ambiguous": True},
    "can": {"options": [5.0, 20.0], "unit": "L", "ambiguous": True},
    "cans": {"options": [5.0, 20.0], "unit": "L", "ambiguous": True},
}


def fallback_parse_whatsapp(message: str, requester: str, inventory: list) -> dict:
    """Deterministic fallback parser with container/pack-size & missing-data detection."""
    text = message.lower()
    alias_map = {
        "dcm": "SOL-001", "mdc": "SOL-001", "dichloromethane": "SOL-001",
        "meoh": "SOL-002", "methanol": "SOL-002",
        "ethanol": "SOL-003", "ethyl acetate": "SOL-004", "etoac": "SOL-004", " ea ": "SOL-004",
        "toluene": "SOL-005", "toluol": "SOL-005",
        "thf": "SOL-006", "tetrahydrofuran": "SOL-006",
        "acetone": "SOL-007", "hexane": "SOL-008", "acn": "SOL-009", "acetonitrile": "SOL-009",
        "dmf": "SOL-010", "dmso": "SOL-011", "ipa": "SOL-012", "chloroform": "SOL-013",
        "k2co3": "REA-001", "potassium carbonate": "REA-001", "pot carbonate": "REA-001",
        "naoh": "REA-002", "hcl": "REA-004", "h2so4": "REA-005", "triethylamine": "REA-007",
        "nabh4": "REA-008", "pocl3": "REA-009", "thionyl chloride": "REA-010",
        "pd/c": "REA-013", "palladium": "REA-013", "silica": "REA-018", "hydrazine": "REA-020",
        "gloves medium": "CON-001", "nitrile gloves medium": "CON-001", "gloves m": "CON-001",
        "gloves large": "CON-002", "tlc": "CON-003", "pipettes": "CON-006",
    }
    found_code = "OFF-CATALOG"
    for k, v in alias_map.items():
        if k in f" {text} ":
            found_code = v
            break

    inv_item = next((x for x in inventory if x["Item Code"] == found_code), None)
    stock_unit = inv_item["Unit"] if inv_item else ""
    item_name = inv_item["Item Name"] if inv_item else "Unknown / Off-Catalog"

    # Check standard units first, then container/pack units (tin, bottle, drum, bag, can)
    m_std = re.search(r"(\d+(?:\.\d+)?)\s*(ml|l|g|kg|box|boxes|pack|packs|nos)\b", text)
    m_pack = re.search(r"(\d+(?:\.\d+)?)\s*(tins?|bottles?|drums?|bags?|carboy|cans?)\b", text)

    qty_val = None
    pack_info = None
    flags = []

    if m_std:
        qty_val = float(m_std.group(1))
        raw_u = m_std.group(2)
        if raw_u == "ml" and stock_unit == "L":
            qty_val = round(qty_val / 1000.0, 4)
        elif raw_u == "g" and stock_unit == "kg":
            qty_val = round(qty_val / 1000.0, 4)
    elif m_pack:
        p_count = float(m_pack.group(1))
        p_word = m_pack.group(2)
        rule = PACK_SIZE_RULES[p_word]
        if not rule["ambiguous"]:
            qty_val = round(p_count * rule["options"][0], 3)
            pack_info = {"count": p_count, "container": p_word, "options": rule["options"], "ambiguous": False}
            flags.append(f"Auto-converted {p_count:g} {p_word} × {rule['options'][0]:g} {rule['unit']} = {qty_val:g} {rule['unit']} (verify)")
        else:
            qty_val = None
            pack_info = {"count": p_count, "container": p_word, "options": rule["options"], "ambiguous": True}
            flags.append(f"Ambiguous container '{p_count:g} {p_word}' — select pack size ({' or '.join(str(int(o))+' '+rule['unit'] for o in rule['options'])})")

    m_proj = re.search(r"(?:rd|r&d)[-\s]?(10[1-4])|\b(10[1-4])\b", text)
    proj = f"RD-{m_proj.group(1) or m_proj.group(2)}" if m_proj else None

    if found_code == "OFF-CATALOG":
        flags.append("Off-catalog item — verify Item Master")
    if qty_val is None and not pack_info:
        flags.append("Quantity missing — enter manually before issuing")
    if not proj:
        flags.append("Missing Project code — select before issuing")

    return {
        "engine": "deterministic_fallback (add GROQ_API_KEY for live Groq LLM)",
        "requests": [{
            "msg_id": 99,
            "requester": requester or "Lab Scientist",
            "item_code": found_code,
            "item_name": item_name,
            "qty_stock_unit": qty_val,
            "stock_unit": stock_unit,
            "project": proj,
            "needed_by": TODAY_STR,
            "pack_info": pack_info,
            "status": "ACTIVE" if (found_code != "OFF-CATALOG" and qty_val is not None) else "NEEDS_CLARIFICATION",
            "human_check": "; ".join(flags),
        }]
    }


class AppHandler(BaseHTTPRequestHandler):
    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        return json.loads(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/state":
            self._send_json(init_state())
            return
        if parsed.path in ("/", "/index.html"):
            html = (STATIC_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        body = self._read_json()
        state = init_state()

        if parsed.path == "/api/parse_whatsapp":
            msg = body.get("message", "").strip()
            requester = body.get("requester", "Scientist").strip()
            api_key = body.get("groq_api_key", "").strip() or os.environ.get("GROQ_API_KEY", "").strip()
            if api_key:
                try:
                    res = call_groq_json(
                        LAB_REQUEST_SYSTEM_PROMPT,
                        f"Message from {requester} on {TODAY_STR}: {msg}",
                        api_key=api_key,
                    )
                    res["engine"] = "Groq API (llama-3.3-70b-versatile, temp=0, seed=42)"
                except Exception as e:
                    res = fallback_parse_whatsapp(msg, requester, state["inventory"])
                    res["engine"] = f"Fallback (Groq error: {str(e)[:80]})"
            else:
                res = fallback_parse_whatsapp(msg, requester, state["inventory"])

            # Attach live stock check
            inv_map = {x["Item Code"]: x for x in state["inventory"]}
            for r in res.get("requests", []):
                item = inv_map.get(r.get("item_code"))
                if item:
                    r["usable_soh"] = item["Usable_SOH"]
                    r["reorder_level"] = item["Reorder_Level"]
                    r["expired_flag"] = item["Expired_Flag"]
                    qty = r.get("qty_stock_unit")
                    r["can_fulfill"] = bool(qty is not None and item["Usable_SOH"] >= float(qty))
                else:
                    r["usable_soh"] = None
                    r["can_fulfill"] = False
            self._send_json(res)
            return

        if parsed.path == "/api/issue":
            code = body["item_code"]
            qty = float(body["qty"])
            project = body.get("project") or "UNASSIGNED"
            requester = body.get("requester") or "Lab Scientist"
            item = next((x for x in state["inventory"] if x["Item Code"] == code), None)
            if not item:
                self._send_json({"error": "Item not found"}, 400)
                return
            if item["Usable_SOH"] < qty:
                self._send_json({"error": f"Insufficient usable stock ({item['Usable_SOH']} {item['Unit']} available). Draft a PO instead."}, 400)
                return
            item["Usable_SOH"] = round(item["Usable_SOH"] - qty, 3)
            item["Book_SOH"] = round(item["Book_SOH"] - qty, 3)
            item["Effective_SOH"] = round(item["Usable_SOH"] + item["Open_PO_Qty"], 3)
            txn_id = f"LIVE-{len(state['live_txns'])+1:04d}"
            txn_obj = {
                "txn_id": txn_id, "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "type": "ISSUE", "item_code": code, "item_name": item["Item Name"],
                "qty": -qty, "unit": item["Unit"], "project": project, "by": requester,
            }
            state["live_txns"].insert(0, txn_obj)
            sync_item_to_sb(item)
            sync_txn_to_sb(txn_obj)
            # Auto-draft PO if Effective_SOH dropped below Reorder_Level
            auto_po = None
            if item["Effective_SOH"] < item["Reorder_Level"]:
                already = any(p["item_code"] == code and p["status"] == "DRAFT" for p in state["draft_pos"])
                if not already:
                    auto_po = {
                        "po_id": f"DRAFT-{len(state['draft_pos'])+1:03d}",
                        "vendor_code": item["Preferred_Vendor"],
                        "vendor_name": item["Vendor Name"],
                        "item_code": code,
                        "item_name": item["Item Name"],
                        "qty": float(item["Reorder_Qty"]),
                        "unit": item["Unit"],
                        "rate_ex_gst": float(item["Last_Price"]),
                        "total_ex_gst": round(float(item["Reorder_Qty"]) * float(item["Last_Price"]), 2),
                        "expected_date": TODAY_STR,
                        "mov": float(item["Min Order Value (Rs)"]),
                        "status": "DRAFT",
                        "reason": f"Auto-triggered after {txn_id} dropped SOH below RL ({item['Reorder_Level']})",
                    }
                    state["draft_pos"].append(auto_po)
                    sync_po_to_sb(auto_po, is_new=True)
            save_state(state)
            self._send_json({"ok": True, "txn_id": txn_id, "auto_po": auto_po, "state": state})
            return

        if parsed.path == "/api/approve_po":
            po_id = body["po_id"]
            po = next((p for p in state["draft_pos"] if p["po_id"] == po_id), None)
            if not po:
                self._send_json({"error": "Draft PO not found"}, 404)
                return
            po["status"] = "APPROVED"
            new_po_no = f"PO-26-{69 + len(state['open_pos']) - 3:03d}"
            new_open = {
                "po_id": new_po_no, "vendor_code": po["vendor_code"], "vendor_name": po["vendor_name"],
                "item_code": po["item_code"], "item_name": po["item_name"],
                "qty": po["qty"], "received_qty": 0.0, "pending_qty": po["qty"],
                "unit": po["unit"], "rate_ex_gst": po["rate_ex_gst"],
                "expected_date": po["expected_date"], "days_overdue": 0, "status": "OPEN",
            }
            state["open_pos"].insert(0, new_open)
            item = next((x for x in state["inventory"] if x["Item Code"] == po["item_code"]), None)
            if item:
                item["Open_PO_Qty"] = round(item["Open_PO_Qty"] + po["qty"], 3)
                item["Effective_SOH"] = round(item["Usable_SOH"] + item["Open_PO_Qty"], 3)
                sync_item_to_sb(item)
            txn_obj = {
                "txn_id": new_po_no, "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "type": "APPROVE_PO", "item_code": po["item_code"], "item_name": po["item_name"],
                "qty": po["qty"], "unit": po["unit"], "project": po["vendor_name"], "by": body.get("actor") or "Approver",
            }
            state["live_txns"].insert(0, txn_obj)
            sync_po_to_sb(po, is_new=False)
            sync_po_to_sb(new_open, is_new=True)
            sync_txn_to_sb(txn_obj)
            save_state(state)
            self._send_json({"ok": True, "po_no": new_po_no, "state": state})
            return

        if parsed.path == "/api/receive_grn":
            po_id = body["po_id"]
            po = next((p for p in state["open_pos"] if p["po_id"] == po_id and p["status"] != "CLOSED"), None)
            if not po:
                self._send_json({"error": "Open PO not found"}, 404)
                return
            req_qty = body.get("recv_qty")
            recv = float(req_qty) if req_qty is not None and float(req_qty) > 0 else float(po["pending_qty"])
            if recv > float(po["pending_qty"]):
                recv = float(po["pending_qty"])
            hold = bool(body.get("hold", False))
            po["received_qty"] = round(float(po["received_qty"]) + recv, 3)
            po["pending_qty"] = round(max(0.0, float(po["qty"]) - po["received_qty"]), 3)
            po["status"] = "CLOSED" if po["pending_qty"] <= 0 else "PARTIAL"
            item = next((x for x in state["inventory"] if x["Item Code"] == po["item_code"]), None)
            if item:
                item["Book_SOH"] = round(item["Book_SOH"] + recv, 3)
                if not hold:
                    item["Usable_SOH"] = round(item["Usable_SOH"] + recv, 3)
                    item["Expired_Flag"] = "OK"
                item["Open_PO_Qty"] = round(max(0.0, item["Open_PO_Qty"] - recv), 3)
                item["Effective_SOH"] = round(item["Usable_SOH"] + item["Open_PO_Qty"], 3)
                sync_item_to_sb(item)
            txn_id = f"GRN-LIVE-{len(state['live_txns'])+1:04d}"
            txn_obj = {
                "txn_id": txn_id, "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "type": "GRN_HOLD" if hold else "GRN", "item_code": po["item_code"], "item_name": po["item_name"],
                "qty": recv, "unit": po["unit"], "project": f"{po_id}{' (QC HOLD)' if hold else ''}", "by": body.get("actor") or "Stores - Manju",
            }
            state["live_txns"].insert(0, txn_obj)
            sync_po_to_sb(po, is_new=False)
            sync_txn_to_sb(txn_obj)
            save_state(state)
            self._send_json({"ok": True, "txn_id": txn_id, "hold": hold, "recv": recv, "state": state})
            return

        if parsed.path == "/api/draft_po":
            code = body["item_code"]
            item = next((x for x in state["inventory"] if x["Item Code"] == code), None)
            if not item:
                self._send_json({"error": "Item not in Item Master"}, 400)
                return
            qty = float(body.get("qty") or item["Reorder_Qty"])
            po_id = f"DRAFT-{len(state['draft_pos'])+1:03d}"
            new_draft = {
                "po_id": po_id,
                "vendor_code": item["Preferred_Vendor"],
                "vendor_name": item["Vendor Name"],
                "item_code": code,
                "item_name": item["Item Name"],
                "qty": qty,
                "unit": item["Unit"],
                "rate_ex_gst": float(item["Last_Price"]),
                "total_ex_gst": round(qty * float(item["Last_Price"]), 2),
                "expected_date": TODAY_STR,
                "mov": float(item["Min Order Value (Rs)"]),
                "status": "DRAFT",
                "reason": body.get("reason") or "Manual PO drafted from WhatsApp request shortage",
            }
            state["draft_pos"].append(new_draft)
            sync_po_to_sb(new_draft, is_new=True)
            save_state(state)
            self._send_json({"ok": True, "po_id": po_id, "state": state})
            return

        if parsed.path == "/api/reset":
            if STATE_FILE.exists():
                STATE_FILE.unlink()
            self._send_json({"ok": True, "state": init_state()})
            return

        self.send_error(404)

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    init_state()
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), AppHandler)
    print(f"NuSynthTech Storekeeper Dashboard running on http://0.0.0.0:{port}")
    server.serve_forever()
