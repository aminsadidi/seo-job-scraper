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


keyboards = []


@pytest.fixture
def run(monkeypatch):
    def go(users, jobs, statuses=None, companies=None, channel_sent=(), channel=""):
        messages, reports = {}, []

        def telegram(method, payload):
            if method == "sendMessage":
                messages[payload["chat_id"]] = messages.get(payload["chat_id"], "") + payload["text"]
                keyboards.append(payload.get("reply_markup"))
                return Response((statuses or {}).get(payload["chat_id"], 200))
            return Response(data={"result": {"username": "job_bot"}})

        def service(method, path, **kwargs):
            if path == "/subscribers":
                return Response(data={"users": users, "companies": companies or {}, "channelSent": list(channel_sent), "channel": channel,
                                      "poolConfig": {}, "commands": []})
            reports.append(kwargs["json"])

        monkeypatch.setattr(daily, "TOKEN", "t")
        monkeypatch.setattr(daily, "SERVICE_URL", "https://example.com")
        monkeypatch.setattr(daily, "telegram", telegram)
        monkeypatch.setattr(daily, "service", service)
        monkeypatch.setattr(daily, "collect", lambda: jobs)
        monkeypatch.setattr(daily, "update_pool", lambda pool: None)
        monkeypatch.setattr(daily.logging, "disable", lambda level: None)
        monkeypatch.setattr(bot, "time", bot.time)
        monkeypatch.setattr(daily, "skill_tip", lambda qualified, t: "")
        keyboards.clear()
        daily.main()
        return messages, reports
    yield go
    importlib.reload(bot)


def user(chat, sent=(), **config):
    return {"chat": chat, "sent": list(sent), "config": merge_config(config)}


JOB = {"id": "j1", "title": "Junior <SEO>", "company": "A&B", "url": "https://e.com/?a=1&b=2",
       "description": "technical seo python", "remote": True, "posted_at": "", "source": "Test"}


def test_new_jobs_are_sent_once_and_reported(run):
    messages, reports = run([user("1"), user("2", sent=["j1"])], [JOB])
    assert list(messages) == ["1"]
    assert "Junior &lt;SEO&gt;" in messages["1"] and "A&amp;B" in messages["1"]
    key = daily.key_of(JOB)
    assert reports == [{"chat": "1", "sent": ["j1"],
                        "items": [{"key": key, "title": "Junior <SEO>", "company": "A&B", "url": JOB["url"]}]}]
    assert keyboards[0]["inline_keyboard"][0] == [{"text": "1", "callback_data": f"open:{key}"}]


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


def test_votes_change_the_order():
    jobs = [({"title": "SEO Writer"}, 60, []), ({"title": "SEO Analyst"}, 60, [])]
    person = {"config": {"title_keywords": ["seo"]}, "votes": [{"title": "SEO Analyst", "vote": 1}, {"title": "SEO Writer", "vote": -1}]}
    assert [(j["title"], s) for j, s, _ in daily.personalize(jobs, person)] == [("SEO Analyst", 65), ("SEO Writer", 55)]


def test_company_warning_needs_enough_reports_from_the_same_country(run):
    def text(companies):
        return run([user("1", country="IR")], [{**JOB, "location": "Worldwide"}], companies=companies)[0]["1"]
    assert "3 کاربر گفتن" in text({"a&b|IR": {"closed": 3, "replied": 0}})
    assert "کاربر گفتن" not in text({"a&b|IR": {"closed": 2, "replied": 0}, "a&b|TR": {"closed": 9, "replied": 0}})


def test_follow_up_is_sent_once(run):
    person = {**user("1", sent=["j1"]), "due": [{"key": "k", "title": "<T>", "company": "C"}]}
    messages, reports = run([person], [JOB])
    assert "&lt;T&gt;" in messages["1"] and reports == [{"chat": "1", "followed": ["k"]}]


def test_channel_gets_open_jobs_from_different_companies(run):
    jobs = [{**JOB, "id": i, "company": c, "location": place, "posted_at": ""} for i, c, place in
            [("a", "A", "Worldwide"), ("b", "A", "Worldwide"), ("c", "C", "USA Only"), ("d", "D", "Worldwide"), ("e", "E", "Worldwide")]]
    messages, reports = run([user("1", sent=["a", "b", "c", "d", "e"])], jobs, channel_sent=["e"], channel="@c")
    assert "t.me" not in messages["@c"] and "@job_bot" in messages["@c"]
    assert reports == [{"chat": "channel", "sent": ["a", "d"]}]


def test_waits_for_a_new_worker_address(monkeypatch):
    answers = [daily.requests.exceptions.ConnectionError(), Response(503), Response(data=1)]

    def request(*args, **kwargs):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        answer.raise_for_status = lambda: None
        return answer

    monkeypatch.setattr(daily.requests, "request", request)
    monkeypatch.setattr(daily, "real_sleep", lambda s: None)
    assert daily.service("GET", "/subscribers").json() == 1


def test_english_digest_and_scam_reports(run):
    messages, _ = run([{**user("1"), "lang": "en"}], [{**JOB, "description": JOB["description"] + " mail boss@gmail.com"}])
    assert "new jobs for you" in messages["1"] and "personal email" in messages["1"]
    assert run([user("1")], [JOB], companies={"a&b|*": {"scam": 3}})[0] == {}


def test_pool_knows_who_can_apply():
    base = {**JOB, "posted_at": "", "description": "react docker".title()}
    pool = daily.pool_jobs([{**base, "id": "w", "location": "Worldwide", "salary": "$2,000/mo"}, {**base, "id": "t", "location": "Turkey"},
                            {**base, "id": "e", "location": "EMEA", "timezones": [-8]}, {**base, "id": "x", "location": "Remote"}])
    world, emea, turkey, unclear = pool  # جهانی، منطقه‌ای، بقیه
    assert world["open"] == "*" and world["usd"] == 24000 and {"react", "docker"} <= set(world["skills"])
    assert turkey["open"] == ["TR"] and not turkey["region"]
    assert "IR" in emea["region"] and "US" not in emea["region"] and "IR" in emea["far"]
    assert unclear["unknown"] and not unclear["open"]
