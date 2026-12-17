# Changelog

## v2.0.0

### Fixed
- **Settings save crash & broken password update**: Fixed double `del payload` crash on `POST /api/settings`, fixed missing `t3_password` field in the dashboard settings form, and preserved typed Wi-Fi profile inputs when adding/removing rows.
- **False-positive status classification**: Fixed `"elen"` substring bug that misclassified `"İnceleniyor"` as Failed, prioritized current `status` and `is_eliminated` over historical `movements`, and fixed future-year applications (`year > current_year`) being marked as Failed.
- **LED SPI spam & stuck states**: Replaced 20 Hz forced SPI LED writes in the main loop with a declarative priority state machine (`led_sync`) that only writes on color changes.
- **Blocking backoff & HTTP server reliability**: Replaced blocking `time.sleep(backoff)` calls with non-blocking `sleep_with_web()`, added full header/body TCP reassembly, query-string stripping, URL decoding, `Content-Length` streaming, and `204` `/favicon.ico` handling.
- **Login & cookie parsing**: Captured all `Set-Cookie` headers properly on both login GET and POST without corrupting cookies on `Expires` date commas, and supported both attribute orders for `csrfmiddlewaretoken`.
- **Change history & adaptive scheduling**: Preserved read changes in `t3_changes.json` so the adaptive polling hour histogram works properly, added "Okunmamış / Tümü" filter and explicit history clear endpoint (`POST /api/changes/clear`).
- **Competition details & dates**: Keyed cached details by `record_id` instead of program name, preserved newlines in judge feedback, rendered stage switcher tabs in the UI, and unified ISO + `DD.MM.YYYY` date parsing.
- **Dashboard performance & CSS**: Replaced overlapping 8s 4-request polling with smart state-change-driven polling, added live countdown timer, fixed duplicate `class` attribute on system errors, and added missing `.old` diff & detail CSS styles.

### Changed
- Refactored `main.py` from 4,513 lines down to ~1,270 clean, modular lines with zero dead code or duplicated competition builders, reducing ESP32 Flash/RAM footprint.
- Added automated unit & integration test suite under `tests/test_monitor.py`.

## v13

- Removed the previous left-edge page glow from the dashboard.
- Preserved the existing dashboard filters and feature set.
- Continued RAM-oriented implementation for ESP32-S3.
