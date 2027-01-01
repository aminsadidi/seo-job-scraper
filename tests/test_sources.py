import bot
from job_config import merge_config
from job_location import classify
from job_sources import (BOARD_URLS, COMPANY_BOARDS, far_hours, is_contract, job_levels, missing_skills, parse_board,
                         utc_offsets, warnings, yearly_usd)

GREENHOUSE = {"jobs": [{"id": 1, "title": "SEO Lead", "content": "&lt;p&gt;Use SEO&lt;/p&gt;", "absolute_url": "https://e.com/1",
                        "location": {"name": "Home based - Worldwide"}, "first_published": "2020-01-01T00:00:00Z"},
                       {"id": 2, "title": "Chef", "absolute_url": "https://e.com/2", "location": None}]}
LEVER = [{"id": "a", "text": "SEO Writer", "hostedUrl": "https://e.com/a", "descriptionPlain": "x",
          "categories": {"location": "Global", "commitment": "Contractor"}}]
ASHBY = {"jobs": [{"id": "b", "title": "SEO Editor", "jobUrl": "https://e.com/b", "location": "Remote, EMEA",
                   "secondaryLocations": [{"location": "Remote, Global"}], "publishedAt": "2026-12-30T00:00:00Z"},
                  {"id": "c", "title": "SEO", "jobUrl": "https://e.com/c", "isListed": False}]}


def test_company_boards(monkeypatch):
    data = {"greenhouse": GREENHOUSE, "lever": LEVER, "ashby": ASHBY}

    class Response:
        def __init__(self, body): self.body = body
        def raise_for_status(self): pass
        def json(self): return self.body

    monkeypatch.setattr(bot, "COMPANY_BOARDS", [("greenhouse", "x", "X", False), ("lever", "y", "Y", True), ("ashby", "z", "Z", False)])
    monkeypatch.setattr(bot.requests, "get", lambda url, **kw: Response(next(v for k, v in data.items() if k in url)))
    jobs = bot.fetch_company_boards()
    assert [j["title"] for j in jobs] == ["SEO Lead", "SEO Writer", "SEO Editor"]
    assert jobs[0]["description"] == "<p>Use SEO</p>"
    assert not bot.is_too_old(jobs[0])
    assert [classify(j, "IR") for j in jobs] == [("open", False), ("open", True), ("open", False)]
    assert all(system in BOARD_URLS for system, *_ in COMPANY_BOARDS)
    assert len(parse_board("ashby", ASHBY)) == 1


def test_missing_skills():
    job = {"title": "React dev", "description": "Docker, docker, AWS and C++. Making things. React"}
    assert missing_skills(job, ["react"]) == ["docker", "c++", "aws"]
    noise = {"title": "SEO Lead", "description": '<img src="/rails/x.png"> react quickly, a rust colour'}
    assert missing_skills(noise, ["technical seo"]) == []


def test_contract_only(monkeypatch):
    assert is_contract({"type": "full_time, contract"}) and is_contract({"title": "Freelance Writer"})
    assert is_contract({"type": "Part-Time"}) and not is_contract({"type": "full_time", "title": "International Lead"})
    monkeypatch.setitem(bot.CONFIG, "contract_only", True)
    jobs = [{"id": t, "title": f"SEO Specialist {t}", "url": "u", "remote": True, "type": t, "location": "Worldwide",
             "description": "technical seo, wordpress"} for t in ("Contract", "Full-Time")]
    qualified, stats = bot.select_jobs(jobs, {})
    assert [j["id"] for j, _, _ in qualified] == ["Contract"] and stats["not_contract"] == 1


def test_skill_report():
    job = {"missing_skills": ["docker", "aws"]}
    assert bot.skill_report([(job, 50, [])] * 4) == ""
    assert "docker: در 5 آگهی" in bot.skill_report([(job, 50, [])] * 5)


def test_office_jobs_are_closed():
    assert classify({"location": "Hybrid"}, "IR")[0] == "closed"
    assert classify({"location": "Remote or hybrid"}, "IR")[0] == "unknown"


def test_bale_gets_plain_text_with_the_link(monkeypatch):
    posts = []

    class Response:
        ok = True

    monkeypatch.setattr(bot, "TELEGRAM_TOKEN", "")
    monkeypatch.setattr(bot, "BALE_TOKEN", "b")
    monkeypatch.setattr(bot, "BALE_CHAT_ID", "5")
    monkeypatch.setattr(bot.requests, "post", lambda url, json, **kw: posts.append((url, json)) or Response())
    bot.check_required_settings()
    assert bot.send_message("<b>A &amp; B</b>", {"inline_keyboard": [[{"text": "x", "url": "https://e.com"}]]})
    assert posts == [("https://tapi.bale.ai/botb/sendMessage", {"chat_id": "5", "text": "A & B\n\n🔗 https://e.com"})]


def test_levels_filter_by_title():
    assert job_levels("Sr. SEO Lead") == {"senior", "lead"} and job_levels("Lead Generation Specialist") == set()
    config = bot.CONFIG
    bot.configure(merge_config({"levels": ["junior", "senior"], "title_penalties": {}, "blacklist_keywords": []}))
    jobs = [{"id": t, "title": t, "url": "u", "remote": True, "location": "Worldwide", "description": "technical seo, wordpress"}
            for t in ("Junior SEO", "Senior SEO", "SEO Intern", "SEO Director", "SEO Specialist")]
    qualified, stats = bot.select_jobs(jobs, {})
    bot.configure(config)
    assert {j["id"] for j, _, _ in qualified} == {"Junior SEO", "Senior SEO", "SEO Specialist"} and stats["other_level"] == 2


def test_warnings():
    def signs(text): return warnings({"title": "x", "description": text})
    assert signs("You must pay a small registration fee before you start.") == ["fee"]
    assert signs("We will never ask you to pay a registration fee.") == []
    assert signs("Apply on Telegram: @fast_jobs or write to boss@gmail.com") == ["chat", "email"]
    assert signs("Support guests via WhatsApp, email and phone.") == []


def test_salary_and_hours():
    assert yearly_usd("USD 125,000-150,000/yr") == 150000 and yearly_usd("€2,000/mo") == 26400
    assert yearly_usd("$60k - $80k") == 80000 and yearly_usd("$20/hr") == 40000
    assert yearly_usd("Competitive") == 0 and yearly_usd("XYZ 500000") == 0
    def hours(text): return utc_offsets({"description": text})
    assert hours("Located in CET timezone (+/- 3 hours)") == [1] and hours("Time Zone : Pacific time business hours") == [-8]
    assert hours("Send your CST and ET forms") == [] and utc_offsets({"timezones": [3, -5]}) == [-5, 3]
    assert far_hours([-8], 3.5) and not far_hours([1, -8], 3.5) and not far_hours([], 3.5)


def test_salary_and_hours_filters():
    config = bot.CONFIG
    bot.configure(merge_config({"min_salary": 24000, "near_hours": True, "country": "IR", "min_fit_score": 0}))
    base = {"title": "SEO Specialist", "url": "u", "remote": True, "location": "Worldwide", "description": "technical seo"}
    jobs = [{**base, "id": "ok"}, {**base, "id": "poor", "company": "a", "salary": "$500/mo"}, {**base, "id": "far", "company": "b", "timezones": [-8]}]
    qualified, stats = bot.select_jobs(jobs, {})
    bot.configure(config)
    assert [j["id"] for j, _, _ in qualified] == ["ok"] and (stats["low_salary"], stats["far_hours"]) == (1, 1)
