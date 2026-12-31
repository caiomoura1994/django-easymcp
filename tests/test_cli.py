"""Exercise the actual installer against disposable Django projects."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from django_easymcp import cli

ARGS = ["init", "--oauth", "--url", "https://shop.example/mcp"]


def run(root, *args):
    env = os.environ.copy()
    env.pop("DJANGO_SETTINGS_MODULE", None)
    env.pop("MCP_PUBLIC_URL", None)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    return subprocess.run(
        [sys.executable, *args], cwd=root, env=env, check=True, text=True, capture_output=True
    ).stdout


@pytest.fixture
def project(tmp_path, monkeypatch):
    run(tmp_path, "-m", "django", "startproject", "tiny_shop", ".")
    monkeypatch.chdir(tmp_path)
    return tmp_path / "tiny_shop"


def test_installer_from_scratch(project, capsys):
    files = {f: f.read_bytes() for f in project.glob("*.py")}
    cli.main([*ARGS, "--dry-run"])
    assert "Dry run" in capsys.readouterr().out
    assert {f: f.read_bytes() for f in project.glob("*.py")} == files
    run(project.parent, "-m", "django_easymcp.cli", *ARGS, "--yes")
    settings = (project / "settings.py").read_text()
    assert "'LOGIN': 'builtin'" in settings
    assert "REST_FRAMEWORK" not in settings
    assert (project / "mcp.py").is_file()
    run(project.parent, "manage.py", "check")
    run(project.parent, "manage.py", "migrate", "--noinput")
    assert (project.parent / "db.sqlite3").exists()
    registered = run(
        project.parent,
        "manage.py",
        "mcp_register_client",
        "--name",
        "Assistant",
        "--redirect-uri",
        "https://assistant.example.org/callback",
    )
    assert "client_id=" in registered
    assert "client_secret" not in registered
    with (project / "mcp.py").open("a") as module:
        module.write("\n# Keep this custom edit.\n")
    before = {f: f.read_bytes() for f in project.glob("*.py")}
    cli.main([*ARGS, "--yes"])
    assert "already configured" in capsys.readouterr().out
    assert {f: f.read_bytes() for f in project.glob("*.py")} == before


def test_existing_project_login_and_client_hosts(project):
    with (project / "settings.py").open("a") as module:
        module.write("\nLOGIN_URL = '/accounts/login/'\n")
    with (project / "urls.py").open("a") as module:
        module.write(
            "\nfrom django.urls import include\nurlpatterns += [path('accounts/', include('django.contrib.auth.urls'))]\n"
        )
    cli.main([*ARGS, "--yes", "--client-host", "one.example", "--client-host", "two.example"])
    settings = (project / "settings.py").read_text()
    assert "'LOGIN': 'project'" in settings
    assert "client_hosts=['one.example', 'two.example']" in settings
    run(project.parent, "manage.py", "check")


@pytest.mark.parametrize("custom", [False, True])
def test_delegation_is_explicit_and_preserves_existing_authenticators(project, custom):
    with (project / "settings.py").open("a") as module:
        module.write("\nINSTALLED_APPS += ['rest_framework']\n")
        if custom:
            module.write(
                "REST_FRAMEWORK = {'DEFAULT_AUTHENTICATION_CLASSES': ('rest_framework.authentication.TokenAuthentication',), 'PAGE_SIZE': None}\n"
            )
    cli.main([*ARGS, "--delegate-drf", "--login", "builtin", "--yes"])
    run(project.parent, "manage.py", "check")
    script = """from django.conf import settings
print('|'.join(settings.REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']))"""
    result = run(project.parent, "manage.py", "shell", "-c", script)
    expected = (
        ["rest_framework.authentication.TokenAuthentication"]
        if custom
        else [
            "rest_framework.authentication.SessionAuthentication",
            "rest_framework.authentication.BasicAuthentication",
        ]
    )
    assert result.rstrip().endswith("|".join([*expected, cli.DELEGATED]))


@pytest.mark.parametrize(
    "change",
    [
        "OAUTH2_PROVIDER = {}",
        "INSTALLED_APPS += ['oauth2_provider']",
        "INSTALLED_APPS.append('oauth2_provider')",
        "if DEBUG:\n    INSTALLED_APPS += ['users']",
        "from .base import OAUTH2_PROVIDER",
        "from .base import *",
        "ROOT_URLCONF = get_urls()",
    ],
)
def test_conflicts_do_not_touch_files(project, change, capsys):
    settings = project / "settings.py"
    settings.write_text(settings.read_text() + f"\n{change}\n")
    before = {f: f.read_bytes() for f in project.glob("*.py")}
    with pytest.raises(SystemExit, match="2"):
        cli.main([*ARGS, "--yes"])
    assert "manual setup" in capsys.readouterr().err
    assert {f: f.read_bytes() for f in project.glob("*.py")} == before


def test_cancel_and_previous_mcp_file(project, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "no")
    cli.main(ARGS)
    assert not (project / "mcp.py").exists()
    (project / "mcp.py").write_text("# Existing tools")
    with pytest.raises(SystemExit, match="2"):
        cli.main([*ARGS, "--yes"])
    assert (project / "mcp.py").read_text() == "# Existing tools"


def test_rollback_partial_write(project, monkeypatch):
    before = {f: f.read_bytes() for f in project.glob("*.py")}
    original = cli._replace

    def fail_last_write(path, data):
        if path.name == "urls.py":
            raise PermissionError
        original(path, data)

    monkeypatch.setattr(cli, "_replace", fail_last_write)
    with pytest.raises(SystemExit, match="2"):
        cli.main([*ARGS, "--yes"])
    assert {f: f.read_bytes() for f in project.glob("*.py")} == before


def test_missing_drf_opt_in(project):
    with pytest.raises(SystemExit, match="2"):
        cli.main([*ARGS, "--delegate-drf", "--yes"])
    assert not (project / "mcp.py").exists()


def test_missing_drf_package_for_delegation(project, monkeypatch, capsys):
    monkeypatch.setattr(
        cli.importlib.util,
        "find_spec",
        lambda module: None if module == "rest_framework" else object(),
    )
    with pytest.raises(SystemExit, match="2"):
        cli.main([*ARGS, "--delegate-drf", "--yes"])
    assert "django-easymcp[drf,oauth]" in capsys.readouterr().err
    assert not (project / "mcp.py").exists()
