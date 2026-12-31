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
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))

import bot
from job_config import WWR_CATEGORIES, ConfigError, merge_config
from job_location import classify

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
SERVICE_URL = os.environ.get("SERVICE_URL", "").strip().rstrip("/")
TELEGRAM_API = "https://api.telegram.org"
JOBS_PER_USER = 10
MAX_SOURCE_REQUESTS = 200

real_get = requests.get


def derive(purpose: str) -> str:
    return hmac.new(TOKEN.encode(), purpose.encode(), hashlib.sha256).hexdigest()


def service(method: str, path: str, **kwargs):
    resp = requests.request(method, SERVICE_URL + path, timeout=30,
                            headers={"Authorization": f"Bearer {derive('api')}"}, **kwargs)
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


def digest(jobs: list) -> str:
    marks = {"open": "🟢", "region": "🟡", "unknown": "⚪️", "relocation": "🛂"}
    lines = [f"💼 <b>{len(jobs)} آگهی تازه برای تو</b>",
             "🟢 از کشورت میشه اقدام کرد | 🟡 منطقه‌ای، شرایط رو چک کن | ⚪️ نامشخص | 🛂 حضوری با ویزا"]
    for job, score, _ in jobs:
        title = html.escape(str(job.get("title") or "")[:120])
        company = html.escape(str(job.get("company") or "")[:60])
        salary = html.escape(str(job.get("salary") or "")[:40])
        warning = " | ⚠️ شرکت آمریکایی، احتمال مشکل تحریم" if job.get("us_company") else ""
        lines.append(f'\n{marks.get(job.get("eligibility"), "")} <a href="{html.escape(job["url"])}">{title}</a>\n🏢 {company or "—"}'
                     f'{f" | 💰 {salary}" if salary else ""} | 📊 {score} | {html.escape(str(job.get("source") or ""))}{warning}')
    lines.append("\nتغییر شغل: /start | لغو: /stop")
    return "\n".join(lines)


def collect() -> list:
    raw = []
    for fetch in (bot.fetch_weworkremotely, bot.fetch_himalayas, bot.fetch_remoteok, bot.fetch_remotive, bot.fetch_jobicy, bot.fetch_arbeitnow,
                  bot.fetch_adzuna, bot.fetch_findwork, bot.fetch_cloudflare_worker):
        raw.extend(fetch())
    return raw


def update_pool(raw: list) -> None:
    """آگهی‌های جهانی تازه برای نمایش فوری به کاربر جدید"""
    pool = [{"id": j["id"], "title": j["title"][:120], "company": j["company"][:60], "url": j["url"]}
            for j in sorted(raw, key=lambda j: j["posted_at"], reverse=True)
            if j["url"].startswith("https://") and not j.get("relocation") and not bot.is_too_old(j) and classify(j, "IR") == ("open", False)]
    unique = list({j["id"]: j for j in pool}.values())
    if unique:
        try:
            service("POST", "/pool", json=unique[:500])
        except requests.exceptions.RequestException:
            print("sample pool was not updated")


def main() -> None:
    if not TOKEN or not SERVICE_URL:
        bot.stop("TELEGRAM_BOT_TOKEN یا SERVICE_URL تنظیم نشده.")

    resp = telegram("setWebhook", {"url": f"{SERVICE_URL}/telegram", "secret_token": derive("webhook"),
                                   "allowed_updates": ["message", "callback_query"]})
    if not resp.ok:
        bot.stop("تلگرام اتصال ربات رو قبول نکرد. TELEGRAM_BOT_TOKEN رو چک کن.")
    telegram("setMyCommands", {"commands": [
        {"command": "start", "description": "انتخاب یا تغییر شغل"},
        {"command": "skills", "description": "ثبت مهارت‌ها"},
        {"command": "stop", "description": "لغو اشتراک"},
    ]})

    groups = {}
    for user in service("GET", "/subscribers").json():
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
                jobs = bot.select_jobs(raw, dict.fromkeys(user["sent"], True))[0][:JOBS_PER_USER]
                if not jobs:
                    quiet += 1
                    continue
                resp = telegram("sendMessage", {"chat_id": user["chat"], "text": digest(jobs), "parse_mode": "HTML",
                                                "link_preview_options": {"is_disabled": True}})
                if resp.ok:
                    service("POST", "/report", json={"chat": user["chat"], "sent": [j["id"] or j["url"] for j, _, _ in jobs]})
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


if __name__ == "__main__":
    main()
