/**
 * ربات عمومی: گفتگو با کاربرها و نگهداری اشتراک‌ها.
 * پیدا کردن و ارسال آگهی‌ها کار service/daily.py هست که در GitHub Actions اجرا میشه.
 */
import { DurableObject } from "cloudflare:workers";
import { configFor, handleUpdate } from "./conversation.js";

const MAX_SUBSCRIBERS = 2000;
const SENT_DAYS = 30;

export class Store extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(`CREATE TABLE IF NOT EXISTS subscribers (chat TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS sent (chat TEXT, job TEXT, at INTEGER, PRIMARY KEY (chat, job)) WITHOUT ROWID;`);
  }
  get(chat) {
    const row = this.sql.exec("SELECT data FROM subscribers WHERE chat = ?", chat).toArray()[0];
    return row ? JSON.parse(row.data) : null;
  }
  save(chat, sub) {
    if (!this.get(chat) && this.sql.exec("SELECT count(*) AS n FROM subscribers").one().n >= MAX_SUBSCRIBERS) return false;
    this.sql.exec("INSERT OR REPLACE INTO subscribers VALUES (?, ?)", chat, JSON.stringify(sub));
    return true;
  }
  remove(chat) {
    this.sql.exec("DELETE FROM subscribers WHERE chat = ?", chat);
    this.sql.exec("DELETE FROM sent WHERE chat = ?", chat);
  }
  markSent(chat, jobs) {
    if (!this.get(chat)) return;
    for (const job of jobs) this.sql.exec("INSERT OR REPLACE INTO sent VALUES (?, ?, ?)", chat, job, Date.now());
  }
  list() {
    this.sql.exec("DELETE FROM sent WHERE at < ?", Date.now() - SENT_DAYS * 86_400_000);
    const sent = {};
    for (const { chat, job } of this.sql.exec("SELECT chat, job FROM sent")) (sent[chat] ??= []).push(job);
    return this.sql.exec("SELECT chat, data FROM subscribers").toArray()
      .map(({ chat, data }) => ({ chat, sub: JSON.parse(data), sent: sent[chat] || [] }));
  }
}

/** کلیدهای داخلی از توکن ربات ساخته میشن تا تنظیم جداگانه لازم نباشه. */
async function derive(token, purpose) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(token), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(purpose));
  return [...new Uint8Array(mac)].map(b => b.toString(16).padStart(2, "0")).join("");
}

function sameSecret(given, expected) {
  const a = new TextEncoder().encode(given || ""), b = new TextEncoder().encode(expected);
  return a.byteLength === b.byteLength && crypto.subtle.timingSafeEqual(a, b);
}

async function sampleJobs(sub) {
  try {
    const url = `https://jobicy.com/api/v2/remote-jobs?count=50&tag=${encodeURIComponent(sub.titles[0].toLowerCase())}`;
    const resp = await fetch(url, { signal: AbortSignal.timeout(5000), cf: { cacheTtl: 3600, cacheEverything: true } });
    if (!resp.ok) return [];
    const words = sub.titles.map(t => new RegExp(`(?<!\\w)${t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?!\\w)`, "i"));
    return ((await resp.json()).jobs || [])
      .filter(j => /^https:\/\//.test(j.url) && words.some(w => w.test(j.jobTitle)))
      .slice(0, 5)
      .map(j => ({ id: `jobicy_${j.id}`, title: j.jobTitle, company: j.companyName, url: j.url }));
  } catch (e) {
    return [];
  }
}

export default {
  async fetch(request, env, ctx) {
    const { pathname } = new URL(request.url);
    if (!env.BOT_TOKEN) return new Response("BOT_TOKEN is not set", { status: 500 });
    const store = env.STORE.get(env.STORE.idFromName("main"));

    if (pathname === "/telegram" && request.method === "POST") {
      if (!sameSecret(request.headers.get("X-Telegram-Bot-Api-Secret-Token"), await derive(env.BOT_TOKEN, "webhook")))
        return new Response("Forbidden", { status: 403 });
      const update = await request.json();
      if (update.callback_query) {
        ctx.waitUntil(fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/answerCallbackQuery`,
          { method: "POST", body: new URLSearchParams({ callback_query_id: update.callback_query.id }) }).catch(() => {}));
      }
      const reply = await handleUpdate(update, store, sampleJobs);
      return reply ? Response.json(reply) : new Response("ok");
    }

    if (pathname === "/subscribers" || pathname === "/report") {
      if (!sameSecret(request.headers.get("Authorization"), `Bearer ${await derive(env.BOT_TOKEN, "api")}`))
        return new Response("Forbidden", { status: 403 });
      if (pathname === "/subscribers" && request.method === "GET")
        return Response.json((await store.list()).map(({ chat, sub, sent }) => ({ chat, sent, config: configFor(sub) })));
      if (pathname === "/report" && request.method === "POST") {
        const { chat, sent = [], gone = false } = await request.json();
        if (gone) await store.remove(chat);
        else await store.markSent(chat, sent);
        return new Response("ok");
      }
    }
    return new Response("Not Found", { status: 404 });
  },
};
