# Security Policy

## Scope

KYS Monitor runs on an ESP32-S3 and serves a local HTTP dashboard on port 80. It is designed strictly for trusted local networks and **must not** be exposed directly to the public internet.

## Supported Versions

Only the latest revision on the default branch (`v2.0.0` and newer) receives security-related fixes.

## Sensitive Information

Never commit, share, or post in issues/PRs:

- T3 KYS usernames/passwords;
- Wi-Fi SSIDs/passwords;
- session cookies (`sessionid`, `csrftoken`) or authentication tokens;
- personal application records or certificates;
- generated `t3_*.json` files from the ESP32 Flash filesystem.

## Security Design Notes

- Stored T3 KYS and Wi-Fi passwords are never returned by `GET /api/settings` (only `*_configured` booleans are sent to the browser).
- The HTTP server enforces request header (8 KB) and body (32 KB) limits to protect limited ESP32 RAM.
- Because the dashboard itself has no separate login screen, assume anyone on the same LAN who can reach port 80 can view application status and modify settings. Do not port-forward port 80 to the internet.

## Reporting a Vulnerability

For suspected security issues, avoid posting credentials or exploitable details in a public issue. Contact the repository maintainer directly via GitHub.
