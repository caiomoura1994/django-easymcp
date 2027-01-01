# Contributing

Fork [Django EasyMCP](https://github.com/caiomoura1994/django-easymcp),
create a branch in your fork and open a pull request against `main`.
For a documentation correction, use **Edit this page on GitHub** at the
bottom of the page to propose a change in your browser.

## Set up development

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From the
repository root, install development dependencies and run the checks.

```sh
uv sync --frozen --all-extras
uv run --frozen --all-extras ruff check .
uv run --frozen --all-extras ruff format --check src examples tests website
uv run --frozen --all-extras pytest -q
uv run --frozen --all-extras --group sdk pytest -q tests/test_client.py
uv build
```

Tests use an isolated SQLite database and local HTTP servers. They exercise
real DRF authentication, PKCE, refresh, consent,
revocation, and the installer in temporary Django projects. No external
OAuth account is required. Client metadata retrieval is simulated.

The optional `sdk` group runs interoperability tests with the official Python
MCP client and its HTTP transport. The SDK brings in `jsonschema` transitively.
The default development environment and every installation of the wheel
work without this group.

## Test a legacy Django project

The lock file resolves current Django releases for development. Install a
specific release in a separate environment to exercise compatibility. This
example runs the suite on Django 4.2 with the same source tree.

```sh
uv venv --python 3.11 .venv-legacy
uv pip install --python .venv-legacy/bin/python --group dev --group sdk ".[drf,oauth,pydantic]" "Django==4.2.*"
.venv-legacy/bin/python -m pytest -q
```

Django 4.2 and 5.0 skip the test for LoginRequiredMiddleware, which was
introduced in 5.1. The login and consent tests still run on both versions.

Protocol tests exercise valid and malformed messages directly. SDK tests
exercise modern discovery and the legacy handshake over HTTP. Keep MCP
packages and Pydantic out of the base wheel's required dependencies.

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
2. Check the base wheel with `python tests/smoke_base.py` in a clean
   environment. CI also runs `python tests/smoke_extras.py oauth` and the
   equivalent checks for `drf`, `drf,oauth` and `pydantic` in separate environments.
3. Update the example or documentation when the public API changes.
4. Describe what changed and how you tested it in your pull request.

Keep generated databases and credentials out of commits. For sensitive
findings, follow [the security policy](SECURITY.md).

## Documentation website

The [HTML manual](https://caiomoura1994.github.io/django-easymcp/) is generated
from [the guides](docs/), the [demo README](examples/shop/README.md) and
[the security policy](SECURITY.md). Edit the Markdown in this repository.
Templates, styles and the build script live in [website/](website/).
Preview your changes locally with these commands.

```sh
uv run --script website/build.py
python -m http.server --bind 127.0.0.1 --directory _site 8001
```

Open [the preview](http://127.0.0.1:8001). The build checks internal links and
section IDs. Its Markdown and syntax highlighting dependencies run in an isolated
environment. They are never installed with the library.

CI builds the manual on pull requests. When changes to the documentation,
website or package metadata land on `main`, the
[Publish documentation workflow](.github/workflows/pages.yml) sends only
`_site/` to GitHub Pages. Keep this generated directory out of commits.
Maintainers can also run the workflow manually on `main`.

## Publishing a release

The PyPI Trusted Publisher is tied to the library repository, workflow
`publish.yml` and GitHub environment `pypi`. The environment permits only
version tags matching `v*`. The publisher uses a short-lived GitHub Actions
identity. There is no PyPI password or token to store in the repository.

1. Update the version in `pyproject.toml`, refresh `uv.lock` and review
   versioned install examples, the demo and the package README.
2. Run **Publish to PyPI** manually on the reviewed commit. This is a dry
   run. It runs the CI matrix and saves the tested wheel and source archive
   as the `distributions` artifact. Review both before release.
3. Publish a GitHub Release with a tag matching the package version (for
   example, `v0.1.0`). Only the published release event uploads packages.
   The upload job runs after all checks pass and does not check out or run
   project code.
4. Verify both files and their hashes on PyPI. Install the exact version
   from PyPI in a fresh environment and exercise the optional integrations.
5. Check the version and install commands in the
   [published manual](https://caiomoura1994.github.io/django-easymcp/installation.html).
