"""
NuSynthTech — Deterministic Groq AI Engine (Level 3 & Level 4)
Uses Groq Chat Completions API (OpenAI-compatible) with:
  - temperature = 0.0
  - seed = 42
  - response_format = {"type": "json_object"}
  - SHA-256 input-hash disk cache for 100% repeatability on identical inputs.
"""

import os
import json
import hashlib
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any, Dict, List, Optional

CACHE_DIR = Path("/home/user/nusynthtech/cache_groq")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "llama-3.3-70b-versatile"

LAB_REQUEST_SYSTEM_PROMPT = """You are a deterministic chemical R&D inventory parser for NuSynthTech.
Reference date ("today"): 2026-12-01 (Tuesday).
Convert messy lab WhatsApp messages into strict JSON.

Rules:
1. Map item names/aliases (DCM/MDC -> SOL-001, K2CO3/pot carbonate -> REA-001, THF -> SOL-006, MeOH -> SOL-002, EA -> SOL-004, Silica gel -> REA-018, Pd/C 10% -> REA-013, ACN -> SOL-009, Thionyl chloride -> REA-010, TLC plates -> CON-003, Toluene -> SOL-005, Hydrazine hydrate -> REA-020, Nitrile gloves M -> CON-001, Nitrile gloves L -> CON-002).
2. If an item is NOT in Item Master (e.g., Celite, CDCl3), set item_code = "OFF-CATALOG" and add a human_check flag.
3. Convert all quantities to the Item Master stock unit (g -> kg / 1000; mL -> L / 1000). If ambiguous (e.g. "1 bottle", "same as last week", "10 g ampoules"), set qty_stock_unit = null and add a human_check flag.
4. Normalize project codes to RD-101..RD-104. If missing, set project = null and flag.
5. Resolve relative dates against message timestamp & today=2026-12-01 (Tue):
   - "28-Nov ... tomorrow morning" -> "2026-11-29"
   - "28-Nov ... Monday tak" -> "2026-11-30"
   - "30-Nov ... next Thursday" -> "2026-12-03" (or flag if ambiguous between 3-Dec and 10-Dec)
6. Detect duplicates (e.g. Rohit repeating Anitha's request) and cancellations (e.g. Rohit cancelling THF).

Return ONLY valid JSON:
{
  "requests": [
    {
      "msg_id": 1,
      "requester": "Anitha",
      "item_code": "SOL-001",
      "item_name": "Dichloromethane",
      "qty_stock_unit": 2.0,
      "stock_unit": "L",
      "project": "RD-101",
      "needed_by": "2026-11-29",
      "status": "ACTIVE | DUPLICATE | CANCELLED | NEEDS_CLARIFICATION",
      "human_check": "string or empty"
    }
  ]
}"""

VENDOR_QUOTE_SYSTEM_PROMPT = """You are a deterministic chemical procurement analyst for NuSynthTech.
Extract all line items from raw vendor quotes (email, WhatsApp, website screenshot, PDF) into strict JSON.

Rules:
1. Extract vendor_name, quote_id, quote_date, item_code, raw_price, raw_unit, gst_included (boolean), pack_size, moq, freight_terms, lead_time_days, payment_terms.
2. Do NOT do final division/density math in prose—extract exact numeric fields so Python computes exact ex-GST Rs/stock_unit and landed cost deterministically.

Return ONLY valid JSON:
{
  "quote_lines": [
    {
      "quote_id": "Q1",
      "vendor_code": "V01",
      "vendor_name": "Sai Chem Traders",
      "item_code": "SOL-002",
      "raw_price_rs": 82.0,
      "price_basis_qty": 1.0,
      "price_basis_unit": "L",
      "gst_included": false,
      "gst_rate_pct": 18.0,
      "pack_size": "2.5 L amber bottle",
      "moq_note": "None (MOV Rs 10,000)",
      "freight_rs": 600.0,
      "freight_free_above_rs": 25000.0,
      "lead_time_days": 3,
      "payment_terms": "100% Advance"
    }
  ]
}"""


def _cache_key(system_prompt: str, user_prompt: str, model: str) -> str:
    h = hashlib.sha256(f"{model}||{system_prompt}||{user_prompt}".encode("utf-8")).hexdigest()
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
        cache_file.write_text(json.dumps(parsed, indent=2), encoding="utf-8")
    return parsed
