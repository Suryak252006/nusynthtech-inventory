# Runtime AI Prompt Contract

## Lab request parsing

The live prompt is assembled for each request in `groq_ai_engine.py`. It contains:

- The current date from the app's Asia/Kolkata clock.
- The item codes, names, and stock units returned by the current `inventory_position` rows.
- Known project values derived from saved `lab_requests`; this list is context, not a hard-coded allow-list.
- The lab message and requester.

The parser must select catalog items from the supplied data, preserve unknown items as `OFF-CATALOG`, convert only unambiguous quantities to the supplied stock unit, flag missing or uncertain project/date/quantity information, and distinguish active, duplicate, cancelled, and clarification-needed requests. It returns JSON for display and confirmation; it does not write parsed results to the database.

The schema example in the code is a shape only. It must not be used as live inventory, project, date, vendor, or quote data.

## Model, cache, and reliability

`GROQ_MODEL` can select an account-accessible model; the default is `openai/gpt-oss-20b`, which was verified against the configured account. Temperature and seed are set in the request, and the SHA-256 cache reuses a response only for an identical model, prompt, and message. This improves repeatability for cache hits; it does not guarantee that uncached model output is perfectly deterministic or correct.

If no Groq key is configured or a request fails, the fallback uses only the live catalog. It deliberately does not maintain a second hard-coded alias map or assume fixed pack sizes. Review the parsed values before issuing stock.

## Vendor quotes

The dashboard currently reads already-normalized quote rows from `vendor_quotes`. There is no live AI quote-import endpoint. Quote ingestion and any needed raw quote fields must be designed against an agreed database schema before implementation; this prompt document does not imply that feature exists.
