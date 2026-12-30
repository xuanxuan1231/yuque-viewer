/* 语雀文章只读分析 · 前端逻辑（原生 JS，无外部依赖） */
(() => {
  'use strict';

  // ======================================================================
  // 基础工具
  // ======================================================================
  const $ = (sel, root = document) => root.querySelector(sel);

  const ICON = {
    download: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/></svg>',
    search: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    chevron: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>',
    external: '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>',
  };

  function svgIcon(name) {
    const tpl = document.createElement('template');
    tpl.innerHTML = ICON[name] || '';
    return tpl.content.firstChild;
  }

  function append(node, kids) {
    for (const kid of kids) {
      if (kid === null || kid === undefined || kid === false || kid === '') continue;
      if (Array.isArray(kid)) append(node, kid);
      else if (kid instanceof Node) node.appendChild(kid);
      else node.appendChild(document.createTextNode(String(kid)));
    }
  }

  /** 创建元素：文本子节点一律走 createTextNode，默认防注入。 */
  function h(tag, attrs, ...kids) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const key of Object.keys(attrs)) {
        const val = attrs[key];
        if (val === null || val === undefined || val === false) continue;
        if (key === 'class') node.className = val;
        else if (key === 'dataset') {
          for (const dk of Object.keys(val)) {
            if (val[dk] !== null && val[dk] !== undefined) node.dataset[dk] = String(val[dk]);
          }
        } else if (key === 'style' && typeof val === 'object') {
          Object.assign(node.style, val);
        } else if (key === 'on' && typeof val === 'object') {
          for (const ev of Object.keys(val)) node.addEventListener(ev, val[ev]);
        } else if (key === 'value') {
          node.value = val;
        } else if (key === 'checked' || key === 'disabled' || key === 'selected' || key === 'hidden') {
          node[key] = !!val;
        } else if (val === true) {
          node.setAttribute(key, '');
        } else {
          node.setAttribute(key, String(val));
        }
      }
    }
    append(node, kids);
    return node;
  }

  const pad2 = (n) => String(n).padStart(2, '0');

  /** 统一按北京时间（UTC+8）展示，不依赖浏览器本地时区。 */
  function fmtTime(iso, withSeconds = false) {
    if (iso === null || iso === undefined || iso === '') return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso).replace('T', ' ').slice(0, 19);
    const bj = new Date(d.getTime() + 8 * 3600 * 1000);
    let s = bj.getUTCFullYear() + '-' + pad2(bj.getUTCMonth() + 1) + '-' + pad2(bj.getUTCDate()) +
      ' ' + pad2(bj.getUTCHours()) + ':' + pad2(bj.getUTCMinutes());
    if (withSeconds) s += ':' + pad2(bj.getUTCSeconds());
    return s;
  }

  function fmtNum(v) {
    if (v === null || v === undefined || v === '') return '—';
    const n = Number(v);
    if (!Number.isFinite(n)) return String(v);
    return n.toLocaleString('zh-CN');
  }

  function fmtPlain(v) {
    return v === null || v === undefined || v === '' ? '—' : String(v);
  }

  function safeUrl(u) {
    if (typeof u !== 'string') return null;
    const s = u.trim();
    if (!s) return null;
    if (/^https?:\/\//i.test(s)) return s;
    if (s.startsWith('//')) return 'https:' + s;
    return null;
  }

  function sortName(v) {
    return String(v || '');
  }

  function shortRole(role) {
    const r = String(role || '');
    const map = {
      '评论中被提及': '评论提及',
      'Watch 用户（action=watch）': 'Watch',
      'Follow 用户（action=follow）': 'Follow',
    };
    return map[r] || r;
  }

  /** 把语雀部门原始路径格式化为可读文本：'北大附中-教师-高中部' → '北大附中 - 教师 - 高中部'。 */
  function fmtDept(raw) {
    const s = String(raw === null || raw === undefined ? '' : raw).trim();
    if (!s) return '';
    return s.split('-').map((x) => x.trim()).filter(Boolean).join(' - ');
  }

  /** 用户全部部门（原始路径 + 可读文本）；优先多部门字段 departments，兼容旧报告只有 department 的情况。 */
  function userDepts(u) {
    if (!u) return [];
    const raw = Array.isArray(u.departments) ? u.departments.filter((x) => typeof x === 'string' && x.trim()) : [];
    const disp = Array.isArray(u.departments_display) ? u.departments_display : null;
    const out = [];
    for (let i = 0; i < raw.length; i++) {
      const r = raw[i].trim();
      const t = (disp && typeof disp[i] === 'string' && disp[i].trim()) ? disp[i].trim() : fmtDept(r);
      if (t) out.push({ raw: r, text: t });
    }
    if (!out.length && u.department) {
      const r = String(u.department).trim();
      const t = fmtDept(r) || r;
      if (r) out.push({ raw: r, text: t });
    }
    return out;
  }

  /** 最具体的部门（去掉已被更长路径包含的上级路径，如“北大附中”），用于表格紧凑展示。 */
  function leafDepts(u) {
    const all = userDepts(u);
    const leaves = all.filter((d) => !all.some((o) => o.raw !== d.raw && o.raw.indexOf(d.raw + '-') === 0));
    return leaves.length ? leaves : all;
  }

  function deptText(u) {
    if (!u) return '未知';
    if (u.department_status === 'known') {
      const leaves = leafDepts(u);
      if (leaves.length) return leaves.map((d) => d.text).join('；');
      return u.department || '已知';
    }
    return u.department_status === 'not_filled' ? '未填写' : '未知';
  }

  // ======================================================================
  // 头像
  // ======================================================================
  function avatarEl(u, size = '') {
    const user = u || {};
    const label = String(user.display_name || user.name || user.login || '?').trim();
    const ch = (Array.from(label)[0] || '?').toUpperCase();
    const idNum = Number(user.id) || 0;
    const node = h('span', { class: 'avatar' + (size ? ' avatar-' + size : '') + ' av-' + (Math.abs(idNum) % 6), 'aria-hidden': 'true' }, ch);
    const src = safeUrl(user.avatar_url);
    if (src) {
      const img = h('img', { src: src, alt: '', loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer' });
      img.addEventListener('error', () => img.remove());
      node.appendChild(img);
    }
    return node;
  }

  // ======================================================================
  // 正文 HTML 清洗（白名单，保留语雀排版所需的少量标签 / 属性）
  // ======================================================================
  const ALLOWED_TAGS = new Set([
    'DIV', 'P', 'SPAN', 'STRONG', 'B', 'EM', 'I', 'U', 'S', 'DEL', 'CODE', 'PRE',
    'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'UL', 'OL', 'LI', 'BLOCKQUOTE', 'A', 'IMG',
    'BR', 'HR', 'DETAILS', 'SUMMARY', 'TABLE', 'THEAD', 'TBODY', 'TFOOT', 'TR', 'TD', 'TH',
    'FIGURE', 'FIGCAPTION', 'SECTION', 'ARTICLE', 'MARK', 'SUB', 'SUP', 'SMALL',
  ]);
  const DROP_TAGS = new Set([
    'SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'FORM', 'INPUT', 'BUTTON', 'TEXTAREA',
    'SELECT', 'OPTION', 'LINK', 'META', 'BASE', 'SVG', 'MATH', 'TEMPLATE', 'NOSCRIPT',
    'VIDEO', 'AUDIO', 'SOURCE', 'CANVAS', 'DIALOG', 'SLOT',
  ]);
  const KEEP_CLASSES = new Set(['ne-alert', 'lake-collapse', 'ne-bookmark', 'ne-image', 'ne-p']);
  const STYLE_PROPS = new Set([
    'color', 'background-color', 'background-image', 'font-size', 'font-weight', 'text-align',
    '-webkit-background-clip', '-webkit-text-fill-color', 'background-clip',
  ]);

  function cleanStyle(style) {
    const out = [];
    for (const part of String(style || '').split(';')) {
      const i = part.indexOf(':');
      if (i < 0) continue;
      const prop = part.slice(0, i).trim().toLowerCase();
      const val = part.slice(i + 1).trim();
      if (!STYLE_PROPS.has(prop) || !val) continue;
      if (/url\s*\(|expression|javascript:|@import/i.test(val)) continue;
      if (prop === 'background-image' && !/gradient\(/i.test(val)) continue;
      out.push(prop + ': ' + val);
    }
    return out.join('; ');
  }

  function sanitizeHtml(html) {
    const doc = new DOMParser().parseFromString(String(html || ''), 'text/html');
    const out = document.createElement('div');

    const walk = (node, target) => {
      if (node.nodeType === Node.TEXT_NODE) {
        target.appendChild(document.createTextNode(node.nodeValue || ''));
        return;
      }
      if (node.nodeType !== Node.ELEMENT_NODE) return;
      const tag = node.tagName.toUpperCase();
      if (DROP_TAGS.has(tag)) return;
      if (!ALLOWED_TAGS.has(tag)) {
        for (const ch of Array.from(node.childNodes)) walk(ch, target);
        return;
      }
      const el = document.createElement(tag.toLowerCase());

      if (tag === 'A') {
        const href = safeUrl(node.getAttribute('href'));
        if (href) {
          el.setAttribute('href', href);
          el.setAttribute('target', '_blank');
          el.setAttribute('rel', 'noopener noreferrer nofollow');
        }
      } else if (tag === 'IMG') {
        const src = safeUrl(node.getAttribute('src'));
        if (!src) return;
        el.setAttribute('src', src);
        el.setAttribute('loading', 'lazy');
        el.setAttribute('decoding', 'async');
        el.setAttribute('referrerpolicy', 'no-referrer');
        const alt = node.getAttribute('alt');
        if (alt) el.setAttribute('alt', alt);
        const w = parseInt(node.getAttribute('width') || '', 10);
        if (Number.isFinite(w) && w > 0 && w <= 2000) el.setAttribute('width', String(w));
      } else if (tag === 'TD' || tag === 'TH') {
        for (const a of ['colspan', 'rowspan']) {
          const v = node.getAttribute(a);
          if (v && /^\d{1,2}$/.test(v)) el.setAttribute(a, v);
        }
      } else if (tag === 'DETAILS') {
        if (node.hasAttribute('open')) el.setAttribute('open', '');
      }

      const cls = node.getAttribute('class');
      if (cls) {
        const kept = cls.split(/\s+/).filter((c) => KEEP_CLASSES.has(c));
        if (kept.length) el.setAttribute('class', kept.join(' '));
      }
      const dtype = node.getAttribute('data-type');
      if (dtype && /^[a-z0-9_-]{1,24}$/i.test(dtype)) el.setAttribute('data-type', dtype);
      const st = cleanStyle(node.getAttribute('style'));
      if (st) el.setAttribute('style', st);

      for (const ch of Array.from(node.childNodes)) walk(ch, el);
      target.appendChild(el);
    };

    for (const ch of Array.from(doc.body.childNodes)) walk(ch, out);
    return out;
  }

  function escapeHtml(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  /** 简易 Markdown 渲染（仅在缺少 body_html 时兜底），输出仍经过白名单清洗。 */
  function markdownLite(md) {
    const lines = String(md || '').replace(/\r\n?/g, '\n').split('\n');
    const out = [];
    let inCode = false;
    let codeBuf = [];
    let listType = null;
    let alertType = null;

    const inline = (text) => {
      let s = escapeHtml(text);
      s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
      s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, url) => (/^https?:\/\//i.test(url) ? '<img src="' + url + '" alt="' + alt + '">' : m));
      s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, txt, url) => (/^https?:\/\//i.test(url) ? '<a href="' + url + '">' + txt + '</a>' : m));
      s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
      s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
      s = s.replace(/~~([^~]+)~~/g, '<del>$1</del>');
      return s;
    };
    const closeList = () => {
      if (listType) { out.push('</' + listType + '>'); listType = null; }
    };
    const closeAlert = () => {
      if (alertType) { out.push('</div>'); alertType = null; }
    };

    for (const raw of lines) {
      const line = raw;
      if (/^```/.test(line.trim())) {
        if (inCode) { out.push('<pre><code>' + escapeHtml(codeBuf.join('\n')) + '</code></pre>'); codeBuf = []; inCode = false; }
        else { closeList(); closeAlert(); inCode = true; }
        continue;
      }
      if (inCode) { codeBuf.push(line); continue; }

      const alertOpen = line.match(/^:::\s*(\w+)\s*$/);
      if (alertOpen) {
        closeList();
        if (alertType) { closeAlert(); }
        else { alertType = alertOpen[1].toLowerCase(); out.push('<div class="ne-alert" data-type="' + escapeHtml(alertType) + '">'); }
        continue;
      }
      if (/^:::\s*$/.test(line.trim())) { closeList(); closeAlert(); continue; }
      if (!line.trim()) { closeList(); continue; }

      const heading = line.match(/^(#{1,4})\s+(.*)$/);
      if (heading) {
        closeList();
        const lv = heading[1].length;
        out.push('<h' + lv + '>' + inline(heading[2]) + '</h' + lv + '>');
        continue;
      }
      if (/^\s*([-*_])\s*\1\s*\1[\s\-*_]*$/.test(line)) { closeList(); out.push('<hr>'); continue; }
      const quote = line.match(/^>\s?(.*)$/);
      if (quote) { closeList(); out.push('<blockquote>' + inline(quote[1]) + '</blockquote>'); continue; }
      const ul = line.match(/^\s*[-*+]\s+(.*)$/);
      const ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
      if (ul || ol) {
        const type = ul ? 'ul' : 'ol';
        if (listType !== type) { closeList(); out.push('<' + type + '>'); listType = type; }
        out.push('<li>' + inline((ul || ol)[1]) + '</li>');
        continue;
      }
      closeList();
      out.push('<p>' + inline(line) + '</p>');
    }
    if (inCode) out.push('<pre><code>' + escapeHtml(codeBuf.join('\n')) + '</code></pre>');
    closeList();
    closeAlert();
    return out.join('\n');
  }

  // ======================================================================
  // 全局状态
  // ======================================================================
  const STORE_KEYS = {
    historyIndex: 'yuque.viewer.history.v1',
    recordPrefix: 'yuque.viewer.record.v1.',
    activeRecord: 'yuque.viewer.activeRecord.v1',
    credMode: 'yuque.viewer.credMode.v1',
    credToken: 'yuque.viewer.cred.token.v1',
    credCookie: 'yuque.viewer.cred.cookie.v1',
  };
  const MAX_HISTORY = 12;
  const CRED_MODES = ['session', 'local', 'memory'];

  const state = {
    report: null,
    markdown: '',
    articleMarkdown: '',
    base: 'yuque-report',
    tab: 'content',
    contentMode: 'rendered',
    activeRecordId: null,
    savedAt: null,
    history: [],
    userById: new Map(),
    haystack: new Map(),
    user: { query: '', role: 'all', dept: 'all', deptPath: 'all', loc: 'all', sort: 'relevance', limit: 30, expanded: new Set() },
    readers: { view: 'timeline', query: '', order: 'newest', limit: 50, expanded: new Set() },
    versionsVisible: 25,
  };
  let userUI = null; // 用户页 DOM 引用（避免输入时重建整个视图）
  let readerUI = null; // 读者页 DOM 引用（避免输入时重建工具栏）

  const TABS = [
    { id: 'content', label: '正文' },
    { id: 'users', label: '用户', count: (r) => (r.users || []).length },
    { id: 'readers', label: '读者', count: (r) => { const rd = ((r.interactions || {}).readers) || {}; const n = Array.isArray(rd.visitors) ? rd.visitors.length : 0; return n || (Array.isArray(rd.visits) ? rd.visits.length : 0); } },
    { id: 'comments', label: '评论', count: (r) => ((r.interactions || {}).comments || {}).items ? r.interactions.comments.items.length : 0 },
    { id: 'likes', label: '点赞', count: (r) => ((r.interactions || {}).likes || {}).items ? r.interactions.likes.items.length : 0 },
    { id: 'versions', label: '历史版本', count: (r) => ((r.versions || {}).ok ? ((r.versions || {}).items || []).length : 0) },
    { id: 'resources', label: '目录与资源' },
    { id: 'api', label: '接口状态', count: (r) => (r.capabilities || []).length },
  ];

  const ROLE_ORDER = [
    '文档作者/创建者', '最后编辑者', '贡献者', '知识库创建者', '团队所有者', '历史版本发布者',
    '评论者', '被回复', '评论中被提及', '点赞者', 'Watch 用户（action=watch）',
    'Follow 用户（action=follow）', '读者', '团队成员', '正文中被提及',
  ];

  function emptyNote(text) {
    return h('div', { class: 'empty-state' }, text);
  }

  function downloadFile(filename, text, mime) {
    const blob = new Blob([text], { type: mime + ';charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = h('a', { href: url, download: filename, style: { display: 'none' } });
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  function exportReport() {
    if (!state.report) return;
    downloadFile(state.base + '.report.json', JSON.stringify(state.report, null, 2), 'application/json');
  }

  function exportMarkdown() {
    if (!state.markdown) return;
    downloadFile(state.base + '.report.md', state.markdown, 'text/markdown');
  }

  function exportArticle() {
    if (!state.articleMarkdown) return;
    downloadFile(state.base + '.article.md', state.articleMarkdown, 'text/markdown');
  }

  // ======================================================================
  // 本地存储：抓取记录（localStorage）与凭据（sessionStorage / localStorage）
  // ======================================================================
  function safeStorage(kind) {
    try {
      return kind === 'session' ? window.sessionStorage : window.localStorage;
    } catch (e) {
      return null;
    }
  }

  function storageGet(store, key) {
    try { return store ? store.getItem(key) : null; } catch (e) { return null; }
  }

  function storageSet(store, key, value) {
    try {
      if (!store) return false;
      store.setItem(key, value);
      return true;
    } catch (e) {
      return false;
    }
  }

  function storageRemove(store, key) {
    try { if (store) store.removeItem(key); } catch (e) { /* 忽略 */ }
  }

  function readHistoryIndex() {
    const raw = storageGet(safeStorage('local'), STORE_KEYS.historyIndex);
    if (!raw) return [];
    try {
      const arr = JSON.parse(raw);
      if (!Array.isArray(arr)) return [];
      return arr.filter((it) => it && typeof it.id === 'string' && it.id);
    } catch (e) {
      return [];
    }
  }

  function writeHistoryIndex(list) {
    return storageSet(safeStorage('local'), STORE_KEYS.historyIndex, JSON.stringify(list));
  }

  function readHistoryRecord(id) {
    const raw = storageGet(safeStorage('local'), STORE_KEYS.recordPrefix + id);
    if (!raw) return null;
    try {
      const rec = JSON.parse(raw);
      if (!rec || typeof rec !== 'object' || !rec.payload || typeof rec.payload !== 'object') return null;
      return rec;
    } catch (e) {
      return null;
    }
  }

  function removeRecordStorage(id) {
    storageRemove(safeStorage('local'), STORE_KEYS.recordPrefix + id);
  }

  function makeRecordId() {
    return 'r' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  }

  function recordMetaFromPayload(payload, submittedUrl) {
    const rep = payload.report || {};
    const art = rep.article || {};
    const inp = rep.input || {};
    const inter = rep.interactions || {};
    const rd = inter.readers || {};
    const rdSum = rd.summary || {};
    const base = payload.file_base || 'yuque-report';
    const urls = art.urls || {};
    return {
      title: art.title || '(无标题)',
      url: urls.canonical || inp.original_url || inp.url || submittedUrl || '',
      base,
      stats: {
        read_count: art.read_count !== null && art.read_count !== undefined ? art.read_count : null,
        users: Array.isArray(rep.users) ? rep.users.length : 0,
        comments: inter.comments && Array.isArray(inter.comments.items) ? inter.comments.items.length : null,
        readers: Number(rdSum.visitor_count || 0),
        readerVisits: Number(rdSum.visit_records || 0),
      },
    };
  }

  let historyStatusTimer = null;
  function showHistoryStatus(text, isError) {
    if (!ui.historyStatus) return;
    clearTimeout(historyStatusTimer);
    ui.historyStatus.textContent = text;
    ui.historyStatus.hidden = false;
    ui.historyStatus.classList.toggle('is-error', !!isError);
    if (!isError) {
      historyStatusTimer = setTimeout(() => {
        if (ui.historyStatus) ui.historyStatus.hidden = true;
      }, 6000);
    }
  }

  function saveHistoryRecord(payload, submittedUrl) {
    const local = safeStorage('local');
    if (!local) {
      showHistoryStatus('当前浏览器无法使用 localStorage，本次记录未保存；仍可正常查看并导出。', true);
      return null;
    }
    const id = makeRecordId();
    const savedAt = new Date().toISOString();
    const meta = recordMetaFromPayload(payload, submittedUrl);
    let recordText = '';
    try {
      recordText = JSON.stringify({ id, savedAt, ...meta, payload });
    } catch (e) {
      showHistoryStatus('序列化抓取记录失败，本次记录未保存到本机浏览器。', true);
      return null;
    }
    // 单条记录预检：超过保守上限时不尝试写入，避免为腾空间误删旧记录
    if (recordText.length > 4_500_000) {
      const mb = (recordText.length * 2 / 1048576).toFixed(1);
      showHistoryStatus('本条记录约 ' + mb + ' MB，超过 localStorage 可保存上限，未自动保存；仍可正常查看并导出 JSON。', true);
      return null;
    }

    const index = readHistoryIndex();
    while (index.length >= MAX_HISTORY) {
      const old = index.pop();
      removeRecordStorage(old.id);
    }

    let stored = false;
    for (;;) {
      if (storageSet(local, STORE_KEYS.recordPrefix + id, recordText)) {
        stored = true;
        break;
      }
      if (!index.length) break;
      // 配额不足：自动清理最早的一条记录后重试
      const old = index.pop();
      removeRecordStorage(old.id);
    }
    if (!stored) {
      removeRecordStorage(id);
      writeHistoryIndex(index);
      state.history = index;
      renderHistory();
      const mb = (recordText.length * 2 / 1048576).toFixed(1);
      showHistoryStatus('浏览器 localStorage 空间不足，约 ' + mb + ' MB 的记录未能保存；已保留可用的旧记录，当前结果仍可查看并导出。', true);
      return null;
    }
    const entry = { id, savedAt, ...meta };
    index.unshift(entry);
    if (!writeHistoryIndex(index)) {
      removeRecordStorage(id);
      showHistoryStatus('写入本机记录索引失败，本次记录未保存；仍可正常查看并导出。', true);
      return null;
    }
    state.history = index;
    state.activeRecordId = id;
    storageSet(local, STORE_KEYS.activeRecord, id);
    renderHistory();
    return entry;
  }

  function renderHistory() {
    const list = ui.historyList;
    if (!list) return;
    const items = state.history || [];
    if (ui.historyCount) ui.historyCount.textContent = items.length + ' 条';
    if (ui.historyClear) ui.historyClear.hidden = !items.length;
    list.replaceChildren();
    if (!items.length) {
      list.append(h('div', { class: 'history-empty' }, '暂无抓取记录；抓取完成后会自动保存在当前浏览器。'));
      return;
    }
    for (const it of items) {
      const active = it.id === state.activeRecordId;
      const st = it.stats || {};
      const parts = [];
      if (st.read_count !== null && st.read_count !== undefined) parts.push('阅读 ' + fmtNum(st.read_count));
      parts.push('用户 ' + fmtNum(st.users || 0));
      if (st.readers) parts.push('读者 ' + fmtNum(st.readers));
      if (st.readerVisits) parts.push('访问记录 ' + fmtNum(st.readerVisits));
      const viewBtn = h('button', {
        class: 'btn btn-sm' + (active ? ' is-active' : ''), type: 'button',
        disabled: active, title: active ? '当前正在查看这条记录' : '查看这条本机记录',
        on: { click: () => loadHistoryRecord(it.id) },
      }, active ? '查看中' : '查看');
      const delBtn = h('button', {
        class: 'btn btn-sm btn-danger-ghost', type: 'button', title: '从本机浏览器删除这条记录',
        on: { click: () => deleteHistoryRecord(it.id) },
      }, '删除');
      list.append(h('div', { class: 'history-item' + (active ? ' is-active' : ''), dataset: { id: it.id } },
        h('div', { class: 'history-main' },
          h('div', { class: 'history-title', title: it.title || '' }, it.title || '(无标题)'),
          h('div', { class: 'history-sub' },
            h('span', { class: 'nowrap' }, '保存于 ' + fmtTime(it.savedAt, true)),
            it.url ? h('span', { class: 'history-url', title: it.url }, it.url) : null)),
        h('div', { class: 'history-stats' }, parts.join(' · ')),
        h('div', { class: 'history-actions' }, viewBtn, delBtn)));
    }
  }

  function clearCurrentView() {
    state.report = null;
    state.markdown = '';
    state.articleMarkdown = '';
    state.base = 'yuque-report';
    state.activeRecordId = null;
    state.savedAt = null;
    storageRemove(safeStorage('local'), STORE_KEYS.activeRecord);
    state.userById = new Map();
    state.haystack = new Map();
    userUI = null;
    readerUI = null;
    const hero = $('#hero'); if (hero) hero.replaceChildren();
    const tabs = $('#tabs'); if (tabs) tabs.replaceChildren();
    const host = $('#tab-panels'); if (host) host.replaceChildren();
    ui.result.hidden = true;
    ui.intro.hidden = false;
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function loadHistoryRecord(id, opts = {}) {
    const rec = readHistoryRecord(id);
    if (!rec) {
      removeRecordStorage(id);
      state.history = (state.history || []).filter((it) => it.id !== id);
      writeHistoryIndex(state.history);
      if (state.activeRecordId === id) {
        state.activeRecordId = null;
        storageRemove(safeStorage('local'), STORE_KEYS.activeRecord);
        clearCurrentView();
      }
      renderHistory();
      showHistoryStatus('这条本机记录已损坏或已被浏览器清理，无法读取，已从列表移除。', true);
      return false;
    }
    applyPayload(rec.payload, { recordId: id, savedAt: rec.savedAt });
    if (rec.url && ui.url) ui.url.value = rec.url;
    if (!opts.silent) showHistoryStatus('已载入保存于 ' + fmtTime(rec.savedAt, true) + ' 的本机记录。', false);
    return true;
  }

  function deleteHistoryRecord(id) {
    removeRecordStorage(id);
    state.history = (state.history || []).filter((it) => it.id !== id);
    writeHistoryIndex(state.history);
    if (state.activeRecordId === id) {
      state.activeRecordId = null;
      storageRemove(safeStorage('local'), STORE_KEYS.activeRecord);
      clearCurrentView();
    }
    renderHistory();
    showHistoryStatus('已删除本机保存的这条抓取记录。', false);
  }

  function clearAllHistory() {
    const items = readHistoryIndex();
    if (!items.length) {
      state.history = [];
      renderHistory();
      return;
    }
    if (!window.confirm('确定清空本机浏览器保存的全部 ' + items.length + ' 条抓取记录吗？此操作不可恢复（已保存的 Token / Cookie 不受影响）。')) return;
    for (const it of items) removeRecordStorage(it.id);
    const local = safeStorage('local');
    storageRemove(local, STORE_KEYS.historyIndex);
    storageRemove(local, STORE_KEYS.activeRecord);
    state.history = [];
    clearCurrentView();
    renderHistory();
    showHistoryStatus('已清空本机浏览器保存的全部抓取记录。', false);
  }

  // ---- 凭据本地保存（默认 sessionStorage；可切换 localStorage 或不保存）----
  function currentCredMode() {
    const raw = storageGet(safeStorage('local'), STORE_KEYS.credMode);
    return CRED_MODES.indexOf(raw) >= 0 ? raw : 'session';
  }

  function credStoreFor(mode) {
    if (mode === 'local') return safeStorage('local');
    if (mode === 'session') return safeStorage('session');
    return null;
  }

  function updateCredStatus(note) {
    if (!ui.credStatus) return;
    const mode = ui.credStorage ? ui.credStorage.value : 'session';
    let msg;
    if (mode === 'memory') msg = '不保存；Token / Cookie 仅用于本次抓取请求';
    else if (mode === 'local') msg = '保存在本机 localStorage（持久保存，共享设备请谨慎使用）';
    else msg = '保存在本标签页 sessionStorage（关闭标签页后自动清除）';
    ui.credStatus.textContent = note ? note : msg;
  }

  function clearStoredCreds() {
    for (const kind of ['local', 'session']) {
      const st = safeStorage(kind);
      storageRemove(st, STORE_KEYS.credToken);
      storageRemove(st, STORE_KEYS.credCookie);
    }
  }

  function persistCreds(showNote = false) {
    if (!ui.credStorage) return;
    const mode = CRED_MODES.indexOf(ui.credStorage.value) >= 0 ? ui.credStorage.value : 'session';
    storageSet(safeStorage('local'), STORE_KEYS.credMode, mode);
    clearStoredCreds();
    const token = ui.token.value.trim();
    const cookie = ui.cookie.value.trim();
    if (mode !== 'memory' && (token || cookie)) {
      const st = credStoreFor(mode);
      if (st) {
        if (token) storageSet(st, STORE_KEYS.credToken, token);
        if (cookie) storageSet(st, STORE_KEYS.credCookie, cookie);
      }
    }
    updateCredStatus(showNote ? '已按所选方式保存到当前浏览器' : '');
  }

  function loadCredsToForm() {
    const mode = currentCredMode();
    if (ui.credStorage) ui.credStorage.value = mode;
    const st = credStoreFor(mode);
    let loaded = false;
    if (st) {
      const token = storageGet(st, STORE_KEYS.credToken);
      const cookie = storageGet(st, STORE_KEYS.credCookie);
      if (token) { ui.token.value = token; loaded = true; }
      if (cookie) { ui.cookie.value = cookie; loaded = true; }
    }
    updateCredStatus(loaded ? '已从当前浏览器读取上次保存的凭据' : '');
  }

  function clearSavedCredsFromBrowser() {
    clearStoredCreds();
    ui.token.value = '';
    ui.cookie.value = '';
    updateCredStatus('已清除本机浏览器中保存的 Token 与 Cookie');
  }

  let credSaveTimer = null;
  function schedulePersistCreds() {
    updateCredStatus('');
    clearTimeout(credSaveTimer);
    credSaveTimer = setTimeout(() => persistCreds(false), 300);
  }

  // ======================================================================
  // 结果页：概览 + 标签页
  // ======================================================================
  function renderAll() {
    renderHero();
    renderTabs();
    renderTab();
  }

  function switchTab(id) {
    state.tab = id;
    renderTabs();
    renderTab();
    const view = $('#tab-view');
    if (view) view.scrollIntoView({ block: 'nearest' });
  }

  function renderTabs() {
    const rep = state.report;
    const nav = $('#tabs');
    nav.replaceChildren();
    for (const def of TABS) {
      const selected = def.id === state.tab;
      const count = def.count ? def.count(rep) : null;
      const btn = h('button', {
        class: 'tab', type: 'button', role: 'tab', id: 'tab-' + def.id,
        'aria-selected': selected ? 'true' : 'false', 'aria-controls': 'tab-view',
        tabindex: selected ? '0' : '-1',
        on: {
          click: () => switchTab(def.id),
          keydown: (e) => {
            const idx = TABS.findIndex((t) => t.id === def.id);
            let next = null;
            if (e.key === 'ArrowRight') next = TABS[(idx + 1) % TABS.length];
            else if (e.key === 'ArrowLeft') next = TABS[(idx - 1 + TABS.length) % TABS.length];
            else if (e.key === 'Home') next = TABS[0];
            else if (e.key === 'End') next = TABS[TABS.length - 1];
            if (next) {
              e.preventDefault();
              switchTab(next.id);
              const el = document.getElementById('tab-' + next.id);
              if (el) el.focus();
            }
          },
        },
      }, def.label, count !== null ? h('span', { class: 'tab-count' }, String(count)) : null);
      nav.append(btn);
    }
  }

  function renderTab() {
    const host = $('#tab-panels');
    host.replaceChildren();
    const view = h('div', { class: 'tab-view', id: 'tab-view', role: 'tabpanel', 'aria-labelledby': 'tab-' + state.tab });
    let node = null;
    switch (state.tab) {
      case 'users': node = renderUsersView(); break;
      case 'readers': node = renderReadersView(); break;
      case 'comments': node = renderCommentsView(); break;
      case 'likes': node = renderLikesView(); break;
      case 'versions': node = renderVersionsView(); break;
      case 'resources': node = renderResourcesView(); break;
      case 'api': node = renderApiView(); break;
      default: node = renderContentView();
    }
    if (node) view.append(node);
    host.append(view);
  }

  // ---------- 概览 ----------
  function renderHero() {
    const rep = state.report;
    const art = rep.article || {};
    const book = rep.book || {};
    const grp = rep.group || {};
    const org = rep.organization || {};
    const users = rep.users || [];
    const versions = rep.versions || {};
    const hero = $('#hero');
    hero.replaceChildren();

    // 面包屑
    const crumbs = h('div', { class: 'crumbs' });
    if (org.name || org.login) {
      const orgLabel = org.name || org.login;
      const orgUrl = safeUrl(org.host);
      crumbs.append(orgUrl ? h('a', { href: orgUrl, target: '_blank', rel: 'noopener noreferrer' }, orgLabel) : h('span', null, orgLabel), h('span', { class: 'crumb-sep', 'aria-hidden': 'true' }, '/'));
    }
    const grpUrl = safeUrl(grp.url);
    const bookUrl = safeUrl(book.url);
    crumbs.append(
      grpUrl ? h('a', { href: grpUrl, target: '_blank', rel: 'noopener noreferrer' }, grp.name || rep.input && rep.input.group || '团队') : h('span', null, grp.name || '团队'),
      h('span', { class: 'crumb-sep', 'aria-hidden': 'true' }, '/'),
      bookUrl ? h('a', { href: bookUrl, target: '_blank', rel: 'noopener noreferrer' }, book.name || rep.input && rep.input.book || '知识库') : h('span', null, book.name || '知识库'),
      h('span', { class: 'crumb-sep', 'aria-hidden': 'true' }, '/'),
      h('span', null, '文档')
    );

    // 标题与摘要
    const title = art.title || '(无标题)';
    const subText = String(art.description || art.excerpt || '').trim();
    const sub = subText ? h('p', { class: 'hero-sub' + (subText.length > 96 ? ' is-clamped' : ''), title: subText }, subText) : null;

    // 作者 / 编辑
    const author = state.userById.get(art.author_id);
    const editor = state.userById.get(art.last_editor_id);
    const meta = h('div', { class: 'hero-meta' });
    if (art.author_id !== null && art.author_id !== undefined) {
      const parts = [h('span', null, '作者')];
      if (author) {
        if (author.avatar_url) parts.push(avatarEl(author).cloneNode(true));
        parts.push(h('b', null, author.display_name || author.name || ('用户 ' + author.id)));
        if (author.login) parts.push(h('span', null, '@' + author.login));
      } else {
        parts.push(h('b', null, '用户 ' + art.author_id));
      }
      meta.append(h('span', { class: 'meta-item' }, parts));
    }
    if (editor && editor.id !== art.author_id) {
      meta.append(h('span', { class: 'meta-item' }, h('span', null, '最后编辑'), h('b', null, editor.display_name || ('用户 ' + editor.id))));
    }
    meta.append(
      h('span', { class: 'meta-item' }, h('span', null, '首次发布'), h('b', null, fmtTime(art.first_published_at || art.created_at))),
      h('span', { class: 'meta-item' }, h('span', null, '最近更新'), h('b', null, fmtTime(art.content_updated_at || art.updated_at))),
      h('span', { class: 'meta-item' }, h('span', null, '字数'), h('b', null, fmtNum(art.word_count))),
      h('span', { class: 'meta-item' }, h('span', null, '公开状态'), h('b', null, art.public === 1 ? '公开' : (art.public === 0 ? '私密 / 未公开' : '—')))
    );

    // 操作按钮
    const actions = h('div', { class: 'hero-actions' },
      h('button', { class: 'btn', type: 'button', title: '导出完整 JSON 报告', on: { click: exportReport } }, svgIcon('download'), '导出 JSON'),
      h('button', { class: 'btn', type: 'button', title: '导出 Markdown 分析报告', on: { click: exportMarkdown } }, svgIcon('download'), '导出 Markdown'),
      h('button', { class: 'btn', type: 'button', title: '仅导出文章正文 Markdown', on: { click: exportArticle } }, svgIcon('download'), '导出正文')
    );

    // 数据卡片
    const stats = [
      { label: '阅读量', value: fmtNum(art.read_count), primary: true, title: art.read_count !== null && art.read_count !== undefined ? '官方 v2 文档详情 read_count' : '需配置 Token 调用官方 v2 文档详情' },
      { label: '点赞', value: fmtNum(art.likes_count), title: '文档元数据中的点赞计数' },
      { label: '评论', value: fmtNum(art.comments_count), title: '文档元数据中的评论计数' },
      { label: '历史版本', value: versions.ok ? fmtNum(versions.count) : '—', title: versions.ok ? '官方 v2 历史版本列表' : '需配置 Token 调用官方 v2 接口' },
      { label: '贡献者', value: fmtNum((rep.contributors || {}).count || 0), title: 'Web 贡献者列表' },
      { label: '涉及用户', value: fmtNum(users.length), title: '按用户 ID 去重合并' },
    ];
    const statGrid = h('div', { class: 'stat-grid' });
    for (const s of stats) {
      statGrid.append(h('div', { class: 'stat' + (s.primary ? ' stat-primary' : ''), title: s.title || null },
        h('div', { class: 'stat-num' }, s.value),
        h('div', { class: 'stat-label' }, s.label)));
    }

    hero.append(
      h('div', { class: 'hero-top' },
        h('div', { class: 'hero-main' }, crumbs, h('h2', { class: 'hero-title' }, title), sub, meta),
        actions),
      statGrid
    );
  }

  // ---------- 正文 ----------
  function renderContentView() {
    const rep = state.report;
    const art = rep.article || {};
    const book = rep.book || {};
    const grp = rep.group || {};
    const org = rep.organization || {};

    const card = createArticleCard(art);

    // 侧栏：来源信息
    const sourceCard = h('aside', { class: 'panel side-card' }, h('div', { class: 'side-title' }, '来源信息'));

    const bookSection = h('div', { class: 'side-section' });
    const bookHead = h('div', { class: 'org-row' });
    if (safeUrl(book.cover)) bookHead.append(imgWithFallback(safeUrl(book.cover), 'org-cover', ''));
    bookHead.append(h('div', { class: 'org-text' },
      h('div', { class: 'org-name' }, book.name || '—'),
      h('div', { class: 'org-sub' }, '知识库' + (book.id !== null && book.id !== undefined ? ' · ID ' + book.id : ''))));
    bookSection.append(bookHead);
    if (book.description) bookSection.append(h('div', { class: 'org-desc' }, book.description));
    bookSection.append(h('dl', { class: 'kv' },
      h('dt', null, '文档数'), h('dd', null, fmtPlain(book.items_count)),
      h('dt', null, '公开状态'), h('dd', null, book.public === 1 ? '公开' : (book.public === 0 ? '私密 / 未公开' : '—')),
      h('dt', null, '创建者'), h('dd', null, userInline(book.creator_id)),
      h('dt', null, '创建时间'), h('dd', null, fmtTime(book.created_at)),
      h('dt', null, '最近更新'), h('dd', null, fmtTime(book.updated_at))));
    if (safeUrl(book.url)) bookSection.append(h('a', { class: 'side-link', href: safeUrl(book.url), target: '_blank', rel: 'noopener noreferrer' }, '打开知识库 ↗'));
    sourceCard.append(bookSection);

    const grpSection = h('div', { class: 'side-section' });
    const grpHead = h('div', { class: 'org-row' });
    if (safeUrl(grp.avatar_url)) grpHead.append(imgWithFallback(safeUrl(grp.avatar_url), 'org-cover', '团队头像', { borderRadius: '50%' }));
    grpHead.append(h('div', { class: 'org-text' },
      h('div', { class: 'org-name' }, grp.name || '—'),
      h('div', { class: 'org-sub' }, '团队' + (grp.login ? ' · @' + grp.login : ''))));
    grpSection.append(grpHead);
    if (grp.description) grpSection.append(h('div', { class: 'org-desc' }, grp.description));
    grpSection.append(h('dl', { class: 'kv' },
      h('dt', null, '成员数'), h('dd', null, fmtPlain(grp.members_count)),
      h('dt', null, '知识库数'), h('dd', null, fmtPlain(grp.books_count)),
      h('dt', null, '所有者'), h('dd', null, userInline(grp.owner_id)),
      h('dt', null, '创建时间'), h('dd', null, fmtTime(grp.created_at))));
    if (safeUrl(grp.url)) grpSection.append(h('a', { class: 'side-link', href: safeUrl(grp.url), target: '_blank', rel: 'noopener noreferrer' }, '打开团队主页 ↗'));
    sourceCard.append(grpSection);

    if (org.name || org.login) {
      const orgSection = h('div', { class: 'side-section' });
      const orgHead = h('div', { class: 'org-row' });
      if (safeUrl(org.logo)) orgHead.append(imgWithFallback(safeUrl(org.logo), 'org-logo', '组织标志'));
      orgHead.append(h('div', { class: 'org-text' },
        h('div', { class: 'org-name' }, org.name || org.login),
        h('div', { class: 'org-sub' }, '组织' + (org.login ? ' · @' + org.login : '') + (org.id !== null && org.id !== undefined ? ' · ID ' + org.id : ''))));
      orgSection.append(orgHead);
      if (safeUrl(org.host)) orgSection.append(h('a', { class: 'side-link', href: safeUrl(org.host), target: '_blank', rel: 'noopener noreferrer' }, '打开组织主页 ↗'));
      sourceCard.append(orgSection);
    }

    // 侧栏：文档属性
    const props = h('aside', { class: 'panel side-card' },
      h('div', { class: 'side-title' }, '文档属性'),
      h('dl', { class: 'kv' },
        h('dt', null, '文档 ID'), h('dd', null, fmtPlain(art.id)),
        h('dt', null, 'Slug'), h('dd', null, fmtPlain(art.slug)),
        h('dt', null, '最新版本 ID'), h('dd', null, fmtPlain(art.latest_version_id)),
        h('dt', null, '草稿版本'), h('dd', null, fmtPlain(art.draft_version)),
        h('dt', null, '正文格式'), h('dd', null, fmtPlain(art.format)),
        h('dt', null, '地区'), h('dd', null, fmtPlain(art.region)),
        h('dt', null, '标签'), h('dd', null, (art.tags && art.tags.length) ? art.tags.join('、') : '无'),
        h('dt', null, '创建时间'), h('dd', null, fmtTime(art.created_at)),
        h('dt', null, '首次发布'), h('dd', null, fmtTime(art.first_published_at)),
        h('dt', null, '内容更新'), h('dd', null, fmtTime(art.content_updated_at)),
        h('dt', null, '记录更新'), h('dd', null, fmtTime(art.updated_at))),
      safeUrl((art.urls || {}).canonical) ? h('a', { class: 'side-link', href: safeUrl(art.urls.canonical), target: '_blank', rel: 'noopener noreferrer' }, '打开发布页面 ↗') : null);

    return h('div', { class: 'content-grid' }, card, h('div', { class: 'side-stack' }, sourceCard, props));
  }

  function imgWithFallback(src, cls, alt, extraStyle) {
    const img = h('img', Object.assign({ class: cls, src: src, alt: alt || '', loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer' }, extraStyle ? { style: extraStyle } : {}));
    img.addEventListener('error', () => img.remove());
    return img;
  }

  function userInline(uid) {
    if (uid === null || uid === undefined) return '—';
    const u = state.userById.get(uid);
    if (!u) return '用户 ' + uid;
    return h('button', { class: 'link-user', type: 'button', title: '在用户页查看详情', on: { click: () => focusUser(u.id) } }, u.display_name || u.name || ('用户 ' + u.id));
  }

  function createArticleCard(art) {
    let mode = state.contentMode === 'markdown' ? 'markdown' : 'rendered';
    const bodyHost = h('div');
    const btnRender = h('button', { class: 'seg-btn', type: 'button' }, '渲染正文');
    const btnMd = h('button', { class: 'seg-btn', type: 'button' }, 'Markdown');
    const seg = h('div', { class: 'seg', role: 'group', 'aria-label': '正文视图切换' }, btnRender, btnMd);

    const renderBody = () => {
      btnRender.classList.toggle('is-active', mode === 'rendered');
      btnMd.classList.toggle('is-active', mode === 'markdown');
      btnRender.setAttribute('aria-pressed', String(mode === 'rendered'));
      btnMd.setAttribute('aria-pressed', String(mode === 'markdown'));
      bodyHost.replaceChildren();

      if (mode === 'markdown') {
        if (art.body_markdown) {
          bodyHost.append(h('pre', { class: 'md-raw' }, String(art.body_markdown).trim()));
        } else {
          bodyHost.append(emptyNote('未获取 Markdown 正文：官方 v2 接口通常需要有效 Token。'));
        }
        return;
      }

      const wrap = h('div', { class: 'article-body' });
      let used = false;
      if (art.body_html) {
        const frag = sanitizeHtml(art.body_html);
        if (frag.textContent.trim() || frag.querySelector('img, hr, table, details')) {
          wrap.append(frag);
          used = true;
        }
      }
      if (!used && art.body_markdown) {
        const frag = sanitizeHtml(markdownLite(art.body_markdown));
        if (frag.textContent.trim() || frag.querySelector('img, hr, table')) {
          wrap.append(frag);
          used = true;
        }
      }
      if (!used && art.plain_text) {
        wrap.append(h('pre', { class: 'md-raw' }, String(art.plain_text).trim()));
        used = true;
      }
      if (used) {
        bodyHost.append(wrap);
      } else {
        bodyHost.append(emptyNote('未能获取正文内容。'));
      }
    };

    btnRender.addEventListener('click', () => { mode = 'rendered'; state.contentMode = 'rendered'; renderBody(); });
    btnMd.addEventListener('click', () => { mode = 'markdown'; state.contentMode = 'markdown'; renderBody(); });
    renderBody();

    const words = art.word_count !== null && art.word_count !== undefined ? fmtNum(art.word_count) + ' 字' : '';
    return h('article', { class: 'panel article-panel' },
      h('div', { class: 'panel-head' },
        h('h3', { class: 'panel-title' }, '正文', words ? h('small', null, words) : null),
        seg),
      bodyHost);
  }

  // ---------- 目录与资源 ----------
  function renderResourcesView() {
    const rep = state.report;
    const art = rep.article || {};
    const toc = rep.toc || {};
    const pos = toc.position || null;
    const tocItems = toc.items || [];
    const curUuid = pos ? pos.uuid : null;

    const tocPanel = h('section', { class: 'panel pad-panel' });
    tocPanel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '知识库目录', toc.ok ? h('small', null, '共 ' + (toc.total || 0) + ' 项') : null),
      h('span', { class: 'panel-note' }, '官方 v2 TOC')));
    if (!toc.ok) {
      tocPanel.append(emptyNote('未获取目录：官方 v2 接口调用失败，通常需要有效 Token。'));
    } else if (!tocItems.length) {
      tocPanel.append(emptyNote('目录为空。'));
    } else {
      if (pos) {
        const summary = h('div', { class: 'toc-summary' },
          h('div', null, '当前文档位于目录第 ', h('b', null, String(pos.index)), ' 项 / 共 ' + tocItems.length + ' 项'));
        const chain = pos.parent_chain || [];
        if (chain.length) {
          const chainEl = h('div', { class: 'path-chain' }, h('span', null, '上级：'));
          chain.forEach((c, i) => {
            if (i) chainEl.append(h('span', { class: 'sep' }, '›'));
            chainEl.append(h('span', null, c.title || c.slug || '未命名'));
          });
          summary.append(chainEl);
        }
        const sibs = pos.siblings || [];
        if (sibs.length) {
          const sibEl = h('div', { class: 'sib-list' });
          for (const s of sibs) {
            sibEl.append(h('span', { class: 'sib' + (s.is_current ? ' is-current' : '') }, s.title || s.slug || '未命名'));
          }
          summary.append(sibEl);
        }
        tocPanel.append(summary);
      }
      const list = h('div', { class: 'toc-list' });
      tocItems.forEach((it, idx) => {
        if (!it || typeof it !== 'object') return;
        const depth = Math.max(0, Math.min(6, Number(it.depth || 1) - 1));
        const isCurrent = curUuid ? it.uuid === curUuid : it.doc_id === art.id;
        list.append(h('div', {
          class: 'toc-item' + (isCurrent ? ' is-current' : ''),
          style: { paddingLeft: (10 + depth * 16) + 'px' },
          title: it.title || it.slug || '',
        },
          h('span', { class: 'toc-no' }, String(idx + 1).padStart(2, '0')),
          h('span', { class: 'toc-title' }, it.title || it.slug || '(无标题)'),
          isCurrent ? h('span', { class: 'toc-badge' }, '当前') : null));
      });
      tocPanel.append(list);
    }

    // 链接
    const links = art.links || [];
    const linksPanel = h('section', { class: 'panel pad-panel' });
    linksPanel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '正文链接', h('small', null, links.length + ' 个')),
      h('span', { class: 'panel-note' }, '已去重')));
    if (!links.length) {
      linksPanel.append(emptyNote('正文中没有链接。'));
    } else {
      const list = h('div', { class: 'link-list' });
      for (const l of links) {
        const url = safeUrl(l.url);
        if (!url) continue;
        const text = String(l.text || '').trim();
        const isSame = !text || text === url;
        list.append(h('div', { class: 'link-item' },
          isSame ? null : h('a', { class: 'link-text', href: url, target: '_blank', rel: 'noopener noreferrer' }, text),
          h('a', { class: 'link-url', href: url, target: '_blank', rel: 'noopener noreferrer' }, url)));
      }
      linksPanel.append(list);
    }

    // 图片
    const images = art.images || [];
    const imgPanel = h('section', { class: 'panel pad-panel' });
    imgPanel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '正文图片', h('small', null, images.length + ' 张')),
      h('span', { class: 'panel-note' }, '已去重')));
    if (!images.length) {
      imgPanel.append(emptyNote('正文中没有图片。'));
    } else {
      const list = h('div', { class: 'img-list' });
      for (const im of images) {
        const url = safeUrl(im.url);
        if (!url) continue;
        const thumb = imgWithFallback(url, 'img-thumb', im.alt || '');
        list.append(h('div', { class: 'img-item' },
          thumb,
          h('div', { class: 'img-info' },
            h('div', { class: 'img-alt' }, im.alt || '（无描述）'),
            h('a', { class: 'img-url', href: url, target: '_blank', rel: 'noopener noreferrer' }, url))));
      }
      imgPanel.append(list);
    }

    const side = h('div', { class: 'res-side' }, linksPanel, imgPanel);

    const mentioned = art.mentioned_user_ids || [];
    if (mentioned.length) {
      const mPanel = h('section', { class: 'panel pad-panel' });
      mPanel.append(h('div', { class: 'panel-head' }, h('h3', { class: 'panel-title' }, '正文中标记的用户', h('small', null, mentioned.length + ' 位'))));
      const chips = h('div', { class: 'chips' });
      for (const uid of mentioned) {
        const u = state.userById.get(uid);
        chips.append(h('button', { class: 'chip', type: 'button', on: { click: () => focusUser(uid) } }, u ? (u.display_name || '用户 ' + uid) : '用户 ' + uid));
      }
      mPanel.append(chips);
      side.append(mPanel);
    }

    return h('div', { class: 'res-grid' }, tocPanel, side);
  }

  // ======================================================================
  // 用户页：搜索 + 筛选 + 排序 + 展开详情
  // ======================================================================
  function userHaystack(u) {
    let s = state.haystack.get(u.id);
    if (s !== undefined) return s;
    const parts = [u.id, u.login, u.name, u.display_name, u.description, u.department, u.department_note, u.job_title, u.location, u.team_role, u.org_name];
    for (const r of (u.roles || [])) parts.push(r);
    for (const d of (u.departments || [])) parts.push(d, fmtDept(d));
    for (const d of (u.departments_display || [])) parts.push(d);
    for (const inv of (u.involvements || [])) parts.push(inv.role, inv.detail, inv.source);
    s = parts.filter((x) => x !== null && x !== undefined && x !== '').join(' ').toLowerCase();
    state.haystack.set(u.id, s);
    return s;
  }

  function filteredUsers() {
    const st = state.user;
    const tokens = st.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    let list = (state.report.users || []).filter((u) => {
      if (st.role !== 'all' && !(u.roles || []).includes(st.role)) return false;
      if (st.dept !== 'all' && u.department_status !== st.dept) return false;
      if (st.deptPath !== 'all' && !userDepts(u).some((d) => d.raw === st.deptPath || d.raw.indexOf(st.deptPath + '-') === 0)) return false;
      if (st.loc !== 'all' && (u.location || '') !== st.loc) return false;
      if (tokens.length) {
        const hay = userHaystack(u);
        for (const t of tokens) if (!hay.includes(t)) return false;
      }
      return true;
    });
    if (st.sort === 'name') {
      list = list.slice().sort((a, b) => sortName(a.display_name || a.name).localeCompare(sortName(b.display_name || b.name), 'zh-Hans-CN') || a.id - b.id);
    } else if (st.sort === 'participation') {
      list = list.slice().sort((a, b) => (b.involvements || []).length - (a.involvements || []).length || a.id - b.id);
    } else if (st.sort === 'id') {
      list = list.slice().sort((a, b) => a.id - b.id);
    }
    return list;
  }

  function renderUsersView() {
    const rep = state.report;
    const users = rep.users || [];
    const panel = h('section', { class: 'panel users-panel' });

    // 统计各筛选维度的数量
    const roleCounts = new Map();
    const deptCounts = { known: 0, not_filled: 0, unknown: 0 };
    const deptPathCounts = new Map();
    const locCounts = new Map();
    for (const u of users) {
      for (const r of (u.roles || [])) roleCounts.set(r, (roleCounts.get(r) || 0) + 1);
      const ds = (u.department_status === 'known' || u.department_status === 'not_filled') ? u.department_status : 'unknown';
      deptCounts[ds] += 1;
      for (const d of userDepts(u)) deptPathCounts.set(d.raw, (deptPathCounts.get(d.raw) || 0) + 1);
      if (u.location) locCounts.set(u.location, (locCounts.get(u.location) || 0) + 1);
    }
    const deptPathList = Array.from(deptPathCounts.keys()).sort((a, b) => (deptPathCounts.get(b) - deptPathCounts.get(a)) || a.localeCompare(b, 'zh-Hans-CN'));
    const roleList = Array.from(roleCounts.keys()).sort((a, b) => {
      const ia = ROLE_ORDER.indexOf(a);
      const ib = ROLE_ORDER.indexOf(b);
      if (ia !== -1 || ib !== -1) return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
      return a.localeCompare(b, 'zh-Hans-CN');
    });

    // 第一行：搜索 + 计数 + 排序
    const searchInput = h('input', {
      class: 'search-input', type: 'text', inputmode: 'search',
      placeholder: '搜索姓名、登录名、ID、部门、所在地、角色…',
      'aria-label': '搜索用户', spellcheck: 'false', autocomplete: 'off',
    });
    const clearBtn = h('button', { class: 'search-clear', type: 'button', 'aria-label': '清空搜索', title: '清空', hidden: true }, '×');
    const info = h('span', { class: 'result-info' });
    const resetBtn = h('button', { class: 'reset-btn', type: 'button', hidden: true }, '重置筛选');
    const sortSelect = h('select', { class: 'input-select', 'aria-label': '排序方式' },
      h('option', { value: 'relevance' }, '默认排序'),
      h('option', { value: 'participation' }, '参与记录最多'),
      h('option', { value: 'name' }, '按姓名'),
      h('option', { value: 'id' }, '按用户 ID'));

    const toolbar = h('div', { class: 'users-toolbar' });
    toolbar.append(h('div', { class: 'toolbar-row' },
      h('div', { class: 'search-wrap' }, svgIcon('search'), searchInput, clearBtn),
      info, resetBtn,
      h('div', { class: 'toolbar-right' }, h('span', null, '排序'), sortSelect)));

    // 第二行：角色
    const roleChips = h('div', { class: 'chips', role: 'group', 'aria-label': '按角色筛选' });
    roleChips.append(h('button', { class: 'chip', type: 'button', dataset: { role: 'all' } }, '全部', h('span', { class: 'chip-count' }, String(users.length))));
    for (const r of roleList) {
      roleChips.append(h('button', { class: 'chip', type: 'button', dataset: { role: r }, title: r }, shortRole(r), h('span', { class: 'chip-count' }, String(roleCounts.get(r)))));
    }
    toolbar.append(h('div', { class: 'filter-row' }, h('span', { class: 'filter-label' }, '角色'), roleChips));

    // 第三行：部门状态 + 所在地
    const deptChips = h('div', { class: 'chips', role: 'group', 'aria-label': '按部门状态筛选' });
    deptChips.append(h('button', { class: 'chip', type: 'button', dataset: { dept: 'all' } }, '全部', h('span', { class: 'chip-count' }, String(users.length))));
    const deptDefs = [
      ['known', '已知', 'dot-ok', deptCounts.known],
      ['not_filled', '未填写', 'dot-warn', deptCounts.not_filled],
      ['unknown', '未知', 'dot-unknown', deptCounts.unknown],
    ];
    for (const [val, label, dot, n] of deptDefs) {
      deptChips.append(h('button', { class: 'chip', type: 'button', dataset: { dept: val } }, h('span', { class: 'dot ' + dot }), label, h('span', { class: 'chip-count' }, String(n))));
    }
    const locList = Array.from(locCounts.entries()).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh-Hans-CN'));
    const locSelect = h('select', { class: 'input-select', 'aria-label': '按所在地筛选' }, h('option', { value: 'all' }, '全部所在地'));
    for (const [loc, n] of locList) locSelect.append(h('option', { value: loc }, loc + '（' + n + '）'));
    toolbar.append(h('div', { class: 'filter-row' },
      h('span', { class: 'filter-label' }, '部门状态'), deptChips,
      h('div', { class: 'toolbar-right' }, h('span', null, '所在地'), locSelect)));

    // 第四行：按具体部门筛选（仅当报告里存在已知部门时显示；支持按上级路径包含匹配）
    const deptSelect = h('select', { class: 'input-select dept-select', 'aria-label': '按部门筛选' },
      h('option', { value: 'all' }, '全部部门（' + users.length + '）'));
    for (const raw of deptPathList) {
      deptSelect.append(h('option', { value: raw }, fmtDept(raw) + '（' + deptPathCounts.get(raw) + '）'));
    }
    if (deptPathList.length) {
      toolbar.append(h('div', { class: 'filter-row dept-row' },
        h('span', { class: 'filter-label' }, '部门'), deptSelect));
    }
    const cookieOn = !!(rep.meta && rep.meta.cookie_configured);
    if (!cookieOn && users.some((u) => u.department_status !== 'known')) {
      toolbar.append(h('div', { class: 'cookie-hint' },
        '未配置登录 Cookie：组织内部门（如「北大附中 - 高中部」）仅登录后可见。在「高级选项 → Cookie」填写后可一并读取部门与读者明细。'));
    }

    // 表格
    const tbody = h('tbody');
    const table = h('table', { class: 'users-table' },
      h('colgroup', null,
        h('col', { style: { width: '28%' } }),
        h('col', { style: { width: '24%' } }),
        h('col', { style: { width: '29%' } }),
        h('col', { style: { width: '13%' } }),
        h('col', { style: { width: '56px' } })),
      h('thead', null, h('tr', null,
        h('th', null, '用户'), h('th', null, '角色'), h('th', null, '部门'), h('th', null, '所在地'),
        h('th', { class: 'col-toggle' }, h('span', { class: 'sr-only' }, '展开')))),
      tbody);
    const moreWrap = h('div', { class: 'more-wrap', hidden: true });
    const moreBtn = h('button', { class: 'btn btn-sm', type: 'button' });
    moreWrap.append(moreBtn);

    panel.append(toolbar, h('div', { class: 'table-wrap' }, table), moreWrap);

    userUI = { tbody, moreWrap, moreBtn, info, clearBtn, resetBtn, searchInput, roleChips, deptChips, deptSelect, locSelect, sortSelect };

    // 事件
    searchInput.addEventListener('input', () => { state.user.query = searchInput.value; applyUserFilters(true); });
    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && searchInput.value) { searchInput.value = ''; state.user.query = ''; applyUserFilters(true); }
    });
    clearBtn.addEventListener('click', () => { searchInput.value = ''; state.user.query = ''; applyUserFilters(true); searchInput.focus(); });
    resetBtn.addEventListener('click', resetUserFilters);
    roleChips.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-role]');
      if (!btn) return;
      state.user.role = btn.dataset.role;
      applyUserFilters(true);
    });
    deptChips.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-dept]');
      if (!btn) return;
      state.user.dept = btn.dataset.dept;
      applyUserFilters(true);
    });
    deptSelect.addEventListener('change', () => { state.user.deptPath = deptSelect.value; applyUserFilters(true); });
    locSelect.addEventListener('change', () => { state.user.loc = locSelect.value; applyUserFilters(true); });
    sortSelect.addEventListener('change', () => { state.user.sort = sortSelect.value; applyUserFilters(true); });
    moreBtn.addEventListener('click', () => { state.user.limit += 30; applyUserFilters(false); });

    applyUserFilters(false);
    return panel;
  }

  function syncUserControls() {
    if (!userUI) return;
    const st = state.user;
    const { searchInput, clearBtn, resetBtn, roleChips, deptChips, deptSelect, locSelect, sortSelect } = userUI;
    if (searchInput.value !== st.query) searchInput.value = st.query;
    roleChips.querySelectorAll('button[data-role]').forEach((btn) => {
      const on = btn.dataset.role === st.role;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    deptChips.querySelectorAll('button[data-dept]').forEach((btn) => {
      const on = btn.dataset.dept === st.dept;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    deptSelect.value = st.deptPath;
    if (deptSelect.value !== st.deptPath) { st.deptPath = 'all'; deptSelect.value = 'all'; }
    locSelect.value = st.loc;
    if (locSelect.value !== st.loc) { st.loc = 'all'; locSelect.value = 'all'; }
    sortSelect.value = st.sort;
    clearBtn.hidden = !st.query;
    const active = st.query.trim() !== '' || st.role !== 'all' || st.dept !== 'all' || st.deptPath !== 'all' || st.loc !== 'all' || st.sort !== 'relevance';
    resetBtn.hidden = !active;
  }

  function applyUserFilters(resetLimit = false) {
    if (!userUI || !state.report) return;
    if (resetLimit) state.user.limit = 30;
    const all = state.report.users || [];
    const matched = filteredUsers();
    syncUserControls();

    userUI.info.replaceChildren();
    userUI.info.append('匹配 ', h('b', null, String(matched.length)), ' 位');
    if (matched.length !== all.length) userUI.info.append('（共 ' + all.length + ' 位）');

    const limited = matched.slice(0, state.user.limit);
    const frag = document.createDocumentFragment();
    if (!matched.length) {
      frag.append(h('tr', null, h('td', { colspan: '5' },
        h('div', { class: 'empty-state' }, '没有符合条件的用户',
          h('div', null, h('button', { class: 'btn btn-sm', type: 'button', on: { click: resetUserFilters } }, '清除全部筛选'))))));
    } else {
      for (const u of limited) {
        const open = state.user.expanded.has(u.id);
        frag.append(buildUserRow(u, open));
        if (open) frag.append(buildUserDetailRow(u));
      }
    }
    userUI.tbody.replaceChildren(frag);

    const rest = matched.length - limited.length;
    userUI.moreWrap.hidden = rest <= 0;
    if (rest > 0) userUI.moreBtn.textContent = '显示更多（还有 ' + rest + ' 位）';
  }

  function resetUserFilters() {
    state.user.query = '';
    state.user.role = 'all';
    state.user.dept = 'all';
    state.user.deptPath = 'all';
    state.user.loc = 'all';
    state.user.sort = 'relevance';
    applyUserFilters(true);
  }

  function buildUserRow(u, open) {
    const roles = u.roles || [];
    const roleCell = h('td');
    if (!roles.length) {
      roleCell.append(h('span', { class: 'muted-dash' }, '—'));
    } else {
      const box = h('div', { class: 'role-cell' });
      box.append(h('span', { class: 'badge badge-role', title: roles[0] }, shortRole(roles[0])));
      if (roles.length > 1) box.append(h('span', { class: 'badge badge-role-alt', title: roles[1] }, shortRole(roles[1])));
      if (roles.length > 2) box.append(h('span', { class: 'badge badge-more', title: roles.slice(2).join('、') }, '+' + (roles.length - 2)));
      roleCell.append(box);
    }
    const depts = userDepts(u);
    const deptKnown = u.department_status === 'known';
    const deptLeaves = deptKnown ? leafDepts(u) : [];
    const deptDot = deptKnown ? 'dot-ok' : (u.department_status === 'not_filled' ? 'dot-warn' : 'dot-unknown');
    const deptCell = (deptKnown && deptLeaves.length)
      ? h('td', { title: depts.map((d) => d.text).join('\n') + (u.department_note ? '\n' + u.department_note : '') },
        h('div', { class: 'dept-list' },
          deptLeaves.map((d) => h('span', { class: 'dept-tag', title: depts.map((x) => x.text).join('\n') }, d.text))))
      : h('td', { title: u.department_note || '' },
        h('div', { class: 'dept' + (deptKnown ? '' : ' is-empty') },
          h('span', { class: 'dot ' + deptDot }),
          h('span', null, deptText(u))));
    const row = h('tr', {
      class: 'user-row' + (open ? ' is-open' : ''),
      dataset: { uid: String(u.id) },
      tabindex: '0',
      'aria-expanded': open ? 'true' : 'false',
    },
      h('td', null, h('div', { class: 'user-cell' },
        avatarEl(u),
        h('div', { class: 'user-cell-text' },
          h('div', { class: 'user-name', title: u.display_name || '' }, u.display_name || ('用户 ' + u.id)),
          h('div', { class: 'user-sub' }, '@' + (u.login || '—') + ' · ID ' + u.id)))),
      roleCell,
      deptCell,
      h('td', null, h('span', { class: 'loc-text' + (u.location ? '' : ' is-empty'), title: u.location || '' }, u.location ? String(u.location) : '—')),
      h('td', { class: 'col-toggle' },
        h('button', { class: 'expand-btn', type: 'button', tabindex: '-1', 'aria-label': open ? '收起用户详情' : '展开用户详情', 'aria-expanded': open ? 'true' : 'false' }, svgIcon('chevron')))
    );
    row.addEventListener('click', () => toggleUserDetail(u.id));
    row.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleUserDetail(u.id); }
    });
    return row;
  }

  function toggleUserDetail(uid) {
    if (state.user.expanded.has(uid)) closeUserDetail(uid);
    else openUserDetail(uid);
  }

  function openUserDetail(uid) {
    state.user.expanded.add(uid);
    if (!userUI) return;
    const tbody = userUI.tbody;
    const row = tbody.querySelector('tr.user-row[data-uid="' + uid + '"]');
    if (!row) return;
    row.classList.add('is-open');
    row.setAttribute('aria-expanded', 'true');
    const btn = row.querySelector('.expand-btn');
    if (btn) { btn.setAttribute('aria-expanded', 'true'); btn.setAttribute('aria-label', '收起用户详情'); }
    if (tbody.querySelector('tr.expand-row[data-detail-for="' + uid + '"]')) return;
    const u = state.userById.get(uid);
    if (!u) return;
    row.insertAdjacentElement('afterend', buildUserDetailRow(u));
  }

  function closeUserDetail(uid) {
    state.user.expanded.delete(uid);
    if (!userUI) return;
    const tbody = userUI.tbody;
    const row = tbody.querySelector('tr.user-row[data-uid="' + uid + '"]');
    const detail = tbody.querySelector('tr.expand-row[data-detail-for="' + uid + '"]');
    if (detail) detail.remove();
    if (row) {
      row.classList.remove('is-open');
      row.setAttribute('aria-expanded', 'false');
      const btn = row.querySelector('.expand-btn');
      if (btn) { btn.setAttribute('aria-expanded', 'false'); btn.setAttribute('aria-label', '展开用户详情'); }
    }
  }

  function buildUserDetailRow(u) {
    const known = u.department_status === 'known';
    const notFilled = u.department_status === 'not_filled';
    const allDepts = userDepts(u);
    const deptValue = known ? (u.department || '—') : (notFilled ? '未填写' : '未知');
    let deptNote = u.department_note || '';
    if (known && !deptNote && u.department_source) deptNote = '来源：' + u.department_source;
    const jt = String(u.job_title || '').trim();

    const fieldGrid = h('div', { class: 'ud-fields' });
    // 部门（支持多部门）：独占整行，完整展示全部部门路径（如“北大附中 - 教师 - 高中部”）
    const deptField = h('div', { class: 'f f-wide' }, h('div', { class: 'f-label' }, '部门'));
    if (known && allDepts.length) {
      const list = h('div', { class: 'f-dept-list' },
      allDepts.map((d) => {
        const isParent = allDepts.some((o) => o.raw !== d.raw && o.raw.indexOf(d.raw + '-') === 0);
        return h('span', { class: 'dept-pill' + (isParent ? ' is-parent' : ''), title: d.raw }, d.text);
      }));
      deptField.append(list);
    } else {
      deptField.append(h('div', { class: 'f-value is-empty' }, deptValue));
    }
    if (deptNote) deptField.append(h('div', { class: 'f-note' }, deptNote));
    fieldGrid.append(deptField);

    const fields = [
      ...(u.org_name ? [{ label: '组织内名称', value: u.org_name, empty: false }] : []),
      { label: '职位', value: jt || '未填写', empty: !jt },
      { label: '所在地', value: u.location || '未填写', empty: !u.location },
      { label: '关注 / 粉丝', value: fmtPlain(u.following_count) + ' / ' + fmtPlain(u.followers_count), empty: u.following_count === null || u.following_count === undefined },
      { label: '账号创建', value: fmtTime(u.account_created_at), empty: !u.account_created_at },
      { label: '会员状态', value: u.is_paid === true ? '付费会员' : (u.is_paid === false ? '非付费会员' : '未知'), empty: u.is_paid !== true && u.is_paid !== false },
      { label: '团队角色', value: u.team_role || '—', empty: !u.team_role },
    ];
    for (const f of fields) {
      fieldGrid.append(h('div', { class: 'f' },
        h('div', { class: 'f-label' }, f.label),
        h('div', { class: 'f-value' + (f.empty ? ' is-empty' : '') }, f.value),
        f.note ? h('div', { class: 'f-note' }, f.note) : null));
    }
    const main = h('div', { class: 'ud-main' }, fieldGrid);

    const errs = u.enrichment_errors || {};
    const errKeys = Object.keys(errs);
    if (errKeys.length) {
      main.append(h('div', { class: 'f-note', style: { marginTop: '10px' } }, '资料补全异常：' + errKeys.map((k) => k + '（' + errs[k] + '）').join('；')));
    }

    const invs = u.involvements || [];
    if (invs.length) {
      const list = h('ul', { class: 'inv-list' });
      for (const inv of invs) {
        list.append(h('li', { class: 'inv-item' },
          h('span', { class: 'inv-role' }, inv.role || '参与'),
          inv.detail ? h('span', { class: 'inv-detail' }, inv.detail) : null,
          inv.source ? h('span', { class: 'inv-src' }, inv.source) : null));
      }
      main.append(h('div', { class: 'ud-block' }, h('div', { class: 'ud-block-title' }, '参与情况'), list));
    }

    const sourceKeys = Object.keys(u.sources || {});
    if (sourceKeys.length) {
      const list = h('div', { class: 'src-list' });
      for (const key of sourceKeys) {
        let txt = '';
        try { txt = JSON.stringify(u.sources[key], null, 2); } catch (e) { txt = String(u.sources[key]); }
        list.append(h('details', { class: 'src-block' }, h('summary', null, key), h('pre', null, txt)));
      }
      main.append(h('div', { class: 'ud-block' }, h('div', { class: 'ud-block-title' }, '原始数据快照（' + sourceKeys.length + ' 个来源）'), list));
    }

    const homeUrl = safeUrl(u.url);
    const profile = h('div', { class: 'ud-profile' },
      h('div', { class: 'ud-id-row' },
        avatarEl(u, 'lg'),
        h('div', { style: { minWidth: '0' } },
          h('div', { class: 'ud-name' }, u.display_name || ('用户 ' + u.id)),
          h('div', { class: 'ud-login' }, (u.login ? '@' + u.login + ' · ' : '') + 'ID ' + u.id))),
      u.description ? h('div', { class: 'ud-desc' }, u.description) : null,
      homeUrl ? h('div', { class: 'ud-links' }, h('a', { class: 'btn btn-sm', href: homeUrl, target: '_blank', rel: 'noopener noreferrer' }, '语雀主页', svgIcon('external'))) : null);

    return h('tr', { class: 'expand-row', dataset: { detailFor: String(u.id) } },
      h('td', { colspan: '5' }, h('div', { class: 'user-detail' }, h('div', { class: 'ud-grid' }, profile, main))));
  }

  /** 从任意标签页跳转到用户页并展开该用户。 */
  function focusUser(uid) {
    if (!state.report) return;
    const users = state.report.users || [];
    const idx = users.findIndex((u) => u.id === uid);
    if (idx < 0) return;
    state.user.query = '';
    state.user.role = 'all';
    state.user.dept = 'all';
    state.user.deptPath = 'all';
    state.user.loc = 'all';
    state.user.sort = 'relevance';
    state.user.limit = 30;
    state.user.expanded.add(uid);
    if (idx >= state.user.limit) state.user.limit = Math.min(users.length, Math.ceil((idx + 1) / 30) * 30);
    state.tab = 'users';
    renderTabs();
    renderTab();
    const row = document.querySelector('#tab-panels tr.user-row[data-uid="' + uid + '"]');
    if (row) {
      const detail = document.querySelector('#tab-panels tr.expand-row[data-detail-for="' + uid + '"]');
      const target = detail || row;
      if (target.scrollIntoView) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
      if (row.focus) { try { row.focus({ preventScroll: true }); } catch (e) { /* 忽略 */ } }
    }
  }

  // ======================================================================
  // 读者页：独立的读者阅读时间线（按阅读时间排序）+ 按读者汇总
  // ======================================================================
  function readerSection() {
    const sec = ((state.report || {}).interactions || {}).readers || {};
    return {
      sec,
      visits: Array.isArray(sec.visits) ? sec.visits : [],
      visitors: Array.isArray(sec.visitors) ? sec.visitors : [],
      summary: sec.summary || {},
      endpoints: sec.endpoints || {},
    };
  }

  function readerTimeValue(iso) {
    const n = Date.parse(iso || '');
    return Number.isNaN(n) ? 0 : n;
  }

  function readerHaystack(v) {
    const u = state.userById.get(v.user_id);
    const parts = [v.user_id, v.name, v.login];
    if (u) {
      for (const d of userDepts(u)) parts.push(d.raw, d.text);
      parts.push(userHaystack(u));
    }
    return parts.filter((x) => x !== null && x !== undefined && x !== '').join(' ').toLowerCase();
  }

  function readerName(v) {
    const u = state.userById.get(v.user_id);
    if (u && u.display_name) return u.display_name;
    if (v.name) return v.name;
    if (v.user_id !== null && v.user_id !== undefined) return '未知读者（ID ' + v.user_id + '）';
    return '未知读者（匿名访问）';
  }

  function readerUserCell(v) {
    const hasUser = state.userById.has(v.user_id);
    const name = readerName(v);
    const u = state.userById.get(v.user_id) || { id: v.user_id, display_name: name, login: v.login || null };
    const nameEl = hasUser
      ? h('button', { class: 'link-user', type: 'button', title: '在用户页查看详情', on: { click: () => focusUser(v.user_id) } }, name)
      : h('span', { class: 'reader-name' }, name);
    const login = v.login || u.login || '';
    const uidTxt = v.user_id !== null && v.user_id !== undefined ? String(v.user_id) : '—';
    return h('div', { class: 'user-inline' },
      avatarEl(u, 'sm'),
      h('div', { style: { minWidth: '0' } },
        nameEl,
        h('span', { class: 'cell-sub' }, (login ? '@' + login + ' · ' : '') + 'ID ' + uidTxt)));
  }

  function readerDeptCell(v) {
    const u = state.userById.get(v.user_id);
    if (!u) return h('td', null, h('span', { class: 'loc-text is-empty' }, '—'));
    const known = u.department_status === 'known';
    const leaves = known ? leafDepts(u) : [];
    const text = known
      ? (leaves.length ? leaves.map((d) => d.text).join('；') : (u.department || '已知'))
      : deptText(u);
    const all = userDepts(u).map((d) => d.text);
    const title = (all.length ? all.join('\n') : text) + (u.department_note ? '\n' + u.department_note : '');
    return h('td', { title: title }, h('span', { class: 'loc-text' + (known ? '' : ' is-empty') }, text));
  }

  function buildReaderTimelineTable(rows) {
    const tbody = h('tbody');
    if (!rows.length) {
      tbody.append(h('tr', null, h('td', { colspan: '4' }, h('div', { class: 'empty-state' }, '没有符合条件的阅读记录'))));
    }
    rows.forEach((v, i) => {
      tbody.append(h('tr', { dataset: { uid: v.user_id !== null && v.user_id !== undefined ? String(v.user_id) : '' } },
        h('td', { class: 'num' }, String(i + 1)),
        h('td', { class: 'reader-time', title: 'UTC: ' + (v.read_at || '—') }, fmtTime(v.read_at, true)),
        h('td', null, readerUserCell(v)),
        readerDeptCell(v)));
    });
    return h('div', { class: 'table-wrap readers-table-wrap' },
      h('table', { class: 'data-table reader-table reader-timeline' },
        h('colgroup', null,
          h('col', { style: { width: '52px' } }),
          h('col', { style: { width: '182px' } }),
          h('col', null),
          h('col', { style: { width: '28%' } })),
        h('thead', null, h('tr', null,
          h('th', null, '#'), h('th', null, '阅读时间（北京时间）'), h('th', null, '读者'), h('th', null, '部门'))),
        tbody));
  }

  function readerVisitsByUid() {
    const by = new Map();
    for (const v of readerSection().visits) {
      if (v.user_id === null || v.user_id === undefined) continue;
      const key = String(v.user_id);
      const list = by.get(key);
      if (list) list.push(v); else by.set(key, [v]);
    }
    return by;
  }

  /** 某个读者的全部可见访问（来自 pv_list 最近记录），最新在前。 */
  function readerVisitDetailRow(v, list, summary, open) {
    const key = String(v.user_id);
    const truncated = !!summary.pv_records_truncated;
    const box = h('div', { class: 'reader-visit-box' },
      h('div', { class: 'rvd-head' },
        h('b', null, readerName(v)),
        ' 在 pv_list 可见记录中的 ' + list.length + ' 次访问（北京时间，最新在前）'),
      h('ol', { class: 'rvd-list' },
        list.map((x, j) => h('li', { class: 'rvd-item' },
          h('span', { class: 'rvd-no' }, String(j + 1)),
          h('time', { class: 'rvd-time', datetime: x.read_at || '' }, fmtTime(x.read_at, true)),
          h('span', { class: 'rvd-src' }, 'pv_list 阅读记录')))),
      truncated
        ? h('div', { class: 'rvd-note' },
          '注意：语雀 pv_list 接口仅返回最近 ' + fmtNum(summary.visit_records) + ' 条访问记录（文档总阅读 ' +
          fmtNum(summary.pv) + ' 次），该读者更早的访问记录接口未提供，无法获取。')
        : null);
    return h('tr', { class: 'reader-visits-detail', id: 'rvd-' + key, dataset: { rdetail: key }, hidden: !open },
      h('td', { colspan: '6' }, box));
  }

  function buildReaderVisitorsTable(rows) {
    const tbody = h('tbody');
    const { summary } = readerSection();
    const byUid = readerVisitsByUid();
    if (!rows.length) {
      tbody.append(h('tr', null, h('td', { colspan: '6' }, h('div', { class: 'empty-state' }, '没有符合条件的读者'))));
    }
    rows.forEach((v, i) => {
      const inPv = !!v.in_pv_list;
      const onlyUv = !inPv && v.last_read_source === 'uv_list';
      const key = v.user_id !== null && v.user_id !== undefined ? String(v.user_id) : '';
      const list = key ? (byUid.get(key) || []) : [];
      const canExpand = !!key && inPv && list.length > 0;
      const open = canExpand && state.readers.expanded.has(key);
      tbody.append(h('tr', { class: 'reader-main-row' + (open ? ' is-open' : ''), dataset: { uid: key } },
        h('td', { class: 'num' }, String(i + 1)),
        h('td', null, readerUserCell(v)),
        h('td', null,
          h('span', { class: 'nowrap' }, inPv ? (Number(v.visit_count || 0) + ' 次') : '—'),
          canExpand
            ? h('button', {
              class: 'rvisit-toggle', type: 'button',
              dataset: { rvisit: key, rvcount: String(list.length) },
              'aria-expanded': String(open), 'aria-controls': 'rvd-' + key,
              title: '展开该读者在 pv_list 可见记录中的所有访问时间',
            }, open ? '收起记录' : ('查看 ' + list.length + ' 次记录'))
            : h('span', { class: 'cell-sub' }, inPv ? '无可见记录' : '仅 uv_list')),
        h('td', { class: 'reader-time' }, v.first_read_at ? fmtTime(v.first_read_at) : '—'),
        h('td', { class: 'reader-time' }, fmtTime(v.last_read_at), onlyUv ? h('span', { class: 'cell-sub' }, '来自 uv_list') : null),
        readerDeptCell(v)));
      if (canExpand) tbody.append(readerVisitDetailRow(v, list, summary, open));
    });
    return h('div', { class: 'table-wrap readers-table-wrap' },
      h('table', { class: 'data-table reader-table reader-visitors' },
        h('colgroup', null,
          h('col', { style: { width: '52px' } }),
          h('col', null),
          h('col', { style: { width: '132px' } }),
          h('col', { style: { width: '168px' } }),
          h('col', { style: { width: '190px' } }),
          h('col', { style: { width: '24%' } })),
        h('thead', null, h('tr', null,
          h('th', null, '#'), h('th', null, '读者'), h('th', null, '可见阅读记录'),
          h('th', null, '首次阅读（北京时间）'), h('th', null, '最近阅读（北京时间）'), h('th', null, '部门'))),
        tbody));
  }

  function readerSortOptions(view) {
    return view === 'visitors'
      ? [['recent', '最近阅读在前'], ['earliest', '最近阅读最早在前'], ['most', '可见阅读次数最多']]
      : [['newest', '最新在前（时间倒序）'], ['oldest', '最早在前（时间正序）']];
  }

  function readerDefaultOrder(view) {
    return view === 'visitors' ? 'recent' : 'newest';
  }

  function filteredReaderRows() {
    const st = state.readers;
    const { visits, visitors } = readerSection();
    const tokens = st.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const match = (v) => {
      if (!tokens.length) return true;
      const hay = readerHaystack(v);
      for (const t of tokens) if (!hay.includes(t)) return false;
      return true;
    };
    const indexed = (list) => {
      const out = [];
      list.forEach((v, i) => { if (match(v)) out.push({ v, i }); });
      return out;
    };
    if (st.view === 'visitors') {
      const list = indexed(visitors);
      if (st.order === 'most') {
        list.sort((a, b) => (Number(b.v.visit_count) || 0) - (Number(a.v.visit_count) || 0) ||
          readerTimeValue(b.v.last_read_at) - readerTimeValue(a.v.last_read_at) || (a.i - b.i));
      } else if (st.order === 'earliest') {
        list.sort((a, b) => readerTimeValue(a.v.last_read_at) - readerTimeValue(b.v.last_read_at) || (a.i - b.i));
      } else {
        list.sort((a, b) => readerTimeValue(b.v.last_read_at) - readerTimeValue(a.v.last_read_at) || (a.i - b.i));
      }
      return list.map((x) => x.v);
    }
    // 阅读时间线：默认最新在前（时间倒序）；同一条时间保持接口原始顺序
    const list = indexed(visits);
    if (st.order === 'oldest') {
      list.sort((a, b) => readerTimeValue(a.v.read_at) - readerTimeValue(b.v.read_at) || (a.i - b.i));
    } else {
      list.sort((a, b) => readerTimeValue(b.v.read_at) - readerTimeValue(a.v.read_at) || (a.i - b.i));
    }
    return list.map((x) => x.v);
  }

  function syncReaderControls() {
    if (!readerUI) return;
    const st = state.readers;
    const opts = readerSortOptions(st.view);
    if (!opts.some((o) => o[0] === st.order)) st.order = opts[0][0];
    if (readerUI.searchInput.value !== st.query) readerUI.searchInput.value = st.query;
    readerUI.clearBtn.hidden = !st.query;
    readerUI.seg.querySelectorAll('button[data-rview]').forEach((btn) => {
      const on = btn.dataset.rview === st.view;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    readerUI.sortSelect.replaceChildren(...opts.map((o) => h('option', { value: o[0] }, o[1])));
    readerUI.sortSelect.value = st.order;
    const active = st.query.trim() !== '' || st.order !== readerDefaultOrder(st.view);
    readerUI.resetBtn.hidden = !active;
  }

  function applyReaderFilters(resetLimit = false) {
    if (!readerUI || !state.report) return;
    if (resetLimit) state.readers.limit = 50;
    const st = state.readers;
    syncReaderControls();
    const { visits, visitors } = readerSection();
    const isVisitors = st.view === 'visitors';
    const all = filteredReaderRows();
    const total = all.length;
    const allTotal = isVisitors ? visitors.length : visits.length;
    const limited = all.slice(0, st.limit);
    const unit = isVisitors ? '位' : '条';

    readerUI.info.replaceChildren();
    readerUI.info.append('匹配 ', h('b', null, String(total)), ' ', unit);
    if (total !== allTotal) readerUI.info.append('（共 ' + allTotal + ' ' + unit + '）');
    if (limited.length < total) readerUI.info.append(' · 已显示 ' + limited.length + ' ' + unit);

    readerUI.viewHost.replaceChildren(isVisitors ? buildReaderVisitorsTable(limited) : buildReaderTimelineTable(limited));
    const rest = total - limited.length;
    readerUI.moreWrap.hidden = rest <= 0;
    if (rest > 0) readerUI.moreBtn.textContent = '显示更多（剩余 ' + rest + ' ' + unit + '）';
  }

  function renderReadersView() {
    const rep = state.report;
    const { visits, visitors, summary, endpoints } = readerSection();
    const panel = h('section', { class: 'panel pad-panel readers-panel' });
    const okAny = visits.length > 0 || visitors.length > 0;
    let small = '';
    if (visitors.length) small = fmtNum(visitors.length) + ' 位读者';
    else if (visits.length) small = fmtNum(visits.length) + ' 条阅读记录';
    panel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '读者', small ? h('small', null, small) : null),
      h('span', { class: 'panel-note' }, '阅读时间均为北京时间（UTC+8）')));

    if (!okAny) {
      const pv = endpoints.pv_list || {};
      const uv = endpoints.uv_list || {};
      const cookieOn = !!(rep.meta && rep.meta.cookie_configured);
      const status = pv.status || uv.status;
      const tried = !!(status || pv.ok || uv.ok || (pv.message && pv.message !== '未尝试') || (uv.message && uv.message !== '未尝试'));
      let head;
      if (!tried) head = '未尝试读取读者明细。';
      else if (status) head = '未获取读者明细（HTTP ' + status + '）。';
      else head = '读者明细接口未返回可用的阅读时间数据。';
      const hint = pv.hint || uv.hint || '';
      const empty = h('div', { class: 'empty-state readers-empty' },
        h('div', null, head),
        h('div', { class: 'readers-empty-sub' }, '读者在何时阅读来自语雀登录会话接口 pv_list / uv_list；需要有效的浏览器 Cookie，且当前账号对文档具备管理 / 更新权限（canViewReaders）。'),
        hint ? h('div', { class: 'readers-empty-sub' }, hint) : null);
      if (!cookieOn) {
        empty.append(h('div', { class: 'cookie-hint' }, '未配置登录 Cookie：请在页面顶部「高级选项 → Cookie」粘贴已登录语雀浏览器的 Cookie 原值后重新抓取；Cookie 只在本机本次请求内存中使用，不落盘、不写日志。'));
      }
      panel.append(empty);
      return panel;
    }

    const st = state.readers;
    if (st.view === 'timeline' && !visits.length && visitors.length) st.view = 'visitors';
    if (st.view === 'visitors' && !visitors.length && visits.length) st.view = 'timeline';

    const pvShown = (summary.pv !== null && summary.pv !== undefined) ? summary.pv : null;
    const uvShown = (summary.uv !== null && summary.uv !== undefined) ? summary.uv : visitors.length;
    const rangeText = visits.length
      ? fmtTime(summary.first_read_at || visits[visits.length - 1].read_at) + ' ~ ' + fmtTime(summary.last_read_at || visits[0].read_at)
      : '—';
    panel.append(h('div', { class: 'readers-summary' },
      h('div', { class: 'rs-item is-primary' }, h('div', { class: 'rs-label' }, '总阅读量'), h('div', { class: 'rs-value' }, pvShown !== null ? fmtNum(pvShown) : '—')),
      h('div', { class: 'rs-item' }, h('div', { class: 'rs-label' }, '读者'), h('div', { class: 'rs-value' }, fmtNum(uvShown))),
      h('div', { class: 'rs-item' }, h('div', { class: 'rs-label' }, '可见阅读记录'), h('div', { class: 'rs-value' }, fmtNum(visits.length) + ' 条')),
      h('div', { class: 'rs-item is-wide' }, h('div', { class: 'rs-label' }, '可见阅读记录时间范围'), h('div', { class: 'rs-value' }, rangeText))));

    if (summary.pv_records_truncated && visits.length) {
      const more = Math.max(0, Number(summary.pv || 0) - visits.length);
      panel.append(h('div', { class: 'reader-note' },
        'pv_list 接口仅返回最近 ' + fmtNum(visits.length) + ' 条访问记录，文档总阅读量为 ' + fmtNum(summary.pv) + ' 次；更早的 ' + fmtNum(more) + ' 次访问未在接口中返回，下方时间线只覆盖这 ' + fmtNum(visits.length) + ' 条可见记录。'));
    }

    const searchInput = h('input', {
      class: 'search-input', type: 'text', inputmode: 'search',
      placeholder: '搜索读者姓名、登录名、ID、部门…',
      'aria-label': '搜索读者', spellcheck: 'false', autocomplete: 'off',
    });
    const clearBtn = h('button', { class: 'search-clear', type: 'button', 'aria-label': '清空搜索', title: '清空', hidden: true }, '×');
    const info = h('span', { class: 'result-info' });
    const resetBtn = h('button', { class: 'reset-btn', type: 'button', hidden: true }, '重置筛选');
    const seg = h('div', { class: 'seg readers-seg', role: 'group', 'aria-label': '读者视图' });
    if (visits.length) seg.append(h('button', { class: 'seg-btn', type: 'button', dataset: { rview: 'timeline' }, title: '每条阅读记录一行，按阅读时间排序' }, '阅读时间线'));
    if (visitors.length) seg.append(h('button', { class: 'seg-btn', type: 'button', dataset: { rview: 'visitors' }, title: '每位读者一行，含首次 / 最近阅读时间' }, '按读者'));
    const sortSelect = h('select', { class: 'input-select readers-sort', 'aria-label': '排序方式' });
    const toolbar = h('div', { class: 'users-toolbar readers-toolbar' },
      h('div', { class: 'toolbar-row' },
        seg,
        h('div', { class: 'search-wrap' }, svgIcon('search'), searchInput, clearBtn),
        info, resetBtn,
        h('div', { class: 'toolbar-right' }, h('span', null, '排序'), sortSelect)));

    const viewHost = h('div', { class: 'readers-view' });
    const moreWrap = h('div', { class: 'more-wrap', hidden: true });
    const moreBtn = h('button', { class: 'btn btn-sm', type: 'button' });
    moreWrap.append(moreBtn);
    panel.append(toolbar, viewHost, moreWrap);

    readerUI = { searchInput, clearBtn, info, resetBtn, seg, sortSelect, viewHost, moreWrap, moreBtn };

    // “按读者”视图：展开 / 收起某位读者的全部可见访问记录（不重建表格，保留横向滚动位置）
    viewHost.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-rvisit]');
      if (!btn) return;
      const key = btn.dataset.rvisit;
      if (!key) return;
      const open = !state.readers.expanded.has(key);
      if (open) state.readers.expanded.add(key); else state.readers.expanded.delete(key);
      btn.setAttribute('aria-expanded', String(open));
      btn.textContent = open ? '收起记录' : ('查看 ' + (btn.dataset.rvcount || '0') + ' 次记录');
      const row = btn.closest('tr');
      if (row) row.classList.toggle('is-open', open);
      const detail = document.getElementById('rvd-' + key);
      if (detail) detail.hidden = !open;
    });

    seg.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-rview]');
      if (!btn) return;
      const next = btn.dataset.rview;
      if (next === state.readers.view) return;
      state.readers.view = next;
      state.readers.order = readerDefaultOrder(next);
      applyReaderFilters(true);
    });
    searchInput.addEventListener('input', () => { state.readers.query = searchInput.value; applyReaderFilters(true); });
    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && searchInput.value) { searchInput.value = ''; state.readers.query = ''; applyReaderFilters(true); }
    });
    clearBtn.addEventListener('click', () => { searchInput.value = ''; state.readers.query = ''; applyReaderFilters(true); searchInput.focus(); });
    resetBtn.addEventListener('click', () => {
      state.readers.query = '';
      state.readers.order = readerDefaultOrder(state.readers.view);
      applyReaderFilters(true);
    });
    sortSelect.addEventListener('change', () => { state.readers.order = sortSelect.value; applyReaderFilters(true); });
    moreBtn.addEventListener('click', () => { state.readers.limit += 100; applyReaderFilters(false); });

    applyReaderFilters(false);
    return panel;
  }

  // ======================================================================
  // 评论页（按父子关系还原楼层）
  // ======================================================================
  function buildCommentEl(c) {
    const u = state.userById.get(c.user_id) || { id: c.user_id, display_name: c.user_id !== null && c.user_id !== undefined ? '未知用户（ID ' + c.user_id + '）' : '未知用户' };
    const name = u.display_name || ('用户 ' + u.id);
    const head = h('div', { class: 'comment-head' });
    if (state.userById.has(c.user_id)) {
      head.append(h('button', { class: 'link-user comment-author', type: 'button', title: '在用户页查看', on: { click: () => focusUser(c.user_id) } }, name));
    } else {
      head.append(h('span', { class: 'comment-author' }, name));
    }
    if (u.login) head.append(h('span', { class: 'comment-login' }, '@' + u.login));
    head.append(h('span', { class: 'comment-time', title: 'UTC: ' + (c.created_at || '—') }, fmtTime(c.created_at)));
    if (c.parent_id !== null && c.parent_id !== undefined) {
      const tu = state.userById.get(c.to_user_id);
      const tname = tu ? (tu.display_name || tu.name || ('用户 ' + tu.id)) : (c.to_user_id !== null && c.to_user_id !== undefined ? '用户 ' + c.to_user_id : '楼主');
      head.append(h('span', { class: 'comment-reply-to' }, '回复 ' + tname));
    }
    if (Number(c.likes_count) > 0) head.append(h('span', { class: 'comment-likes' }, '赞 ' + c.likes_count));

    const body = h('div', { class: 'comment-body' },
      head,
      h('div', { class: 'comment-text' }, String(c.text || '').trim() || '（无文本内容）'));
    const links = (c.links || []).filter((l) => l && safeUrl(l.url));
    if (links.length) {
      const box = h('div', { class: 'comment-links' });
      for (const l of links) {
        box.append(h('a', { href: safeUrl(l.url), target: '_blank', rel: 'noopener noreferrer' }, l.text || l.url));
      }
      body.append(box);
    }
    body.append(h('div', { class: 'comment-foot' }, '评论 #' + fmtPlain(c.id)));
    return h('div', { class: 'comment' }, avatarEl(u, 'sm'), body);
  }

  function renderCommentsView() {
    const rep = state.report;
    const art = rep.article || {};
    const sec = ((rep.interactions || {}).comments) || {};
    const items = sec.items || [];
    const panel = h('section', { class: 'panel pad-panel' });
    panel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '评论', h('small', null, items.length + ' 条')),
      h('span', { class: 'panel-note' }, '时间均为北京时间')));
    if (!sec.ok) {
      panel.append(emptyNote('未获取评论：Web 评论接口调用失败，详见「接口状态」。'));
      return panel;
    }
    if (!items.length) {
      panel.append(emptyNote('这篇文章还没有评论。'));
      return panel;
    }
    const commenters = new Set(items.map((c) => c.user_id).filter((x) => x !== null && x !== undefined));
    panel.append(h('div', { class: 'comments-summary' },
      h('span', null, '共 ', h('b', null, String(items.length)), ' 条评论'),
      h('span', null, commenters.size + ' 位评论者'),
      h('span', null, '文档评论计数 ' + fmtNum(art.comments_count))));

    const sorted = items.slice().sort((a, b) => String(a.created_at || '').localeCompare(String(b.created_at || '')) || ((Number(a.id) || 0) - (Number(b.id) || 0)));
    const byId = new Map();
    for (const c of sorted) if (c && c.id !== null && c.id !== undefined) byId.set(c.id, c);
    const children = new Map();
    const roots = [];
    for (const c of sorted) {
      const pid = c.parent_id;
      if (pid !== null && pid !== undefined && pid !== c.id && byId.has(pid)) {
        if (!children.has(pid)) children.set(pid, []);
        children.get(pid).push(c);
      } else {
        roots.push(c);
      }
    }
    const visited = new Set();
    const walk = (c) => {
      if (visited.has(c.id)) return null;
      visited.add(c.id);
      const node = h('div', { class: 'comment-node' }, buildCommentEl(c));
      const kids = (children.get(c.id) || []).filter((k) => !visited.has(k.id));
      if (kids.length) {
        const box = h('div', { class: 'comment-children' });
        for (const k of kids) {
          const el = walk(k);
          if (el) box.append(el);
        }
        node.append(box);
      }
      return node;
    };
    const thread = h('div', { class: 'comment-thread' });
    for (const r of roots) { const el = walk(r); if (el) thread.append(el); }
    for (const c of sorted) { if (!visited.has(c.id)) { const el = walk(c); if (el) thread.append(el); } }
    panel.append(thread);
    return panel;
  }

  // ======================================================================
  // 点赞页
  // ======================================================================
  function renderLikesView() {
    const rep = state.report;
    const inter = rep.interactions || {};
    const likes = inter.likes || {};
    const watch = inter.watch || {};
    const follow = inter.follow || {};
    const panel = h('section', { class: 'panel pad-panel' });
    const lItems = likes.items || [];
    panel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '点赞用户', h('small', null, lItems.length + ' 位')),
      likes.reported_count !== null && likes.reported_count !== undefined
        ? h('span', { class: 'panel-note' }, '文档点赞计数 ' + fmtNum(likes.reported_count)) : null));
    if (!likes.ok) {
      panel.append(emptyNote('未获取点赞用户列表：接口调用失败，详见「接口状态」。'));
    } else if (!lItems.length) {
      panel.append(emptyNote('暂无点赞用户。'));
    } else {
      const tbody = h('tbody');
      lItems.forEach((it, i) => {
        const u = state.userById.get(it.id) || { id: it.id, login: it.login, name: it.name };
        tbody.append(h('tr', null,
          h('td', { class: 'num' }, String(i + 1)),
          h('td', null, h('div', { class: 'user-inline' },
            avatarEl(u, 'sm'),
            h('div', { style: { minWidth: '0' } },
              h('button', { class: 'link-user', type: 'button', title: '在用户页查看详情', on: { click: () => focusUser(it.id) } }, u.display_name || it.name || ('用户 ' + it.id)),
              h('span', { class: 'cell-sub' }, '@' + (u.login || it.login || '—'))))),
          h('td', { class: 'num' }, String(it.id)),
          h('td', { class: 'nowrap' }, fmtTime(it.action_created_at)),
          h('td', { title: (u && u.department_note) || '' }, deptText(u))));
      });
      panel.append(h('div', { class: 'table-wrap' },
        h('table', { class: 'data-table table-min' },
          h('thead', null, h('tr', null,
            h('th', null, '#'), h('th', null, '用户'), h('th', null, '用户 ID'), h('th', null, '点赞时间（北京时间）'), h('th', null, '部门'))),
          tbody)));
    }

    const extraList = (title, obj) => {
      const arr = obj.items || [];
      if (!arr.length) return null;
      const box = h('div', { class: 'ud-block' }, h('div', { class: 'ud-block-title' }, title + '（' + arr.length + ' 位）'));
      const chips = h('div', { class: 'pub-chips' });
      for (const it of arr) {
        const u = state.userById.get(it.id) || {};
        chips.append(h('button', { class: 'pub-chip', type: 'button', title: '在用户页查看详情', on: { click: () => focusUser(it.id) } }, h('b', null, u.display_name || it.name || ('用户 ' + it.id))));
      }
      box.append(chips);
      return box;
    };
    const w = extraList('Watch 用户', watch);
    const f = extraList('Follow 用户', follow);
    if (w) panel.append(w);
    if (f) panel.append(f);
    return panel;
  }

  // ======================================================================
  // 历史版本页
  // ======================================================================
  function renderVersionsView() {
    const rep = state.report;
    const v = rep.versions || {};
    const items = v.items || [];
    const panel = h('section', { class: 'panel pad-panel' });
    panel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '历史版本', v.ok ? h('small', null, '共 ' + items.length + ' 个 · 最新在前') : null),
      h('span', { class: 'panel-note' }, '时间均为北京时间')));
    if (!v.ok) {
      panel.append(emptyNote('未获取历史版本：官方 v2 接口调用失败，通常需要有效 Token，详见「接口状态」。'));
      return panel;
    }
    if (!items.length) {
      panel.append(emptyNote('没有历史版本记录。'));
      return panel;
    }
    if (v.note) panel.append(h('div', { class: 'panel-note', style: { marginBottom: '12px' } }, v.note));

    const pubs = new Map();
    for (const it of items) {
      const uid = it.user_id;
      if (uid === null || uid === undefined) continue;
      const p = pubs.get(uid) || { uid, count: 0 };
      p.count += 1;
      pubs.set(uid, p);
    }
    if (pubs.size) {
      const chips = h('div', { class: 'pub-chips' });
      Array.from(pubs.values()).sort((a, b) => b.count - a.count).forEach((p) => {
        const u = state.userById.get(p.uid);
        const name = u ? (u.display_name || u.name || ('用户 ' + p.uid)) : ('用户 ' + p.uid);
        chips.append(h('button', { class: 'pub-chip', type: 'button', title: '在用户页查看', on: { click: () => focusUser(p.uid) } }, h('b', null, name), p.count + ' 个版本'));
      });
      panel.append(h('div', { class: 'versions-head' }, h('span', { class: 'panel-note' }, '发布者'), chips));
    }

    const visible = items.slice(0, state.versionsVisible);
    const tbody = h('tbody');
    visible.forEach((it, idx) => {
      const u = state.userById.get(it.user_id) || it.user || null;
      const uname = u ? (u.display_name || u.name || ('用户 ' + it.user_id)) : (it.user_id !== null && it.user_id !== undefined ? '用户 ' + it.user_id : '—');
      tbody.append(h('tr', null,
        h('td', { class: 'num' }, String(idx + 1)),
        h('td', { class: 'num' }, fmtPlain(it.id)),
        h('td', null, it.title || '—'),
        h('td', null, (it.user_id !== null && it.user_id !== undefined)
          ? h('div', null,
            h('button', { class: 'link-user', type: 'button', title: '在用户页查看', on: { click: () => focusUser(it.user_id) } }, uname),
            (u && u.login) ? h('span', { class: 'cell-sub' }, '@' + u.login) : null)
          : '—'),
        h('td', { class: 'nowrap' }, fmtTime(it.created_at))));
    });
    panel.append(h('div', { class: 'table-wrap' },
      h('table', { class: 'data-table table-min' },
        h('thead', null, h('tr', null,
          h('th', null, '#'), h('th', null, '版本 ID'), h('th', null, '标题'), h('th', null, '发布者'), h('th', null, '发布时间（北京时间）'))),
        tbody)));

    if (items.length > visible.length) {
      panel.append(h('div', { class: 'more-wrap' },
        h('button', { class: 'btn btn-sm', type: 'button', on: { click: () => { state.versionsVisible += 25; renderTab(); } } },
          '显示更多（剩余 ' + (items.length - visible.length) + ' 个）')));
    }

    const details = v.details || [];
    if (details.length) {
      const box = h('div', { class: 'ver-details' }, h('div', { class: 'ud-block-title' }, '已抓取的版本正文（' + details.length + ' 个）'));
      for (const d of details) {
        const body = d.body_md || d.body_html || '';
        box.append(h('details', { class: 'ver-detail' },
          h('summary', null, '版本 ' + fmtPlain(d.id) + ' · ' + fmtTime(d.created_at) + (d.title ? ' · ' + d.title : '')),
          h('pre', null, String(body).trim() || '（无正文）')));
      }
      panel.append(box);
    }
    return panel;
  }

  // ======================================================================
  // 接口状态页
  // ======================================================================
  function capPathText(cap) {
    const q = cap.query || {};
    const pairs = [];
    for (const k of Object.keys(q)) {
      const v = q[k];
      if (v === null || v === undefined || v === '') continue;
      pairs.push(encodeURIComponent(k) + '=' + encodeURIComponent(String(v)));
    }
    return String(cap.path || '') + (pairs.length ? '?' + pairs.join('&') : '');
  }

  function renderApiView() {
    const rep = state.report;
    const meta = rep.meta || {};
    const caps = rep.capabilities || [];
    const panel = h('section', { class: 'panel pad-panel' });
    panel.append(h('div', { class: 'panel-head' },
      h('h3', { class: 'panel-title' }, '接口状态', h('small', null, '共 ' + caps.length + ' 项')),
      h('span', { class: 'panel-note' },
        'Token ' + (meta.token_configured ? '已配置' : '未配置') + ' · Cookie ' + (meta.cookie_configured ? '已配置' : '未配置') + ' · 生成于 ' + (meta.generated_at_beijing || fmtTime(meta.generated_at)))));

    const okN = caps.filter((c) => c.ok).length;
    const skipN = caps.filter((c) => !c.ok && c.message === '未尝试').length;
    const failN = caps.length - okN - skipN;
    panel.append(h('div', { class: 'cap-summary' },
      h('div', { class: 'cap-card' }, h('div', { class: 'cap-num is-ok' }, String(okN)), h('div', { class: 'cap-label' }, '成功')),
      h('div', { class: 'cap-card' }, h('div', { class: 'cap-num is-fail' }, String(failN)), h('div', { class: 'cap-label' }, '失败')),
      h('div', { class: 'cap-card' }, h('div', { class: 'cap-num is-skip' }, String(skipN)), h('div', { class: 'cap-label' }, '未尝试')),
      h('div', { class: 'cap-card' }, h('div', { class: 'cap-num' }, fmtNum(meta.request_count || 0)), h('div', { class: 'cap-label' }, '只读 GET 请求 · 耗时 ' + fmtPlain(meta.duration_seconds) + ' 秒'))));

    const tbody = h('tbody');
    for (const cap of caps) {
      const skipped = !cap.ok && cap.message === '未尝试';
      let badge;
      if (cap.ok) badge = h('span', { class: 'status-badge badge-ok' }, '成功');
      else if (skipped) badge = h('span', { class: 'status-badge badge-skip' }, '未尝试');
      else badge = h('span', { class: 'status-badge badge-fail' }, '失败' + (cap.http_status ? ' ' + cap.http_status : ''));

      const note = h('div');
      if (!cap.ok && cap.message && !skipped) note.append(h('span', { class: 'cap-msg' }, String(cap.message)));
      if (cap.hint) note.append(h('span', { class: 'cap-hint' }, String(cap.hint)));
      let noteText = cap.note ? String(cap.note) : '';
      const label = String(cap.label || '');
      if (cap.ok && cap.count !== null && cap.count !== undefined && cap.count !== '' && !/公开页面|用户公开资料|用户所属组织|用户所属团队/.test(label)) {
        noteText = (noteText ? noteText + ' · ' : '') + '返回 ' + fmtNum(cap.count) + ' 项';
      }
      if (noteText) note.append(h('span', { class: 'cap-note' }, noteText));
      if (!note.childNodes.length) note.append(h('span', { class: 'cap-note' }, '—'));

      tbody.append(h('tr', null,
        h('td', { class: 'cap-col-state' }, badge),
        h('td', { class: 'cap-col-name' }, label || '—'),
        h('td', { class: 'cap-col-api' }, h('span', { class: 'cap-path' }, h('span', { class: 'cap-method' }, String(cap.method || 'GET')), capPathText(cap))),
        h('td', null, note)));
    }
    panel.append(h('div', { class: 'table-wrap' },
      h('table', { class: 'cap-table' },
        h('thead', null, h('tr', null, h('th', { class: 'cap-col-state' }, '状态'), h('th', null, '数据项'), h('th', null, '接口'), h('th', null, '说明'))),
        tbody)));

    const log = rep.request_log || [];
    if (log.length) {
      const details = h('details', { class: 'log-details' }, h('summary', null, '请求日志（' + log.length + ' 次，全部为只读 GET）'));
      const list = h('div', { class: 'log-list' });
      log.forEach((it, i) => {
        list.append(h('div', { class: 'log-item' },
          h('span', { class: 'log-idx' }, String(i + 1)),
          h('span', { class: 'log-code ' + (it.ok ? 'ok' : 'fail') }, String(it.status || 'ERR')),
          h('span', { class: 'log-method' }, String(it.method || 'GET')),
          h('span', { class: 'log-path', title: (it.label || '') + (it.error ? ' · ' + it.error : '') }, String(it.url || ''))));
      });
      details.append(list);
      panel.append(details);
    }
    return panel;
  }

  // ======================================================================
  // 提交抓取（POST 到本机服务，流式读取 NDJSON 进度）
  // ======================================================================
  const ui = {
    form: $('#fetch-form'),
    url: $('#url-input'),
    token: $('#token-input'),
    cookie: $('#cookie-input'),
    submit: $('#submit-btn'),
    submitLabel: $('#submit-label'),
    status: $('#status'),
    statusText: $('#status-text'),
    statusElapsed: $('#status-elapsed'),
    statusLog: $('#status-log'),
    error: $('#error-box'),
    intro: $('#intro'),
    result: $('#result'),
    toggleToken: $('#toggle-token'),
    toggleAdvanced: $('#toggle-advanced'),
    advanced: $('#advanced'),
    vdc: $('#version-detail-select'),
    enrich: $('#opt-enrich'),
    extra: $('#opt-extra'),
    members: $('#opt-members'),
    stats: $('#opt-stats'),
    credStorage: $('#cred-storage-select'),
    clearCreds: $('#clear-creds'),
    credStatus: $('#cred-status'),
    historyList: $('#history-list'),
    historyCount: $('#history-count'),
    historyClear: $('#history-clear'),
    historyStatus: $('#history-status'),
  };

  let running = false;
  let statusTimer = null;
  let statusStartedAt = 0;
  let lastStatusMessage = '';
  const STATUS_LOG_LIMIT = 8;

  function fmtElapsed(ms) {
    const total = Math.max(0, Math.floor(ms / 1000));
    if (total < 60) return total + 's';
    const m = Math.floor(total / 60);
    const s = total % 60;
    return m + 'm' + (s < 10 ? '0' : '') + s + 's';
  }

  function stopStatusTimer() {
    if (statusTimer !== null) {
      clearInterval(statusTimer);
      statusTimer = null;
    }
  }

  function resetStatus() {
    stopStatusTimer();
    statusStartedAt = Date.now();
    lastStatusMessage = '';
    if (ui.statusElapsed) ui.statusElapsed.textContent = '0s';
    if (ui.statusLog) ui.statusLog.textContent = '';
    statusTimer = setInterval(() => {
      if (!running || !ui.statusElapsed) return;
      ui.statusElapsed.textContent = fmtElapsed(Date.now() - statusStartedAt);
    }, 250);
  }

  function pushStatusLog(message) {
    if (!message) return;
    if (ui.statusText) ui.statusText.textContent = message;
    if (message === lastStatusMessage) return;
    lastStatusMessage = message;
    if (!ui.statusLog) return;
    const row = document.createElement('div');
    row.className = 'status-log-row';
    const t = document.createElement('span');
    t.className = 'status-log-time';
    t.textContent = fmtElapsed(Date.now() - statusStartedAt);
    const m = document.createElement('span');
    m.className = 'status-log-msg';
    m.textContent = message;
    row.append(t, m);
    ui.statusLog.append(row);
    while (ui.statusLog.children.length > STATUS_LOG_LIMIT) {
      ui.statusLog.removeChild(ui.statusLog.firstElementChild);
    }
    ui.statusLog.scrollTop = ui.statusLog.scrollHeight;
  }

  function setBusy(busy) {
    running = busy;
    ui.submit.disabled = busy;
    ui.submit.classList.toggle('loading', busy);
    ui.submitLabel.textContent = busy ? '抓取中…' : '开始抓取';
    ui.status.hidden = !busy;
    if (!busy) {
      stopStatusTimer();
      ui.statusText.textContent = '';
    }
  }

  function showError(message) {
    ui.error.textContent = message;
    ui.error.hidden = false;
  }

  function hideError() {
    ui.error.hidden = true;
    ui.error.textContent = '';
  }

  function applyPayload(msg, opts = {}) {
    state.report = msg.report || {};
    state.markdown = msg.markdown || '';
    state.articleMarkdown = msg.article_markdown || '';
    state.base = msg.file_base || 'yuque-report';
    state.tab = 'content';
    state.contentMode = 'rendered';
    state.versionsVisible = 25;
    state.activeRecordId = opts.recordId || null;
    state.savedAt = opts.savedAt || null;
    const local = safeStorage('local');
    if (opts.recordId) storageSet(local, STORE_KEYS.activeRecord, opts.recordId);
    else storageRemove(local, STORE_KEYS.activeRecord);
    state.haystack = new Map();
    state.userById = new Map((state.report.users || []).map((u) => [u.id, u]));
    state.user = { query: '', role: 'all', dept: 'all', deptPath: 'all', loc: 'all', sort: 'relevance', limit: 30, expanded: new Set() };
    state.readers = { view: 'timeline', query: '', order: 'newest', limit: 50, expanded: new Set() };
    userUI = null;
    readerUI = null;
    ui.intro.hidden = true;
    ui.result.hidden = false;
    renderAll();
    renderHistory();
  }

  function handlePayload(msg, submittedUrl) {
    const entry = saveHistoryRecord(msg, submittedUrl);
    applyPayload(msg, {
      recordId: entry ? entry.id : null,
      savedAt: entry ? entry.savedAt : new Date().toISOString(),
    });
    if (entry) {
      showHistoryStatus('已自动保存到本机浏览器 localStorage（' + fmtTime(entry.savedAt, true) + '）。', false);
    }
  }

  function readForm() {
    return {
      url: ui.url.value.trim(),
      token: ui.token.value.trim(),
      cookie: ui.cookie.value.trim(),
      enrich_users: ui.enrich.checked,
      include_extra_actions: ui.extra.checked,
      group_members: ui.members.checked,
      group_stats: ui.stats.checked,
      version_detail_count: parseInt(ui.vdc.value, 10) || 0,
    };
  }

  async function handleSubmit(e) {
    if (e) e.preventDefault();
    if (running) return;
    hideError();
    const url = ui.url.value.trim();
    if (!url) {
      showError('请先填写语雀文章链接。');
      ui.url.focus();
      return;
    }
    if (!/^https?:\/\//i.test(url) && !/^[\w-]+(\.[\w-]+)+\//.test(url)) {
      showError('链接格式看起来不正确，示例：https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf');
      ui.url.focus();
      return;
    }

    const submittedUrl = url;
    setBusy(true);
    resetStatus();
    pushStatusLog('正在连接服务…');
    let gotResult = false;
    let streamError = '';
    persistCreds(false);

    try {
      const res = await fetch('/api/inspect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(readForm()),
        cache: 'no-store',
      });
      if (!res.ok) {
        let detail = '';
        try { detail = (await res.text()).slice(0, 300); } catch (err) { /* 忽略 */ }
        if (res.status === 504) {
          throw new Error('服务返回 HTTP 504：Vercel 函数执行超时，未能在函数时限内完成。请稍后重试，或在高级选项中取消勾选“补全用户资料”。');
        }
        throw new Error('服务返回 HTTP ' + res.status + (detail ? '：' + detail : ''));
      }
      if (!res.body) throw new Error('当前浏览器不支持流式读取响应，请更换现代浏览器。');

      const reader = res.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buf = '';
      const handleLine = (line) => {
        const text = line.trim();
        if (!text) return;
        let msg;
        try { msg = JSON.parse(text); } catch (err) { return; }
        if (msg.type === 'progress' || msg.type === 'start') {
          if (msg.message) pushStatusLog(msg.message);
        } else if (msg.type === 'result') {
          gotResult = true;
          handlePayload(msg, submittedUrl);
        } else if (msg.type === 'error') {
          streamError = msg.message || '抓取失败';
        }
      };

      for (;;) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buf += decoder.decode(chunk.value, { stream: true });
        let idx;
        while ((idx = buf.indexOf('\n')) >= 0) {
          handleLine(buf.slice(0, idx));
          buf = buf.slice(idx + 1);
        }
      }
      buf += decoder.decode();
      if (buf.trim()) handleLine(buf);

      if (streamError) showError(streamError);
      else if (!gotResult) showError('服务未返回结果，请稍后重试；本地运行时请查看 web_server.py 的终端输出。');
    } catch (err) {
      const msg = err && err.message ? err.message : String(err);
      if (/Failed to fetch|NetworkError|Load failed|fetch/i.test(msg) && !/HTTP \d+/.test(msg)) {
        showError('无法连接服务，请稍后重试；本地运行时请确认 python web_server.py 仍在运行，Vercel 部署请检查函数日志与超时设置。');
      } else {
        showError(msg);
      }
    } finally {
      setBusy(false);
      if (gotResult) {
        const target = $('#result');
        if (target && target.scrollIntoView) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    }
  }

  function init() {
    ui.form.addEventListener('submit', handleSubmit);

    ui.toggleToken.addEventListener('click', () => {
      const show = ui.token.type === 'password';
      ui.token.type = show ? 'text' : 'password';
      ui.toggleToken.setAttribute('aria-label', show ? '隐藏 Token' : '显示 Token');
      ui.toggleToken.setAttribute('aria-pressed', String(show));
    });

    ui.toggleAdvanced.addEventListener('click', () => {
      const open = ui.advanced.hidden;
      ui.advanced.hidden = !open;
      ui.toggleAdvanced.setAttribute('aria-expanded', String(open));
    });

    // 凭据字段明确关闭自动填充与拼写记忆
    ui.token.setAttribute('autocomplete', 'off');
    ui.cookie.setAttribute('autocomplete', 'off');

    if (ui.credStorage) ui.credStorage.addEventListener('change', () => persistCreds(true));
    if (ui.clearCreds) ui.clearCreds.addEventListener('click', clearSavedCredsFromBrowser);
    ui.token.addEventListener('input', schedulePersistCreds);
    ui.cookie.addEventListener('input', schedulePersistCreds);
    ui.token.addEventListener('change', () => persistCreds(false));
    ui.cookie.addEventListener('change', () => persistCreds(false));
    if (ui.historyClear) ui.historyClear.addEventListener('click', clearAllHistory);

    // 恢复本机保存的凭据与抓取记录
    loadCredsToForm();
    state.history = readHistoryIndex();
    renderHistory();
    const activeId = storageGet(safeStorage('local'), STORE_KEYS.activeRecord);
    if (activeId && state.history.some((it) => it.id === activeId)) {
      loadHistoryRecord(activeId, { silent: true });
    } else if (state.history.length) {
      loadHistoryRecord(state.history[0].id, { silent: true });
    }
  }

  init();
})();
