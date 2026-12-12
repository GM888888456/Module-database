/* ============ 关系工作区模块 RelationsModule（2026-12-06 关系模块完整版） ============
   对照 private_companion「关系与记忆 / 关系与权限」两页：
   关系图谱 / 人物档案 / 权限 · 分组 / 群记忆 / 关系变迁 / 写入操作。
   渲染性能：BFS 环状确定性布局（无力学模拟、零抖动），canvas 静态绘制——
   只在数据/交互变化时重绘；标签只画高度数节点（缩放后全画）；列表分页截断；
   每个子页首次进入才拉数据。数据面：/v1/relations/*（迁移 060）。 */
(function () {
  'use strict';
  var VIEWS = [
    ['graph', '关系图谱'], ['people', '人物档案'], ['perms', '权限 · 分组'],
    ['gmem', '群记忆'], ['trans', '关系变迁'], ['ops', '写入操作']
  ];
  var STATE_LABELS = {
    PROPOSED: '待审阅', REVIEWED: '已审阅', ADOPTED: '已采用', RETRACTED: '已撤回',
    PENDING: '待审阅', DISMISSED: '已忽略',
    pending: '待审阅', reviewed: '已审阅', adopted: '已采用',
    retracted: '已撤回', disputed: '争议中', dismissed: '已忽略',
    ACTIVE: '生效', INACTIVE: '停用', ENDED: '已结束', DISPUTED: '争议中'
  };
  var VIS_LABELS = { PRIVATE: '私有', RELATIONSHIP: '关系域', GROUP: '群域', PUBLIC: '公开' };
  var GRANT_LEVELS = ['DEFAULT', 'INNER', 'FAMILY', 'FRIEND', 'ACQUAINTANCE', 'STRANGER', 'CUSTOM'];

  function $(s, el) { return (el || document).querySelector(s); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c];
    });
  }
  function tokenVal() { return (localStorage.getItem('amo_panel_token') || '').trim(); }
  function reqHeaders(json) {
    var h = {};
    if (json) h['Content-Type'] = 'application/json';
    var tk = tokenVal();
    if (tk) h['Authorization'] = 'Bearer ' + tk;
    return h;
  }
  async function apiGet(path) {
    var r = await fetch(path, { headers: reqHeaders(false), cache: 'no-store' });
    var t = await r.text(); var d = null;
    try { d = JSON.parse(t); } catch (e) { d = t; }
    if (!r.ok) throw new Error((d && d.detail) || ('HTTP ' + r.status));
    return d;
  }
  async function apiPost(path, body) {
    var r = await fetch(path, { method: 'POST', headers: reqHeaders(true), body: JSON.stringify(body || {}) });
    var t = await r.text(); var d = null;
    try { d = JSON.parse(t); } catch (e) { d = t; }
    if (!r.ok) throw new Error((d && (d.detail || d.msg)) || ('HTTP ' + r.status));
    return d;
  }
  function fmtTime(v) {
    if (!v) return '—';
    try { return new Date(v).toLocaleString('zh-CN', { hour12: false }); } catch (e) { return String(v); }
  }
  function fmtDay(v) {
    if (!v) return '—';
    try { return new Date(v).toLocaleDateString('zh-CN'); } catch (e) { return String(v); }
  }
  function shortId(v) { return String(v || '').slice(0, 8); }
  function stateBadge(state) {
    var s = String(state == null ? '' : state);
    return '<span class="rel-badge st-' + esc(s.toLowerCase()) + '">'
      + esc(STATE_LABELS[s] || s || '—') + '</span>';
  }
  function visBadge(vis) {
    return '<span class="rel-badge vis">' + esc(VIS_LABELS[vis] || vis || '—') + '</span>';
  }
  function typeBadge(t) { return '<span class="rel-badge type">' + esc(t || '—') + '</span>'; }

  var toastTimer = null;
  function toast(msg, isErr) {
    var el = document.getElementById('relToast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'relToast';
      el.style.cssText = 'position:fixed;left:50%;bottom:26px;transform:translateX(-50%);z-index:99;'
        + 'padding:8px 16px;border-radius:10px;font-size:12.5px;box-shadow:var(--t-shadow-deep);'
        + 'background:var(--t-surface);border:1px solid var(--t-line);color:var(--t-text);'
        + 'opacity:0;transition:opacity .2s ease;pointer-events:none;max-width:80vw;';
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.style.borderColor = isErr ? 'var(--t-risk)' : 'var(--t-ok)';
    el.style.opacity = '1';
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.style.opacity = '0'; }, 2800);
  }
  function notice(msg, isErr) {
    var el = document.getElementById('relNotice');
    if (!el) return;
    el.textContent = msg || '';
    el.className = 'rel-notice' + (msg ? ' show' : '') + (isErr ? '' : ' ok');
  }

  var M = {
    inited: false,
    view: 'graph',
    graph: null,
    layout: null,
    tf: { k: 1, x: 0, y: 0 },
    selNode: null,
    gFilter: { vis: '', status: '' },
    people: { q: '', type: '', offset: 0, items: [], total: 0, sel: null, loading: false },
    gmem: { state: '', groupKey: '', items: [] },
    trans: null,
    perms: null,
    loaded: {}
  };

  /* ---------- 图谱：颜色 / 布局 / 绘制 ---------- */
  function graphColors() {
    var cs = getComputedStyle(document.documentElement);
    function v(name, fallback) { return (cs.getPropertyValue(name) || '').trim() || fallback; }
    return {
      text: v('--t-text', '#221e30'), faint: v('--t-text-faint', '#8d8799'),
      line: v('--t-line', '#e9e7f0'), lineFirm: v('--t-line-firm', '#d9d6e3'),
      accent: v('--t-accent', '#d5478f'), ok: v('--t-ok', '#17966b'),
      info: v('--t-info', '#3d5fc4'), warn: v('--t-warn', '#a16207'),
      risk: v('--t-risk', '#e5484d'), surface: v('--t-surface', '#ffffff')
    };
  }
  var TYPE_COLOR_KEYS = {
    PERSON: 'accent', PLACE: 'info', ORGANIZATION: 'ok', TEAM: 'ok',
    GROUP: 'ok', GROUP_CHAT: 'ok', COMMUNITY: 'ok',
    EDUCATIONAL_INSTITUTION: 'warn', SOFTWARE_PRODUCT: 'warn'
  };
  function nodeColor(type, C) {
    var key = TYPE_COLOR_KEYS[String(type || '').toUpperCase()];
    return key ? C[key] : C.faint;
  }
  function nodeRadius(deg) {
    return Math.max(3.5, Math.min(11, 3.5 + Math.sqrt(deg || 0) * 1.6));
  }
  /* BFS 环状布局：度数最高节点居中，按跳数分层，孤立节点甩外环。确定性、O(n)。 */
  function computeLayout(nodes, edges) {
    var deg = {}, adj = {};
    edges.forEach(function (e) {
      deg[e.from_entity_id] = (deg[e.from_entity_id] || 0) + 1;
      deg[e.to_entity_id] = (deg[e.to_entity_id] || 0) + 1;
      (adj[e.from_entity_id] = adj[e.from_entity_id] || []).push(e.to_entity_id);
      (adj[e.to_entity_id] = adj[e.to_entity_id] || []).push(e.from_entity_id);
    });
    var center = nodes[0] || null;
    nodes.forEach(function (n) {
      if (center === null || (deg[n.id] || 0) > (deg[center.id] || 0)) center = n;
    });
    var depth = {};
    if (center) {
      depth[center.id] = 0;
      var queue = [center.id];
      while (queue.length) {
        var cur = queue.shift();
        (adj[cur] || []).forEach(function (nx) {
          if (depth[nx] === undefined) { depth[nx] = depth[cur] + 1; queue.push(nx); }
        });
      }
    }
    var rings = {};
    nodes.forEach(function (n) {
      var d = depth[n.id] !== undefined ? depth[n.id] : 99;
      (rings[d] = rings[d] || []).push(n);
    });
    var pos = {};
    var R0 = 95, RING = 135;
    Object.keys(rings).map(Number).sort(function (a, b) { return a - b; }).forEach(function (d) {
      var ring = rings[d];
      ring.sort(function (a, b) { return (deg[b.id] || 0) - (deg[a.id] || 0); });
      var radius = d === 0 ? 0 : (d === 99 ? R0 + RING * 3.4 : R0 + d * RING);
      ring.forEach(function (n, i) {
        var ang = (i / Math.max(1, ring.length)) * Math.PI * 2 + d * 0.37;
        pos[n.id] = { x: Math.cos(ang) * radius, y: Math.sin(ang) * radius };
      });
    });
    return { pos: pos, deg: deg, centerId: center ? center.id : null };
  }

  function drawGraph() {
    var cv = document.getElementById('relGraphCanvas');
    if (!cv || !M.graph || !M.layout) return;
    var frame = cv.parentElement;
    var dpr = window.devicePixelRatio || 1;
    var W = frame.clientWidth || 800;
    var H = cv.clientHeight || 560;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
      cv.width = Math.round(W * dpr);
      cv.height = Math.round(H * dpr);
    }
    var ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var C = graphColors();
    ctx.clearRect(0, 0, W, H);
    var visSet = M.gFilter.vis ? M.gFilter.vis.split(',') : null;
    var stSet = M.gFilter.status ? M.gFilter.status.split(',') : null;
    var nodes = M.graph.nodes.filter(function (n) {
      return !visSet || visSet.indexOf(n.visibility) >= 0;
    });
    var nodeIds = {};
    nodes.forEach(function (n) { nodeIds[n.id] = true; });
    var edges = M.graph.edges.filter(function (e) {
      if (!nodeIds[e.from_entity_id] || !nodeIds[e.to_entity_id]) return false;
      if (stSet && stSet.indexOf(e.status) < 0) return false;
      return true;
    });
    var pos = M.layout.pos, deg = M.layout.deg, tf = M.tf;
    ctx.save();
    ctx.translate(W / 2 + tf.x, H / 2 + tf.y);
    ctx.scale(tf.k, tf.k);
    edges.forEach(function (e) {
      var a = pos[e.from_entity_id], b = pos[e.to_entity_id];
      if (!a || !b) return;
      var w = Math.abs(Number(e.weight) || 1);
      ctx.strokeStyle = e.status === 'ACTIVE' ? C.lineFirm : C.line;
      ctx.lineWidth = Math.max(0.6, Math.min(5, 0.7 + w * 0.55));
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    });
    var labelBudget = tf.k > 1.15 ? nodes.length : 120;
    var labeled = {};
    nodes.slice().sort(function (a, b) { return (deg[b.id] || 0) - (deg[a.id] || 0); })
      .slice(0, labelBudget)
      .forEach(function (n) { labeled[n.id] = true; });
    nodes.forEach(function (n) {
      var p = pos[n.id];
      if (!p) return;
      var r = nodeRadius(deg[n.id]);
      ctx.beginPath();
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fillStyle = nodeColor(n.entity_type, C);
      ctx.globalAlpha = n.visibility === 'PRIVATE' ? 0.85 : 1;
      ctx.fill();
      ctx.globalAlpha = 1;
      if (M.selNode === n.id) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, r + 3.5, 0, Math.PI * 2);
        ctx.strokeStyle = C.accent;
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      if (labeled[n.id] || M.selNode === n.id) {
        ctx.font = '11px system-ui, sans-serif';
        ctx.fillStyle = C.text;
        ctx.textAlign = 'center';
        var name = String(n.canonical_name || '');
        if (name.length > 12) name = name.slice(0, 12) + '…';
        ctx.fillText(name, p.x, p.y + r + 12);
      }
    });
    ctx.restore();
    var st = document.getElementById('relGraphStats');
    if (st) {
      st.textContent = nodes.length + ' 节点 · ' + edges.length + ' 边'
        + (M.graph.node_total_capped ? ' · 节点达上限' : '')
        + (M.graph.edge_total_capped ? ' · 边达上限' : '');
    }
  }

  function hitNode(clientX, clientY) {
    var cv = document.getElementById('relGraphCanvas');
    if (!cv || !M.graph || !M.layout) return null;
    var rect = cv.getBoundingClientRect();
    var tf = M.tf;
    var wx = (clientX - rect.left - rect.width / 2 - tf.x) / tf.k;
    var wy = (clientY - rect.top - rect.height / 2 - tf.y) / tf.k;
    var best = null, bestD = Infinity;
    M.graph.nodes.forEach(function (n) {
      var p = M.layout.pos[n.id];
      if (!p) return;
      var dx = p.x - wx, dy = p.y - wy;
      var d2 = dx * dx + dy * dy;
      var hitR = (nodeRadius(M.layout.deg[n.id]) + 6) / Math.max(0.4, tf.k);
      if (d2 <= hitR * hitR && d2 < bestD) { best = n; bestD = d2; }
    });
    return best;
  }

  function showNodeCard(node, clientX, clientY) {
    var card = document.getElementById('relNodeCard');
    var frame = document.getElementById('relGraphFrame');
    if (!card || !frame) return;
    if (!node) { card.classList.remove('show'); return; }
    var degCount = (M.layout.deg && M.layout.deg[node.id]) || 0;
    card.innerHTML = '<div class="nm">' + esc(node.canonical_name) + '</div>'
      + '<div class="meta">' + typeBadge(node.entity_type) + ' ' + visBadge(node.visibility)
      + '<br/>关系 ' + degCount + ' 条 · ' + esc(shortId(node.id)) + '…<br/>'
      + '收录 ' + fmtDay(node.recorded_at) + '</div>'
      + '<div class="rel-toolbar">'
      + '<button class="rel-btn primary small" data-act="open">打开档案</button>'
      + '<button class="rel-btn small" data-act="close">关闭</button></div>';
    var rect = frame.getBoundingClientRect();
    var x = clientX - rect.left + 14;
    var y = clientY - rect.top + 10;
    x = Math.max(8, Math.min(x, rect.width - 220));
    y = Math.max(8, Math.min(y, rect.height - 140));
    card.style.left = x + 'px';
    card.style.top = y + 'px';
    card.classList.add('show');
    card.querySelector('[data-act="close"]').addEventListener('click', function () {
      card.classList.remove('show');
    });
    card.querySelector('[data-act="open"]').addEventListener('click', function () {
      card.classList.remove('show');
      M.people.sel = node.id;
      M.people.q = '';
      show('people');
      loadPerson(node.id);
    });
  }

  /* V2 新增：图谱 KPI 格（节点 / 关系边 / 人物 / 孤立节点）——数据来自已加载图谱，只读展示 */
  function paintRelKpis() {
    var host = $('#relKpis');
    if (!host) return;
    var gr = M.graph;
    if (!gr || !gr.nodes) { host.hidden = true; return; }
    var nodes = gr.nodes, edges = gr.edges || [];
    var persons = 0;
    nodes.forEach(function (n) { if ((n.entity_type || '') === 'PERSON') persons++; });
    var isolated = 0;
    if (M.layout && M.layout.deg) {
      nodes.forEach(function (n) { if (!M.layout.deg[n.id]) isolated++; });
    }
    var kpi = function (k, v, s) {
      return '<div class="rel-kpi"><div class="k">' + esc(k) + '</div><div class="v">' + esc(v) + '</div>'
        + (s ? '<div class="s">' + esc(s) + '</div>' : '') + '</div>';
    };
    host.innerHTML = kpi('节点', nodes.length, gr.node_total_capped ? '节点达上限' : '图谱当前范围')
      + kpi('关系边', edges.length, gr.edge_total_capped ? '边达上限' : '权重 = 互动累计')
      + kpi('人物', persons, 'PERSON 实体')
      + kpi('孤立节点', isolated || '—', '无任何关系边');
    host.hidden = false;
  }

  async function loadGraph(force) {
    if (M.loaded.graph && !force) { drawGraph(); return; }
    notice('正在读取关系图谱…');
    try {
      var q = ($('#relGraphQ') ? $('#relGraphQ').value.trim() : '');
      var path = '/v1/relations/graph?limit=600&edge_limit=1500' + (q ? '&q=' + encodeURIComponent(q) : '');
      M.graph = await apiGet(path);
      M.layout = computeLayout(M.graph.nodes, M.graph.edges);
      M.tf = { k: 1, x: 0, y: 0 };
      M.selNode = null;
      M.loaded.graph = true;
      notice('');
      paintRelKpis();
      drawGraph();
    } catch (e) {
      notice('图谱读取失败：' + e.message + '（确认工具栏 token 有 data:read 权限）', true);
    }
  }

  function bindGraphEvents() {
    var cv = document.getElementById('relGraphCanvas');
    if (!cv) return;
    var drag = null;
    cv.addEventListener('wheel', function (ev) {
      ev.preventDefault();
      var tf = M.tf;
      var rect = cv.getBoundingClientRect();
      var mx = ev.clientX - rect.left - rect.width / 2;
      var my = ev.clientY - rect.top - rect.height / 2;
      var wx = (mx - tf.x) / tf.k;
      var wy = (my - tf.y) / tf.k;
      var k2 = Math.max(0.25, Math.min(4, tf.k * Math.exp(-ev.deltaY * 0.0012)));
      tf.k = k2;
      tf.x = mx - wx * k2;
      tf.y = my - wy * k2;
      drawGraph();
    }, { passive: false });
    cv.addEventListener('pointerdown', function (ev) {
      drag = { x: ev.clientX, y: ev.clientY, tx: M.tf.x, ty: M.tf.y, moved: false };
      cv.classList.add('panning');
      cv.setPointerCapture(ev.pointerId);
    });
    cv.addEventListener('pointermove', function (ev) {
      if (!drag) return;
      var dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      M.tf.x = drag.tx + dx;
      M.tf.y = drag.ty + dy;
      drawGraph();
    });
    cv.addEventListener('pointerup', function (ev) {
      cv.classList.remove('panning');
      var wasDrag = drag && drag.moved;
      drag = null;
      if (wasDrag) return;
      var node = hitNode(ev.clientX, ev.clientY);
      M.selNode = node ? node.id : null;
      drawGraph();
      showNodeCard(node, ev.clientX, ev.clientY);
    });
    cv.addEventListener('pointerleave', function () { drag = null; cv.classList.remove('panning'); });
  }

  function buildGraphView() {
    var host = $('#relView-graph');
    host.innerHTML = '<div class="rel-card"><div class="rel-toolbar">'
      + '<input id="relGraphQ" placeholder="按名称/别名过滤节点（回车查询）" style="min-width:220px"/>'
      + '<button class="rel-btn primary" id="relGraphSearch">查询</button>'
      + '<button class="rel-btn" id="relGraphReload">重载全图</button>'
      + '<select id="relGraphStatus"><option value="">全部状态</option>'
      + '<option value="ACTIVE">ACTIVE</option><option value="INACTIVE">INACTIVE</option>'
      + '<option value="PENDING">PENDING</option><option value="DISPUTED">DISPUTED</option>'
      + '<option value="ENDED">ENDED</option></select>'
      + '<span class="rel-hint">可见性</span>'
      + '<button class="rel-chip active" data-vis="">全部</button>'
      + '<button class="rel-chip" data-vis="PRIVATE">私有</button>'
      + '<button class="rel-chip" data-vis="RELATIONSHIP">关系域</button>'
      + '<button class="rel-chip" data-vis="GROUP">群域</button>'
      + '<button class="rel-chip" data-vis="PUBLIC">公开</button>'
      + '</div></div>'
      + '<div class="rel-kpis" id="relKpis" hidden></div>'
      + '<div class="graph-frame" id="relGraphFrame">'
      + '<div class="graph-meta"><span class="pill" id="relGraphStats">—</span>'
      + '<span class="pill">滚轮缩放 · 拖拽平移 · 点节点看档案</span></div>'
      + '<canvas id="relGraphCanvas"></canvas>'
      + '<div class="graph-legend">'
      + '<span><i class="dotk" style="background:var(--t-accent)"></i>人物</span>'
      + '<span><i class="dotk" style="background:var(--t-info)"></i>地点</span>'
      + '<span><i class="dotk" style="background:var(--t-ok)"></i>组织/群</span>'
      + '<span><i class="dotk" style="background:var(--t-warn)"></i>机构/产品</span>'
      + '<span><i class="dotk" style="background:var(--t-text-faint)"></i>其他</span>'
      + '<span>边宽 = 权重</span>'
      + '</div>'
      + '<div class="graph-node-card" id="relNodeCard"></div>'
      + '</div>'
      + '<p class="rel-hint">布局：度数最高节点居中，按关系跳数分层（BFS 环状），孤立节点在外环；'
      + '静态 canvas 绘制，交互才重绘，600 节点无卡顿。权重来自互动累计（relation_interactions → relationships.weight）。</p>';
    $('#relGraphSearch').addEventListener('click', function () { loadGraph(true); });
    $('#relGraphQ').addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter') loadGraph(true);
    });
    $('#relGraphReload').addEventListener('click', function () {
      var qEl = $('#relGraphQ');
      if (qEl) qEl.value = '';
      loadGraph(true);
    });
    $('#relGraphStatus').addEventListener('change', function () {
      M.gFilter.status = this.value;
      drawGraph();
    });
    host.querySelectorAll('[data-vis]').forEach(function (chip) {
      chip.addEventListener('click', function () {
        host.querySelectorAll('[data-vis]').forEach(function (c) { c.classList.remove('active'); });
        chip.classList.add('active');
        M.gFilter.vis = chip.dataset.vis;
        drawGraph();
      });
    });
    bindGraphEvents();
    loadGraph(false);
  }

  function focusNode(id) {
    if (!M.layout || !M.layout.pos[id]) {
      toast('该节点不在当前图谱数据里（可能被上限/过滤截掉）', true);
      return;
    }
    var p = M.layout.pos[id];
    M.tf.x = -p.x * M.tf.k;
    M.tf.y = -p.y * M.tf.k;
    M.selNode = id;
    drawGraph();
  }

  /* ---------- 人物档案 ---------- */
  function renderPeopleList() {
    var box = $('#relPeopleList');
    if (!box) return;
    var items = M.people.items;
    if (!items.length) {
      box.innerHTML = '<div class="rel-empty">' + (M.people.loading ? '加载中…' : '没有匹配的实体') + '</div>';
      return;
    }
    box.innerHTML = items.map(function (it) {
      return '<button class="rel-item' + (M.people.sel === it.id ? ' active' : '') + '" data-id="' + esc(it.id) + '">'
        + '<span class="t1">' + esc(it.canonical_name) + '</span>'
        + '<span class="t2">' + typeBadge(it.entity_type) + visBadge(it.visibility)
        + '<span>关系 ' + (it.degree || 0) + '</span><span>记忆 ' + (it.memory_count || 0) + '</span></span>'
        + '</button>';
    }).join('');
    box.querySelectorAll('.rel-item').forEach(function (btn) {
      btn.addEventListener('click', function () {
        M.people.sel = btn.dataset.id;
        renderPeopleList();
        loadPerson(btn.dataset.id);
      });
    });
    var more = $('#relPeopleMore');
    if (more) {
      more.style.display = M.people.items.length < M.people.total ? '' : 'none';
      more.textContent = '加载更多（已 ' + M.people.items.length + ' / ' + M.people.total + '）';
    }
    var total = $('#relPeopleTotal');
    if (total) total.textContent = '共 ' + M.people.total + ' 个实体';
  }

  async function loadPeople(reset) {
    if (reset) { M.people.offset = 0; M.people.items = []; }
    M.people.q = ($('#relPeopleQ') ? $('#relPeopleQ').value.trim() : M.people.q);
    M.people.type = ($('#relPeopleType') ? $('#relPeopleType').value : M.people.type);
    M.people.loading = true;
    renderPeopleList();
    try {
      var params = '?limit=50&offset=' + M.people.offset;
      if (M.people.q) params += '&q=' + encodeURIComponent(M.people.q);
      if (M.people.type) params += '&entity_type=' + encodeURIComponent(M.people.type);
      var data = await apiGet('/v1/relations/entities' + params);
      M.people.items = M.people.offset === 0 ? data.items : M.people.items.concat(data.items);
      M.people.total = data.total;
      M.people.offset += data.items.length;
      M.loaded.people = true;
      renderPeopleList();
    } catch (e) {
      toast('目录读取失败：' + e.message, true);
    } finally {
      M.people.loading = false;
    }
  }

  function relKv(pairs) {
    return '<div class="rel-kv">' + pairs.map(function (p) {
      return '<div><span class="k">' + esc(p[0]) + '</span><br/>' + p[1] + '</div>';
    }).join('') + '</div>';
  }

  async function loadPerson(id) {
    var host = $('#relPersonDetail');
    if (!host) return;
    host.innerHTML = '<div class="rel-empty">档案加载中…</div>';
    try {
      var d = await apiGet('/v1/relations/people/' + encodeURIComponent(id));
      if (!d.entity) {
        host.innerHTML = '<div class="rel-empty">实体不存在或不可见（token 权限不足？）</div>';
        return;
      }
      var e = d.entity;
      var html = '<div class="sec"><h4>基本信息</h4>'
        + '<div class="rel-toolbar" style="margin-bottom:8px">'
        + '<button class="rel-btn small" id="relPersonLocate">在图谱中定位</button>'
        + '</div>'
        + relKv([
          ['名称', esc(e.canonical_name)],
          ['类型', typeBadge(e.entity_type)],
          ['可见性', visBadge(e.visibility)],
          ['确认状态', '<span class="rel-badge vis">' + esc(e.verification || '—') + '</span>'],
          ['别名', esc((e.aliases || []).join('、') || '—')],
          ['置信度', e.confidence == null ? '—' : esc(String(e.confidence))],
          ['收录时间', esc(fmtDay(e.recorded_at))],
          ['实体 ID', '<code>' + esc(e.id) + '</code>']
        ])
        + '</div>';
      html += '<div class="sec"><h4>关系边（' + d.relationships.length + '）</h4>'
        + (d.relationships.length ? d.relationships.map(function (r) {
            return '<div class="rel-rowline">'
              + '<span class="rel-badge vis">' + (r.direction === 'out' ? '出' : '入') + '</span>'
              + '<strong class="grow">' + esc(r.relation_type) + ' → ' + esc(r.other_name || shortId(r.to_entity_id)) + '</strong>'
              + stateBadge(r.status)
              + '<span>权重 ' + esc(String(r.weight == null ? '1' : r.weight)) + '</span>'
              + '<span>互动 ' + (r.interaction_count || 0) + '</span>'
              + '<button class="rel-btn small" data-person="' + esc(r.from_entity_id === e.id ? r.to_entity_id : r.from_entity_id) + '">查看</button>'
              + '</div>';
          }).join('') : '<div class="rel-empty">没有关系边</div>')
        + '</div>';
      html += '<div class="sec"><h4>关系理解记录（' + d.records.length + '）</h4>'
        + (d.records.length ? d.records.map(function (rec) {
            return '<div class="rel-rowline">'
              + stateBadge(rec.state)
              + '<span class="rel-badge vis">rev ' + esc(String(rec.revision)) + '</span>'
              + '<span class="rel-badge vis">' + (rec.direction === 'out' ? '对 ' + esc(rec.other_name || '') : '自 ' + esc(rec.other_name || '')) + '</span>'
              + '<span class="grow">' + esc(String(rec.interpretation || '').slice(0, 120)) + '</span>'
              + '<button class="rel-btn small" data-rec-cmd="review" data-rec="' + esc(rec.id) + '" data-rev="' + esc(String(rec.revision)) + '">审阅</button>'
              + '<button class="rel-btn small" data-rec-cmd="adopt" data-rec="' + esc(rec.id) + '" data-rev="' + esc(String(rec.revision)) + '">采用</button>'
              + '<button class="rel-btn small" data-rec-cmd="revise" data-rec="' + esc(rec.id) + '" data-rev="' + esc(String(rec.revision)) + '">更正</button>'
              + '<button class="rel-btn small danger" data-rec-cmd="retract" data-rec="' + esc(rec.id) + '" data-rev="' + esc(String(rec.revision)) + '">撤回</button>'
              + '</div>';
          }).join('') : '<div class="rel-empty">暂无记录（用「写入操作」页的「提出关系理解记录」新增）</div>')
        + '</div>';
      if (d.facts.length) {
        html += '<div class="sec"><h4>事实（' + d.facts.length + '）</h4>'
          + d.facts.slice(0, 20).map(function (f) {
              return '<div class="rel-rowline"><strong class="grow">' + esc(f.predicate) + ' = '
                + esc(String(f.object_value).slice(0, 80)) + '</strong>'
                + '<span class="rel-badge vis">' + esc(f.verification || '') + '</span>'
                + '<span>' + fmtDay(f.recorded_at) + '</span></div>';
            }).join('') + '</div>';
      }
      if (d.interactions.length) {
        html += '<div class="sec"><h4>近期互动（' + d.interactions.length + '）</h4>'
          + d.interactions.slice(0, 10).map(function (i) {
              return '<div class="rel-rowline"><span class="rel-badge vis">' + esc(i.channel) + '</span>'
                + '<span class="grow">' + esc(String(i.excerpt || '（互动入账）').slice(0, 80)) + '</span>'
                + '<span>Δ' + esc(String(i.weight_delta)) + '</span>'
                + '<span>' + fmtTime(i.recorded_at) + '</span></div>';
            }).join('') + '</div>';
      }
      if (d.memories.length) {
        html += '<div class="sec"><h4>相关记忆（' + d.memories.length + '）</h4>'
          + d.memories.slice(0, 10).map(function (m) {
              return '<div class="rel-rowline">' + stateBadge(m.state)
                + '<strong class="grow">' + esc(m.title || m.summary || '') + '</strong>'
                + '<span>' + fmtDay(m.recorded_at) + '</span></div>';
            }).join('') + '</div>';
      }
      if (d.groups.length) {
        html += '<div class="sec"><h4>所属分组</h4><div class="rel-toolbar">'
          + d.groups.map(function (g) {
              return '<button class="rel-chip" data-group="' + esc(g.id) + '">' + esc(g.canonical_name) + '</button>';
            }).join('')
          + '</div></div>';
      }
      if (d.grants.length) {
        html += '<div class="sec"><h4>关系权限</h4>'
          + d.grants.map(function (g) {
              return '<div class="rel-rowline"><span class="rel-badge vis">' + esc(g.grant_level) + '</span>'
                + '<span class="grow">' + esc((g.scopes || []).join('、') || '—') + '</span>'
                + (g.revoked_at ? '<span class="rel-badge st-retracted">已撤回</span>' : '<span class="rel-badge st-adopted">活跃</span>')
                + (g.is_default ? '<span class="rel-badge vis">默认</span>' : '')
                + '</div>';
            }).join('') + '</div>';
      }
      if (d.transitions.length) {
        html += '<div class="sec"><h4>关系变迁（' + d.transitions.length + '）</h4>'
          + d.transitions.slice(0, 12).map(function (t) {
              return '<div class="rel-rowline"><span class="rel-badge vis">' + esc(t.action) + '</span>'
                + '<span class="grow">' + esc(t.from_state || '—') + ' → ' + esc(t.to_state || '—') + '</span>'
                + '<span>' + esc(t.actor || '') + '</span>'
                + '<span>' + fmtTime(t.occurred_at) + '</span></div>';
            }).join('') + '</div>';
      }
      host.innerHTML = html;
      var locate = $('#relPersonLocate');
      if (locate) locate.addEventListener('click', function () {
        show('graph');
        loadGraph(true).then(function () { focusNode(e.id); });
      });
      host.querySelectorAll('[data-person]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          M.people.sel = btn.dataset.person;
          loadPerson(btn.dataset.person);
          renderPeopleList();
        });
      });
      host.querySelectorAll('[data-rec-cmd]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          recordCommand(btn.dataset.rec, btn.dataset.recCmd, Number(btn.dataset.rev));
        });
      });
      host.querySelectorAll('[data-group]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          show('perms');
          if (!M.loaded.perms) loadPerms();
        });
      });
    } catch (err) {
      host.innerHTML = '<div class="rel-empty">档案读取失败：' + esc(err.message) + '</div>';
    }
  }

  async function recordCommand(recordId, action, revision) {
    var body = { action: action, expected_revision: revision };
    if (action === 'revise') {
      var text = window.prompt('更正后的关系理解（回到待审阅，原文进对照组）：');
      if (!text || !text.trim()) return;
      body.interpretation = text.trim();
    }
    try {
      var res = await apiPost('/v1/relations/records/' + encodeURIComponent(recordId) + '/command', body);
      toast('已' + (STATE_LABELS[res.to_state] || res.to_state) + '（rev ' + res.revision + '）');
      if (M.people.sel) loadPerson(M.people.sel);
    } catch (e) {
      toast('命令失败：' + e.message, true);
    }
  }

  function buildPeopleView() {
    var host = $('#relView-people');
    host.innerHTML = '<div class="rel-card"><div class="rel-toolbar">'
      + '<input id="relPeopleQ" placeholder="搜索名称 / 别名" style="min-width:200px"/>'
      + '<select id="relPeopleType"><option value="">全部类型</option>'
      + '<option>PERSON</option><option>PLACE</option><option>ORGANIZATION</option>'
      + '<option>EDUCATIONAL_INSTITUTION</option><option>SOFTWARE_PRODUCT</option><option>GROUP</option></select>'
      + '<button class="rel-btn primary" id="relPeopleSearch">搜索</button>'
      + '<span class="rel-hint" id="relPeopleTotal"></span>'
      + '</div></div>'
      + '<div class="rel-grid">'
      + '<div class="rel-card"><h3>实体目录</h3><div class="rel-list" id="relPeopleList"></div>'
      + '<div class="rel-toolbar" style="margin-top:8px">'
      + '<button class="rel-btn" id="relPeopleMore" style="display:none">加载更多</button></div></div>'
      + '<div class="rel-card rel-detail" id="relPersonDetail"><div class="rel-empty">选择左侧实体查看档案</div></div>'
      + '</div>';
    $('#relPeopleSearch').addEventListener('click', function () { loadPeople(true); });
    $('#relPeopleQ').addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter') loadPeople(true);
    });
    $('#relPeopleMore').addEventListener('click', function () { loadPeople(false); });
    loadPeople(true);
  }

  /* ---------- 权限 · 分组 ---------- */
  async function loadPerms() {
    notice('正在读取权限与分组…');
    try {
      var grants = await apiGet('/v1/relations/grants?limit=100');
      var groups = await apiGet('/v1/relations/groups?limit=60');
      M.perms = { grants: grants.items || [], groups: groups.groups || [], matrix: groups.matrix || {} };
      M.loaded.perms = true;
      notice('');
      renderPerms();
    } catch (e) {
      notice('权限/分组读取失败：' + e.message, true);
    }
  }

  function renderPerms() {
    var host = $('#relView-perms');
    var p = M.perms || { grants: [], groups: [], matrix: {} };
    var active = p.grants.filter(function (g) { return !g.revoked_at; });
    var revoked = p.grants.filter(function (g) { return g.revoked_at; });
    var html = '<div class="rel-card"><h3>关系权限（grant：一人一条活跃授权 = 唯一事实源）</h3>'
      + '<form class="rel-form" id="relGrantForm"><div class="rel-toolbar">'
      + '<input id="relGrantGrantee" placeholder="被授权人实体 UUID" style="min-width:240px" required/>'
      + '<select id="relGrantLevel">' + GRANT_LEVELS.map(function (l) {
          return '<option value="' + l + '">' + l + '</option>';
        }).join('') + '</select>'
      + '<input id="relGrantScopes" placeholder="能力（逗号分隔）：memory:read,private:chat" style="min-width:230px"/>'
      + '<label class="inline"><input type="checkbox" id="relGrantDefault"/> 新用户默认</label>'
      + '<input id="relGrantReason" placeholder="理由（可选）"/>'
      + '<button class="rel-btn primary" type="submit">授权</button>'
      + '</div></form>'
      + '<table class="rel-table"><thead><tr><th>被授权人</th><th>级别</th><th>能力</th><th>状态</th><th>更新时间</th><th></th></tr></thead><tbody>'
      + (p.grants.length ? p.grants.map(function (g) {
          return '<tr><td>' + esc(g.grantee_name || shortId(g.grantee_entity_id))
            + '<br/><code>' + esc(shortId(g.grantee_entity_id)) + '…</code></td>'
            + '<td>' + esc(g.grant_level) + (g.is_default ? ' <span class="rel-badge vis">默认</span>' : '') + '</td>'
            + '<td>' + esc((g.scopes || []).join('、') || '—') + '</td>'
            + '<td>' + (g.revoked_at ? '<span class="rel-badge st-retracted">已撤回</span>' : '<span class="rel-badge st-adopted">活跃</span>') + '</td>'
            + '<td>' + fmtTime(g.revoked_at || g.updated_at || g.recorded_at) + '</td>'
            + '<td>' + (g.revoked_at ? '' : '<button class="rel-btn small danger" data-revoke="' + esc(g.id) + '">撤回</button>') + '</td></tr>';
        }).join('') : '<tr><td colspan="6" class="rel-empty">还没有授权记录</td></tr>')
      + '</tbody></table>'
      + '<p class="rel-hint">活跃 ' + active.length + ' 条 · 已撤回 ' + revoked.length + ' 条。'
      + '能力示例：memory:read（读记忆）、private:chat（私聊）、photo:selfie（自拍）、voice（语音）、group:speak（群发言）。'
      + '授权/撤回会写入关系变迁（relation_transitions）。</p></div>';

    html += '<div class="rel-card"><h3>分组（群 / 组织实体 + 成员，边上的 relation_type 当角色）</h3>'
      + (p.groups.length ? p.groups.map(function (g) {
          return '<div style="margin-bottom:10px"><div class="rel-toolbar" style="margin-bottom:4px">'
            + '<strong>' + esc(g.canonical_name) + '</strong>' + typeBadge(g.entity_type) + visBadge(g.visibility)
            + '<span class="rel-hint">成员 ' + g.members.length + '</span></div>'
            + '<div class="rel-toolbar">' + (g.members.length ? g.members.map(function (m) {
                return '<button class="rel-chip" data-member="' + esc(m.id) + '" title="' + esc(m.relation_type || '') + '">'
                  + esc(m.name) + ' · ' + esc(m.relation_type || '成员') + '</button>';
              }).join('') : '<span class="rel-hint">暂无成员（用关系边连接群实体与成员实体）</span>')
            + '</div></div>';
        }).join('') : '<div class="rel-empty">还没有群/组织实体（entity_type：GROUP / GROUP_CHAT / COMMUNITY / ORGANIZATION / TEAM）</div>')
      + '</div>';

    var matrix = p.matrix || {};
    var visCols = ['PRIVATE', 'RELATIONSHIP', 'GROUP', 'PUBLIC'];
    html += '<div class="rel-card"><h3>可见性矩阵（未删除记录数）</h3>'
      + '<table class="rel-table"><thead><tr><th>表</th>'
      + visCols.map(function (v) { return '<th>' + esc(VIS_LABELS[v]) + '</th>'; }).join('')
      + '</tr></thead><tbody>'
      + [['entities', '实体'], ['relationships', '关系边'], ['memory_items', '记忆']].map(function (row) {
          var counts = matrix[row[0]] || {};
          return '<tr><td>' + row[1] + '</td>' + visCols.map(function (v) {
            return '<td>' + (counts[v] || 0) + '</td>';
          }).join('') + '</tr>';
        }).join('')
      + '</tbody></table>'
      + '<p class="rel-hint">私有=仅自己 · 关系域=关系范围 · 群域=群内 · 公开=对外。读取按 token scope 过滤（resolve_read_visibility），group principal 永远读不到 private。</p></div>';

    host.innerHTML = html;
    var form = $('#relGrantForm');
    if (form) form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var scopes = ($('#relGrantScopes').value || '').split(/[,， ]+/).filter(Boolean);
      try {
        await apiPost('/v1/relations/grants', {
          grantee_entity_id: $('#relGrantGrantee').value.trim(),
          grant_level: $('#relGrantLevel').value,
          scopes: scopes,
          is_default: $('#relGrantDefault').checked,
          reason: $('#relGrantReason').value.trim() || null
        });
        toast('授权已保存（旧活跃授权自动撤回）');
        loadPerms();
      } catch (e) {
        toast('授权失败：' + e.message, true);
      }
    });
    host.querySelectorAll('[data-revoke]').forEach(function (btn) {
      btn.addEventListener('click', async function () {
        try {
          await apiPost('/v1/relations/grants/' + encodeURIComponent(btn.dataset.revoke) + '/revoke', {});
          toast('授权已撤回');
          loadPerms();
        } catch (e) {
          toast('撤回失败：' + e.message, true);
        }
      });
    });
    host.querySelectorAll('[data-member]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        M.people.sel = btn.dataset.member;
        show('people');
        if (!M.loaded.people) loadPeople(true); else loadPerson(btn.dataset.member);
      });
    });
  }

  function buildPermsView() {
    var host = $('#relView-perms');
    host.innerHTML = '<div class="rel-empty">加载中…</div>';
    loadPerms();
  }

  /* ---------- 群记忆 ---------- */
  var GMEM_STATES = [
    ['', '全部'], ['pending', '待审阅'], ['reviewed', '已审阅'],
    ['adopted', '已采用'], ['dismissed', '已忽略'], ['retracted', '已撤回'], ['disputed', '争议中']
  ];

  async function loadGmem() {
    notice('正在读取群记忆…');
    try {
      var params = '?limit=100';
      if (M.gmem.state) params += '&state=' + encodeURIComponent(M.gmem.state);
      if (M.gmem.groupKey) params += '&group_key=' + encodeURIComponent(M.gmem.groupKey);
      var data = await apiGet('/v1/relations/group-memory' + params);
      M.gmem.items = data.items || [];
      M.loaded.gmem = true;
      notice('');
      renderGmem();
    } catch (e) {
      notice('群记忆读取失败：' + e.message, true);
    }
  }

  function renderGmem() {
    var host = $('#relView-gmem');
    var items = M.gmem.items;
    var html = '<div class="rel-card"><div class="rel-toolbar">'
      + GMEM_STATES.map(function (s) {
          return '<button class="rel-chip' + (M.gmem.state === s[0] ? ' active' : '')
            + '" data-gmem-state="' + s[0] + '">' + s[1] + '</button>';
        }).join('')
      + '<input id="relGmemGroup" placeholder="群标识 group_key（可选）" value="' + esc(M.gmem.groupKey) + '"/>'
      + '<button class="rel-btn" id="relGmemGo">过滤</button>'
      + '<button class="rel-btn" id="relGmemRefresh">刷新</button>'
      + '<button class="rel-btn primary" id="relGmemAddToggle">＋ 添加陈述</button>'
      + '</div>'
      + '<form class="rel-form" id="relGmemAddForm" style="display:none;margin-top:8px">'
      + '<div class="rel-toolbar">'
      + '<input id="relGmemAddKey" placeholder="group_key，如 qq:1055679275" style="min-width:200px" required/>'
      + '<input id="relGmemAddAuthor" placeholder="陈述者实体 UUID（可空=机器人/群公共）" style="min-width:220px"/>'
      + '</div>'
      + '<textarea id="relGmemAddText" placeholder="群公共陈述…" required></textarea>'
      + '<div class="rel-toolbar">'
      + '<input id="relGmemAddImportance" type="number" value="50" min="0" max="100" style="min-width:90px"/>'
      + '<button class="rel-btn primary" type="submit">入账（待审阅）</button>'
      + '</div></form>'
      + '</div>';

    html += '<div class="rel-card"><h3>群公共记忆（' + items.length + '）</h3>'
      + (items.length ? '<div class="rel-list" style="max-height:640px">' + items.map(function (it) {
          var isStore = it.source === 'store';
          return '<div class="rel-item" style="cursor:default">'
            + '<span class="t2" style="gap:6px">'
            + '<span class="rel-badge ' + (isStore ? 'st-reviewed' : 'vis') + '">' + (isStore ? '群记忆库' : '记忆库') + '</span>'
            + stateBadge(it.state)
            + (isStore && it.safety_flag ? '<span class="rel-badge st-disputed">安全标记</span>' : '')
            + '</span>'
            + '<span class="t1" style="font-weight:500">' + esc(String(it.statement || it.summary || it.content || '').slice(0, 200)) + '</span>'
            + '<span class="t2">'
            + (isStore
                ? '<span>' + esc(it.group_key || '') + '</span>'
                  + (it.author_name ? '<span>陈述者 ' + esc(it.author_name) + '</span>' : '')
                  + (it.importance != null ? '<span>重要度 ' + esc(String(it.importance)) + '</span>' : '')
                : '<span>' + esc(it.owner_name || '') + '</span><span>' + esc(it.memory_type || '') + '</span>')
            + '<span>' + fmtTime(it.recorded_at) + '</span>'
            + '</span>'
            + (isStore ? '<span class="rel-toolbar" style="margin-top:4px">'
              + (it.state === 'PENDING'
                  ? '<button class="rel-btn small" data-gmem-cmd="review" data-gmem="' + esc(it.id) + '">审阅</button>'
                    + '<button class="rel-btn small" data-gmem-cmd="dismiss" data-gmem="' + esc(it.id) + '">忽略</button>'
                  : '')
              + (it.state !== 'RETRACTED'
                  ? '<button class="rel-btn small danger" data-gmem-cmd="retract" data-gmem="' + esc(it.id) + '">撤回</button>' : '')
              + (it.safety_flag
                  ? '<button class="rel-btn small" data-gmem-cmd="clear_safety" data-gmem="' + esc(it.id) + '">取消安全标记</button>'
                  : '<button class="rel-btn small" data-gmem-cmd="flag_safety" data-gmem="' + esc(it.id) + '">标记安全</button>')
              + '</span>' : '')
            + '</div>';
        }).join('') + '</div>' : '<div class="rel-empty">没有符合条件的群记忆</div>')
      + '<p class="rel-hint">群记忆 = 群公共陈述（PENDING→REVIEWED/DISMISSED，可 RETRACTED；安全标记进安全审阅）。'
      + '「记忆库」来源 = visibility GROUP 的记忆条目（只读展示，状态按 verification 映射）。'
      + '撤回是只追加语义：记录保留，后续引用不再使用。</p></div>';

    host.innerHTML = html;
    host.querySelectorAll('[data-gmem-state]').forEach(function (chip) {
      chip.addEventListener('click', function () {
        M.gmem.state = chip.dataset.gmemState;
        renderGmem();
        loadGmem();
      });
    });
    var go = $('#relGmemGo');
    if (go) go.addEventListener('click', function () {
      var el = $('#relGmemGroup');
      if (el) M.gmem.groupKey = el.value.trim();
      loadGmem();
    });
    var refresh = $('#relGmemRefresh');
    if (refresh) refresh.addEventListener('click', function () { loadGmem(); });
    var toggle = $('#relGmemAddToggle');
    var addForm = $('#relGmemAddForm');
    if (toggle && addForm) toggle.addEventListener('click', function () {
      addForm.style.display = addForm.style.display === 'none' ? '' : 'none';
    });
    if (addForm) addForm.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      try {
        await apiPost('/v1/relations/group-memory', {
          group_key: $('#relGmemAddKey').value.trim(),
          author_entity_id: $('#relGmemAddAuthor').value.trim() || null,
          statement: $('#relGmemAddText').value.trim(),
          importance: Number($('#relGmemAddImportance').value || 50)
        });
        toast('陈述已入账（待审阅）');
        addForm.style.display = 'none';
        loadGmem();
      } catch (e) {
        toast('入账失败：' + e.message, true);
      }
    });
    host.querySelectorAll('[data-gmem-cmd]').forEach(function (btn) {
      btn.addEventListener('click', async function () {
        try {
          await apiPost('/v1/relations/group-memory/' + encodeURIComponent(btn.dataset.gmem) + '/command',
            { action: btn.dataset.gmemCmd });
          toast('命令已执行');
          loadGmem();
        } catch (e) {
          toast('命令失败：' + e.message, true);
        }
      });
    });
  }

  function buildGmemView() {
    var host = $('#relView-gmem');
    host.innerHTML = '<div class="rel-empty">加载中…</div>';
    loadGmem();
  }

  /* ---------- 关系变迁 ---------- */
  async function loadTrans() {
    notice('正在读取关系变迁…');
    try {
      var type = $('#relTransType') ? $('#relTransType').value : '';
      var params = '?limit=100' + (type ? '&target_type=' + encodeURIComponent(type) : '');
      var data = await apiGet('/v1/relations/transitions' + params);
      M.trans = data.items || [];
      M.loaded.trans = true;
      notice('');
      renderTrans();
    } catch (e) {
      notice('变迁读取失败：' + e.message, true);
    }
  }

  function renderTrans() {
    var host = $('#relView-trans');
    var items = M.trans || [];
    var TYPE_LABELS = { RECORD: '理解记录', RELATIONSHIP: '关系边', GRANT: '授权', GROUP_MEMORY: '群记忆' };
    host.innerHTML = '<div class="rel-card"><div class="rel-toolbar">'
      + '<select id="relTransType"><option value="">全部对象</option>'
      + '<option value="RECORD">理解记录</option><option value="RELATIONSHIP">关系边</option>'
      + '<option value="GRANT">授权</option><option value="GROUP_MEMORY">群记忆</option></select>'
      + '<button class="rel-btn primary" id="relTransRefresh">刷新</button>'
      + '<span class="rel-hint">只追加：状态机变迁 + 审阅回执都落这张表（关系变迁视图）</span>'
      + '</div>'
      + '<table class="rel-table" style="margin-top:8px"><thead><tr><th>时间</th><th>对象</th><th>动作</th><th>变迁</th><th>操作者</th><th>理由</th></tr></thead><tbody>'
      + (items.length ? items.map(function (t) {
          return '<tr><td>' + fmtTime(t.occurred_at) + '</td>'
            + '<td>' + esc(TYPE_LABELS[t.target_type] || t.target_type) + '<br/><code>' + esc(shortId(t.target_id)) + '…</code></td>'
            + '<td>' + esc(t.action) + '</td>'
            + '<td>' + esc(t.from_state || '—') + ' → ' + esc(t.to_state || '—') + '</td>'
            + '<td>' + esc(t.actor || '—') + '</td>'
            + '<td>' + esc(t.reason || '—') + '</td></tr>';
        }).join('') : '<tr><td colspan="6" class="rel-empty">暂无变迁记录</td></tr>')
      + '</tbody></table></div>';
    var refresh = $('#relTransRefresh');
    if (refresh) refresh.addEventListener('click', function () { loadTrans(); });
    var sel = $('#relTransType');
    if (sel) sel.addEventListener('change', function () { loadTrans(); });
  }

  function buildTransView() {
    var host = $('#relView-trans');
    host.innerHTML = '<div class="rel-empty">加载中…</div>';
    loadTrans();
  }

  /* ---------- 子页切换 / 初始化 ---------- */
  function show(view) {
    M.view = view;
    document.querySelectorAll('.rel-view').forEach(function (el) {
      el.classList.toggle('show', el.id === 'relView-' + view);
    });
    document.querySelectorAll('#relTabs button').forEach(function (btn) {
      btn.classList.toggle('active', btn.dataset.view === view);
      btn.setAttribute('aria-selected', String(btn.dataset.view === view));
    });
    if (view === 'graph' && M.loaded.graph) drawGraph();
  }

  var BUILDERS = {
    graph: buildGraphView,
    people: buildPeopleView,
    perms: buildPermsView,
    gmem: buildGmemView,
    trans: buildTransView,
    ops: function () {}
  };

  function ensureBuilt(view) {
    if (view === 'ops') return;
    var host = $('#relView-' + view);
    if (!host || host.dataset.built === '1') return;
    host.dataset.built = '1';
    BUILDERS[view]();
  }

  window.RelationsModule = {
    open: function () {
      if (!M.inited) {
        M.inited = true;
        var tabs = $('#relTabs');
        if (tabs) {
          tabs.innerHTML = VIEWS.map(function (v) {
            return '<button type="button" role="tab" data-view="' + v[0] + '">' + esc(v[1]) + '</button>';
          }).join('');
          tabs.querySelectorAll('button').forEach(function (btn) {
            btn.addEventListener('click', function () {
              var view = btn.dataset.view;
              ensureBuilt(view);
              show(view);
            });
          });
        }
        ensureBuilt('graph');
        show('graph');
      } else {
        show(M.view);
      }
    },
    onToolbarSave: function () {
      if (!M.inited) return;
      M.loaded = {};
      M.graph = null;
      M.layout = null;
      M.perms = null;
      M.trans = null;
      M.gmem.items = [];
      var host = $('#relView-' + M.view);
      if (host) host.dataset.built = '0';
      ensureBuilt(M.view);
      if (M.view === 'ops') return;
      toast('已按新 token 重新加载');
    }
  };

  /* 主题切换 / 窗口变化 → 重绘图谱（canvas 颜色运行时读 CSS 变量） */
  var resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      if (M.inited && M.view === 'graph' && M.loaded.graph) drawGraph();
    }, 150);
  });
  try {
    new MutationObserver(function () {
      if (M.inited && M.view === 'graph' && M.loaded.graph) drawGraph();
    }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  } catch (e) {}
})();
