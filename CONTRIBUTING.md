# Contributing

Thanks for your interest in KYS Monitor.

## Before Opening an Issue

- Check existing issues first.
- Confirm that the problem is reproducible on a supported ESP32-S3 setup or via the local test suite.
- **Never** include passwords, session cookies, Wi-Fi credentials, personal application data, or other secrets.

## Pull Requests

Please keep pull requests focused and include:

- a clear description of the change;
- the hardware and MicroPython version used for testing (if applicable);
- reproduction steps for bug fixes;
- any relevant RAM, Flash wear, or network impact.

Before submitting, verify that:

- all automated tests pass (`python -m unittest discover -s tests -v`);
- `main.py` compiles cleanly (`python -m py_compile main.py`) and stays MicroPython-compatible;
- no credentials or generated `t3_*.json` files are included;
- unrelated formatting changes are avoided.

## Scope

Changes should preserve the project's two-file ESP32-S3 deployment model (`main.py` + `index.html`) and avoid adding desktop/server runtime dependencies.
