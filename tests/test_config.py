import importlib
import json
from pathlib import Path

import pytest

import bot
from job_config import DEFAULTS, ConfigError, load_config, merge_config

EXAMPLES = sorted((Path(__file__).parent.parent / "examples").glob("*.json"))


@pytest.fixture
def bot_with(monkeypatch, tmp_path):
    """Reload bot with the given config.json settings."""
    monkeypatch.setenv("USER_SKILLS", "")

    def load(settings):
        path = tmp_path / "custom.json"
        path.write_text(json.dumps(settings), encoding="utf-8")
        monkeypatch.setenv("JOB_CONFIG", str(path))
        return importlib.reload(bot)
    yield load
    monkeypatch.undo()
    importlib.reload(bot)


def test_no_file_means_seo_defaults(tmp_path, monkeypatch):
    monkeypatch.delenv("JOB_CONFIG", raising=False)
    assert load_config(tmp_path) == DEFAULTS


def test_config_json_is_picked_up_and_keeps_other_defaults(tmp_path, monkeypatch):
    monkeypatch.delenv("JOB_CONFIG", raising=False)
    (tmp_path / "config.json").write_text('{"name": "Frontend"}', encoding="utf-8")
    config = load_config(tmp_path)
    assert config["name"] == "Frontend"
    assert config["skills"] == DEFAULTS["skills"]


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_examples_are_valid_and_leave_no_seo_searches(path):
    config = merge_config(json.loads(path.read_text(encoding="utf-8")))
    assert "seo" not in json.dumps(config).lower()


@pytest.mark.parametrize("bad", [
    [], {"skils": []}, {"skills": "react"}, {"min_fit_score": "35"}, {"max_jobs_per_run": True},
    {"boost_keywords": {"react": "20"}}, {"jsearch_queries": {"4": []}},
    {"jsearch_queries": {"1": "react"}}, {"country": "Iran"}, {"relocation": "yes"}, {"wwr_categories": ["marketing"]}, {"jobicy_queries": ["react"]},
])
def test_bad_settings_are_rejected(bad):
    with pytest.raises(ConfigError):
        merge_config(bad)


def test_broken_or_missing_file_is_named(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_CONFIG", "missing.json")
    with pytest.raises(ConfigError, match="missing.json"):
        load_config(tmp_path)
    (tmp_path / "missing.json").write_text("{,}", encoding="utf-8")
    with pytest.raises(ConfigError, match="missing.json"):
        load_config(tmp_path)


def test_blacklist_can_be_cleared(bot_with):
    job = {"title": "Full Stack Developer", "description": "React and Python"}
    assert bot_with({}).is_blacklisted(job) == (True, "full stack")
    assert bot_with({"blacklist_keywords": []}).is_blacklisted(job) == (False, "")


def test_skills_with_symbols_match(bot_with):
    b = bot_with({"skills": ["C++", "c#", ".net", "java"]})
    _, skills = b.calculate_fit_score({"title": "C++ / C# dev", "description": "ASP and .NET, javascript"})
    assert skills == ["c++", "c#", ".net"]


def test_sources_use_the_configured_searches(bot_with, monkeypatch):
    b = bot_with(json.loads((EXAMPLES[0].parent / "frontend.json").read_text(encoding="utf-8")))
    calls = []

    class Response:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {}

    def fake_get(url, params=None, **kwargs):
        calls.append((url, params))
        return Response()

    monkeypatch.setattr(b.requests, "get", fake_get)
    monkeypatch.setattr(b.time, "sleep", lambda s: None)
    monkeypatch.setattr(b, "ADZUNA_APP_ID", "x")
    monkeypatch.setattr(b, "ADZUNA_API_KEY", "x")
    b.CONFIG["country"] = "US"
    b.fetch_remotive(), b.fetch_jobicy(), b.fetch_adzuna(), b.fetch_findwork(), b.fetch_himalayas()
    assert len(calls) == 11
    assert "seo" not in str(calls).lower()


def test_user_country_wins_over_the_file(tmp_path, monkeypatch):
    monkeypatch.delenv("JOB_CONFIG", raising=False)
    (tmp_path / "config.json").write_text('{"country": "DE"}', encoding="utf-8")
    monkeypatch.setenv("USER_COUNTRY", " ir ")
    assert load_config(tmp_path)["country"] == "IR"
    monkeypatch.setenv("USER_COUNTRY", "Iran")
    with pytest.raises(ConfigError, match="USER_COUNTRY"):
        load_config(tmp_path)
