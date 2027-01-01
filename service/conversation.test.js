import assert from "node:assert/strict";
import test from "node:test";
import builder from "../docs/config-builder.js";
import { pickJobs, readResume } from "./match.js";
import { STRINGS } from "./strings.js";
import { companyReports, configFor, handleUpdate } from "./conversation.js";

function memoryStore() {
  const subs = new Map(), items = new Map(), langs = new Map(), pool = [];
  const store = { subs, items, pool, channel: "", getLang: async c => langs.get(c), setLang: async (c, l) => { langs.set(c, l); },
           setChannel: async c => { store.channel = c; }, stats: async () => ({ subs: [...subs.values()], items: [...items.values()], channel: store.channel }),
           jobsNow: async (c, n) => pickJobs(pool, subs.get(c), new Set(), n), getItem: async (c, k) => items.get(k) ?? null,
           updateItem: async (c, k, patch) => { items.set(k, { ...items.get(k), ...patch }); },
           applications: async () => [...items.values()].filter(i => i.appliedAt), get: async c => subs.get(c) ?? null, save: async (c, s) => (subs.set(c, s), true),
           remove: async c => { subs.delete(c); } };
  return store;
}
const chat = { id: 7, type: "private" };
const say = text => ({ message: { chat, text } });
const press = data => ({ callback_query: { id: "1", data, message: { chat, message_id: 5 } } });

test("start, pick a job, done", async () => {
  const store = memoryStore();
  const menu = await handleUpdate(say("/start"), store);
  assert.equal(menu.reply_markup.inline_keyboard.flat().length, 10);
  assert.equal(store.subs.size, 0);
  assert.match((await handleUpdate(press("done::frontend"), store)).text, /کجا زندگی/);
  const done = await handleUpdate(press("in:IR"), store);
  assert.equal(done.method, "editMessageText");
  assert.match(done.text, /ایران/);
  const config = configFor(store.subs.get("7"));
  assert.equal(config.name, "Frontend");
  assert.equal(config.country, "IR");
});

test("typed job, skills, level and stop", async () => {
  const store = memoryStore();
  await handleUpdate(say("Accountant، Bookkeeper"), store);
  assert.deepEqual(store.subs.get("7").titles, ["Accountant", "Bookkeeper"]);
  await handleUpdate(say("/skills@my_bot excel, payroll"), store);
  assert.deepEqual(store.subs.get("7").skills, ["excel", "payroll"]);
  await handleUpdate(press("visa:yes"), store);
  assert.equal(configFor(store.subs.get("7")).relocation, true);
  await handleUpdate(press("level:any"), store);
  assert.deepEqual(configFor(store.subs.get("7")).title_penalties, {});
  await handleUpdate(say("/stop"), store);
  assert.equal(store.subs.size, 0);
});

test("bad input never subscribes", async () => {
  const store = memoryStore();
  for (const u of [say("حسابدار"), say("a,b,c,d"), say("x".repeat(41)), say("/skills excel"), say("/skills"),
                   press("job:custom"), press("cat:constructor:"), press("done::custom,constructor"), press("skill:0"), press("count:5"), press("job:constructor"), press("in:IR"), press("visa:yes"), press("level:any"), { message: { chat } }])
    assert.ok((await handleUpdate(u, store)).text);
  assert.equal(store.subs.size, 0);
  assert.equal(await handleUpdate({ message: { chat: { id: -1, type: "group" }, text: "SEO" } }, store), null);
});

test("vote, reason, apply and answer", async () => {
  const store = memoryStore();
  store.items.set("k1", { title: "<SEO>", company: "Acme", url: "https://e.com" });
  const card = await handleUpdate(press("open:k1"), store);
  assert.equal(card.method, "sendMessage");
  assert.equal(card.message_id, undefined);
  assert.match(card.text, /&lt;SEO&gt;/);
  await handleUpdate(press("up:k1"), store);
  assert.equal(store.items.get("k1").vote, 1);
  assert.equal((await handleUpdate(press("down:k1"), store)).reply_markup.inline_keyboard.length, 4);
  await handleUpdate(press("why:k1:geo"), store);
  assert.deepEqual([store.items.get("k1").vote, store.items.get("k1").reason], [0, "geo"]);
  await handleUpdate(press("applied:k1"), store);
  assert.match((await handleUpdate(say("/applied"), store)).text, /منتظر جواب/);
  assert.match((await handleUpdate(press("text:k1"), store)).text, /I applied for the &lt;SEO&gt; position at Acme/);
  await handleUpdate(press("ans:k1:yes"), store);
  assert.equal(store.items.get("k1").outcome, "yes");
  assert.match((await handleUpdate(press("up:gone"), store)).text, /در دسترس نیست/);
});

test("company reports count people per country", () => {
  const items = [{ chat: "1", company: "Acme", reason: "geo" }, { chat: "1", company: "acme ", reason: "geo" },
                 { chat: "2", company: "Acme", outcome: "geo" }, { chat: "3", company: "Acme", outcome: "yes" }, { chat: "4", company: "Acme", reason: "geo" }, { chat: "4", company: "Acme", reason: "scam" }];
  assert.deepEqual(companyReports(items, { 1: "IR", 2: "IR", 3: "TR", 4: "" }),
    { "acme|IR": { closed: 2 }, "acme|TR": { replied: 1 }, "acme|*": { scam: 1 } });
});

const buttons = r => r.reply_markup.inline_keyboard.flat();
const find = (r, text) => buttons(r).find(b => b.text.includes(text)).callback_data;

test("pick several jobs from different groups", async () => {
  const store = memoryStore();
  let r = await handleUpdate(say("/start"), store);
  for (const step of ["برنامه‌نویسی", "فرانت‌اند", "دسته‌ها", "محصول", "مدیر محصول", "ادامه"]) r = await handleUpdate(press(find(r, step)), store);
  assert.match(r.text, /کجا زندگی/);
  const sub = store.subs.get("7");
  assert.deepEqual(sub.jobs, ["frontend", "product"]);
  assert.deepEqual(sub.titles.slice(0, 2), ["Frontend", "Product manager"]);
  r = await handleUpdate(press(find(r, "بیشتر")), store);
  await handleUpdate(press(find(r, "مالزی")), store);
  assert.equal(store.subs.get("7").country, "MY");
});

test("settings survive a job change", async () => {
  const store = memoryStore();
  await handleUpdate(press("done::seo"), store);
  await handleUpdate(press("in:IR"), store);
  await handleUpdate(press("count:5"), store);
  await handleUpdate(press("level:junior"), store);
  await handleUpdate(press("level:mid"), store);
  await handleUpdate(press("level:senior"), store);
  await handleUpdate(press("level:junior"), store);
  assert.deepEqual(configFor(store.subs.get("7")).levels, ["mid", "senior"]);
  const r = await handleUpdate(press("skill:0"), store);
  assert.match(buttons(r)[0].text, /▫️ technical seo/);
  await handleUpdate(press("done::qa"), store);
  const sub = store.subs.get("7");
  assert.deepEqual([sub.limit, sub.levels.length, sub.country, sub.skills[0]], [5, 2, "IR", "selenium"]);
  await handleUpdate(say("Nurse"), store);
  assert.deepEqual([store.subs.get("7").jobs, store.subs.get("7").wwr, store.subs.get("7").limit], [[], undefined, 5]);
});

test("country can be skipped", async () => {
  const store = memoryStore();
  const r = await handleUpdate(press("done::seo"), store);
  assert.equal(configFor(store.subs.get("7")).country, "");
  assert.match((await handleUpdate(press(find(r, "نمی‌گم")), store)).text, /ثبت شد/);
});

test("subscribers from the first version still work", async () => {
  const store = memoryStore();
  store.subs.set("7", { name: "Frontend", titles: ["Frontend"], skills: ["react"], wwr: ["programming"], junior: false, country: "IR" });
  assert.match((await handleUpdate(say("/settings"), store)).text, /سطح: همه/);
  assert.deepEqual(configFor(store.subs.get("7")).title_penalties, {});
  assert.equal(buttons(await handleUpdate(press("skills"), store))[0].text, "✅ react");
});

test("buttons of the first menu still work", async () => {
  const store = memoryStore();
  await handleUpdate(press("job:frontend"), store);
  assert.deepEqual(store.subs.get("7").jobs, ["frontend"]);
});

test("every button fits Telegram's 64-byte limit", async () => {
  const keys = Object.keys(builder.PRESETS).filter(k => k !== "custom").sort((a, b) => b.length - a.length).slice(0, 3);
  for (const group of ["", ...Object.keys(builder.GROUPS)])
    for (const b of buttons(await handleUpdate(press(`cat:${group}:${keys}`), memoryStore())))
      assert.ok(Buffer.byteLength(b.callback_data) <= 64, b.callback_data);
});

const poolJob = extra => ({ key: "k", id: "i", title: "Frontend Engineer", company: "A", url: "https://e.com", salary: "", usd: 0, source: "S",
  open: "*", region: [], unknown: false, us: false, levels: [], contract: false, skills: [], warn: [], far: [], ...extra });

test("instant jobs respect the settings", () => {
  const sub = { titles: ["Frontend"], skills: ["react"], country: "IR", levels: ["junior"], minSalary: 1000, near: true };
  const pool = [poolJob({ id: "plain" }), poolJob({ id: "best", company: "B", skills: ["react"] }), poolJob({ id: "senior", levels: ["senior"] }),
    poolJob({ id: "closed", open: ["TR"] }), poolJob({ id: "poor", usd: 5000 }), poolJob({ id: "far", far: ["IR"] }), poolJob({ id: "other", title: "Chef" }),
    poolJob({ id: "sent", company: "C" }), poolJob({ id: "region", company: "D", open: [], region: ["IR"] })];
  const picked = pickJobs(pool, sub, new Set(["sent"]), 5);
  assert.deepEqual(picked.map(j => [j.id, j.mark]), [["best", "🟢"], ["plain", "🟢"], ["region", "🟡"]]);
  assert.deepEqual(pickJobs([poolJob({ open: ["TR"] }), poolJob({ id: "r", open: [], region: ["TR"] })], { titles: ["Frontend"], skills: [] }, new Set(), 5).map(j => j.id), ["r"]);
});

test("/jobs shows jobs with numbers", async () => {
  const store = memoryStore();
  assert.match((await handleUpdate(say("/jobs"), store)).text, /سلام/);
  await handleUpdate(press("done::frontend"), store);
  assert.match((await handleUpdate(say("/jobs"), store)).text, /ندارم/);
  store.pool.push(poolJob({ title: "<b>Frontend", warn: ["fee"], us: true }));
  const r = await handleUpdate(press("now"), store);
  assert.equal(r.method, "sendMessage");
  assert.match(r.text, /&lt;b&gt;Frontend[^]*تحریم[^]*احتیاط/);
  assert.equal(buttons(r)[0].callback_data, "open:k");
});

const RESUME = "Accountant for six years at a trading company. Tools: QuickBooks, Xero and Excel. Payroll, reconciliation and IFRS reporting for 40 people. ".repeat(2);

test("a resume sets everything up and is not stored", async () => {
  const store = memoryStore();
  assert.match((await handleUpdate(say(RESUME), store)).text, /مهارت توی رزومه[^]*کجا زندگی/);
  assert.deepEqual(store.subs.get("7").jobs, ["accounting"]);
  assert.ok(!JSON.stringify(store.subs.get("7")).includes("trading"));
  await handleUpdate(press("done::frontend"), store);
  const r = await handleUpdate(say(RESUME), store);
  assert.ok(store.subs.get("7").skills.includes("xero") && store.subs.get("7").skills.includes("react"));
  assert.equal(find(r, "همین شغل"), "done::accounting");
  assert.match((await handleUpdate(say("word ".repeat(60)), store)).text, /پیدا نکردم/);
  assert.deepEqual(readResume("nothing here").jobs, []);
});

test("English for others, Persian by default, switchable", async () => {
  const from = code => ({ message: { chat, from: { language_code: code }, text: "/start" } });
  assert.match((await handleUpdate(from("en"), memoryStore())).text, /سلام/);
  assert.match((await handleUpdate(from("de"), memoryStore())).text, /^Hi!/);
  const store = memoryStore();
  await handleUpdate(press("lang:en"), store);
  for (const step of ["cat:dev:", "done::frontend", "in:DE", "level", "salary", "count", "skills", "level:mid", "salary:1000", "near:yes", "settings"]) {
    const r = await handleUpdate(press(step), store);
    assert.doesNotMatch(r.text + buttons(r).map(b => b.text).filter(t => !t.includes("🌐")).join(), /[\u0600-\u06ff]|undefined/, step);
  }
  const config = configFor(store.subs.get("7"));
  assert.deepEqual([config.min_salary, config.near_hours, config.country], [12000, true, "DE"]);
  assert.match((await handleUpdate(say("/pay"), store)).text, /Wise/);
});

test("both languages have the same texts", () => {
  const shape = o => Object.entries(o).map(([k, v]) => (v && typeof v === "object" ? `${k}{${shape(v)}}` : `${k}:${typeof v}`)).sort().join();
  assert.equal(shape(STRINGS.fa), shape(STRINGS.en));
});

test("only the owner sees stats and links the channel", async () => {
  const store = memoryStore();
  await handleUpdate(press("done::seo"), store);
  assert.match((await handleUpdate(say("/stats"), store, "7")).text, /مشترک‌ها: 1/);
  assert.match((await handleUpdate(say("/channel https://t.me/my_jobs"), store, "7")).text, /@my_jobs/);
  assert.equal(store.channel, "@my_jobs");
  await handleUpdate({ message: { chat, text: "x", forward_origin: { type: "channel", chat: { id: -1001234 } } } }, store, "7");
  assert.equal(store.channel, "-1001234");
  for (const owner of ["8", ""]) {
    assert.doesNotMatch((await handleUpdate(say("/stats"), store, owner)).text, /مشترک‌ها/);
    await handleUpdate(say("/channel @evil_channel"), store, owner);
    assert.equal(store.channel, "-1001234");
  }
});
