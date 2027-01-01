"""
آیا کاربر از کشوری که هست می‌تونه برای این آگهی اقدام کنه؟

classify() یکی از این‌ها رو برمی‌گردونه:
  open     همه‌جای دنیا، یا کشور کاربر صریحاً نوشته شده
  region   منطقه‌ای که کشور کاربر توشه (مثل EMEA)
  unknown  آگهی چیزی نگفته
  closed   فقط کشورهای دیگه
"""

import html
import re
from functools import lru_cache

_REGIONS = {
    "EUROPE": "AL AD AT BE BA BG BY CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SK UA XK",
    "EU": "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK",
    "MIDDLE EAST": "AE BH CY EG IL IQ IR JO KW LB OM PS QA SA SY TR YE",
    "AFRICA": "AO BF BI BJ BW CD CI CM DZ EG ET GA GH KE LY MA MG ML MU MW MZ NA NE NG RW SD SN SO TG TN TZ UG ZA ZM ZW",
    "ASIA": "AE AF AM AZ BD BH BN BT CN GE HK ID IL IN IQ IR JO JP KG KH KR KW KZ LA LB LK MM MN MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TM TR TW UZ VN YE",
    "OCEANIA": "AU FJ NZ PG",
    "NORTH AMERICA": "CA MX US",
    "LATAM": "AR BO BR BZ CL CO CR CU DO EC GT GY HN HT JM MX NI PA PE PR PY SR SV TT UY VE",
}
REGIONS = {name: frozenset(codes.split()) for name, codes in _REGIONS.items()}
REGIONS["EMEA"] = REGIONS["EUROPE"] | REGIONS["MIDDLE EAST"] | REGIONS["AFRICA"]
REGIONS["MENA"] = REGIONS["MIDDLE EAST"] | frozenset("DZ LY MA SD TN".split())
# آسیای غربی معمولاً جزو APAC حساب نمیشه
REGIONS["APAC"] = (REGIONS["ASIA"] - REGIONS["MIDDLE EAST"] - frozenset("AM AZ GE".split())) | REGIONS["OCEANIA"]
REGIONS["AMERICAS"] = REGIONS["NORTH AMERICA"] | REGIONS["LATAM"]
REGIONS["SOUTH AMERICA"] = frozenset("AR BO BR CL CO EC GY PE PY SR UY VE".split())
REGIONS["DACH"] = frozenset("AT CH DE".split())
REGIONS["NORDICS"] = frozenset("DK FI IS NO SE".split())

_REGION_ALIASES = {
    "EUROPE": "europe", "EU": "eu|european union", "MIDDLE EAST": "middle east|middle-east", "AFRICA": "africa",
    "ASIA": "asia", "OCEANIA": "oceania", "NORTH AMERICA": "north america",
    "LATAM": "latam|latin america|central america|caribbean", "EMEA": "emea", "MENA": "mena",
    "APAC": "apac|asia pacific|asia-pacific", "AMERICAS": "americas", "SOUTH AMERICA": "south america",
    "DACH": "dach", "NORDICS": "nordics|scandinavia",
}

_COUNTRY_NAMES = """
AE:uae|united arab emirates|dubai AF:afghanistan AL:albania AM:armenia AR:argentina AT:austria AU:australia
AZ:azerbaijan BA:bosnia BD:bangladesh BE:belgium BG:bulgaria BH:bahrain BO:bolivia BR:brazil BY:belarus CA:canada
CH:switzerland CL:chile CN:china CO:colombia CR:costa rica CU:cuba CY:cyprus CZ:czechia|czech republic
DE:germany|berlin|munich|hamburg DK:denmark DO:dominican republic DZ:algeria EC:ecuador EE:estonia EG:egypt
ES:spain ET:ethiopia FI:finland FR:france|paris GB:uk|united kingdom|great britain|england|scotland|wales|london
GE:georgia GH:ghana GR:greece GT:guatemala HK:hong kong HR:croatia HU:hungary ID:indonesia IE:ireland IL:israel
IN:india IQ:iraq IR:iran IS:iceland IT:italy JM:jamaica JO:jordan JP:japan KE:kenya KG:kyrgyzstan KH:cambodia
KR:south korea|korea KW:kuwait KZ:kazakhstan LB:lebanon LK:sri lanka LT:lithuania LU:luxembourg LV:latvia
MA:morocco MD:moldova ME:montenegro MK:macedonia|north macedonia MN:mongolia MT:malta MX:mexico MY:malaysia
NG:nigeria NL:netherlands NO:norway NP:nepal NZ:new zealand OM:oman PA:panama PE:peru PH:philippines PK:pakistan
PL:poland PR:puerto rico PT:portugal PY:paraguay QA:qatar RO:romania RS:serbia RU:russia RW:rwanda SA:saudi arabia
SE:sweden SG:singapore SI:slovenia SK:slovakia SN:senegal SV:el salvador SY:syria TH:thailand TJ:tajikistan
TN:tunisia TR:turkey|türkiye|turkiye TW:taiwan TZ:tanzania UA:ukraine UG:uganda
US:usa|us|u.s.|u.s|united states|united states of america|america UY:uruguay UZ:uzbekistan VE:venezuela
VN:vietnam ZA:south africa ZM:zambia ZW:zimbabwe
"""
COUNTRIES = {code: names.strip().split("|")
             for code, names in re.findall(r"([A-Z]{2}):(.+?)(?=\s[A-Z]{2}:|\s*$)", " ".join(_COUNTRY_NAMES.split()))}

# ساعت تقریبی هر کشور؛ کشورهای بزرگ، منطقه‌ی پرجمعیت‌تر
UTC_OFFSETS = {
    "IR": 3.5, "TR": 3, "AE": 4, "DE": 1, "CA": -5, "GB": 0, "AF": 4.5, "IQ": 3, "AM": 4, "GE": 4, "OM": 4, "NL": 1, "SE": 1, "FR": 1,
    "IT": 1, "ES": 1, "AU": 10, "US": -6, "AT": 1, "CH": 1, "BE": 1, "DK": 1, "NO": 1, "FI": 2, "PL": 1, "PT": 0, "CY": 2, "GR": 2,
    "RO": 2, "RS": 1, "UA": 2, "RU": 3, "KZ": 5, "UZ": 5, "TJ": 5, "AZ": 4, "QA": 3, "KW": 3, "SA": 3, "BH": 3, "LB": 2, "SY": 3,
    "JO": 3, "EG": 2, "PK": 5, "IN": 5.5, "MY": 8, "ID": 7, "TH": 7, "SG": 8, "JP": 9, "KR": 9, "NZ": 12, "BR": -3, "MX": -6, "ZA": 2,
}

# کشورهایی که شرکت‌های آمریکایی معمولاً به خاطر تحریم ازشون نیرو نمی‌گیرن
SANCTIONED = frozenset("CU IR SY".split())

_WORLDWIDE = re.compile(r"\b(anywhere|worldwide|world wide|global|globally|international)\b", re.I)
_PLACES = sorted(
    [(alias, REGIONS[r]) for r, names in _REGION_ALIASES.items() for alias in names.split("|")]
    + [(name, frozenset([code])) for code, names in COUNTRIES.items() for name in names],
    key=lambda p: -len(p[0]))
_PLACE_PATTERNS = [(re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.I), codes) for name, codes in _PLACES]

_US = r"(?:the )?(?:U\.?S\.?A?\b\.?|United States(?: of America)?)"
_CLOSED_TEXT = re.compile("|".join([
    rf"\b(?:based|located|reside|residing|live|living) (?:physically )?(?:in|within) {_US}(?! or\b| and\b|,)",
    rf"authori[sz](?:ed|ation) to work (?:lawfully |legally )?(?:in|within|for any employer in) {_US}",
    rf"(?:eligible|legally able|legal right) to work in {_US}",
    r"\b(?-i:US|U\.S\.) (?:citizen|person|resident)(?:s|ship)?\b",
    r"\bsecurity clearance\b", r"\bTS/SCI\b",
    rf"\bremote[ ,(–-]+(?-i:US|USA|U\.S\.)(?!\w)",
]), re.I)
_SANCTIONS_TEXT = re.compile(r"\b(?:sanctioned (?:countr|region|territor|jurisdiction)\w*|embargoed (?:countr|region)\w*"
                             r"|(?:except|excluding|not available in|other than)\b[^.]{0,80}\bIran)\b", re.I)
_US_COMPANY = re.compile(r"Headquarters:\s*(?:</?\w+[^>]*>|\s)*[^<\n]{0,60}?(?:\bUSA?\b|United States|New York|San Francisco|,\s*(?:"
                         r"AZ|CA|CO|CT|FL|GA|IL|MA|MD|MI|MN|NC|NJ|NV|NY|OH|OR|PA|TN|TX|UT|VA|WA)\b)")


@lru_cache(maxsize=4096)
def _mentions(pattern, text: str) -> bool:
    return bool(pattern.search(text))


@lru_cache(maxsize=4096)
def parse_location(text: str) -> tuple:
    """(همه‌جای دنیا؟، کشورهای صریح، کشورهای منطقه‌ها، متن نامفهوم؟)"""
    text = re.sub(r"\([^)]*timezones?[^)]*\)|\b[\w ]+ timezones?\b", " ", text or "", flags=re.I)
    if _WORLDWIDE.search(text):
        return True, set(), set(), False
    named, regional = set(), set()
    for pattern, codes in _PLACE_PATTERNS:
        text, n = pattern.subn(" ", text)
        if n:
            (named if len(codes) == 1 else regional).update(codes)
    leftover = re.sub(r"\b(remote|only|flexible|n/?a|and|or|the|hybrid)\b|[^\w]", "", text, flags=re.I)
    return False, named, regional, bool(leftover)


def classify(job: dict, country: str) -> tuple:
    """(وضعیت، شرکت آمریکایی برای کاربر کشور تحریمی؟)"""
    location = job.get("location") or ""
    description = html.unescape(job.get("description") or "")
    if not re.search(r"remote", location, re.I) and re.search(r"\b(hybrid|on-?site|in-?office)\b", location, re.I):
        return "closed", False
    worldwide, named, regional, unclear = parse_location(location)

    if country in SANCTIONED and _mentions(_SANCTIONS_TEXT, description):
        return "closed", False
    if country != "US" and _mentions(_CLOSED_TEXT, f"{job.get('title') or ''}. {description}"):
        return "closed", False
    # محدودیت داخل عنوان، مثل «Developer (Europe)»
    for part in re.findall(r"\(([^)]*)\)", job.get("title") or ""):
        everywhere, countries, area, other = parse_location(part)
        if (countries or area) and not everywhere and not other and country not in countries | area:
            return "closed", False
    risky = country in SANCTIONED and bool(job.get("us_company") or _mentions(_US_COMPANY, description))
    if worldwide or country in named:
        return "open", risky
    if country in regional:
        return "region", risky
    if named or regional or unclear:
        # بدون کشور مشخص، منطقه‌ی بزرگ رو نگه می‌داریم ولی کشور مشخص رو نه
        return ("region" if not country and regional else "closed"), risky
    return "unknown", risky
