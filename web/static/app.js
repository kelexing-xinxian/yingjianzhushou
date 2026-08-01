(() => {
  const USER_ID = "web_user";
  const ICO_CHAT = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22c5.523 0 10-4.477 10-10S17.523 2 12 2 2 6.477 2 12c0 1.6.4 3.1 1.1 4.4L2 22l5.6-1.1C9 21.6 10.4 22 12 22z"/></svg>`;
  const ICO_SEND = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4 20-7z"/></svg>`;
  const ICO_IMAGE = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="M21 15l-4.2-4.2a2 2 0 0 0-2.8 0L6 19"/></svg>`;
  const ICO_COPY = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
  const ICO_REGEN = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 0 1-15.2 6.5"/><path d="M3 12A9 9 0 0 1 18.2 5.5"/><path d="M18 2v4h4M6 22v-4H2"/></svg>`;
  const ICO_VOLUME = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H3v6h3l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>`;
  const ICO_PAUSE = `<svg class="ico-pause" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="6" y="5" width="4.5" height="14" rx="1.5" fill="currentColor"/><rect x="13.5" y="5" width="4.5" height="14" rx="1.5" fill="currentColor"/></svg>`;
  const HERO_MARK = `
    <svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <defs>
        <linearGradient id="hg1" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#7dd3fc"/>
          <stop offset="45%" stop-color="#0ea5e9"/>
          <stop offset="100%" stop-color="#0369a1"/>
        </linearGradient>
        <linearGradient id="hg2" x1="1" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#ccfbf1" stop-opacity=".92"/>
          <stop offset="100%" stop-color="#2dd4bf" stop-opacity=".4"/>
        </linearGradient>
        <radialGradient id="hg3" cx=".5" cy=".5" r=".5">
          <stop offset="0%" stop-color="#14b8a6" stop-opacity=".22"/>
          <stop offset="100%" stop-color="#5eead4" stop-opacity="0"/>
        </radialGradient>
        <filter id="hglow">
          <feGaussianBlur stdDeviation="2.5" result="blur"/>
          <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
      </defs>
      <circle cx="60" cy="60" r="52" fill="url(#hg3)"/>
      <path d="M60 8 L112 60 L60 112 L8 60 Z" fill="url(#hg1)" opacity=".94" filter="url(#hglow)"/>
      <path d="M60 28 L88 60 L60 92 L32 60 Z" fill="url(#hg2)"/>
      <circle cx="60" cy="60" r="7.5" fill="#fff" opacity=".95"/>
      <circle cx="60" cy="46" r="2" fill="#5eead4" opacity=".75"/>
      <circle cx="70" cy="66" r="1.6" fill="#38bdf8" opacity=".55"/>
      <circle cx="52" cy="70" r="1.3" fill="#2dd4bf" opacity=".5"/>
      <circle cx="68" cy="50" r="1" fill="#7dd3fc" opacity=".45"/>
    </svg>`;

  const state = {
    view: "chat",
    category: "all",
    sort: "latest",
    page: 1,
    kbMeta: null,
    sessions: [],
    activeSession: null,
    severity: "指南",
    pendingFiles: [],
    flowTimer: null,
    kbSearchBusy: false,
    kbSearchReq: 0,
    kbSearchMode: "keyword",
    chatBusy: false,
    chatAbort: null,
    streamCancelled: false,
    streamPlayer: null,
    chatDraft: "",
    pendingChatFiles: [],
    outputModes: ["text"],
    mediaPolls: {},
    speech: {
      key: "",
      audio: null,
      mode: "",
      status: "idle",
      button: null,
      label: null,
    },
  };

  const CAT_SVG = {
    all: `<svg viewBox="0 0 24 24" fill="none"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M9 7h6M9 11h4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>`,
    t2: `<svg viewBox="0 0 24 24" fill="none"><rect x="6" y="2" width="12" height="17" rx="3" stroke="currentColor" stroke-width="1.8"/><path d="M8 22h8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M12 19v3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><circle cx="12" cy="8" r="2" stroke="currentColor" stroke-width="1.6"/></svg>`,
    pack: `<svg viewBox="0 0 24 24" fill="none"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M3.3 7L12 12l8.7-5M12 22V12" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
    doc: `<svg viewBox="0 0 24 24" fill="none"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M14 2v6h6M8 13h8M8 17h5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
  };
  const HOT_SVG = {
    calendar: `<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="4" width="18" height="18" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="M16 2v4M8 2v4M3 10h18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
    shelf: `<svg viewBox="0 0 24 24" fill="none"><path d="M4 19V5a1 1 0 0 1 1-1h4v15H5a1 1 0 0 1-1-1zM10 4h4v15h-4zM14 8h5a1 1 0 0 1 1 1v10h-6z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>`,
    mail: `<svg viewBox="0 0 24 24" fill="none"><rect x="2" y="4" width="20" height="16" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="M22 7l-10 7L2 7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    power: `<svg viewBox="0 0 24 24" fill="none"><path d="M12 2v10" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
    pen: `<svg viewBox="0 0 24 24" fill="none"><path d="M12 20h9" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4 12.5-12.5z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    settings: `<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="1.8"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a1.92 1.92 0 0 1-2.7 2.72l-.08-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09a1.65 1.65 0 0 0-1.08-1.51 1.65 1.65 0 0 0-1.82.33l-.08.06a1.92 1.92 0 0 1-2.72-2.7l.06-.08a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09a1.65 1.65 0 0 0 1.51-1.08 1.65 1.65 0 0 0-.33-1.82l-.06-.08a1.92 1.92 0 0 1 2.7-2.72l.08.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1.08 1.51 1.65 1.65 0 0 0 1.82-.33l.08-.06a1.92 1.92 0 0 1 2.72 2.7l-.06.08a1.65 1.65 0 0 0-.33 1.82V9c.26.54.89.91 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1.08z" stroke="currentColor" stroke-width="1.8"/></svg>`,
    compare: `<svg viewBox="0 0 24 24" fill="none"><path d="M8 6h13M8 12h13M8 18h13" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><circle cx="4" cy="6" r="1.5" fill="currentColor"/><circle cx="4" cy="12" r="1.5" fill="currentColor"/><circle cx="4" cy="18" r="1.5" fill="currentColor"/></svg>`,
    review: `<svg viewBox="0 0 24 24" fill="none"><path d="M12 2l2.9 6.9L22 10.2l-5 4.9 1.2 7L12 18.8 5.8 22l1.2-7-5-4.9 7.1-1.3L12 2z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>`,
    rival: `<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.8"/><path d="M8 12h8M12 8v8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
    cpu: `<svg viewBox="0 0 24 24" fill="none"><rect x="8" y="8" width="8" height="8" rx="1.8" stroke="currentColor" stroke-width="1.75"/><path d="M10 4.5v2M14 4.5v2M10 17.5v2M14 17.5v2M4.5 10h2M4.5 14h2M17.5 10h2M17.5 14h2" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"/></svg>`,
    chip: `<svg viewBox="0 0 24 24" fill="none"><rect x="8" y="8" width="8" height="8" rx="1.8" stroke="currentColor" stroke-width="1.75"/><path d="M10 4.5v2M14 4.5v2M10 17.5v2M14 17.5v2M4.5 10h2M4.5 14h2M17.5 10h2M17.5 14h2" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"/></svg>`,
    guide: `<svg viewBox="0 0 24 24" fill="none"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    note: `<svg viewBox="0 0 24 24" fill="none"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M14 2v6h6M8 13h8M8 17h5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
    fix: `<svg viewBox="0 0 24 24" fill="none"><path d="M14.7 6.3a4 4 0 0 0-5.6 5.6L3 18v3h3l6.1-6.1a4 4 0 0 0 5.6-5.6l-2.8 2.8-2.2-2.2 2.8-2.8z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    spark: `<svg viewBox="0 0 24 24" fill="none"><path d="M12 3v4M12 17v4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M3 12h4M17 12h4M5.6 18.4l2.8-2.8M15.6 8.4l2.8-2.8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
    flame: `<svg viewBox="0 0 24 24" fill="none"><path d="M12 3c2 3 1 5 1 7a3 3 0 0 1-6 0c0-2 2-4 3-6 1 2 2 3 2 5a2 2 0 0 0 4 0c0-2-1-4-4-6z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  };

  const $ = (sel) => document.querySelector(sel);
  const midbar = $("#midbar");
  const content = $("#content");
  const crumb = $("#crumb");
  const drawer = $("#drawer");

  function catIconHtml(key) {
    const k = CAT_SVG[key] ? key : "doc";
    return `<span class="cat-ico ${k}">${CAT_SVG[k]}</span>`;
  }
  function hotIconHtml(key) {
    // "chip" 与快捷标签 .chip 类名冲突，统一映射为 cpu
    const raw = key === "chip" ? "cpu" : key;
    const k = HOT_SVG[raw] ? raw : "spark";
    return `<span class="hot-ico ${k}">${HOT_SVG[k]}</span>`;
  }

  function markTitleWords(summary, title) {
    let html = esc(summary || "");
    const words = String(title || "")
      .split(/[\s/·|:>：]+/)
      .map((w) => w.trim())
      .filter((w) => w.length >= 2)
      .slice(0, 4);
    words.forEach((w) => {
      const re = new RegExp(w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "g");
      html = html.replace(re, `<mark>${esc(w)}</mark>`);
    });
    return html;
  }

  /** 详情正文预处理：去 HTML / Markdown 标记，保留段落结构 */
  function prepareDrawerText(raw) {
    let s = String(raw ?? "");
    s = s.replace(/<\/?(br|p|div|tr|li|h[1-6])[^>]*>/gi, "\n");
    s = s.replace(/<\/?(table|thead|tbody|tfoot|td|th|span|ul|ol|img|a|strong|em|b|i)[^>]*>/gi, " ");
    s = s.replace(/&nbsp;/gi, " ");
    s = s.replace(/\r\n?/g, "\n");
    // 去掉 Markdown 标题/加粗/引用等残留符号
    s = s.replace(/^#{1,6}\s+/gm, "");
    s = s.replace(/\*\*([^*]+)\*\*/g, "$1");
    s = s.replace(/\*([^*\n]+)\*/g, "$1");
    s = s.replace(/`([^`]+)`/g, "$1");
    s = s.replace(/^>\s?/gm, "");
    s = s.replace(/^[-=*]{3,}\s*$/gm, "");
    s = s.replace(/[ \t]+\n/g, "\n");
    s = s.replace(/\n{3,}/g, "\n\n");
    // 去掉行尾多余项目符号
    s = s.replace(/[•●·]\s*$/gm, "");
    // 子弹挤在一行时：按 • / 编号切开
    if ((s.match(/\n/g) || []).length < 2) {
      s = s
        .replace(/\s*[•●·]\s*/g, "\n• ")
        .replace(/(?<=[。；!！?？])\s*(?=\d{1,2}[\.、．])/g, "\n")
        .replace(/([^\n])\s+(\d{1,2}[\.、．]\s*[一-鿿A-Za-z])/g, "$1\n$2");
    } else {
      s = s.replace(/[•●]/g, "•");
    }
    return s.trim();
  }

  function isMetaFootLine(line) {
    const t = String(line || "").trim().replace(/^[•●·\-]\s*/, "");
    if (!t) return false;
    if (/^https?:\/\//i.test(t)) return true;
    if (/^(数据来源|来源|原文链接|参考链接|参考资料|生成日期|更新日期|整理日期|发布日期)/.test(t)) {
      return true;
    }
    if (/^本文档基于/.test(t) || /^以上内容仅供/.test(t) || /^免责声明/.test(t)) {
      return true;
    }
    if (/xunfei\.cn|goodsId=|forum\.php/i.test(t)) return true;
    return false;
  }

  function normalizeFileKey(name) {
    const base = String(name || "").trim().toLowerCase();
    return base.replace(/^[0-9a-f]{8}_/, "");
  }

  function highlightSpecs(html) {
    // 已是转义后的文本，再包 chip；避免改坏标签
    return html
      .replace(
        /(\d+(?:\.\d+)?)(核|T|g|mm|cm|GB|TB|MB|mAh|Wh|W|Hz|%)(?=[^\d]|$)/g,
        '<span class="spec-chip"><b>$1</b>$2</span>'
      )
      .replace(
        /(\d+(?:\.\d+)?)\s*(核|维|万|亿|g|G|kg|mm|cm|寸|英寸|GB|TB|MB|mAh|Wh|W|Hz|小时|分钟|秒|年|%|℃)/g,
        '<span class="spec-chip"><b>$1</b>$2</span>'
      )
      .replace(/(×\s*\d+)/g, '<span class="spec-chip">$1</span>')
      .replace(
        /(7天无理由|官方正品|节假日不休|4000-\d{3}-\d{3})/g,
        '<span class="spec-em">$1</span>'
      );
  }

  function formatInlinePoint(line) {
    let t = String(line || "").trim().replace(/^[•●·\-]\s*/, "");
    t = t.replace(/[•●·]\s*$/, "").trim();
    if (!t) return "";
    // 键值：标题：内容
    const kv = t.match(/^(.{2,24}?)[:：]\s*(.*)$/);
    if (kv) {
      const val = (kv[2] || "").trim().replace(/[•●·]\s*$/, "");
      if (!val) {
        return `<li class="pt-group"><span class="pt-k">${esc(kv[1])}</span></li>`;
      }
      // 电话 / 权益类高亮
      return `<li class="pt-kv"><span class="pt-k">${esc(kv[1])}</span><span class="pt-v">${highlightSpecs(
        esc(val)
      )}</span></li>`;
    }
    return `<li>${highlightSpecs(esc(t))}</li>`;
  }

  function parseSectionBlock(block) {
    const text = block.trim();
    if (!text) return null;

    // 编号章节：4. 强劲硬件性能 …
    const num = text.match(/^(\d{1,2})[\.、．]\s*(.+)$/s);
    if (num) {
      const rest = num[2].trim();
      let title = rest;
      let body = "";

      const titleBeforeKv = rest.match(
        /^([一-鿿A-Za-z0-9（）()\-—_·]{2,28}?)\s+(?=[一-鿿A-Za-z0-9]{1,16}[:：])/
      );
      const titleBeforeBullet = rest.match(/^(.{2,36}?)\s*[•●]/);
      const titleProduct = rest.match(
        /^([A-Za-z][\w\-]*(?:\s*[一-鿿A-Za-z0-9\-—]+){0,6})\s+(?=[一-鿿]{2,16}[:：])/
      );

      if (titleBeforeKv) {
        title = titleBeforeKv[1].trim();
        body = rest.slice(titleBeforeKv[0].length).trim();
      } else if (titleProduct) {
        title = titleProduct[1].trim();
        body = rest.slice(titleProduct[0].length).trim();
      } else if (titleBeforeBullet && titleBeforeBullet[1].length <= 36) {
        title = titleBeforeBullet[1].trim();
        body = rest.slice(titleBeforeBullet[0].length).replace(/^[•●\s]+/, "").trim();
      } else if (rest.length > 28) {
        const m2 = rest.match(/^(.{2,22}?)([。！？\s].+)$/);
        if (m2) {
          title = m2[1].trim();
          body = m2[2].trim();
        }
      }

      const bullets = body
        ? body.split(/\n|[•●]/).map((x) => x.trim()).filter(Boolean)
        : [];
      return { kind: "section", no: num[1], title, bullets, tone: "default" };
    }

    const pack = text.match(/^(包装清单|附件清单|注意事项|温馨提示|产品参数|核心卖点)\s*([\s\S]*)$/);
    if (pack) {
      const bullets = (pack[2] || "")
        .split(/\n|[•●]/)
        .map((x) => x.trim())
        .filter(Boolean);
      if (bullets.length || pack[1]) {
        return {
          kind: "section",
          no: "",
          title: pack[1],
          bullets: bullets.length ? bullets : [],
          tone: "pack",
        };
      }
    }

    const head = text.match(/^([一-鿿A-Za-z0-9]{2,16})\s+([\s\S]+)$/);
    if (head && /[•●]/.test(text) && head[1].length <= 12) {
      const bullets = (head[2] + "")
        .split(/\n|[•●]/)
        .map((x) => x.trim())
        .filter(Boolean);
      if (bullets.length) {
        return { kind: "section", no: "", title: head[1], bullets, tone: "default" };
      }
    }

    const lines = text.split(/\n|[•●]/).map((x) => x.trim()).filter(Boolean);
    if (lines.length > 1) {
      return { kind: "section", no: "", title: "", bullets: lines, tone: "default" };
    }
    return { kind: "para", text };
  }

  function formatDrawerHtml(text, cardTitle) {
    const prepared = prepareDrawerText(text);
    if (!prepared) return `<p class="drawer-empty">暂无正文</p>`;

    const titleNorm = String(cardTitle || "")
      .replace(/[#*_`]/g, "")
      .replace(/\s+/g, "")
      .trim();

    // 先按行拆分，抽离页脚元信息（来源/日期等），主内容不再与其混排
    const rawLines = prepared.split(/\n+/).map((l) => l.trim()).filter(Boolean);
    const mainLines = [];
    const metaLines = [];
    rawLines.forEach((line) => {
      const plain = line.replace(/^[•●·\-]\s*/, "").replace(/[•●·]\s*$/, "").trim();
      const plainNorm = plain.replace(/\s+/g, "");
      // 与卡片标题重复的孤行标题（如「售后服务」）不重复展示
      if (titleNorm && plainNorm === titleNorm && plain.length <= 24) {
        return;
      }
      if (isMetaFootLine(plain)) {
        metaLines.push(plain);
      } else {
        mainLines.push(line);
      }
    });

    const mainText = mainLines.join("\n\n");
    let blocks = mainText
      ? mainText
          .split(/\n\s*\n+/)
          .map((b) => b.trim())
          .filter(Boolean)
      : [];
    if (blocks.length === 1) {
      const one = blocks[0];
      // 同段多条「键：值」拆开作为要点
      if ((one.match(/[：:]/g) || []).length >= 2 && /[•●]/.test(one + "•")) {
        blocks = one
          .split(/[•●]/)
          .map((x) => x.trim())
          .filter(Boolean);
        // 合并成一个 section 用 bullets
        const sec = { kind: "section", no: "", title: "核心要点", bullets: blocks, tone: "focus" };
        return renderDrawerParts([sec], metaLines);
      }
      blocks = one
        .split(/(?=\n?\d{1,2}[\.、．]\s)/)
        .map((b) => b.trim())
        .filter(Boolean);
    }

    // 若全是短键值行，归并为一张「要点」卡片突出展示
    if (
      blocks &&
      blocks.length >= 2 &&
      blocks.every((b) => /^.{2,16}[：:]/.test(b) || /^[•●]/.test(b))
    ) {
      const bullets = blocks.map((b) => b.replace(/^[•●·]\s*/, "").trim());
      return renderDrawerParts(
        [{ kind: "section", no: "", title: "核心要点", bullets, tone: "focus" }],
        metaLines
      );
    }

    const sections = (blocks || []).map(parseSectionBlock).filter(Boolean);
    if (!sections.length && !metaLines.length) {
      return `<p>${highlightSpecs(esc(prepared))}</p>`;
    }
    if (!sections.length) {
      return renderDrawerParts([], metaLines);
    }
    // 无编号、无标题的多 bullet → 提升为主要点区
    sections.forEach((sec) => {
      if (sec.kind === "section" && !sec.no && !sec.title && sec.bullets?.length) {
        sec.tone = "focus";
        sec.title = "核心要点";
      }
    });
    return renderDrawerParts(sections, metaLines);
  }

  function renderDrawerParts(sections, metaLines) {
    const html = sections
      .map((sec, idx) => {
        if (sec.kind === "para") {
          // 段落级若其实是键值，仍尝试拆开
          const maybeKv = String(sec.text || "").match(/^(.{2,16})[：:]\s*(.+)$/);
          if (maybeKv) {
            return `<section class="drawer-sec focus" style="--i:${idx}">
              <ul class="pt-list">${formatInlinePoint(sec.text)}</ul>
            </section>`;
          }
          return `<p class="drawer-para">${highlightSpecs(esc(sec.text))}</p>`;
        }
        const toneClass =
          sec.tone === "pack" ? " pack" : sec.tone === "focus" ? " focus" : "";
        const badge =
          sec.tone === "pack"
            ? `<span class="sec-no pack">附</span>`
            : sec.tone === "focus"
              ? `<span class="sec-no focus">要</span>`
              : sec.no
                ? `<span class="sec-no">${esc(sec.no)}</span>`
                : "";
        const head =
          sec.title || sec.no || sec.tone === "pack" || sec.tone === "focus"
            ? `<div class="sec-head">${badge}<h4>${esc(sec.title || "要点")}</h4></div>`
            : "";
        const list =
          sec.bullets && sec.bullets.length
            ? `<ul class="pt-list">${sec.bullets.map(formatInlinePoint).join("")}</ul>`
            : "";
        return `<section class="drawer-sec${toneClass}" style="--i:${idx}">${head}${list}</section>`;
      })
      .join("");

    const metaHtml = metaLines.length
      ? `<footer class="drawer-footnote">
          <div class="footnote-label">来源与说明</div>
          <ul>${metaLines
            .map((line) => {
              const kv = line.match(/^([^：:]{2,12})[：:]\s*(.+)$/);
              if (kv && /^https?:\/\//i.test(kv[2].trim())) {
                const url = kv[2].trim();
                return `<li><span class="fn-k">${esc(kv[1])}</span><a class="fn-link" href="${esc(
                  url
                )}" target="_blank" rel="noopener noreferrer">${esc(url)}</a></li>`;
              }
              if (/^https?:\/\//i.test(line)) {
                return `<li><a class="fn-link" href="${esc(line)}" target="_blank" rel="noopener noreferrer">${esc(
                  line
                )}</a></li>`;
              }
              if (kv) {
                return `<li><span class="fn-k">${esc(kv[1])}</span><span class="fn-v">${esc(
                  kv[2]
                )}</span></li>`;
              }
              return `<li class="fn-note">${esc(line)}</li>`;
            })
            .join("")}</ul>
        </footer>`
      : "";

    return `<div class="drawer-article">${html || ""}${metaHtml}</div>`;
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, opts);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  /** 清洗 HTML / 多余空白，避免 MinerU 表格标签裸露 */
  function cleanText(raw, opts = {}) {
    let s = String(raw ?? "");
    s = s.replace(/```[\s\S]*?```/g, (m) => m.replace(/</g, "&lt;"));
    s = s.replace(/<\/?(table|thead|tbody|tfoot|tr|td|th|p|div|span|br|ul|ol|li|h[1-6]|img|a|strong|em|b|i)[^>]*>/gi, " ");
    s = s.replace(/&nbsp;/gi, " ");
    s = s.replace(/&lt;\/?(table|thead|tbody|tr|td|th|p)[^&]*&gt;/gi, " ");
    if (opts.keepNewlines) {
      s = s.replace(/[^\S\n]+/g, " ");
      s = s.replace(/\n{3,}/g, "\n\n").trim();
    } else {
      s = s.replace(/\s+/g, " ").trim();
    }
    return s;
  }

  function setBadge(n) {
    const el = $("#chatBadge");
    if (!el) return;
    const prev = parseInt(el.textContent || "0", 10);
    el.textContent = String(n);
    el.dataset.count = String(n);
    if (n !== prev) {
      el.classList.remove("bounce");
      void el.offsetWidth;
      el.classList.add("bounce");
    }
  }

  function tickClock() {
    const el = $("#clockChip");
    if (!el) return;
    const d = new Date();
    const pad = (x) => String(x).padStart(2, "0");
    el.textContent = `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  /* ── 粒子系统（按模块取色） ── */
  function particlePalette() {
    const map = {
      chat: ["#38bdf8", "#0ea5e9", "#7dd3fc", "#14b8a6", "#5eead4"],
      kb: ["#14b8a6", "#2dd4bf", "#5eead4", "#0ea5e9", "#99f6e4"],
      devices: ["#60a5fa", "#3b82f6", "#93c5fd", "#2563eb", "#bfdbfe"],
      settings: ["#94a3b8", "#64748b", "#cbd5e1", "#f59e0b", "#fbbf24"],
    };
    return map[state.view] || map.chat;
  }

  function spawnParticles(container, count = 10) {
    if (!container) return;
    container.querySelector(".particles-layer")?.remove();
    const layer = document.createElement("div");
    layer.className = "particles-layer";
    layer.setAttribute("aria-hidden", "true");
    const colors = particlePalette();
    for (let i = 0; i < count; i++) {
      const dot = document.createElement("div");
      dot.className = "particle";
      const size = Math.random() * 5 + 2;
      dot.style.cssText = `
        --drift-dur: ${Math.random() * 7 + 6}s;
        --drift-delay: ${Math.random() * 4}s;
        --dx1: ${(Math.random() - 0.5) * 90}px;
        --dy1: ${(Math.random() - 0.5) * 80 - 24}px;
        --dx2: ${(Math.random() - 0.5) * 70}px;
        --dy2: ${(Math.random() - 0.5) * 70 - 50}px;
        --dx3: ${(Math.random() - 0.5) * 110}px;
        --dy3: ${(Math.random() - 0.5) * 110 - 90}px;
        --p-opacity: ${Math.random() * 0.35 + 0.35};
        width:${size}px; height:${size}px;
        background:${colors[Math.floor(Math.random() * colors.length)]};
        left:${Math.random() * 82 + 8}%;
        top:${Math.random() * 72 + 12}%;
      `;
      layer.appendChild(dot);
    }
    container.style.position = "relative";
    container.appendChild(layer);
  }

  function bindCardTilt(root = document) {
    if (!window.matchMedia("(prefers-reduced-motion: no-preference)").matches) return;
    root.querySelectorAll(".card-tilt, .device-card-3d").forEach((wrapper) => {
      if (wrapper.dataset.tiltBound) return;
      wrapper.dataset.tiltBound = "1";
      const card = wrapper.querySelector(".card, .device-card") || wrapper;
      wrapper.addEventListener("mousemove", (e) => {
        const rect = wrapper.getBoundingClientRect();
        const x = (e.clientX - rect.left) / rect.width;
        const y = (e.clientY - rect.top) / rect.height;
        card.style.setProperty("--rot-y", `${(x - 0.5) * 10}deg`);
        card.style.setProperty("--rot-x", `${(0.5 - y) * 8}deg`);
      });
      wrapper.addEventListener("mouseleave", () => {
        card.style.setProperty("--rot-x", "0deg");
        card.style.setProperty("--rot-y", "0deg");
      });
    });
  }

  function setContrast(on) {
    document.documentElement.dataset.contrast = on ? "on" : "off";
    const btn = $("#btnContrast");
    if (btn) btn.setAttribute("aria-pressed", on ? "true" : "false");
    try {
      localStorage.setItem("spark_contrast", on ? "1" : "0");
    } catch (_) {}
  }

  function setView(view) {
    const prev = state.view;
    state.view = view;
    const mainEl = document.querySelector(".main");
    if (mainEl) mainEl.dataset.view = view;
    const appEl = document.querySelector(".app");
    if (appEl) appEl.dataset.view = view;

    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
    const titles = {
      chat: `智能助手 <span>/</span> 办公本问答`,
      kb: `知识库 <span>/</span> 知识园地`,
      devices: `硬件设备 <span>/</span> 产品档案`,
      settings: `系统设置 <span>/</span> 流水线参数`,
    };
    crumb.innerHTML = titles[view] || view;

    if (prev !== view && content.children.length) {
      content.classList.add("crossfade-out");
      setTimeout(() => {
        renderMid();
        renderMain();
        content.classList.remove("crossfade-out");
        content.classList.add("crossfade-in");
        setTimeout(() => content.classList.remove("crossfade-in"), 280);
      }, 180);
    } else {
      renderMid();
      renderMain();
    }
  }

  function renderMid() {
    if (state.view === "chat") {
      midbar.innerHTML = `
        <div class="mid-title">
          <span>会话列表</span>
          <button class="mid-add" id="btnNewChat" title="新对话" type="button">+</button>
        </div>
        <button class="btn block new-chat" id="btnNewChat2" type="button">
          <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>
          新对话
        </button>
        <div class="mid-list" id="sessionList"></div>
      `;
      const newChat = () => {
        createSession("新会话");
        setBadge(0);
        renderMid();
        renderMain();
      };
      $("#btnNewChat").onclick = newChat;
      $("#btnNewChat2").onclick = newChat;
      const list = $("#sessionList");
      if (!state.sessions.length) {
        list.innerHTML = `<div class="empty">暂无会话<br/><span style="font-size:11px;color:var(--text-muted)">点击「新对话」开始</span></div>`;
      } else {
        list.innerHTML = state.sessions
          .map(
            (s) => `
          <div class="session-item ${state.activeSession?.id === s.id ? "active" : ""}" data-id="${esc(s.id)}">
            <div class="session-ico">${ICO_CHAT}</div>
            <div class="session-body">
              <div class="session-title" title="${esc(s.title)}">${esc(s.title)}</div>
              <div class="session-meta">${esc(s.meta || `${s.count || 0} 条消息`)}</div>
            </div>
            <button class="session-del" type="button" data-del="${esc(s.id)}" title="删除会话" aria-label="删除会话">
              <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>
            </button>
          </div>`
          )
          .join("");
        list.querySelectorAll(".session-item").forEach((el) => {
          el.onclick = () => {
            switchSession(el.dataset.id);
            setBadge(sessionMessages().filter((m) => m.role === "user").length);
            renderMid();
            renderMain();
          };
        });
        list.querySelectorAll(".session-del").forEach((btn) => {
          btn.onclick = (e) => {
            e.stopPropagation();
            const id = btn.dataset.del;
            if (!id) return;
            if (!confirm("确定删除该对话？")) return;
            deleteSession(id);
            renderMid();
            renderMain();
          };
        });
      }
      return;
    }

    if (state.view === "kb") {
      const cats = state.kbMeta?.categories || [];
      midbar.innerHTML = `
        <div class="mid-title"><span>知识分类</span><span class="mid-count">${state.kbMeta?.total ?? 0}</span></div>
        <div class="mid-list" id="catList"></div>
        <div class="mid-title" style="margin-top:20px"><span>热门章节</span></div>
        <div class="mid-list" id="subList"></div>
      `;
      $("#catList").innerHTML = cats
        .map(
          (c) => `
        <button class="mid-item ${state.category === c.id ? "active" : ""}" data-id="${esc(c.id)}" type="button">
          ${catIconHtml(c.icon || "doc")}
          <span class="mid-text">${esc(c.name)}</span>
          <span class="cnt">${c.count}</span>
        </button>`
        )
        .join("");
      $("#catList").querySelectorAll(".mid-item").forEach((el) => {
        el.onclick = () => {
          state.category = el.dataset.id;
          state.page = 1;
          renderMid();
          renderMain();
        };
      });
      const subs = state.kbMeta?.hot_subs || [];
      $("#subList").innerHTML = subs
        .map(
          (s) => `
        <button class="mid-item" data-q="${esc(s.name)}" title="${esc(s.name)}" type="button">
          ${hotIconHtml(s.icon || "spark")}
          <span class="mid-text">${esc(s.name)}</span>
          <span class="cnt">${s.count}</span>
        </button>`
        )
        .join("");
      $("#subList").querySelectorAll(".mid-item").forEach((el) => {
        el.onclick = () => {
          const input = $("#kbQ");
          if (input) {
            input.value = el.dataset.q;
            state.page = 1;
            state.kbSearchMode = "keyword";
            beginKbSearch("关键词匹配中…");
            loadArticles({ mode: "keyword", showLoading: false }).finally(() => setKbSearchBusy(false));
          } else {
            state._pendingQ = el.dataset.q;
            renderMain();
          }
        };
      });
      return;
    }

    if (state.view === "devices") {
      midbar.innerHTML = `
        <div class="mid-title"><span>设备目录</span></div>
        <div class="mid-list">
          <div class="mid-item active">${hotIconHtml("cpu")}<span class="mid-text">全部在册设备</span></div>
          <div class="mid-item">${hotIconHtml("guide")}<span class="mid-text">已关联手册</span></div>
          <div class="mid-item">${hotIconHtml("compare")}<span class="mid-text">规格对比</span></div>
        </div>
      `;
      return;
    }

    midbar.innerHTML = `
      <div class="mid-title"><span>设置分组</span></div>
      <div class="mid-list">
        <div class="mid-item active"><span>流水线参数</span></div>
        <div class="mid-item"><span>向量与检索</span></div>
        <div class="mid-item"><span>我的笔记</span></div>
      </div>
    `;
  }

  function renderMain() {
    if (state.view === "chat") return renderChat();
    if (state.view === "kb") return renderKb();
    if (state.view === "devices") return renderDevices();
    return renderSettings();
  }

  function sessionMessages(session = state.activeSession) {
    if (!session) return [];
    if (!Array.isArray(session.messages)) session.messages = [];
    return session.messages;
  }

  function syncSessionMeta(session = state.activeSession) {
    if (!session) return;
    const list = sessionMessages(session);
    const count = list.filter((m) => m.role === "user").length;
    session.count = count;
    session.meta = `${count} 条消息`;
    if (count && (!session.title || session.title === "新会话" || session.title === "新对话")) {
      const first = list.find((m) => m.role === "user");
      if (first) session.title = String(first.text || "").slice(0, 18);
    }
  }

  function createSession(title = "新会话") {
    const s = {
      id: "s-" + Date.now() + "-" + Math.random().toString(36).slice(2, 6),
      title,
      meta: "0 条消息",
      count: 0,
      messages: [],
      createdAt: Date.now(),
    };
    state.sessions.unshift(s);
    state.activeSession = s;
    return s;
  }

  function switchSession(id) {
    const next = state.sessions.find((x) => x.id === id);
    if (!next) return;
    state.activeSession = next;
    syncSessionMeta(next);
  }

  function deleteSession(id) {
    const idx = state.sessions.findIndex((x) => x.id === id);
    if (idx < 0) return;
    state.sessions.splice(idx, 1);
    if (state.activeSession?.id === id) {
      state.activeSession = state.sessions[0] || null;
    }
    setBadge(sessionMessages().filter((m) => m.role === "user").length);
  }

  function stripMdDecor(s) {
    return String(s || "")
      .replace(/^#{1,6}\s*/, "")
      .replace(/^\*\*|\*\*$/g, "")
      .replace(/^__|__$/g, "")
      .trim();
  }

  function inlineMd(s) {
    let t = esc(s);
    // 角括号菜单路径「WiFi设置」
    t = t.replace(/「([^」]{1,40})」/g, '<span class="ans-ui">「$1」</span>');
    // 证据/搜索引用
    t = t.replace(
      /\[(证据|搜索|来源)\s*(\d+)\]/g,
      '<span class="ans-cite" title="$1$2">[$1$2]</span>'
    );
    t = t.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    t = t.replace(/__(.+?)__/g, "<strong>$1</strong>");
    t = t.replace(/`([^`]+)`/g, "<code>$1</code>");
    return t;
  }

  function renderInlineTextLines(lines) {
    if (!lines.length) return "";
    // 全部（或几乎全部）为列表项 → 统一圆点列表
    const bulletLines = lines.filter((l) => /^[-•·*]\s+/.test(l) || /^\d+[.)、]\s+/.test(l));
    if (bulletLines.length && (bulletLines.length === lines.length || bulletLines.length >= lines.length - 1)) {
      return `<ul class="ans-list">${lines
        .map((l) => {
          const body = l.replace(/^[-•·*]\s+/, "").replace(/^\d+[.)、]\s+/, "");
          return `<li>${inlineMd(body)}</li>`;
        })
        .join("")}</ul>`;
    }
    // 含非列表行时：列表行仍用圆点，其他行作段落，避免露出原始 "-"
    if (bulletLines.length) {
      let html = "";
      let pending = [];
      const flushList = () => {
        if (!pending.length) return;
        html += `<ul class="ans-list">${pending
          .map((b) => `<li>${inlineMd(b)}</li>`)
          .join("")}</ul>`;
        pending = [];
      };
      for (const l of lines) {
        if (/^[-•·*]\s+/.test(l) || /^\d+[.)、]\s+/.test(l)) {
          pending.push(l.replace(/^[-•·*]\s+/, "").replace(/^\d+[.)、]\s+/, ""));
        } else {
          flushList();
          html += `<div class="ans-step-body">${inlineMd(l)}</div>`;
        }
      }
      flushList();
      return html;
    }
    return `<div class="ans-step-body">${lines.map((l) => inlineMd(l)).join("<br>")}</div>`;
  }

  function renderInlineBlock(text) {
    const lines = String(text || "")
      .split(/\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (!lines.length) return "";

    let html = "";
    let textBuf = [];
    const flushText = () => {
      if (!textBuf.length) return;
      html += renderInlineTextLines(textBuf);
      textBuf = [];
    };

    for (let i = 0; i < lines.length; i++) {
      const t = lines[i];
      const next = lines[i + 1] || "";
      if (isMarkdownTableRow(t) && (isMarkdownTableSeparator(next) || isMarkdownTableRow(next))) {
        flushText();
        const rows = [t];
        let j = i + 1;
        while (j < lines.length && (isMarkdownTableRow(lines[j]) || isMarkdownTableSeparator(lines[j]))) {
          rows.push(lines[j]);
          j += 1;
        }
        html += renderMarkdownTable(rows);
        i = j - 1;
        continue;
      }
      textBuf.push(t);
    }
    flushText();
    return html;
  }

  function isMarkdownTableRow(line) {
    const t = String(line || "").trim();
    if (!t || !t.includes("|")) return false;
    if (isMarkdownTableSeparator(t)) return true;
    const cells = splitTableRow(t);
    return cells.length >= 2 && cells.some(Boolean) && /^\|?[^|]+\|/.test(t);
  }

  function isMarkdownTableSeparator(line) {
    const cells = splitTableRow(line);
    return cells.length >= 2 && cells.every((c) => /^:?-{3,}:?$/.test(c.trim()));
  }

  function splitTableRow(line) {
    return String(line || "")
      .trim()
      .replace(/^\|/, "")
      .replace(/\|$/, "")
      .split("|")
      .map((c) => c.trim());
  }

  function renderMarkdownTable(rows) {
    if (!rows || rows.length < 2) return "";
    const normalized = rows.map(splitTableRow).filter((cells) => cells.length >= 2);
    if (normalized.length < 2) return "";
    const header = normalized[0];
    const bodyRows = normalized.slice(isMarkdownTableSeparator(rows[1]) ? 2 : 1);
    if (!header.length || !bodyRows.length) return "";
    const body = bodyRows
      .filter((cells) => cells.some((c) => c.trim()))
      .map((cells) => {
        return `<tr>${header
          .map((_, idx) => `<td>${inlineMd(cells[idx] || "")}</td>`)
          .join("")}</tr>`;
      })
      .join("");
    if (!body) return "";
    return `<div class="ans-table-wrap"><table class="ans-table"><thead><tr>${header
      .map((h) => `<th>${inlineMd(h)}</th>`)
      .join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function splitCalloutTitle(raw) {
    const t = stripMdDecor(String(raw || "")).replace(/^[-•·*]\s+/, "").trim();
    const m = t.match(
      /^(不确定说明|注意事项|温馨提示|主要依据来源|主要依据|依据来源|参考来源|依据章节|参考章节)\s*[：:．.\-]?\s*(.*)$/
    );
    if (!m) return null;
    const title = m[1] === "主要依据" ? "主要依据来源" : m[1];
    const rest = (m[2] || "").trim();
    const kind = /不确定|注意|提示/.test(title) ? "warn" : "source";
    return { title, rest, kind };
  }

  /** 将误并入步骤正文的「不确定说明 / 主要依据来源」拆成独立卡片 */
  function normalizeAnswerBlocks(blocks) {
    const out = [];
    for (const b of blocks) {
      if (b.type !== "step" && b.type !== "bullets") {
        // 规范化 callout 标题
        if (b.type === "callout") {
          const sp = splitCalloutTitle(b.title);
          if (sp) {
            const items = [...(b.items || [])];
            if (sp.rest && sp.rest !== "无" && !/^无$/.test(sp.rest)) items.unshift(sp.rest);
            else if (sp.rest === "无" || /^无$/.test(sp.rest)) {
              /* 无实质条目时仍保留卡片，用占位 */
              if (!items.length) items.push("暂无补充说明");
            }
            out.push({ type: "callout", kind: sp.kind, title: sp.title, items });
            continue;
          }
        }
        out.push(b);
        continue;
      }

      if (b.type === "bullets") {
        const items = b.items || [];
        let cur = [];
        let activeCallout = null;
        const flushCur = () => {
          if (cur.length) out.push({ type: "bullets", items: cur.slice() });
          cur = [];
        };
        const flushCallout = () => {
          if (!activeCallout) return;
          if (!activeCallout.items.length) {
            activeCallout.items.push(
              activeCallout.kind === "warn" ? "暂无补充说明" : "详见下方检索依据"
            );
          }
          out.push(activeCallout);
          activeCallout = null;
        };
        for (const it of items) {
          const plain = String(it || "").replace(/^[-•·*]\s+/, "").trim();
          const sp = splitCalloutTitle(plain);
          if (sp) {
            flushCur();
            flushCallout();
            activeCallout = {
              type: "callout",
              kind: sp.kind,
              title: sp.title,
              items: sp.rest && !/^无$/.test(sp.rest) ? [sp.rest] : [],
            };
          } else if (activeCallout) {
            activeCallout.items.push(plain);
          } else {
            cur.push(it);
          }
        }
        flushCur();
        flushCallout();
        continue;
      }

      // step：扫描 body 行，遇到 callout 标题则切断
      const lines = String(b.body || "")
        .split(/\n/)
        .map((l) => l.trim())
        .filter(Boolean);
      let bodyLines = [];
      let activeCallout = null;
      let emittedStep = false;

      const emitStepOnce = () => {
        if (emittedStep) return;
        out.push({
          type: "step",
          idx: b.idx,
          head: b.head,
          body: bodyLines.join("\n"),
        });
        bodyLines = [];
        emittedStep = true;
      };
      const flushCallout = () => {
        if (!activeCallout) return;
        if (!activeCallout.items.length) {
          activeCallout.items.push(
            activeCallout.kind === "warn" ? "暂无补充说明" : "详见下方检索依据"
          );
        }
        out.push(activeCallout);
        activeCallout = null;
      };

      for (const line of lines) {
        const plain = line.replace(/^[-•·*]\s+/, "");
        const sp = splitCalloutTitle(plain);
        if (sp) {
          emitStepOnce();
          flushCallout();
          activeCallout = {
            type: "callout",
            kind: sp.kind,
            title: sp.title,
            items: sp.rest && !/^无$/.test(sp.rest) ? [sp.rest] : [],
          };
          continue;
        }
        if (activeCallout) {
          activeCallout.items.push(plain.replace(/^[-•·*]\s+/, ""));
        } else {
          bodyLines.push(line);
        }
      }
      if (!emittedStep) {
        out.push({
          type: "step",
          idx: b.idx,
          head: b.head,
          body: bodyLines.join("\n"),
        });
      }
      flushCallout();
    }

    // 合并连续同名 callout；去掉空步骤
    const merged = [];
    for (const b of out) {
      if (b.type === "step" && !(b.body || "").trim()) continue;
      const prev = merged[merged.length - 1];
      if (
        b.type === "callout" &&
        prev &&
        prev.type === "callout" &&
        prev.title === b.title
      ) {
        prev.items = [...(prev.items || []), ...(b.items || [])];
        continue;
      }
      merged.push(b);
    }
    return merged;
  }

  /** 将 Markdown / 分点答案统一渲染为结构化 HTML（流式与终态共用） */
  function formatAnswerBody(raw, opts = {}) {
    let text = cleanText(raw || "", { keepNewlines: true });
    if (!text) {
      return opts.streaming
        ? `<div class="ans-body ans-streaming-body"><span class="stream-caret" aria-hidden="true"></span></div>`
        : `<div class="ans-body">（空回答）</div>`;
    }

    // 统一剥装饰性标题，避免「核心结论 / 导语」等与编号小节混排
    text = text
      .replace(/^\s*#{1,6}\s+/gm, "")
      .replace(/^\s*\*\*\s*(核心结论|导语|简要结论|结论)\s*\*\*\s*[：:．.]?\s*/gm, "")
      .replace(/^\s*(核心结论|导语|简要结论)\s*[：:．.]\s*/gm, "");

    // 流式：裁掉未闭合的粗体/标题尾巴，避免闪烁出半截 ** / ###
    if (opts.streaming) {
      text = text.replace(/\*\*[^*]*$/, (m) => m.replace(/\*\*/, ""));
      text = text.replace(/__[^_]*$/, (m) => m.replace(/__/, ""));
      text = text.replace(/`[^`]*$/, "");
      if (/^#{1,6}\s*[^\n]*$/.test(text.split(/\n/).pop() || "")) {
        // 保留进行中的标题行，后面按完整行解析
      }
    }

    // 抽取式结构：1. 【标题】
    const extractItems = [];
    const reExtract =
      /(\d+)\.\s*【([^】]*)】(?:（来源：([^）]*)）)?\s*([\s\S]*?)(?=(?:\d+\.\s*【)|$)/g;
    let m;
    while ((m = reExtract.exec(text)) !== null) {
      extractItems.push({
        idx: m[1],
        head: cleanText(m[2]),
        source: cleanText(m[3] || ""),
        body: cleanText(m[4], { keepNewlines: true }),
      });
    }
    if (extractItems.length >= 1) {
      const html = extractItems
        .map(
          (it) => `
        <section class="ans-step">
          <div class="ans-step-head"><span class="ans-idx">${esc(it.idx)}</span><span>${esc(
            it.head
          )}</span></div>
          ${renderInlineBlock(it.body)}
          ${it.source ? `<span class="src-tag">${esc(it.source)}</span>` : ""}
        </section>`
        )
        .join("");
      return html + (opts.streaming ? `<span class="stream-caret" aria-hidden="true"></span>` : "");
    }

    const lines = text.split(/\n/);
    const blocks = [];
    let paraBuf = [];
    let bulletBuf = [];
    let stepCounter = 0;

    const flushPara = () => {
      if (!paraBuf.length) return;
      blocks.push({ type: "para", text: paraBuf.join("\n").trim() });
      paraBuf = [];
    };
    const flushBullets = () => {
      if (!bulletBuf.length) return;
      blocks.push({ type: "bullets", items: bulletBuf.slice() });
      bulletBuf = [];
    };
    const flushAll = () => {
      flushBullets();
      flushPara();
    };

    for (let i = 0; i < lines.length; i++) {
      let t = lines[i].trim();
      if (!t) {
        flushAll();
        continue;
      }

      const nextLine = (lines[i + 1] || "").trim();
      if (isMarkdownTableRow(t) && (isMarkdownTableSeparator(nextLine) || isMarkdownTableRow(nextLine))) {
        flushAll();
        const rows = [t];
        let j = i + 1;
        while (
          j < lines.length &&
          (isMarkdownTableRow((lines[j] || "").trim()) || isMarkdownTableSeparator((lines[j] || "").trim()))
        ) {
          rows.push((lines[j] || "").trim());
          j += 1;
        }
        blocks.push({ type: "table", rows });
        i = j - 1;
        continue;
      }

      // Markdown 标题 ### / ####
      const hm = t.match(/^(#{1,6})\s+(.+)$/);
      if (hm) {
        flushAll();
        const level = hm[1].length;
        let title = stripMdDecor(hm[2]);
        const numbered = title.match(/^(\d+)[.、．)]\s*(.+)$/);
        const spTitle = splitCalloutTitle(title);
        if (spTitle) {
          blocks.push({
            type: "callout",
            kind: spTitle.kind,
            title: spTitle.title,
            items: spTitle.rest && !/^无$/.test(spTitle.rest) ? [spTitle.rest] : [],
          });
        } else if (numbered || level >= 4) {
          stepCounter += 1;
          const idx = numbered ? numbered[1] : String(stepCounter);
          const head = numbered ? numbered[2] : title;
          blocks.push({ type: "step", idx, head, body: "" });
        } else {
          blocks.push({ type: "title", text: title, level });
        }
        continue;
      }

      // 独立 callout 标题行 /「- 主要依据来源」列表头
      const spLine = splitCalloutTitle(t.replace(/^[-•·*]\s+/, ""));
      if (spLine) {
        flushAll();
        blocks.push({
          type: "callout",
          kind: spLine.kind,
          title: spLine.title,
          items: spLine.rest && !/^无$/.test(spLine.rest) ? [spLine.rest] : [],
        });
        continue;
      }

      // 1. **标题** / 1. 标题：内容
      const stepRe = /^(\d+)[.、．)]\s*(?:\*\*)?(.+?)(?:\*\*)?(?:[：:]\s*(.*))?$/;
      const sm = t.match(stepRe);
      if (sm && !/^[-•·*]/.test(t)) {
        // 避免把列表里的 "1. xxx" 误判：若上一块是 callout，当作条目
        const last = blocks[blocks.length - 1];
        if (last && last.type === "callout") {
          flushPara();
          last.items.push(sm[0].replace(/^\d+[.、．)]\s*/, ""));
          continue;
        }
        flushAll();
        blocks.push({
          type: "step",
          idx: sm[1],
          head: stripMdDecor(sm[2] || ""),
          body: (sm[3] || "").trim(),
        });
        continue;
      }

      // 无序列表
      if (/^[-•·*]\s+/.test(t)) {
        flushPara();
        const item = t.replace(/^[-•·*]\s+/, "");
        const last = blocks[blocks.length - 1];
        if (last && last.type === "callout") {
          last.items.push(item);
        } else if (last && last.type === "step") {
          last.body = (last.body ? last.body + "\n" : "") + "- " + item;
        } else {
          bulletBuf.push(item);
        }
        continue;
      }

      // 续写：并入 step / callout
      const last = blocks[blocks.length - 1];
      if (last && last.type === "step" && !bulletBuf.length && !paraBuf.length) {
        last.body = (last.body ? last.body + "\n" : "") + t;
        continue;
      }
      if (last && last.type === "callout" && !bulletBuf.length && !paraBuf.length) {
        last.items.push(t);
        continue;
      }
      flushBullets();
      paraBuf.push(t);
    }
    flushAll();

    const normalized = normalizeAnswerBlocks(blocks);
    const stepCount = normalized.filter((b) => b.type === "step").length;
    const hasStructure =
      stepCount >= 1 ||
      normalized.some(
        (b) => b.type === "title" || b.type === "callout" || b.type === "bullets" || b.type === "table"
      );

    let html = "";
    if (hasStructure) {
      html = normalized
        .map((b) => {
          if (b.type === "title") {
            return `<h3 class="ans-section-title">${inlineMd(b.text)}</h3>`;
          }
          if (b.type === "para") {
            return `<p class="ans-lead">${inlineMd(b.text).replace(/\n/g, "<br>")}</p>`;
          }
          if (b.type === "step") {
            return `<section class="ans-step">
              <div class="ans-step-head"><span class="ans-idx">${esc(b.idx)}</span><span>${inlineMd(
                b.head
              )}</span></div>
              ${renderInlineBlock(b.body)}
            </section>`;
          }
          if (b.type === "bullets") {
            return `<ul class="ans-list">${b.items
              .map((it) => `<li>${inlineMd(it)}</li>`)
              .join("")}</ul>`;
          }
          if (b.type === "callout") {
            const items = (b.items || []).length
              ? `<ul class="ans-list">${b.items.map((it) => `<li>${inlineMd(it)}</li>`).join("")}</ul>`
              : `<ul class="ans-list"><li>暂无补充说明</li></ul>`;
            return `<aside class="ans-callout ans-callout-${b.kind}">
              <div class="ans-callout-title">${esc(b.title)}</div>${items}
            </aside>`;
          }
          if (b.type === "table") {
            return renderMarkdownTable(b.rows);
          }
          return "";
        })
        .join("");
    } else {
      // 纯段落：仍做行级美化，去掉残留 # 标记
      const cleaned = text
        .split(/\n/)
        .map((l) => l.replace(/^#{1,6}\s+/, "").replace(/^[-•·*]\s+/, "• "))
        .join("\n");
      html = `<div class="ans-body">${inlineMd(cleaned).replace(/\n/g, "<br>")}</div>`;
    }

    if (opts.streaming) {
      html += `<span class="stream-caret" aria-hidden="true"></span>`;
    }
    return html;
  }

  function mergeThinkingSteps(a, b) {
    /** 合并网关步骤与业务链步骤，按 title 去重，保留完整思考链路。 */
    const out = [];
    const seen = new Set();
    for (const src of [a || [], b || []]) {
      for (const step of src) {
        if (!step) continue;
        const title = String(step.title || "").trim();
        const key = title || JSON.stringify(step.items || []).slice(0, 80);
        if (seen.has(key)) {
          // 同名步骤：保留 items 更完整的一侧
          const idx = out.findIndex((s) => String(s.title || "").trim() === title);
          if (idx >= 0) {
            const cur = out[idx].items || [];
            const neu = step.items || [];
            if (neu.length > cur.length) out[idx] = { ...out[idx], ...step, items: neu };
          }
          continue;
        }
        seen.add(key);
        out.push({
          title: step.title || "步骤",
          items: (step.items || []).slice(),
          done: !!step.done,
        });
      }
    }
    return out;
  }

  function renderThinking(thinking, retrieval, opts = {}) {
    const th = thinking || {};
    const steps = th.steps || [];
    const ret = retrieval || {};
    const streaming = !!opts.streaming || !!th.streaming;
    if (!steps.length && !ret.rewrite && ret.recall_lists == null && !streaming) return "";

    const summary =
      th.summary ||
      (streaming ? `思考中…（${th.elapsed_sec != null ? th.elapsed_sec : "0"} 秒）` : "思考过程");

    let metaBar = "";
    if (ret.rewrite || (ret.expansions || []).length || ret.recall_lists != null) {
      metaBar = `<div class="retrieval-meta think-meta-bar" data-role="meta">
        ${ret.rewrite ? `<div><b>Query 重写</b>：${esc(ret.rewrite)}</div>` : ""}
        ${(ret.expansions || []).length
          ? `<div><b>拓展查询</b>：${esc((ret.expansions || []).join(" · "))}</div>`
          : ""}
        ${
          ret.recall_lists != null
            ? `<div><b>通路</b>：召回 ${esc(String(ret.recall_lists))} 路 · 候选 ${esc(
                String(ret.candidate_count ?? "-")
              )}${ret.hyde_used ? " · HyDE✓" : ""}</div>`
            : ""
        }
      </div>`;
    }

    let body = "";
    if (steps.length) {
      body = steps
        .map((step, idx) => {
          const items = (step.items || [])
            .map(
              (it) =>
                `<div class="think-item"><span class="think-label">${esc(it.label || "")}</span>` +
                `<span class="think-text">${esc(it.text || "")}</span></div>`
            )
            .join("");
          const stateCls = step.done ? "is-done" : step.active ? "is-active" : "";
          return `<section class="think-step ${stateCls}">
            <h6><span class="think-idx">${idx + 1}</span>${esc(step.title || "步骤")}</h6>
            <div class="think-items">${items}</div>
          </section>`;
        })
        .join("");
    } else if (streaming) {
      body = `<div class="think-pending">正在展开思考链路…</div>`;
    }

    return `<details class="thinking-details ${streaming ? "is-streaming" : "is-done"}"${
      streaming || !opts.collapsed ? " open" : ""
    }>
      <summary>
        <span class="think-summary-ico ${streaming ? "pulse" : ""}" aria-hidden="true"></span>
        <span class="think-summary-text">${esc(summary)}</span>
      </summary>
      <div class="thinking-body">
        <div data-role="meta-slot">${metaBar}</div>
        <div data-role="steps">${body}</div>
      </div>
    </details>`;
  }

  function isMediaJobUrl(url) {
    return /^\/api\/media\/jobs\/[^/]+\/?$/i.test(String(url || ""));
  }

  function ensureImageLightbox() {
    let overlay = document.getElementById("imageLightbox");
    if (overlay) return overlay;
    overlay = document.createElement("div");
    overlay.id = "imageLightbox";
    overlay.className = "image-lightbox hidden";
    overlay.setAttribute("aria-hidden", "true");
    overlay.innerHTML = `
      <div class="image-lightbox-backdrop" data-lightbox-close="1"></div>
      <div class="image-lightbox-panel" role="dialog" aria-modal="true" aria-label="图片预览">
        <button type="button" class="image-lightbox-close" data-lightbox-close="1" aria-label="关闭预览">×</button>
        <img class="image-lightbox-img" alt="预览图片" />
        <p class="image-lightbox-caption"></p>
      </div>`;
    document.body.appendChild(overlay);
    overlay.addEventListener("click", (e) => {
      if (e.target?.dataset?.lightboxClose) closeImagePreview();
    });
    return overlay;
  }

  function openImagePreview(src, title) {
    const url = String(src || "").trim();
    if (!url) return;
    const overlay = ensureImageLightbox();
    const img = overlay.querySelector(".image-lightbox-img");
    const caption = overlay.querySelector(".image-lightbox-caption");
    img.src = url;
    img.alt = String(title || "预览图片");
    caption.textContent = String(title || "").trim();
    caption.style.display = caption.textContent ? "" : "none";
    overlay.classList.remove("hidden");
    overlay.setAttribute("aria-hidden", "false");
    document.body.classList.add("lightbox-open");
  }

  function closeImagePreview() {
    const overlay = document.getElementById("imageLightbox");
    if (!overlay || overlay.classList.contains("hidden")) return;
    const img = overlay.querySelector(".image-lightbox-img");
    overlay.classList.add("hidden");
    overlay.setAttribute("aria-hidden", "true");
    document.body.classList.remove("lightbox-open");
    if (img) img.removeAttribute("src");
  }

  function bindImagePreviewTriggers(root) {
    (root || document).querySelectorAll("[data-image-preview]").forEach((el) => {
      if (el.dataset.previewBound === "1") return;
      el.dataset.previewBound = "1";
      el.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        openImagePreview(el.dataset.imagePreview || el.getAttribute("src"), el.dataset.previewTitle || el.getAttribute("alt") || "");
      });
      el.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        openImagePreview(el.dataset.imagePreview || el.getAttribute("src"), el.dataset.previewTitle || el.getAttribute("alt") || "");
      });
    });
  }

  function renderArtifacts(artifacts, warnings) {
    const hasVideo = (artifacts || []).some((a) => String(a.type || "") === "video");
    const rows = (artifacts || []).map((a) => {
      const type = String(a.type || "");
      const status = String(a.status || "");
      const title = esc(a.title || type || "媒体产物");
      const url = esc(a.url || "");
      if ((type === "image" || type === "chart") && url && status === "ready") {
        const caption = `${title}${a.metadata?.illustrative ? " · AI 示意图" : ""}`;
        return `<figure class="media-artifact media-image">
          <button type="button" class="media-image-btn" data-image-preview="${url}" data-preview-title="${caption}" title="点击放大预览" aria-label="放大预览：${title}">
            <img src="${url}" alt="${title}" loading="lazy"/>
            <span class="media-image-zoom" aria-hidden="true">放大</span>
          </button>
          <figcaption>${caption}</figcaption>
        </figure>`;
      }
      if (type === "audio" && url && status === "ready") {
        if (hasVideo) return "";
        return `<section class="media-artifact media-audio"><div class="media-title">${title}</div><audio controls preload="metadata" src="${url}"></audio></section>`;
      }
      if (type === "video" && url && (status === "completed" || status === "ready") && !isMediaJobUrl(url)) {
        return `<section class="media-artifact media-video"><div class="media-title">${title}</div>
          <video controls preload="metadata" playsinline src="${url}"></video>
          <div class="media-video-controls">
            <label><span>倍速</span><select data-video-rate><option value="0.75">0.75x</option><option value="1" selected>1x</option><option value="1.25">1.25x</option><option value="1.5">1.5x</option><option value="2">2x</option></select></label>
            <label><span>音量</span><input data-video-volume type="range" min="0" max="1" step="0.05" value="1"></label>
          </div>
        </section>`;
      }
      if (type === "video") {
        const label = status === "failed" ? (a.message || "生成失败") : (a.message || "OpenMAIC 正在生成");
        return `<section class="media-artifact media-job" data-job-id="${esc(a.job_id || "")}"><span class="media-job-dot"></span><div><b>${title}</b><p>${esc(label)}</p></div></section>`;
      }
      return "";
    }).filter(Boolean);
    const warningHtml = (warnings || []).length
      ? `<div class="media-warnings">${(warnings || []).map((w) => `<p>${esc(w)}</p>`).join("")}</div>`
      : "";
    if (!rows.length && !warningHtml) return "";
    return `<div class="answer-media" data-role="artifacts"><h5>多模态产物</h5><div class="media-grid">${rows.join("")}</div>${warningHtml}</div>`;
  }

  function renderAgentTrace(agents) {
    if (!(agents || []).length) return "";
    return `<div class="agent-trace">${agents.map((a) => `<span class="agent-chip ${esc(a.status || "")}">${esc(a.agent || "Agent")}</span>`).join("")}</div>`;
  }

  function renderAnswerActions(m, messageIndex) {
    if (!m.answerDone || m.streaming || !String(m.text || "").trim()) return "";
    return `<div class="answer-actions" data-message-index="${esc(String(messageIndex ?? ""))}">
      <button class="answer-action" type="button" data-answer-action="copy" title="复制回答">${ICO_COPY}<span>复制</span></button>
      <button class="answer-action" type="button" data-answer-action="regenerate" title="重新生成">${ICO_REGEN}<span>重新生成</span></button>
      <button class="answer-action" type="button" data-answer-action="speak" title="语音播放">${ICO_VOLUME}<span>语音播放</span></button>
    </div>`;
  }

  function watchMediaJobs(messages) {
    (messages || []).forEach((message) => {
      (message.artifacts || []).forEach((artifact) => {
        if (artifact.type !== "video" || !artifact.job_id) return;
        if (["completed", "ready"].includes(artifact.status) && artifact.url && !isMediaJobUrl(artifact.url)) return;
        if (artifact.status === "failed") return;
        if (state.mediaPolls[artifact.job_id]) return;
        const poll = async () => {
          let shouldStop = false;
          try {
            const data = await api(`/api/media/jobs/${encodeURIComponent(artifact.job_id)}`);
            const prev = JSON.stringify({
              status: artifact.status || "",
              message: artifact.message || "",
              url: artifact.url || "",
            });
            artifact.status = data.status || artifact.status;
            artifact.message = data.message || artifact.message;
            const outputUrl =
              data.output_url ||
              data.url ||
              (["completed", "ready"].includes(String(data.status || "")) ? `/api/media/files/media/jobs/${encodeURIComponent(artifact.job_id)}/result.mp4` : "");
            if (outputUrl) artifact.url = outputUrl;
            shouldStop =
              artifact.status === "failed" ||
              (["completed", "ready"].includes(String(artifact.status || "")) &&
                artifact.url &&
                !isMediaJobUrl(artifact.url));
            const next = JSON.stringify({
              status: artifact.status || "",
              message: artifact.message || "",
              url: artifact.url || "",
            });
            if (prev !== next) {
              syncSessionMeta(state.activeSession);
              renderChat();
            }
          } catch (err) {
            console.warn("[media] poll failed", artifact.job_id, err);
            // Keep the current job card; the next poll may recover.
          } finally {
            if (shouldStop) {
              clearInterval(state.mediaPolls[artifact.job_id]);
              delete state.mediaPolls[artifact.job_id];
            }
          }
        };
        state.mediaPolls[artifact.job_id] = setInterval(poll, 3000);
        poll();
      });
    });
  }

  function renderBotHtml(m, messageIndex) {
    if (m.typing && !(m.thinking && (m.thinking.steps || []).length) && !m.streaming) {
      return `<div class="typing-indicator" aria-label="正在生成"><span></span><span></span><span></span></div>
        <div class="typing-hint">${esc(m.hint || "正在分析意图、并行检索并生成回答…")}</div>`;
    }
    const hits = m.hits || [];
    const retrieval = m.retrieval || {};
    const thinking = m.thinking || {};
    const sid = m.streamId ? ` data-stream-id="${esc(m.streamId)}"` : "";
    let html = `<div class="bot-stream"${sid}>`;
    html += renderAgentTrace(m.agents || []);

    html += renderThinking(thinking, retrieval, {
      streaming: !!m.streaming && !m.thinkingDone,
      collapsed: !!(m.thinkingDone || m.answerDone) && !(m.streaming && !m.thinkingDone),
    });

    const showAns = m.thinkingDone || m.answerDone || (!!m.text && !m.streaming);
    if (showAns || (m.streaming && m.thinkingDone)) {
      const ans = m.text || "";
      if (m.answerDone && !m.streaming) {
        html += `<div class="ans-content" data-role="answer">${formatAnswerBody(ans)}</div>`;
        html += renderAnswerActions(m, messageIndex);
      } else {
    // 流式中：占位，真正播放由 typeAnswer 分块登场
        html += `<div class="ans-content ans-streaming" data-role="answer">
          <div class="ans-live-placeholder">正在组织回答…</div>
        </div>`;
      }
    }

    if (hits.length && m.answerDone) {
      const kbHits = [];
      const webHits = [];
      const imgHits = [];
      hits.forEach((h) => {
        const st = (h.source_type || "kb").toLowerCase();
        if (st === "bing" || st === "baidu" || st === "web") webHits.push(h);
        else if (st === "image" || h.modality === "image") imgHits.push(h);
        else kbHits.push(h);
      });
      const chips = [];
      kbHits.slice(0, 5).forEach((h, i) => {
        const label = cleanText(h.heading_path || h.source || `片段 ${i + 1}`).slice(0, 42);
        chips.push(`<span class="cite-chip">[证据${i + 1}] ${esc(label)}</span>`);
      });
      imgHits.slice(0, 4).forEach((h, i) => {
        const url = h.image_url || (h.image_path ? `/api/assets/${String(h.image_path).replace(/^data\/assets\//, "").replace(/^assets\//, "")}` : "");
        const label = cleanText(h.heading_path || h.caption || h.text || `配图 ${i + 1}`).slice(0, 36);
        if (url) {
          chips.push(
            `<a class="cite-chip cite-chip-img" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(label)}">` +
              `<img src="${esc(url)}" alt="${esc(label)}" loading="lazy" />` +
              `<span>[图${i + 1}] ${esc(label)}</span></a>`
          );
        } else {
          chips.push(`<span class="cite-chip cite-chip-img">[图${i + 1}] ${esc(label)}</span>`);
        }
      });
      webHits.slice(0, 5).forEach((h, i) => {
        const label = cleanText(h.heading_path || h.source || `网页 ${i + 1}`).slice(0, 42);
        chips.push(`<span class="cite-chip cite-chip-web">[搜索${i + 1}] ${esc(label)}</span>`);
      });
      html += `<div class="cite-box" data-role="cites"><h5>检索依据</h5><div class="cite-list">${chips.join(
        ""
      )}</div></div>`;
    }

    if (m.answerDone) html += renderArtifacts(m.artifacts || [], m.warnings || []);

    const clarifyOpts = m.clarifyOptions || [];
    if (clarifyOpts.length && m.answerDone && !m.streaming) {
      const locked = !!m.clarifyLocked;
      const selected = String(m.clarifySelected || "").trim();
      const hint = locked
        ? selected
          ? `已选择「${selected}」，选项已锁定`
          : "已选择，选项已锁定"
        : "请选择一个方向继续：";
      html += `<div class="clarify-box${locked ? " is-locked" : ""}" data-role="clarify"><p class="clarify-hint">${esc(
        hint
      )}</p><div class="clarify-options">`;
      clarifyOpts.forEach((o, i) => {
        const label = (o && o.label) || String(o);
        const isSel =
          locked &&
          selected &&
          (label === selected || selected.includes(label) || label.includes(selected));
        const cls = [
          "clarify-opt",
          locked ? "is-disabled" : "",
          isSel ? "is-selected" : "",
        ]
          .filter(Boolean)
          .join(" ");
        html += `<button type="button" class="${cls}" data-clarify-q="${esc(label)}"${
          locked ? " disabled aria-disabled=\"true\"" : ""
        }>${i + 1}. ${esc(label)}${isSel ? " ✓" : ""}</button>`;
      });
      html += `</div></div>`;
    }

    if (m.pipelineMode && m.answerDone && !m.streaming) {
      html += `<div class="pipeline-tag" data-role="pipeline">链路 · ${esc(m.pipelineMode)}${
        m.traceId ? ` · ${esc(String(m.traceId).slice(0, 8))}` : ""
      }</div>`;
    }

    html += `</div>`;
    return html;
  }

  function firstImageFile(files) {
    return Array.from(files || []).find((file) => {
      const type = String(file?.type || "").toLowerCase();
      return type.startsWith("image/");
    });
  }

  function setPendingChatImage(file) {
    if (!file) return false;
    state.pendingChatFiles = [file];
    return true;
  }

  function valueWithInsertedText(input, text) {
    const current = input?.value || "";
    const start = typeof input?.selectionStart === "number" ? input.selectionStart : current.length;
    const end = typeof input?.selectionEnd === "number" ? input.selectionEnd : start;
    const value = current.slice(0, start) + text + current.slice(end);
    return { value, caret: start + text.length };
  }

  function handleChatPaste(event) {
    if (state.chatBusy) return;
    const data = event.clipboardData;
    if (!data) return;
    const input = $("#chatInput");
    const files = Array.from(data.items || [])
      .filter((item) => item.kind === "file" && String(item.type || "").startsWith("image/"))
      .map((item) => item.getAsFile())
      .filter(Boolean);
    const image = firstImageFile(files);
    const text = data.getData("text/plain") || "";
    const targetIsInput = event.target === input;
    if (!image && targetIsInput) return;
    if (!image && !text) return;

    event.preventDefault();
    let nextValue = input?.value || state.chatDraft || "";
    let caret = nextValue.length;
    if (text && input) {
      const next = valueWithInsertedText(input, text);
      nextValue = next.value;
      caret = next.caret;
    } else if (text) {
      nextValue = nextValue ? `${nextValue}\n${text}` : text;
      caret = nextValue.length;
    }
    state.chatDraft = nextValue;
    if (image) {
      const name = image.name || `pasted-image-${Date.now()}.png`;
      const file = image.name ? image : new File([image], name, { type: image.type || "image/png" });
      setPendingChatImage(file);
    }
    renderChat();
    const freshInput = $("#chatInput");
    if (freshInput) {
      freshInput.focus();
      freshInput.value = state.chatDraft;
      freshInput.setSelectionRange(Math.min(caret, freshInput.value.length), Math.min(caret, freshInput.value.length));
    }
  }

  function renderChat() {
    const messages = sessionMessages();
    const hasMsg = messages.length > 0;
    const sessionTitle = state.activeSession?.title || "智能问答";
    content.innerHTML = `
      <div class="chat-panel">
        ${
          hasMsg
            ? `<div class="chat-thread-head">
                <div class="thread-title">${esc(sessionTitle)}</div>
                <div class="thread-sub">${messages.filter((m) => m.role === "user").length} 问 · 独立会话窗口</div>
              </div>
              <div class="messages" id="msgBox"></div>`
            : `<div class="chat-hero" id="chatHero">
                <div class="mod-rail" aria-hidden="true"></div>
                <div class="hero-mark">${HERO_MARK}</div>
                <h1>星火硬件助理</h1>
                <p>基于 RAG 检索增强生成，融合 MinerU 文档解析、智能切块、BGE 向量化与 Milvus 检索引擎，用自然语言完成讯飞智能办公本的使用指导、规格对比与故障排查。</p>
                <div class="quick-tags">
                  <button class="chip" data-q="如何开机连接WiFi" type="button">如何开机与联网？</button>
                  <button class="chip" data-q="电磁笔怎么配对使用" type="button">电磁笔怎么配对？</button>
                  <button class="chip" data-q="讯飞智能办公本X5 Pro规格参数" type="button">X5 Pro 规格参数</button>
                  <button class="chip" data-q="电池续航多久如何省电" type="button">电池续航与省电</button>
                  <button class="chip" data-q="办公本如何导入PDF文件" type="button">如何导入 PDF？</button>
                  <button class="chip" data-q="录音转写功能怎么使用" type="button">录音转写怎么用？</button>
                  <button class="chip" data-q="屏幕显示异常怎么处理" type="button">屏幕显示异常？</button>
                  <button class="chip" data-q="如何备份数据到电脑" type="button">数据备份方法</button>
                </div>
              </div>`
        }
        <div class="composer-wrap">
          ${state.pendingChatFiles.length ? `<div class="chat-file-list">${state.pendingChatFiles.map((f, i) => `<span><b>${esc(f.name || "image")}</b><button type="button" data-remove-chat-file="${i}" title="移除" aria-label="移除">×</button></span>`).join("")}</div>` : ""}
          <div class="composer glass">
            <input id="chatFiles" type="file" accept="image/png,image/jpeg,image/webp" hidden />
            <button class="tool-icon image-picker" id="btnChatFiles" type="button" title="添加图片" aria-label="添加图片">${ICO_IMAGE}</button>
            <input id="chatInput" placeholder="输入关于讯飞办公本的问题，如：电池续航多久…" />
            <button class="btn send-ico" id="btnSend" type="button" title="发送">${ICO_SEND}</button>
          </div>
          <div class="hint">Enter 发送 · Ctrl+V 可粘贴文字与单张图片 · 可用“图文、图表、播音、视频”指定结果</div>
        </div>
      </div>
    `;
    if (hasMsg) {
      const box = $("#msgBox");
      box.innerHTML = messages
        .map((m, idx) => {
          if (m.role === "user") {
            const media = (m.attachments || [])
              .map((a) =>
                a.url
                  ? `<button type="button" class="user-attachment-btn" data-image-preview="${esc(a.url)}" data-preview-title="${esc(a.name || "用户图片")}" title="点击放大预览" aria-label="放大预览：${esc(a.name || "用户图片")}"><img class="user-attachment" src="${esc(a.url)}" alt="${esc(a.name || "用户图片")}"/></button>`
                  : ""
              )
              .join("");
            return `<div class="msg-row user"><div class="bubble user">${media ? `<div class="user-attachments">${media}</div>` : ""}${esc(m.text)}</div></div>`;
          }
          const botTone = /规格|参数|对比|尺寸|重量|分辨率/.test(m.text || "")
            ? "tone-spec"
            : /故障|异常|问题|无法|不能|错误|修复/.test(m.text || "")
              ? "tone-fix"
              : "tone-guide";
          return `<div class="msg-row bot"><div class="bubble bot ${botTone}">${renderBotHtml(m, idx)}</div></div>`;
        })
        .join("");
      box.scrollTop = box.scrollHeight;
    } else {
      const hero = $("#chatHero");
      if (hero && window.matchMedia("(prefers-reduced-motion: no-preference)").matches) {
        setTimeout(() => spawnParticles(hero, 8), 100);
      }
    }
    content.querySelectorAll(".chip").forEach((el) => {
      el.onclick = () => {
        if (state.chatBusy) return;
        sendChat(el.dataset.q);
      };
    });
    content.querySelectorAll(".clarify-opt").forEach((el) => {
      el.onclick = () => {
        if (state.chatBusy) return;
        if (el.disabled || el.classList.contains("is-disabled")) return;
        if (el.closest(".clarify-box.is-locked")) return;
        sendChat(el.dataset.clarifyQ || el.textContent || "");
      };
    });
    const fileInput = $("#chatFiles");
    $("#btnChatFiles").onclick = () => !state.chatBusy && fileInput.click();
    fileInput.onchange = () => {
      const incoming = firstImageFile(fileInput.files || []);
      setPendingChatImage(incoming);
      fileInput.value = "";
      renderChat();
    };
    content.querySelectorAll("[data-remove-chat-file]").forEach((el) => {
      el.onclick = () => {
        state.pendingChatFiles.splice(Number(el.dataset.removeChatFile), 1);
        renderChat();
      };
    });
    content.querySelectorAll("[data-answer-action]").forEach((el) => {
      el.onclick = () => handleAnswerAction(el);
    });
    bindImagePreviewTriggers(content);
    content.querySelectorAll(".media-video").forEach((card) => {
      const video = card.querySelector("video");
      const rate = card.querySelector("[data-video-rate]");
      const volume = card.querySelector("[data-video-volume]");
      if (video && rate) {
        rate.onchange = () => {
          video.playbackRate = Number(rate.value || 1);
        };
      }
      if (video && volume) {
        volume.oninput = () => {
          video.volume = Number(volume.value || 1);
        };
      }
    });
    content.querySelectorAll("[data-output-mode]").forEach((el) => {
      el.onclick = () => {
        const mode = el.dataset.outputMode;
        state.outputModes = state.outputModes.includes(mode)
          ? state.outputModes.filter((x) => x !== mode)
          : state.outputModes.concat(mode);
        renderChat();
      };
    });
    const chatInput = $("#chatInput");
    chatInput.value = state.chatDraft || "";
    chatInput.oninput = () => {
      state.chatDraft = chatInput.value;
    };
    content.onpaste = handleChatPaste;
    $("#btnSend").onclick = () => {
      if (state.chatBusy) {
        stopChat();
        return;
      }
      sendChat(chatInput.value);
    };
    chatInput.onkeydown = (e) => {
      if (e.key === "Enter") {
        if (state.chatBusy) return;
        sendChat(chatInput.value);
      }
    };
    // 恢复忙碌态 UI（重绘后）
    if (state.chatBusy) setChatBusy(true);
    watchMediaJobs(messages);
  }

  function sleep(ms) {
    return new Promise(async (r) => {
      const step = 40;
      let left = Math.max(0, ms);
      while (left > 0) {
        if (state.streamCancelled) {
          r();
          return;
        }
        await new Promise((done) => setTimeout(done, Math.min(step, left)));
        left -= step;
      }
      r();
    });
  }

  async function typeText(el, text, cps = 36) {
    const s = text || "";
    el.textContent = "";
    for (let i = 0; i < s.length; i++) {
      el.textContent += s[i];
      const ch = s[i];
      const delay = /[，。；！？、]/.test(ch)
        ? 72
        : /[：:]/.test(ch)
          ? 48
          : /\s/.test(ch)
            ? 16
            : Math.max(18, 1000 / cps);
      await sleep(delay);
    }
  }

  /** 先逐字打出纯文本，结束后套回带加粗/引用的 HTML */
  async function streamHtml(el, html, cps = 26) {
    const tmp = document.createElement("div");
    tmp.innerHTML = html || "";
    const plain = tmp.textContent || "";
    await typeText(el, plain, cps);
    el.innerHTML = html || "";
  }

  function scrollMsgBox() {
    const box = $("#msgBox");
    if (box) box.scrollTop = box.scrollHeight;
  }

  async function playAnsBridge(host) {
    const bridge = document.createElement("div");
    bridge.className = "ans-bridge";
    bridge.innerHTML = "<span></span>";
    host.appendChild(bridge);
    await sleep(220);
    bridge.classList.add("is-gone");
    await sleep(120);
    bridge.remove();
  }

  /** 分节：先框架淡入，再流式正文；列表逐条登场 */
  async function playAnswerBlock(ansHost, src) {
    const cls = src.className || "";

    // 导语
    if (cls.includes("ans-lead") || src.tagName === "P") {
      const node = document.createElement(src.tagName.toLowerCase());
      node.className = `${cls} ans-block-enter`.trim();
      ansHost.appendChild(node);
      await streamHtml(node, src.innerHTML, 24);
      scrollMsgBox();
      return;
    }

    // 小节标题
    if (cls.includes("ans-section-title")) {
      const node = document.createElement("h3");
      node.className = "ans-section-title ans-block-enter";
      ansHost.appendChild(node);
      await streamHtml(node, src.innerHTML, 28);
      scrollMsgBox();
      return;
    }

    // 步骤卡：头先出 → 正文逐条/逐字
    if (cls.includes("ans-step") || src.tagName === "SECTION") {
      const section = document.createElement("section");
      section.className = "ans-step ans-block-enter is-streaming-body";
      const headSrc = src.querySelector(".ans-step-head");
      const head = document.createElement("div");
      head.className = "ans-step-head";
      const idx = headSrc ? headSrc.querySelector(".ans-idx") : null;
      const titleSpan = headSrc
        ? Array.from(headSrc.children).find((el) => !el.classList.contains("ans-idx"))
        : null;
      const titleHtml = titleSpan ? titleSpan.innerHTML : "";
      head.innerHTML = `${idx ? idx.outerHTML : '<span class="ans-idx">·</span>'}<span class="ans-step-title"></span>`;
      section.appendChild(head);
      ansHost.appendChild(section);
      await sleep(160);
      const titleEl = head.querySelector(".ans-step-title");
      if (titleEl) await streamHtml(titleEl, titleHtml, 28);
      scrollMsgBox();
      await sleep(120);

      const list = src.querySelector("ul.ans-list");
      const body = src.querySelector(".ans-step-body");
      if (list) {
        const ul = document.createElement("ul");
        ul.className = "ans-list";
        section.appendChild(ul);
        const items = Array.from(list.querySelectorAll("li"));
        for (let i = 0; i < items.length; i++) {
          const li = document.createElement("li");
          li.className = "ans-li-enter";
          ul.appendChild(li);
          await streamHtml(li, items[i].innerHTML, 26);
          scrollMsgBox();
          if (i < items.length - 1) await sleep(90);
        }
      } else if (body) {
        const bodyEl = document.createElement("div");
        bodyEl.className = "ans-step-body";
        section.appendChild(bodyEl);
        await streamHtml(bodyEl, body.innerHTML, 26);
        scrollMsgBox();
      }
      const srcTag = src.querySelector(".src-tag");
      if (srcTag) {
        const tag = srcTag.cloneNode(true);
        tag.classList.add("ans-li-enter");
        section.appendChild(tag);
        await sleep(80);
      }
      section.classList.remove("is-streaming-body");
      section.classList.add("is-body-done");
      await sleep(100);
      return;
    }

    // 提示卡 / 来源卡
    if (cls.includes("ans-callout") || src.tagName === "ASIDE") {
      const aside = document.createElement("aside");
      aside.className = `${cls} ans-block-enter is-streaming-body`.trim();
      const titleSrc = src.querySelector(".ans-callout-title");
      const title = document.createElement("div");
      title.className = "ans-callout-title";
      aside.appendChild(title);
      ansHost.appendChild(aside);
      await sleep(140);
      await streamHtml(title, titleSrc ? titleSrc.innerHTML : "", 28);
      scrollMsgBox();
      const list = src.querySelector("ul.ans-list");
      if (list) {
        const ul = document.createElement("ul");
        ul.className = "ans-list";
        aside.appendChild(ul);
        const items = Array.from(list.querySelectorAll("li"));
        for (let i = 0; i < items.length; i++) {
          const li = document.createElement("li");
          li.className = "ans-li-enter";
          ul.appendChild(li);
          await streamHtml(li, items[i].innerHTML, 26);
          scrollMsgBox();
          if (i < items.length - 1) await sleep(90);
        }
      }
      aside.classList.remove("is-streaming-body");
      await sleep(100);
      return;
    }

    // 独立列表
    if (cls.includes("ans-list") || src.tagName === "UL") {
      const ul = document.createElement("ul");
      ul.className = "ans-list ans-block-enter";
      ansHost.appendChild(ul);
      const items = Array.from(src.querySelectorAll("li"));
      for (let i = 0; i < items.length; i++) {
        const li = document.createElement("li");
        li.className = "ans-li-enter";
        ul.appendChild(li);
        await streamHtml(li, items[i].innerHTML, 26);
        scrollMsgBox();
        if (i < items.length - 1) await sleep(90);
      }
      return;
    }

    // 兜底：整块淡入后流式
    const node = src.cloneNode(false);
    node.className = `${cls} ans-block-enter`.trim();
    ansHost.appendChild(node);
    await streamHtml(node, src.innerHTML, 26);
    scrollMsgBox();
  }

  function createStreamPlayer(session, botMsg) {
    const t0 = Date.now();
    const thinking = {
      streaming: true,
      status: "thinking",
      summary: "思考中…",
      elapsed_sec: 0,
      steps: [],
    };
    botMsg.streamId =
      botMsg.streamId || `s_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    botMsg.typing = false;
    botMsg.streaming = true;
    botMsg.thinkingDone = false;
    botMsg.answerDone = false;
    botMsg.thinking = thinking;
    botMsg.retrieval = botMsg.retrieval || {};
    botMsg.text = "";
    botMsg.hits = [];
    botMsg.artifacts = [];
    botMsg.warnings = [];
    botMsg.agents = [];

    const queue = [];
    let playChain = Promise.resolve();
    let serverThinkingDone = false;
    let thinkingPlayDone = false;
    let resolveThinkingPlay;
    const thinkingPlayPromise = new Promise((r) => {
      resolveThinkingPlay = r;
    });

    let answerBuf = "";
    let answerTyping = false;
    let answerDoneFlag = false;
    let finalPayload = null;
    let resolveAll;
    const allDone = new Promise((r) => {
      resolveAll = r;
    });
    let settled = false;

    function finishCancelled() {
      if (settled) return;
      settled = true;
      clearInterval(elapsedTimer);
      botMsg.streaming = false;
      botMsg.typing = false;
      botMsg.thinkingDone = true;
      botMsg.answerDone = true;
      if (botMsg.thinking) {
        botMsg.thinking.streaming = false;
        botMsg.thinking.status = "done";
        if (!/已停止/.test(botMsg.thinking.summary || "")) {
          botMsg.thinking.summary = "已停止";
        }
      }
      const root = ensureBubble();
      const ansHost = root && root.querySelector('[data-role="answer"]');
      if (ansHost && ansHost.innerText.trim()) {
        botMsg.text = ansHost.innerText.trim();
      } else if (answerBuf.trim()) {
        botMsg.text = cleanText(answerBuf, { keepNewlines: true });
      }
      if (!botMsg.text) botMsg.text = "已停止生成。";
      else if (!/已停止/.test(botMsg.text)) botMsg.text += "\n\n（已停止生成）";
      resolveThinkingPlay();
      resolveAll();
      syncSessionMeta(session);
      if (state.activeSession?.id === session.id) renderChat();
    }
    function rootEl() {
      return document.querySelector(`[data-stream-id="${botMsg.streamId}"]`);
    }

    function ensureBubble() {
      if (state.activeSession?.id !== session.id) return null;
      // 流式过程中禁止整页重绘，否则会闪烁并丢失已渲染步骤
      return rootEl();
    }

    function setSummary(text) {
      thinking.summary = text;
      const root = ensureBubble();
      const el = root && root.querySelector(".think-summary-text");
      if (el) el.textContent = text;
    }

    function tickElapsed() {
      const sec = ((Date.now() - t0) / 1000).toFixed(1);
      thinking.elapsed_sec = Number(sec);
      if (thinking.streaming) setSummary(`思考中…（${sec} 秒）`);
    }

    const elapsedTimer = setInterval(tickElapsed, 200);

    function updateMeta(meta) {
      botMsg.retrieval = { ...(botMsg.retrieval || {}), ...meta };
      const root = ensureBubble();
      if (!root) return;
      const slot = root.querySelector('[data-role="meta-slot"]');
      if (!slot) return;
      const ret = botMsg.retrieval;
      slot.innerHTML = `<div class="retrieval-meta think-meta-bar think-meta-enter">
        ${ret.rewrite ? `<div><b>Query 重写</b>：${esc(ret.rewrite)}</div>` : ""}
        ${(ret.expansions || []).length
          ? `<div><b>拓展查询</b>：${esc((ret.expansions || []).join(" · "))}</div>`
          : ""}
        ${
          ret.recall_lists != null
            ? `<div><b>通路</b>：召回 ${esc(String(ret.recall_lists))} 路 · 候选 ${esc(
                String(ret.candidate_count ?? "-")
              )}${ret.hyde_used ? " · HyDE✓" : ""}</div>`
            : ""
        }
      </div>`;
    }

    async function playOneStep(step) {
      const root = ensureBubble();
      if (!root) return;
      const stepsHost = root.querySelector('[data-role="steps"]');
      if (!stepsHost) return;

      const pending = stepsHost.querySelector(".think-pending");
      if (pending) pending.remove();

      const prev = stepsHost.querySelector(".think-step.is-active");
      if (prev) {
        prev.classList.remove("is-active");
        prev.classList.add("is-done", "think-step-complete");
        await sleep(160);
      }

      const section = document.createElement("section");
      section.className = "think-step is-active think-step-enter";
      section.innerHTML = `<h6><span class="think-idx">${step.index}</span><span class="think-title"></span></h6>
        <div class="think-items"></div>`;
      stepsHost.appendChild(section);
      const titleEl = section.querySelector(".think-title");
      const itemsHost = section.querySelector(".think-items");
      await typeText(titleEl, step.title || `步骤 ${step.index}`, 28);
      await sleep(100);

      for (const it of step.items) {
        const row = document.createElement("div");
        row.className = "think-item think-item-enter";
        row.innerHTML = `<span class="think-label"></span><span class="think-text"></span>`;
        itemsHost.appendChild(row);
        await typeText(row.querySelector(".think-label"), it.label || "", 40);
        await typeText(row.querySelector(".think-text"), it.text || "", 42);
        await sleep(70);
      }

      section.classList.remove("is-active");
      section.classList.add("is-done", "think-step-complete");
      thinking.steps.push({
        title: step.title,
        items: step.items.slice(),
        done: true,
      });

      const bridge = document.createElement("div");
      bridge.className = "think-bridge";
      bridge.innerHTML = "<span></span>";
      stepsHost.appendChild(bridge);
      await sleep(240);
      bridge.classList.add("is-gone");
      await sleep(140);
      bridge.remove();

      const body = root.querySelector(".thinking-body");
      if (body) body.scrollTop = body.scrollHeight;
    }

    function kickPlay() {
      playChain = playChain.then(async () => {
        while (true) {
          if (state.streamCancelled) break;
          const next = queue.find((s) => !s._playing && !s._played && s.closed);
          if (!next) break;
          next._playing = true;
          await playOneStep(next);
          next._played = true;
          next._playing = false;
        }
        if (state.streamCancelled) {
          finishCancelled();
          return;
        }
        if (serverThinkingDone && queue.every((s) => s._played) && !thinkingPlayDone) {
          thinkingPlayDone = true;
          thinking.streaming = false;
          thinking.status = "done";
          const sec = ((Date.now() - t0) / 1000).toFixed(1);
          setSummary(`已思考（用时 ${sec} 秒）`);
          // 将播放队列固化到 thinking.steps，避免 final 覆盖后丢失中间步骤
          if (!thinking.steps || thinking.steps.length < queue.length) {
            thinking.steps = queue.map((s) => ({
              title: s.title,
              items: (s.items || []).slice(),
              done: true,
            }));
          }
          const root = ensureBubble();
          const details = root && root.querySelector(".thinking-details");
          if (details) {
            details.classList.remove("is-streaming");
            details.classList.add("is-done", "think-finish-pulse");
            const ico = details.querySelector(".think-summary-ico");
            if (ico) ico.classList.remove("pulse");
            // 思考完毕自动收起，突出正文；展开后可见完整步骤
            details.open = false;
          }
          botMsg.thinkingDone = true;
          botMsg.thinkingCollapsed = true;
          botMsg.thinking = {
            ...(botMsg.thinking || {}),
            ...thinking,
            steps: mergeThinkingSteps(
              (botMsg.thinking && botMsg.thinking.steps) || [],
              thinking.steps || []
            ),
            streaming: false,
            status: "done",
            summary: `已思考（用时 ${sec} 秒）`,
          };
          resolveThinkingPlay();
          startAnswerIfReady();
        }
      });
    }

    function enqueueStep(index, title) {
      let step = queue.find((s) => s.index === index);
      if (!step) {
        step = { index, title: title || `步骤 ${index}`, items: [], closed: false };
        queue.push(step);
        queue.sort((a, b) => a.index - b.index);
      } else if (title) {
        step.title = title;
      }
    }

    function enqueueItem(index, label, text) {
      enqueueStep(index);
      const step = queue.find((s) => s.index === index);
      step.items.push({ label: label || "", text: text || "" });
    }

    function markStepBoundary(index, title) {
      queue.forEach((s) => {
        if (s.index < index) s.closed = true;
      });
      enqueueStep(index, title);
      kickPlay();
    }

    function markServerThinkingDone() {
      serverThinkingDone = true;
      queue.forEach((s) => {
        s.closed = true;
      });
      kickPlay();
    }

    async function typeAnswer(full) {
      if (answerTyping) return;
      answerTyping = true;
      botMsg.thinkingDone = true;
      botMsg.thinkingCollapsed = true;
      const root = ensureBubble();
      const details = root && root.querySelector(".thinking-details");
      if (details) details.open = false;

      let ansHost = root && root.querySelector('[data-role="answer"]');
      if (!ansHost && root) {
        ansHost = document.createElement("div");
        ansHost.className = "ans-content ans-streaming ans-enter";
        ansHost.setAttribute("data-role", "answer");
        root.appendChild(ansHost);
      }
      if (!ansHost) {
        botMsg.text = full;
        botMsg.answerDone = true;
        botMsg.streaming = false;
        renderChat();
        resolveAll();
        return;
      }

      // 分节框架淡入 → 节内流式正文 → 完成后再衔接下一块
      ansHost.className = "ans-content ans-streaming";
      ansHost.innerHTML = "";

      const shell = document.createElement("div");
      shell.innerHTML = formatAnswerBody(full);
      const blocks = Array.from(shell.children);
      botMsg.text = "";

      if (!blocks.length) {
        const fallback = document.createElement("p");
        fallback.className = "ans-lead ans-block-enter";
        ansHost.appendChild(fallback);
        await typeText(fallback, full || "暂无回答", 24);
        botMsg.text = full;
      } else {
        for (let bi = 0; bi < blocks.length; bi++) {
          if (state.streamCancelled) {
            finishCancelled();
            return;
          }
          await playAnswerBlock(ansHost, blocks[bi]);
          botMsg.text = ansHost.innerText || full.slice(0, Math.floor(((bi + 1) / blocks.length) * full.length));
          if (bi < blocks.length - 1) await playAnsBridge(ansHost);
        }
        botMsg.text = full;
      }

      if (state.streamCancelled) {
        finishCancelled();
        return;
      }

      botMsg.answerDone = true;
      botMsg.streaming = false;
      ansHost.classList.remove("ans-streaming");
      // 最终用完整结构化 HTML 定稿（去掉临时桥接）
      ansHost.classList.add("ans-settle");
      ansHost.innerHTML = formatAnswerBody(full);
      requestAnimationFrame(() => ansHost.classList.add("ans-settle-in"));

      if (finalPayload && (finalPayload.hits || []).length) {
        botMsg.hits = finalPayload.hits;
        let cite = root.querySelector('[data-role="cites"]');
        if (!cite) {
          cite = document.createElement("div");
          cite.className = "cite-box cite-enter";
          cite.setAttribute("data-role", "cites");
          root.appendChild(cite);
        }
        const kbHits = [];
        const webHits = [];
        const imgHits = [];
        (finalPayload.hits || []).forEach((h) => {
          const st = (h.source_type || "kb").toLowerCase();
          if (st === "bing" || st === "baidu" || st === "web") webHits.push(h);
          else if (st === "image" || h.modality === "image") imgHits.push(h);
          else kbHits.push(h);
        });
        const chips = [];
        kbHits.slice(0, 5).forEach((h, i) => {
          const label = cleanText(h.heading_path || h.source || `片段 ${i + 1}`).slice(0, 42);
          chips.push(`<span class="cite-chip">[证据${i + 1}] ${esc(label)}</span>`);
        });
        imgHits.slice(0, 4).forEach((h, i) => {
          const url =
            h.image_url ||
            (h.image_path
              ? `/api/assets/${String(h.image_path)
                  .replace(/^data\/assets\//, "")
                  .replace(/^assets\//, "")}`
              : "");
          const label = cleanText(h.heading_path || h.caption || h.text || `配图 ${i + 1}`).slice(
            0,
            36
          );
          if (url) {
            chips.push(
              `<a class="cite-chip cite-chip-img" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(label)}">` +
                `<img src="${esc(url)}" alt="${esc(label)}" loading="lazy" />` +
                `<span>[图${i + 1}] ${esc(label)}</span></a>`
            );
          } else {
            chips.push(`<span class="cite-chip cite-chip-img">[图${i + 1}] ${esc(label)}</span>`);
          }
        });
        webHits.slice(0, 5).forEach((h, i) => {
          const label = cleanText(h.heading_path || h.source || `网页 ${i + 1}`).slice(0, 42);
          chips.push(`<span class="cite-chip cite-chip-web">[搜索${i + 1}] ${esc(label)}</span>`);
        });
        cite.innerHTML = `<h5>检索依据</h5><div class="cite-list">${chips.join("")}</div>`;
      }
      if (finalPayload && finalPayload.thinking) {
        const liveSteps = (thinking && thinking.steps) || [];
        const finalSteps = (finalPayload.thinking.steps) || [];
        botMsg.thinking = {
          ...finalPayload.thinking,
          steps: mergeThinkingSteps(liveSteps, finalSteps),
          summary:
            finalPayload.thinking.summary ||
            thinking.summary ||
            "已思考",
          streaming: false,
          status: "done",
        };
      }
      renderChat();
      syncSessionMeta(session);
      settled = true;
      resolveAll();
    }

    function startAnswerIfReady() {
      if (!thinkingPlayDone || !answerDoneFlag) return;
      const full = cleanText(answerBuf || "暂无回答", { keepNewlines: true });
      typeAnswer(full);
    }

    renderChat();

    return {
      onStatus(data) {
        if (data.elapsed_sec != null) thinking.elapsed_sec = data.elapsed_sec;
        if (data.summary && data.status !== "done") setSummary(data.summary);
        if (data.status === "done") markServerThinkingDone();
      },
      onStep(data) {
        const idx = Number(data.index) || queue.length + 1;
        markStepBoundary(idx, data.title || `步骤 ${idx}`);
      },
      onItem(data) {
        const idx = Number(data.step_index) || 1;
        enqueueItem(idx, data.label || "", data.text || "");
      },
      onMeta(data) {
        updateMeta(data);
      },
      onAgentStatus(data) {
        const name = data.agent || "Agent";
        const prev = botMsg.agents.find((x) => x.agent === name);
        if (prev) Object.assign(prev, data);
        else botMsg.agents.push({ ...data });
        if (data.status === "running") setSummary(`${name} · ${data.detail || "执行中"}`);
      },
      onArtifact(data) {
        const id = data.artifact_id || data.job_id || `${data.type}_${botMsg.artifacts.length}`;
        const prev = botMsg.artifacts.find((x) => (x.artifact_id || x.job_id) === id);
        if (prev) Object.assign(prev, data);
        else botMsg.artifacts.push({ ...data });
      },
      onAnswerStart() {
        answerBuf = "";
      },
      onAnswerDelta(text) {
        answerBuf += text || "";
      },
      onAnswerDone(text) {
        if (text != null) answerBuf = text;
        answerDoneFlag = true;
        markServerThinkingDone();
        startAnswerIfReady();
      },
      onFinal(data) {
        finalPayload = data;
        if (data.answer) answerBuf = data.answer;
        if (data.retrieval) botMsg.retrieval = data.retrieval;
        if (data.hits) botMsg.hits = data.hits;
        if (data.artifacts) botMsg.artifacts = data.artifacts;
        if (data.warnings) botMsg.warnings = data.warnings;
        if (data.clarify_options) botMsg.clarifyOptions = data.clarify_options;
        if (data.pipeline_mode) botMsg.pipelineMode = data.pipeline_mode;
        if (data.trace_id) botMsg.traceId = data.trace_id;
        if (data.awaiting_clarify) botMsg.awaitingClarify = true;
        answerDoneFlag = true;
        markServerThinkingDone();
        startAnswerIfReady();
      },
      onClarify(data) {
        botMsg.clarifyOptions = (data && data.options) || [];
        botMsg.awaitingClarify = true;
        const root = ensureBubble();
        if (root && botMsg.answerDone) {
          // 选项区在最终 render 时挂载
          renderChat();
        }
      },
      async wait() {
        await thinkingPlayPromise;
        await allDone;
        clearInterval(elapsedTimer);
      },
      cancel() {
        state.streamCancelled = true;
        finishCancelled();
      },
      fail(errMsg) {
        if (settled) return;
        settled = true;
        clearInterval(elapsedTimer);
        botMsg.streaming = false;
        botMsg.thinkingDone = true;
        botMsg.answerDone = true;
        botMsg.text = errMsg;
        resolveThinkingPlay();
        resolveAll();
        renderChat();
      },
    };
  }

  async function consumeChatNonStream(session, botMsg, q, signal, attachments = [], outputModes = ["text"]) {
    const data = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: USER_ID,
        query: q,
        top_k: 5,
        session_id: session.id || "",
        attachments,
        output_modes: outputModes,
      }),
      signal,
    });
    if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
    const player = createStreamPlayer(session, botMsg);
    state.streamPlayer = player;
    const steps = (data.thinking && data.thinking.steps) || [];
    if (data.retrieval) player.onMeta(data.retrieval);
    steps.forEach((step, i) => {
      player.onStep({ index: i + 1, title: step.title || `步骤 ${i + 1}` });
      (step.items || []).forEach((it) =>
        player.onItem({ step_index: i + 1, label: it.label || "", text: it.text || "" })
      );
    });
    player.onStatus({
      status: "done",
      summary: (data.thinking && data.thinking.summary) || "已思考",
    });
    if (data.clarify_options) player.onClarify({ options: data.clarify_options });
    player.onAnswerDone(data.answer || "暂无回答");
    player.onFinal(data);
    await player.wait();
  }

  async function consumeChatStream(session, botMsg, q, signal, attachments = [], outputModes = ["text"]) {
    const resp = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({
        user_id: USER_ID,
        query: q,
        top_k: 5,
        session_id: session.id || "",
        attachments,
        output_modes: outputModes,
      }),
      signal,
    });
    if (resp.status === 404) {
      console.warn("[chat] /api/chat/stream 404，回退到 /api/chat");
      await consumeChatNonStream(session, botMsg, q, signal, attachments, outputModes);
      return;
    }
    if (!resp.ok || !resp.body) {
      throw new Error(`流式接口失败 HTTP ${resp.status}`);
    }

    const player = createStreamPlayer(session, botMsg);
    state.streamPlayer = player;
    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    const onAbort = () => {
      try {
        reader.cancel();
      } catch (_) {}
    };
    if (signal) {
      if (signal.aborted) onAbort();
      else signal.addEventListener("abort", onAbort, { once: true });
    }

    const handleEvent = (name, data) => {
      if (name === "thinking_open" || name === "thinking_status") player.onStatus(data);
      else if (name === "thinking_step") player.onStep(data);
      else if (name === "thinking_item") player.onItem(data);
      else if (name === "retrieval_meta") player.onMeta(data);
      else if (name === "agent_status") player.onAgentStatus(data);
      else if (name === "artifact") player.onArtifact(data);
      else if (name === "clarify_options") player.onClarify(data);
      else if (name === "answer_start") player.onAnswerStart();
      else if (name === "answer_delta") player.onAnswerDelta(data.text || "");
      else if (name === "answer_done") player.onAnswerDone(data.text);
      else if (name === "final") player.onFinal(data);
      else if (name === "error") throw new Error(data.answer || data.message || "流式错误");
    };

    try {
      while (true) {
        if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let sep;
        while ((sep = buffer.indexOf("\n\n")) >= 0) {
          const raw = buffer.slice(0, sep);
          buffer = buffer.slice(sep + 2);
          if (!raw.trim()) continue;
          let evName = "message";
          const dataLines = [];
          raw.split(/\r?\n/).forEach((line) => {
            if (line.startsWith("event:")) evName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
          });
          if (!dataLines.length) continue;
          let payload = {};
          try {
            payload = JSON.parse(dataLines.join("\n"));
          } catch (_) {
            payload = { text: dataLines.join("\n") };
          }
          handleEvent(evName, payload);
        }
      }
      // 防挂死：流结束后仍强制收尾
      player.onStatus({ status: "done" });
      player.onAnswerDone();
      await player.wait();
    } catch (err) {
      if (err && (err.name === "AbortError" || signal?.aborted || state.streamCancelled)) {
        player.cancel();
        return;
      }
      player.fail("请求失败：" + (err.message || String(err)));
      throw err;
    }
  }

  function setChatBusy(on) {
    state.chatBusy = !!on;
    const input = $("#chatInput");
    const sendBtn = $("#btnSend");
    const composer = document.querySelector(".composer");
    if (input) {
      input.disabled = !!on;
      input.placeholder = on
        ? "助手正在回答，请稍候…"
        : "输入关于讯飞办公本的问题，如：电池续航多久…";
    }
    if (sendBtn) {
      sendBtn.disabled = false;
      sendBtn.classList.toggle("is-pause", !!on);
      sendBtn.title = on ? "停止生成" : "发送";
      sendBtn.setAttribute("aria-label", on ? "停止生成" : "发送");
      sendBtn.innerHTML = on
        ? `<span class="pause-pulse" aria-hidden="true"></span>${ICO_PAUSE}`
        : ICO_SEND;
    }
    if (composer) composer.classList.toggle("is-busy", !!on);
    document.querySelectorAll(".chip").forEach((el) => {
      el.classList.toggle("is-disabled", !!on);
      if (on) el.setAttribute("aria-disabled", "true");
      else el.removeAttribute("aria-disabled");
    });
    // 已锁定的澄清选项保持禁用，不因 busy 结束而重新可点
    document.querySelectorAll(".clarify-opt").forEach((el) => {
      const locked = !!el.closest(".clarify-box.is-locked") || el.disabled;
      const disabled = !!on || locked;
      el.classList.toggle("is-disabled", disabled);
      if (disabled) el.setAttribute("aria-disabled", "true");
      else el.removeAttribute("aria-disabled");
    });
  }

  /** 用户继续提问前，锁定最近一条未锁定的澄清选项卡 */
  function lockLatestClarify(messages, selectedText) {
    const sel = String(selectedText || "").trim();
    for (let i = (messages || []).length - 1; i >= 0; i--) {
      const m = messages[i];
      if (
        m &&
        m.role === "bot" &&
        (m.clarifyOptions || []).length &&
        !m.clarifyLocked
      ) {
        m.clarifyLocked = true;
        m.awaitingClarify = false;
        m.clarifySelected = sel;
        return m;
      }
    }
    return null;
  }

  function stopChat() {
    if (!state.chatBusy) return;
    state.streamCancelled = true;
    if (state.streamPlayer) {
      try {
        state.streamPlayer.cancel();
      } catch (_) {}
    }
    if (state.chatAbort) {
      try {
        state.chatAbort.abort();
      } catch (_) {}
    }
  }

  async function uploadChatFiles(files, signal) {
    if (!(files || []).length) return [];
    const selected = files.slice(0, 1);
    const postUpload = (url) => {
      const form = new FormData();
      selected.forEach((file) => form.append("files", file));
      return fetch(url, { method: "POST", body: form, signal });
    };
    let response = await postUpload("/api/chat/uploads");
    if (response.status === 404 || response.status === 405) {
      response = await postUpload("/api/chat/upload");
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) throw new Error(data.error || `图片上传失败 HTTP ${response.status}`);
    return data.attachments || [];
  }

  function messageByActionButton(button) {
    const wrap = button.closest(".answer-actions");
    const index = Number(wrap?.dataset.messageIndex);
    const messages = sessionMessages();
    if (!Number.isFinite(index) || index < 0 || index >= messages.length) return { index: -1, message: null, messages };
    return { index, message: messages[index], messages };
  }

  async function handleAnswerAction(button) {
    if (state.chatBusy) return;
    const action = button.dataset.answerAction;
    const { index, message, messages } = messageByActionButton(button);
    if (!message) return;
    if (action === "copy") {
      const text = String(message.text || "").trim();
      if (!text) return;
      try {
        await navigator.clipboard.writeText(text);
        button.classList.add("is-done");
        const label = button.querySelector("span");
        if (label) label.textContent = "已复制";
        setTimeout(() => {
          button.classList.remove("is-done");
          if (label) label.textContent = "复制";
        }, 1400);
      } catch (err) {
        alert("复制失败：" + (err.message || String(err)));
      }
      return;
    }
    if (action === "regenerate") {
      await regenerateAnswer(index, messages);
      return;
    }
    if (action === "speak") {
      await speakAnswer(button, message);
    }
  }

  function speakWithBrowser(text, label, oldLabel, button) {
    return new Promise((resolve, reject) => {
      if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
        reject(new Error("当前浏览器不支持本地朗读"));
        return;
      }
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = "zh-CN";
        utter.rate = 0.95;
        utter.pitch = 1;
        utter.onend = () => resolve();
        utter.onerror = (ev) => reject(new Error(ev.error || "本地朗读失败"));
        window.speechSynthesis.speak(utter);
      } catch (err) {
        reject(err);
      }
    }).finally(() => {
      button.disabled = false;
      button.classList.remove("is-playing", "is-paused");
      if (state.speech?.mode === "browser" && state.speech?.label === label) {
        state.speech.status = "idle";
        state.speech.key = "";
      }
      if (label) label.textContent = oldLabel;
    });
  }

  async function speakAnswer(button, message) {
    const text = String(message.text || "").trim();
    if (!text) return;
    const label = button.querySelector("span");
    const key = message.speechKey || (message.speechKey = `speech-${Date.now()}-${Math.random().toString(36).slice(2)}`);
    const active = state.speech || {};
    const resetActiveLabel = () => {
      if (active.label && active.key !== key) active.label.textContent = "语音播放";
      if (active.button && active.key !== key) {
        active.button.disabled = false;
        active.button.classList.remove("is-playing", "is-paused");
      }
    };

    if (active.key === key && active.mode === "audio" && active.audio) {
      if (!active.audio.paused) {
        active.audio.pause();
        active.status = "paused";
        button.classList.remove("is-playing");
        button.classList.add("is-paused");
        if (label) label.textContent = "继续播放";
        return;
      }
      active.status = "playing";
      active.button = button;
      active.label = label;
      button.classList.add("is-playing");
      button.classList.remove("is-paused");
      if (label) label.textContent = "暂停";
      try {
        await active.audio.play();
      } catch (err) {
        console.warn("[tts] resume failed:", err);
      }
      return;
    }

    if (active.key === key && active.mode === "browser") {
      if (active.status === "playing" && window.speechSynthesis?.pause) {
        window.speechSynthesis.pause();
        active.status = "paused";
        button.classList.remove("is-playing");
        button.classList.add("is-paused");
        if (label) label.textContent = "继续播放";
        return;
      }
      if (active.status === "paused" && window.speechSynthesis?.resume) {
        window.speechSynthesis.resume();
        active.status = "playing";
        button.classList.add("is-playing");
        button.classList.remove("is-paused");
        if (label) label.textContent = "暂停";
        return;
      }
    }

    if (active.audio && active.key !== key) {
      try {
        active.audio.pause();
      } catch (_) {}
    }
    if (active.mode === "browser" && active.key !== key && window.speechSynthesis) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {}
    }
    resetActiveLabel();
    state.speech = { key, audio: null, mode: "", status: "loading", button, label };
    button.disabled = true;
    button.classList.remove("is-playing", "is-paused");
    if (label) label.textContent = message.ttsUrl ? "加载中" : "生成中";
    try {
      let url = message.ttsUrl || "";
      if (!url) {
        const data = await api("/api/media/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text }),
        });
        url = data.url || data.artifact?.url || "";
        message.ttsUrl = url;
        message.ttsProvider = data.artifact?.provider || data.provider || "";
      }

      if (!url) throw new Error("云端 TTS 没有返回音频地址");

      const audio = new Audio(url);
      audio.preload = "auto";
      state.speech = { key, audio, mode: "audio", status: "playing", button, label };
      button.disabled = false;
      button.classList.add("is-playing");
      button.classList.remove("is-paused");
      if (label) label.textContent = "暂停";
      audio.onended = () => {
        if (state.speech.key === key) {
          state.speech.status = "idle";
          state.speech.audio = null;
        }
        button.disabled = false;
        button.classList.remove("is-playing", "is-paused");
        if (label) label.textContent = "语音播放";
      };
      audio.onerror = () => {
        button.disabled = false;
        button.classList.remove("is-playing", "is-paused");
        if (label) label.textContent = "播放失败";
        setTimeout(() => {
          if (label?.textContent === "播放失败") label.textContent = "语音播放";
        }, 1400);
      };
      try {
        const playPromise = audio.play();
        if (playPromise?.catch) await playPromise;
      } catch (err) {
        throw err;
      }
    } catch (err) {
      console.warn("[tts] remote playback failed, falling back to browser speech:", err);
      try {
        state.speech = { key, audio: null, mode: "browser", status: "playing", button, label };
        button.disabled = false;
        button.classList.add("is-playing");
        button.classList.remove("is-paused");
        if (label) label.textContent = "暂停";
        await speakWithBrowser(text, label, "语音播放", button);
      } catch (fallbackErr) {
        button.disabled = false;
        button.classList.remove("is-playing", "is-paused");
        if (label) label.textContent = "语音播放";
        if (label) {
          label.textContent = "播放失败";
          setTimeout(() => {
            if (label.textContent === "播放失败") label.textContent = "语音播放";
          }, 1400);
        }
        console.warn("[tts] browser fallback failed:", fallbackErr);
      }
    }
  }

  async function regenerateAnswer(botIndex, messages) {
    const userMsg = [...messages.slice(0, botIndex)].reverse().find((m) => m.role === "user");
    if (!userMsg) return;
    const session = state.activeSession;
    if (!session) return;
    const outputModes = Array.from(new Set(["text", ...((userMsg.outputModes || []).length ? userMsg.outputModes : state.outputModes)]));
    const attachments = userMsg.attachments || [];
    const abort = new AbortController();
    state.chatAbort = abort;
    state.streamCancelled = false;
    state.streamPlayer = null;
    setChatBusy(true);
    const botMsg = {
      role: "bot",
      typing: true,
      streaming: true,
      thinkingDone: false,
      answerDone: false,
      hint: "正在重新生成…",
      text: "",
      hits: [],
      artifacts: [],
      agents: [],
      warnings: [],
      retrieval: {},
      thinking: { streaming: true, status: "thinking", summary: "重新生成中…", steps: [] },
    };
    messages.splice(botIndex, 1, botMsg);
    syncSessionMeta(session);
    renderChat();
    try {
      await consumeChatStream(session, botMsg, userMsg.text || "", abort.signal, attachments, outputModes);
    } catch (err) {
      if (!(err && (err.name === "AbortError" || state.streamCancelled))) {
        botMsg.typing = false;
        botMsg.streaming = false;
        botMsg.thinkingDone = true;
        botMsg.answerDone = true;
        botMsg.text = "重新生成失败：" + (err.message || String(err));
        syncSessionMeta(session);
        renderChat();
      }
    } finally {
      if (state.chatAbort === abort) state.chatAbort = null;
      state.streamPlayer = null;
      setChatBusy(false);
      renderMid();
    }
  }

  async function sendChat(q) {
    q = (q || "").trim();
    const selectedFiles = state.pendingChatFiles.slice();
    if (!q && !selectedFiles.length) return;
    if (!q) q = "请分析这些图片并结合知识库回答。";
    if (state.chatBusy) return;
    if (!state.activeSession) createSession(q.slice(0, 18));
    else if (state.activeSession.title === "新会话" || state.activeSession.title === "新对话") {
      state.activeSession.title = q.slice(0, 18);
    }
    const session = state.activeSession;
    const messages = sessionMessages(session);
    const outputModes = Array.from(new Set(["text", ...state.outputModes]));
    const abort = new AbortController();
    state.chatAbort = abort;
    state.streamCancelled = false;
    state.streamPlayer = null;
    setChatBusy(true);
    let attachments = [];
    try {
      attachments = await uploadChatFiles(selectedFiles.slice(0, 1), abort.signal);
      state.pendingChatFiles = [];
      state.chatDraft = "";
    } catch (err) {
      if (err && err.name === "AbortError") {
        setChatBusy(false);
        state.chatAbort = null;
        return;
      }
      setChatBusy(false);
      state.chatAbort = null;
      alert(err.message || String(err));
      return;
    }
    // 选定版本/方向后立即锁定上一轮澄清按钮，避免重复点击
    lockLatestClarify(messages, q);
    messages.push({ role: "user", text: q, attachments, outputModes });
    syncSessionMeta(session);
    const botMsg = {
      role: "bot",
      typing: true,
      streaming: true,
      thinkingDone: false,
      answerDone: false,
      hint: "正在思考…",
      text: "",
      hits: [],
      artifacts: [],
      agents: [],
      warnings: [],
      retrieval: {},
      thinking: { streaming: true, status: "thinking", summary: "思考中…", steps: [] },
    };
    messages.push(botMsg);
    renderMid();
    if (state.activeSession?.id === session.id) renderChat();
    try {
      await consumeChatStream(session, botMsg, q, abort.signal, attachments, outputModes);
      if (state.activeSession?.id === session.id) {
        setBadge(sessionMessages(session).filter((m) => m.role === "user").length);
      }
    } catch (err) {
      if (err && (err.name === "AbortError" || state.streamCancelled)) {
        if (!botMsg.answerDone) {
          botMsg.typing = false;
          botMsg.streaming = false;
          botMsg.thinkingDone = true;
          botMsg.answerDone = true;
          if (botMsg.thinking) {
            botMsg.thinking.streaming = false;
            botMsg.thinking.status = "done";
            botMsg.thinking.summary = "已停止";
          }
          if (!botMsg.text) botMsg.text = "已停止生成。";
          syncSessionMeta(session);
          if (state.activeSession?.id === session.id) renderChat();
        }
      } else {
        botMsg.typing = false;
        botMsg.streaming = false;
        botMsg.thinkingDone = true;
        botMsg.answerDone = true;
        if (!botMsg.text) botMsg.text = "请求失败：" + (err.message || String(err));
        syncSessionMeta(session);
        if (state.activeSession?.id === session.id) renderChat();
      }
    } finally {
      if (state.chatAbort === abort) state.chatAbort = null;
      state.streamPlayer = null;
      setChatBusy(false);
      renderMid();
    }
  }

  async function renderKb() {
    content.innerHTML = `
      <div class="page-pad kb-page">
      <div class="mod-rail" aria-hidden="true"></div>
      <div class="kb-head">
        <h2>知识园地</h2>
        <p>展示切块卡片；支持关键词与语义检索，结果以知识卡片展示。</p>
      </div>
      <div class="ingest-entry">
        <div>
          <h3>文档入库</h3>
          <p>新建知识条目或拖拽手册文件，自动执行 MinerU 解析 → 智能切块 → BGE 向量化 → Milvus 入库。</p>
          <div class="ingest-mini">
            ${(state.kbMeta?.pipeline?.steps || [])
              .map((s) => `<span>${esc(s.name)} · ${esc(s.status)}</span>`)
              .join("")}
          </div>
        </div>
        <button class="btn kb-create" id="btnOpenModal" type="button">
          <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>
          添加知识
        </button>
      </div>
      <div class="kb-search-bar">
        <div class="kb-search-field">
          <input id="kbQ" placeholder="搜索标题 / 正文，或输入问题做语义检索…" />
          <div class="search-suggestions" id="searchSuggestions"></div>
        </div>
        <div class="kb-search-actions">
          <button class="btn ghost" id="btnKw" type="button">关键词</button>
          <button class="btn" id="btnVec" type="button">智能检索</button>
        </div>
      </div>
      <div class="kb-widgets">
        <div class="widget">
          <h4>最近浏览</h4>
          <div class="widget-scroll" id="recentBox"><div class="empty">暂无</div></div>
        </div>
        <div class="widget">
          <h4>热门标签</h4>
          <div class="widget-scroll"><div class="tag-cloud" id="tagBox"></div></div>
        </div>
      </div>
      <div class="kb-tabs">
        <button class="active" data-sort="latest" type="button">最新</button>
        <button data-sort="title" type="button">标题</button>
        <button data-sort="views" type="button">热度</button>
      </div>
      <div id="cardGrid" class="card-grid"></div>
      <div class="kb-pager" id="kbPager">
        <button class="btn ghost" id="btnPrev" type="button">上一页</button>
        <div class="pager-pages" id="pagerPages"></div>
        <button class="btn ghost" id="btnNext" type="button">下一页</button>
        <label class="pager-jump" for="pageJump">
          跳至
          <input id="pageJump" type="number" min="1" step="1" inputmode="numeric" />
          页
        </label>
        <button class="btn ghost" id="btnJump" type="button">确定</button>
        <div class="page-meta" id="pageInfo"></div>
      </div>
      </div>
    `;

    $("#btnOpenModal").onclick = () => openKbModal();
    $("#tagBox").innerHTML = (state.kbMeta?.tags || [])
      .map((t) => `<span class="tag" data-t="${esc(t)}">${esc(t)}</span>`)
      .join("");
    content.querySelectorAll(".tag").forEach((el) => {
      el.onclick = () => {
        $("#kbQ").value = el.dataset.t;
        doKeywordSearch();
      };
    });
    content.querySelectorAll(".kb-tabs button").forEach((btn) => {
      btn.onclick = () => {
        state.sort = btn.dataset.sort;
        content.querySelectorAll(".kb-tabs button").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.page = 1;
        loadArticles();
      };
    });
    const doKeywordSearch = async () => {
      state.page = 1;
      state.kbSearchMode = "keyword";
      const reqId = ++state.kbSearchReq;
      beginKbSearch("关键词匹配中…");
      try {
        await loadArticles({ mode: "keyword", reqId, showLoading: false });
      } finally {
        if (reqId === state.kbSearchReq) setKbSearchBusy(false);
      }
    };
    const doSemanticSearch = async () => {
      state.page = 1;
      const reqId = ++state.kbSearchReq;
      beginKbSearch("关键词匹配中…");
      try {
        // 阶段 1：关键词即时出结果
        state.kbSearchMode = "keyword";
        await loadArticles({ mode: "keyword", reqId, showLoading: false });
        if (reqId !== state.kbSearchReq) return;
        const q = ($("#kbQ")?.value || "").trim();
        if (!q) return;
        state.kbSearchMode = "semantic";
        setKbSearchBusy(true, "语义向量检索中…");
        // 阶段 2：轻量向量召回重排（保留已展示的卡片，后台刷新）
        await loadArticles({ mode: "semantic", reqId, showLoading: false });
      } finally {
        if (reqId === state.kbSearchReq) setKbSearchBusy(false);
      }
    };
    $("#btnKw").onclick = doKeywordSearch;
    $("#btnVec").onclick = doSemanticSearch;
    $("#kbQ").onkeydown = (e) => {
      if (e.key === "Enter") doKeywordSearch();
    };
    // 搜索建议
    $("#kbQ").oninput = () => {
      const val = ($("#kbQ").value || "").trim();
      const sugBox = $("#searchSuggestions");
      if (!sugBox) return;
      if (!val) { sugBox.innerHTML = ""; return; }
      const tags = (state.kbMeta?.tags || []).filter((t) => t.includes(val)).slice(0, 6);
      if (!tags.length) { sugBox.innerHTML = ""; return; }
      sugBox.innerHTML = tags.map((t) => `<span class="suggest-tag" data-t="${esc(t)}">${esc(t)}</span>`).join("");
      sugBox.querySelectorAll(".suggest-tag").forEach((el) => {
        el.onclick = () => { $("#kbQ").value = el.dataset.t; doKeywordSearch(); };
      });
    };
    const goPage = (page) => {
      const p = Math.max(1, Math.floor(Number(page) || 1));
      if (p === state.page) return;
      state.page = p;
      loadArticles({ scrollTop: true, showLoading: false, mode: state.kbSearchMode });
    };
    $("#btnPrev").onclick = () => {
      if (state.page > 1) goPage(state.page - 1);
    };
    $("#btnNext").onclick = () => goPage(state.page + 1);
    const jump = () => {
      const raw = $("#pageJump")?.value;
      if (raw === "" || raw == null) return;
      goPage(raw);
    };
    $("#btnJump").onclick = jump;
    $("#pageJump").onkeydown = (e) => {
      if (e.key === "Enter") jump();
    };
    if (state._pendingQ) {
      $("#kbQ").value = state._pendingQ;
      state._pendingQ = null;
    }
    await Promise.all([loadArticles(), loadRecent()]);
  }

  /* -------- 添加知识弹窗 -------- */
  function openKbModal() {
    state.severity = "指南";
    state.pendingFiles = [];
    $("#fldTitle").value = "";
    $("#fldCategory").value = state.category !== "all" ? state.category : "";
    $("#fldTags").value = "";
    $("#fldContent").value = "";
    $("#fldFiles").value = "";
    renderDzFiles();
    resetFlow();
    $("#sevRow").querySelectorAll(".sev-card").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.sev === "指南");
    });
    $("#kbModal").classList.remove("hidden");
    $("#kbModal").setAttribute("aria-hidden", "false");
    const body = document.querySelector(".kb-modal-body");
    if (body) body.scrollTop = 0;
    // 刷新已入库文件名单，用于拦截重复上传
    refreshKbMeta().catch(() => {});
  }

  function closeKbModal() {
    if (state.flowTimer) {
      clearInterval(state.flowTimer);
      state.flowTimer = null;
    }
    $("#kbModal").classList.add("hidden");
    $("#kbModal").setAttribute("aria-hidden", "true");
    $("#kbModalCreate").disabled = false;
    const cancel = $("#kbModalCancel");
    if (cancel) cancel.disabled = false;
  }

  function resetFlow() {
    if (state.flowTimer) {
      clearInterval(state.flowTimer);
      state.flowTimer = null;
    }
    $("#flowTrack").querySelectorAll(".flow-step").forEach((el) => {
      el.classList.remove("active", "done");
    });
    $("#flowTrack").querySelectorAll(".flow-line").forEach((el) => {
      el.classList.remove("on", "run");
    });
    const bar = $("#flowProgressBar");
    if (bar) bar.style.width = "0%";
    const pct = $("#flowPctLabel");
    if (pct) pct.textContent = "0%";
    const detail = $("#flowDetail");
    if (detail) detail.textContent = "";
    const msg = $("#flowMsg");
    msg.className = "flow-msg";
    msg.textContent = "选择文件后点击「创建」，可实时查看后端进度";
  }

  function setFlowStep(idx, status) {
    $("#flowTrack").querySelectorAll(".flow-step").forEach((el) => {
      const n = Number(el.dataset.step);
      el.classList.remove("active", "done");
      if (n < idx) el.classList.add("done");
      else if (n === idx && status === "active") el.classList.add("active");
      else if (n === idx && status === "done") el.classList.add("done");
      else if (status === "done" && n <= idx) el.classList.add("done");
    });
    $("#flowTrack").querySelectorAll(".flow-line").forEach((el) => {
      const n = Number(el.dataset.line);
      el.classList.remove("on", "run");
      if (n < idx) el.classList.add("on");
      else if (n === idx && status === "active") el.classList.add("run");
      else if (status === "done" && n <= idx) el.classList.add("on");
    });
  }

  function applyIngestStatus(st) {
    const step = Math.max(0, Math.min(3, Number(st.step || 1) - 1));
    const percent = Math.max(0, Math.min(100, Number(st.percent || 0)));
    const running = !!st.running;
    const doneOk = st.ok === true && !running;
    const failed = st.ok === false && !running;

    if (doneOk) {
      setFlowStep(3, "done");
    } else if (failed) {
      setFlowStep(step, "active");
    } else {
      setFlowStep(step, "active");
    }

    const bar = $("#flowProgressBar");
    if (bar) bar.style.width = percent + "%";
    const pct = $("#flowPctLabel");
    if (pct) pct.textContent = percent + "%";

    const msg = $("#flowMsg");
    msg.className = "flow-msg" + (failed ? " err" : doneOk ? " ok" : "");
    msg.textContent = st.message || (running ? "入库进行中…" : "待命");
    const detail = $("#flowDetail");
    if (detail) detail.textContent = st.detail || st.error || "";
  }

  async function pollIngestUntilDone() {
    const started = Date.now();
    while (Date.now() - started < 30 * 60 * 1000) {
      let st;
      try {
        st = await api("/api/kb/ingest/status");
      } catch (err) {
        await new Promise((r) => setTimeout(r, 800));
        continue;
      }
      applyIngestStatus(st);
      if (!st.running) {
        if (st.ok === true) return st;
        throw new Error(st.error || st.message || "入库失败");
      }
      await new Promise((r) => setTimeout(r, 600));
    }
    throw new Error("入库超时，请查看服务端日志");
  }

  function renderDzFiles() {
    const box = $("#dzFiles");
    const dz = $("#dropzone");
    if (!state.pendingFiles.length) {
      box.innerHTML = "";
      dz.classList.remove("has-files");
      return;
    }
    dz.classList.add("has-files");
    box.innerHTML = state.pendingFiles
      .map(
        (f, i) => `
      <li>
        <span>📎 ${esc(f.name)} · ${(f.size / 1024).toFixed(1)} KB</span>
        <button type="button" data-i="${i}" aria-label="移除">×</button>
      </li>`
      )
      .join("");
    box.querySelectorAll("button").forEach((btn) => {
      btn.onclick = (e) => {
        e.stopPropagation();
        state.pendingFiles.splice(Number(btn.dataset.i), 1);
        renderDzFiles();
      };
    });
  }

  function applySuggestion(sug) {
    if (!sug) return;
    const setIfEmpty = (sel, val) => {
      const el = $(sel);
      if (!el) return;
      if (!el.value.trim() && val) el.value = val;
    };
    setIfEmpty("#fldTitle", sug.title);
    setIfEmpty("#fldCategory", sug.category);
    setIfEmpty("#fldTags", sug.tags);
    setIfEmpty("#fldContent", sug.content);
    const kind = sug.kind || sug.severity || "指南";
    state.severity = kind;
    $("#sevRow")?.querySelectorAll(".sev-card").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.sev === kind);
    });
    const msg = $("#flowMsg");
    if (msg) {
      msg.className = "flow-msg ok";
      msg.textContent = `已自动识别：${sug.title || ""} · 标签 ${sug.tags || ""}`;
    }
  }

  async function autofillFromFiles(files) {
    if (!files?.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    try {
      const res = await fetch("/api/kb/suggest", { method: "POST", body: fd });
      const data = await res.json();
      if (data.ok && data.suggestion) applySuggestion(data.suggestion);
    } catch (err) {
      console.warn("suggest failed", err);
      // 退化：仅用文件名填标题
      const stem = files[0].name.replace(/\.[^.]+$/, "");
      applySuggestion({ title: stem, tags: "手册", category: "使用指南", kind: "指南", content: "" });
    }
  }

  function addPendingFiles(fileList) {
    const allow = [".pdf", ".doc", ".docx", ".md", ".txt"];
    const pool = [
      ...(state.kbMeta?.sources || []),
      ...(state.kbMeta?.markdown_files || []),
    ].map(normalizeFileKey);

    const isDup = (fileName) => {
      const key = normalizeFileKey(fileName);
      const stem = key.replace(/\.[^.]+$/, "");
      if (state.pendingFiles.some((x) => normalizeFileKey(x.name) === key)) return true;
      return pool.some((e) => {
        const base = e.split(/[\\/]/).pop();
        const eStem = base.replace(/\.[^.]+$/, "");
        return base === key || eStem === stem;
      });
    };

    const added = [];
    const skipped = [];
    [...fileList].forEach((f) => {
      const ext = "." + (f.name.split(".").pop() || "").toLowerCase();
      if (!allow.includes(ext)) return;
      if (isDup(f.name)) {
        skipped.push(f.name);
        return;
      }
      state.pendingFiles.push(f);
      added.push(f);
    });
    renderDzFiles();
    const msg = $("#flowMsg");
    if (skipped.length && msg) {
      msg.className = "flow-msg err";
      msg.textContent = `以下文件已在知识库中，不能重复添加：${skipped.join("、")}`;
    }
    if (added.length) autofillFromFiles(added);
  }

  async function submitKbArticle() {
    const title = $("#fldTitle").value.trim();
    const contentText = $("#fldContent").value.trim();
    if (!title && !contentText && !state.pendingFiles.length) {
      const msg = $("#flowMsg");
      msg.className = "flow-msg err";
      msg.textContent = "请至少填写标题/正文，或拖拽上传文件";
      return;
    }
    if (!title && state.pendingFiles.length) {
      $("#fldTitle").value = state.pendingFiles[0].name.replace(/\.[^.]+$/, "");
    }

    const fd = new FormData();
    fd.append("user_id", USER_ID);
    fd.append("title", $("#fldTitle").value.trim() || "新知识条目");
    fd.append("category", $("#fldCategory").value.trim());
    fd.append("tags", $("#fldTags").value.trim());
    fd.append("severity", state.severity);
    fd.append("content", contentText);
    state.pendingFiles.forEach((f) => fd.append("files", f));

    const btn = $("#kbModalCreate");
    btn.disabled = true;
    const cancel = $("#kbModalCancel");
    if (cancel) cancel.disabled = true;
    resetFlow();
    setFlowStep(0, "active");
    $("#flowMsg").className = "flow-msg";
    $("#flowMsg").textContent = "任务已提交，正在同步真实进度…";
    if ($("#flowProgressBar")) $("#flowProgressBar").style.width = "2%";
    if ($("#flowPctLabel")) $("#flowPctLabel").textContent = "2%";

    try {
      const res = await fetch("/api/kb/article", { method: "POST", body: fd });
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || "创建失败");
      const st = await pollIngestUntilDone();
      applyIngestStatus({ ...st, running: false, ok: true, percent: 100, step: 4 });
      await refreshKbMeta();
      state.page = 1;
      if (state.view === "kb") {
        renderMid();
        await loadArticles();
      }
      state.pendingFiles = [];
      renderDzFiles();
      setTimeout(() => closeKbModal(), 1000);
    } catch (err) {
      $("#flowMsg").className = "flow-msg err";
      $("#flowMsg").textContent = "失败：" + err.message;
      btn.disabled = false;
      if (cancel) cancel.disabled = false;
    }
  }

  function bindKbModal() {
    $("#kbModalClose").onclick = closeKbModal;
    $("#kbModalCancel").onclick = closeKbModal;
    $("#kbModalCreate").onclick = submitKbArticle;
    // 禁止点击遮罩关闭，只能用取消 / 右上角叉
    $("#sevRow").querySelectorAll(".sev-card").forEach((btn) => {
      btn.onclick = () => {
        state.severity = btn.dataset.sev;
        $("#sevRow").querySelectorAll(".sev-card").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
      };
    });
    const dz = $("#dropzone");
    const fileInput = $("#fldFiles");
    dz.onclick = () => fileInput.click();
    fileInput.onchange = () => addPendingFiles(fileInput.files || []);
    ["dragenter", "dragover"].forEach((ev) => {
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        dz.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((ev) => {
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        dz.classList.remove("dragover");
      });
    });
    dz.addEventListener("drop", (e) => {
      addPendingFiles(e.dataTransfer?.files || []);
    });
  }

  function showKbGridLoading(msg = "检索中…") {
    const grid = $("#cardGrid");
    if (!grid) return;
    grid.innerHTML = `
      <div class="kb-grid-loading">
        <div class="kb-loading-bar" aria-hidden="true"></div>
        <p>${esc(msg)}</p>
        <div class="kb-skeleton-grid">
          ${Array.from({ length: 6 })
            .map(() => `<div class="kb-skeleton-card"></div>`)
            .join("")}
        </div>
      </div>`;
  }

  function setKbSearchBusy(on, hint) {
    state.kbSearchBusy = on;
    const btnKw = $("#btnKw");
    const btnVec = $("#btnVec");
    if (btnKw) btnKw.disabled = on;
    if (btnVec) btnVec.disabled = on;
    const pager = document.querySelector(".kb-pager");
    if (pager) pager.classList.toggle("semantic-pending", on && hint?.includes("语义"));
  }

  function beginKbSearch(hint = "检索中…") {
    showKbGridLoading(hint);
    setKbSearchBusy(true, hint);
  }

  function renderArticleCards(items, grid) {
    if (!items?.length) {
      grid.innerHTML = `<div class="empty">暂无知识卡片</div>`;
      return;
    }
    grid.innerHTML = items
      .map((a, idx) => {
        const kind = a.kind || a.severity || "指南";
        const tone = a.tone || ({ 指南: "guide", 规格: "spec", 排障: "fix" }[kind] || "guide");
        const readMin = Math.max(1, Math.ceil((a.char_len || 0) / 400));
        const hls = a.highlights || [];
        const hlHtml = hls.length
          ? `<ul class="hl-list">${hls
              .slice(0, 3)
              .map((h) => `<li>${esc(h)}</li>`)
              .join("")}</ul>`
          : `<div class="summary">${markTitleWords(cleanText(a.summary), a.title)}</div>`;
        return `
        <div class="card-tilt">
        <article class="card tone-${tone} stagger-in" data-id="${esc(a.id)}" style="--stagger-delay:${idx * 45}ms">
          <div class="card-top">
            <span class="pill ${esc(kind)}">${esc(kind)}</span>
            <span class="pill cat">${esc(a.doc_name || a.category || "")}</span>
            ${a.merged_count > 1 ? `<span class="pill cat">已整合 ${a.merged_count}</span>` : ""}
          </div>
          <h3>${esc(a.title)}</h3>
          ${hlHtml}
          <div class="card-foot">
            <span>${esc(a.source || "")}</span>
            <span>${a.char_len || 0} 字 · 约${readMin}分钟</span>
          </div>
        </article>
        </div>`;
      })
      .join("");
    grid.querySelectorAll(".card").forEach((el) => {
      el.onclick = () => openArticle(el.dataset.id);
    });
    bindCardTilt(grid);
  }

  function buildPageList(current, total) {
    if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
    const set = new Set([1, total, current, current - 1, current + 1, current - 2, current + 2]);
    const nums = [...set].filter((n) => n >= 1 && n <= total).sort((a, b) => a - b);
    const out = [];
    for (let i = 0; i < nums.length; i++) {
      if (i > 0 && nums[i] - nums[i - 1] > 1) out.push("…");
      out.push(nums[i]);
    }
    return out;
  }

  function renderPager(page, pages, total) {
    const pagesBox = $("#pagerPages");
    const info = $("#pageInfo");
    const jump = $("#pageJump");
    const prev = $("#btnPrev");
    const next = $("#btnNext");
    if (info) info.textContent = `第 ${page}/${pages} 页 · 共 ${total} 条`;
    if (jump) {
      jump.max = String(pages);
      jump.placeholder = String(page);
      jump.value = "";
    }
    if (prev) prev.disabled = page <= 1;
    if (next) next.disabled = page >= pages;
    if (!pagesBox) return;
    pagesBox.innerHTML = buildPageList(page, pages)
      .map((item) => {
        if (item === "…") return `<span class="pager-ellipsis">…</span>`;
        return `<button class="pager-page ${item === page ? "active" : ""}" type="button" data-page="${item}">${item}</button>`;
      })
      .join("");
    pagesBox.querySelectorAll(".pager-page").forEach((btn) => {
      btn.onclick = () => {
        const p = Number(btn.dataset.page);
        if (!p || p === state.page) return;
        state.page = p;
        loadArticles({ scrollTop: true, showLoading: false, mode: state.kbSearchMode });
      };
    });
  }

  async function loadArticles(opts = {}) {
    const reqId = opts.reqId ?? ++state.kbSearchReq;
    const mode = opts.mode || state.kbSearchMode || "keyword";
    if (opts.mode) state.kbSearchMode = mode;
    const q = $("#kbQ")?.value || "";
    const grid = $("#cardGrid");
    if (!grid) return;
    if (opts.showLoading && !grid.querySelector(".kb-grid-loading")) {
      showKbGridLoading(mode === "semantic" ? "语义检索中…" : "检索中…");
    }
    const data = await api(
      `/api/kb/articles?category=${encodeURIComponent(state.category)}&q=${encodeURIComponent(q)}&sort=${state.sort}&page=${state.page}&page_size=12&mode=${encodeURIComponent(mode)}`
    );
    if (reqId !== state.kbSearchReq) return;
    if (!data.items?.length) {
      grid.innerHTML = `<div class="empty">暂无知识卡片</div>`;
    } else {
      renderArticleCards(data.items, grid);
    }
    let pages = Math.max(1, Math.ceil((data.total || 0) / (data.page_size || 12)));
    if (state.page > pages) {
      state.page = pages;
      return loadArticles({ ...opts, reqId, showLoading: false });
    }
    const page = data.page || state.page;
    renderPager(page, pages, data.total || 0);
    const info = $("#pageInfo");
    if (info && mode === "semantic" && data.hybrid) {
      info.textContent = `${info.textContent} · 语义增强`;
    }
    if (opts.scrollTop && content) {
      const gridTop = grid.getBoundingClientRect().top - content.getBoundingClientRect().top + content.scrollTop - 12;
      content.scrollTo({ top: Math.max(0, gridTop), behavior: "smooth" });
    }
  }

  async function loadRecent() {
    const data = await api(`/api/kb/recent?user_id=${USER_ID}`);
    const box = $("#recentBox");
    if (!box) return;
    if (!data.items?.length) {
      box.innerHTML = `<div class="empty">暂无浏览记录</div>`;
      return;
    }
    box.innerHTML = data.items
      .map(
        (r) => `
      <div class="recent-item" data-id="${esc(r.id)}" title="${esc(r.title)}">
        <span class="ri-title">${esc(r.title)}</span>
        <span class="ri-time">${esc((r.ts || "").slice(5, 16))}</span>
      </div>`
      )
      .join("");
    box.querySelectorAll(".recent-item").forEach((el) => {
      el.onclick = () => openArticle(el.dataset.id);
    });
  }

  async function openArticle(id) {
    const data = await api(`/api/kb/articles/${encodeURIComponent(id)}?user_id=${USER_ID}`);
    if (!data.ok) {
      alert(data.message || "未找到");
      return;
    }
    const a = data.item;
    $("#drawerTitle").textContent = a.title;
    const kind = a.kind || a.severity || "指南";
    const pills = [
      `<span class="meta-pill kind-${esc(kind)}">${esc(kind)}</span>`,
      a.category ? `<span class="meta-pill">${esc(a.category)}</span>` : "",
      a.doc_name || a.source
        ? `<span class="meta-pill soft">${esc(a.doc_name || a.source)}</span>`
        : "",
      a.char_len ? `<span class="meta-pill soft">${a.char_len} 字</span>` : "",
    ]
      .filter(Boolean)
      .join("");
    $("#drawerMeta").innerHTML = pills;
    // 优先用保留换行的原文，便于结构化排版
    $("#drawerBody").innerHTML = formatDrawerHtml(a.text || a.text_plain || "", a.title);
    drawer.classList.remove("hidden");
    drawer.setAttribute("aria-hidden", "false");
    const body = $("#drawerBody");
    if (body) body.scrollTop = 0;
    loadRecent();
  }

  async function renderDevices() {
    content.innerHTML = `<div class="page-pad"><div class="mod-rail" aria-hidden="true"></div><div class="kb-head"><h2>产品档案</h2><p>讯飞智能办公本全系设备规格与状态一览 · 悬停可感受立体光影。</p></div><div class="device-grid" id="devGrid"><div class="empty">加载中…</div></div></div>`;
    const data = await api("/api/devices");
    const items = data.items || [];
    $("#devGrid").innerHTML = items
      .map(
        (d, i) => {
          const isActive = d.status === "在售" || d.status === "active";
          return `
      <div class="device-card-3d" data-i="${i}">
        <div class="device-card" style="position:relative">
          <span class="device-status-dot ${isActive ? "active" : "inactive"}" title="${esc(d.status)}"></span>
          <span class="pill cat">${esc(d.tag)}</span>
          <h3>${esc(d.name)}</h3>
          <div style="color:var(--text-secondary);font-size:13px;margin-bottom:4px"><b style="color:var(--device-accent);font-variant-numeric:tabular-nums">${esc(d.price)}</b> · ${esc(d.status)}</div>
          <div class="hl">${(d.highlights || []).map((h) => `<span class="tag">${esc(h)}</span>`).join("")}</div>
        </div>
      </div>`;
        })
      .join("");
    bindCardTilt($("#devGrid"));
  }

  async function renderSettings() {
    content.innerHTML = `
      <div class="page-pad">
      <div class="mod-rail" aria-hidden="true"></div>
      <h2 style="margin-top:0;font-weight:750">系统设置</h2>
      <p style="margin:0 0 16px;color:var(--text-secondary);font-size:13px">流水线参数监控 · KPI 一目了然 · 精密灰调强调可控与可信</p>

      <div class="kpi-grid" id="kpiGrid">
        <div class="kpi-card"><div class="kpi-icon chunks"><svg class="kpi-ico-svg" viewBox="0 0 24 24"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="M3.3 7L12 12l8.7-5M12 22V12"/></svg></div><div class="kpi-body"><div class="kpi-label">Total Chunks</div><div class="kpi-value">--</div><div class="kpi-sub">知识库条目总数</div></div></div>
        <div class="kpi-card"><div class="kpi-icon dims"><svg class="kpi-ico-svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1l2.1-2.1M17 7l2.1-2.1"/></svg></div><div class="kpi-body"><div class="kpi-label">Vector Dims</div><div class="kpi-value">1024</div><div class="kpi-sub">BGE-large-zh-v1.5</div></div></div>
        <div class="kpi-card"><div class="kpi-icon updated"><svg class="kpi-ico-svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></div><div class="kpi-body"><div class="kpi-label">Last Ingest</div><div class="kpi-value" style="font-size:14px">--</div><div class="kpi-sub">最近入库时间</div></div></div>
        <div class="kpi-card"><div class="kpi-icon status"><svg class="kpi-ico-svg" viewBox="0 0 24 24"><path d="M20 6L9 17l-5-5"/></svg></div><div class="kpi-body"><div class="kpi-label">RAG Status</div><div class="kpi-value" style="font-size:14px;color:var(--success)">Active</div><div class="kpi-sub">检索增强已就绪</div></div></div>
      </div>

      <table class="settings-table" id="setTable"><tbody><tr><td>加载中…</td></tr></tbody></table>
      <h3 style="margin-top:24px;font-weight:700">我的笔记</h3>
      <div class="composer glass" style="margin-bottom:14px;border-radius:14px">
        <input id="noteInput" placeholder="记录一条培训笔记…" />
        <button class="btn" id="btnNote" type="button">保存</button>
      </div>
      <div id="notesBox"></div>
      </div>
    `;
    const [set, notes] = await Promise.all([
      api("/api/settings"),
      api(`/api/notes?user_id=${USER_ID}`),
    ]);
    const s = set.settings || {};

    // Render settings table with toggle detection
    const rows = Object.entries(s).map(([k, v]) => {
      const isBool = v === true || v === false || v === "true" || v === "false";
      const isOn = v === true || v === "true";
      let valHtml;
      if (isBool) {
        valHtml = `<label class="toggle-switch"><input type="checkbox" ${isOn ? "checked" : ""} disabled><span class="toggle-slider"></span></label>`;
      } else if (typeof v === "string" && (v.includes("/") || v.includes("\\"))) {
        valHtml = `<code style="font-size:12px;background:var(--surface-alt);padding:3px 8px;border-radius:6px">${esc(v)}</code>`;
      } else {
        valHtml = esc(String(v));
      }
      return `<tr><th>${esc(k)}</th><td>${valHtml}</td></tr>`;
    }).join("");

    // Group settings
    const groups = {
      "流水线参数": ["parse", "chunk", "embed", "ingest"],
      "向量与检索": ["vector", "retrieval", "milvus", "bge", "rerank", "top_k"],
      "存储与数据": ["mysql", "storage", "data", "upload"],
    };
    let groupedRows = rows;
    // Simple prefix-based grouping
    const grouped = {};
    const ungrouped = [];
    Object.entries(s).forEach(([k, v]) => {
      let found = false;
      for (const [group, prefixes] of Object.entries(groups)) {
        if (prefixes.some((p) => k.toLowerCase().includes(p))) {
          if (!grouped[group]) grouped[group] = [];
          grouped[group].push([k, v]);
          found = true;
          break;
        }
      }
      if (!found) ungrouped.push([k, v]);
    });

    let tableHtml = "";
    for (const [group, entries] of Object.entries(grouped)) {
      if (!entries.length) continue;
      tableHtml += `<tr class="settings-group-title"><td colspan="2">${group}</td></tr>`;
      entries.forEach(([k, v]) => {
        const isBool = v === true || v === false || v === "true" || v === "false";
        const isOn = v === true || v === "true";
        let valHtml;
        if (isBool) {
          valHtml = `<label class="toggle-switch"><input type="checkbox" ${isOn ? "checked" : ""} disabled><span class="toggle-slider"></span></label>`;
        } else if (typeof v === "string" && (v.includes("/") || v.includes("\\"))) {
          valHtml = `<code style="font-size:12px;background:var(--surface-alt);padding:3px 8px;border-radius:6px">${esc(v)}</code>`;
        } else {
          valHtml = esc(String(v));
        }
        tableHtml += `<tr><th>${esc(k)}</th><td>${valHtml}</td></tr>`;
      });
    }
    if (ungrouped.length) {
      tableHtml += `<tr class="settings-group-title"><td colspan="2">其他设置</td></tr>`;
      ungrouped.forEach(([k, v]) => {
        tableHtml += `<tr><th>${esc(k)}</th><td>${esc(String(v))}</td></tr>`;
      });
    }
    $("#setTable").querySelector("tbody").innerHTML = tableHtml || rows;

    // Update KPI cards with real data
    const kpiGrid = $("#kpiGrid");
    if (kpiGrid && state.kbMeta) {
      const vals = kpiGrid.querySelectorAll(".kpi-value");
      if (vals[0]) vals[0].textContent = state.kbMeta.total || 0;
      if (vals[2]) vals[2].textContent = (state.kbMeta.pipeline?.steps?.[3]?.status || "N/A");
    }

    renderNotes(notes);
    $("#btnNote").onclick = async () => {
      const contentText = $("#noteInput").value.trim();
      if (!contentText) return;
      await api("/api/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_id: USER_ID, content: contentText }),
      });
      $("#noteInput").value = "";
      renderNotes(await api(`/api/notes?user_id=${USER_ID}`));
    };
  }

  function renderNotes(notes) {
    const items = notes.items || notes.notes || (Array.isArray(notes) ? notes : []);
    const box = $("#notesBox");
    if (!box) return;
    if (!items.length) {
      box.innerHTML = `<div class="empty-illust">
        <svg viewBox="0 0 24 24" width="48" height="48" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>
        <p>写下第一条培训笔记</p>
      </div>`;
      return;
    }
    box.innerHTML = `<div class="notes-grid">${items
      .map((n) => {
        const text = esc(n.content || n.text || n);
        const ts = esc((n.ts || "").slice(0, 19));
        return `<div class="note-card"><div class="note-text">${text}</div><div class="note-time">${ts}</div></div>`;
      })
      .join("")}</div>`;
  }

  async function refreshKbMeta() {
    state.kbMeta = await api("/api/kb/meta");
    $("#traceInfo").textContent = `RAG · ${state.kbMeta.total || 0} chunks · ${state.kbMeta.pipeline?.steps?.[3]?.status || "rag_kb"}`;
  }

  function bind() {
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.onclick = () => setView(btn.dataset.view);
    });
    $("#btnClearChat").onclick = () => {
      if (!state.activeSession) {
        setBadge(0);
        renderMid();
        renderMain();
        return;
      }
      state.activeSession.messages = [];
      syncSessionMeta(state.activeSession);
      setBadge(0);
      renderMid();
      renderMain();
    };
    const contrastBtn = $("#btnContrast");
    if (contrastBtn) {
      let on = false;
      try {
        on = localStorage.getItem("spark_contrast") === "1";
      } catch (_) {}
      setContrast(on);
      contrastBtn.onclick = () => {
        const next = document.documentElement.dataset.contrast !== "on";
        setContrast(next);
      };
    }
    $("#drawerClose").onclick = () => drawer.classList.add("hidden");
    drawer.addEventListener("click", (e) => {
      if (e.target === drawer) drawer.classList.add("hidden");
    });
    ensureImageLightbox();
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeImagePreview();
    });
    bindKbModal();
    tickClock();
    setInterval(tickClock, 1000);
  }

  async function boot() {
    bind();
    setView("chat");
    try {
      await refreshKbMeta();
      const health = await api("/api/health");
      $("#userName").textContent = USER_ID;
      $("#traceInfo").textContent = `RAG · ${health.chunk_count || 0} chunks · ${health.collection}`;
      api("/api/assistant/init", { method: "POST" }).catch((err) => console.warn(err));
    } catch (err) {
      console.warn(err);
    }
  }

  boot();
})();
