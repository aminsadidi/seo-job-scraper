"""
صفحه‌ی استخدام خود شرکت‌ها، و تشخیص مهارت و نوع همکاری از متن آگهی.

این شرکت‌ها موقع اضافه شدن آگهی «همه‌جای دنیا»، منطقه‌ای یا بدون ذکر محل داشتن.
برای اضافه کردن شرکت جدید: (سامانه، شناسه در آدرس صفحه‌ی استخدام، اسم، شرکت آمریکایی؟)
"""

import html
import re

COMPANY_BOARDS = [
    ("greenhouse", "canonical", "Canonical", False),
    ("greenhouse", "sportygroup", "Sporty Group", False),
    ("greenhouse", "okx", "OKX", False),
    ("greenhouse", "consensys", "Consensys", True),
    ("greenhouse", "wikimedia", "Wikimedia Foundation", True),
    ("greenhouse", "speechify", "Speechify", True),
    ("lever", "superside", "Superside", False),
    ("lever", "binance", "Binance", False),
    ("ashby", "supabase", "Supabase", True),
    ("ashby", "railway", "Railway", True),
    ("ashby", "camunda", "Camunda", False),
    ("ashby", "posthog", "PostHog", True),
    ("ashby", "elevenlabs", "ElevenLabs", True),
]

BOARD_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
}


def parse_board(system: str, data) -> list:
    """(id, عنوان، متن، آدرس، محل، تاریخ، نوع همکاری) برای هر آگهی"""
    if system == "greenhouse":
        return [(j["id"], j["title"], html.unescape(j.get("content") or ""), j["absolute_url"],
                 (j.get("location") or {}).get("name") or "", (j.get("first_published") or j.get("updated_at") or "")[:10], "")
                for j in data["jobs"]]
    if system == "lever":
        return [(j["id"], j["text"], j.get("descriptionPlain") or "", j["hostedUrl"],
                 (j.get("categories") or {}).get("location") or "", "", (j.get("categories") or {}).get("commitment") or "")
                for j in data]
    return [(j["id"], j["title"], j.get("descriptionPlain") or j.get("descriptionHtml") or "", j["jobUrl"],
             "; ".join([j.get("location") or "", *(s.get("location") or "" for s in j.get("secondaryLocations") or [])]).strip("; "),
             (j.get("publishedAt") or "")[:10], j.get("employmentType") or "")
            for j in data["jobs"] if j.get("isListed", True)]


# ── مهارت‌ها ────────────────────────────────────────────────────────────────

KNOWN_SKILLS = """
python javascript typescript java kotlin swift golang rust php ruby scala c++ c# .net sql react vue angular svelte
next.js node.js django fastapi flask laravel rails spring graphql tailwind css html webpack figma sketch photoshop
illustrator webflow wordpress shopify woocommerce docker kubernetes terraform ansible aws azure gcp linux git ci/cd
jenkins postgresql mysql mongodb redis elasticsearch kafka rabbitmq snowflake dbt airflow spark tableau looker
pandas pytorch tensorflow scikit-learn langchain rag llm nlp mlops selenium cypress playwright jest react+native
flutter seo ahrefs semrush google+analytics google+ads google+tag+manager google+search+console meta+ads tiktok+ads
hubspot salesforce marketo mailchimp klaviyo zapier n8n make.com notion jira copywriting email+marketing a/b+testing
technical+seo link+building keyword+research content+strategy quickbooks xero netsuite sap zendesk intercom
""".split()
# این‌ها کلمه‌ی معمولی انگلیسی هم هستن؛ فقط با حرف بزرگ حساب میشن
_ORDINARY_WORDS = {"swift", "spring", "spark", "sketch", "rust", "react", "notion", "looker", "rails", "flask", "jest"}
_SKILLS = [(s, re.compile(r"(?<!\w)" + re.escape(s.capitalize() if s in _ORDINARY_WORDS else s) + r"(?!\w)", 0 if s in _ORDINARY_WORDS else re.I)) for s in (k.replace("+", " ") if k != "c++" else k for k in KNOWN_SKILLS)]


def missing_skills(job: dict, mine: list) -> list:
    """مهارت‌های شناخته‌شده‌ی آگهی که کاربر ننوشته، به ترتیب تعداد تکرار در متن"""
    text = f"{job.get('title') or ''} {re.sub(r'<[^>]*>', ' ', html.unescape(job.get('description') or ''))}"
    known = " | ".join(mine).lower()
    found = [(len(p.findall(text)), s) for s, p in _SKILLS if not re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", known)]
    return [s for n, s in sorted(found, key=lambda f: -f[0]) if n]


_LEVELS = {level: re.compile(rf"\b(?:{words})\b", re.I) for level, words in {
    "intern": r"intern(?:ship)?|trainee|apprentice(?:ship)?|working student|werkstudent",
    "junior": r"junior|jr|entry[- ]level|graduate|associate",
    "mid": r"mid|mid[- ]?level|middle|intermediate|medior",
    "senior": r"senior|sr|staff|principal",
    "lead": r"lead(?![- ]gen)|head|director|chief|vp|vice president",
}.items()}


def job_levels(title: str) -> set:
    """سطح‌هایی که از عنوان معلومه؛ خالی یعنی نامشخص"""
    return {level for level, pattern in _LEVELS.items() if pattern.search(title or "")}


_CONTRACT = re.compile(r"\b(?:contract(?:or)?|freelanc\w*|part[ -_]?time|temporary|intern(?:ship)?)\b", re.I)


def is_contract(job: dict) -> bool:
    """پروژه‌ای، پاره‌وقت، قراردادی یا کارآموزی"""
    return bool(_CONTRACT.search(f"{job.get('type') or ''} {job.get('title') or ''}"))
