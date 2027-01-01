"""
ارسال روزانه‌ی ربات عمومی: مشترک‌ها رو از Worker می‌گیره و برای هر کدوم آگهی‌های تازه می‌فرسته.

لاگ GitHub Actions عمومیه؛ پس هیچ شناسه، شغل یا متن خطایی لاگ نمیشه، فقط تعدادها.
"""

import hashlib
import hmac
import html
import json
import logging
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))

import bot
from job_config import ConfigError, merge_config
from job_location import UTC_OFFSETS, classify
from job_sources import far_hours, is_contract, job_levels, missing_skills, utc_offsets, warnings, yearly_usd

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
SERVICE_URL = os.environ.get("SERVICE_URL", "").strip().rstrip("/")
TELEGRAM_API = "https://api.telegram.org"
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()
JOBS_PER_USER = 10
JOBS_IN_CHANNEL = 5
MIN_REPORTS = 3  # کمتر از این تعداد گزارش نشون داده نمیشه
MAX_SOURCE_REQUESTS = 250
MAX_POOL = 1500

RETRY_WAITS = (5, 15, 30, 60, 60)

real_get = requests.get
real_sleep = time.sleep


def derive(purpose: str) -> str:
    return hmac.new(TOKEN.encode(), purpose.encode(), hashlib.sha256).hexdigest()


def service(method: str, path: str, **kwargs):
    # آدرس تازه‌ی workers.dev چند دقیقه طول می‌کشه تا فعال بشه؛ همه‌ی درخواست‌ها قابل تکرارن
    for wait in (*RETRY_WAITS, None):
        try:
            resp = requests.request(method, SERVICE_URL + path, timeout=30,
                                    headers={"Authorization": f"Bearer {derive('api')}"}, **kwargs)
            if resp.status_code < 500 or wait is None:
                break
        except requests.exceptions.ConnectionError:
            if wait is None:
                raise
        real_sleep(wait)
    resp.raise_for_status()
    return resp


def telegram(method: str, payload: dict):
    for _ in range(3):
        resp = requests.post(f"{TELEGRAM_API}/bot{TOKEN}/{method}", json=payload, timeout=20)
        if resp.status_code != 429:
            return resp
        time.sleep(resp.json().get("parameters", {}).get("retry_after", 5) + 1)
    return resp


class CachedGet:
    """هر جستجو فقط یک بار از سایت‌ها گرفته میشه، حتی اگه صد نفر همون شغل رو بخوان"""

    def __init__(self):
        self.cache, self.count = {}, 0

    def __call__(self, url, params=None, **kwargs):
        # Remotive جستجو رو نادیده می‌گیره؛ یک درخواست برای همه کافیه
        key = url if "remotive.com" in url else (url, json.dumps(params, sort_keys=True))
        if key not in self.cache:
            if self.count >= MAX_SOURCE_REQUESTS:
                raise RuntimeError("source request limit reached")
            self.count += 1
            time.sleep(1)
            try:
                self.cache[key] = real_get(url, params=params, **kwargs)
            except requests.exceptions.RequestException as e:
                self.cache[key] = e
        result = self.cache[key]
        if isinstance(result, Exception):
            raise result
        return result


def key_of(job: dict) -> str:
    """شناسه‌ی کوتاه آگهی برای دکمه‌های تلگرام (حداکثر ۶۴ بایت)"""
    return hashlib.sha256(str(job["id"] or job["url"]).encode()).hexdigest()[:12]


_WORD = re.compile(r"[a-z][a-z+#.]{2,}")
_IGNORED = {"and", "the", "for", "with", "remote", "engineer", "developer", "manager", "specialist"}


def company_reports(companies: dict, job: dict, country: str) -> dict:
    name = str(job.get("company") or "").strip().lower()
    return {**companies.get(f"{name}|{country}", {}), **companies.get(f"{name}|*", {})}


def personalize(jobs: list, user: dict) -> list:
    """امتیازها بر اساس 👍 و 👎های قبلی کاربر و گزارش بقیه از شرکت"""
    own = set(_WORD.findall(" ".join(user["config"].get("title_keywords") or []).lower())) | _IGNORED
    taste = Counter()
    for vote in user.get("votes") or []:
        for word in set(_WORD.findall(vote["title"].lower())) - own:
            taste[word] += vote["vote"]
    result = []
    for job, score, skills in jobs:
        words = set(_WORD.findall(job["title"].lower()))
        change = sum(max(-2, min(2, taste[w])) * 5 for w in words)
        reports = job.get("reports") or {}
        if reports.get("scam", 0) >= MIN_REPORTS:
            continue
        if reports.get("closed", 0) >= MIN_REPORTS:
            change -= 30
        elif reports.get("replied", 0) >= MIN_REPORTS:
            change += 10
        score = min(100, score + max(-30, min(20, change)))
        if score >= bot.MIN_FIT_SCORE:
            result.append((job, score, skills))
    return sorted(result, key=lambda j: -j[1])


TEXT = {
    "fa": {
        "share": "📤 برای دوستت بفرست", "title": "💼 <b>{} آگهی تازه برای تو</b>",
        "marks": "🟢 از کشورت میشه اقدام کرد | 🟡 منطقه‌ای، شرایط رو چک کن | ⚪️ نامشخص | 🛂 حضوری با ویزا",
        "us": "⚠️ شرکت آمریکایی، احتمال مشکل تحریم", "closed": "⛔️ {} کاربر گفتن کشورت رو قبول نمی‌کنه",
        "replied": "💬 {} کاربر از کشورت جواب گرفتن", "scam": "🚨 {} کاربر این شرکت رو مشکوک گزارش کردن",
        "missing": "📚 توی مهارت‌هات نیست: {}", "warn": "🚨 احتیاط: {}", "warnings": bot.WARNING_TEXT,
        "footer": "👇 شماره‌ی آگهی رو بزن تا نظرت رو بگی یا «اقدام کردم» رو ثبت کنی.\nآگهی بیشتر: /jobs | درخواست‌هام: /applied | تنظیمات: /settings",
        "asked": "⏰ یک هفته پیش برای <b>{}</b>{} اقدام کردی. جواب دادن؟", "at": " در {}",
        "yes": "🎉 آره", "no": "نه", "geo": "🌍 کشورم رو قبول نکردن", "text": "✍️ متن پیگیری بده",
        "learn": "📚 <b>چی یاد بگیری بیشتر به دردت می‌خوره؟</b> (بین {} آگهی مناسب امروز)", "in_jobs": "• {}: در {} آگهی",
    },
    "en": {
        "share": "📤 Share with a friend", "title": "💼 <b>{} new jobs for you</b>",
        "marks": "🟢 open to your country | 🟡 regional, check the terms | ⚪️ unclear | 🛂 on-site with a visa",
        "us": "⚠️ US company, sanctions may be a problem", "closed": "⛔️ {} users say it does not accept your country",
        "replied": "💬 {} users from your country got a reply", "scam": "🚨 {} users reported this company as suspicious",
        "missing": "📚 Not in your skills: {}", "warn": "🚨 Careful: {}",
        "warnings": {"fee": "mentions a payment by the applicant", "check": "mentions checks or gift cards",
                     "chat": "contact through a messenger number or handle", "email": "personal email instead of a company one"},
        "footer": "👇 Tap a number to rate the job or mark it as applied.\nMore jobs: /jobs | Applications: /applied | Settings: /settings",
        "asked": "⏰ You applied for <b>{}</b>{} a week ago. Did they reply?", "at": " at {}",
        "yes": "🎉 Yes", "no": "No", "geo": "🌍 Country not accepted", "text": "✍️ Write a follow-up",
        "learn": "📚 <b>Which skill would help you most?</b> (from {} matching jobs today)", "in_jobs": "• {}: in {} jobs",
    },
}


def job_buttons(jobs: list, username: str, t: dict) -> dict:
    numbers = [{"text": str(n), "callback_data": f"open:{key_of(job)}"} for n, (job, _, _) in enumerate(jobs, 1)]
    rows = [numbers[i:i + 5] for i in range(0, len(numbers), 5)]
    if username:
        rows.append([{"text": t["share"], "url": f"https://t.me/share/url?url=https://t.me/{username}"}])
    return {"inline_keyboard": rows}


def follow_up(chat: str, item: dict, t: dict) -> dict:
    key = item["key"]
    company = t["at"].format(html.escape(item["company"])) if item.get("company") else ""
    return {"chat_id": chat, "parse_mode": "HTML", "text": t["asked"].format(html.escape(item["title"]), company),
            "reply_markup": {"inline_keyboard": [
                [{"text": t["yes"], "callback_data": f"ans:{key}:yes"}, {"text": t["no"], "callback_data": f"ans:{key}:no"}],
                [{"text": t["geo"], "callback_data": f"ans:{key}:geo"}],
                [{"text": t["text"], "callback_data": f"text:{key}"}]]}}


def digest(jobs: list, t: dict) -> str:
    marks = {"open": "🟢", "region": "🟡", "unknown": "⚪️", "relocation": "🛂"}
    lines = [t["title"].format(len(jobs)), t["marks"]]
    for n, (job, score, _) in enumerate(jobs, 1):
        title = html.escape(str(job.get("title") or "")[:120])
        company = html.escape(str(job.get("company") or "")[:60])
        salary = html.escape(str(job.get("salary") or "")[:40])
        reports = job.get("reports") or {}
        notes = [t["us"]] if job.get("us_company") else []
        notes += [t[kind].format(reports[kind]) for kind in ("scam", "closed", "replied") if reports.get(kind, 0) >= MIN_REPORTS]
        if job.get("warnings"):
            notes.append(t["warn"].format(", ".join(t["warnings"][w] for w in job["warnings"])))
        if job.get("missing_skills"):
            notes.append(t["missing"].format(html.escape(", ".join(job["missing_skills"][:3]))))
        lines.append(f'\n<b>{n}.</b> {marks.get(job.get("eligibility"), "")} <a href="{html.escape(job["url"])}">{title}</a>\n🏢 {company or "—"}'
                     f'{f" | 💰 {salary}" if salary else ""} | 📊 {score} | {html.escape(str(job.get("source") or ""))}'
                     + "".join(f"\n{note}" for note in notes))
    lines.append(f"\n{t['footer']}")
    return "\n".join(lines)


def skill_tip(qualified: list, t: dict) -> str:
    top = bot.top_missing_skills(qualified)
    return "\n".join([t["learn"].format(len(qualified)), *(t["in_jobs"].format(html.escape(s), n) for s, n in top)]) if top else ""


def collect() -> list:
    raw = []
    for fetch in (bot.fetch_weworkremotely, bot.fetch_himalayas, bot.fetch_remoteok, bot.fetch_remotive, bot.fetch_jobicy, bot.fetch_arbeitnow,
                  bot.fetch_company_boards, bot.fetch_adzuna, bot.fetch_findwork, bot.fetch_cloudflare_worker):
        raw.extend(fetch())
    return raw


def pool_jobs(raw: list) -> list:
    """آگهی‌های تازه برای جواب فوری ربات، جدیدترین اول، همراه کشورهایی که می‌تونن اقدام کنن"""
    pool = {}
    for job in sorted(raw, key=lambda j: j["posted_at"], reverse=True):
        key = key_of(job)
        if key in pool or not job["url"].startswith("https://") or job.get("relocation") or bot.is_too_old(job):
            continue
        status = {country: classify(job, country) for country in UTC_OFFSETS}
        where = {kind: [c for c, (s, _) in status.items() if s == kind] for kind in ("open", "region", "unknown")}
        if not any(where.values()):
            continue
        offsets = utc_offsets(job)
        pool[key] = {
            "key": key, "id": job["id"], "title": job["title"][:120], "company": job["company"][:60], "url": job["url"],
            "salary": str(job.get("salary") or "")[:40], "usd": yearly_usd(job.get("salary")), "source": str(job.get("source") or "")[:40],
            "open": "*" if len(where["open"]) == len(status) else where["open"], "region": where["region"], "unknown": bool(where["unknown"]),
            "us": classify(job, "IR")[1], "levels": sorted(job_levels(job["title"])), "contract": is_contract(job),
            "skills": missing_skills(job, [])[:12], "warn": warnings(job),
            "far": [c for c, mine in UTC_OFFSETS.items() if far_hours(offsets, mine)],
        }
    # اگه جا کم اومد، آگهی‌های مخصوص یک کشور حذف بشن نه جهانی‌ها
    return sorted(pool.values(), key=lambda j: 0 if j["open"] == "*" else 1 if j["region"] else 2)[:MAX_POOL]


def update_pool(pool: list) -> None:
    if pool:
        try:
            service("POST", "/pool", json=pool)
        except requests.exceptions.RequestException:
            print("job pool was not updated")


def post_to_channel(pool: list, channel: str, already: list, username: str) -> None:
    """هر روز چند آگهی جهانی از شرکت‌های مختلف در کانال عمومی"""
    seen, companies, picks = set(already), set(), []
    for job in pool:
        if job["open"] == "*" and not job["us"] and not job["warn"] and job["id"] not in seen and job["company"].lower() not in companies:
            companies.add(job["company"].lower())
            picks.append(job)
    picks = picks[:JOBS_IN_CHANNEL]
    if not picks:
        return
    lines = ["🌍 <b>آگهی‌های امروز که از همه‌جای دنیا نیرو می‌گیرن</b>"]
    lines += [f'\n🟢 <a href="{html.escape(j["url"])}">{html.escape(j["title"])}</a>\n🏢 {html.escape(j["company"] or "—")}' for j in picks]
    lines.append(f"\n🤖 آگهی مخصوص شغل خودت، هر روز و رایگان: @{username}")
    resp = telegram("sendMessage", {"chat_id": channel, "text": "\n".join(lines), "parse_mode": "HTML",
                                    "link_preview_options": {"is_disabled": True}})
    if resp.ok:
        service("POST", "/report", json={"chat": "channel", "sent": [j["id"] for j in picks]})
    else:
        bot.stop("پیام کانال ارسال نشد. ربات رو ادمین کانال کن و آدرس رو با /channel دوباره بفرست.")


def main() -> None:
    if not TOKEN or not SERVICE_URL:
        bot.stop("TELEGRAM_BOT_TOKEN یا SERVICE_URL تنظیم نشده.")

    resp = telegram("setWebhook", {"url": f"{SERVICE_URL}/telegram", "secret_token": derive("webhook"),
                                   "allowed_updates": ["message", "callback_query"]})
    if not resp.ok:
        bot.stop("تلگرام اتصال ربات رو قبول نکرد. TELEGRAM_BOT_TOKEN رو چک کن.")
    username = (telegram("getMe", {}).json() or {}).get("result", {}).get("username", "")

    groups = {}
    data = service("GET", "/subscribers").json()
    telegram("setMyCommands", {"commands": data["commands"]})
    for user in data["users"]:
        groups.setdefault(json.dumps(user["config"], sort_keys=True), []).append(user)

    logging.disable(logging.CRITICAL)
    fetcher = CachedGet()
    bot.requests.get = fetcher
    bot.time = type("NoWait", (), {"sleep": staticmethod(lambda s: None)})
    sent = quiet = gone = failed = 0
    pool = []

    def search(config: dict) -> list:
        bot.configure(merge_config(config))
        return [j for j in collect() if str(j.get("url") or "").startswith("http")]

    # شغل‌های پرطرفدار اول، تا سقف درخواست‌ها به بیشترین کاربر برسه
    for key, users in sorted(groups.items(), key=lambda g: -len(g[1])):
        try:
            raw = search(json.loads(key))
            pool.extend(raw)
        except (ConfigError, RuntimeError):
            failed += len(users)
            continue
        for user in users:
            t = TEXT.get(user.get("lang"), TEXT["fa"])
            try:
                for item in user.get("due") or []:
                    if telegram("sendMessage", follow_up(user["chat"], item, t)).ok:
                        service("POST", "/report", json={"chat": user["chat"], "followed": [item["key"]]})
                country = user["config"].get("country") or ""
                mine = [{**j, "reports": company_reports(data["companies"], j, country)} for j in raw]
                qualified = personalize(bot.select_jobs(mine, dict.fromkeys(user["sent"], True))[0], user)
                jobs = qualified[:min(JOBS_PER_USER, user.get("limit") or JOBS_PER_USER)]
                if not jobs:
                    quiet += 1
                    continue
                resp = telegram("sendMessage", {"chat_id": user["chat"], "text": digest(jobs, t), "parse_mode": "HTML",
                                                "reply_markup": job_buttons(jobs, username, t),
                                                "link_preview_options": {"is_disabled": True}})
                if resp.ok:
                    service("POST", "/report", json={"chat": user["chat"], "sent": [j["id"] or j["url"] for j, _, _ in jobs],
                                                     "items": [{"key": key_of(j), "title": str(j["title"])[:120], "company": str(j.get("company") or "")[:60],
                                                                "url": j["url"]} for j, _, _ in jobs]})
                    # جمعه‌ها
                    if datetime.now(timezone.utc).weekday() == 4 and skill_tip(qualified, t):
                        telegram("sendMessage", {"chat_id": user["chat"], "text": skill_tip(qualified, t), "parse_mode": "HTML"})
                    sent += 1
                elif resp.status_code == 403:  # کاربر ربات رو بلاک کرده
                    service("POST", "/report", json={"chat": user["chat"], "gone": True})
                    gone += 1
                else:
                    failed += 1
                time.sleep(0.05)
            except requests.exceptions.RequestException:
                failed += 1

    # جستجوی گسترده آخر از همه، تا سقف درخواست‌ها اول خرج مشترک‌ها بشه
    try:
        pool.extend(search(data["poolConfig"]))
    except (ConfigError, RuntimeError):
        print("wide search was cut short")
    pool = pool_jobs(pool)
    update_pool(pool)
    print(f"sent={sent} no_new_jobs={quiet} left={gone} failed={failed} source_requests={fetcher.count} pool={len(pool)}")
    if failed:
        bot.stop(f"ارسال برای {failed} نفر انجام نشد.")
    channel = data.get("channel") or CHANNEL_ID
    if channel:
        post_to_channel(pool, channel, data["channelSent"], username)


if __name__ == "__main__":
    main()
