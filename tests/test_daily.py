"""Shared bot sender: who gets what, and what is reported back."""
import importlib
import json
import sys
from pathlib import Path

import pytest

import bot
from job_config import merge_config

sys.path.insert(0, str(Path(__file__).parent.parent / "service"))
import daily


class Response:
    def __init__(self, status=200, data=None):
        self.status_code, self.ok, self.data = status, status < 400, data

    def json(self):
        return self.data


@pytest.fixture
def run(monkeypatch):
    def go(users, jobs, statuses=None):
        messages, reports = {}, []

        def telegram(method, payload):
            if method == "sendMessage":
                messages[payload["chat_id"]] = payload["text"]
                return Response((statuses or {}).get(payload["chat_id"], 200))
            return Response()

        def service(method, path, **kwargs):
            if path == "/subscribers":
                return Response(data=users)
            reports.append(kwargs["json"])

        monkeypatch.setattr(daily, "TOKEN", "t")
        monkeypatch.setattr(daily, "SERVICE_URL", "https://example.com")
        monkeypatch.setattr(daily, "telegram", telegram)
        monkeypatch.setattr(daily, "service", service)
        monkeypatch.setattr(daily, "collect", lambda: jobs)
        monkeypatch.setattr(daily, "update_pool", lambda raw: None)
        monkeypatch.setattr(bot, "fetch_weworkremotely", lambda: [])
        monkeypatch.setattr(daily.logging, "disable", lambda level: None)
        monkeypatch.setattr(bot, "time", bot.time)
        daily.main()
        return messages, reports
    yield go
    importlib.reload(bot)


def user(chat, sent=(), **config):
    return {"chat": chat, "sent": list(sent), "config": merge_config(config)}


JOB = {"id": "j1", "title": "Junior <SEO>", "company": "A&B", "url": "https://e.com/?a=1&b=2",
       "description": "technical seo python", "remote": True, "source": "Test"}


def test_new_jobs_are_sent_once_and_reported(run):
    messages, reports = run([user("1"), user("2", sent=["j1"])], [JOB])
    assert list(messages) == ["1"]
    assert "Junior &lt;SEO&gt;" in messages["1"] and "A&amp;B" in messages["1"]
    assert reports == [{"chat": "1", "sent": ["j1"]}]


def test_blocked_user_is_removed(run):
    assert run([user("1")], [JOB], {"1": 403})[1] == [{"chat": "1", "gone": True}]


def test_failed_send_is_not_marked_and_fails_the_run(run, capsys):
    with pytest.raises(SystemExit):
        run([user("1")], [JOB], {"1": 500})


def test_public_log_has_no_personal_data(run, capsys):
    run([user("987654", name="SecretJob")], [JOB])
    out = capsys.readouterr().out
    assert "sent=1" in out and "987654" not in out and "SecretJob" not in out


def test_same_search_is_fetched_once(monkeypatch):
    calls = []
    monkeypatch.setattr(daily, "real_get", lambda url, **kw: calls.append(url) or Response())
    get = daily.CachedGet()
    get("https://jobicy.com/x", params={"tag": "a"})
    get("https://jobicy.com/x", params={"tag": "a"})
    get("https://jobicy.com/x", params={"tag": "b"})
    assert len(calls) == 2
