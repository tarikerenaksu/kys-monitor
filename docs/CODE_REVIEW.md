# Architecture & Implementation Notes

This document summarizes the internal architecture, hardware considerations, Flash/memory discipline, and HTTP API contract of KYS Monitor (`v2.0.0`).

## High-Level Structure

To keep ESP32-S3 deployment simple (upload only `main.py` and `index.html`), the entire firmware lives cleanly in `main.py` divided into self-contained sections:

1. **Platform Compatibility Layer** — Safe fallbacks for `ujson`, `network`, `machine`, `urequests`, `ssl`, `ticks_ms`/`sleep_ms`, and `EPOCH_OFFSET` (normalizing MicroPython's 2000-01-01 epoch to Unix epoch 1970-01-01). This allows running the full unit test suite natively on desktop Python 3 while using zero-overhead native primitives on ESP32-S3 MicroPython.
2. **RGB LED State Machine** — Board-specific SPI WS2812 driver on GPIO48 (SCK GPIO39, 3.2 MHz, 1/12 brightness). Uses a central declarative priority resolver (`led_sync`) so SPI writes occur **only when the resolved color actually changes**:
   `Unread changes (Green) > Error (Red) > Login (Yellow) > Check (Blue) > Idle (Off)`.
3. **Settings & Flash Persistence** — Atomic temp-file writes (`*.tmp` → `os.rename`) with conditional snapshots (`save_monitor_state`, `has_data_changed`, `rebuild_cached_classification`) to minimize Flash wear. Runtime flags (`force_check`, `force_reconnect`, `force_relogin`) stay in RAM and are never persisted to Flash.
4. **Raw TLS Login & Session Management** — Login GET and POST use a dedicated streaming TLS helper (`_https_raw_request`) so every repeated `Set-Cookie` header is captured cleanly without being overwritten by `urequests.headers` dicts or corrupted by commas in `Expires` attributes. `extract_csrf` inspects the `<input>` tag regardless of `name`/`value` attribute order.
5. **Status Classification** — Word-boundary normalized matching (`_tokenize_padded`) avoids substring false positives (such as `"inceleniyor"` matching `"elen"`). Current `status` and `is_eliminated` take precedence over historical `movements`, and only past years (`year < current_year`) without an explicit outcome fall back to `fail`.
6. **Competition Detail Parser & Cache** — Zero-regex HTML extraction tailored to MicroPython memory limits. Details are keyed by `record_id` in `t3_competition_details.json` (with backwards-compatible fallback for older program-keyed entries), preserving newlines in judge feedback and grouping multiple evaluation stages (`DTR`, `ÖDR`, `Video`, `Proje Sunum`, etc.).
7. **Non-Blocking HTTP Server & Main Loop** — Reads full split-packet headers/bodies up to strict bounds (8 KB header / 32 KB body), strips query strings, URL-decodes path params, streams `index.html` and JSON files in 1 KB chunks with `Content-Length`, and serves `204 No Content` for `/favicon.ico`. Error backoffs use `sleep_with_web()` or the main loop timer so the dashboard remains responsive even during Wi-Fi/login failures.

## HTTP API Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | Streams `index.html` from Flash in 1 KB chunks |
| `GET` | `/favicon.ico` | Returns `204 No Content` |
| `GET` | `/api/state` | Live monitor status, counters, timestamps, version, free RAM |
| `GET` | `/api/applications` | Streams `t3_applications.json` |
| `GET` | `/api/competitions` | Streams `t3_competitions.json` |
| `GET` | `/api/changes` | Streams `t3_changes.json` (unread + read history) |
| `POST` | `/api/changes/<id>/read` | Marks a single change as read (preserved for adaptive histogram) |
| `POST` | `/api/changes/read-all` | Marks all changes as read |
| `POST` | `/api/changes/clear` | Deletes `t3_changes.json` history |
| `GET` | `/api/certificates` | Returns `{visible, hidden, total, hidden_total}` |
| `GET` | `/api/certificates/download/<id>` | Proxies certificate file via active T3 session (auto-relogin on 401/403) |
| `POST` | `/api/certificates/hide` | Hides certificate `{id}` |
| `POST` | `/api/certificates/restore` | Restores hidden certificate `{id}` |
| `GET` | `/api/competition-detail/<id>` | Returns cached detail or fetches live from T3 KYS |
| `POST` | `/api/competition-detail/<id>/refresh` | Forces live re-fetch of competition detail |
| `GET` | `/api/settings` | Returns current settings with passwords masked (`*_configured`) |
| `POST` | `/api/settings` | Updates settings (empty password fields preserve stored secrets) |
| `POST` | `/api/update-now` | Queues an immediate check cycle |

## Memory & Flash Guidelines

- Call `gc.collect()` around TLS handshakes, HTML parsing, and JSON serialization.
- Never load `index.html` or large cached JSON files into RAM just to serve them; stream in 1 KB–2 KB chunks.
- Guard every Flash write behind an actual state/content diff so idle polls perform zero Flash writes.
- Never overwrite cached `t3_state.json` / `t3_applications.json` if the upstream API transiently returns an empty list while previous records exist.

## Local Automated Testing

Run the unit and integration test suite on any Python 3 environment:

```bash
python -m unittest discover -s tests -v
```
