/* Builds config.json from the wizard's answers. Used by index.html and by the tests (node). */
(function (root) {
  const PRESETS = {
    seo: { label: "سئو (SEO)", name: "SEO", wwr: ["sales-and-marketing"], titles: ["SEO specialist", "SEO content editor", "SEO", "Copywriter", "Content writer", "Content editor", "WordPress"],
           skills: ["technical seo", "wordpress", "ahrefs", "semrush", "google analytics", "google search console", "keyword research", "content"] },
    frontend: { label: "فرانت‌اند", name: "Frontend", wwr: ["front-end-programming", "full-stack-programming"], titles: ["Frontend", "React", "Vue", "Front-end", "Front end", "JavaScript"],
           skills: ["javascript", "typescript", "react", "vue", "next.js", "css", "html", "tailwind", "git"] },
    backend: { label: "بک‌اند", name: "Backend", wwr: ["back-end-programming", "full-stack-programming", "devops-sysadmin"], titles: ["Backend", "Python", "Node.js", "Back-end", "Back end", "Django", "Full-stack", "Full stack"],
           skills: ["python", "django", "fastapi", "node.js", "sql", "postgresql", "docker", "redis", "api", "git"] },
    data: { label: "داده و هوش مصنوعی", name: "Data & AI", wwr: ["programming", "full-stack-programming", "back-end-programming"], titles: ["Machine learning", "Data scientist", "Data analyst", "Data engineer", "AI engineer", "ML", "AI"],
           skills: ["python", "sql", "pandas", "machine learning", "pytorch", "scikit-learn", "nlp", "llm"] },
    design: { label: "طراحی UI/UX", name: "Design", wwr: ["design", "product"], titles: ["Product designer", "UX", "UI", "Designer", "UI/UX"],
           skills: ["figma", "design system", "prototyping", "wireframes", "user research", "usability", "adobe"] },
    marketing: { label: "مارکتینگ", name: "Marketing", wwr: ["sales-and-marketing"], titles: ["Marketing", "Content", "Social media"],
           skills: ["content", "email marketing", "google ads", "google analytics", "copywriting", "campaigns", "hubspot"] },
    custom: { label: "شغل دیگه", name: "", titles: [], skills: [] },
  };

  // شغل دلخواه توی همه‌ی دسته‌ها جستجو میشه
  const WWR_ALL = ["programming", "full-stack-programming", "design", "sales-and-marketing", "product",
                   "devops-sysadmin", "customer-support", "management-and-finance"];

  // کدها باید در job_location.py باشن
  const COUNTRIES = {
    IR: "ایران", TR: "ترکیه", AE: "امارات", DE: "آلمان", CA: "کانادا", GB: "انگلستان", AF: "افغانستان", IQ: "عراق",
    AM: "ارمنستان", GE: "گرجستان", OM: "عمان", NL: "هلند", SE: "سوئد", FR: "فرانسه", IT: "ایتالیا", ES: "اسپانیا", AU: "استرالیا", US: "آمریکا",
  };

  function splitList(text) {
    const seen = new Set();
    return String(text).split(/[,،\n]/).map(s => s.trim().replace(/\s+/g, " ")).filter(s => {
      const key = s.toLowerCase();
      if (!s || seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }

  function buildConfig({ name, titles, skills, juniorOnly, wwr = WWR_ALL, country = "", relocation = false, contractOnly = false }) {
    const terms = titles.map(t => t.toLowerCase());
    const top = titles.slice(0, 3);
    const boost = { "part-time": 8, "contract": 5, "remote-first": 8, "async": 5 };
    if (juniorOnly) Object.assign(boost, { "junior": 18, "entry level": 15, "associate": 12 });
    terms.forEach(t => { boost[t] = 20; });
    const queries = { "1": top.map(t => `${t} remote`) };
    if (juniorOnly) queries["3"] = top.map(t => `Junior ${t} remote`);
    const config = {
      name: name || titles[0],
      skills: skills.map(s => s.toLowerCase()),
      title_keywords: terms,
      boost_keywords: boost,
      blacklist_keywords: [
        "us residents only", "must reside in us", "must be located in us",
        "must be based in the us", "must be authorized to work in the us",
        "native english speaker only",
      ].concat(juniorOnly ? ["10+ years", "8+ years", "7+ years"] : []),
      jsearch_queries: queries,
      remotive_queries: [{ search: terms[0] }],
      jobicy_queries: terms.slice(0, 3).map(tag => ({ tag, count: 20 })),
      wwr_categories: wwr,
      himalayas_queries: terms.slice(0, 3),
      adzuna_queries: terms.slice(0, 3),
      country,
      relocation,
      contract_only: contractOnly,
      findwork_search: terms[0],
      arbeitnow_terms: terms,
      findwork_terms: terms,
      cover_letter_prompt:
        "Write a professional, concise cover letter for the '{title}' position at '{company}'.\n" +
        `My skills: ${skills.join(", ") || titles.join(", ")}.\n\nJob link: {url}\n\n` +
        "Keep it under 250 words, be targeted to the job requirements, and end with a call to action.",
    };
    if (!juniorOnly) config.title_penalties = {};
    return config;
  }

  const api = { PRESETS, COUNTRIES, splitList, buildConfig };
  if (typeof module !== "undefined") module.exports = api;
  else root.ConfigBuilder = api;
})(this);
