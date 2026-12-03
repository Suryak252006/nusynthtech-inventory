"""
NuSynthTech — Level 4 Business-First Storekeeper & Procurement App
Backend API + Static UI Server (0.0.0.0:8080)
Workflow: Request -> Groq AI Parse -> Stock Check -> Issue OR Draft PO -> Approve PO -> Receive GRN -> Live Stock Update
"""

import json
import logging
import time
import os
import re
import urllib.request
import urllib.error
from datetime import date, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

from config import BASE_DIR, today_str
from groq_ai_engine import (
    DEFAULT_MODEL,
    build_lab_request_system_prompt,
    call_groq_json,
)

STATIC_DIR = BASE_DIR / "static"
LOGGER = logging.getLogger("nusynth")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
# This key is server-only. It must be the project's service-role/secret key; never put it in HTML.
SUPABASE_SERVICE_ROLE_KEY = (
    os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    or os.environ.get("SUPABASE_KEY", "").strip()
)
# The app has no identity layer. Keep HTTP mutations off unless an operator deliberately
# opts into an unauthenticated shared-demo write mode.
DEMO_WRITES_ENABLED = os.environ.get("NUSYNTH_ENABLE_UNAUTHENTICATED_DEMO_WRITES", "").strip().lower() == "true"


class DataStoreError(RuntimeError):
    pass


def sb_request(method: str, table_or_rpc: str, query: str = "", payload=None):
    """Strict PostgREST call. There is deliberately no local-file fallback."""
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise DataStoreError("Supabase server configuration is missing. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
    path = table_or_rpc if table_or_rpc.startswith("rpc/") else table_or_rpc
    url = f"{SUPABASE_URL}/rest/v1/{path}{('?' + query) if query else ''}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("apikey", SUPABASE_SERVICE_ROLE_KEY)
    req.add_header("Authorization", f"Bearer {SUPABASE_SERVICE_ROLE_KEY}")
    req.add_header("Content-Type", "application/json")
    req.add_header("Prefer", "return=representation")
    # Reads are safe to retry; stock mutations are not (the first attempt may commit).
    attempts = 2 if method == "GET" else 1
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body) if body else []
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            if attempt + 1 < attempts and exc.code in (429, 502, 503, 504):
                LOGGER.warning("Retrying %s %s after HTTP %s", method, table_or_rpc, exc.code)
                time.sleep(0.3)
                continue
            raise DataStoreError(f"Supabase {method} {table_or_rpc} failed ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt + 1 < attempts:
                LOGGER.warning("Retrying %s %s after %s", method, table_or_rpc, type(exc).__name__)
                time.sleep(0.3)
                continue
            raise DataStoreError(f"Supabase {method} {table_or_rpc} unavailable: {exc}") from exc
        except Exception as exc:
            raise DataStoreError(f"Supabase {method} {table_or_rpc} unavailable: {exc}") from exc


def sb_rpc(name: str, payload: dict):
    result = sb_request("POST", f"rpc/{name}", payload=payload)
    if not isinstance(result, dict):
        raise DataStoreError(f"Supabase RPC {name} returned an invalid response")
    return result


def _num(value, default=0.0):
    try:
        return default if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return default


def _time_label(value):
    if not value:
        return "Historical"
    return str(value).replace("T", " ").replace("+00:00", " UTC")[:19]


def load_state_from_db() -> dict:
    """Hydrate every runtime page from normalized Supabase tables on each request."""
    inventory_rows = sb_request("GET", "inventory_position", "select=*&order=item_code.asc&limit=2000")
    request_rows = sb_request("GET", "lab_requests", "select=*&order=id.asc&limit=2000")
    po_rows = sb_request("GET", "purchase_orders", "select=*&order=created_at.asc&limit=2000")
    quote_rows = sb_request("GET", "vendor_quotes", "select=*&order=id.asc&limit=2000")
    txn_rows = sb_request("GET", "stock_transactions", "select=*&order=created_at.desc&limit=2000")
    if not all(isinstance(rows, list) for rows in (inventory_rows, request_rows, po_rows, quote_rows, txn_rows)):
        raise DataStoreError("Supabase returned an invalid dataset shape")

    inventory = []
    inv_by_code = {}
    for row in inventory_rows:
        item = {
            "Item Code": row.get("item_code"), "Item Name": row.get("item_name"),
            "Category": row.get("category") or "", "Unit": row.get("unit") or "",
            "Book_SOH": _num(row.get("book_soh")), "Usable_SOH": _num(row.get("usable_soh")),
            "Open_PO_Qty": _num(row.get("open_po_qty")), "Effective_SOH": _num(row.get("effective_soh")),
            "Reorder_Level": _num(row.get("reorder_level")), "Reorder_Qty": _num(row.get("reorder_qty")),
            "Preferred_Vendor": row.get("preferred_vendor") or "", "Vendor Name": row.get("vendor_name") or "",
            "Last_Price": _num(row.get("last_price")), "Min Order Value (Rs)": _num(row.get("min_order_value")),
            "Expired_Flag": row.get("expired_flag") or "OK",
        }
        inventory.append(item)
        inv_by_code[item["Item Code"]] = item

    requests = []
    for row in request_rows:
        code = row.get("item_code")
        item = inv_by_code.get(code)
        qty = row.get("qty_stock_unit")
        can_fulfill = None
        if row.get("status") == "ACTIVE" and item and qty is not None and _num(qty) > 0:
            can_fulfill = "YES" if item["Usable_SOH"] >= _num(qty) else "NO (SHORTAGE)"
        elif row.get("status") == "ACTIVE" and code and code != "OFF-CATALOG" and qty is not None:
            can_fulfill = "NO (SHORTAGE)"
        requests.append({
            "msg_id": row.get("msg_id") or row.get("id"), "requester": row.get("requester") or "Unknown",
            "item_code": code or "OFF-CATALOG", "item_name": row.get("item_name") or "Unknown / Off-Catalog",
            "qty_stock_unit": None if qty is None else _num(qty), "stock_unit": row.get("stock_unit") or "",
            "project": row.get("project"), "status": row.get("status") or "NEEDS_CLARIFICATION",
            "can_fulfill_now": can_fulfill if can_fulfill is not None else row.get("can_fulfill_now"),
            "human_check": row.get("human_check") or "", "time": _time_label(row.get("created_at")),
        })

    def map_po(row):
        return {
            "po_id": row.get("po_id"), "vendor_code": row.get("vendor_code") or "",
            "vendor_name": row.get("vendor_name") or "", "item_code": row.get("item_code") or "",
            "item_name": row.get("item_name") or "", "qty": _num(row.get("qty")),
            "received_qty": _num(row.get("received_qty")), "pending_qty": _num(row.get("pending_qty")),
            "unit": row.get("unit") or "", "rate_ex_gst": _num(row.get("rate_ex_gst")),
            "total_ex_gst": _num(row.get("total_ex_gst")), "expected_date": row.get("expected_date") or "—",
            "days_overdue": int(_num(row.get("days_overdue"))), "status": row.get("status") or "DRAFT",
            "reason": row.get("reason") or "", "mov": _num(row.get("min_order_value")),
        }
    draft_pos = [map_po(row) for row in po_rows if row.get("status") == "DRAFT"]
    open_pos = [map_po(row) for row in po_rows if row.get("status") in ("OPEN", "PARTIAL")]

    quotes = [{
        "Item Code": row.get("item_code") or "", "Item Name": row.get("item_name") or "",
        "Stock Unit": row.get("stock_unit") or "", "Quote": row.get("quote_ref") or "",
        "Vendor": row.get("vendor") or "", "Raw Quote": row.get("raw_quote") or "",
        "Rate_Ex_GST": _num(row.get("rate_ex_gst")), "Rate_Incl_GST": _num(row.get("rate_incl_gst")),
        "Landed_Ex_GST_StdOrder": _num(row.get("landed_ex_gst")),
        "Last_Price_Ex_GST": _num(row.get("last_price_ex_gst")),
        "Vs_Last_Price_Pct": _num(row.get("vs_last_price_pct")), "MOQ_Pack": row.get("moq_pack") or "",
        "Lead_Time_Days": row.get("lead_time_days") or "", "Payment": row.get("payment_terms") or "",
    } for row in quote_rows]

    live_txns = [{
        "txn_id": row.get("txn_id"), "time": _time_label(row.get("created_at")),
        "type": row.get("txn_type") or "", "item_code": row.get("item_code") or "",
        "item_name": row.get("item_name") or "", "qty": _num(row.get("qty")),
        "unit": row.get("unit") or "", "project": row.get("project_or_po") or "",
        "by": row.get("actor") or "Unknown",
    } for row in txn_rows]
    projects = sorted({
        str(row.get("project")).strip()
        for row in request_rows
        if row.get("project") and str(row.get("project")).strip()
    }, key=str.casefold)

    return {
        "today": today_str(), "projects": projects,
        "inventory": inventory, "draft_pos": draft_pos, "open_pos": open_pos,
        "requests": requests, "quotes": quotes, "live_txns": live_txns,
    }


def _normalized_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def _match_catalog_item(message: str, inventory: list):
    normalized_message = f" {_normalized_text(message)} "
    candidates = []
    for item in inventory:
        for field in ("Item Code", "Item Name"):
            label = item.get(field)
            normalized_label = _normalized_text(label) if label else ""
            if normalized_label:
                candidates.append((len(normalized_label), normalized_label, item))
    for _, label, item in sorted(candidates, reverse=True, key=lambda row: row[0]):
        if f" {label} " in normalized_message:
            return item
    return None


def _extract_project(message: str, known_projects: list):
    normalized_message = f" {_normalized_text(message)} "
    for project in sorted(known_projects, key=len, reverse=True):
        if f" {_normalized_text(project)} " in normalized_message:
            return project
    match = re.search(
        r"\b(?:project|for)\s+([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)\b",
        message,
        re.IGNORECASE,
    )
    return match.group(1).upper() if match else None


def fallback_parse_whatsapp(
    message: str, requester: str, inventory: list, known_projects=None
) -> dict:
    """Conservative parser using the current database catalog, never static SKU data."""
    known_projects = known_projects or []
    item = _match_catalog_item(message, inventory)
    item_code = item.get("Item Code") if item else "OFF-CATALOG"
    item_name = item.get("Item Name") if item else "Unknown / Off-Catalog"
    stock_unit = item.get("Unit", "") if item else ""
    text = message.lower()
    flags = []

    quantity_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(millilit(?:er|re)s?|ml|lit(?:er|re)s?|l|"
        r"kilograms?|kg|grams?|g|boxes?|packs?|nos?)\b",
        text,
    )
    qty_val = None
    if quantity_match and item:
        qty_val = float(quantity_match.group(1))
        raw_unit = quantity_match.group(2).lower()
        unit_aliases = {
            "milliliter": "ml", "milliliters": "ml",
            "millilitre": "ml", "millilitres": "ml",
            "liter": "l", "liters": "l", "litre": "l", "litres": "l",
            "kilogram": "kg", "kilograms": "kg",
            "gram": "g", "grams": "g",
            "box": "box", "boxes": "box", "pack": "pack", "packs": "pack",
            "no": "nos", "nos": "nos",
        }
        source_unit = unit_aliases.get(raw_unit, raw_unit)
        target_unit = _normalized_text(stock_unit)
        if source_unit == target_unit:
            pass
        elif source_unit == "ml" and target_unit == "l":
            qty_val /= 1000.0
        elif source_unit == "g" and target_unit == "kg":
            qty_val /= 1000.0
        else:
            qty_val = None
            flags.append(
                f"Cannot safely convert {raw_unit} to database stock unit {stock_unit}"
            )

    container_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(bottles?|drums?|bags?|carboys?|tins?|cans?|"
        r"ampoules?|ampules?)\b",
        text,
    )
    pack_info = None
    if qty_val is None and container_match:
        pack_info = {
            "count": float(container_match.group(1)),
            "container": container_match.group(2),
            "options": [],
            "ambiguous": True,
        }
        flags.append(
            "Container size is not present in the database; enter the total quantity"
        )
    elif qty_val is None and not quantity_match:
        flags.append("Quantity missing or ambiguous; enter a stock-unit quantity")

    project = _extract_project(message, known_projects)
    if not project:
        flags.append("Project missing; select or enter a project")
    elif known_projects and project not in known_projects:
        flags.append("Project is not in saved request history; verify before issue")
    if not item:
        flags.append("Item not matched to the live catalog; verify Item Master")

    needed_by = None
    explicit_date = re.search(r"\b\d{4}-\d{2}-\d{2}\b", message)
    if explicit_date:
        needed_by = explicit_date.group(0)
    elif re.search(r"\btomorrow\b", text):
        needed_by = (
            date.fromisoformat(today_str()) + timedelta(days=1)
        ).isoformat()
    elif re.search(r"\btoday\b", text):
        needed_by = today_str()
    elif re.search(r"\b(next|by)\s+\w+", text):
        flags.append("Relative date needs confirmation")

    return {
        "engine": "database_catalog_fallback",
        "requests": [{
            "msg_id": None,
            "requester": requester or "Scientist",
            "item_code": item_code,
            "item_name": item_name,
            "qty_stock_unit": qty_val,
            "stock_unit": stock_unit,
            "project": project,
            "needed_by": needed_by,
            "pack_info": pack_info,
            "status": "ACTIVE" if item and qty_val is not None else "NEEDS_CLARIFICATION",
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

    def _rpc_error(self, exc: Exception):
        message = str(exc)
        low = message.lower()
        status = 404 if "not found" in low else 409 if ("insufficient" in low or "already processed" in low or "exceeds pending" in low) else 400
        self._send_json({"error": message}, status)

    def _send_mutation_result(self, result: dict):
        try:
            result["state"] = load_state_from_db()
        except DataStoreError as exc:
            # The database RPC already committed. Never misreport it as a failed write;
            # tell the client the refresh failed so the user does not blindly repeat it.
            result["state"] = None
            result["refresh_error"] = str(exc)
        self._send_json(result)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/healthz":
            # Liveness is deliberately independent of the database.
            self._send_json({"status": "ok"})
            return
        if parsed.path in ("/api/state", "/readyz"):
            try:
                state = load_state_from_db()
                self._send_json({"status": "ready"} if parsed.path == "/readyz" else state)
            except DataStoreError as exc:
                LOGGER.error("Database read failed for %s: %s", parsed.path, exc)
                self._send_json({"error": "Live database data unavailable", "source": "Supabase"}, 503)
            except Exception:
                LOGGER.exception("Unexpected state processing error for %s", parsed.path)
                self._send_json({"error": "Server could not process database data", "source": "backend"}, 500)
            return
        if parsed.path in ("/", "/index.html"):
            try:
                html = (STATIC_DIR / "index.html").read_bytes()
            except OSError:
                self.send_error(500, "Static application file missing")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            body = self._read_json()
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON body: {exc}"}, 400)
            return

        if parsed.path in {"/api/issue", "/api/draft_po", "/api/approve_po", "/api/receive_grn"} and not DEMO_WRITES_ENABLED:
            self._send_json({"error": "Database writes are disabled until an operator explicitly enables unauthenticated demo writes."}, 403)
            return

        if parsed.path == "/api/parse_whatsapp":
            try:
                state = load_state_from_db()
            except DataStoreError as exc:
                self._send_json({"error": str(exc), "source": "Supabase"}, 503)
                return
            msg = str(body.get("message", "")).strip()
            requester = str(body.get("requester", "Scientist")).strip() or "Scientist"
            api_key = str(body.get("groq_api_key", "")).strip() or os.environ.get("GROQ_API_KEY", "").strip()
            today = today_str()
            if api_key:
                try:
                    catalog = [
                        {
                            "item_code": item["Item Code"],
                            "item_name": item["Item Name"],
                            "stock_unit": item["Unit"],
                        }
                        for item in state["inventory"]
                    ]
                    system_prompt = build_lab_request_system_prompt(
                        today, catalog, state["projects"]
                    )
                    res = call_groq_json(
                        system_prompt,
                        f"Message from {requester} on {today}: {msg}",
                        api_key=api_key,
                    )
                    res["engine"] = f"Groq API ({DEFAULT_MODEL}, temp=0, seed=42)"
                except Exception as exc:
                    res = fallback_parse_whatsapp(
                        msg, requester, state["inventory"], state["projects"]
                    )
                    res["engine"] = f"Fallback (Groq error: {str(exc)[:80]})"
            else:
                res = fallback_parse_whatsapp(
                    msg, requester, state["inventory"], state["projects"]
                )

            inv_map = {x["Item Code"]: x for x in state["inventory"]}
            for request in res.get("requests", []):
                item = inv_map.get(request.get("item_code"))
                if item:
                    request["usable_soh"] = item["Usable_SOH"]
                    request["reorder_level"] = item["Reorder_Level"]
                    request["expired_flag"] = item["Expired_Flag"]
                    qty = request.get("qty_stock_unit")
                    request["can_fulfill"] = bool(qty is not None and item["Usable_SOH"] >= float(qty))
                else:
                    request["usable_soh"] = None
                    request["can_fulfill"] = False
            self._send_json(res)
            return

        if parsed.path == "/api/issue":
            try:
                result = sb_rpc("nusynth_issue_stock", {
                    "p_item_code": str(body.get("item_code", "")),
                    "p_qty": float(body.get("qty", 0)),
                    "p_project": str(body.get("project") or "UNASSIGNED"),
                    "p_requester": str(body.get("requester") or "Lab Scientist"),
                })
                auto_po = {"po_id": result["auto_po"]} if result.get("auto_po") else None
                self._send_mutation_result({"ok": True, "txn_id": result.get("txn_id"), "auto_po": auto_po})
            except (DataStoreError, TypeError, ValueError) as exc:
                self._rpc_error(exc)
            return

        if parsed.path == "/api/draft_po":
            try:
                qty = body.get("qty")
                result = sb_rpc("nusynth_draft_po", {
                    "p_item_code": str(body.get("item_code", "")),
                    "p_qty": float(qty) if qty not in (None, "") else None,
                    "p_expected_date": today_str(),
                    "p_reason": str(body.get("reason") or "Manual PO drafted from WhatsApp request"),
                })
                self._send_mutation_result({"ok": True, "po_id": result.get("po_id")})
            except (DataStoreError, TypeError, ValueError) as exc:
                self._rpc_error(exc)
            return

        if parsed.path == "/api/approve_po":
            try:
                result = sb_rpc("nusynth_approve_po", {
                    "p_po_id": str(body.get("po_id", "")),
                    "p_actor": str(body.get("actor") or "Approver"),
                })
                self._send_mutation_result({"ok": True, "po_no": result.get("po_no")})
            except DataStoreError as exc:
                self._rpc_error(exc)
            return

        if parsed.path == "/api/receive_grn":
            try:
                raw_qty = body.get("recv_qty")
                result = sb_rpc("nusynth_receive_grn", {
                    "p_po_id": str(body.get("po_id", "")),
                    "p_recv_qty": float(raw_qty) if raw_qty not in (None, "") else None,
                    "p_hold": bool(body.get("hold", False)),
                    "p_actor": str(body.get("actor") or "Stores"),
                })
                self._send_mutation_result({"ok": True, "txn_id": result.get("txn_id"), "hold": result.get("hold"),
                                            "recv": result.get("recv")})
            except (DataStoreError, TypeError, ValueError) as exc:
                self._rpc_error(exc)
            return

        if parsed.path == "/api/reset":
            self._send_json({"error": "Reset is disabled for the shared database-backed workspace. No database rows were changed."}, 403)
            return

        self.send_error(404)

    def log_message(self, format, *args):
        LOGGER.info("%s %s", self.address_string(), format % args)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    missing_config = []
    if not SUPABASE_URL:
        missing_config.append("SUPABASE_URL")
    if not SUPABASE_SERVICE_ROLE_KEY:
        missing_config.append("SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_KEY)")
    if missing_config:
        missing = ", ".join(missing_config)
        raise SystemExit(
            f"Missing required environment variable(s): {missing}. "
            "In Render, open this web service's Environment settings, add the missing values, "
            "and redeploy. See the README's Render deployment section. "
            "Keep the service-role key server-only; never add it to static/index.html."
        )
    # Bind even if Supabase is temporarily unreachable. /readyz and /api/state
    # report readiness; no offline/local database is substituted.
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), AppHandler)
    print(f"NuSynthTech Storekeeper Dashboard running on http://0.0.0.0:{port}")
    server.serve_forever()
