# Architecture & Implementation Notes

This document summarizes the internal architecture, TLS 1.3 firmware requirement, hardware considerations, Flash/memory discipline, and HTTP API contract of KYS Monitor (`v2.0.0`).

## TLS 1.3 Firmware Requirement

`t3kys.com` enforces **TLS 1.3** (`TLS_AES_256_GCM_SHA384`) and rejects TLS 1.2 handshakes (`MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE / -30592`). Because official pre-built MicroPython ESP32-S3 binaries ship with TLS 1.2 only, this repository provides:

- A reproducible GitHub Actions builder at [`.github/workflows/build-esp32s3-tls13.yml`](../.github/workflows/build-esp32s3-tls13.yml) using `espressif/idf:v5.5.6` with `CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y` enabled alongside TLS 1.2.
- Prebuilt `ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin` firmware attached to each [GitHub Release](https://github.com/tarikerenaksu/kys-monitor/releases/latest).

## High-Level Structure

To keep ESP32-S3 deployment simple (upload only `main.py` and `index.html`), the entire firmware lives cleanly in `main.py` divided into self-contained sections:

1. **Platform Compatibility Layer** — Safe fallbacks for `ujson`, `network`, `machine`, `urequests`, `ssl`, `ticks_ms`/`sleep_ms`, and `EPOCH_OFFSET` (normalizing MicroPython's 2000-01-01 epoch to Unix epoch 1970-01-01). This allows running the full unit test suite natively on desktop Python 3 while using zero-overhead native primitives on ESP32-S3 MicroPython.
2. **RGB LED State Machine** — Board-specific SPI WS2812 driver on GPIO48 (SCK GPIO39, 3.2 MHz, 1/12 brightness). Uses a central declarative priority resolver (`led_sync`) so SPI writes occur **only when the resolved color actually changes**:
   `Unread changes (Green) > Error (Red) > Login (Yellow) > Check (Blue) > Idle (Off)`.
3. **Settings & Flash Persistence** — Atomic temp-file writes (`*.tmp` → `os.rename`) with conditional snapshots (`save_monitor_state`, `has_data_changed`, `rebuild_cached_classification`) to minimize Flash wear. Runtime flags (`force_check`, `force_reconnect`, `force_relogin`) stay in RAM and are never persisted to Flash.
4. **Raw TLS Login & Session Management** — Login GET and POST use a dedicated streaming TLS helper (`_https_raw_request`) so every repeated `Set-Cookie` header is captured cleanly without being overwritten by `urequests.headers` dicts or corrupted by commas in `Expires` attributes. `extract_csrf` inspects the `<input>` tag regardless of `name`/`value` attribute order, and `_wrap_tls_socket` reports a clear diagnostic if run on a TLS 1.2-only firmware.
5. **Status Classification** — Word-boundary normalized matching (`_tokenize_padded`) avoids substring false positives (such as `"inceleniyor"` matching `"elen"`) while accurately classifying `"elendi"`, `"elenmiş"`, `"elenenler"`, and `is_eliminated=True`. Current `status` takes precedence over historical `movements`, and only past years (`year < current_year`) without an explicit outcome fall back to `fail`.
6. **Fast Bytes-Based Competition Detail Parser & Cache** — MicroPython's `str.find(sub, pos)` scans UTF-8 codepoints from offset 0 (`O(pos)` per call), which caused severe slowdowns on 200 KB+ detail pages. `parse_competition_detail_html` converts to `bytes` and uses bounded `bytes.find()` windows (`O(1)` offset indexing), preserves newlines in judge feedback, and groups multiple evaluation stages (`DTR`, `ÖDR`, `Video`, `Proje Sunum`, etc.). Details are keyed by `record_id` in `t3_competition_details.json` and fetched on demand on first click so initial boot completes in ~20s.
7. **Non-Blocking HTTP Server & Main Loop** — Reads full split-packet headers/bodies up to strict bounds (8 KB header / 32 KB body), ignores idle speculative-socket timeouts cleanly without sending spurious `500` responses, strips query strings, URL-decodes path params, streams `index.html` and JSON files in 1 KB chunks with `Content-Length`, and serves `204 No Content` for `/favicon.ico`. Error backoffs use `sleep_with_web()` or the main loop timer so the dashboard remains responsive even during Wi-Fi/login failures.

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
| `GET` | `/api/certificates/download/<id>` | Proxies certificate file via active session (auto-relogin on 401/403) |
| `POST` | `/api/certificates/hide` | Hides certificate `{id}` |
| `POST` | `/api/certificates/restore` | Restores hidden certificate `{id}` |
| `GET` | `/api/competition-detail/<id>` | Returns cached detail or fetches live on demand |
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
