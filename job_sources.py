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


def _plain(job: dict) -> str:
    return f"{job.get('title') or ''} {re.sub(r'<[^>]*>', ' ', html.unescape(job.get('description') or ''))}"


def missing_skills(job: dict, mine: list) -> list:
    """مهارت‌های شناخته‌شده‌ی آگهی که کاربر ننوشته، به ترتیب تعداد تکرار در متن"""
    known = " | ".join(mine).lower()
    text = _plain(job)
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


# ── نشانه‌های آگهی مشکوک ─────────────────────────────────────────────────────

_WARNINGS = {
    "fee": re.compile(r"\b(?:pay|send|deposit|transfer)\b[^.]{0,40}\b(?:registration|training|processing|onboarding|starter[- ]kit"
                      r"|background[- ]check|refundable|security)\b[^.]{0,15}\b(?:fee|deposit|cost)s?\b", re.I),
    "check": re.compile(r"\b(?:buy|purchase)\b[^.]{0,30}\bgift cards?\b|\b(?:cash|deposit) (?:the|a|our) (?:che(?:ck|que))\b", re.I),
    "chat": re.compile(r"\b(?:t|wa)\.me/|\b(?:whats\s?app|telegram)\b[^.]{0,20}(?:@\w{4,}|\+?\d[\d ()-]{7,})", re.I),
    "email": re.compile(r"[\w.+-]+@(?:gmail|yahoo|outlook|hotmail)\.com\b", re.I),
}
_NEGATED = re.compile(r"\b(?:never|not|no|don.?t|won.?t|without)\b[^.]{0,60}$", re.I)


def warnings(job: dict) -> list:
    """fee: پول پیش | check: چک یا کارت هدیه | chat: استخدام با پیام‌رسان | email: ایمیل شخصی"""
    text = _plain(job)
    return [name for name, pattern in _WARNINGS.items()
            if any(not _NEGATED.search(text[:m.start()]) for m in pattern.finditer(text))]


# ── حقوق و ساعت کاری ─────────────────────────────────────────────────────────

# نرخ تقریبی؛ فقط برای مقایسه با حداقل حقوق کاربر
_USD = {"USD": 1, "$": 1, "EUR": 1.1, "€": 1.1, "GBP": 1.3, "£": 1.3, "CAD": 0.72, "AUD": 0.65, "CHF": 1.15, "INR": 0.012, "PLN": 0.27}
_PER_YEAR = [(r"/\s*h|hour", 2000), (r"/\s*d|daily|per day", 240), (r"/\s*w|week", 50), (r"/\s*mo|month", 12)]


def yearly_usd(salary) -> int:
    """بیشترین حقوق آگهی به دلار در سال؛ ۰ یعنی نامعلوم"""
    text = str(salary or "")
    currency = next((rate for code, rate in _USD.items() if code in text.upper()), 0)
    numbers = [float(n.replace(",", "")) * (1000 if k else 1) for n, k in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", text, re.I)]
    if not numbers or not currency:
        return 0
    times = next((t for pattern, t in _PER_YEAR if re.search(pattern, text, re.I)), 1)
    amount = int(max(numbers) * currency * times)
    return amount if amount >= 1000 else 0


_ZONES = {"PST": -8, "PDT": -8, "PT": -8, "PACIFIC": -8, "MST": -7, "CST": -6, "CDT": -6, "EST": -5, "EDT": -5, "ET": -5, "EASTERN": -5,
          "GMT": 0, "UTC": 0, "BST": 0, "WET": 0, "CET": 1, "CEST": 1, "EET": 2, "EEST": 2}
_ZONE = r"\b(?P<zone>(?-i:PST|PDT|PT|MST|CST|CDT|EST|EDT|ET|GMT|UTC|BST|WET|CET|CEST|EET|EEST)|Pacific|Eastern)\b(?P<shift>\s?[+-]\s?\d{1,2})?"
_HOURS = [re.compile(_ZONE + r"(?:/\w+)?(?: \w+)? (?:time ?zones?|(?:business |working |work |core )?hours)", re.I),
          re.compile(r"time ?zones?\s*(?:is|:)?\s*" + _ZONE, re.I)]


def utc_offsets(job: dict) -> list:
    """ساعت‌هایی که آگهی صریح گفته؛ خالی یعنی مهم نیست یا ننوشته"""
    if job.get("timezones"):
        return sorted(job["timezones"])
    text = _plain(job)
    return sorted({_ZONES[m["zone"].upper()] + (int(m["shift"].replace(" ", "")) if m["shift"] else 0)
                   for pattern in _HOURS for m in pattern.finditer(text)})


def far_hours(offsets: list, mine: float) -> bool:
    """همه‌ی ساعت‌های آگهی بیشتر از ۴ ساعت با کاربر فاصله دارن"""
    return bool(offsets) and all(min(abs(o - mine), 24 - abs(o - mine)) > 4 for o in offsets)
