from pathlib import Path
from urllib.parse import quote

import pytest
from django.test import AsyncClient

from twin4dem.config import build_redis_url
from twin4dem.config import parse_bool_env
from twin4dem.config import parse_csv_env
from twin4dem.config import parse_path_env


@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [
        (None, False, False),
        (None, True, True),
        ("", True, True),
        ("true", False, True),
        ("TRUE", False, True),
        ("yes", False, True),
        ("1", False, True),
        ("false", True, False),
        ("0", True, False),
    ],
)
def test_parse_bool_env_resolves_expected_boolean(monkeypatch, raw, default, expected):
    if raw is None:
        monkeypatch.delenv("TWIN4DEM_TEST_BOOL", raising=False)
    else:
        monkeypatch.setenv("TWIN4DEM_TEST_BOOL", raw)

    assert parse_bool_env("TWIN4DEM_TEST_BOOL", default=default) is expected


@pytest.mark.parametrize(
    ("raw", "fallback", "expected"),
    [
        (None, ("localhost", "127.0.0.1"), ["localhost", "127.0.0.1"]),
        ("   ", ("localhost",), ["localhost"]),
        (
            "app.example.org, localhost , ,127.0.0.1",
            ("fallback",),
            ["app.example.org", "localhost", "127.0.0.1"],
        ),
    ],
)
def test_parse_csv_env_handles_fallback_and_whitespace(
    monkeypatch, raw, fallback, expected
):
    if raw is None:
        monkeypatch.delenv("TWIN4DEM_TEST_CSV", raising=False)
    else:
        monkeypatch.setenv("TWIN4DEM_TEST_CSV", raw)

    assert parse_csv_env("TWIN4DEM_TEST_CSV", fallback=fallback) == expected


def test_build_redis_url_omits_auth_when_password_is_empty():
    url = build_redis_url("redis", 6379, db=1)

    assert url == "redis://redis:6379/1"


def test_build_redis_url_percent_encodes_password():
    raw_password = "p@ss:w/ord#1"
    url = build_redis_url("redis", 6379, password=raw_password, db=2)

    assert url == f"redis://:{quote(raw_password, safe='')}@redis:6379/2"


def test_build_redis_url_omits_db_suffix_when_none():
    url = build_redis_url("redis", 6380, password="secret", scheme="rediss")

    assert url == "rediss://:secret@redis:6380"


@pytest.mark.asyncio
async def test_static_assets_are_served_when_debug_is_false(settings, tmp_path):
    static_dir = tmp_path / "static_root"
    css_dir = static_dir / "css"
    css_dir.mkdir(parents=True)
    (css_dir / "probe.css").write_text("body { color: #000; }\n", encoding="utf-8")
    settings.DEBUG = False
    settings.STATIC_ROOT = static_dir

    response = await AsyncClient().get("/static/css/probe.css")
    body = b"".join([chunk async for chunk in response.streaming_content])

    assert response.status_code == 200
    assert b"color: #000" in body


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, Path("/default/baseline.json.gz")),
        ("", Path("/default/baseline.json.gz")),
        ("   ", Path("/default/baseline.json.gz")),
        ("/custom/fixture.json.gz", Path("/custom/fixture.json.gz")),
    ],
)
def test_parse_path_env_resolves_configured_or_fallback_path(
    monkeypatch, raw, expected
):
    if raw is None:
        monkeypatch.delenv("TWIN4DEM_TEST_PATH", raising=False)
    else:
        monkeypatch.setenv("TWIN4DEM_TEST_PATH", raw)

    assert (
        parse_path_env("TWIN4DEM_TEST_PATH", Path("/default/baseline.json.gz"))
        == expected
    )


def test_auto_seed_settings_defaults(settings):
    expected_path = Path(settings.BASE_DIR) / "common" / "fixtures" / "baseline.json.gz"

    assert settings.AUTO_SEED is False
    assert settings.AUTO_SEED_FIXTURE_PATH == expected_path
    assert "common" in settings.LOGGING["loggers"]
