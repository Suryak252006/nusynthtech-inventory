import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import app_server


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.body

    def close(self):
        pass


class SupabaseUnitTests(unittest.TestCase):
    def test_sb_request_sends_auth_headers_and_decodes_json(self):
        expected = [{"item_code": "SOL-001"}]
        with (
            patch.object(app_server, "SUPABASE_URL", "https://db.example.test"),
            patch.object(app_server, "SUPABASE_SERVICE_ROLE_KEY", "test-service-key"),
            patch(
                "app_server.urllib.request.urlopen",
                return_value=FakeResponse(json.dumps(expected).encode("utf-8")),
            ) as urlopen,
        ):
            result = app_server.sb_request(
                "POST", "lab_requests", payload={"item_code": "SOL-001"}
            )

        request = urlopen.call_args.args[0]
        self.assertEqual(result, expected)
        self.assertEqual(
            request.full_url, "https://db.example.test/rest/v1/lab_requests"
        )
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Apikey"), "test-service-key")
        self.assertEqual(
            request.get_header("Authorization"), "Bearer test-service-key"
        )
        self.assertEqual(
            json.loads(request.data.decode("utf-8")), {"item_code": "SOL-001"}
        )
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 15)

    def test_sb_request_requires_server_configuration(self):
        with (
            patch.object(app_server, "SUPABASE_URL", ""),
            patch.object(app_server, "SUPABASE_SERVICE_ROLE_KEY", ""),
            patch("app_server.urllib.request.urlopen") as urlopen,
        ):
            with self.assertRaisesRegex(app_server.DataStoreError, "configuration"):
                app_server.sb_request("GET", "inventory_position")

        urlopen.assert_not_called()

    def test_sb_request_surfaces_postgrest_http_errors(self):
        error = urllib.error.HTTPError(
            "https://db.example.test/rest/v1/lab_requests",
            409,
            "Conflict",
            {},
            FakeResponse(b'{"message":"duplicate request"}'),
        )
        with (
            patch.object(app_server, "SUPABASE_URL", "https://db.example.test"),
            patch.object(app_server, "SUPABASE_SERVICE_ROLE_KEY", "test-key"),
            patch("app_server.urllib.request.urlopen", side_effect=error),
        ):
            with self.assertRaisesRegex(
                app_server.DataStoreError, "failed \\(409\\).*duplicate request"
            ):
                app_server.sb_request("POST", "lab_requests")

    def test_load_state_maps_database_rows_for_runtime_pages(self):
        inventory_rows = [
            {
                "item_code": "SOL-001",
                "item_name": "Dichloromethane",
                "category": "Solvent",
                "unit": "L",
                "book_soh": 5,
                "usable_soh": 3,
                "open_po_qty": 2,
                "effective_soh": 5,
                "reorder_level": 4,
                "reorder_qty": 10,
                "preferred_vendor": "V01",
                "vendor_name": "Sai Chem",
                "last_price": 118,
                "min_order_value": 10000,
                "expired_flag": "OK",
            }
        ]
        request_rows = [
            {
                "id": 7,
                "item_code": "SOL-001",
                "item_name": "Dichloromethane",
                "qty_stock_unit": 2,
                "stock_unit": "L",
                "project": "RD-101",
                "status": "ACTIVE",
                "created_at": "2026-12-01T10:00:00+00:00",
            },
            {
                "id": 8,
                "item_code": "OFF-CATALOG",
                "qty_stock_unit": None,
                "status": "NEEDS_CLARIFICATION",
            },
        ]
        purchase_order_rows = [
            {"po_id": "PO-DRAFT", "status": "DRAFT", "qty": 5},
            {"po_id": "PO-OPEN", "status": "OPEN", "qty": 8},
            {"po_id": "PO-CLOSED", "status": "CLOSED", "qty": 3},
        ]
        quote_rows = [
            {
                "item_code": "SOL-001",
                "quote_ref": "Q1",
                "vendor": "Sai Chem",
                "rate_ex_gst": 118,
            }
        ]
        transaction_rows = [
            {
                "txn_id": "TXN-1",
                "txn_type": "ISSUE",
                "item_code": "SOL-001",
                "qty": 1,
                "created_at": "2026-12-01T10:00:00+00:00",
            }
        ]
        with patch(
            "app_server.sb_request",
            side_effect=[
                inventory_rows,
                request_rows,
                purchase_order_rows,
                quote_rows,
                transaction_rows,
            ],
        ) as sb_request:
            state = app_server.load_state_from_db()

        self.assertEqual(sb_request.call_count, 5)
        self.assertEqual(state["inventory"][0]["Usable_SOH"], 3.0)
        self.assertEqual(state["requests"][0]["can_fulfill_now"], "YES")
        self.assertEqual(state["requests"][0]["time"], "2026-12-01 10:00:00")
        self.assertEqual(state["requests"][1]["item_code"], "OFF-CATALOG")
        self.assertEqual([po["po_id"] for po in state["draft_pos"]], ["PO-DRAFT"])
        self.assertEqual([po["po_id"] for po in state["open_pos"]], ["PO-OPEN"])
        self.assertEqual(state["quotes"][0]["Quote"], "Q1")
        self.assertEqual(state["live_txns"][0]["txn_id"], "TXN-1")

    def test_load_state_rejects_non_list_database_result(self):
        with patch("app_server.sb_request", side_effect=[{}, [], [], [], []]):
            with self.assertRaisesRegex(
                app_server.DataStoreError, "invalid dataset shape"
            ):
                app_server.load_state_from_db()

    def test_sb_rpc_rejects_non_object_result(self):
        with patch("app_server.sb_request", return_value=[{"po_id": "PO-1"}]):
            with self.assertRaisesRegex(
                app_server.DataStoreError, "invalid response"
            ):
                app_server.sb_rpc("nusynth_draft_po", {})


class FallbackParserUnitTests(unittest.TestCase):
    def setUp(self):
        self.inventory = [
            {
                "Item Code": "SOL-001",
                "Item Name": "Dichloromethane",
                "Unit": "L",
                "Usable_SOH": 3,
                "Reorder_Level": 4,
                "Expired_Flag": "OK",
            },
            {
                "Item Code": "REA-001",
                "Item Name": "Potassium carbonate",
                "Unit": "kg",
                "Usable_SOH": 1,
                "Reorder_Level": 2,
                "Expired_Flag": "OK",
            },
            {
                "Item Code": "SOL-007",
                "Item Name": "Acetone",
                "Unit": "L",
                "Usable_SOH": 10,
                "Reorder_Level": 5,
                "Expired_Flag": "OK",
            },
        ]

    def test_fallback_maps_alias_converts_units_and_extracts_project(self):
        result = app_server.fallback_parse_whatsapp(
            "Need 500 g potassium carbonate for PROJECT-ALPHA",
            "Anitha",
            self.inventory,
            ["PROJECT-ALPHA"],
        )
        request = result["requests"][0]

        self.assertEqual(request["item_code"], "REA-001")
        self.assertEqual(request["qty_stock_unit"], 0.5)
        self.assertEqual(request["stock_unit"], "kg")
        self.assertEqual(request["project"], "PROJECT-ALPHA")
        self.assertEqual(request["status"], "ACTIVE")

    def test_fallback_flags_ambiguous_pack_size(self):
        result = app_server.fallback_parse_whatsapp(
            "Need 2 tins acetone for PROJECT-BETA",
            "Kavya",
            self.inventory,
            ["PROJECT-BETA"],
        )
        request = result["requests"][0]

        self.assertIsNone(request["qty_stock_unit"])
        self.assertTrue(request["pack_info"]["ambiguous"])
        self.assertEqual(request["project"], "PROJECT-BETA")
        self.assertEqual(request["status"], "NEEDS_CLARIFICATION")

    def test_fallback_flags_unknown_item_and_missing_project(self):
        result = app_server.fallback_parse_whatsapp(
            "Need 10 g CDCl3", "Kavya", self.inventory
        )
        request = result["requests"][0]

        self.assertEqual(request["item_code"], "OFF-CATALOG")
        self.assertIsNone(request["project"])
        self.assertEqual(request["status"], "NEEDS_CLARIFICATION")
        self.assertIn("live catalog", request["human_check"])


class AppHTTPIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app_server.AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:{}".format(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request_json(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def sample_state(self):
        return {
            "today": app_server.today_str(),
            "projects": ["RD-101"],
            "inventory": [
                {
                    "Item Code": "SOL-001",
                    "Item Name": "Dichloromethane",
                    "Unit": "L",
                    "Usable_SOH": 3,
                    "Reorder_Level": 4,
                    "Expired_Flag": "OK",
                }
            ],
            "draft_pos": [],
            "open_pos": [],
            "requests": [],
            "quotes": [],
            "live_txns": [],
        }

    def test_state_route_returns_503_when_database_fails(self):
        with patch(
            "app_server.load_state_from_db",
            side_effect=app_server.DataStoreError("database unavailable"),
        ):
            status, body = self.request_json("GET", "/api/state")

        self.assertEqual(status, 503)
        self.assertEqual(body["source"], "Supabase")
        self.assertEqual(body["error"], "Live database data unavailable")

    def test_state_route_returns_loaded_database_state(self):
        expected = self.sample_state()
        with patch("app_server.load_state_from_db", return_value=expected):
            status, body = self.request_json("GET", "/api/state")

        self.assertEqual(status, 200)
        self.assertEqual(body, expected)

    def test_home_route_serves_static_application(self):
        with urllib.request.urlopen(self.base_url + "/", timeout=5) as response:
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            body = response.read().decode("utf-8")

        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn("<html", body.lower())

    def test_parse_whatsapp_uses_fallback_and_adds_stock_check(self):
        with (
            patch("app_server.load_state_from_db", return_value=self.sample_state()),
            patch.dict("os.environ", {"GROQ_API_KEY": ""}),
            patch("app_server.call_groq_json") as call_groq_json,
        ):
            status, body = self.request_json(
                "POST",
                "/api/parse_whatsapp",
                {
                    "message": "Need 2 L Dichloromethane for RD-101",
                    "requester": "Anitha",
                },
            )

        request = body["requests"][0]
        self.assertEqual(status, 200)
        self.assertEqual(body["engine"], "database_catalog_fallback")
        self.assertEqual(request["item_code"], "SOL-001")
        self.assertEqual(request["can_fulfill"], True)
        self.assertEqual(request["usable_soh"], 3)
        call_groq_json.assert_not_called()

    def test_parse_whatsapp_calls_groq_when_request_key_is_supplied(self):
        response = {
            "requests": [
                {
                    "item_code": "SOL-001",
                    "qty_stock_unit": 2,
                    "status": "ACTIVE",
                }
            ]
        }
        with (
            patch("app_server.load_state_from_db", return_value=self.sample_state()),
            patch.dict("os.environ", {"GROQ_API_KEY": ""}),
            patch("app_server.call_groq_json", return_value=response) as call_groq_json,
        ):
            status, body = self.request_json(
                "POST",
                "/api/parse_whatsapp",
                {
                    "message": "Need 2 L DCM for RD-101",
                    "requester": "Anitha",
                    "groq_api_key": "test-key",
                },
            )

        self.assertEqual(status, 200)
        self.assertEqual(body["requests"][0]["can_fulfill"], True)
        self.assertEqual(body["requests"][0]["usable_soh"], 3)
        self.assertIn("Groq API", body["engine"])
        self.assertEqual(
            call_groq_json.call_args.kwargs["api_key"], "test-key"
        )

    def test_parse_whatsapp_returns_503_if_state_cannot_be_loaded(self):
        with patch(
            "app_server.load_state_from_db",
            side_effect=app_server.DataStoreError("database unavailable"),
        ):
            status, body = self.request_json(
                "POST", "/api/parse_whatsapp", {"message": "Need DCM"}
            )

        self.assertEqual(status, 503)
        self.assertEqual(body["source"], "Supabase")

    def test_mutation_routes_are_disabled_by_default(self):
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", False),
            patch("app_server.sb_rpc") as sb_rpc,
        ):
            status, body = self.request_json(
                "POST", "/api/issue", {"item_code": "SOL-001", "qty": 1}
            )

        self.assertEqual(status, 403)
        self.assertIn("writes are disabled", body["error"])
        sb_rpc.assert_not_called()

    def test_issue_route_calls_rpc_and_returns_refreshed_state(self):
        expected_state = self.sample_state()
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", True),
            patch(
                "app_server.sb_rpc",
                return_value={"txn_id": "TXN-1", "auto_po": "PO-1"},
            ) as sb_rpc,
            patch("app_server.load_state_from_db", return_value=expected_state),
        ):
            status, body = self.request_json(
                "POST",
                "/api/issue",
                {
                    "item_code": "SOL-001",
                    "qty": 1.5,
                    "project": "RD-101",
                    "requester": "Anitha",
                },
            )

        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["txn_id"], "TXN-1")
        self.assertEqual(body["auto_po"], {"po_id": "PO-1"})
        self.assertEqual(body["state"], expected_state)
        sb_rpc.assert_called_once_with(
            "nusynth_issue_stock",
            {
                "p_item_code": "SOL-001",
                "p_qty": 1.5,
                "p_project": "RD-101",
                "p_requester": "Anitha",
            },
        )

    def test_issue_route_maps_stock_conflict_to_409(self):
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", True),
            patch(
                "app_server.sb_rpc",
                side_effect=app_server.DataStoreError("insufficient stock"),
            ),
        ):
            status, body = self.request_json(
                "POST", "/api/issue", {"item_code": "SOL-001", "qty": 1}
            )

        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "insufficient stock")

    def test_issue_route_does_not_hide_committed_write_if_refresh_fails(self):
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", True),
            patch("app_server.sb_rpc", return_value={"txn_id": "TXN-1"}),
            patch(
                "app_server.load_state_from_db",
                side_effect=app_server.DataStoreError("refresh unavailable"),
            ),
        ):
            status, body = self.request_json(
                "POST", "/api/issue", {"item_code": "SOL-001", "qty": 1}
            )

        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertIsNone(body["state"])
        self.assertEqual(body["refresh_error"], "refresh unavailable")

    def test_draft_po_route_calls_rpc_and_returns_refreshed_state(self):
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", True),
            patch("app_server.sb_rpc", return_value={"po_id": "PO-1"}) as sb_rpc,
            patch("app_server.load_state_from_db", return_value=self.sample_state()),
        ):
            status, body = self.request_json(
                "POST",
                "/api/draft_po",
                {"item_code": "SOL-001", "qty": "5", "reason": "Low stock"},
            )

        self.assertEqual(status, 200)
        self.assertEqual(body["po_id"], "PO-1")
        self.assertEqual(
            sb_rpc.call_args.args,
            (
                "nusynth_draft_po",
                {
                    "p_item_code": "SOL-001",
                    "p_qty": 5.0,
                    "p_expected_date": app_server.today_str(),
                    "p_reason": "Low stock",
                },
            ),
        )

    def test_approve_po_route_calls_rpc(self):
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", True),
            patch("app_server.sb_rpc", return_value={"po_no": "PO-2026-001"}) as sb_rpc,
            patch("app_server.load_state_from_db", return_value=self.sample_state()),
        ):
            status, body = self.request_json(
                "POST",
                "/api/approve_po",
                {"po_id": "PO-1", "actor": "Manager"},
            )

        self.assertEqual(status, 200)
        self.assertEqual(body["po_no"], "PO-2026-001")
        self.assertEqual(
            sb_rpc.call_args.args,
            (
                "nusynth_approve_po",
                {"p_po_id": "PO-1", "p_actor": "Manager"},
            ),
        )

    def test_receive_grn_route_calls_rpc_with_receipt_options(self):
        rpc_result = {"txn_id": "TXN-2", "hold": True, "recv": 2.5}
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", True),
            patch("app_server.sb_rpc", return_value=rpc_result) as sb_rpc,
            patch("app_server.load_state_from_db", return_value=self.sample_state()),
        ):
            status, body = self.request_json(
                "POST",
                "/api/receive_grn",
                {
                    "po_id": "PO-1",
                    "recv_qty": "2.5",
                    "hold": True,
                    "actor": "Stores",
                },
            )

        self.assertEqual(status, 200)
        self.assertEqual(body["txn_id"], "TXN-2")
        self.assertTrue(body["hold"])
        self.assertEqual(body["recv"], 2.5)
        self.assertEqual(
            sb_rpc.call_args.args,
            (
                "nusynth_receive_grn",
                {
                    "p_po_id": "PO-1",
                    "p_recv_qty": 2.5,
                    "p_hold": True,
                    "p_actor": "Stores",
                },
            ),
        )

    def test_receive_grn_rejects_invalid_quantity_before_rpc(self):
        with (
            patch.object(app_server, "DEMO_WRITES_ENABLED", True),
            patch("app_server.sb_rpc") as sb_rpc,
        ):
            status, body = self.request_json(
                "POST",
                "/api/receive_grn",
                {"po_id": "PO-1", "recv_qty": "not-a-number"},
            )

        self.assertEqual(status, 400)
        self.assertIn("could not convert", body["error"])
        sb_rpc.assert_not_called()

    def test_reset_route_is_disabled_without_mutating_database(self):
        with patch("app_server.sb_rpc") as sb_rpc:
            status, body = self.request_json("POST", "/api/reset", {})

        self.assertEqual(status, 403)
        self.assertIn("Reset is disabled", body["error"])
        sb_rpc.assert_not_called()

    def test_unknown_route_returns_404(self):
        with self.assertRaises(urllib.error.HTTPError) as raised:
            urllib.request.urlopen(self.base_url + "/not-a-route", timeout=5)

        self.assertEqual(raised.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
