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
from job_config import WWR_CATEGORIES, ConfigError, merge_config
from job_location import classify

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
SERVICE_URL = os.environ.get("SERVICE_URL", "").strip().rstrip("/")
TELEGRAM_API = "https://api.telegram.org"
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()
JOBS_PER_USER = 10
JOBS_IN_CHANNEL = 5
MIN_REPORTS = 3  # کمتر از این تعداد گزارش نشون داده نمیشه
MAX_SOURCE_REQUESTS = 200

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


def personalize(jobs: list, user: dict) -> list:
    """امتیازها بر اساس 👍 و 👎های قبلی کاربر و گزارش بقیه از شرکت"""
    own = set(_WORD.findall(" ".join(user["config"].get("job_titles") or []).lower())) | _IGNORED
    taste = Counter()
    for vote in user.get("votes") or []:
        for word in set(_WORD.findall(vote["title"].lower())) - own:
            taste[word] += vote["vote"]
    result = []
    for job, score, skills in jobs:
        words = set(_WORD.findall(job["title"].lower()))
        change = sum(max(-2, min(2, taste[w])) * 5 for w in words)
        reports = job.get("reports") or {}
        if reports.get("closed", 0) >= MIN_REPORTS:
            change -= 30
        elif reports.get("replied", 0) >= MIN_REPORTS:
            change += 10
        score = min(100, score + max(-30, min(20, change)))
        if score >= bot.MIN_FIT_SCORE:
            result.append((job, score, skills))
    return sorted(result, key=lambda j: -j[1])


def job_buttons(jobs: list, username: str) -> dict:
    numbers = [{"text": str(n), "callback_data": f"open:{key_of(job)}"} for n, (job, _, _) in enumerate(jobs, 1)]
    rows = [numbers[i:i + 4] for i in range(0, len(numbers), 4)]
    if username:
        rows.append([{"text": "📤 برای دوستت بفرست", "url": f"https://t.me/share/url?url=https://t.me/{username}"}])
    return {"inline_keyboard": rows}


def follow_up(chat: str, item: dict) -> dict:
    key = item["key"]
    company = f" در {html.escape(item['company'])}" if item.get("company") else ""
    return {"chat_id": chat, "parse_mode": "HTML",
            "text": f"⏰ یک هفته پیش برای <b>{html.escape(item['title'])}</b>{company} اقدام کردی. جواب دادن؟",
            "reply_markup": {"inline_keyboard": [
                [{"text": "🎉 آره", "callback_data": f"ans:{key}:yes"}, {"text": "نه", "callback_data": f"ans:{key}:no"}],
                [{"text": "🌍 کشورم رو قبول نکردن", "callback_data": f"ans:{key}:geo"}],
                [{"text": "✍️ متن پیگیری بده", "callback_data": f"text:{key}"}]]}}


def digest(jobs: list) -> str:
    marks = {"open": "🟢", "region": "🟡", "unknown": "⚪️", "relocation": "🛂"}
    lines = [f"💼 <b>{len(jobs)} آگهی تازه برای تو</b>",
             "🟢 از کشورت میشه اقدام کرد | 🟡 منطقه‌ای، شرایط رو چک کن | ⚪️ نامشخص | 🛂 حضوری با ویزا"]
    for n, (job, score, _) in enumerate(jobs, 1):
        title = html.escape(str(job.get("title") or "")[:120])
        company = html.escape(str(job.get("company") or "")[:60])
        salary = html.escape(str(job.get("salary") or "")[:40])
        warning = " | ⚠️ شرکت آمریکایی، احتمال مشکل تحریم" if job.get("us_company") else ""
        reports = job.get("reports") or {}
        if reports.get("closed", 0) >= MIN_REPORTS:
            warning += f"\n⛔️ {reports['closed']} کاربر گفتن کشورت رو قبول نمی‌کنه"
        elif reports.get("replied", 0) >= MIN_REPORTS:
            warning += f"\n💬 {reports['replied']} کاربر از کشورت جواب گرفتن"
        if job.get("missing_skills"):
            warning += f"\n📚 توی مهارت‌هات نیست: {html.escape('، '.join(job['missing_skills'][:3]))}"
        lines.append(f'\n<b>{n}.</b> {marks.get(job.get("eligibility"), "")} <a href="{html.escape(job["url"])}">{title}</a>\n🏢 {company or "—"}'
                     f'{f" | 💰 {salary}" if salary else ""} | 📊 {score} | {html.escape(str(job.get("source") or ""))}{warning}')
    lines.append("\n👇 شماره‌ی آگهی رو بزن تا نظرت رو بگی یا «اقدام کردم» رو ثبت کنی.\nدرخواست‌هام: /applied | تنظیمات: /settings | لغو: /stop")
    return "\n".join(lines)


def collect() -> list:
    raw = []
    for fetch in (bot.fetch_weworkremotely, bot.fetch_himalayas, bot.fetch_remoteok, bot.fetch_remotive, bot.fetch_jobicy, bot.fetch_arbeitnow,
                  bot.fetch_company_boards, bot.fetch_adzuna, bot.fetch_findwork, bot.fetch_cloudflare_worker):
        raw.extend(fetch())
    return raw


def open_jobs(raw: list) -> list:
    """آگهی‌های جهانی تازه، جدیدترین اول"""
    pool = [{"id": j["id"], "title": j["title"][:120], "company": j["company"][:60], "url": j["url"]}
            for j in sorted(raw, key=lambda j: j["posted_at"], reverse=True)
            if j["url"].startswith("https://") and not j.get("relocation") and not bot.is_too_old(j) and classify(j, "IR") == ("open", False)]
    return list({j["id"]: j for j in pool}.values())


def update_pool(raw: list) -> None:
    """برای نمایش فوری به کاربر جدید"""
    unique = open_jobs(raw)
    if unique:
        try:
            service("POST", "/pool", json=unique[:500])
        except requests.exceptions.RequestException:
            print("sample pool was not updated")


def post_to_channel(raw: list, already: list, username: str) -> None:
    """هر روز چند آگهی جهانی از شرکت‌های مختلف در کانال عمومی"""
    seen, companies, picks = set(already), set(), []
    for job in open_jobs(raw):
        if job["id"] not in seen and job["company"].lower() not in companies:
            companies.add(job["company"].lower())
            picks.append(job)
    picks = picks[:JOBS_IN_CHANNEL]
    if not picks:
        return
    lines = ["🌍 <b>آگهی‌های امروز که از همه‌جای دنیا نیرو می‌گیرن</b>"]
    lines += [f'\n🟢 <a href="{html.escape(j["url"])}">{html.escape(j["title"])}</a>\n🏢 {html.escape(j["company"] or "—")}' for j in picks]
    lines.append(f"\n🤖 آگهی مخصوص شغل خودت، هر روز و رایگان: @{username}")
    resp = telegram("sendMessage", {"chat_id": CHANNEL_ID, "text": "\n".join(lines), "parse_mode": "HTML",
                                    "link_preview_options": {"is_disabled": True}})
    if resp.ok:
        service("POST", "/report", json={"chat": "channel", "sent": [j["id"] for j in picks]})
    else:
        bot.stop("پیام کانال ارسال نشد. CHANNEL_ID رو چک کن و ربات رو ادمین کانال کن.")


def main() -> None:
    if not TOKEN or not SERVICE_URL:
        bot.stop("TELEGRAM_BOT_TOKEN یا SERVICE_URL تنظیم نشده.")

    resp = telegram("setWebhook", {"url": f"{SERVICE_URL}/telegram", "secret_token": derive("webhook"),
                                   "allowed_updates": ["message", "callback_query"]})
    if not resp.ok:
        bot.stop("تلگرام اتصال ربات رو قبول نکرد. TELEGRAM_BOT_TOKEN رو چک کن.")
    telegram("setMyCommands", {"commands": [
        {"command": "start", "description": "انتخاب یا تغییر شغل"},
        {"command": "settings", "description": "تنظیمات من"},
        {"command": "skills", "description": "ثبت مهارت‌ها"},
        {"command": "applied", "description": "درخواست‌های من"},
        {"command": "stop", "description": "لغو اشتراک"},
    ]})

    username = (telegram("getMe", {}).json() or {}).get("result", {}).get("username", "")

    groups = {}
    data = service("GET", "/subscribers").json()
    for user in data["users"]:
        groups.setdefault(json.dumps(user["config"], sort_keys=True), []).append(user)

    logging.disable(logging.CRITICAL)
    fetcher = CachedGet()
    bot.requests.get = fetcher
    bot.time = type("NoWait", (), {"sleep": staticmethod(lambda s: None)})
    sent = quiet = gone = failed = 0
    bot.configure(merge_config({"wwr_categories": list(WWR_CATEGORIES)}))
    pool = bot.fetch_weworkremotely()

    # شغل‌های پرطرفدار اول، تا سقف درخواست‌ها به بیشترین کاربر برسه
    for key, users in sorted(groups.items(), key=lambda g: -len(g[1])):
        try:
            bot.configure(merge_config(json.loads(key)))
            raw = [j for j in collect() if str(j.get("url") or "").startswith("http")]
            pool.extend(raw)
        except (ConfigError, RuntimeError):
            failed += len(users)
            continue
        for user in users:
            try:
                for item in user.get("due") or []:
                    if telegram("sendMessage", follow_up(user["chat"], item)).ok:
                        service("POST", "/report", json={"chat": user["chat"], "followed": [item["key"]]})
                country = user["config"].get("country") or ""
                mine = [{**j, "reports": data["companies"].get(f"{str(j.get('company') or '').strip().lower()}|{country}")} for j in raw]
                qualified = personalize(bot.select_jobs(mine, dict.fromkeys(user["sent"], True))[0], user)
                jobs = qualified[:min(JOBS_PER_USER, user.get("limit") or JOBS_PER_USER)]
                if not jobs:
                    quiet += 1
                    continue
                resp = telegram("sendMessage", {"chat_id": user["chat"], "text": digest(jobs), "parse_mode": "HTML",
                                                "reply_markup": job_buttons(jobs, username),
                                                "link_preview_options": {"is_disabled": True}})
                if resp.ok:
                    service("POST", "/report", json={"chat": user["chat"], "sent": [j["id"] or j["url"] for j, _, _ in jobs],
                                                     "items": [{"key": key_of(j), "title": str(j["title"])[:120], "company": str(j.get("company") or "")[:60],
                                                                "url": j["url"]} for j, _, _ in jobs]})
                    # جمعه‌ها
                    if datetime.now(timezone.utc).weekday() == 4 and bot.skill_report(qualified):
                        telegram("sendMessage", {"chat_id": user["chat"], "text": bot.skill_report(qualified), "parse_mode": "HTML"})
                    sent += 1
                elif resp.status_code == 403:  # کاربر ربات رو بلاک کرده
                    service("POST", "/report", json={"chat": user["chat"], "gone": True})
                    gone += 1
                else:
                    failed += 1
                time.sleep(0.05)
            except requests.exceptions.RequestException:
                failed += 1

    update_pool(pool)
    print(f"sent={sent} no_new_jobs={quiet} left={gone} failed={failed} source_requests={fetcher.count}")
    if failed:
        bot.stop(f"ارسال برای {failed} نفر انجام نشد.")
    if CHANNEL_ID:
        post_to_channel(pool, data["channelSent"], username)


if __name__ == "__main__":
    main()
