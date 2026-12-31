import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import bot


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """No test may sleep, touch the network, or write the real cache."""
    def no_network(*args, **kwargs):
        raise AssertionError("unexpected network call")

    monkeypatch.setattr(bot.requests, "get", no_network)
    monkeypatch.setattr(bot.requests, "post", no_network)
    monkeypatch.setattr(bot.time, "sleep", lambda s: None)
    monkeypatch.setattr(bot, "SEEN_JOBS_FILE", tmp_path / "seen_jobs.txt")
    monkeypatch.setattr(bot, "TELEGRAM_TOKEN", "test-token")
    monkeypatch.setattr(bot, "TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(bot, "RAPIDAPI_KEY", "")
