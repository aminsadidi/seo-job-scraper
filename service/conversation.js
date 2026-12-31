/** گفتگوی ربات: هر آپدیت تلگرام رو به یک جواب تبدیل می‌کنه. */
import builder from "../docs/config-builder.js";

const { PRESETS, splitList, buildConfig } = builder;
const LIMITS = { titles: 3, skills: 20, length: 40 };

export const escapeHtml = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

export function configFor(sub) {
  return buildConfig({ name: sub.name, titles: sub.titles, skills: sub.skills, juniorOnly: sub.junior });
}

function menu() {
  const buttons = Object.entries(PRESETS).filter(([key]) => key !== "custom")
    .map(([key, p]) => ({ text: p.label, callback_data: `job:${key}` }));
  const rows = [];
  while (buttons.length) rows.push(buttons.splice(0, 2));
  return {
    text: "سلام! دنبال چه شغل ریموتی هستی؟\n\nیکی رو انتخاب کن، یا عنوان شغلت رو به انگلیسی بفرست؛ مثلاً <code>Accountant</code>",
    reply_markup: { inline_keyboard: rows },
  };
}

function parseTerms(text, max) {
  const items = splitList(text);
  const ok = items.length > 0 && items.length <= max &&
    items.every(t => t.length <= LIMITS.length && /[a-z]/i.test(t) && /^[\x20-\x7e]+$/.test(t));
  return ok ? items : null;
}

function summary(sub, jobs = []) {
  const lines = [
    "✅ ثبت شد. هر روز صبح آگهی‌های تازه رو همین‌جا می‌فرستم.",
    "",
    `💼 شغل: <b>${escapeHtml(sub.titles.join(", "))}</b>`,
  ];
  if (sub.skills.length) lines.push(`🧩 مهارت‌ها: ${escapeHtml(sub.skills.join(", "))}`);
  lines.push(`🎚 سطح: ${sub.junior ? "اولویت با تازه‌کار و میان‌رده" : "همه‌ی سطح‌ها"}`);
  if (jobs.length) {
    lines.push("", "<b>چند آگهی تازه:</b>");
    for (const j of jobs) lines.push(`• <a href="${escapeHtml(j.url)}">${escapeHtml(j.title)}</a>${j.company ? ` — ${escapeHtml(j.company)}` : ""}`);
  }
  lines.push("", "برای نتیجه‌ی دقیق‌تر مهارت‌هات رو بفرست، مثلاً:\n<code>/skills excel, payroll</code>");
  return {
    text: lines.join("\n"),
    reply_markup: { inline_keyboard: [
      [{ text: "تغییر شغل", callback_data: "menu" },
       { text: sub.junior ? "نمایش همه‌ی سطح‌ها" : "اولویت با تازه‌کار", callback_data: sub.junior ? "level:any" : "level:junior" }],
      [{ text: "لغو اشتراک", callback_data: "stop" }],
    ] },
  };
}

/**
 * store: get(chat) / save(chat, sub) / remove(chat) / markSent(chat, ids)
 * sample(sub): چند آگهی تازه برای نمایش فوری
 */
export async function handleUpdate(update, store, sample = async () => []) {
  const query = update.callback_query;
  const message = query ? query.message : update.message;
  const chat = message?.chat;
  if (!chat || chat.type !== "private") return null;

  const id = String(chat.id);
  const reply = body => ({
    method: query ? "editMessageText" : "sendMessage",
    chat_id: chat.id,
    ...(query ? { message_id: message.message_id } : {}),
    parse_mode: "HTML",
    link_preview_options: { is_disabled: true },
    ...body,
  });
  const subscribe = async sub => {
    if (!(await store.save(id, sub))) return reply({ text: "ظرفیت ربات فعلاً پره. چند روز دیگه دوباره امتحان کن." });
    const jobs = await sample(sub);
    if (jobs.length) await store.markSent(id, jobs.map(j => j.id));
    return reply(summary(sub, jobs));
  };
  const cancel = async () => {
    await store.remove(id);
    return reply({ text: "اشتراکت لغو شد و اطلاعاتت پاک شد. برای شروع دوباره /start رو بزن." });
  };

  if (query) {
    const [action, value] = String(query.data || "").split(":");
    if (action === "job" && Object.hasOwn(PRESETS, value) && value !== "custom") {
      const { name, titles, skills } = PRESETS[value];
      return subscribe({ name, titles, skills, junior: true });
    }
    if (action === "stop") return cancel();
    if (action === "level") {
      const sub = await store.get(id);
      if (!sub) return reply(menu());
      sub.junior = value !== "any";
      await store.save(id, sub);
      return reply(summary(sub));
    }
    return reply(menu());
  }

  const text = (message.text || "").trim();
  const command = text.startsWith("/") ? text.slice(1).split(/[\s@]/)[0].toLowerCase() : "";
  if (command === "stop") return cancel();
  if (command === "skills") {
    const sub = await store.get(id);
    if (!sub) return reply(menu());
    const skills = parseTerms(text.replace(/^\S+/, ""), LIMITS.skills);
    if (!skills) return reply({ text: `مهارت‌هات رو به انگلیسی و با کاما بنویس (حداکثر ${LIMITS.skills} تا)، مثلاً:\n<code>/skills excel, payroll</code>` });
    sub.skills = skills;
    await store.save(id, sub);
    return reply(summary(sub));
  }
  if (command || !text) return reply(menu());

  const titles = parseTerms(text, LIMITS.titles);
  if (!titles) return reply({ text: `عنوان شغل رو به انگلیسی و کوتاه بنویس (حداکثر ${LIMITS.titles} تا، با کاما)، مثلاً:\n<code>Accountant, Bookkeeper</code>` });
  return subscribe({ name: "", titles, skills: [], junior: true });
}
