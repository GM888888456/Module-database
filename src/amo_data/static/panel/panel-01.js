const CONFIG = __CONFIG__;
const $ = (s, el) => (el || document).querySelector(s);

/* ---- 基础工具（逐字保留） ---- */
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function token(){ return (localStorage.getItem('amo_panel_token') || '').trim(); }
function ownerDefault(){ return (localStorage.getItem('amo_panel_owner') || '').trim(); }
function buildUrl(op, vals){
  let path = op.path;
  for (const p of (op.params || [])) {
    path = path.replace('{' + p.k + '}', encodeURIComponent(vals['__p_' + p.k] || ''));
  }
  const qs = [];
  for (const q of (op.query || [])) {
    const v = vals[q.k];
    if (v !== undefined && v !== '') qs.push(encodeURIComponent(q.k) + '=' + encodeURIComponent(v));
  }
  return path + (qs.length ? '?' + qs.join('&') : '');
}
function buildBody(op, vals, rawEl){
  if (op.raw && rawEl && rawEl.value.trim()) {
    try { return JSON.parse(rawEl.value); } catch (e) { return {__raw_error: rawEl.value}; }
  }
  const body = {};
  for (const f of (op.body || [])) {
    let v = vals[f.k];
    if (v === undefined || v === '') continue;
    try { v = JSON.parse(v); } catch (e) { /* 保留字符串 */ }
    body[f.k] = v;
  }
  return body;
}
async function runOp(panelId, idx, outEl){
  const op = CONFIG.panels.find(p => p.id === panelId).ops[idx];
  const scope = $('#panel-' + panelId);
  const vals = {};
  scope.querySelectorAll('[data-k]').forEach(el => { vals[el.dataset.k] = el.value.trim(); });
  const rawEl = scope.querySelector('#raw-' + panelId + '-' + idx);
  const method = op.method;
  const headers = {'Content-Type': 'application/json'};
  const tk = token();
  if (tk) headers['Authorization'] = 'Bearer ' + tk;
  const url = buildUrl(op, vals);
  const init = {method, headers};
  if (method !== 'GET' && method !== 'HEAD') {
    const body = buildBody(op, vals, rawEl);
    if (method === 'PUT' || method === 'PATCH' || method === 'POST' || method === 'DELETE') {
      init.body = JSON.stringify(body);
    }
  }
  outEl.classList.add('show'); outEl.classList.remove('err');
  outEl.textContent = '请求中… ' + method + ' ' + url;
  const t0 = performance.now();
  try {
    const resp = await fetch(url, init);
    const ms = Math.round(performance.now() - t0);
    let data = null;
    const text = await resp.text();
    try { data = JSON.parse(text); } catch (e) { data = text; }
    const pretty = typeof data === 'string' ? data : JSON.stringify(data, null, 2);
    outEl.textContent = 'HTTP ' + resp.status + ' · ' + ms + 'ms · ' + method + ' ' + url + '\\n\\n'
      + (pretty.length > 6000 ? pretty.slice(0, 6000) + '\\n…(截断)' : pretty);
    if (!resp.ok) outEl.classList.add('err');
  } catch (e) {
    outEl.classList.add('err');
    outEl.textContent = '请求失败：' + e;
  }
}
const PANEL_ICONS = {
  status: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  life: '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
  relations: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  finance: '<path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/><path d="M18 12a2 2 0 0 0 0 4h4v-4z"/>',
  health: '<path d="M19 14c1.5-1.5 3-3.2 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.8 0-3 .5-4.5 2-1.5-1.5-2.7-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4 3 5.5l7 7z"/>',
  company: '<path d="M4 22V4a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v18Z"/><path d="M2 22h20M9 6h1M14 6h1M9 10h1M14 10h1M9 14h1M14 14h1"/>',
  'memory-ops': '<path d="M12 8c4.97 0 9-1.34 9-3s-4.03-3-9-3-9 1.34-9 3 4.03 3 9 3Z"/><path d="M3 5v14c0 1.66 4.03 3 9 3s9-1.34 9-3V5"/><path d="M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3"/>',
  persona: '<path d="M18 20a6 6 0 0 0-12 0"/><circle cx="12" cy="8" r="4"/>',
  ops: '<path d="M8 2v4M16 2v4M3 10h18"/><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M9 16l2 2 4-4"/>',
  knowledge: '<path d="M22 10L12 5 2 10l10 5 10-5z"/><path d="M6 12v5c0 1.7 2.7 3 6 3s6-1.3 6-3v-5"/>',
  index: '<path d="M3 3h7v7H3z"/><path d="M14 3h7v7h-7z"/><path d="M3 14h7v7H3z"/><path d="M14 14h7v7h-7z"/>',
};
function panelIcon(id){
  const paths = PANEL_ICONS[id] || PANEL_ICONS.status;
  return '<span class="panel-ico" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    + 'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + paths + '</svg></span>';
}
function ff(k, ph, req, inputHtml){
  return '<label class="ff"><span class="ff-k">' + esc(k) + (req ? ' *' : '')
    + (ph ? ' · ' + esc(ph) : '') + '</span>' + inputHtml + '</label>';
}
function renderOp(panel, idx){
  const op = panel.ops[idx];
  const fields = [];
  for (const p of (op.params || [])) {
    const pre = p.owner ? ' value="' + esc(ownerDefault()) + '"' : '';
    fields.push(ff(p.k, null, false, '<input data-k="__p_' + p.k + '" placeholder="' + esc(p.k) + '"' + pre + '/>'));
  }
  for (const q of (op.query || [])) {
    const pre = q.owner ? ' value="' + esc(ownerDefault()) + '"' : '';
    fields.push(ff(q.k, q.ph || null, false, '<input data-k="' + esc(q.k) + '" placeholder="' + esc(q.k) + (q.ph ? ' · ' + esc(q.ph) : '') + '"' + pre + '/>'));
  }
  const hasBody = (op.body || []).length > 0;
  const bodyInputs = (op.body || []).map(f => {
    const pre = f.owner ? ' value="' + esc(ownerDefault()) + '"' : '';
    return ff(f.k, f.ph || null, f.req, '<input data-k="' + esc(f.k) + '" placeholder="' + esc(f.k) + (f.ph ? ' · ' + esc(f.ph) : '') + (f.req ? ' *' : '') + '"' + pre + '/>');
  }).join('');
  const rawBlock = op.raw
    ? '<textarea id="raw-' + panel.id + '-' + idx + '" placeholder="（可选）原始 JSON body，填写后覆盖上方字段"></textarea>'
    : '';
  const note = op.note ? '<span class="note">' + esc(op.note) + '</span>' : '';
  return '<div class="op">'
    + '<div class="row"><span class="name">' + esc(op.label) + '</span>'
    + '<span class="verb ' + op.method + '">' + op.method + '</span>'
    + '<span class="path">' + esc(op.path) + '</span>' + note + '</div>'
    + '<div class="row">' + fields.join('') + bodyInputs
    + '<button class="run" onclick="runOp(\\'' + panel.id + '\\',' + idx + ',this.parentNode.nextElementSibling)">执行</button></div>'
    + rawBlock
    + '<pre class="out"></pre>'
    + '</div>';
}

/* 左栏分组（抄陪伴小屋 shell.js 的 RAIL_GROUPS）：导航唯一一份分组数据。
   V2：分组 id 与顺序不变，仅首组标题对齐「终端 · 宿主」信息架构。 */
const RAIL_GROUPS = [
  ['终端 · 宿主', ['status']],
  ['认知 · 生活', ['life', 'relations']],
  ['领域模块', ['finance', 'hospital', 'company']],
  ['记忆 · 人格', ['memory-ops', 'persona']],
  ['运行 · 知识', ['ops', 'knowledge']],
  ['索引', ['index']],
];

/* V2 图标扩展：home / context（PANEL_ICONS 原样保留，这里合并补充） */
const NAV_ICONS = Object.assign({}, PANEL_ICONS, {
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M10 21v-6h4v6"/>',
  context: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 9h8M8 13h5"/>',
});
function iconSvg(id, cls){
  const paths = NAV_ICONS[id] || NAV_ICONS.status;
  return '<span class="' + cls + '" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    + 'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + paths + '</svg></span>';
}

/* ---- panelHead v2：渐变图标＋eyebrow＋meta 芯片 ---- */
const PANEL_EYEBROW = {
  status: 'Host Terminal', life: 'Life History', relations: 'Relations Core',
  finance: 'Banking', hospital: 'Hospital', company: 'Company',
  'memory-ops': 'Memory Ops', persona: 'Persona', ops: 'Schedules & Jobs',
  knowledge: 'Knowledge', index: 'Index', context: 'Context Engine',
};
function panelHeadV2(panel){
  const id = panel.id;
  const ops = (panel.ops || []).length;
  const methods = [];
  (panel.ops || []).forEach(op => { if (methods.indexOf(op.method) < 0) methods.push(op.method); });
  const chips = [];
  if (id !== 'index') chips.push('<span class="chip accent mono">' + ops + ' ops</span>');
  if (methods.length) chips.push('<span class="chip mono">' + methods.join(' · ') + '</span>');
  if (panel.custom === 'bank') chips.push('<span class="chip">页模块 · 懒加载</span>');
  if (panel.custom === 'hospital') chips.push('<span class="chip">页模块 · 懒加载</span>');
  if (id === 'company') chips.push('<span class="chip">页模块 · 懒加载</span>');
  if (panel.view === 'relations') chips.push('<span class="chip">页模块 · 懒加载</span>');
  if (id === 'status') chips.push('<span class="chip">/health · /v1/autonomy · /v1/memory</span>');
  if (id === 'index') chips.push('<span class="chip">' + CONFIG.modules.length + ' 模块</span>');
  return '<div class="panel-head" data-ph="' + id + '">'
    + iconSvg(id, 'ph-ico')
    + '<div>'
    + '<span class="ph-eyebrow">' + esc(PANEL_EYEBROW[id] || 'Panel') + '</span>'
    + '<h2>' + esc(panel.name) + '</h2>'
    + '<p>' + esc(panel.blurb) + '</p>'
    + (chips.length ? '<div class="ph-meta">' + chips.join('') + '</div>' : '')
    + '</div></div>';
}

/* 操作卡惰性渲染（V2 升级）：面板首访才填 ops；位于关闭的 <details> 内时
   再推迟到首次展开——「高级操作 · 原始 API」不随面板打开全量绘制。 */
function fillPanelOps(id){
  const host = document.querySelector('[data-ops-for="' + id + '"]');
  if (!host || host.dataset.filled === '1') return;
  const det = host.closest ? host.closest('details') : null;
  if (det && !det.open) {
    if (!det.dataset.v2lazy) {
      det.dataset.v2lazy = '1';
      det.addEventListener('toggle', function () { if (det.open) fillPanelOps(id); });
    }
    return;
  }
  const panel = CONFIG.panels.find(p => p.id === id);
  if (!panel) return;
  host.innerHTML = panel.ops.map((op, i) => renderOp(panel, i)).join('');
  host.dataset.filled = '1';
}

function renderPanel(panel){
  if (panel.id === 'status') {
    /* 终端 · 宿主是页模块（V2 新增）：TerminalModule 渲染 KPI 格＋master-detail。
       端点表单复用 renderOp（ops 逻辑不变），无独立 data-ops-for 容器。 */
    return '<div class="panel" id="panel-' + panel.id + '" data-ph="' + panel.id + '">'
      + panelHeadV2(panel)
      + '<div id="term-module"></div>'
      + '</div>';
  }
  if (panel.custom === 'bank') {
    /* 银行 · 金融是页模块（懒加载）：占位容器 + BankModule.open() 初始化。
       子页：账户 / 交易流水 / 收支汇总 / 账单 / 预算 / 信贷 / 对账。
       「高级操作」复用配置驱动的 ops 渲染（data-ops-for=finance），首次展开才填。 */
    return '<div class="panel" id="panel-' + panel.id + '" data-ph="' + panel.id + '">'
      + panelHeadV2(panel)
      + '<div id="bank-module"></div>'
      + '<details class="bank-adv"><summary>高级操作 · 原始 API（全部端点，含 Try-it 字段）</summary>'
      + '<div class="panel-ops" data-ops-for="' + panel.id + '"></div></details>'
      + '</div>';
  }
  if (panel.custom === 'hospital') {
    /* 医院 · 健康是页模块（懒加载）：占位容器 + HospitalModule.open() 初始化。
       子页：总览 / 档案 / 记录 / 预约 / 药物·提醒 / 体征 / 就诊历史 / 评估·医保。
       「高级操作」复用配置驱动的 ops 渲染（data-ops-for=hospital），首次展开才填。 */
    return '<div class="panel" id="panel-' + panel.id + '" data-ph="' + panel.id + '">'
      + panelHeadV2(panel)
      + '<div id="hospital-module"></div>'
      + '<details class="hosp-adv"><summary>高级操作 · 原始 API（全部端点，含 Try-it 字段）</summary>'
      + '<div class="panel-ops" data-ops-for="' + panel.id + '"></div></details>'
      + '</div>';
  }
  if (panel.id === 'company') {
    /* 公司模块是专用页模块（懒加载）：占位容器，首次进入由 CompanyModule 初始化。 */
    return '<div class="panel" id="panel-company" data-ph="company">'
      + panelHeadV2(panel)
      + '<div id="company-module"></div></div>';
  }
  if (panel.view === 'relations') {
    /* 关系模块是页模块（懒加载）：首次进入由 RelationsModule 初始化。
       子页：关系图谱 / 人物档案 / 权限·分组 / 群记忆 / 关系变迁 / 写入操作。 */
    return '<div class="panel" id="panel-relations" data-ph="relations">'
      + panelHeadV2(panel)
      + '<div class="rel-workspace">'
      + '<div class="rel-tabs" id="relTabs" role="tablist"></div>'
      + '<div class="rel-notice" id="relNotice" role="status" aria-live="polite"></div>'
      + '<div class="rel-view" id="relView-graph" role="tabpanel"></div>'
      + '<div class="rel-view" id="relView-people" role="tabpanel"></div>'
      + '<div class="rel-view" id="relView-perms" role="tabpanel"></div>'
      + '<div class="rel-view" id="relView-gmem" role="tabpanel"></div>'
      + '<div class="rel-view" id="relView-trans" role="tabpanel"></div>'
      + '<div class="rel-view" id="relView-ops" role="tabpanel">'
      + '<div class="panel-ops" data-ops-for="relations"></div></div>'
      + '</div></div>';
  }
  return '<div class="panel" id="panel-' + panel.id + '" data-ph="' + panel.id + '">'
    + panelHeadV2(panel)
    + '<div class="panel-ops" data-ops-for="' + panel.id + '"></div>'
    + '</div>';
}

function renderIndexPanel(){
  return '<div class="panel" id="panel-index">'
    + '<div class="panel-head">' + panelIcon('index')
    + '<div><h2>模块索引</h2><p>全部数据平台模块（完整参数与 Try it out 在 /docs）</p></div></div>'
    + '<div class="grid" id="index-grid"></div>'
    + '<p class="note-block">账本类表（交易 / 健康记录 / 公司记录）为只追加，修改以「对照组」追加在原文之下。'
    + '操作需 Bearer token（工具栏输入，存 localStorage）；owner_entity_id 为全局默认，自动预填。</p>'
    + '</div>';
}
async function loadIndex(){
  indexLoaded = true;
  const grid = $('#index-grid');
  if (!grid) return;
  let counts = {};
  try {
    const spec = await fetch('/openapi.json').then(r => r.json());
    for (const [path, ops] of Object.entries(spec.paths || {})) {
      for (const [method, op] of Object.entries(ops)) {
        for (const tag of (op.tags || [])) counts[tag] = (counts[tag] || 0) + 1;
      }
    }
  } catch (e) {}
  grid.innerHTML = CONFIG.modules.map(([tag, name, blurb]) => {
    const n = counts[tag] || 0;
    return '<div class="card"><span class="tag">' + esc(tag) + '</span><h3>' + esc(name) + '</h3>'
      + '<p>' + esc(blurb) + '</p><div>端点 <b>' + n + '</b> · '
      + '<a href="/docs#tag/' + encodeURIComponent(tag) + '" target="_blank" rel="noopener">操作台 →</a></div></div>';
  }).join('');
}

/* ---- 终端 · 宿主：实时状态（loadTermStatus）----
   /health/live ＋ /health/ready ＋ /v1/memory/health ＋ /v1/autonomy/state/{owner}
   ＋ /openapi.json 端点计数。首页 stat 格与 TerminalModule KPI 格共用缓存，
   30 秒内复用；工具栏保存 / 手动刷新强制重取。 */
let termStatusCache = null;
const termStatusSubs = [];
function onTermStatus(fn){
  termStatusSubs.push(fn);
  if (termStatusCache) { try { fn(termStatusCache); } catch (e) {} }
}
async function loadTermStatus(force){
  if (!force && termStatusCache && Date.now() - termStatusCache.ts < 30000) {
    paintTermStatus(termStatusCache);
    return termStatusCache;
  }
  const tk = token();
  const hdr = tk ? { Authorization: 'Bearer ' + tk } : {};
  const get = async (path) => {
    try {
      const r = await fetch(path, { headers: hdr, cache: 'no-store' });
      const t = await r.text();
      let d = null;
      try { d = JSON.parse(t); } catch (e) { d = t; }
      return { ok: r.ok, status: r.status, data: d };
    } catch (e) { return { ok: false, status: 0, data: null }; }
  };
  const owner = ownerDefault();
  const [live, ready, mem, auton, spec] = await Promise.all([
    get('/health/live'),
    get('/health/ready'),
    get('/v1/memory/health'),
    owner ? get('/v1/autonomy/state/' + encodeURIComponent(owner)) : Promise.resolve(null),
    get('/openapi.json'),
  ]);
  let epCount = 0;
  if (spec && spec.ok && spec.data && spec.data.paths) {
    for (const p of Object.values(spec.data.paths)) epCount += Object.keys(p).length;
  }
  termStatusCache = { ts: Date.now(), live, ready, mem, auton, epCount, owner };
  paintTermStatus(termStatusCache);
  termStatusSubs.forEach(fn => { try { fn(termStatusCache); } catch (e) {} });
  return termStatusCache;
}
function paintTermStatus(ts){
  const set = (id, v, cls, s) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = v;
    el.className = 'v' + (cls ? ' ' + cls : '');
    const sub = document.getElementById(id + '-s');
    if (sub && s != null) sub.textContent = s;
  };
  set('stat-live', ts.live.ok ? '在线' : '不可达', ts.live.ok ? 'ok' : 'bad', '/health/live · HTTP ' + (ts.live.status || '—'));
  set('stat-db', ts.ready.ok ? '就绪' : '不可用', ts.ready.ok ? 'ok' : 'bad', '/health/ready · HTTP ' + (ts.ready.status || '—'));
  set('stat-mem', ts.mem.ok ? '正常' : '不可用', ts.mem.ok ? 'ok' : 'bad', '/v1/memory/health · 快照可读');
  if (ts.auton) {
    const d = ts.auton.data || {};
    const n = d.open_thread_count != null ? d.open_thread_count : '—';
    const act = d.today && d.today.activity_count != null ? d.today.activity_count : null;
    set('stat-auton', String(n), '', '开放线程' + (act != null ? ' · 今日活动 ' + act : ' · /v1/autonomy/state'));
  } else {
    set('stat-auton', '—', '', '设置 owner_entity_id 后读取自主运行状态');
  }
  set('stat-ep', ts.epCount ? String(ts.epCount) : '—', '', 'OpenAPI 端点总数');
  const totalOps = CONFIG.panels.reduce((n, p) => n + (p.ops ? p.ops.length : 0), 0);
  set('stat-ops', String(totalOps), '', '配置驱动 ops · 功能不变');
}

/* ---- 首页总览：hero＋实时 stat 格＋12 模块直达卡 ---- */
const HOME_CARDS = [
  { id: 'status' }, { id: 'finance' }, { id: 'hospital' }, { id: 'company' }, { id: 'relations' },
  { id: 'life' }, { id: 'memory-ops' }, { id: 'persona' }, { id: 'ops' }, { id: 'knowledge' },
  { id: 'context' }, { id: 'index' },
];
const CONTEXT_CARD = {
  id: 'context', name: '上下文引擎',
  blurb: '/v1/context/retrieve · 识别 / 组装 / 记忆更新（Context Retrieval Engine，原文与模型摘要来源分开）',
};
function homeCardHtml(c){
  const p = CONFIG.panels.find(x => x.id === c.id) || null;
  let name, blurb, count, goto, hue;
  if (c.id === 'context') {
    name = CONTEXT_CARD.name; blurb = CONTEXT_CARD.blurb;
    count = '4 ops'; hue = 'context'; goto = 'goContext()';
  } else if (c.id === 'index') {
    name = '模块索引'; blurb = '全部数据平台模块目录（完整参数与 Try it out 在 /docs）';
    count = CONFIG.modules.length + ' 模块'; hue = 'index'; goto = "show('index')";
  } else {
    name = p ? p.name : c.id;
    blurb = p ? p.blurb : '';
    count = p && p.ops ? p.ops.length + ' ops' : '';
    hue = c.id; goto = "show('" + c.id + "')";
  }
  return '<button type="button" class="home-card reveal" data-hc="' + hue + '" onclick="' + goto + '">'
    + '<span class="hc-top">' + iconSvg(hue, 'hc-ico')
    + '<span class="hc-name">' + esc(name) + '</span>'
    + (count ? '<span class="hc-count">' + esc(count) + '</span>' : '') + '</span>'
    + '<span class="hc-blurb">' + esc(blurb) + '</span>'
    + '<span class="hc-arrow">进入 <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span>'
    + '</button>';
}
function renderHome(){
  const host = document.getElementById('homeView');
  if (!host) return;
  const totalOps = CONFIG.panels.reduce((n, p) => n + (p.ops ? p.ops.length : 0), 0);
  host.innerHTML =
    '<div class="hero reveal">'
    + '<div>'
    + '<div class="hero-eyebrow">Cognitive Data Platform</div>'
    + '<h1>Amo 认知数据平台</h1>'
    + '<p class="hero-sub">全模块操作控制面板 · 查询 / 录入 / 触发 / 检索。'
    + CONFIG.panels.length + ' 个配置面板 · ' + totalOps + ' 个 ops · 五个页模块懒加载（终端 / 银行 / 医院 / 公司 / 关系）。</p>'
    + '</div>'
    + '<div class="hero-side">'
    + '<button type="button" class="hero-btn primary" onclick="loadTermStatus(true)">'
    + '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.6-6.3"/><path d="M21 3v6h-6"/></svg>刷新状态</button>'
    + '<a class="hero-btn" href="/docs" target="_blank" rel="noopener">Swagger /docs</a>'
    + '</div></div>'
    + '<div class="home-stats" id="homeStats">'
    + '<div class="stat-cell reveal"><div class="k">服务存活</div><div class="v" id="stat-live">—</div><div class="s" id="stat-live-s">/health/live</div></div>'
    + '<div class="stat-cell reveal"><div class="k">数据库</div><div class="v" id="stat-db">—</div><div class="s" id="stat-db-s">/health/ready</div></div>'
    + '<div class="stat-cell reveal"><div class="k">记忆系统</div><div class="v" id="stat-mem">—</div><div class="s" id="stat-mem-s">/v1/memory/health</div></div>'
    + '<div class="stat-cell reveal"><div class="k">自主运行</div><div class="v" id="stat-auton">—</div><div class="s" id="stat-auton-s">/v1/autonomy/state</div></div>'
    + '<div class="stat-cell reveal"><div class="k">平台端点</div><div class="v" id="stat-ep">—</div><div class="s" id="stat-ep-s">OpenAPI</div></div>'
    + '<div class="stat-cell reveal"><div class="k">操作数</div><div class="v" id="stat-ops">—</div><div class="s" id="stat-ops-s">PANELS 配置</div></div>'
    + '</div>'
    + '<div class="home-band-head reveal"><h2>模块直达</h2>'
    + '<p class="note">12 个直达卡：五个页模块（首访才初始化）＋配置面板＋上下文引擎＋模块索引。账本类表只追加，修改以对照组追加。</p></div>'
    + '<div class="home-cards" id="homeCards">' + HOME_CARDS.map(homeCardHtml).join('') + '</div>'
    + '<div class="home-foot reveal"><span>操作需 Bearer token（工具栏输入，存 localStorage）；owner_entity_id 为全局默认，自动预填。</span>'
    + '<span>终端 · 宿主状态每 30 秒自动复用缓存，可手动刷新。</span></div>';
}
/* 上下文引擎直达：关系面板「写入操作」子页（/v1/context/* ops 所在） */
function goContext(){
  show('relations');
  const b = document.querySelector('#relTabs [data-view="ops"]');
  if (b) b.click();
}

/* ---- 左栏导航：图标＋ops 计数＋折叠＋移动抽屉 ---- */
function navItemHtml(id, label, iconId, count){
  return '<button type="button" class="nav-item" data-id="' + id + '" onclick="show(\\'' + id + '\\')" aria-pressed="false">'
    + iconSvg(iconId, 'nico')
    + '<span class="nlabel">' + esc(label) + '</span>'
    + (count != null && count !== '' ? '<span class="ncount">' + esc(String(count)) + '</span>' : '')
    + '</button>';
}
function renderRailNav(){
  const byId = {};
  CONFIG.panels.forEach(p => { byId[p.id] = p; });
  let html = '<div class="nav-group">' + navItemHtml('home', '首页总览', 'home', '') + '</div>';
  html += RAIL_GROUPS.map(([title, ids]) => {
    const items = ids.map(id => {
      if (id === 'index') return navItemHtml('index', '模块索引', 'index', CONFIG.modules.length);
      const p = byId[id];
      return p ? navItemHtml(p.id, p.name, p.id, (p.ops || []).length) : '';
    }).filter(Boolean).join('');
    return items ? '<div class="nav-group"><span class="nav-title">' + esc(title) + '</span>' + items + '</div>' : '';
  }).join('');
  document.getElementById('railNav').innerHTML = html;
}
function initRailChrome(){
  const shell = document.getElementById('homeShell');
  const scrim = document.getElementById('railScrim');
  const KEY = 'amo_panel_rail';
  try { if (localStorage.getItem(KEY) === '1') shell.classList.add('rail-collapsed'); } catch (e) {}
  document.getElementById('railCollapse').addEventListener('click', function () {
    shell.classList.toggle('rail-collapsed');
    try { localStorage.setItem(KEY, shell.classList.contains('rail-collapsed') ? '1' : '0'); } catch (e) {}
  });
  const openDrawer = () => { shell.classList.add('rail-open'); scrim.classList.add('show'); };
  const closeDrawer = () => { shell.classList.remove('rail-open'); scrim.classList.remove('show'); };
  document.getElementById('railOpen').addEventListener('click', openDrawer);
  document.getElementById('railClose').addEventListener('click', closeDrawer);
  scrim.addEventListener('click', closeDrawer);
  document.getElementById('railNav').addEventListener('click', function (e) {
    if (e.target.closest && e.target.closest('.nav-item') && window.matchMedia('(max-width: 900px)').matches) closeDrawer();
  });
  window.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeDrawer(); });
}

/* ---- 主题：白色默认，暗色仅手动切换（记忆） ---- */
function initThemeToggle(){
  const root = document.documentElement;
  const KEY = 'amo_panel_theme';
  const btn = document.getElementById('themeToggle');
  const apply = (v) => {
    root.setAttribute('data-theme', v);
    if (btn) btn.setAttribute('aria-pressed', v === 'dark' ? 'true' : 'false');
  };
  apply(root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light');
  if (btn) btn.addEventListener('click', function () {
    const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    apply(next);
    try { localStorage.setItem(KEY, next); } catch (e) {}
  });
}

/* ---- 渐显：IntersectionObserver（reduced-motion / 无 IO 时直接可见） ---- */
const revealIO = (typeof IntersectionObserver === 'function'
  && !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches))
  ? new IntersectionObserver(function (entries) {
      entries.forEach(en => {
        if (en.isIntersecting) { en.target.classList.add('in'); revealIO.unobserve(en.target); }
      });
    }, { rootMargin: '0px 0px -5% 0px', threshold: 0.04 })
  : null;
function initRevealFallback(){
  if (!revealIO) document.documentElement.classList.add('no-motion');
}
function revealScan(root){
  if (!revealIO) return;
  (root || document).querySelectorAll('.reveal:not(.in)').forEach(el => revealIO.observe(el));
}

/* ---- confirmation-dialog：<dialog> 主题化＋danger ---- */
const cdQueue = [];
let cdActive = null;
function amoConfirm(opts){
  const o = (typeof opts === 'string') ? { message: opts } : (opts || {});
  const dialog = document.getElementById('confirmationDialog');
  if (!dialog || typeof dialog.showModal !== 'function') {
    return Promise.resolve(window.confirm(o.message || '确认此操作？'));
  }
  return new Promise(resolve => {
    cdQueue.push({ o, resolve });
    if (cdActive) return;
    const item = cdQueue.shift();
    cdActive = item;
    document.getElementById('cdTitle').textContent = item.o.title || '请确认此操作';
    document.getElementById('cdMessage').textContent = item.o.message || '';
    document.getElementById('cdCancel').textContent = item.o.cancelText || '取消';
    document.getElementById('cdAccept').textContent = item.o.confirmText || '确认';
    dialog.dataset.intent = item.o.danger ? 'danger' : 'normal';
    dialog.showModal();
    document.getElementById('cdCancel').focus();
  });
}
function cdFinish(confirmed){
  if (!cdActive) return;
  const item = cdActive;
  cdActive = null;
  const dialog = document.getElementById('confirmationDialog');
  if (dialog.open) dialog.close(confirmed ? 'confirm' : 'cancel');
  item.resolve(confirmed);
  Promise.resolve().then(() => {
    if (cdQueue.length) {
      const next = cdQueue.shift();
      cdActive = next;
      document.getElementById('cdTitle').textContent = next.o.title || '请确认此操作';
      document.getElementById('cdMessage').textContent = next.o.message || '';
      document.getElementById('cdCancel').textContent = next.o.cancelText || '取消';
      document.getElementById('cdAccept').textContent = next.o.confirmText || '确认';
      document.getElementById('confirmationDialog').dataset.intent = next.o.danger ? 'danger' : 'normal';
      document.getElementById('confirmationDialog').showModal();
      document.getElementById('cdCancel').focus();
    }
  });
}
function initConfirmDialog(){
  const dialog = document.getElementById('confirmationDialog');
  if (!dialog) return;
  document.getElementById('cdCancel').addEventListener('click', () => cdFinish(false));
  document.getElementById('cdAccept').addEventListener('click', () => cdFinish(true));
  dialog.addEventListener('cancel', e => { e.preventDefault(); cdFinish(false); });
  dialog.addEventListener('click', e => {
    if (e.target !== dialog) return;
    const b = dialog.getBoundingClientRect();
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) cdFinish(false);
  });
  /* DELETE ops 执行前确认（danger）：capture 阶段拦截 inline onclick，
     runOp 本体不动——确认后以相同参数调用。 */
  document.addEventListener('click', function (e) {
    const btn = e.target.closest ? e.target.closest('button.run') : null;
    if (!btn) return;
    const m = /runOp\\('([^']+)',\\s*(\\d+)/.exec(btn.getAttribute('onclick') || '');
    if (!m) return;
    const panel = CONFIG.panels.find(p => p.id === m[1]);
    const op = panel && panel.ops[parseInt(m[2], 10)];
    if (!op || op.method !== 'DELETE') return;
    e.preventDefault();
    e.stopPropagation();
    const outEl = btn.parentNode.nextElementSibling;
    amoConfirm({
      title: '确认执行 DELETE 操作',
      message: op.label + ' · ' + op.method + ' ' + op.path + ' —— 该操作将删除数据，确认继续？',
      danger: true, confirmText: '执行删除', cancelText: '取消',
    }).then(ok => { if (ok) runOp(m[1], parseInt(m[2], 10), outEl); });
  }, true);
}

/* ---- 面板切换 / 渲染 ---- */
let indexLoaded = false;
function show(id){
  const home = id === 'home';
  const hv = document.getElementById('homeView');
  if (hv) hv.hidden = !home;
  document.querySelectorAll('#content .panel').forEach(p => p.classList.toggle('show', !home && p.id === 'panel-' + id));
  document.querySelectorAll('#railNav .nav-item').forEach(b => {
    const on = b.dataset.id === id;
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', String(on));
  });
  const vt = document.getElementById('viewTitle');
  if (vt) {
    if (home) vt.innerHTML = '首页总览<small>hero · 实时状态 · 12 模块直达</small>';
    else {
      const p = CONFIG.panels.find(x => x.id === id);
      vt.textContent = p ? p.name : (id === 'index' ? '模块索引' : id);
    }
  }
  if (home) {
    loadTermStatus(false);
    revealScan(hv);
    return;
  }
  fillPanelOps(id);
  if (id === 'index' && !indexLoaded) loadIndex();
  if (id === 'finance' && window.BankModule) window.BankModule.open();
  if (id === 'company' && window.CompanyModule) window.CompanyModule.open();
  if (id === 'relations' && window.RelationsModule) window.RelationsModule.open();
  if (id === 'hospital' && window.HospitalModule) window.HospitalModule.open();
  if (id === 'status' && window.TerminalModule) window.TerminalModule.open();
  const el = document.getElementById('panel-' + id);
  if (el) revealScan(el);
}

function render(){
  renderRailNav();
  renderHome();
  const content = document.getElementById('content');
  content.innerHTML = CONFIG.panels.map(renderPanel).join('') + renderIndexPanel();
  const totalOps = CONFIG.panels.reduce((n, p) => n + (p.ops ? p.ops.length : 0), 0);
  const chip = document.getElementById('topbarChip');
  if (chip) chip.textContent = totalOps + ' ops · ' + CONFIG.panels.length + ' 面板 · ' + CONFIG.modules.length + ' 模块';
  show('home');
}

async function checkHealth(){
  const dot = $('#dot'), st = $('#status-text');
  try {
    const r = await fetch('/health/ready');
    if (r.ok) { dot.classList.add('ok'); st.textContent = '数据库就绪'; }
    else { dot.classList.add('bad'); st.textContent = '数据库不可用 (' + r.status + ')'; }
  } catch (e) { dot.classList.add('bad'); st.textContent = '无法连接'; }
}

function saveToolbar(){
  localStorage.setItem('amo_panel_token', $('#token-input').value.trim());
  localStorage.setItem('amo_panel_owner', $('#owner-input').value.trim());
  if (window.BankModule) window.BankModule.onToolbarSave();
  if (window.CompanyModule) window.CompanyModule.onToolbarSave();
  if (window.RelationsModule) window.RelationsModule.onToolbarSave();
  if (window.HospitalModule) window.HospitalModule.onToolbarSave();
  loadTermStatus(true);
}

function initToolbar(){
  $('#token-input').value = token();
  $('#owner-input').value = ownerDefault();
}

initThemeToggle();
initRailChrome();
initConfirmDialog();
initRevealFallback();
initToolbar();
render();
checkHealth();
