"use strict";
const { LEVELS, GROUPS, PRESETS, COUNTRIES, splitList, buildConfig } = ConfigBuilder;
const REPO = "seo-job-scraper";
const $ = id => document.getElementById(id);
const say = (id, text, kind = "") => { $(id).textContent = text; $(id).className = `msg ${kind}`; };
let preset = "seo", checkedToken = "", chat = "";

async function telegram(method, params = {}) {
  let data;
  try {
    // A form body needs no CORS preflight.
    const resp = await fetch(`https://api.telegram.org/bot${$("token").value.trim()}/${method}`,
      { method: "POST", body: new URLSearchParams(params) });
    data = await resp.json();
  } catch (e) {
    throw new Error("به تلگرام وصل نشد. VPN رو روشن کن و دوباره امتحان کن.");
  }
  if (data.ok) return data.result;
  if (data.error_code === 401 || data.error_code === 404) throw new Error("تلگرام این توکن رو قبول نکرد. دوباره از BotFather کپیش کن.");
  if (data.error_code === 409) throw new Error("این ربات جای دیگه‌ای هم استفاده میشه. با BotFather یک ربات جدید بساز.");
  throw new Error(`خطای تلگرام: ${data.description}`);
}

async function busy(button, msg, work) {
  button.disabled = true;
  say(msg, "صبر کن...");
  try { await work(); } catch (e) { say(msg, e.message, "bad"); }
  button.disabled = false;
}

function resetChat() {
  chat = "";
  $("chats").replaceChildren();
  $("test").hidden = true;
  say("chat-msg", "");
}

$("token").addEventListener("input", () => {
  if ($("token").value.trim() === checkedToken) return;
  checkedToken = "";
  $("chat-box").hidden = true;
  say("token-msg", "");
  resetChat();
  update();
});

$("check").addEventListener("click", () => busy($("check"), "token-msg", async () => {
  const token = $("token").value.trim();
  if (!/^\d+:[\w-]{20,}$/.test(token)) throw new Error("توکن کامل نیست. باید شبیه 123456789:AA... باشه.");
  const me = await telegram("getMe");
  if ($("token").value.trim() !== token) return;
  checkedToken = token;
  $("bot-link").href = `https://t.me/${me.username}`;
  $("chat-box").hidden = false;
  say("token-msg", `توکن درسته: @${me.username}`, "ok");
  update();
}));

$("find").addEventListener("click", () => busy($("find"), "chat-msg", async () => {
  const token = checkedToken;
  const updates = await telegram("getUpdates");
  if (checkedToken !== token) return;
  const found = new Map();
  for (const u of updates) {
    const c = (u.message || u.channel_post || u.my_chat_member || {}).chat;
    if (c) found.set(String(c.id), c.title || [c.first_name, c.last_name].filter(Boolean).join(" ") || c.username || String(c.id));
  }
  resetChat();
  if (!found.size) throw new Error("هنوز پیامی نرسیده. به رباتت یک «سلام» بفرست و دوباره بزن.");
  for (const [id, name] of found) {
    const label = document.createElement("label"), input = document.createElement("input");
    label.className = "pick";
    Object.assign(input, { type: "radio", name: "chat", value: id, checked: found.size === 1 });
    input.addEventListener("change", () => pickChat(id));
    label.append(input, name);
    $("chats").append(label);
  }
  if (found.size === 1) pickChat([...found.keys()][0]);
  say("chat-msg", found.size === 1 ? "چتت پیدا شد." : "چتی که آگهی‌ها باید بهش برسن رو انتخاب کن.", "ok");
}));

function pickChat(id) {
  chat = id;
  $("test").hidden = false;
  update();
}

$("test").addEventListener("click", () => busy($("test"), "chat-msg", async () => {
  await telegram("sendMessage", { chat_id: chat, text: "✅ ربات شغل ریموت به این چت وصله." });
  say("chat-msg", "پیام فرستاده شد؛ تلگرامت رو ببین.", "ok");
}));

for (const { label, jobs } of Object.values(GROUPS)) {
  const group = document.createElement("optgroup");
  group.label = label;
  for (const key of Object.keys(jobs)) group.append(new Option(PRESETS[key].label, key));
  $("preset").append(group);
}
for (const [value, text] of Object.entries(LEVELS)) {
  const label = document.createElement("label"), input = document.createElement("input");
  label.className = "pick";
  Object.assign(input, { type: "checkbox", value });
  label.append(input, text);
  $("levels").append(label);
}
$("preset").add(new Option(PRESETS.custom.label, "custom"));
$("preset").value = preset;
$("preset").addEventListener("change", () => choose($("preset").value));

for (const [code, name] of [["", "نمی‌گم / کشور دیگه"], ...Object.entries(COUNTRIES)]) $("country").add(new Option(name, code));

function choose(key) {
  preset = key;
  $("titles").value = PRESETS[key].titles.join(", ");
  $("skills").value = PRESETS[key].skills.join(", ");
  update();
}

function configText() {
  return JSON.stringify(buildConfig({
    name: PRESETS[preset].name, wwr: PRESETS[preset].wwr, titles: splitList($("titles").value),
    skills: splitList($("skills").value), levels: [...document.querySelectorAll("#levels input:checked")].map(i => i.value),
    country: $("country").value, relocation: $("relocation").checked, contractOnly: $("contract").checked,
  }), null, 2) + "\n";
}

function update() {
  const user = $("user").value.trim().replace(/^(https?:\/\/)?(www\.)?github\.com\//i, "").replace(/^@/, "").split("/")[0];
  const userOk = /^[a-z\d](?:[a-z\d-]{0,38})$/i.test(user);
  $("user-msg").textContent = user && !userOk ? "این نام کاربری گیت‌هاب درست نیست." : "";
  const missing = [];
  if (!userOk) missing.push("نام کاربری گیت‌هاب");
  if (!checkedToken) missing.push("توکن بررسی‌شده");
  if (!chat) missing.push("چت تلگرام");
  if (!splitList($("titles").value).length) missing.push("عنوان شغلی");
  $("steps").hidden = missing.length > 0;
  $("missing").textContent = missing.length ? `برای ادامه لازمه: ${missing.join("، ")}` : "";
  if (missing.length) return;
  const repo = `https://github.com/${user}/${REPO}`;
  $("go-config").href = `${repo}/new/main?filename=config.json&value=${encodeURIComponent(configText())}`;
  $("edit-config").href = `${repo}/edit/main/config.json`;
  document.querySelectorAll(".secret").forEach(a => { a.href = `${repo}/settings/secrets/actions/new`; });
  $("go-actions").href = `${repo}/actions/workflows/run.yml`;
  $("chat-value").textContent = chat;
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    say("copy-msg", "کپی شد.", "ok");
  } catch (e) {
    say("copy-msg", "مرورگر اجازه‌ی کپی نداد؛ دستی کپی کن.", "bad");
  }
}
$("copy-config").addEventListener("click", () => copy(configText()));
$("copy-token").addEventListener("click", () => copy(checkedToken));
$("copy-chat").addEventListener("click", () => copy(chat));
document.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", () => copy(b.dataset.copy)));
["user", "titles", "skills", "levels", "country", "relocation", "contract"].forEach(id => $(id).addEventListener("input", update));
choose(preset);
