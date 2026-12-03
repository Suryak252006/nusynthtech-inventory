import os
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch

import app_server


RUN_INTEGRATION = os.environ.get("NUSYNTH_RUN_SUPABASE_INTEGRATION") == "1"


@unittest.skipUnless(
    RUN_INTEGRATION,
    "Set NUSYNTH_RUN_SUPABASE_INTEGRATION=1 to run against local Supabase.",
)
class LocalSupabaseReadIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = os.environ.get("NUSYNTH_TEST_SUPABASE_URL", "").rstrip("/")
        key = os.environ.get("NUSYNTH_TEST_SUPABASE_SERVICE_ROLE_KEY", "").strip()
        if not url or not key:
            raise RuntimeError(
                "Set NUSYNTH_TEST_SUPABASE_URL and "
                "NUSYNTH_TEST_SUPABASE_SERVICE_ROLE_KEY."
            )

        hostname = urlsplit(url).hostname
        if hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError(
                "Integration tests are read-only and restricted to a local "
                "Supabase URL; remote database URLs are refused."
            )

        cls.url = url
        cls.key = key

    def test_app_can_read_all_dashboard_tables_from_local_supabase(self):
        with (
            patch.object(app_server, "SUPABASE_URL", self.url),
            patch.object(app_server, "SUPABASE_SERVICE_ROLE_KEY", self.key),
        ):
            state = app_server.load_state_from_db()

        self.assertEqual(
            set(state),
            {
                "today",
                "projects",
                "inventory",
                "draft_pos",
                "open_pos",
                "requests",
                "quotes",
                "live_txns",
            },
        )
        for key in ("inventory", "draft_pos", "open_pos", "requests", "quotes", "live_txns"):
            self.assertIsInstance(state[key], list)


if __name__ == "__main__":
    unittest.main()
