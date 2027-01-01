/** انتخاب آگهی فوری از مخزن روزانه، و پیدا کردن مهارت و شغل از متن رزومه */
import builder from "../docs/config-builder.js";

const { PRESETS } = builder;
const phrase = t => new RegExp(`(?<!\\w)${t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?!\\w)`, "i");

/**
 * job.open / job.region: کدهای کشورها ("*" یعنی همه)؛ بقیه‌ی کشورها بسته‌ان
 * خروجی: آگهی‌ها با mark، به ترتیب مناسب بودن
 */
export function pickJobs(pool, sub, sent, count) {
  const titles = sub.titles.map(phrase), skills = new Set(sub.skills), levels = sub.levels || [], country = sub.country || "";
  const has = list => list === "*" || (country ? list.includes(country) : false);
  const found = [];
  pool.forEach((job, age) => {
    if (sent.has(job.id) || !titles.some(t => t.test(job.title))) return;
    const mark = has(job.open) ? "🟢" : has(job.region) || (!country && job.region.length) ? "🟡" : job.unknown ? "⚪️" : "";
    if (!mark) return;
    if (levels.length && job.levels.length && !job.levels.some(l => levels.includes(l))) return;
    if (sub.contract && !job.contract) return;
    if (sub.minSalary && job.usd && job.usd < sub.minSalary * 12) return;
    if (sub.near && job.far.includes(country)) return;
    const overlap = job.skills.filter(s => skills.has(s)).length;
    found.push({ job: { ...job, mark }, score: Math.min(overlap, 5) * 10 + (mark === "🟢" ? 15 : 0) - (job.warn.length ? 30 : 0) - age / 50 });
  });
  const seen = new Set();
  return found.sort((a, b) => b.score - a.score).map(f => f.job).filter(j => {
    const key = `${j.title}|${j.company}`.toLowerCase();
    return !seen.has(key) && seen.add(key);
  }).slice(0, count);
}

// کلمه‌های عمومی که بودنشون توی رزومه چیزی رو نشون نمیده
const VAGUE = new Set(["go", "content", "writing", "english", "research", "community", "communication", "planning", "risk", "tax", "travel", "blog",
  "accuracy", "typing", "editing", "analytics", "reporting", "math", "3d", "api", "outreach", "retention", "sourcing", "documentation", "teaching"]);
const jobs = Object.entries(PRESETS).filter(([key]) => key !== "custom");
const ALL_SKILLS = [...new Set(jobs.flatMap(([, p]) => p.skills))].filter(s => !VAGUE.has(s)).map(s => [s, phrase(s)]);
const RARITY = Object.fromEntries(ALL_SKILLS.map(([s]) => [s, 1 / jobs.filter(([, p]) => p.skills.includes(s)).length]));

export function readResume(text) {
  const skills = ALL_SKILLS.filter(([, p]) => p.test(text)).map(([s]) => s);
  const scores = jobs.map(([key, p]) => [key, p.skills.reduce((n, s) => n + (skills.includes(s) ? RARITY[s] : 0), 0)
    + (p.titles.slice(0, 3).some(t => t.length > 3 && phrase(t).test(text)) ? 2 : 0)]).sort((a, b) => b[1] - a[1]);
  const best = scores[0][1];
  return { skills, jobs: scores.filter(([, s]) => s >= 1 && s >= best * 0.5).slice(0, 3).map(([key]) => key) };
}
