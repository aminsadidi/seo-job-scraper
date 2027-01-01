/** گفتگوی ربات: هر آپدیت تلگرام رو به یک جواب تبدیل می‌کنه. متن‌ها در strings.js هستن. */
import builder from "../docs/config-builder.js";
import { readResume } from "./match.js";
import { GROUPS_EN, LEVELS_EN, STRINGS } from "./strings.js";

const { LEVELS, GROUPS, PRESETS, COUNTRIES, combine, splitList, buildConfig } = builder;
const MAX_JOBS = 3;
const LIMITS = { titles: 3, skills: 20, length: 40 };
const COUNTS = ["3", "5", "10"];
const SALARIES = ["0", "500", "1000", "2000", "3000", "5000"];
const FIRST_COUNTRIES = 11;
const JOBS_NOW = 5;
const RESUME_LENGTH = 200;

export const escapeHtml = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const chunk = (items, size) => Array.from({ length: Math.ceil(items.length / size) }, (_, i) => items.slice(i * size, (i + 1) * size));
const isJob = key => Object.hasOwn(PRESETS, key) && key !== "custom";
const levelsOf = sub => (sub.levels || []).filter(l => Object.hasOwn(LEVELS, l));
const jobsOf = sub => (sub.jobs || []).filter(isJob);
const tick = (on, text) => `${on ? "✅" : "▫️"} ${text}`;

const englishCountry = new Intl.DisplayNames(["en"], { type: "region" });
const names = {
  fa: { group: k => GROUPS[k].label, job: k => PRESETS[k].label, level: k => LEVELS[k], country: c => COUNTRIES[c] },
  en: { group: k => GROUPS_EN[k], job: k => PRESETS[k].name, level: k => LEVELS_EN[k], country: c => englishCountry.of(c) },
};

export function configFor(sub) {
  return {
    ...buildConfig({ name: sub.name, titles: sub.titles, skills: sub.skills, levels: levelsOf(sub), wwr: sub.wwr,
      country: sub.country || "", relocation: Boolean(sub.relocation), contractOnly: Boolean(sub.contract) }),
    min_salary: (sub.minSalary || 0) * 12,
    near_hours: Boolean(sub.near),
  };
}

/** یک جستجوی گسترده برای همه‌ی شغل‌های فهرست، تا آگهی فوری برای کاربر تازه هم آماده باشه */
export function poolConfig() {
  const all = combine(Object.keys(PRESETS).filter(isJob));
  return { ...buildConfig({ ...all, name: "pool" }), max_job_age_days: 45, himalayas_queries: Object.keys(PRESETS).filter(isJob).map(k => PRESETS[k].titles[0].toLowerCase()) };
}

/** تجربه‌ی کاربرها از هر شرکت: {"شرکت|کشور": {closed, replied}, "شرکت|*": {scam}}؛ عددها تعداد آدم‌ها هستن */
export function companyReports(items, countries) {
  const people = {};
  for (const { chat, company, reason, outcome } of items) {
    const kind = reason === "scam" ? "scam" : reason === "geo" || outcome === "geo" ? "closed" : outcome === "yes" ? "replied" : null;
    const place = kind === "scam" ? "*" : countries[chat];
    if (!kind || !company || !place) continue;
    const entry = people[`${company.trim().toLowerCase()}|${place}`] ??= {};
    (entry[kind] ??= new Set()).add(chat);
  }
  return Object.fromEntries(Object.entries(people).map(([k, v]) => [k, Object.fromEntries(Object.entries(v).map(([kind, set]) => [kind, set.size]))]));
}

/** آمار کلی برای صاحب ربات؛ بدون هیچ اطلاعاتی از تک‌تک کاربرها */
export function statsText({ subs, items, channel }) {
  const count = list => Object.entries(list.reduce((n, k) => ({ ...n, [k]: (n[k] || 0) + 1 }), {})).sort((a, b) => b[1] - a[1]).slice(0, 5);
  const week = Date.now() - 7 * 86_400_000;
  const applied = items.filter(i => i.appliedAt), answered = applied.filter(i => i.outcome), yes = answered.filter(i => i.outcome === "yes");
  const list = entries => entries.map(([k, n]) => `• ${escapeHtml(k)}: ${n}`).join("\n") || "• —";
  return [
    "📊 <b>آمار ربات</b> (فقط تو می‌بینی)", "",
    `👥 مشترک‌ها: ${subs.length} | این هفته: ${subs.filter(s => s.since > week).length}`,
    `👍 ${items.filter(i => i.vote > 0).length} | 👎 ${items.filter(i => i.vote < 0).length}`,
    `✅ اقدام: ${applied.length} | 🎉 جواب گرفتن: ${yes.length}${answered.length ? ` از ${answered.length} نتیجه‌ی اعلام‌شده` : ""}`,
    `📢 کانال: ${escapeHtml(channel || "وصل نیست؛ /channel @name")}`, "",
    "<b>شغل‌های پرطرفدار</b>", list(count(subs.flatMap(s => (jobsOf(s).length ? jobsOf(s).map(names.fa.job) : ["عنوان دلخواه"])))), "",
    "<b>کشورها</b>", list(count(subs.map(s => COUNTRIES[s.country] || "نگفته"))),
  ].join("\n");
}

function parseTerms(text, max) {
  const items = splitList(text);
  const ok = items.length > 0 && items.length <= max &&
    items.every(t => t.length <= LIMITS.length && /[a-z]/i.test(t) && /^[\x20-\x7e]+$/.test(t));
  return ok ? items : null;
}

function followUpText(item) {
  return `Hi,\n\nI applied for the ${item.title} position${item.company ? ` at ${item.company}` : ""} recently and wanted to check whether there is any update. ` +
    "I am still very interested and happy to share anything else you need.\n\nThank you,";
}

/** مهارت‌های پیشنهادی شغل + هر چی خود کاربر داره */
function skillChoices(sub) {
  return [...new Set([...(jobsOf(sub).length ? combine(jobsOf(sub)).skills : []), ...sub.skills])].slice(0, 40);
}

/** صفحه‌های ربات در یک زبان */
function screens(lang) {
  const t = STRINGS[lang], name = names[lang];
  const button = (text, data) => ({ text, callback_data: data });
  const backRow = [button(t.back, "settings")];
  const pickedLine = picked => `${t.picked}: <b>${picked.map(name.job).join(t.sep)}</b>`;

  const jobCard = (key, item, note = "") => ({
    text: `💼 <a href="${escapeHtml(item.url)}">${escapeHtml(item.title)}</a>${item.company ? `\n🏢 ${escapeHtml(item.company)}` : ""}${note ? `\n\n${note}` : ""}`,
    reply_markup: { inline_keyboard: [
      [button(item.vote > 0 ? t.liked : t.like, `up:${key}`), button(item.vote < 0 ? t.noped : t.nope, `down:${key}`)],
      [item.appliedAt ? button(t.appliedDone, `job1:${key}`) : button(t.apply, `applied:${key}`)],
    ] },
  });

  return {
    t, jobCard,
    // شغل‌های انتخاب‌شده داخل خود دکمه‌ها می‌مونن: "cat:دسته:شغل,شغل" (حداکثر ۶۴ بایت)
    menu(picked = []) {
      const rows = chunk(Object.keys(GROUPS).map(key => button(name.group(key), `cat:${key}:${picked}`)), 2);
      rows.push(picked.length ? [button(t.next, `done::${picked}`)] : [button(t.bCv, "cv"), button(t.bLang, `lang:${lang === "fa" ? "en" : "fa"}`)]);
      return { text: `${picked.length ? `${pickedLine(picked)}\n\n${t.more}` : t.hello}\n\n${t.typed}`, reply_markup: { inline_keyboard: rows } };
    },
    category(group, picked) {
      const buttons = Object.keys(GROUPS[group].jobs).map(key => {
        const on = picked.includes(key);
        return button(`${on ? "✅ " : ""}${name.job(key)}`, `cat:${group}:${on ? picked.filter(k => k !== key) : [...picked, key].slice(-MAX_JOBS)}`);
      });
      return {
        text: `${name.group(group)}\n\n${t.upTo}${picked.length ? `\n\n${pickedLine(picked)}` : ""}`,
        reply_markup: { inline_keyboard: [...chunk(buttons, 2),
          [button(t.groups, `cat::${picked}`), ...(picked.length ? [button(t.next, `done::${picked}`)] : [])]] },
      };
    },
    askCountry(all = false) {
      const buttons = Object.keys(COUNTRIES).slice(0, all ? undefined : FIRST_COUNTRIES).map(code => button(name.country(code), `in:${code}`));
      if (!all) buttons.push(button(t.moreCountries, "country:all"));
      return { text: t.askCountry, reply_markup: { inline_keyboard: [...chunk(buttons, 3), [button(all ? t.noCountryAll : t.noCountry, "in:")]] } };
    },
    skills(sub) {
      const buttons = skillChoices(sub).map((skill, i) => button(tick(sub.skills.includes(skill), skill), `skill:${i}`));
      return { text: t.skillsText, reply_markup: { inline_keyboard: [...chunk(buttons, 2), backRow] } };
    },
    levels(sub) {
      const mine = levelsOf(sub);
      const buttons = Object.keys(LEVELS).map(key => button(tick(mine.includes(key), name.level(key)), `level:${key}`));
      return { text: t.levelText, reply_markup: { inline_keyboard: [...chunk(buttons, 2), [button(tick(!mine.length, t.allLevels), "level:any")], backRow] } };
    },
    options: (text, action, current, values, label) =>
      ({ text, reply_markup: { inline_keyboard: [...chunk(values.map(v => button(tick(v === current, label(v)), `${action}:${v}`)), 2), backRow] } }),
    summary(sub, username = "", note = "") {
      const lines = [note || t.saved, "",
        `${t.job}: <b>${escapeHtml((jobsOf(sub).length ? jobsOf(sub).map(name.job) : sub.titles.slice(0, LIMITS.titles)).join(t.sep))}</b>`];
      if (sub.skills.length) lines.push(`${t.skills}: ${escapeHtml(sub.skills.join(", "))}`);
      lines.push(`${t.country}: ${sub.country ? name.country(sub.country) : t.unknownCountry}`);
      lines.push(`${t.level}: ${levelsOf(sub).map(name.level).join(t.sep) || t.all} | ${t.perDay(sub.limit || 10)}`);
      if (sub.minSalary) lines.push(t.minSalary(sub.minSalary));
      if (sub.contract) lines.push(t.contractOn);
      if (sub.near && sub.country) lines.push(t.nearOn);
      if (sub.relocation) lines.push(t.visaOn);
      const toggle = (on, text, action) => [button(tick(on, text), `${action}:${on ? "no" : "yes"}`)];
      return {
        text: lines.join("\n"),
        reply_markup: { inline_keyboard: [
          [button(t.bNow, "now"), button(t.bCv, "cv")],
          [button(t.bJobs, `cat::${jobsOf(sub)}`), button(t.bSkills, "skills"), button(t.bLevel, "level")],
          [button(t.bCountry, "country"), button(t.bSalary, "salary"), button(t.bCount, "count")],
          toggle(Boolean(sub.contract), t.bContract, "contract"),
          ...(sub.country ? [toggle(Boolean(sub.near), t.bNear, "near")] : []),
          toggle(Boolean(sub.relocation), t.bVisa, "visa"),
          ...(username ? [[{ text: t.bShare, url: `https://t.me/share/url?url=${encodeURIComponent(`https://t.me/${username}`)}` }]] : []),
          [button(t.bLang, `lang:${lang === "fa" ? "en" : "fa"}`), button(t.bStop, "stop")],
        ] },
      };
    },
    jobsNow(jobs) {
      if (!jobs.length) return { text: t.nowNone, reply_markup: { inline_keyboard: [backRow] } };
      const lines = [t.nowTitle(jobs.length), t.marks];
      jobs.forEach((j, i) => lines.push(`\n<b>${i + 1}.</b> ${j.mark} <a href="${escapeHtml(j.url)}">${escapeHtml(j.title)}</a>\n🏢 ${escapeHtml(j.company || "—")}` +
        `${j.salary ? ` | 💰 ${escapeHtml(j.salary)}` : ""} | ${escapeHtml(j.source)}${j.us ? `\n${t.us}` : ""}` +
        `${j.warn.length ? `\n${t.warn}: ${j.warn.map(w => t.warnings[w]).join(t.sep)}` : ""}`));
      lines.push("", t.pickNumber);
      return { text: lines.join("\n"), reply_markup: { inline_keyboard: [jobs.map((j, i) => button(String(i + 1), `open:${j.key}`)), [button(t.bMore, "now"), backRow[0]]] } };
    },
    applied(list) {
      if (!list.length) return { text: t.noApplied };
      return { text: [t.appliedTitle, ...list.map(i => `• <a href="${escapeHtml(i.url)}">${escapeHtml(i.title)}</a> — ${escapeHtml(i.company || "")}\n` +
        `${t.states[i.outcome] || t.waiting} | ${new Date(i.appliedAt).toISOString().slice(0, 10)}`)].join("\n") };
    },
  };
}

/** دکمه‌های مربوط به یک آگهی؛ اگه دکمه از این گروه نباشه null */
async function jobAction(action, key, extra, id, store, { t, jobCard }) {
  if (!["job1", "up", "down", "why", "applied", "ans", "text"].includes(action)) return null;
  const item = await store.getItem(id, key);
  if (!item) return { text: t.gone };
  const update = async (patch, note) => {
    await store.updateItem(id, key, patch);
    return jobCard(key, { ...item, ...patch }, note);
  };
  if (action === "up") return update({ vote: 1, reason: null }, t.likedNote);
  if (action === "down") return { ...jobCard(key, item, t.why),
    reply_markup: { inline_keyboard: Object.entries(t.reasons).map(([r, text]) => [{ text, callback_data: `why:${key}:${r}` }]) } };
  if (action === "why" && Object.hasOwn(t.reasons, extra))
    // مشکل کشور و کلاهبرداری ربطی به سلیقه نداره
    return update({ vote: ["geo", "scam"].includes(extra) ? 0 : -1, reason: extra }, { geo: t.geoNote, scam: t.scamNote }[extra] || t.noNote);
  if (action === "applied") return update({ appliedAt: item.appliedAt || Date.now() }, t.appliedNote);
  if (action === "ans" && Object.hasOwn(t.answers, extra)) return update({ outcome: extra }, t.answers[extra]);
  if (action === "text") return jobCard(key, item, `${t.followUp}\n<pre>${escapeHtml(followUpText(item))}</pre>`);
  return jobCard(key, item);
}

/** زبان پیش‌فرض فارسیه، چون گوشی خیلی از فارسی‌زبان‌ها انگلیسیه؛ دکمه‌ی English همیشه هست */
const guessLanguage = code => (!code || /^(fa|en)/i.test(code) ? "fa" : "en");

/**
 * store: get / save / remove / getLang / setLang / getItem / updateItem / applications / jobsNow(chat, count) / stats / setChannel
 * owner: شناسه‌ی چت صاحب ربات برای /stats و /channel
 */
export async function handleUpdate(update, store, owner = "") {
  const query = update.callback_query;
  const message = query ? query.message : update.message;
  const chat = message?.chat;
  if (!chat || chat.type !== "private") return null;

  const id = String(chat.id);
  const username = (query && message.from?.username) || "";
  const sender = query ? query.from : message.from;
  let lang = (await store.getLang(id)) || guessLanguage(sender?.language_code);
  let ui = screens(lang);
  const reply = (body, asNew = false) => ({
    method: query && !asNew ? "editMessageText" : "sendMessage",
    chat_id: chat.id,
    ...(query && !asNew ? { message_id: message.message_id } : {}),
    parse_mode: "HTML",
    link_preview_options: { is_disabled: true },
    ...body,
  });
  const subscribe = async (sub, note) => {
    // کشور، سطح و بقیه‌ی تنظیمات با عوض کردن شغل نمی‌پرن
    sub = { since: Date.now(), ...(await store.get(id)), ...sub };
    if (!(await store.save(id, sub))) return reply({ text: ui.t.full });
    if (sub.country !== undefined) return reply(ui.summary(sub, username, note));
    const ask = ui.askCountry();
    return reply({ ...ask, text: `${note ? `${note}\n\n` : ""}${ask.text}` });
  };
  const jobsNow = async () => ((await store.get(id)) ? reply(ui.jobsNow(await store.jobsNow(id, JOBS_NOW)), true) : reply(ui.menu()));
  const cancel = async () => {
    await store.remove(id);
    return reply({ text: ui.t.stopped });
  };
  const switchLanguage = async to => {
    await store.setLang(id, to);
    ui = screens(to);
    const sub = await store.get(id);
    return reply(sub ? ui.summary(sub, username) : ui.menu());
  };

  if (query) {
    const [action, value, extra] = String(query.data || "").split(":");
    if (action === "open") {
      // پیام فهرست سر جاش می‌مونه و آگهی در پیام جدا باز میشه
      const item = await store.getItem(id, value);
      return reply(item ? ui.jobCard(value, item) : { text: ui.t.gone }, true);
    }
    const card = await jobAction(action, value, extra, id, store, ui);
    if (card) return reply(card);
    if (action === "job" && isJob(value)) return subscribe({ jobs: [value], ...combine([value]) }); // منوی نسخه‌ی اول
    const picked = [...new Set((extra || "").split(",").filter(isJob))].slice(0, MAX_JOBS);
    if (action === "cat") return reply(Object.hasOwn(GROUPS, value) ? ui.category(value, picked) : ui.menu(picked));
    if (action === "done" && picked.length) return subscribe({ jobs: picked, ...combine(picked) });
    if (action === "lang" && Object.hasOwn(STRINGS, value)) return switchLanguage(value);
    if (action === "cv") return reply({ text: ui.t.cvAsk }, true);
    if (action === "now") return jobsNow();
    if (action === "stop") return cancel();

    const sub = await store.get(id);
    if (!sub) return reply(ui.menu());
    const saved = async screen => (await store.save(id, sub), reply(screen || ui.summary(sub, username)));
    const flag = value === "yes";
    switch (action) {
      case "country": return reply(ui.askCountry(value === "all"));
      case "in": sub.country = Object.hasOwn(COUNTRIES, value) ? value : ""; return saved();
      case "skills": return reply(ui.skills(sub));
      case "skill": {
        const skill = skillChoices(sub)[Number(value)];
        if (skill) sub.skills = sub.skills.includes(skill) ? sub.skills.filter(s => s !== skill) : [...sub.skills, skill];
        return saved(ui.skills(sub));
      }
      case "level": {
        const mine = levelsOf(sub);
        if (value === "any") sub.levels = [];
        else if (Object.hasOwn(LEVELS, value ?? "")) sub.levels = mine.includes(value) ? mine.filter(l => l !== value) : [...mine, value];
        return saved(ui.levels(sub));
      }
      case "count":
        if (!COUNTS.includes(value)) return reply(ui.options(ui.t.countText, "count", String(sub.limit || 10), COUNTS, ui.t.countOption));
        sub.limit = Number(value);
        return saved();
      case "salary":
        if (!SALARIES.includes(value)) return reply(ui.options(ui.t.salaryText, "salary", String(sub.minSalary || 0), SALARIES, ui.t.salaryOption));
        sub.minSalary = Number(value);
        return saved();
      case "contract": sub.contract = flag; return saved();
      case "near": sub.near = flag; return saved();
      case "visa": sub.relocation = flag; return saved();
      default: return reply(ui.summary(sub, username));
    }
  }

  const text = (message.text || "").trim();
  const command = text.startsWith("/") ? text.slice(1).split(/[\s@]/)[0].toLowerCase() : "";
  const argument = text.replace(/^\S+\s*/, "");

  if (owner && id === owner) {
    const forwarded = message.forward_origin?.type === "channel" ? String(message.forward_origin.chat.id) : "";
    const channel = command === "channel" ? argument.replace(/^(https?:\/\/)?t\.me\//i, "@").trim() : forwarded;
    if (channel) {
      if (!/^(@[a-z]\w{3,31}|-100\d+)$/i.test(channel)) return reply({ text: "آدرس کانال رو این شکلی بفرست: <code>/channel @mychannel</code>\nکانال خصوصیه؟ یک پیامش رو برام فوروارد کن." });
      await store.setChannel(channel);
      return reply({ text: `📢 کانال <code>${escapeHtml(channel)}</code> وصل شد. از اجرای بعدی، روزی ۵ آگهی جهانی اونجا میره.\n\nربات باید ادمین کانال باشه و اجازه‌ی Post Messages داشته باشه.` });
    }
    if (command === "channel") return reply({ text: "آدرس کانال رو این شکلی بفرست: <code>/channel @mychannel</code>\nکانال خصوصیه؟ یک پیامش رو برام فوروارد کن." });
    if (command === "stats") return reply({ text: statsText(await store.stats()) });
  }

  if (command === "stop") return cancel();
  if (command === "jobs") return jobsNow();
  if (command === "cv") return reply({ text: ui.t.cvAsk });
  if (command === "lang") return switchLanguage(lang === "fa" ? "en" : "fa");
  if (command === "applied") return reply(ui.applied((await store.applications(id)).slice(0, 20)));
  if (command === "pay") return reply({ text: ui.t.pay((await store.get(id))?.country || "") });
  if (command === "settings" || command === "skills") {
    const sub = await store.get(id);
    if (!sub) return reply(ui.menu());
    if (command === "settings") return reply(ui.summary(sub));
    if (!argument) return reply(ui.skills(sub));
    const skills = parseTerms(argument, LIMITS.skills);
    if (!skills) return reply({ text: ui.t.skillsHelp });
    sub.skills = skills.map(s => s.toLowerCase());
    await store.save(id, sub);
    return reply(ui.summary(sub));
  }
  if (message.document) return reply({ text: ui.t.cvFile });
  if (command || !text) return reply(ui.menu());

  if (text.length >= RESUME_LENGTH) {
    const found = readResume(text);
    if (!found.skills.length) return reply({ text: ui.t.cvNone });
    const note = ui.t.cvFound(found.skills.length), sub = await store.get(id);
    if (!sub) return found.jobs.length ? subscribe({ jobs: found.jobs, ...combine(found.jobs), skills: found.skills }, note) : reply(ui.menu());
    // تلگرام متن بلند رو چند پیام می‌کنه؛ برای همین اضافه میشن، نه جایگزین
    sub.skills = [...new Set([...sub.skills, ...found.skills])].slice(0, 40);
    await store.save(id, sub);
    const body = ui.summary(sub, "", note);
    if (found.jobs.length && found.jobs.some(j => !jobsOf(sub).includes(j))) {
      body.text += `\n\n${ui.t.cvFits}: <b>${found.jobs.map(names[lang].job).join(ui.t.sep)}</b>`;
      body.reply_markup.inline_keyboard.unshift([{ text: ui.t.cvUse, callback_data: `done::${found.jobs}` }]);
    }
    return reply(body);
  }

  const titles = parseTerms(text, LIMITS.titles);
  if (!titles) return reply({ text: ui.t.titlesHelp });
  return subscribe({ jobs: [], name: "", titles, skills: [], wwr: undefined });
}
