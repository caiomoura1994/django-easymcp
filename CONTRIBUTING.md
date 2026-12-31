# Contributing

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From the
repository root, install development dependencies and run the checks.

```sh
uv sync --frozen --all-extras
uv run --frozen --all-extras ruff check .
uv run --frozen --all-extras ruff format --check src examples tests
uv run --frozen --all-extras pytest -q
uv build
```

Tests use an isolated SQLite database and local HTTP servers. They exercise
the official Python MCP SDK, real DRF authentication, PKCE, refresh, consent,
revocation, and the installer in temporary Django projects. No external
OAuth account is required. Client metadata retrieval is simulated.

## Browser test

The optional test launches Chromium and runs the shop on desktop and mobile
viewport sizes. With local Chrome installed, use this command.

```sh
PLAYWRIGHT_CHANNEL=chrome uv run --frozen --all-extras --with playwright pytest -q tests/test_browser.py
```

Alternatively, install Chromium with
`uv run --frozen --all-extras --with playwright playwright install chromium`
and run the same test without the channel override. Without Playwright the
standard suite skips this test.

## Changes

1. Reproduce the behavior in a test, using synthetic data.
2. Keep optional dependencies out of base package imports. Check the base
   wheel with `python tests/smoke_base.py` in a clean environment.
3. Update the example or documentation when the public API changes.
4. Describe what changed and how you tested it in your pull request.

Keep generated databases and credentials out of commits. For sensitive
findings, follow [the security policy](SECURITY.md).
