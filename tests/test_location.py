import xml.etree.ElementTree as ET

import pytest

import bot
from job_config import DEFAULTS
from job_location import classify


@pytest.mark.parametrize("location, country, expected", [
    ("Worldwide", "IR", "open"), ("Anywhere in the World", "", "open"),
    ("USA", "IR", "closed"), ("US Only", "TR", "closed"), ("Canada,  USA", "CA", "open"),
    ("EMEA", "IR", "region"), ("Europe,  Israel", "IR", "closed"), ("Europe", "DE", "region"),
    ("Latin America", "US", "closed"), ("APAC", "IR", "closed"), ("Germany", "", "closed"),
    ("USA, Canada, USA timezones", "IR", "closed"), ("Memphis", "IR", "closed"),
    ("Remote", "IR", "unknown"), ("", "", "unknown"), ("Albania, Iran, Turkey", "IR", "open"),
])
def test_location_field(location, country, expected):
    assert classify({"location": location}, country)[0] == expected


@pytest.mark.parametrize("text, closed", [
    ("Must be a U.S. Citizen.", True), ("You must be authorized to work in the United States", True),
    ("Applicants must be located in the US", True), ("Active security clearance required", True),
    ("Join us! We trust US and EU customers.", False), ("based in the US or Europe", False),
    ("contact us citizens of the world", False), ("You will be working in the US market", False),
])
def test_worldwide_label_is_checked_against_the_text(text, closed):
    job = {"title": "Developer", "location": "Worldwide", "description": text}
    assert (classify(job, "IR")[0] == "closed") is closed
    assert classify(job, "US")[0] == "open"


def test_limit_in_the_title():
    job = {"title": "Developer - UX (Europe)", "location": "Worldwide"}
    assert classify(job, "IR")[0] == "closed"
    assert classify(job, "DE")[0] == "open"
    assert classify({**job, "title": "Developer (React)"}, "IR")[0] == "open"
    assert classify({**job, "title": "Developer (Remote, Global)"}, "IR")[0] == "open"


def test_sanctions_matter_only_for_sanctioned_countries():
    job = {"location": "Worldwide", "description": "We cannot hire in sanctioned countries."}
    assert classify(job, "IR")[0] == "closed"
    assert classify(job, "TR")[0] == "open"
    job["description"] = "<strong>Headquarters:</strong> San Francisco, CA"
    assert classify(job, "IR") == ("open", True)
    assert classify(job, "TR") == ("open", False)


def job(n, **extra):
    return {"id": n, "title": f"SEO Specialist {n}", "company": n, "url": "https://e.com", "remote": True,
            "description": "technical seo, wordpress", "location": "Worldwide", **extra}


def test_closed_jobs_are_dropped_and_open_ones_rank_first():
    jobs, stats = bot.select_jobs([job("us", location="USA"), job("maybe", location=""), job("open")], {})
    assert [j["id"] for j, _, _ in jobs] == ["open", "maybe"]
    assert stats["closed"] == 1
    assert "همه‌جای دنیا" in bot.format_job(*jobs[0])


def test_relocation_jobs_skip_the_country_check():
    jobs, _ = bot.select_jobs([job("visa", location="Hamburg", relocation=True)], {})
    assert "ویزا" in bot.format_job(*jobs[0])


def test_jobs_with_an_unrelated_title_rank_much_lower():
    related, unrelated = job("a"), {**job("b"), "title": "Cloud Engineer"}
    assert bot.calculate_fit_score(unrelated)[0] <= bot.calculate_fit_score(related)[0] / 2


def test_wwr_item():
    item = ET.fromstring("""<item><title>Acme: Senior: Writer</title><region>Anywhere in the World</region>
      <description>hi</description><pubDate>Wed, 30 Dec 2026 10:00:00 +0000</pubDate>
      <link>https://weworkremotely.com/remote-jobs/acme-writer</link></item>""")
    result = bot._normalize_wwr(item)
    assert (result["company"], result["title"], result["posted_at"]) == ("Acme", "Senior: Writer", "2026-12-30")
    assert result["id"] == "wwr_acme-writer"


@pytest.mark.parametrize("args, expected", [
    ((27, 30, "USD", "hourly"), "USD 27-30/hr"), ((90000, None, None, "yearly"), "USD 90,000/yr"),
    ((None, None, "USD", None), ""), (("x", 1, "USD", None), ""),
])
def test_salary(args, expected):
    assert bot.format_salary(*args) == expected
