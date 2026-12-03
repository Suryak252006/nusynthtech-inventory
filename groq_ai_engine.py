"""
NuSynthTech — Deterministic Groq AI Engine (Level 3 & Level 4)
Uses Groq Chat Completions API (OpenAI-compatible) with:
  - temperature = 0.0
  - seed = 42
  - response_format = {"type": "json_object"}
  - SHA-256 input-hash disk cache for 100% repeatability on identical inputs.
"""

import json
import hashlib
import urllib.request
from typing import Any, Dict, Optional

from config import CACHE_DIR, DEFAULT_MODEL

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

LAB_REQUEST_SYSTEM_PROMPT = """You are a chemical R&D inventory parser for NuSynthTech.
Convert messy lab WhatsApp messages into strict JSON using the live inventory catalog and known projects supplied below.

Rules:
1. Select an item only from the supplied catalog. Match common names and aliases to catalog items; otherwise use item_code = "OFF-CATALOG" and explain in human_check.
2. Use the stock_unit supplied for the matched item. Convert quantities only when the conversion is unambiguous. For unknown pack sizes or unclear quantities, set qty_stock_unit = null and explain in human_check.
3. Extract project codes as written. If absent, set project = null and add a human_check flag. Known projects are reference data, not an exhaustive allow-list; flag an unrecognized project for review.
4. Resolve relative dates using the current date and any timestamp contained in the message. If ambiguous, set needed_by = null and explain in human_check.
5. Detect duplicate requests and cancellations. Preserve the message ID for every extracted line.

Return ONLY valid JSON:
{
  "requests": [
    {
      "msg_id": "message id",
      "requester": "requester name",
      "item_code": "catalog code or OFF-CATALOG",
      "item_name": "catalog item name or supplied name",
      "qty_stock_unit": null,
      "stock_unit": "catalog stock unit",
      "project": null,
      "needed_by": null,
      "status": "ACTIVE | DUPLICATE | CANCELLED | NEEDS_CLARIFICATION",
      "human_check": "explanation or empty"
    }
  ]
}

Current date: {today}
Known project codes: {projects}
Live inventory catalog (item_code, item_name, stock_unit):
{catalog}"""


def build_lab_request_system_prompt(
    today: str, catalog: list, projects: list
) -> str:
    return (
        LAB_REQUEST_SYSTEM_PROMPT.replace("{today}", today)
        .replace("{projects}", json.dumps(projects, ensure_ascii=False))
        .replace("{catalog}", json.dumps(catalog, ensure_ascii=False))
    )




def _cache_key(system_prompt: str, user_prompt: str, model: str) -> str:
    h = hashlib.sha256(
        f"{model}||{system_prompt}||{user_prompt}".encode("utf-8")
    ).hexdigest()
    return h


def call_groq_json(
    system_prompt: str,
    user_prompt: str,
    model: str = DEFAULT_MODEL,
    api_key: Optional[str] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Call Groq API in deterministic JSON mode with SHA-256 disk caching."""
    key = _cache_key(system_prompt, user_prompt, model)
    cache_file = CACHE_DIR / f"{key}.json"
    if use_cache and cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    import os

    token = api_key or os.environ.get("GROQ_API_KEY", "").strip()
    if not token:
        raise RuntimeError("GROQ_API_KEY not set in environment.")

    payload = {
        "model": model,
        "temperature": 0.0,
        "seed": 42,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    req = urllib.request.Request(
        GROQ_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "NuSynthTech-Inventory-Agent/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        content = body["choices"][0]["message"]["content"]
        parsed = json.loads(content)

    if use_cache:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(parsed, indent=2), encoding="utf-8")
    return parsed
