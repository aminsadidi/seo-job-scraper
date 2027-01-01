"""
SEO Job Scraper Bot v5.0
========================
منابع رایگان:
  • Remotive.com
  • Jobicy.com
  • Arbeitnow
  • Adzuna (با API key)
  • FindWork.dev
  • Cloudflare Worker

منابع پولی (اختیاری):
  • JSearch via RapidAPI  — پلن رایگان 200 req/ماه

Cover Letter:
  • هر آگهی یک دکمه "ChatGPT Cover Letter" داره
  • کلیک → باز شدن ChatGPT با پرامپت آماده

ذخیره‌سازی اختیاری:
  • Google Sheets (Batch append)

متغیرهای محیطی (GitHub Secrets):
  TELEGRAM_BOT_TOKEN   — اجباری
  TELEGRAM_CHAT_ID     — اجباری
  RAPIDAPI_KEY         — اختیاری
  GSHEET_CREDENTIALS   — اختیاری (JSON)
  GSHEET_ID            — اختیاری
  CF_WORKER_URL        — اختیاری
  ADZUNA_APP_ID        — اختیاری
  ADZUNA_API_KEY       — اختیاری
"""

import argparse
import html
import json
import logging
import os
import re
import sys
import time
import traceback
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

from job_config import ConfigError, load_config
from job_location import UTC_OFFSETS, classify
from job_sources import (BOARD_URLS, COMPANY_BOARDS, far_hours, is_contract, job_levels, missing_skills, parse_board,
                         utc_offsets, warnings, yearly_usd)

try:
    import gspread
    from google.oauth2.service_account import Credentials
    SHEETS_AVAILABLE = True
except ImportError:
    SHEETS_AVAILABLE = False

SCRIPT_DIR = Path(__file__).parent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler()],
)
log = logging.getLogger(__name__)

load_dotenv()

def stop(message: str):
    """توقف با پیام واضح؛ در GitHub Actions بالای صفحه‌ی اجرا نشون داده میشه"""
    if os.environ.get("GITHUB_ACTIONS"):
        escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error::{escaped}", flush=True)
    else:
        log.error(message)
    sys.exit(1)

try:
    CONFIG = load_config(SCRIPT_DIR)
except ConfigError as e:
    stop(f"تنظیمات شغل اشتباهه — {e}")

TELEGRAM_TOKEN   = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
BALE_TOKEN       = os.environ.get("BALE_BOT_TOKEN", "").strip()
BALE_CHAT_ID     = os.environ.get("BALE_CHAT_ID", "").strip()

RAPIDAPI_KEY       = os.environ.get("RAPIDAPI_KEY", "")
GSHEET_CREDENTIALS = os.environ.get("GSHEET_CREDENTIALS", "")
GSHEET_ID          = os.environ.get("GSHEET_ID", "")
GSHEET_SHEET_NAME  = "Jobs"

CF_WORKER_URL    = os.environ.get("CF_WORKER_URL", "")
ADZUNA_APP_ID    = os.environ.get("ADZUNA_APP_ID", "")
ADZUNA_API_KEY   = os.environ.get("ADZUNA_API_KEY", "")
HIMALAYAS_API_KEY = os.environ.get("HIMALAYAS_API_KEY", "").strip()

SEEN_JOBS_FILE   = SCRIPT_DIR / "seen_jobs.txt"
MAX_SEEN_JOBS    = 3000

def _word_pattern(word: str) -> re.Pattern:
    # به جای \b، تا کلماتی مثل c++ و c# و .net هم درست پیدا بشن
    return re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)", re.I)

def configure(config: dict, user_skills: str = "") -> None:
    """تنظیمات شغل رو فعال می‌کنه؛ user_skills اگه پر باشه به skills اولویت داره"""
    global CONFIG, MAX_JOBS_PER_RUN, MIN_FIT_SCORE, MAX_JOB_AGE_DAYS, JSEARCH_QUERIES
    global MY_SKILLS, BLACKLIST_KEYWORDS, BOOST_KEYWORDS
    global _SKILL_PATTERNS, _BOOST_PATTERNS, _BLACKLIST_PATTERNS, _PENALTY_PATTERNS, _TITLE_PATTERNS

    CONFIG = config
    MAX_JOBS_PER_RUN   = config["max_jobs_per_run"]
    MIN_FIT_SCORE      = config["min_fit_score"]
    MAX_JOB_AGE_DAYS   = config["max_job_age_days"]
    JSEARCH_QUERIES    = {int(k): v for k, v in config["jsearch_queries"].items()}
    skills             = user_skills.split(",") if user_skills else config["skills"]
    MY_SKILLS          = [s.strip().lower() for s in skills if s.strip()]
    BLACKLIST_KEYWORDS = config["blacklist_keywords"]
    BOOST_KEYWORDS     = config["boost_keywords"]

    _SKILL_PATTERNS     = {s: _word_pattern(s) for s in MY_SKILLS}
    _BOOST_PATTERNS     = {kw: _word_pattern(kw) for kw in BOOST_KEYWORDS}
    _BLACKLIST_PATTERNS = {kw: _word_pattern(kw) for kw in BLACKLIST_KEYWORDS}
    _PENALTY_PATTERNS   = [(_word_pattern(kw), pts) for kw, pts in config["title_penalties"].items()]
    _TITLE_PATTERNS     = [_word_pattern(kw) for kw in config["title_keywords"]]

configure(CONFIG, os.environ.get("USER_SKILLS", ""))

# ── Prompt Template ─────────────────────────────────────────────────────────

CL_PROMPT_TEMPLATE = os.environ.get("CL_PROMPT", "")

def load_prompt_template() -> str:
    # اول از متغیر محیطی CL_PROMPT بخون
    if CL_PROMPT_TEMPLATE:
        return CL_PROMPT_TEMPLATE.strip()
    if CONFIG["cover_letter_prompt"].strip():
        return CONFIG["cover_letter_prompt"].strip()
    # اگه نیست، از فایل prompt.txt بخون
    try:
        prompt_file = SCRIPT_DIR / "prompt.txt"
        if prompt_file.exists():
            with open(prompt_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    return content
    except Exception as e:
        log.warning(f"Could not load prompt.txt: {e}")
    return "Write a short, professional cover letter for the '{title}' position at '{company}'. Focus on my technical SEO skills. Job link: {url}"

# ── Seen Jobs Cache ─────────────────────────────────────────────────────────

def load_seen_jobs() -> OrderedDict:
    seen = OrderedDict()
    if SEEN_JOBS_FILE.exists():
        for line in SEEN_JOBS_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                seen[line.strip()] = True
        log.info(f"Loaded {len(seen)} seen IDs")
    else:
        log.info("No cache — starting fresh")
    return seen

def save_seen_jobs(seen: OrderedDict) -> None:
    ids = list(seen.keys())
    if len(ids) > MAX_SEEN_JOBS:
        ids = ids[-MAX_SEEN_JOBS:]
    SEEN_JOBS_FILE.write_text("\n".join(ids), encoding="utf-8")
    log.info(f"Saved {len(ids)} IDs to cache")

# ── Fit Score ───────────────────────────────────────────────────────────────

def calculate_fit_score(job: dict) -> tuple:
    score = 0
    matched_skills = []
    title    = (job.get("title") or "").lower()
    desc     = (job.get("description") or "").lower()
    combined = f"{title} {desc}"

    for kw, pts in BOOST_KEYWORDS.items():
        if _BOOST_PATTERNS[kw].search(combined):
            score += pts

    for skill in MY_SKILLS:
        if _SKILL_PATTERNS[skill].search(combined):
            matched_skills.append(skill)
            score += 7

    if any(p.search(title) for p in _TITLE_PATTERNS):
        score += 12
    if job.get("salary"):
        score += 10
    if job.get("remote"):
        score += 8
    if any(re.search(r"\b" + w + r"\b", title) for w in ["junior", "associate", "entry", "jr"]):
        score += 10

    score = min(score, 100)
    # اقدام زود شانس دیده شدن رو بیشتر می‌کنه
    if is_fresh(job):
        score += 5
    score += {"open": 10, "region": 0, "unknown": -5}.get(job.get("eligibility"), 0)
    if job.get("us_company"):
        score -= 15
    score = min(score, 100)
    # مهارت‌ها توی متن هستن ولی عنوان ربطی به شغل کاربر نداره
    if _TITLE_PATTERNS and not any(p.search(title) for p in _TITLE_PATTERNS):
        score = round(score * 0.5)
    # فقط سنگین‌ترین جریمه؛ «Senior Staff» دو بار جریمه نمیشه
    score -= max((pts for p, pts in _PENALTY_PATTERNS if p.search(title)), default=0)
    return max(score, 0), matched_skills[:4]

# ── Free Sources ────────────────────────────────────────────────────────────

def format_salary(lo, hi, currency, period) -> str:
    try:
        lo, hi = int(float(lo or 0)), int(float(hi or 0))
    except (TypeError, ValueError):
        return ""
    if not (lo or hi):
        return ""
    unit = {"hourly": "/hr", "monthly": "/mo", "weekly": "/wk", "daily": "/day"}.get(str(period or "").lower(), "/yr")
    amount = f"{lo:,}-{hi:,}" if lo and hi and lo != hi else f"{lo or hi:,}"
    return f"{currency or 'USD'} {amount}{unit}"

def fetch_weworkremotely() -> list:
    """بیشتر آگهی‌های این سایت از همه‌جای دنیا نیرو می‌گیرن"""
    results = []
    for feed in ["remote-jobs", *(f"categories/remote-{c}-jobs" for c in CONFIG["wwr_categories"])]:
        try:
            resp = requests.get(f"https://weworkremotely.com/{feed}.rss", timeout=25, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            results.extend(filter(None, map(_normalize_wwr, ET.fromstring(resp.content).iter("item"))))
        except Exception as e:
            log.error(f"We Work Remotely error ({feed}): {e}")
        time.sleep(1)
    log.info(f"We Work Remotely -> {len(results)} jobs")
    return results

def _normalize_wwr(item) -> dict:
    def get(tag):
        return (item.findtext(tag) or "").strip()

    link = get("link")
    if not link:
        return {}
    company, sep, title = get("title").partition(": ")
    return {
        "id":           "wwr_" + link.rstrip("/").rsplit("/", 1)[-1],
        "title":        title if sep else company,
        "company":      company if sep else "",
        "description":  f"{get('description')} {get('skills')}",
        "salary":       "",
        "remote":       True,
        "url":          link,
        "source":       "We Work Remotely",
        "source_emoji": "🏠",
        "posted_at":    parsedate_to_datetime(get("pubDate")).strftime("%Y-%m-%d") if get("pubDate") else "",
        "location":     get("region") or get("country") or "Remote",
        "type":         get("type"),
    }

def fetch_remoteok() -> list:
    results = []
    try:
        resp = requests.get("https://remoteok.com/api", timeout=25, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        for j in resp.json():
            if not j.get("position") or not j.get("url"):
                continue
            results.append({
                "id":           f"remoteok_{j.get('id') or j.get('slug')}",
                "title":        j["position"],
                "company":      j.get("company") or "",
                "description":  f"{j.get('description') or ''} {', '.join(j.get('tags') or [])}",
                "salary":       format_salary(j.get("salary_min"), j.get("salary_max"), "USD", "yearly"),
                "remote":       True,
                "url":          j["url"],
                "source":       "Remote OK",
                "source_emoji": "🟠",
                "posted_at":    (j.get("date") or "")[:10],
                "location":     j.get("location") or "Remote",
            })
    except Exception as e:
        log.error(f"Remote OK error: {e}")
    log.info(f"Remote OK -> {len(results)} jobs")
    return results

def fetch_himalayas() -> list:
    """فقط آگهی‌های جهانی + آگهی‌های کشور کاربر"""
    headers = {"Authorization": f"Bearer {HIMALAYAS_API_KEY}"} if HIMALAYAS_API_KEY else {}
    scopes = [{"worldwide": "true"}] + ([{"country": CONFIG["country"]}] if CONFIG["country"] else [])
    results = []
    for params in [{"q": q, **scope, "sort": "recent"} for q in CONFIG["himalayas_queries"] for scope in scopes]:
        try:
            resp = requests.get("https://himalayas.app/jobs/api/search", params=params, headers=headers, timeout=20)
            if resp.status_code == 429:
                log.warning("Himalayas limit reached — add a free HIMALAYAS_API_KEY")
                break
            resp.raise_for_status()
            for j in resp.json().get("jobs", []):
                link = j.get("applicationLink") or ""
                results.append({
                    "id":           "himalayas_" + (j.get("guid") or link).rstrip("/").rsplit("/", 1)[-1],
                    "title":        j.get("title", ""),
                    "company":      j.get("companyName", ""),
                    "description":  j.get("description") or j.get("excerpt") or "",
                    "salary":       format_salary(j.get("minSalary"), j.get("maxSalary"), j.get("currency"), j.get("salaryPeriod")),
                    "remote":       True,
                    "url":          link,
                    "source":       "Himalayas",
                    "source_emoji": "🏔",
                    "posted_at":    datetime.fromtimestamp(j["pubDate"], timezone.utc).strftime("%Y-%m-%d") if j.get("pubDate") else "",
                    "location":     ", ".join(j.get("locationRestrictions") or []) or "Worldwide",
                    "type":         str(j.get("employmentType") or ""),
                    "timezones":    j.get("timezoneRestrictions") or [],
                })
        except Exception as e:
            log.error(f"Himalayas error: {e}")
        time.sleep(1)
    log.info(f"Himalayas -> {len(results)} jobs")
    return results

def fetch_company_boards() -> list:
    """صفحه‌ی استخدام خود شرکت‌ها؛ فقط آگهی‌هایی که عنوانشون به شغل کاربر می‌خوره"""
    results = []
    for system, token, company, us_company in COMPANY_BOARDS:
        try:
            resp = requests.get(BOARD_URLS[system].format(token), timeout=30)
            resp.raise_for_status()
            for jid, title, text, url, location, posted, kind in parse_board(system, resp.json()):
                if not any(p.search(title) for p in _TITLE_PATTERNS):
                    continue
                job = {
                    "id":           f"{system}_{token}_{jid}",
                    "title":        title,
                    "company":      company,
                    "description":  text,
                    "salary":       "",
                    "remote":       True,
                    "url":          url,
                    "source":       f"{company} (مستقیم)",
                    "source_emoji": "🏢",
                    "posted_at":    posted,
                    "location":     location,
                    "type":         kind,
                    "us_company":   us_company,
                }
                # آگهی تا وقتی روی صفحه‌ی خود شرکته بازه، حتی اگه قدیمی باشه
                if is_too_old(job):
                    job["posted_at"] = ""
                results.append(job)
        except Exception as e:
            log.error(f"{company} board error: {type(e).__name__}")
        time.sleep(0.3)
    log.info(f"Company boards -> {len(results)} jobs")
    return results

def fetch_remotive() -> list:
    results = []
    for params in CONFIG["remotive_queries"]:
        try:
            resp = requests.get("https://remotive.com/api/remote-jobs", params=params, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            for j in resp.json().get("jobs", []):
                results.append({
                    "id":           f"remotive_{j.get('id', '')}",
                    "title":        j.get("title", ""),
                    "company":      j.get("company_name", ""),
                    "description":  j.get("description", ""),
                    "salary":       j.get("salary", ""),
                    "remote":       True,
                    "url":          j.get("url", ""),
                    "source":       "Remotive",
                    "source_emoji": "🌐",
                    "posted_at":    (j.get("publication_date") or "")[:10],
                    "location":     j.get("candidate_required_location") or "Remote",
                    "type":         j.get("job_type") or "",
                })
        except Exception as e:
            log.error(f"Remotive error: {e}")
        time.sleep(1)
    log.info(f"Remotive -> {len(results)} jobs")
    return results

def fetch_jobicy() -> list:
    results = []
    # جستجوی اول: همه‌ی آگهی‌های بدون محدودیت کشور
    for params in [{"geo": "anywhere", "count": 100}, *CONFIG["jobicy_queries"]]:
        try:
            resp = requests.get("https://jobicy.com/api/v2/remote-jobs", params=params, timeout=15)
            resp.raise_for_status()
            for j in resp.json().get("jobs", []):
                sal = format_salary(j.get("salaryMin"), j.get("salaryMax"), j.get("salaryCurrency"), j.get("salaryPeriod"))
                results.append({
                    "id":           f"jobicy_{j.get('id', '')}",
                    "title":        j.get("jobTitle", ""),
                    "company":      j.get("companyName", ""),
                    "description":  j.get("jobDescription", ""),
                    "salary":       sal,
                    "remote":       True,
                    "url":          j.get("url", ""),
                    "source":       "Jobicy",
                    "source_emoji": "🟢",
                    "posted_at":    (j.get("pubDate") or "")[:10],
                    "location":     j.get("jobGeo") or "Remote",
                    "type":         ", ".join(j.get("jobType") or []),
                })
        except Exception as e:
            log.error(f"Jobicy error: {e}")
        time.sleep(1)
    log.info(f"Jobicy -> {len(results)} jobs")
    return results

def _is_german(text: str) -> bool:
    return len(re.findall(r"\b(?:und|der|die|wir|mit|für|dich)\b", text)) > 15

def fetch_arbeitnow() -> list:
    terms = [_word_pattern(t) for t in CONFIG["arbeitnow_terms"]]
    relocation = CONFIG["relocation"]
    try:
        resp = requests.get("https://www.arbeitnow.com/api/job-board-api", timeout=20, headers={"User-Agent": "Mozilla/5.0"},
                            params={"visa_sponsorship": "true"} if relocation else None)
        resp.raise_for_status()
        results = []
        for j in resp.json().get("data", []):
            if not j.get("remote") and not relocation:
                continue
            if relocation and _is_german(j.get("description") or ""):
                continue
            title = (j.get("title") or "").lower()
            desc  = (j.get("description") or "").lower()[:300]
            if not any(t.search(title) or t.search(desc) for t in terms):
                continue
            results.append({
                "id":           f"arbeitnow_{j.get('slug', '')}",
                "title":        j.get("title", ""),
                "company":      j.get("company_name", ""),
                "description":  j.get("description", ""),
                "salary":       "",
                "remote":       bool(j.get("remote")),
                "relocation":   relocation,
                "url":          j.get("url", ""),
                "source":       "Arbeitnow",
                "source_emoji": "🔷",
                "posted_at":    datetime.fromtimestamp(j["created_at"], timezone.utc).strftime("%Y-%m-%d") if j.get("created_at") else "",
                "location":     j.get("location") or "Germany",
            })
        log.info(f"Arbeitnow -> {len(results)} jobs")
        return results
    except Exception as e:
        log.error(f"Arbeitnow error: {e}")
        return []

def fetch_adzuna() -> list:
    # این منبع فقط آگهی‌های داخل آمریکا رو داره
    if not ADZUNA_APP_ID or not ADZUNA_API_KEY or CONFIG["country"] != "US":
        return []
    results = []
    for q in CONFIG["adzuna_queries"]:
        try:
            resp = requests.get(
                f"https://api.adzuna.com/v1/api/jobs/us/search/1",
                params={"app_id": ADZUNA_APP_ID, "app_key": ADZUNA_API_KEY,
                        "what": q, "what_or": "remote", "max_days_old": 7,
                        "results_per_page": 15, "content-type": "application/json"},
                timeout=15,
            )
            resp.raise_for_status()
            for j in resp.json().get("results", []):
                results.append({
                    "id":           f"adzuna_{j.get('id', '')}",
                    "title":        j.get("title", ""),
                    "company":      (j.get("company") or {}).get("display_name", ""),
                    "description":  j.get("description", ""),
                    "salary":       f"${int(float(j['salary_min'])):,}-${int(float(j.get('salary_max') or j.get('salary_min'))):,}/yr" if j.get("salary_min") else "",
                    "remote":       True,
                    "url":          j.get("redirect_url", ""),
                    "source":       "Adzuna",
                    "source_emoji": "🟡",
                    "posted_at":    (j.get("created") or "")[:10],
                    "location":     "USA",
                })
        except Exception as e:
            log.error(f"Adzuna error ({q}): {e}")
        time.sleep(1)
    log.info(f"Adzuna -> {len(results)} jobs")
    return results

def fetch_findwork() -> list:
    terms = [_word_pattern(t) for t in CONFIG["findwork_terms"]]
    try:
        resp = requests.get(
            "https://findwork.dev/api/jobs/",
            params={"search": CONFIG["findwork_search"], "remote": "true", "order_by": "-date_posted"},
            headers={"User-Agent": "Mozilla/5.0 (compatible; SEOJobBot/5.0)"},
            timeout=15,
        )
        if resp.status_code == 403:
            log.warning("FindWork.dev: access denied")
            return []
        resp.raise_for_status()
        results = []
        for j in resp.json().get("results", []):
            title = (j.get("role") or "").lower()
            desc  = (j.get("text") or "").lower()[:500]
            if not any(t.search(title) or t.search(desc) for t in terms):
                continue
            results.append({
                "id":           f"findwork_{j.get('id', '')}",
                "title":        j.get("role", ""),
                "company":      j.get("company_name", ""),
                "description":  j.get("text", ""),
                "salary":       "",
                "remote":       j.get("remote", True),
                "url":          j.get("url", ""),
                "source":       "FindWork",
                "source_emoji": "🟣",
                "posted_at":    (j.get("date_posted") or "")[:10],
                "location":     j.get("location") or "Remote",
            })
        log.info(f"FindWork -> {len(results)} jobs")
        return results
    except Exception as e:
        log.error(f"FindWork error: {e}")
        return []

def fetch_cloudflare_worker() -> list:
    if not CF_WORKER_URL:
        return []
    worker_url = CF_WORKER_URL.rstrip("/")
    if not worker_url.endswith("/jobs"):
        worker_url += "/jobs"
    try:
        resp = requests.get(worker_url, headers={"User-Agent": "SEOJobBot/5.0"}, timeout=20)
        if resp.status_code in (401, 404):
            log.error(f"CF Worker: {resp.status_code}")
            return []
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") != "ok":
            return []
        jobs = []
        for j in data.get("jobs", []):
            if not j.get("id") or not j.get("title"):
                continue
            jobs.append({
                "id":           str(j.get("id", "")),
                "title":        j.get("title", ""),
                "company":      j.get("company", ""),
                "description":  j.get("description", ""),
                "salary":       j.get("salary", ""),
                "remote":       j.get("remote", True),
                "url":          j.get("url", ""),
                "source":       j.get("source", "CF Worker"),
                "source_emoji": j.get("source_emoji", "☁️"),
                "posted_at":    (j.get("posted_at") or "")[:10],
                "location":     j.get("location", "Remote"),
            })
        log.info(f"CF Worker -> {len(jobs)} jobs")
        return jobs
    except Exception as e:
        log.error(f"CF Worker error: {e}")
        return []

# ── JSearch API (اختیاری) ───────────────────────────────────────────────────

def _should_run_p3() -> bool:
    return datetime.now(timezone.utc).day % 2 == 0

def search_jsearch(query: str) -> list:
    if not RAPIDAPI_KEY:
        return []
    url = "https://jsearch.p.rapidapi.com/search"
    headers = {"x-rapidapi-key": RAPIDAPI_KEY, "x-rapidapi-host": "jsearch.p.rapidapi.com"}
    params = {"query": query, "num_pages": "1", "date_posted": "week", "work_from_home": "true"}

    for attempt in range(1, 4):
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=20)
            if resp.status_code == 429:
                log.warning("JSearch rate limit — waiting 60s")
                time.sleep(60)
                continue
            if resp.status_code == 403:
                log.error("JSearch 403")
                return []
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") != "OK":
                return []
            return [_normalize_jsearch(j) for j in data.get("data", [])]
        except requests.exceptions.Timeout:
            log.warning(f"JSearch timeout {attempt}/3")
        except Exception as e:
            log.error(f"JSearch error: {e}")
            return []
        if attempt < 3:
            time.sleep(5 * attempt)
    return []

def _normalize_jsearch(j: dict) -> dict:
    salary = j.get("job_salary_string", "")
    if not salary and j.get("job_min_salary"):
        lo = int(j["job_min_salary"])
        hi = int(j.get("job_max_salary") or lo)
        per = {"year": "/yr", "month": "/mo", "hour": "/hr"}.get((j.get("job_salary_period") or "").lower(), "")
        salary = f"${lo:,}-${hi:,}{per}" if lo != hi else f"${lo:,}+{per}"

    city, country = j.get("job_city") or "", j.get("job_country") or ""
    loc_parts = [p for p in (city, country) if p]
    loc = ", ".join(loc_parts) or "Remote"

    return {
        "id":           j.get("job_id", ""),
        "title":        j.get("job_title", ""),
        "company":      j.get("employer_name", ""),
        "description":  j.get("job_description", ""),
        "salary":       salary,
        "remote":       True,
        "url":          j.get("job_apply_link") or j.get("job_google_link") or "",
        "source":       j.get("job_publisher", "JSearch"),
        "source_emoji": "🔍",
        "posted_at":    (j.get("job_posted_at_datetime_utc") or "")[:10],
        "location":     loc,
    }

# ── Filters ─────────────────────────────────────────────────────────────────

def is_blacklisted(job: dict) -> tuple:
    text = f"{(job.get('title') or '').lower()} {(job.get('description') or '')[:2000].lower()}"
    for kw, pattern in _BLACKLIST_PATTERNS.items():
        if pattern.search(text):
            return True, kw
    return False, ""

def is_fresh(job: dict) -> bool:
    today = datetime.now(timezone.utc).date()
    try:
        return (today - datetime.strptime((job.get("posted_at") or "")[:10], "%Y-%m-%d").date()).days <= 1
    except ValueError:
        return False

def is_too_old(job: dict) -> bool:
    posted = (job.get("posted_at") or "")[:10]
    if not posted:
        return False
    try:
        dt = datetime.strptime(posted, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).days > MAX_JOB_AGE_DAYS
    except Exception:
        return False

# ── Telegram ────────────────────────────────────────────────────────────────

def _score_bar(score: int) -> str:
    filled = round(score / 10)
    return "█" * filled + "░" * (10 - filled)

def eligibility_label(job: dict) -> str:
    label = {
        "open":       "🟢 از کشور تو می‌تونی اقدام کنی",
        "region":     "🟡 منطقه‌ای؛ قبل از اقدام شرایط کشورت رو چک کن",
        "unknown":    "⚪️ کشور مشخص نشده؛ از کارفرما بپرس",
        "relocation": "🛂 حضوری با ویزا / نقل مکان",
    }.get(job.get("eligibility"), "")
    if label and job.get("eligibility") == "open" and not CONFIG["country"]:
        label = "🟢 از همه‌جای دنیا"
    if job.get("us_company"):
        label += "\n⚠️ شرکت آمریکاییه؛ ممکنه به خاطر تحریم نیرو نگیره"
    return label

def format_job(job: dict, score: int, skills: list) -> str:
    title   = html.escape(job.get("title") or "No Title")
    company = html.escape(job.get("company") or "Unknown")
    salary  = job.get("salary") or ""
    source  = html.escape(job.get("source") or "")
    semoji  = job.get("source_emoji", "🌐")
    posted  = job.get("posted_at") or ""
    loc     = html.escape(job.get("location") or "Remote")

    lines = [
        f"💼 <b>{title}</b>",
        f"🏢 {company}",
        f"📍 {loc if len(loc) <= 80 else loc[:80].rsplit(',', 1)[0] + ' ...'}",
    ]
    if eligibility_label(job):
        lines.append(eligibility_label(job))
    if salary:
        lines.append(f"💰 <b>{html.escape(str(salary))}</b>")
    lines.append(f"📊 {_score_bar(score)} {score}/100")
    if skills:
        lines.append(f"✅ {', '.join(html.escape(s) for s in skills)}")
    if job.get("warnings"):
        lines.append(f"🚨 احتیاط: {'، '.join(WARNING_TEXT[w] for w in job['warnings'])}")
    if job.get("missing_skills"):
        lines.append(f"📚 توی آگهی هست ولی توی مهارت‌هات نیست: {', '.join(job['missing_skills'][:4])}")
    lines.append(f"{semoji} {source}")
    if posted:
        lines.append(f"📅 {posted}")

    return "\n".join(lines)

WARNING_TEXT = {
    "fee": "آگهی از پرداخت پول توسط متقاضی حرف می‌زنه",
    "check": "آگهی از چک یا کارت هدیه حرف می‌زنه",
    "chat": "ارتباط فقط با شماره یا آیدی پیام‌رسان",
    "email": "ایمیل شخصی به جای ایمیل شرکت",
}

def top_missing_skills(qualified: list) -> list:
    counts = Counter(s for job, _, _ in qualified for s in job.get("missing_skills") or [])
    return [(s, n) for s, n in counts.most_common(3) if n >= 2] if len(qualified) >= 5 else []

def skill_report(qualified: list) -> str:
    """مهارت‌هایی که بیشتر از همه توی آگهی‌های مناسب کاربر اومدن و توی مهارت‌هاش نیستن"""
    top = top_missing_skills(qualified)
    if not top:
        return ""
    lines = [f"📚 <b>چی یاد بگیری بیشتر به دردت می‌خوره؟</b> (بین {len(qualified)} آگهی مناسب امروز)"]
    lines += [f"• {html.escape(s)}: در {n} آگهی" for s, n in top]
    return "\n".join(lines)

def build_prompt(job: dict) -> str:
    """فقط متغیرهای شناخته‌شده جایگزین میشن؛ آکولادهای دیگه‌ی پرامپت دست نمی‌خورن"""
    values = {key: str(job.get(key) or "") for key in ("title", "company", "url")}
    return re.sub(r"\{(title|company|url)\}", lambda m: values[m.group(1)], load_prompt_template())

def build_chatgpt_url(job: dict) -> str:
    return f"https://chatgpt.com/?q={urllib.parse.quote(build_prompt(job))}"

def build_job_buttons(job: dict) -> dict:
    """ساخت دکمه‌ها: Apply + ChatGPT Cover Letter"""
    url = job.get("url", "")
    if not url:
        return {}

    return {"inline_keyboard": [
        [{"text": "📝 Apply Now", "url": url}],
        [{"text": "🤖 ChatGPT Cover Letter", "url": build_chatgpt_url(job)}]
    ]}

def send_bale(text: str, reply_markup: dict = None) -> bool:
    """پیام‌رسان بله؛ متن ساده + لینک‌ها"""
    text = html.unescape(re.sub(r"</?\w+[^>]*>", "", text))
    if reply_markup:
        text += "\n\n🔗 " + reply_markup["inline_keyboard"][0][0]["url"]
    try:
        resp = requests.post(f"https://tapi.bale.ai/bot{BALE_TOKEN}/sendMessage",
                             json={"chat_id": BALE_CHAT_ID, "text": text}, timeout=15)
        if not resp.ok:
            log.error(f"Bale {resp.status_code}: {resp.text[:200]}")
        return resp.ok
    except requests.exceptions.RequestException as e:
        log.error(f"Bale error: {type(e).__name__}")
        return False

def send_message(text: str, reply_markup: dict = None) -> bool:
    """به هر پیام‌رسانی که تنظیم شده؛ رسیدن به یکی کافیه"""
    results = []
    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        results.append(send_telegram(text, reply_markup=reply_markup))
    if BALE_TOKEN and BALE_CHAT_ID:
        results.append(send_bale(text, reply_markup))
    return any(results)

def send_telegram(text: str, reply_markup: dict = None, _retries: int = 3) -> bool:
    api_url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    for attempt in range(1, _retries + 1):
        try:
            resp = requests.post(api_url, json=payload, timeout=15)
            if resp.ok:
                return True

            if resp.status_code == 429:
                retry_after = resp.json().get("parameters", {}).get("retry_after", 30)
                log.warning(f"Telegram Flood Wait — sleeping {retry_after}s (attempt {attempt}/{_retries})")
                time.sleep(retry_after + 1)
                continue

            log.error(f"Telegram {resp.status_code}: {resp.text[:200]}")
            return False
        except requests.exceptions.Timeout:
            log.warning(f"Telegram timeout (attempt {attempt}/{_retries})")
            if attempt < _retries:
                time.sleep(3)
        except Exception as e:
            log.error(f"Telegram error: {type(e).__name__}")  # متن خطا توکن رو داره
            return False
    return False

# ── Google Sheets ────────────────────────────────────────────────────────────

def get_sheets_client():
    if not SHEETS_AVAILABLE or not GSHEET_CREDENTIALS or not GSHEET_ID:
        return None
    try:
        creds = Credentials.from_service_account_info(
            json.loads(GSHEET_CREDENTIALS),
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"],
        )
        log.info("Google Sheets connected")
        return gspread.authorize(creds)
    except Exception as e:
        log.error(f"Sheets auth error: {e}")
        return None

def open_jobs_sheet(client):
    """برگه‌ی Jobs رو باز می‌کنه و اگه نباشه می‌سازه"""
    book = client.open_by_key(GSHEET_ID)
    try:
        return book.worksheet(GSHEET_SHEET_NAME)
    except gspread.WorksheetNotFound:
        return book.add_worksheet(title=GSHEET_SHEET_NAME, rows=1000, cols=11)

def ensure_sheet_headers(client) -> None:
    if not client:
        return
    try:
        sheet = open_jobs_sheet(client)
        if not sheet.row_values(1):
            sheet.insert_row(
                ["Job Title", "Company", "Source", "Apply Link", "Posted",
                 "Salary", "Fit Score", "Location", "Saved At (UTC)", "Status", "Cover Letter Link"],
                1,
            )
    except Exception as e:
        log.error(f"Sheet header error: {e}")

def sheet_safe(value):
    """متن آگهی نباید در شیت به عنوان فرمول اجرا بشه"""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value

def batch_append_to_sheet(client, rows: list) -> None:
    if not client or not rows:
        return
    try:
        sheet = open_jobs_sheet(client)
        sheet.append_rows(rows, value_input_option="USER_ENTERED")
        log.info(f"Batch appended {len(rows)} rows to Google Sheets")
    except Exception as e:
        log.error(f"Sheet batch append error: {e}")

# ── Main ─────────────────────────────────────────────────────────────────────

def check_required_settings() -> None:
    if BALE_TOKEN and BALE_CHAT_ID and not TELEGRAM_TOKEN:
        return  # فقط بله
    for name, value in (("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN), ("TELEGRAM_CHAT_ID", TELEGRAM_CHAT_ID)):
        if not value:
            stop(f"{name} تنظیم نشده. در Settings → Secrets and variables → Actions یک Secret با همین اسم بساز.")

def check_telegram() -> None:
    """قبل از جستجو مطمئن میشه پیام‌ها به مقصد می‌رسن"""
    def call(method, **params):
        try:
            resp = requests.get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}", params=params, timeout=15)
            return resp.status_code
        except requests.exceptions.RequestException as e:
            # متن خطا آدرس و توکن رو داره، پس فقط نوعش لاگ میشه
            log.warning(f"Telegram check skipped: {type(e).__name__}")
            return None

    if call("getMe") in (401, 404):
        stop("تلگرام توکن ربات رو قبول نکرد. TELEGRAM_BOT_TOKEN رو دوباره از BotFather کپی کن.")
    if call("getChat", chat_id=TELEGRAM_CHAT_ID) in (400, 403):
        stop("ربات به چت دسترسی نداره. توی تلگرام ربات رو باز کن و Start رو بزن (یا ربات رو ادمین کانال کن) "
             "و TELEGRAM_CHAT_ID رو چک کن.")

def print_preview(qualified: list, stats: dict) -> None:
    print(f"\n{len(qualified)} qualified jobs | {stats['closed']} closed to your country | {stats['blacklisted']} filtered | "
          f"{stats['low_score']} low score | {stats['old']} old | {stats['seen']} duplicates\n")
    for i, (job, score, skills) in enumerate(qualified, 1):
        if i == MAX_JOBS_PER_RUN + 1:
            print(f"--- over the limit of {MAX_JOBS_PER_RUN}, left for later runs ---")
        print(f"{i:>3}. [{score:>3}] {job.get('title')} — {job.get('company') or 'Unknown'} ({job.get('source')}) "
              f"<{job.get('eligibility')}: {(job.get('location') or '')[:40]}>{' US company' if job.get('us_company') else ''}")
        if skills:
            print(f"           {', '.join(skills)} | missing: {', '.join(job.get('missing_skills') or [])[:80]}")
        print(f"           {job.get('url')}")

def collect_jobs() -> tuple:
    """آگهی‌های همه‌ی منابع + تعداد هر منبع"""
    raw_jobs = []
    source_counts = {}

    # ── منابع رایگان ─────────────────────────────────────────────────────────
    for fn, name in [
        (fetch_weworkremotely, "We Work Remotely"),
        (fetch_himalayas, "Himalayas"),
        (fetch_remoteok, "Remote OK"),
        (fetch_company_boards, "Companies"),
        (fetch_remotive, "Remotive"),
        (fetch_jobicy, "Jobicy"),
        (fetch_arbeitnow, "Arbeitnow"),
        (fetch_adzuna, "Adzuna"),
        (fetch_findwork, "FindWork"),
        (fetch_cloudflare_worker, "CF Worker"),
    ]:
        try:
            jobs = fn()
            source_counts[name] = len(jobs)
            raw_jobs.extend(jobs)
        except Exception as e:
            log.error(f"{name} failed: {e}\n{traceback.format_exc()}")
            source_counts[name] = 0

    # ── JSearch (اختیاری) ────────────────────────────────────────────────────
    jsearch_total = 0
    for priority in sorted(JSEARCH_QUERIES.keys()):
        if priority == 3 and not _should_run_p3():
            log.info("Skipping P3 JSearch queries (odd day)")
            continue
        for query in JSEARCH_QUERIES[priority]:
            try:
                jobs = search_jsearch(query)
                jsearch_total += len(jobs)
                raw_jobs.extend(jobs)
            except Exception as e:
                log.error(f"JSearch '{query}': {e}")
            time.sleep(1.5)
    source_counts["JSearch"] = jsearch_total
    return raw_jobs, source_counts

def select_jobs(raw_jobs: list, seen_jobs: dict) -> tuple:
    """آگهی‌های مناسب به ترتیب امتیاز؛ ردشده‌ها به seen_jobs اضافه میشن"""
    # ── فیلتر + امتیازدهی ────────────────────────────────────────────────────
    seen_ids = set()
    title_keys = set()
    stats = {"closed": 0, "not_contract": 0, "other_level": 0, "low_salary": 0, "far_hours": 0, "blacklisted": 0, "seen": 0, "old": 0, "low_score": 0}
    qualified = []

    for job in raw_jobs:
        try:
            jid = job.get("id") or job.get("url") or ""
            title_key = f"{(job.get('title') or '').lower().strip()}|{(job.get('company') or '').lower().strip()}"

            if not jid:
                continue
            if jid in seen_jobs or jid in seen_ids:
                stats["seen"] += 1
                continue
            if title_key in title_keys:
                stats["seen"] += 1
                seen_ids.add(jid)
                seen_jobs[jid] = True
                continue

            seen_ids.add(jid)
            title_keys.add(title_key)

            bl, _ = is_blacklisted(job)
            if bl:
                stats["blacklisted"] += 1
                seen_jobs[jid] = True
                continue

            if is_too_old(job):
                stats["old"] += 1
                seen_jobs[jid] = True
                continue

            if CONFIG["contract_only"] and not is_contract(job):
                stats["not_contract"] += 1
                seen_jobs[jid] = True
                continue

            levels = job_levels(job.get("title"))
            if CONFIG["levels"] and levels and not levels & set(CONFIG["levels"]):
                stats["other_level"] += 1
                seen_jobs[jid] = True
                continue

            if 0 < yearly_usd(job.get("salary")) < CONFIG["min_salary"]:
                stats["low_salary"] += 1
                seen_jobs[jid] = True
                continue

            home = UTC_OFFSETS.get(CONFIG["country"])
            if CONFIG["near_hours"] and home is not None and far_hours(utc_offsets(job), home):
                stats["far_hours"] += 1
                seen_jobs[jid] = True
                continue

            if job.get("relocation"):
                job = {**job, "eligibility": "relocation"}
            else:
                status, us_company = classify(job, CONFIG["country"])
                if status == "closed":
                    stats["closed"] += 1
                    seen_jobs[jid] = True
                    continue
                job = {**job, "eligibility": status, "us_company": us_company}

            score, skills = calculate_fit_score(job)
            job["warnings"] = warnings(job)
            if job["warnings"]:
                score = max(0, score - 20)
            if score < MIN_FIT_SCORE:
                stats["low_score"] += 1
                seen_jobs[jid] = True
                continue

            job = {**job, "missing_skills": missing_skills(job, MY_SKILLS)}
            qualified.append((job, score, skills))
        except Exception as e:
            log.error(f"Processing error: {e}")

    qualified.sort(key=lambda x: x[1], reverse=True)

    log.info(
        f"Qualified: {len(qualified)} | Closed: {stats['closed']} | BL: {stats['blacklisted']} | "
        f"Seen: {stats['seen']} | Old: {stats['old']} | Low: {stats['low_score']}"
    )
    return qualified, stats

def main(dry_run: bool = False) -> None:
    if not dry_run:
        check_required_settings()
        if TELEGRAM_TOKEN:
            check_telegram()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    log.info(f"=== SEO Job Scraper v5.0 started at {now} ===")

    seen_jobs = load_seen_jobs()
    sheets = None if dry_run else get_sheets_client()
    ensure_sheet_headers(sheets)

    raw_jobs, source_counts = collect_jobs()
    qualified, stats = select_jobs(raw_jobs, seen_jobs)

    if dry_run:
        print_preview(qualified, stats)
        return

    # ── ارسال به تلگرام ──────────────────────────────────────────────────────
    active_sources = {k: v for k, v in source_counts.items() if v > 0}
    sources_line = " | ".join(f"{k}: {v}" for k, v in active_sources.items())

    if not qualified:
        send_message(
            f"🔍 <b>Daily Report</b>\n📅 {now}\n\n"
            f"No qualified jobs found.\n\n"
            f"📌 {sources_line or 'No sources'}\n"
            f"🌍 {stats['closed']} closed to your country | "
            f"⛔ {stats['blacklisted']} filtered | "
            f"📉 {stats['low_score']} low score | "
            f"🔁 {stats['seen']} duplicates | "
            f"🕐 {stats['old']} old"
        )
        save_seen_jobs(seen_jobs)
        return

    send_message(
        f"🤖 <b>New {html.escape(CONFIG['name'])} Jobs</b>\n"
        f"📅 {now}\n\n"
        f"✅ <b>{len(qualified)}</b> jobs (sorted by fit)\n"
        f"🌍 {stats['closed']} closed to your country | "
        f"⛔ {stats['blacklisted']} filtered | "
        f"📉 {stats['low_score']} low | "
        f"🔁 {stats['seen']} dupes\n\n"
        f"📌 {sources_line}\n"
        f"🤖 ChatGPT Cover Letter: ON\n"
        f"➖➖➖➖➖➖➖➖"
    )
    time.sleep(1.5)

    sent = 0
    sheet_rows = []

    for job, score, skills in qualified[:MAX_JOBS_PER_RUN]:
        try:
            buttons = build_job_buttons(job)
            msg = format_job(job, score, skills)

            if send_message(msg, reply_markup=buttons if buttons else None):
                sent += 1
                # فقط بعد از ارسال موفق؛ بقیه در اجرای بعدی دوباره بررسی میشن
                seen_jobs[job.get("id") or job.get("url")] = True
                sheet_rows.append([sheet_safe(v) for v in (
                    job.get("title", ""), job.get("company", ""),
                    job.get("source", ""), job.get("url", ""),
                    job.get("posted_at", ""), job.get("salary", ""),
                    score, job.get("location", ""),
                    datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
                    "New", build_chatgpt_url(job),
                )])

            time.sleep(1.5)
        except Exception as e:
            log.error(f"Send error: {e}")

    # جمعه‌ها
    if datetime.now(timezone.utc).weekday() == 4 and skill_report(qualified):
        send_message(skill_report(qualified))

    batch_append_to_sheet(sheets, sheet_rows)
    save_seen_jobs(seen_jobs)
    log.info(f"=== Done. Sent {sent}/{len(qualified)} ===")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Find remote jobs and send them to Telegram")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the jobs instead of sending them; needs no Telegram token and saves nothing")
    main(dry_run=parser.parse_args().dry_run)
