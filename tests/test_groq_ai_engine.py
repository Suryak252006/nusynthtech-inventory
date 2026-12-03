import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import groq_ai_engine


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self.body).encode("utf-8")


class CallGroqJsonTests(unittest.TestCase):
    def setUp(self):
        self.cache_dir = tempfile.TemporaryDirectory()
        self.cache_patch = patch.object(
            groq_ai_engine, "CACHE_DIR", Path(self.cache_dir.name)
        )
        self.cache_patch.start()
        self.addCleanup(self.cache_patch.stop)
        self.addCleanup(self.cache_dir.cleanup)

    def test_lab_prompt_uses_live_catalog_projects_and_current_date(self):
        prompt = groq_ai_engine.build_lab_request_system_prompt(
            "2031-04-05",
            [
                {
                    "item_code": "SKU-987",
                    "item_name": "Example Solvent",
                    "stock_unit": "L",
                }
            ],
            ["PROJECT-ALPHA"],
        )

        self.assertIn("Current date: 2031-04-05", prompt)
        self.assertIn('"item_code": "SKU-987"', prompt)
        self.assertIn('"stock_unit": "L"', prompt)
        self.assertIn('"PROJECT-ALPHA"', prompt)
        self.assertNotIn("RD-101", prompt)

    def test_sends_deterministic_json_request_and_returns_parsed_response(self):
        model_result = {
            "requests": [
                {
                    "item_code": "SOL-001",
                    "qty_stock_unit": 2.0,
                    "stock_unit": "L",
                    "project": "RD-101",
                    "needed_by": "2026-11-29",
                    "status": "ACTIVE",
                    "human_check": "",
                }
            ]
        }
        response_body = {
            "choices": [{"message": {"content": json.dumps(model_result)}}]
        }
        system_prompt = groq_ai_engine.LAB_REQUEST_SYSTEM_PROMPT
        user_prompt = (
            "Message from Anitha on 2026-12-01: Need 2 L MDC for RD-101 tomorrow."
        )

        with patch(
            "groq_ai_engine.urllib.request.urlopen",
            return_value=FakeResponse(response_body),
        ) as urlopen:
            result = groq_ai_engine.call_groq_json(
                system_prompt, user_prompt, api_key="test-key", use_cache=False
            )

        self.assertEqual(result, model_result)
        request = urlopen.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request.full_url, groq_ai_engine.GROQ_API_URL)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(payload["model"], groq_ai_engine.DEFAULT_MODEL)
        self.assertEqual(payload["temperature"], 0.0)
        self.assertEqual(payload["seed"], 42)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(
            payload["messages"],
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 45)

    def test_returns_cached_json_without_calling_api(self):
        expected = {
            "requests": [
                {
                    "item_code": "OFF-CATALOG",
                    "qty_stock_unit": None,
                    "human_check": "Confirm the quantity.",
                }
            ]
        }
        response_body = {
            "choices": [{"message": {"content": json.dumps(expected)}}]
        }

        with patch(
            "groq_ai_engine.urllib.request.urlopen",
            return_value=FakeResponse(response_body),
        ) as urlopen:
            first = groq_ai_engine.call_groq_json(
                groq_ai_engine.LAB_REQUEST_SYSTEM_PROMPT,
                "Message from Kavya: Need 10 g ampoules CDCl3.",
                api_key="test-key",
            )
            second = groq_ai_engine.call_groq_json(
                groq_ai_engine.LAB_REQUEST_SYSTEM_PROMPT,
                "Message from Kavya: Need 10 g ampoules CDCl3.",
            )

        self.assertEqual(first, expected)
        self.assertEqual(second, expected)
        urlopen.assert_called_once()

    def test_raises_when_api_key_is_missing_and_cache_is_disabled(self):
        with patch.dict("os.environ", {}, clear=True):
            with patch("groq_ai_engine.urllib.request.urlopen") as urlopen:
                with self.assertRaisesRegex(RuntimeError, "GROQ_API_KEY"):
                    groq_ai_engine.call_groq_json(
                        "system", "user", use_cache=False
                    )

        urlopen.assert_not_called()

    def test_invalid_model_json_is_reported_and_not_cached(self):
        response_body = {
            "choices": [{"message": {"content": "not valid json"}}]
        }
        system_prompt = "system"
        user_prompt = "user"

        with patch(
            "groq_ai_engine.urllib.request.urlopen",
            return_value=FakeResponse(response_body),
        ) as urlopen:
            for _ in range(2):
                with self.assertRaises(json.JSONDecodeError):
                    groq_ai_engine.call_groq_json(
                        system_prompt, user_prompt, api_key="test-key"
                    )

        self.assertEqual(urlopen.call_count, 2)


if __name__ == "__main__":
    unittest.main()
