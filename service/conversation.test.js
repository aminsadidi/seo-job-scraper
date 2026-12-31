import assert from "node:assert/strict";
import test from "node:test";
import { configFor, handleUpdate } from "./conversation.js";

function memoryStore() {
  const subs = new Map(), sent = [];
  return { subs, sent, get: async c => subs.get(c) ?? null, save: async (c, s) => (subs.set(c, s), true),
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
