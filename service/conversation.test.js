import assert from "node:assert/strict";
import test from "node:test";
import { companyReports, configFor, handleUpdate } from "./conversation.js";

function memoryStore() {
  const subs = new Map(), sent = [], items = new Map();
  return { subs, sent, items, getItem: async (c, k) => items.get(k) ?? null,
           updateItem: async (c, k, patch) => { items.set(k, { ...items.get(k), ...patch }); },
           applications: async () => [...items.values()].filter(i => i.appliedAt), get: async c => subs.get(c) ?? null, save: async (c, s) => (subs.set(c, s), true),
           remove: async c => { subs.delete(c); }, markSent: async (c, ids) => { sent.push(...ids); } };
}
const chat = { id: 7, type: "private" };
const say = text => ({ message: { chat, text } });
const press = data => ({ callback_query: { id: "1", data, message: { chat, message_id: 5 } } });

test("start, pick a job, done", async () => {
  const store = memoryStore();
  const menu = await handleUpdate(say("/start"), store);
  assert.equal(menu.reply_markup.inline_keyboard.flat().length, 6);
  assert.equal(store.subs.size, 0);
  assert.match((await handleUpdate(press("job:frontend"), store)).text, /کجا زندگی/);
  const done = await handleUpdate(press("in:IR"), store, async () => [{ id: "a1", title: "<React>", company: "X&Y", url: "https://e.com" }]);
  assert.equal(done.method, "editMessageText");
  assert.match(done.text, /&lt;React&gt;.*X&amp;Y/);
  assert.deepEqual(store.sent, ["a1"]);
  assert.match((await handleUpdate(press("job:seo"), store)).text, /ایران/);
  await handleUpdate(press("job:frontend"), store);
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
                   press("job:custom"), press("job:constructor"), press("in:IR"), press("visa:yes"), press("level:any"), { message: { chat } }])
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
  assert.equal((await handleUpdate(press("down:k1"), store)).reply_markup.inline_keyboard.length, 3);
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
                 { chat: "2", company: "Acme", outcome: "geo" }, { chat: "3", company: "Acme", outcome: "yes" }, { chat: "4", company: "Acme", reason: "geo" }];
  assert.deepEqual(companyReports(items, { 1: "IR", 2: "IR", 3: "TR", 4: "" }),
    { "acme|IR": { closed: 2, replied: 0 }, "acme|TR": { closed: 0, replied: 1 } });
});
