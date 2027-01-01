"""
تنظیمات جستجوی شغل.

پیش‌فرض‌ها برای SEO هستن. برای هر حوزه‌ی دیگه، یک فایل config.json کنار bot.py بذار
(یا مسیرش رو در متغیر JOB_CONFIG بده). هر کلیدی که ننویسی، مقدار پیش‌فرضش می‌مونه
و لیست خالی یعنی «هیچی».
"""

import json
import os
from copy import deepcopy
from pathlib import Path

from job_location import COUNTRIES

WWR_CATEGORIES = (
    "programming", "full-stack-programming", "front-end-programming", "back-end-programming", "design",
    "sales-and-marketing", "product", "devops-sysadmin", "customer-support", "management-and-finance",
)

DEFAULTS = {
    "name": "SEO",
    "skills": [
        "python", "wordpress", "technical seo", "on-page seo",
        "screaming frog", "ahrefs", "semrush", "google analytics",
        "google search console", "content", "keyword research",
        "html", "cms", "link building", "schema",
    ],
    # کلماتی که اگه در عنوان آگهی باشن، ۱۲ امتیاز اضافه میشه
    "title_keywords": ["seo", "content", "wordpress", "copywriter", "editor", "organic", "search"],
    "boost_keywords": {
        "technical seo": 20, "python": 18, "wordpress": 15,
        "junior": 18, "entry level": 15, "associate": 12,
        "seo specialist": 12, "seo editor": 12, "content editor": 10,
        "on-page": 10, "part-time": 8, "contract": 5,
        "remote-first": 8, "async": 5, "flexible": 4,
    },
    # امتیاز منفی؛ فقط در عنوان آگهی بررسی میشه
    "title_penalties": {
        "senior": 20, "sr": 20, "lead": 20, "staff": 25, "principal": 30,
        "director": 30, "head of": 30,
    },
    "blacklist_keywords": [
        "us residents only", "must reside in us", "must be located in us",
        "must be based in the us", "must be based in us",
        "must be authorized to work in the us",
        "senior seo", "head of seo", "director of seo", "vp of",
        "agency", "full stack", "fullstack",
        "native english speaker only",
        "10+ years", "8+ years", "7+ years",
    ],
    # خالی یعنی prompt.txt استفاده بشه؛ متغیرها: {title} {company} {url}
    "cover_letter_prompt": "",
    # کد دو حرفی کشوری که توش زندگی می‌کنی، مثل IR یا TR. خالی یعنی فقط آگهی‌های بدون محدودیت کشور
    "country": "",
    # آگهی‌های حضوری با ویزا/نقل مکان هم بیان؟ (فعلاً آلمان، از Arbeitnow)
    "relocation": False,
    # فقط پروژه‌ای، قراردادی، پاره‌وقت و کارآموزی
    "contract_only": False,
    # فقط این سطح‌ها؛ خالی یعنی همه. آگهی‌هایی که سطحشون معلوم نیست همیشه میان
    "levels": [],
    # حداقل حقوق سالانه به دلار؛ آگهی‌های بدون حقوق همیشه میان
    "min_salary": 0,
    # آگهی‌هایی که ساعت کاریشون بیشتر از ۴ ساعت با کشورت فاصله داره حذف بشن
    "near_hours": False,
    "min_fit_score": 35,
    "max_jobs_per_run": 20,
    "max_job_age_days": 21,
    # اولویت ۱ و ۲ هر روز، اولویت ۳ فقط روزهای زوج
    "jsearch_queries": {
        "1": ["Junior SEO remote", "Technical SEO remote", "SEO Python remote"],
        "2": ["SEO Content Editor remote", "WordPress SEO Specialist remote"],
        "3": ["on-page SEO specialist remote", "SEO copywriter remote"],
    },
    # API رایگان Remotive فعلاً جستجو رو نادیده می‌گیره و همیشه همون لیست رو میده؛ یک درخواست کافیه
    "remotive_queries": [{"search": "seo"}],
    "jobicy_queries": [
        {"tag": "seo", "count": 20},
        {"tag": "content marketing", "count": 15},
        {"tag": "wordpress", "count": 10},
    ],
    # دسته‌های We Work Remotely؛ لیست کامل در WWR_CATEGORIES
    "wwr_categories": ["sales-and-marketing"],
    "himalayas_queries": ["seo", "content editor", "wordpress"],
    "adzuna_queries": ["seo", "technical seo", "seo specialist"],
    "findwork_search": "seo",
    # این دو سایت فقط آگهی‌هایی رو نگه می‌دارن که یکی از این عبارت‌ها رو داشته باشن
    "arbeitnow_terms": ["seo", "search engine optimization", "content editor", "technical seo", "wordpress seo"],
    "findwork_terms": ["seo", "search engine", "content editor", "wordpress", "technical seo", "organic", "keyword"],
}

LEVELS = ("intern", "junior", "mid", "senior", "lead")

_ITEM_TYPES = {"remotive_queries": dict, "jobicy_queries": dict}


class ConfigError(ValueError):
    pass


def _is_strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check(key: str, value) -> None:
    default = DEFAULTS[key]
    if key in ("boost_keywords", "title_penalties"):
        ok = isinstance(value, dict) and all(k.strip() and _is_int(v) and v >= 0 for k, v in value.items())
        expected = 'an object like {"react": 20}'
    elif key == "jsearch_queries":
        ok = isinstance(value, dict) and set(value) <= {"1", "2", "3"} and all(map(_is_strings, value.values()))
        expected = 'an object with keys "1", "2", "3" and lists of texts'
    elif key in _ITEM_TYPES:
        ok = isinstance(value, list) and all(isinstance(v, dict) for v in value)
        expected = "a list of objects"
    elif key == "wwr_categories":
        ok = _is_strings(value) and set(value) <= set(WWR_CATEGORIES)
        expected = f"a list from: {', '.join(WWR_CATEGORIES)}"
    elif key == "levels":
        ok, expected = _is_strings(value) and set(value) <= set(LEVELS), f"a list from: {', '.join(LEVELS)}"
    elif key == "country":
        ok, expected = value == "" or value in COUNTRIES, 'empty or a known two-letter country code like "IR"'
    elif isinstance(default, bool):
        ok, expected = isinstance(value, bool), "true or false"
    elif isinstance(default, list):
        ok, expected = _is_strings(value), "a list of texts"
    elif isinstance(default, int):
        ok, expected = _is_int(value) and value >= 0, "a whole number, 0 or more"
    else:
        ok, expected = isinstance(value, str), "a text"
    if not ok:
        raise ConfigError(f"'{key}' must be {expected}")


def merge_config(overrides) -> dict:
    if not isinstance(overrides, dict):
        raise ConfigError("the file must contain a JSON object")
    unknown = sorted(set(overrides) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"unknown settings: {', '.join(unknown)}. Valid: {', '.join(DEFAULTS)}")
    for key, value in overrides.items():
        _check(key, value)
    return {**deepcopy(DEFAULTS), **overrides}


def load_config(base_dir: Path) -> dict:
    """config.json + متغیر USER_COUNTRY که به country اولویت داره"""
    config = _read_config(base_dir)
    country = os.environ.get("USER_COUNTRY", "").strip().upper()
    if country:
        try:
            _check("country", country)
        except ConfigError as e:
            raise ConfigError(f"USER_COUNTRY: {e}") from e
        config["country"] = country
    return config


def _read_config(base_dir: Path) -> dict:
    custom = os.environ.get("JOB_CONFIG", "").strip()
    path = base_dir / (custom or "config.json")
    if not path.exists():
        if custom:
            raise ConfigError(f"JOB_CONFIG file not found: {path}")
        return deepcopy(DEFAULTS)
    try:
        return merge_config(json.loads(path.read_text(encoding="utf-8-sig")))
    except (json.JSONDecodeError, ConfigError) as e:
        raise ConfigError(f"{path.name}: {e}") from e
