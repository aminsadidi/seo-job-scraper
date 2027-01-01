# 🤖 Remote Job Bot

[![Tests](https://github.com/aminsadidi/seo-job-scraper/actions/workflows/tests.yml/badge.svg)](https://github.com/aminsadidi/seo-job-scraper/actions/workflows/tests.yml) · [فارسی](README.md)

Most "remote" jobs only hire in the US. This free Telegram bot finds the ones **you can actually apply for from your country**, every day.

## 👉 [Start now: @sadidiLinkdinbot](https://t.me/sadidiLinkdinbot)

Press **Start**, tap **🌐 English**, pick your jobs. Nothing to install.

## What it does

- 🌍 Leaves out jobs that do not hire from your country, and flags US companies if yours is under sanctions
- 🔎 Searches We Work Remotely, Himalayas, Remote OK, Remotive, Jobicy and Arbeitnow, plus the careers pages of companies that hire remotely
- ⚡️ `/jobs` sends matching jobs right away; the rest arrive every morning
- 📄 Paste your resume text and the bot sets up your skills and jobs (the text is not stored)
- 🎚 42 jobs in 8 categories, or any title you type; filter by level, salary, working hours and contract type
- 👍 👎 Learns from your votes and follows up a week after you apply
- 🚨 Warns about signs of a scam, such as fees or personal email addresses

## Run your own

| | How |
|---|---|
| **A personal bot** | Fork the repository, then follow the [setup page](https://aminsadidi.github.io/seo-job-scraper/) (in Persian). It runs free on GitHub Actions. |
| **A bot for everyone** | Add a Cloudflare key as described in [service/README.md](service/README.md) (in Persian). It runs on the Cloudflare free plan. |

In short, a personal bot needs these repository secrets, and then **Actions → Job Search Bot → Run workflow**:

| Secret | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | from [@BotFather](https://t.me/BotFather) |
| `TELEGRAM_CHAT_ID` | your numeric ID from [@userinfobot](https://t.me/userinfobot) |
| `USER_COUNTRY` | two-letter country code, such as `TR` (optional) |
| `HIMALAYAS_API_KEY` | [free key](https://himalayas.app/signup/developer) for more worldwide jobs (optional) |

Add a `config.json` for jobs other than SEO; see [`examples/`](examples).

## Development

```bash
pip install -r requirements-dev.txt
```
```bash
pytest
```
```bash
cd service && npm ci && npm test
```

`python bot.py --dry-run` prints today's jobs without sending anything. Issues and pull requests are welcome, especially new sources and companies for [`job_sources.py`](job_sources.py).

[MIT License](LICENSE)
