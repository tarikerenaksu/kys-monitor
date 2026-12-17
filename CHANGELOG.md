# Changelog

## v2.0.0

### Added
- **TLS 1.3 ESP32-S3 MicroPython firmware build workflow** (`.github/workflows/build-esp32s3-tls13.yml`) using ESP-IDF `v5.5.6` with `CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y`, plus prebuilt `ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin` published on GitHub Releases.
- **Automated test suite & CI** (`tests/test_monitor.py` and `.github/workflows/tests.yml`) covering classification, HTML/detail parsing, cookie/CSRF handling, settings, and HTTP routing.
- **Change history controls:** `Okunmamış / Tümü` filter, unread tab badge, and explicit clear endpoint (`POST /api/changes/clear`).

### Fixed
- **Settings save crash & broken password update:** Fixed double `del payload` crash on `POST /api/settings`, fixed missing `t3_password` field in the dashboard settings form, and preserved typed Wi-Fi profile inputs when adding/removing rows.
- **Status classification accuracy:** Fixed `"elen"` substring bug that misclassified `"İnceleniyor"` as Failed, added `"elenen"` and NBSP (`\xa0`) cleanup for real T3 KYS records, prioritized current `status` and `is_eliminated` over historical `movements`, and fixed future-year applications (`year > current_year`) being marked as Failed.
- **LED SPI spam & stuck states:** Replaced 20 Hz forced SPI LED writes in the main loop with a declarative priority state machine (`led_sync`) that only writes on color changes.
- **Blocking backoff & HTTP server reliability:** Replaced blocking `time.sleep(backoff)` calls with non-blocking `sleep_with_web()`, added full split-packet header/body reassembly, clean handling of idle speculative sockets, query-string stripping, URL decoding, `Content-Length` streaming, and `204` `/favicon.ico` handling.
- **Login & cookie parsing:** Captured all `Set-Cookie` headers properly on both login GET and POST without corrupting cookies on `Expires` date commas, supported both attribute orders for `csrfmiddlewaretoken`, and added clear TLS 1.3 diagnostics on `-30592` alerts.
- **Fast ESP32-S3 detail parsing:** Switched competition detail HTML extraction from `O(N²)` UTF-8 `str.find` loops to `O(N)` `bytes.find` windows, keyed cached details by `record_id`, fetched details on demand so initial boot finishes in ~20s, preserved newlines in judge feedback, rendered stage switcher tabs in the UI, and unified ISO + `DD.MM.YYYY` date parsing.
- **Unofficial branding & UI polish:** Removed the `T3` logo mark from the dashboard and all screenshots (replaced with a neutral pulse monitor icon + `Resmî Değil` badge), fixed dark-mode contrast on primary controls, eliminated button theme-switch flicker, replaced overlapping 8s 4-request polling with smart state-change-driven polling, added live countdown timer, and added missing `.old` diff & `.system-error` styles.

### Changed
- Rewrote `main.py` cleanly with zero dead code or duplicated competition builders.
- Updated all documentation (`README.md`, `docs/INSTALL.md`, `docs/FLASH_INSTALL.md`, `docs/CODE_REVIEW.md`, `SECURITY.md`, `CONTRIBUTING.md`) and replaced all screenshots with fresh logo-free dark and light PNG captures.

## v13

- Removed the previous left-edge page glow from the dashboard.
- Preserved the existing dashboard filters and feature set.
- Continued RAM-oriented implementation for ESP32-S3.
