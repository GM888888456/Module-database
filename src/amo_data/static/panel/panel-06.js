/* ===== 终端 · 宿主模块（V2 新增，2026-12-07）=====
   五模块之「终端」：宿主 / 平台自身状态的只读控制台。
   数据面：loadTermStatus()（外壳主脚本）——/health/live ＋ /health/ready ＋
   /v1/memory/health ＋ /v1/autonomy/state/{owner} ＋ /openapi.json 端点计数。
   结构：panelHead v2（外壳 renderPanel 注入）＋ KPI 格 ＋ master-detail
   （左＝端点清单，右＝选中端点的表单 / 输出，复用 renderOp，ops 逻辑不变）。
   首次进入「终端 · 宿主」才初始化；状态 30 秒缓存，可手动刷新。 */
window.TerminalModule = (function () {
  'use strict';
  var st = { inited: false, subbed: false, sel: -1 };

  function $(s, el) { return (el || document).querySelector(s); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c];
    });
  }
  function panel() {
    return (typeof CONFIG !== 'undefined')
      ? CONFIG.panels.find(function (p) { return p.id === 'status'; }) : null;
  }
  function g(id) { return document.getElementById(id); }

  function kpiCell(k, v, s, cls) {
    return '<div class="kpi-cell"><div class="k">' + esc(k) + '</div>'
      + '<div class="v' + (cls ? ' ' + cls : '') + '">' + esc(v) + '</div>'
      + (s ? '<div class="s">' + esc(s) + '</div>' : '') + '</div>';
  }

  /* KPI 格：订阅外壳 loadTermStatus 的实时状态 */
  function paintKpis(ts) {
    var host = g('termKpis');
    if (!host) return;
    if (!ts) {
      host.innerHTML = kpiCell('状态', '—', '尚未加载');
      return;
    }
    var auton = ts.auton && ts.auton.data ? ts.auton.data : null;
    var threads = auton && auton.open_thread_count != null ? String(auton.open_thread_count) : '—';
    var acts = auton && auton.today && auton.today.activity_count != null
      ? String(auton.today.activity_count) : null;
    host.innerHTML =
      kpiCell('服务存活', ts.live && ts.live.ok ? '在线' : '不可达',
        '/health/live · HTTP ' + ((ts.live && ts.live.status) || '—'),
        ts.live && ts.live.ok ? 'ok' : 'bad')
      + kpiCell('数据库', ts.ready && ts.ready.ok ? '就绪' : '不可用',
        '/health/ready · HTTP ' + ((ts.ready && ts.ready.status) || '—'),
        ts.ready && ts.ready.ok ? 'ok' : 'bad')
      + kpiCell('记忆系统', ts.mem && ts.mem.ok ? '正常' : '不可用',
        '/v1/memory/health · observability 快照',
        ts.mem && ts.mem.ok ? 'ok' : 'bad')
      + kpiCell('开放线程', threads,
        auton ? ('自主运行状态' + (acts != null ? ' · 今日活动 ' + acts : '')) : '需设置 owner_entity_id',
        auton && Number(threads) > 0 ? 'warn' : '')
      + kpiCell('平台端点', ts.epCount ? String(ts.epCount) : '—', 'OpenAPI 端点总数', '')
      + kpiCell('最近更新', new Date(ts.ts).toTimeString().slice(0, 8), '30 秒缓存 · 可手动刷新', '');
    var meta = g('termMeta');
    if (meta) {
      meta.innerHTML = '<span class="chip mono">owner ' + esc(ts.owner ? ts.owner.slice(0, 8) + '…' : '未设置') + '</span>'
        + '<span class="chip">' + esc((ts.auton && ts.auton.data && ts.auton.data.open_threads && ts.auton.data.open_threads.length) != null
            ? ts.auton.data.open_threads.length + ' 条开放线程' : '线程明细见 /v1/autonomy/state') + '</span>';
    }
  }

  /* master-detail：左＝端点清单（status 面板 ops），右＝renderOp 表单/输出 */
  function renderList() {
    var host = g('termList');
    var p = panel();
    if (!host || !p) return;
    host.innerHTML = p.ops.map(function (op, i) {
      return '<button type="button" class="md-item' + (st.sel === i ? ' active' : '') + '" data-i="' + i + '">'
        + '<span class="verb ' + op.method + '">' + op.method + '</span>'
        + '<span class="mi-main"><span class="mi-name">' + esc(op.label) + '</span>'
        + '<span class="mi-path">' + esc(op.path) + '</span></span>'
        + '</button>';
    }).join('');
  }
  function selectOp(i) {
    st.sel = i;
    var p = panel();
    if (!p) return;
    renderList();
    var detail = g('termDetail');
    if (detail) detail.innerHTML = renderOp(p, i);
  }

  function buildShell() {
    var host = g('term-module');
    if (!host) return;
    host.innerHTML =
      '<div class="strip-head"><span>宿主实时状态 · KPI</span>'
      + '<span class="sp"><span id="termMeta" style="display:inline-flex;gap:6px;flex-wrap:wrap"></span>'
      + '<button type="button" class="mini-btn" id="termRefresh">'
      + '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.6-6.3"/><path d="M21 3v6h-6"/></svg>刷新状态</button></span></div>'
      + '<div class="kpi-strip" id="termKpis"></div>'
      + '<div class="md">'
      + '<div class="md-list"><div class="md-list-head">端点清单 · status ops</div><div id="termList"></div></div>'
      + '<div class="md-detail" id="termDetail"><div class="md-empty">选择左侧端点查看表单与执行输出</div></div>'
      + '</div>'
      + '<p class="note-block">终端 · 宿主为只读状态台：服务存活 / 数据库 / 记忆系统 / 自主运行线程均来自 /health 与 /v1 API。'
      + '右栏表单与「状态总览」配置 ops 完全同源（renderOp 复用）——写操作请走对应领域模块。</p>';
    g('termList').addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('.md-item') : null;
      if (b) selectOp(parseInt(b.getAttribute('data-i'), 10));
    });
    g('termRefresh').addEventListener('click', function () {
      loadTermStatus(true);
    });
    /* 默认选中第一个端点（服务根信息） */
    if (panel() && panel().ops.length) selectOp(0);
  }

  function open() {
    var host = g('term-module');
    if (!host) return;
    if (!st.inited) {
      st.inited = true;
      buildShell();
    }
    if (!st.subbed) {
      st.subbed = true;
      onTermStatus(paintKpis);
    }
    loadTermStatus(false);
  }

  return { open: open };
})();
