import urllib.parse

import pytest

import bot


def make_job(n, **extra):
    return {
        "id": f"job_{n}", "title": f"Junior Technical SEO {n}", "company": "Acme",
        "description": "python wordpress", "url": f"https://example.com/{n}",
        "remote": True, "source": "Test", **extra,
    }


@pytest.fixture
def run_bot(monkeypatch):
    """Run main() on the given jobs and return the titles that reached Telegram."""
    def run(jobs, fail=()):
        sent = []

        def fake_send(text, reply_markup=None):
            if reply_markup:
                url = reply_markup["inline_keyboard"][0][0]["url"]
                if url in fail:
                    return False
                sent.append(url)
            return True

        for name in ("fetch_jobicy", "fetch_arbeitnow", "fetch_adzuna",
                     "fetch_findwork", "fetch_cloudflare_worker", "fetch_company_boards"):
            monkeypatch.setattr(bot, name, lambda: [])
        monkeypatch.setattr(bot, "fetch_remotive", lambda: jobs)
        monkeypatch.setattr(bot, "send_telegram", fake_send)
        monkeypatch.setattr(bot, "check_telegram", lambda: None)
        bot.main()
        return sent
    return run


def test_jobs_over_the_limit_are_sent_on_the_next_run(run_bot, monkeypatch):
    monkeypatch.setattr(bot, "MAX_JOBS_PER_RUN", 2)
    jobs = [make_job(n) for n in range(3)]
    first, second, third = run_bot(jobs), run_bot(jobs), run_bot(jobs)
    assert len(first) == 2
    assert len(second) == 1
    assert set(first + second) == {j["url"] for j in jobs}
    assert third == []


def test_failed_send_is_retried_on_the_next_run(run_bot):
    jobs = [make_job(1)]
    assert run_bot(jobs, fail={jobs[0]["url"]}) == []
    assert run_bot(jobs) == [jobs[0]["url"]]


def test_rejected_jobs_are_remembered(run_bot):
    run_bot([make_job(1, description="agency")])
    assert "job_1" in bot.load_seen_jobs()


def test_same_job_from_two_sources_is_sent_once(run_bot):
    a, b = make_job(1), make_job(1, id="other", url="https://example.com/other")
    assert len(run_bot([a, b])) == 1
    assert run_bot([a, b]) == []


def test_prompt_keeps_unknown_braces(monkeypatch):
    monkeypatch.setattr(bot, "CL_PROMPT_TEMPLATE", '{title} @ {company} {url} {"a": 1} {name}')
    job = make_job(1, title="Dev {company}")
    assert bot.build_prompt(job) == 'Dev {company} @ Acme https://example.com/1 {"a": 1} {name}'
    button = bot.build_job_buttons(job)["inline_keyboard"][1][0]["url"]
    assert urllib.parse.unquote(button).endswith('{"a": 1} {name}')


def test_sheet_safe_neutralises_formulas():
    assert bot.sheet_safe("=IMPORTXML(1)") == "'=IMPORTXML(1)"
    assert bot.sheet_safe("SEO") == "SEO"
    assert bot.sheet_safe(80) == 80


def test_missing_token_is_reported(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(bot, "TELEGRAM_TOKEN", "")
    with pytest.raises(SystemExit):
        bot.main()
    assert "::error::TELEGRAM_BOT_TOKEN" in capsys.readouterr().out


@pytest.mark.parametrize("statuses, hint", [
    ({"getMe": 401}, "TELEGRAM_BOT_TOKEN"), ({"getMe": 200, "getChat": 400}, "TELEGRAM_CHAT_ID"),
])
def test_wrong_telegram_settings_stop_the_run(monkeypatch, capsys, statuses, hint):
    class Response:
        def __init__(self, status): self.status_code = status

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(bot.requests, "get", lambda url, **kw: Response(statuses[url.rsplit("/", 1)[1]]))
    with pytest.raises(SystemExit):
        bot.check_telegram()
    assert hint in capsys.readouterr().out


def test_telegram_outage_does_not_stop_the_run_or_log_the_token(monkeypatch, caplog):
    def down(url, **kwargs):
        raise bot.requests.exceptions.ConnectionError(url)

    monkeypatch.setattr(bot.requests, "get", down)
    bot.check_telegram()
    assert "ConnectionError" in caplog.text
    assert bot.TELEGRAM_TOKEN not in caplog.text


def test_missing_sheet_tab_is_created(monkeypatch):
    class Book:
        def worksheet(self, name): raise bot.gspread.WorksheetNotFound(name)
        def add_worksheet(self, title, rows, cols): return f"created {title}"

    class Client:
        def open_by_key(self, key): return Book()

    assert bot.open_jobs_sheet(Client()) == "created Jobs"


def test_senior_titles_rank_below_the_same_junior_job():
    def score(title):
        return bot.calculate_fit_score({"title": title, "description": "python wordpress", "remote": True})[0]
    assert score("SEO Specialist") - score("Senior SEO Specialist") == 20
    assert score("SEO Specialist") - score("Senior Staff SEO Specialist") == 25
    assert score("SEO Specialist") == score("Leading SEO Specialist")
    assert bot.calculate_fit_score({"title": "Director"})[0] == 0


def test_dry_run_prints_jobs_and_changes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(bot, "TELEGRAM_TOKEN", "")
    for name in ("fetch_jobicy", "fetch_arbeitnow", "fetch_adzuna", "fetch_findwork", "fetch_cloudflare_worker", "fetch_company_boards"):
        monkeypatch.setattr(bot, name, lambda: [])
    monkeypatch.setattr(bot, "fetch_remotive", lambda: [make_job(1)])
    bot.main(dry_run=True)  # the fixture fails any Telegram request
    assert "https://example.com/1" in capsys.readouterr().out
    assert not bot.SEEN_JOBS_FILE.exists()
