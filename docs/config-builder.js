/* Builds config.json from the wizard's answers. Used by index.html and by the tests (node). */
(function (root) {
  // [دسته‌های We Work Remotely، برچسب، عنوان‌های جستجو (سه‌تای اول مهم‌ترن)، مهارت‌ها]
  const DEV = ["programming", "full-stack-programming"], WEB = ["front-end-programming", "full-stack-programming"],
        SERVER = ["back-end-programming", "full-stack-programming"], SELL = ["sales-and-marketing"],
        OFFICE = ["management-and-finance"], OPS = ["devops-sysadmin"];
  const GROUPS = {
    dev: { label: "💻 برنامه‌نویسی", jobs: {
      frontend: [WEB, "فرانت‌اند", "Frontend, React, Vue, Front-end, Front end, JavaScript", "javascript, typescript, react, vue, next.js, css, html, tailwind, git"],
      backend: [[...SERVER, "devops-sysadmin"], "بک‌اند", "Backend, Python, Node.js, Back-end, Back end, Django, Full-stack, Full stack", "python, django, fastapi, node.js, sql, postgresql, docker, redis, api, git"],
      fullstack: [[...DEV, "back-end-programming"], "فول‌استک", "Full stack, Full-stack, Software engineer, Fullstack, Web developer", "javascript, typescript, react, node.js, sql, postgresql, docker, api, git"],
      mobile: [DEV, "موبایل", "Mobile developer, Android, iOS, Flutter, React Native, Mobile engineer", "kotlin, swift, flutter, dart, react native, android, ios, firebase, git"],
      php: [SERVER, "PHP و لاراول", "PHP, Laravel, Symfony", "php, laravel, mysql, redis, api, vue, docker, git"],
      dotnet: [SERVER, "‎.NET", ".NET, C#, ASP.NET", "c#, .net, sql server, azure, api, docker, git"],
      java: [SERVER, "جاوا", "Java, Kotlin, Spring Boot", "java, kotlin, spring, sql, kafka, docker, git"],
      golang: [SERVER, "Go و Rust", "Golang, Go, Rust", "go, golang, rust, grpc, postgresql, kubernetes, docker, git"],
      wordpress: [WEB, "وردپرس", "WordPress, WooCommerce, Shopify, Web developer", "wordpress, php, woocommerce, elementor, shopify, css, html, javascript"],
      game: [DEV, "بازی‌سازی", "Game developer, Unity, Unreal, Game designer", "unity, unreal, c#, c++, blender, 3d"],
      blockchain: [DEV, "بلاک‌چین", "Blockchain, Solidity, Web3, Smart contract", "solidity, ethereum, rust, web3, javascript, defi"],
    } },
    ops: { label: "🛡 زیرساخت و تست", jobs: {
      devops: [OPS, "دواپس و کلاد", "DevOps, SRE, Cloud engineer, Platform engineer, Site reliability", "linux, docker, kubernetes, terraform, aws, azure, ci/cd, ansible, python"],
      sysadmin: [OPS, "شبکه و سیستم", "System administrator, Network engineer, IT support, Sysadmin, Systems engineer", "linux, windows server, networking, cisco, vmware, active directory, bash"],
      security: [[...OPS, "programming"], "امنیت", "Security engineer, Security analyst, Penetration tester, Cybersecurity, Security", "siem, penetration testing, linux, networking, python, owasp, incident response"],
      qa: [DEV, "تست نرم‌افزار", "QA engineer, QA, Test automation, Quality assurance, SDET", "selenium, cypress, playwright, manual testing, api testing, jira, python"],
    } },
    data: { label: "📊 داده و هوش مصنوعی", jobs: {
      data: [[...DEV, "back-end-programming"], "یادگیری ماشین", "Machine learning, AI engineer, Data scientist, ML, AI", "python, sql, pandas, machine learning, pytorch, scikit-learn, nlp, llm"],
      analyst: [[...DEV, "management-and-finance"], "تحلیل داده", "Data analyst, Business intelligence, Analytics, BI", "sql, excel, power bi, tableau, python, statistics, looker"],
      dataeng: [SERVER, "مهندسی داده", "Data engineer, Analytics engineer, Database administrator, ETL", "python, sql, spark, airflow, dbt, snowflake, kafka, aws"],
      aitrain: [DEV, "آموزش مدل و برچسب‌زنی", "AI trainer, Data annotation, Annotator, AI tutor, Data labeling", "writing, research, english, data entry, annotation"],
    } },
    design: { label: "🎨 طراحی و چندرسانه‌ای", jobs: {
      design: [["design", "product"], "UI/UX", "Product designer, UX, UI, UI/UX, Web designer", "figma, design system, prototyping, wireframes, user research, usability, adobe"],
      graphic: [["design", "sales-and-marketing"], "گرافیک", "Graphic designer, Brand designer, Visual designer, Illustrator", "photoshop, illustrator, indesign, canva, figma, branding, typography"],
      video: [["design", "sales-and-marketing"], "ویدیو و موشن", "Video editor, Motion designer, Motion graphics, Animator", "premiere, after effects, davinci resolve, capcut, motion graphics, youtube"],
      threed: [["design"], "سه‌بعدی و معماری", "3D artist, 3D modeler, Architect, Interior designer, CAD", "blender, 3ds max, autocad, revit, sketchup, maya, rendering"],
    } },
    marketing: { label: "📣 مارکتینگ و محتوا", jobs: {
      seo: [SELL, "سئو", "SEO specialist, SEO content editor, SEO, Copywriter, Content writer, Content editor, WordPress", "technical seo, wordpress, ahrefs, semrush, google analytics, google search console, keyword research, content"],
      marketing: [SELL, "دیجیتال مارکتینگ", "Digital marketing, Marketing, Growth, Email marketing", "content, email marketing, google ads, google analytics, copywriting, campaigns, hubspot"],
      social: [SELL, "شبکه‌های اجتماعی", "Social media, Community manager, Influencer marketing, Content creator", "instagram, tiktok, linkedin, content, canva, community, copywriting"],
      ads: [SELL, "تبلیغات", "Performance marketing, PPC, Paid media, Media buyer, Paid social, Google Ads", "google ads, meta ads, tiktok ads, google analytics, campaigns, copywriting"],
      writer: [SELL, "نویسندگی", "Content writer, Copywriter, Technical writer, Editor, Writer", "copywriting, editing, content, research, blog, storytelling, documentation"],
      translate: [["customer-support", "sales-and-marketing"], "ترجمه", "Translator, Localization, Persian, Farsi, Interpreter, Linguist", "translation, localization, persian, farsi, english, proofreading, subtitling"],
    } },
    sales: { label: "🤝 فروش و پشتیبانی", jobs: {
      support: [["customer-support"], "پشتیبانی مشتری", "Customer support, Customer service, Technical support, Support specialist, Support engineer", "zendesk, intercom, customer service, english, troubleshooting, crm"],
      success: [["customer-support", "sales-and-marketing"], "موفقیت مشتری", "Customer success, Account manager, Onboarding, Implementation", "crm, hubspot, salesforce, onboarding, communication, retention"],
      sales: [SELL, "فروش", "Sales representative, SDR, Account executive, Business development, Sales", "crm, hubspot, salesforce, cold email, lead generation, negotiation, outreach"],
    } },
    manage: { label: "🧭 محصول و مدیریت", jobs: {
      product: [["product"], "مدیر محصول", "Product manager, Product owner, Product analyst", "roadmap, agile, scrum, jira, user research, analytics, sql"],
      project: [["product", "management-and-finance"], "مدیر پروژه", "Project manager, Scrum master, Program manager, Project coordinator", "agile, scrum, jira, asana, planning, stakeholder, risk"],
      operations: [OFFICE, "عملیات", "Operations manager, Operations, Business operations, Operations associate", "excel, process improvement, notion, analytics, planning, reporting"],
    } },
    office: { label: "📁 اداری، مالی و آموزش", jobs: {
      assistant: [["customer-support", "management-and-finance"], "دستیار مجازی", "Virtual assistant, Executive assistant, Administrative assistant, Personal assistant", "scheduling, email management, google workspace, excel, communication, travel"],
      dataentry: [["customer-support", "management-and-finance"], "ورود داده", "Data entry, Transcription, Typist, Data entry clerk", "excel, typing, google sheets, english, accuracy"],
      accounting: [OFFICE, "حسابداری", "Accountant, Bookkeeper, Accounting, Accounts payable", "excel, quickbooks, xero, payroll, reconciliation, ifrs, tax"],
      finance: [OFFICE, "تحلیل مالی", "Financial analyst, Finance, FP&A, Finance manager", "excel, financial modeling, forecasting, budgeting, power bi, sql"],
      hr: [OFFICE, "منابع انسانی", "Recruiter, Human resources, Talent acquisition, HR, People operations", "recruiting, sourcing, linkedin, ats, interviewing, onboarding"],
      teacher: [["customer-support"], "تدریس", "Online tutor, English teacher, Tutor, Teacher, Instructional designer", "teaching, english, curriculum, lesson planning, zoom, math"],
      legal: [OFFICE, "حقوقی", "Paralegal, Legal counsel, Compliance, Legal assistant, Contract manager", "contracts, compliance, legal research, gdpr, aml, kyc"],
    } },
  };
  const PRESETS = {};
  for (const [group, { jobs }] of Object.entries(GROUPS))
    for (const [key, [wwr, label, titles, skills]] of Object.entries(jobs))
      PRESETS[key] = { label, group, wwr, titles: titles.split(", "), skills: skills.split(", "), name: titles.split(", ")[0] };
  PRESETS.custom = { label: "شغل دیگه", name: "", titles: [], skills: [] };

  /** چند شغل رو یکی می‌کنه؛ عنوان‌ها نوبتی میان تا جستجو به همه برسه */
  function combine(keys) {
    const jobs = keys.map(k => PRESETS[k]);
    const mix = field => {
      const out = [];
      for (let i = 0; jobs.some(j => i < j[field].length); i++) for (const j of jobs) if (i < j[field].length) out.push(j[field][i]);
      return splitList(out.join(","));
    };
    return { name: jobs.map(j => j.name).join(" / "), titles: mix("titles"), skills: mix("skills"), wwr: [...new Set(jobs.flatMap(j => j.wwr))] };
  }

  // شغل دلخواه توی همه‌ی دسته‌ها جستجو میشه
  const WWR_ALL = ["programming", "full-stack-programming", "design", "sales-and-marketing", "product",
                   "devops-sysadmin", "customer-support", "management-and-finance"];

  // کشورهای پرکاربرد اول؛ کدها باید در job_location.py باشن
  const COUNTRIES = {
    IR: "ایران", TR: "ترکیه", AE: "امارات", DE: "آلمان", CA: "کانادا", GB: "انگلستان", AF: "افغانستان", IQ: "عراق",
    AM: "ارمنستان", GE: "گرجستان", OM: "عمان", NL: "هلند", SE: "سوئد", FR: "فرانسه", IT: "ایتالیا", ES: "اسپانیا", AU: "استرالیا", US: "آمریکا",
    AT: "اتریش", CH: "سوئیس", BE: "بلژیک", DK: "دانمارک", NO: "نروژ", FI: "فنلاند", PL: "لهستان", PT: "پرتغال", CY: "قبرس",
    GR: "یونان", RO: "رومانی", RS: "صربستان", UA: "اوکراین", RU: "روسیه", KZ: "قزاقستان", UZ: "ازبکستان", TJ: "تاجیکستان", AZ: "آذربایجان",
    QA: "قطر", KW: "کویت", SA: "عربستان", BH: "بحرین", LB: "لبنان", SY: "سوریه", JO: "اردن", EG: "مصر", PK: "پاکستان", IN: "هند",
    MY: "مالزی", ID: "اندونزی", TH: "تایلند", SG: "سنگاپور", JP: "ژاپن", KR: "کره جنوبی", NZ: "نیوزیلند", BR: "برزیل", MX: "مکزیک", ZA: "آفریقای جنوبی",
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

  const LEVELS = { intern: "کارآموز", junior: "تازه‌کار", mid: "میان‌رده", senior: "ارشد", lead: "سرپرست و مدیر" };
  const LEVEL_WORDS = { intern: "intern", junior: "junior", mid: "mid-level", senior: "senior", lead: "lead" };

  function buildConfig({ name, titles, skills, levels = [], wwr = WWR_ALL, country = "", relocation = false, contractOnly = false }) {
    const terms = titles.map(t => t.toLowerCase());
    const top = titles.slice(0, 3);
    const early = levels.length > 0 && levels.every(l => l !== "senior" && l !== "lead");
    const boost = { "part-time": 8, "contract": 5, "remote-first": 8, "async": 5 };
    for (const level of levels) boost[LEVEL_WORDS[level]] = 15;
    terms.forEach(t => { boost[t] = 20; });
    const queries = { "1": top.map(t => `${t} remote`) };
    if (levels.length === 1) queries["3"] = top.map(t => `${LEVEL_WORDS[levels[0]]} ${t} remote`);
    const config = {
      name: name || titles[0],
      skills: skills.map(s => s.toLowerCase()),
      title_keywords: terms,
      boost_keywords: boost,
      blacklist_keywords: [
        "us residents only", "must reside in us", "must be located in us",
        "must be based in the us", "must be authorized to work in the us",
        "native english speaker only",
      ].concat(early ? ["10+ years", "8+ years", "7+ years"] : []),
      jsearch_queries: queries,
      remotive_queries: [{ search: terms[0] }],
      jobicy_queries: terms.slice(0, 3).map(tag => ({ tag, count: 20 })),
      wwr_categories: wwr,
      himalayas_queries: terms.slice(0, 3),
      adzuna_queries: terms.slice(0, 3),
      country,
      relocation,
      contract_only: contractOnly,
      levels,
      title_penalties: {},
      findwork_search: terms[0],
      arbeitnow_terms: terms,
      findwork_terms: terms,
      cover_letter_prompt:
        "Write a professional, concise cover letter for the '{title}' position at '{company}'.\n" +
        `My skills: ${skills.join(", ") || titles.join(", ")}.\n\nJob link: {url}\n\n` +
        "Keep it under 250 words, be targeted to the job requirements, and end with a call to action.",
    };
    return config;
  }

  const api = { LEVELS, GROUPS, combine, PRESETS, COUNTRIES, splitList, buildConfig };
  if (typeof module !== "undefined") module.exports = api;
  else root.ConfigBuilder = api;
})(this);
