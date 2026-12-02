"""Read-only regression tests: mock all upstream HTTP and never write to Supabase."""
import io
import json
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch, MagicMock
import app_server as app


class DatabaseRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.config = patch.multiple(app, SUPABASE_URL="https://example.invalid", SUPABASE_SERVICE_ROLE_KEY="fake-key")
        self.config.start()
        self.addCleanup(self.config.stop)

    def test_read_retries_transient_error(self):
        good = MagicMock()
        good.__enter__.return_value.read.return_value = b'[{"item_code":"TEST"}]'
        error = urllib.error.HTTPError("https://example.invalid", 503, "unavailable", {}, io.BytesIO(b"{}"))
        with patch.object(app.urllib.request, "urlopen", side_effect=[error, good]) as call, patch.object(app.time, "sleep"):
            self.assertEqual(app.sb_request("GET", "inventory_position"), [{"item_code": "TEST"}])
            self.assertEqual(call.call_count, 2)

    def test_writes_never_retry_after_timeout(self):
        with patch.object(app.urllib.request, "urlopen", side_effect=TimeoutError("timed out")) as call:
            with self.assertRaises(app.DataStoreError):
                app.sb_request("POST", "rpc/nusynth_issue_stock", payload={})
            self.assertEqual(call.call_count, 1)

    def test_auth_error_not_retried(self):
        error = urllib.error.HTTPError("https://example.invalid", 401, "unauthorized", {}, io.BytesIO(b"{}"))
        with patch.object(app.urllib.request, "urlopen", side_effect=error) as call:
            with self.assertRaises(app.DataStoreError):
                app.sb_request("GET", "inventory_position")
            self.assertEqual(call.call_count, 1)

    def test_server_remains_available_and_recovers(self):
        server = app.HTTPServer(("127.0.0.1", 0), app.AppHandler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)

        def get(path):
            url = "http://127.0.0.1:" + str(server.server_port) + path
            try:
                with urllib.request.urlopen(url, timeout=3) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                return error.code, json.load(error)

        with patch.object(app, "load_state_from_db", side_effect=app.DataStoreError("temporary outage")):
            self.assertEqual(get("/healthz")[0], 200)
            self.assertEqual(get("/readyz")[0], 503)
            self.assertEqual(get("/api/state")[0], 503)
        with patch.object(app, "load_state_from_db", return_value={"inventory": []}):
            self.assertEqual(get("/readyz")[0], 200)
            self.assertEqual(get("/api/state"), (200, {"inventory": []}))


if __name__ == "__main__":
    unittest.main()
