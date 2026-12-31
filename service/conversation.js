/** گفتگوی ربات: هر آپدیت تلگرام رو به یک جواب تبدیل می‌کنه. */
import builder from "../docs/config-builder.js";

const { LEVELS, GROUPS, PRESETS, COUNTRIES, combine, splitList, buildConfig } = builder;
const MAX_JOBS = 3;
const LIMITS = { titles: 3, skills: 20, length: 40 };

export const escapeHtml = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

export function configFor(sub) {
  return buildConfig({ name: sub.name, titles: sub.titles, skills: sub.skills, levels: levelsOf(sub), wwr: sub.wwr,
    country: sub.country || "", relocation: Boolean(sub.relocation), contractOnly: Boolean(sub.contract) });
}

/** تجربه‌ی کاربرها از هر شرکت: {"شرکت|کشور": {closed: چند نفر, replied: چند نفر}} */
export function companyReports(items, countries) {
  const people = {};
  for (const { chat, company, reason, outcome } of items) {
    const kind = reason === "geo" || outcome === "geo" ? "closed" : outcome === "yes" ? "replied" : null;
    if (!kind || !company || !countries[chat]) continue;
    const entry = people[`${company.trim().toLowerCase()}|${countries[chat]}`] ??= { closed: new Set(), replied: new Set() };
    entry[kind].add(chat);
  }
  return Object.fromEntries(Object.entries(people).map(([k, v]) => [k, { closed: v.closed.size, replied: v.replied.size }]));
}

function jobCard(key, item, note = "") {
  const button = (text, action) => ({ text, callback_data: `${action}:${key}` });
  return {
    text: `💼 <a href="${escapeHtml(item.url)}">${escapeHtml(item.title)}</a>${item.company ? `\n🏢 ${escapeHtml(item.company)}` : ""}${note ? `\n\n${note}` : ""}`,
    reply_markup: { inline_keyboard: [
      [button(item.vote > 0 ? "👍 ثبت شد" : "👍 از این‌ها بیشتر", "up"), button(item.vote < 0 ? "👎 ثبت شد" : "👎 نه", "down")],
      [item.appliedAt ? button("✅ اقدام کرده‌ای", "job1") : button("✅ اقدام کردم", "applied")],
    ] },
  };
}

function followUpText(item) {
  return `Hi,\n\nI applied for the ${item.title} position${item.company ? ` at ${item.company}` : ""} recently and wanted to check whether there is any update. ` +
    "I am still very interested and happy to share anything else you need.\n\nThank you,";
}

const REASONS = { level: "سطحش بالاست", off: "به کارم ربط نداره", geo: "از کشورم قبول نمی‌کنه" };

/** دکمه‌های مربوط به یک آگهی؛ اگه دکمه از این گروه نباشه null */
async function jobAction(action, key, extra, id, store) {
  if (!["job1", "up", "down", "why", "applied", "ans", "text"].includes(action)) return null;
  const item = await store.getItem(id, key);
  if (!item) return { text: "این آگهی دیگه در دسترس نیست." };
  const update = async (patch, note) => {
    await store.updateItem(id, key, patch);
    return jobCard(key, { ...item, ...patch }, note);
  };
  if (action === "up") return update({ vote: 1, reason: null }, "👍 از فردا آگهی‌های شبیه این بالاتر میان.");
  if (action === "down") return { ...jobCard(key, item, "چرا مناسب نبود؟"),
    reply_markup: { inline_keyboard: Object.entries(REASONS).map(([r, text]) => [{ text, callback_data: `why:${key}:${r}` }]) } };
  if (action === "why" && Object.hasOwn(REASONS, extra))
    // مشکل کشور ربطی به سلیقه نداره
    return update({ vote: extra === "geo" ? 0 : -1, reason: extra },
      extra === "geo" ? "ممنون! اگه چند نفر دیگه هم گزارش بدن، به بقیه هشدار میدم." : "👌 از فردا آگهی‌های شبیه این پایین‌تر میان.");
  if (action === "applied") return update({ appliedAt: item.appliedAt || Date.now() }, "✅ موفق باشی! یک هفته دیگه ازت می‌پرسم جواب دادن یا نه.\nهمه‌ی درخواست‌هات: /applied");
  if (action === "ans" && ["yes", "no", "geo"].includes(extra))
    return update({ outcome: extra }, { yes: "🎉 عالیه! این به بقیه هم کمک می‌کنه.", no: "اشکالی نداره، فردا آگهی‌های تازه میاد.", geo: "ممنون که گفتی؛ به بقیه کمک می‌کنه." }[extra]);
  if (action === "text") return jobCard(key, item, `این متن رو براشون بفرست:\n<pre>${escapeHtml(followUpText(item))}</pre>`);
  return jobCard(key, item);
}

const chunk = (items, size) => Array.from({ length: Math.ceil(items.length / size) }, (_, i) => items.slice(i * size, (i + 1) * size));
const isJob = key => Object.hasOwn(PRESETS, key) && key !== "custom";

/** شغل‌های انتخاب‌شده داخل خود دکمه‌ها می‌مونن: "کار:دسته:شغل,شغل" (حداکثر ۶۴ بایت) */
function menu(picked = []) {
  const buttons = Object.entries(GROUPS).map(([key, g]) => ({ text: g.label, callback_data: `cat:${key}:${picked}` }));
  const rows = chunk(buttons, 2);
  if (picked.length) rows.push([{ text: "✅ ادامه", callback_data: `done::${picked}` }]);
  return {
    text: `${picked.length ? `انتخاب‌هات: <b>${picked.map(k => PRESETS[k].label).join("، ")}</b>\n\nدسته‌ی دیگه‌ای هم می‌خوای؟ یا «ادامه» رو بزن.`
      : "سلام! دنبال چه شغل ریموتی هستی؟\n\nیک دسته رو انتخاب کن (تا ۳ شغل با هم)."}\n\nشغلت نیست؟ عنوانش رو به انگلیسی بفرست؛ مثلاً <code>Nurse, Pharmacist</code>`,
    reply_markup: { inline_keyboard: rows },
  };
}

function category(group, picked) {
  const buttons = Object.keys(GROUPS[group].jobs).map(key => {
    const on = picked.includes(key);
    const next = on ? picked.filter(k => k !== key) : [...picked, key].slice(-MAX_JOBS);
    return { text: `${on ? "✅ " : ""}${PRESETS[key].label}`, callback_data: `cat:${group}:${next}` };
  });
  return {
    text: `${GROUPS[group].label}\n\nتا ${MAX_JOBS} شغل رو می‌تونی با هم انتخاب کنی.${picked.length ? `\n\nانتخاب‌هات: <b>${picked.map(k => PRESETS[k].label).join("، ")}</b>` : ""}`,
    reply_markup: { inline_keyboard: [...chunk(buttons, 2),
      [{ text: "🔙 دسته‌ها", callback_data: `cat::${picked}` }, ...(picked.length ? [{ text: "✅ ادامه", callback_data: `done::${picked}` }] : [])]] },
  };
}

const FIRST_COUNTRIES = 11;

function askCountry(all = false) {
  const buttons = Object.entries(COUNTRIES).slice(0, all ? undefined : FIRST_COUNTRIES).map(([code, text]) => ({ text, callback_data: `in:${code}` }));
  if (!all) buttons.push({ text: "🌐 بیشتر", callback_data: "country:all" });
  return {
    text: "کجا زندگی می‌کنی؟ (اختیاری)\n\nاگه بگی، آگهی‌هایی که از کشورت نیرو نمی‌گیرن رو حذف می‌کنم. اگه نه، آگهی‌های جهانی و منطقه‌ای رو می‌فرستم.",
    reply_markup: { inline_keyboard: [...chunk(buttons, 3), [{ text: all ? "🤐 نمی‌گم / کشورم اینجا نیست" : "🤐 نمی‌گم", callback_data: "in:" }]] },
  };
}

/** مهارت‌های پیشنهادی شغل + هر چی خود کاربر نوشته */
function skillChoices(sub) {
  const suggested = (sub.jobs || []).filter(isJob);
  return [...new Set([...(suggested.length ? combine(suggested).skills : []), ...sub.skills])].slice(0, 30);
}

function skillsMenu(sub) {
  const buttons = skillChoices(sub).map((skill, i) => ({ text: `${sub.skills.includes(skill) ? "✅ " : "▫️ "}${skill}`, callback_data: `skill:${i}` }));
  return {
    text: "🧩 مهارت‌هایی که داری رو تیک بزن؛ آگهی‌ها بر همین اساس امتیاز می‌گیرن.\n\nبرای مهارت‌های دیگه، همه رو یک‌جا بفرست:\n<code>/skills excel, payroll</code>",
    reply_markup: { inline_keyboard: [...chunk(buttons, 2), [{ text: "🔙 تنظیمات", callback_data: "settings" }]] },
  };
}

const COUNTS = ["3", "5", "10"];
const levelsOf = sub => (sub.levels || []).filter(l => Object.hasOwn(LEVELS, l));

function levelMenu(sub) {
  const mine = levelsOf(sub);
  const buttons = Object.entries(LEVELS).map(([key, label]) => ({ text: `${mine.includes(key) ? "✅ " : "▫️ "}${label}`, callback_data: `level:${key}` }));
  return {
    text: "🎚 هر چند سطحی که می‌خوای رو تیک بزن.\n\nآگهی‌هایی که سطحشون رو ننوشتن همیشه میان.",
    reply_markup: { inline_keyboard: [...chunk(buttons, 2), [{ text: `${mine.length ? "▫️" : "✅"} همه‌ی سطح‌ها`, callback_data: "level:any" }],
      [{ text: "🔙 تنظیمات", callback_data: "settings" }]] },
  };
}

function options(text, action, current, entries) {
  return { text, reply_markup: { inline_keyboard: [
    ...entries.map(([value, label]) => [{ text: `${value === current ? "✅ " : ""}${label}`, callback_data: `${action}:${value}` }]),
    [{ text: "🔙 تنظیمات", callback_data: "settings" }]] } };
}

function parseTerms(text, max) {
  const items = splitList(text);
  const ok = items.length > 0 && items.length <= max &&
    items.every(t => t.length <= LIMITS.length && /[a-z]/i.test(t) && /^[\x20-\x7e]+$/.test(t));
  return ok ? items : null;
}

function summary(sub, jobs = [], username = "") {
  const lines = [
    "✅ ثبت شد. هر روز صبح آگهی‌های تازه رو همین‌جا می‌فرستم.",
    "",
    `💼 شغل: <b>${escapeHtml((sub.jobs?.length ? sub.jobs.filter(isJob).map(k => PRESETS[k].label) : sub.titles.slice(0, LIMITS.titles)).join("، "))}</b>`,
  ];
  if (sub.skills.length) lines.push(`🧩 مهارت‌ها: ${escapeHtml(sub.skills.join(", "))}`);
  lines.push(`🌍 کشور: ${COUNTRIES[sub.country] || "نگفتی؛ آگهی‌های جهانی و منطقه‌ای میان"}`);
  if (sub.contract) lines.push("🤝 فقط پروژه‌ای، پاره‌وقت و کارآموزی");
  if (sub.relocation) lines.push("🛂 شغل‌های حضوری با ویزا هم میان");
  lines.push(`🎚 سطح: ${levelsOf(sub).map(l => LEVELS[l]).join("، ") || "همه"} | 🔢 تا ${sub.limit || 10} آگهی در روز`);
  if (jobs.length) {
    lines.push("", "<b>چند آگهی که از همه‌جای دنیا نیرو می‌گیرن:</b>");
    for (const j of jobs) lines.push(`• <a href="${escapeHtml(j.url)}">${escapeHtml(j.title)}</a>${j.company ? ` — ${escapeHtml(j.company)}` : ""}`);
  }
  lines.push("", "👇 برای نتیجه‌ی دقیق‌تر، مهارت‌ها و بقیه‌ی گزینه‌ها رو تنظیم کن.");
  return {
    text: lines.join("\n"),
    reply_markup: { inline_keyboard: [
      [{ text: "💼 شغل‌ها", callback_data: `cat::${(sub.jobs || []).filter(isJob)}` }, { text: "🧩 مهارت‌ها", callback_data: "skills" }],
      [{ text: "🌍 کشور", callback_data: "country" }, { text: "🎚 سطح", callback_data: "level" }, { text: "🔢 تعداد", callback_data: "count" }],
      [{ text: `${sub.contract ? "✅" : "▫️"} فقط پروژه‌ای و پاره‌وقت`, callback_data: sub.contract ? "contract:no" : "contract:yes" }],
      [{ text: `${sub.relocation ? "✅" : "▫️"} شغل‌های حضوری با ویزا هم بیاد`, callback_data: sub.relocation ? "visa:no" : "visa:yes" }],
      ...(username ? [[{ text: "📤 برای دوستت بفرست", url: `https://t.me/share/url?url=${encodeURIComponent(`https://t.me/${username}`)}` }]] : []),
      [{ text: "لغو اشتراک", callback_data: "stop" }],
    ] },
  };
}

/**
 * store: get(chat) / save(chat, sub) / remove(chat) / markSent(chat, ids)
 *        getItem(chat, key) / updateItem(chat, key, patch) / applications(chat)
 * sample(sub): چند آگهی تازه برای نمایش فوری
 */
export async function handleUpdate(update, store, sample = async () => []) {
  const query = update.callback_query;
  const message = query ? query.message : update.message;
  const chat = message?.chat;
  if (!chat || chat.type !== "private") return null;

  const id = String(chat.id);
  const username = (query && message.from?.username) || "";
  const reply = body => ({
    method: query ? "editMessageText" : "sendMessage",
    chat_id: chat.id,
    ...(query ? { message_id: message.message_id } : {}),
    parse_mode: "HTML",
    link_preview_options: { is_disabled: true },
    ...body,
  });
  const subscribe = async sub => {
    // کشور، سطح و بقیه‌ی تنظیمات با عوض کردن شغل نمی‌پرن
    sub = { ...(await store.get(id)), ...sub };
    if (!(await store.save(id, sub))) return reply({ text: "ظرفیت ربات فعلاً پره. چند روز دیگه دوباره امتحان کن." });
    return sub.country === undefined ? reply(askCountry()) : finish(sub);
  };
  const finish = async sub => {
    const jobs = await sample(sub);
    if (jobs.length) await store.markSent(id, jobs.map(j => j.id));
    return reply(summary(sub, jobs, username));
  };
  const cancel = async () => {
    await store.remove(id);
    return reply({ text: "اشتراکت لغو شد و اطلاعاتت پاک شد. برای شروع دوباره /start رو بزن." });
  };

  if (query) {
    const [action, value, extra] = String(query.data || "").split(":");
    if (action === "open") {
      // پیام روزانه سر جاش می‌مونه و آگهی در پیام جدا باز میشه
      const item = await store.getItem(id, value);
      return { ...reply(item ? jobCard(value, item) : { text: "این آگهی دیگه در دسترس نیست." }), method: "sendMessage", message_id: undefined };
    }
    const card = await jobAction(action, value, extra, id, store);
    if (card) return reply(card);
    const picked = [...new Set((extra || "").split(",").filter(isJob))].slice(0, MAX_JOBS);
    if (action === "cat") return reply(Object.hasOwn(GROUPS, value) ? category(value, picked) : menu(picked));
    const jobs = action === "job" && isJob(value) ? [value] : action === "done" ? picked : [];
    if (jobs.length) return subscribe({ jobs, ...combine(jobs) });
    if (action === "stop") return cancel();
    if (["level", "count", "visa", "contract", "in", "country", "skills", "skill", "settings"].includes(action)) {
      const sub = await store.get(id);
      if (!sub) return reply(menu());
      if (action === "country") return reply(askCountry(value === "all"));
      if (action === "settings") return reply(summary(sub, [], username));
      if (action === "skills") return reply(skillsMenu(sub));
      if (action === "skill") {
        const skill = skillChoices(sub)[Number(value)];
        if (skill) {
          sub.skills = sub.skills.includes(skill) ? sub.skills.filter(s => s !== skill) : [...sub.skills, skill];
          await store.save(id, sub);
        }
        return reply(skillsMenu(sub));
      }
      if (action === "level") {
        const mine = levelsOf(sub);
        if (value === "any") sub.levels = [];
        else if (Object.hasOwn(LEVELS, value ?? "")) sub.levels = mine.includes(value) ? mine.filter(l => l !== value) : [...mine, value];
        if (value) await store.save(id, sub);
        return reply(levelMenu(sub));
      }
      if (action === "count" && !COUNTS.includes(value)) return reply(options("روزی حداکثر چند آگهی بفرستم؟", "count", String(sub.limit || 10), COUNTS.map(n => [n, `${n} آگهی`])));
      if (action === "in") {
        sub.country = Object.hasOwn(COUNTRIES, value) ? value : "";
        await store.save(id, sub);
        return finish(sub);
      }
      if (action === "count") sub.limit = Number(value);
      else if (action === "contract") sub.contract = value === "yes";
      else sub.relocation = value === "yes";
      await store.save(id, sub);
      return reply(summary(sub, [], username));
    }
    return reply(menu());
  }

  const text = (message.text || "").trim();
  const command = text.startsWith("/") ? text.slice(1).split(/[\s@]/)[0].toLowerCase() : "";
  if (command === "stop") return cancel();
  if (command === "applied") {
    const list = (await store.applications(id)).slice(0, 20);
    if (!list.length) return reply({ text: "هنوز درخواستی ثبت نکردی. زیر پیام روزانه شماره‌ی آگهی رو بزن و بعد «اقدام کردم»." });
    const state = { yes: "🎉 جواب دادن", no: "❌ جواب ندادن", geo: "🌍 کشورم رو قبول نکردن" };
    return reply({ text: ["📋 <b>درخواست‌های تو</b>", ...list.map(i =>
      `• <a href="${escapeHtml(i.url)}">${escapeHtml(i.title)}</a> — ${escapeHtml(i.company || "")}\n${state[i.outcome] || "⏳ منتظر جواب"} | ${new Date(i.appliedAt).toISOString().slice(0, 10)}`)].join("\n") });
  }
  if (command === "skills") {
    const sub = await store.get(id);
    if (!sub) return reply(menu());
    const skills = parseTerms(text.replace(/^\S+/, ""), LIMITS.skills);
    if (!skills) return reply(!text.includes(" ") ? skillsMenu(sub) : { text: `مهارت‌هات رو به انگلیسی و با کاما بنویس (حداکثر ${LIMITS.skills} تا)، مثلاً:\n<code>/skills excel, payroll</code>` });
    sub.skills = skills;
    await store.save(id, sub);
    return reply(summary(sub));
  }
  if (command === "settings") {
    const sub = await store.get(id);
    return reply(sub ? summary(sub) : menu());
  }
  if (command || !text) return reply(menu());

  const titles = parseTerms(text, LIMITS.titles);
  if (!titles) return reply({ text: `عنوان شغل رو به انگلیسی و کوتاه بنویس (حداکثر ${LIMITS.titles} تا، با کاما)، مثلاً:\n<code>Accountant, Bookkeeper</code>` });
  return subscribe({ jobs: [], name: "", titles, skills: [], wwr: undefined });
}
