/**
 * ربات عمومی: گفتگو با کاربرها و نگهداری اشتراک‌ها.
 * پیدا کردن و ارسال آگهی‌ها کار service/daily.py هست که در GitHub Actions اجرا میشه.
 */
import { DurableObject } from "cloudflare:workers";
import { companyReports, configFor, handleUpdate, poolConfig } from "./conversation.js";
import { pickJobs } from "./match.js";
import { STRINGS } from "./strings.js";

const COMMANDS = Object.entries(STRINGS.fa.commands).map(([command, description]) => ({ command, description }));
const MAX_SUBSCRIBERS = 2000;
const CHANNEL = "channel";
const SENT_DAYS = 30;
const KEPT_DAYS = 180; // آگهی‌هایی که کاربر براشون دکمه‌ای زده
const FOLLOW_UP_DAYS = 7;

export class Store extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(`CREATE TABLE IF NOT EXISTS subscribers (chat TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS sent (chat TEXT, job TEXT, at INTEGER, PRIMARY KEY (chat, job)) WITHOUT ROWID;
      CREATE TABLE IF NOT EXISTS items (chat TEXT, key TEXT, data TEXT NOT NULL, kept INTEGER NOT NULL DEFAULT 0, at INTEGER,
        PRIMARY KEY (chat, key)) WITHOUT ROWID;
      CREATE TABLE IF NOT EXISTS pool (data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);`);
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
    this.sql.exec("DELETE FROM items WHERE chat = ?", chat);
    this.sql.exec("DELETE FROM settings WHERE key = ?", `lang:${chat}`);
  }
  setting(key) {
    return this.sql.exec("SELECT value FROM settings WHERE key = ?", key).toArray()[0]?.value || "";
  }
  getLang(chat) { return this.setting(`lang:${chat}`); }
  setLang(chat, lang) { this.sql.exec("INSERT OR REPLACE INTO settings VALUES (?, ?)", `lang:${chat}`, lang); }
  setChannel(channel) { this.sql.exec("INSERT OR REPLACE INTO settings VALUES ('channel', ?)", channel); }
  /** آگهی فوری از مخزن؛ هر آگهی برای هر نفر فقط یک بار */
  jobsNow(chat, count) {
    const sub = this.get(chat);
    if (!sub) return [];
    const sent = new Set(this.sql.exec("SELECT job FROM sent WHERE chat = ?", chat).toArray().map(r => r.job));
    const jobs = pickJobs(this.getPool(), sub, sent, count);
    this.markSent(chat, jobs.map(j => j.id));
    this.addItems(chat, jobs.map(({ key, title, company, url }) => ({ key, title, company, url })));
    return jobs;
  }
  stats() {
    return {
      subs: this.sql.exec("SELECT data FROM subscribers").toArray().map(r => JSON.parse(r.data)),
      items: this.sql.exec("SELECT data FROM items WHERE kept = 1").toArray().map(r => JSON.parse(r.data)),
      channel: this.setting("channel"),
    };
  }
  addItems(chat, items) {
    if (!this.get(chat)) return;
    for (const { key, ...data } of items)
      this.sql.exec("INSERT OR IGNORE INTO items VALUES (?, ?, ?, 0, ?)", chat, key, JSON.stringify(data), Date.now());
  }
  getItem(chat, key) {
    const row = this.sql.exec("SELECT data FROM items WHERE chat = ? AND key = ?", chat, key).toArray()[0];
    return row ? JSON.parse(row.data) : null;
  }
  updateItem(chat, key, patch) {
    const item = this.getItem(chat, key);
    if (item) this.sql.exec("UPDATE items SET data = ?, kept = 1 WHERE chat = ? AND key = ?", JSON.stringify({ ...item, ...patch }), chat, key);
  }
  applications(chat) {
    return this.sql.exec("SELECT key, data FROM items WHERE chat = ? AND kept = 1", chat).toArray()
      .map(({ key, data }) => ({ key, ...JSON.parse(data) })).filter(i => i.appliedAt)
      .sort((a, b) => b.appliedAt - a.appliedAt);
  }
  markSent(chat, jobs) {
    if (chat !== CHANNEL && !this.get(chat)) return;
    for (const job of jobs) this.sql.exec("INSERT OR REPLACE INTO sent VALUES (?, ?, ?)", chat, job, Date.now());
  }
  setPool(jobs) {
    this.sql.exec("DELETE FROM pool");
    this.sql.exec("INSERT INTO pool VALUES (?)", JSON.stringify(jobs));
  }
  getPool() {
    const row = this.sql.exec("SELECT data FROM pool").toArray()[0];
    return row ? JSON.parse(row.data) : [];
  }
  list() {
    this.sql.exec("DELETE FROM sent WHERE at < ?", Date.now() - SENT_DAYS * 86_400_000);
    const sent = {};
    for (const { chat, job } of this.sql.exec("SELECT chat, job FROM sent")) (sent[chat] ??= []).push(job);
    this.sql.exec("DELETE FROM items WHERE at < ? AND kept = 0", Date.now() - SENT_DAYS * 86_400_000);
    this.sql.exec("DELETE FROM items WHERE at < ?", Date.now() - KEPT_DAYS * 86_400_000);
    const items = this.sql.exec("SELECT chat, key, data FROM items WHERE kept = 1").toArray()
      .map(({ chat, key, data }) => ({ chat, key, ...JSON.parse(data) }));
    const subs = this.sql.exec("SELECT chat, data FROM subscribers").toArray().map(({ chat, data }) => ({ chat, sub: JSON.parse(data) }));
    return {
      channel: this.setting("channel"),
      channelSent: sent[CHANNEL] || [],
      companies: companyReports(items, Object.fromEntries(subs.map(({ chat, sub }) => [chat, sub.country || ""]))),
      users: subs.map(({ chat, sub }) => {
        const mine = items.filter(i => i.chat === chat);
        return {
          chat, sub, lang: this.getLang(chat) || "fa", sent: sent[chat] || [],
          votes: mine.filter(i => i.vote).map(({ title, vote }) => ({ title, vote })),
          due: mine.filter(i => i.appliedAt && !i.followed && !i.outcome && i.appliedAt < Date.now() - FOLLOW_UP_DAYS * 86_400_000)
            .map(({ key, title, company }) => ({ key, title, company })),
        };
      }),
    };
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
      const reply = await handleUpdate(update, store, env.OWNER_CHAT || "");
      return reply ? Response.json(reply) : new Response("ok");
    }

    if (["/subscribers", "/report", "/pool"].includes(pathname)) {
      if (!sameSecret(request.headers.get("Authorization"), `Bearer ${await derive(env.BOT_TOKEN, "api")}`))
        return new Response("Forbidden", { status: 403 });
      if (pathname === "/subscribers" && request.method === "GET") {
        const { users, ...rest } = await store.list();
        return Response.json({ ...rest, poolConfig: poolConfig(), commands: COMMANDS, users: users.map(({ sub, ...user }) => ({ ...user, limit: sub.limit || 10, config: configFor(sub) })) });
      }
      if (pathname === "/pool" && request.method === "POST") {
        await store.setPool(await request.json());
        return new Response("ok");
      }
      if (pathname === "/report" && request.method === "POST") {
        const { chat, sent = [], items = [], followed = [], gone = false } = await request.json();
        if (gone) await store.remove(chat);
        else {
          await store.markSent(chat, sent);
          await store.addItems(chat, items);
          for (const key of followed) await store.updateItem(chat, key, { followed: true });
        }
        return new Response("ok");
      }
    }
    return new Response("Not Found", { status: 404 });
  },
};
