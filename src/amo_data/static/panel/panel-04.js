/* ===== 公司模块 · 页模块（懒加载） =====
 * 结构参考 astrbot_plugin_private_companion 的 pages/ 模块页（page-*.js + page-*.css）：
 * 模块自成一页，外壳只留占位容器。单文件约束下样式与逻辑合并为一个自包含块：
 * injectCss() 注入 cmy-* 前缀样式（相当于 page-*.css），其余即 page-*.js 逻辑。
 * 渲染策略：首次点「公司 · 市场」才初始化；打开只发一个 /v1/company/overview
 * 请求（档案/计数/财务/最近活动一次拉全）；其余数据（单元/成员/经营/记录）
 * 按子页懒加载并缓存；子页切换只切显隐；数据变化只重画当前视图容器，
 * 不整页重渲染、不触碰其他面板。
 */
window.CompanyModule = (function () {
  'use strict';
  var UNIT_TYPE_ZH = {DEPARTMENT:'部门',TEAM:'团队',PRODUCT:'产品',PROJECT:'项目',BRANCH:'分部',COMMITTEE:'委员会',OTHER:'其他'};
  var UNIT_STATUS_ZH = {ACTIVE:'在营',INACTIVE:'停用',DISSOLVED:'已解散'};
  var RECORD_TYPE_ZH = {MILESTONE:'里程碑',DECISION:'决策',FUNDRAISING:'融资',PARTNERSHIP:'合作',HIRING:'招聘',PRODUCT_RELEASE:'产品发布',FINANCE:'财务',LEGAL:'法务',OTHER:'其他'};
  var MEMBER_STATUS_ZH = {ACTIVE:'在职',INACTIVE:'停用',LEFT:'已离职'};
  var VISIBILITY_ZH = {PRIVATE:'私有',RELATIONSHIP:'关系可见',GROUP:'群组可见',PUBLIC:'公开'};
  var VERIFICATION_ZH = {CONFIRMED_BY_USER:'用户已确认',CONFIRMED_BY_ADMIN:'管理员已确认',OBSERVED:'观察所得',PROPOSED:'提议',UNCONFIRMED:'未确认',INFERRED:'推断',DISPUTED:'争议中',SUPERSEDED:'已被取代',REJECTED:'已驳回'};
  var UNIT_TYPES = ['DEPARTMENT','TEAM','PRODUCT','PROJECT','BRANCH','COMMITTEE','OTHER'];
  var UNIT_STATUSES = ['ACTIVE','INACTIVE','DISSOLVED'];
  var RECORD_TYPES = ['MILESTONE','DECISION','FUNDRAISING','PARTNERSHIP','HIRING','PRODUCT_RELEASE','FINANCE','LEGAL','OTHER'];
  var MEMBER_STATUSES = ['ACTIVE','INACTIVE','LEFT'];
  var VISIBILITIES = ['PRIVATE','RELATIONSHIP','GROUP','PUBLIC'];
  var VERIFICATIONS = ['CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED','UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'];
  var VIEWS = [['overview','总览'],['profile','公司详情'],['ops','业务经营'],['market','市场客户'],['cash','现金流'],['units','组织单元'],['members','公司成员'],['financials','经营数据'],['records','公司记录'],['api','高级 API']];

  var st = {
    inited: false, view: 'overview', legacy: false,
    overview: null, units: null, members: null, financials: null, records: null,
    deals: null, market: null, cash: null, culture: null, cultureTried: false,
    loading: {}, error: '', loadedAt: 0,
    kw: '', unitType: '', unitStatus: '', orgFilter: '', unitDetail: null,
    mStatus: '', mKw: '', memberDetail: null,
    recType: 'ALL', recFrom: '', recTo: '', recUnit: '', recDetail: null, recNewUnit: '',
    rendered: {}
  };

  /* ---- 基础工具 ---- */
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function zh(map, k) { return map[k] || k || '—'; }
  function shortId(id) { return id ? String(id).slice(0, 8) : '—'; }
  function fmtTs(s) { return s ? String(s).replace('T', ' ').slice(0, 16) : '—'; }
  function money(v) {
    if (v == null || v === '' || !isFinite(Number(v))) return '—';
    var n = Number(v);
    return n.toLocaleString('zh-CN', {maximumFractionDigits: 2});
  }
  function pct(v) { return v == null ? '—' : (Number(v) * 100).toFixed(1) + '%'; }
  function owner() { try { return ((window.ownerDefault ? ownerDefault() : '') || '').trim(); } catch (e) { return ''; } }
  function tk() { try { return ((window.token ? token() : '') || '').trim(); } catch (e) { return ''; } }
  function ownerQs() { var o = owner(); return o ? ('?owner_entity_id=' + encodeURIComponent(o)) : ''; }

  function api(method, path, body) {
    var headers = {'Content-Type': 'application/json'};
    var t = tk();
    if (t) headers['Authorization'] = 'Bearer ' + t;
    var init = {method: method, headers: headers};
    if (body !== undefined) init.body = JSON.stringify(body);
    return fetch(path, init).then(function (r) {
      return r.text().then(function (txt) {
        var d = null;
        try { d = JSON.parse(txt); } catch (e) { d = txt; }
        if (!r.ok) {
          var m = 'HTTP ' + r.status;
          if (d && typeof d === 'object' && d.detail != null) {
            m = (typeof d.detail === 'string') ? d.detail : JSON.stringify(d.detail);
          }
          var err = new Error(m);
          err.status = r.status;
          throw err;
        }
        return d;
      });
    });
  }

  function toast(msg, bad) {
    var t = document.createElement('div');
    t.className = 'cmy-toast ' + (bad ? 'bad' : 'ok');
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 2600);
  }

  /* ---- 数据懒加载（按子页，带缓存） ---- */
  function ensure(key, path) {
    if (st[key]) return Promise.resolve(st[key]);
    if (st.loading[key]) return st.loading[key];
    st.loading[key] = api('GET', path).then(function (d) {
      delete st.loading[key];
      st[key] = d;
      st.loadedAt = Date.now();
      return d;
    }).catch(function (e) {
      delete st.loading[key];
      /* 老后端（无 059 迁移）没有 /overview：集中降级为简易版模式，
         避免各视图各自重试造成请求循环。 */
      if (key === 'overview' && e && (e.status === 404 || e.status === 405)) {
        st.legacy = true;
        st.error = '';
        paintBar();
        return null;
      }
      st.error = String((e && e.message) || e);
      st.errorStatus = e && e.status;
      paintBar();
      throw e;
    });
    return st.loading[key];
  }

  function ensureData(need) {
    var needs = Array.isArray(need) ? need : [need];
    var jobs = [];
    if (!st.legacy && !st.overview && !st.loading.overview) jobs.push(ensure('overview', '/v1/company/overview' + ownerQs()));
    needs.forEach(function (n) {
      if (n === 'units' && !st.units && !st.loading.units) jobs.push(ensure('units', '/v1/company/units' + ownerQs()));
      if (n === 'members') {
        if (!st.units && !st.loading.units) jobs.push(ensure('units', '/v1/company/units' + ownerQs()));
        if (!st.members && !st.loading.members) jobs.push(ensure('members', '/v1/company/members' + ownerQs()));
      }
      if (n === 'financials' && !st.financials && !st.loading.financials) jobs.push(ensure('financials', '/v1/company/financials' + ownerQs()));
      if (n === 'records' && !st.records && !st.loading.records) jobs.push(ensure('records', '/v1/company/records' + ownerQs()));
      if (n === 'ops') {
        if (!st.deals && !st.loading.deals) jobs.push(ensure('deals', '/v1/company/deals' + ownerQs()));
        if (!st.market && !st.loading.market) jobs.push(ensure('market', '/v1/company/market' + ownerQs()));
      }
      if (n === 'market' && !st.market && !st.loading.market) jobs.push(ensure('market', '/v1/company/market' + ownerQs()));
      if (n === 'cash') {
        if (!st.cash && !st.loading.cash) jobs.push(ensure('cash', '/v1/company/cash' + ownerQs()));
        if (!st.deals && !st.loading.deals) jobs.push(ensure('deals', '/v1/company/deals' + ownerQs()));
      }
      if (n === 'culture' && !st.culture && !st.loading.culture) jobs.push(ensure('culture', '/v1/company/culture' + ownerQs()));
    });
    if (!jobs.length) return Promise.resolve();
    return Promise.all(jobs.map(function (p) { return p.catch(function () { return null; }); }));
  }

  function reloadAll() {
    var pendings = [];
    Object.keys(st.loading).forEach(function (k) {
      if (st.loading[k]) pendings.push(st.loading[k].catch(function () {}));
    });
    Promise.all(pendings).then(function () {
      st.overview = null; st.units = null; st.members = null;
      st.financials = null; st.records = null;
      st.deals = null; st.market = null; st.cash = null;
      st.culture = null; st.cultureTried = false; st.error = '';
      st.rendered = {};
      return ensure('overview', '/v1/company/overview' + ownerQs()).catch(function (e) {
        if (e && (e.status === 404 || e.status === 405)) { st.legacy = true; st.error = ''; }
      });
    }).then(function () {
      st.rendered = {};
      render();
    });
  }

  /* ---- 展示辅助 ---- */
  function statusBadge(s) {
    var cls = s === 'ACTIVE' ? 'ok' : (s === 'INACTIVE' ? 'warn' : 'bad');
    return '<span class="cmy-badge ' + cls + '">' + esc(zh(UNIT_STATUS_ZH, s)) + '</span>';
  }
  function memberBadge(s) {
    var cls = s === 'ACTIVE' ? 'ok' : (s === 'INACTIVE' ? 'warn' : 'bad');
    return '<span class="cmy-badge ' + cls + '">' + esc(zh(MEMBER_STATUS_ZH, s)) + '</span>';
  }
  function typeBadge(t) { return '<span class="cmy-badge info">' + esc(zh(UNIT_TYPE_ZH, t)) + '</span>'; }
  function recBadge(t) {
    var cls = 'cmy-badge';
    if (t === 'HIRING' || t === 'MILESTONE') cls += ' acc';
    else if (t === 'FINANCE' || t === 'FUNDRAISING') cls += ' info';
    else if (t === 'DECISION') cls += ' warn';
    return '<span class="' + cls + '">' + esc(zh(RECORD_TYPE_ZH, t)) + '</span>';
  }
  function unitsList() {
    if (!st.units) return [];
    return Array.isArray(st.units) ? st.units : (st.units.items || []);
  }
  function unitById(id) {
    var r = null;
    unitsList().forEach(function (u) { if (u.id === id) r = u; });
    return r;
  }
  function unitName(id) { var u = unitById(id); return u ? u.unit_name : (id ? shortId(id) : '—'); }
  function memberById(id) {
    var r = null;
    ((st.members && st.members.items) || []).forEach(function (x) { if (x.id === id) r = x; });
    return r;
  }
  function memberOpts(selected, excludeId) {
    var items = (st.members && st.members.items) || [];
    return '<option value="">无</option>' + items.filter(function (x) {
      return x.id !== excludeId && x.status !== 'LEFT';
    }).map(function (x) {
      return '<option value="' + esc(x.id) + '"' + (x.id === selected ? ' selected' : '') + '>'
        + esc(x.name) + (x.role ? '（' + esc(x.role) + '）' : '') + '</option>';
    }).join('');
  }
  function recById(id) {
    var r = null;
    ((st.records && st.records.items) || []).forEach(function (x) { if (x.id === id) r = x; });
    return r;
  }
  function cardHtml(inner) { return '<div class="cmy-card">' + inner + '</div>'; }
  function loadingCard() { return cardHtml('<div class="cmy-empty">正在加载公司数据…</div>'); }
  function errCard() {
    return cardHtml('<div class="cmy-empty">加载失败：' + esc(st.error)
      + ' —— 检查工具栏 Bearer token / owner_entity_id，或点右上「刷新数据」。</div>');
  }
  function legacyCard(what) {
    return cardHtml('<div class="cmy-empty">「' + esc(what) + '」需要后端公司模块完整版（迁移 059 + 重建镜像）。'
      + '当前后端还是简易版（仅组织单元 + 公司记录）。</div>');
  }
  function kpi(k, v, s) {
    return '<div class="cmy-kpi"><div class="k">' + esc(k) + '</div><div class="v">' + esc(v)
      + '</div><div class="s">' + esc(s || '') + '</div></div>';
  }
  function opts(list, map, selected, extra) {
    return list.map(function (v) {
      return '<option value="' + esc(v) + '"' + (v === selected ? ' selected' : '') + '>'
        + esc((map && map[v]) ? (map[v] + ' ' + v) : v) + '</option>';
    }).join('');
  }

  /* ---- 外壳 ---- */
  function injectCss() {
    if (document.getElementById('cmy-style')) return;
    var s = document.createElement('style');
    s.id = 'cmy-style';
    s.textContent = [
      '.cmy{display:flex;flex-direction:column;gap:12px;}',
      '.cmy-bar{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;box-shadow:var(--shadow-sm);}',
      '.cmy-nav{display:flex;gap:4px;flex-wrap:wrap;}',
      '.cmy-nav button{font-size:12.5px;font-weight:500;border:1px solid transparent;background:transparent;color:var(--text-2);padding:6px 12px;border-radius:8px;cursor:pointer;font-family:inherit;}',
      '.cmy-nav button:hover{background:var(--card-2);color:var(--text);}',
      '.cmy-nav button.on{background:var(--accent-soft);color:var(--accent);font-weight:600;}',
      '.cmy-meta{margin-left:auto;font-size:11.5px;color:var(--muted);display:flex;align-items:center;gap:8px;}',
      '.cmy-btn{font-size:12px;border:1px solid var(--line);background:var(--card);color:var(--text-2);padding:5px 11px;border-radius:8px;cursor:pointer;font-family:inherit;}',
      '.cmy-btn:hover{border-color:var(--line-strong);background:var(--card-2);color:var(--text);}',
      '.cmy-btn.pri{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600;}',
      '.cmy-btn.pri:hover{background:var(--accent-hi);border-color:var(--accent-hi);}',
      '.cmy-btn:disabled{opacity:.55;cursor:wait;}',
      '.cmy-err{background:var(--danger-soft);border:1px solid var(--danger);color:var(--danger);border-radius:10px;padding:9px 12px;font-size:12.5px;}',
      '.cmy-card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow-sm);}',
      '.cmy-card h3{margin:0 0 10px;font-size:13.5px;font-weight:650;}',
      '.cmy-card h3 .hint{font-weight:400;color:var(--muted);font-size:11.5px;margin-left:8px;}',
      '.cmy-kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;}',
      '.cmy-kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;box-shadow:var(--shadow-sm);min-width:0;}',
      '.cmy-kpi .k{font-size:11.5px;color:var(--muted);}',
      '.cmy-kpi .v{font-size:19px;font-weight:700;margin-top:3px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;}',
      '.cmy-kpi .s{font-size:11px;color:var(--muted);margin-top:2px;}',
      '.cmy-badge{display:inline-block;font-size:10.5px;padding:1px 7px;border-radius:99px;border:1px solid var(--line);color:var(--text-2);background:var(--card-2);white-space:nowrap;}',
      '.cmy-badge.acc{color:var(--accent);border-color:var(--accent-ring);background:var(--accent-soft);}',
      '.cmy-badge.ok{color:var(--ok);background:var(--ok-soft);border-color:transparent;}',
      '.cmy-badge.warn{color:var(--warn);background:var(--warn-soft);border-color:transparent;}',
      '.cmy-badge.bad{color:var(--danger);background:var(--danger-soft);border-color:transparent;}',
      '.cmy-badge.info{color:var(--info);background:var(--info-soft);border-color:transparent;}',
      '.cmy-rows{display:flex;flex-direction:column;}',
      '.cmy-row{display:flex;align-items:center;gap:8px;padding:9px 2px;border-bottom:1px solid var(--line);cursor:pointer;flex-wrap:wrap;}',
      '.cmy-row:last-child{border-bottom:0;}',
      '.cmy-row:hover{background:var(--card-2);}',
      '.cmy-row .nm{font-size:13px;font-weight:600;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:46%;}',
      '.cmy-row .sub{font-size:11.5px;color:var(--muted);}',
      '.cmy-row .right{margin-left:auto;display:flex;gap:6px;align-items:center;}',
      '.cmy-empty{color:var(--muted);font-size:12.5px;padding:14px 0;text-align:center;}',
      '.cmy-filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px;}',
      '.cmy-filters select,.cmy-filters input{font-size:12.5px;border:1px solid var(--line);border-radius:8px;padding:5px 9px;background:var(--card);color:var(--text);font-family:inherit;}',
      '.cmy-filters select:focus,.cmy-filters input:focus{outline:none;border-color:var(--accent);box-shadow:var(--ring);}',
      '.cmy-chips{display:flex;gap:6px;flex-wrap:wrap;}',
      '.cmy-chip{font-size:11.5px;border:1px solid var(--line);background:var(--card);color:var(--text-2);padding:3px 10px;border-radius:99px;cursor:pointer;font-family:inherit;}',
      '.cmy-chip.on{background:var(--accent-soft);color:var(--accent);border-color:var(--accent-ring);font-weight:600;}',
      '.cmy-form{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;}',
      '.cmy-form label{display:flex;flex-direction:column;gap:4px;font-size:11.5px;color:var(--muted);min-width:0;}',
      '.cmy-form input,.cmy-form select,.cmy-form textarea{font-size:12.5px;border:1px solid var(--line);border-radius:8px;padding:6px 9px;background:var(--card);color:var(--text);font-family:inherit;width:100%;}',
      '.cmy-form textarea{min-height:52px;resize:vertical;}',
      '.cmy-form input:focus,.cmy-form select:focus,.cmy-form textarea:focus{outline:none;border-color:var(--accent);box-shadow:var(--ring);}',
      '.cmy-form .full{grid-column:1/-1;}',
      '.cmy-actions{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap;}',
      '.cmy-kv{display:grid;grid-template-columns:110px minmax(0,1fr);gap:4px 10px;font-size:12.5px;}',
      '.cmy-kv .k{color:var(--muted);}',
      '.cmy-kv .v{overflow-wrap:anywhere;}',
      '.cmy-mono{font-family:var(--mono);font-size:11.5px;}',
      '.cmy-note{font-size:12px;color:var(--muted);line-height:1.6;}',
      '.cmy-cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px;align-items:start;}',
      '@media (max-width: 900px){.cmy-cols{grid-template-columns:minmax(0,1fr);}}',
      '.cmy-toast{position:fixed;right:22px;bottom:22px;z-index:60;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow-lg);padding:10px 14px;font-size:12.5px;max-width:320px;}',
      '.cmy-toast.ok{border-color:var(--ok);}',
      '.cmy-toast.bad{border-color:var(--danger);}',
      '.cmy-culture-hero{font-size:14.5px;font-weight:700;color:var(--accent);margin-top:6px;line-height:1.5;}'
    ].join('');
    document.head.appendChild(s);
  }

  function buildShell(host) {
    host.innerHTML = '';
    var wrap = document.createElement('div');
    wrap.className = 'cmy';
    var bar = document.createElement('div');
    bar.className = 'cmy-bar';
    bar.innerHTML = '<div class="cmy-nav" id="cmy-nav"></div>'
      + '<div class="cmy-meta"><span id="cmy-status"></span>'
      + '<button class="cmy-btn" id="cmy-refresh" type="button">刷新数据</button></div>';
    wrap.appendChild(bar);
    var err = document.createElement('div');
    err.className = 'cmy-err';
    err.id = 'cmy-err';
    err.hidden = true;
    wrap.appendChild(err);
    VIEWS.forEach(function (v) {
      var d = document.createElement('div');
      d.className = 'cmy-view';
      d.id = 'cmy-v-' + v[0];
      if (v[0] !== st.view) d.hidden = true;
      wrap.appendChild(d);
    });
    host.appendChild(wrap);
    document.getElementById('cmy-nav').addEventListener('click', function (e) {
      var b = e.target.closest('button[data-v]');
      if (b) showView(b.getAttribute('data-v'));
    });
    document.getElementById('cmy-refresh').addEventListener('click', function () { reloadAll(); });
  }

  function paintBar() {
    var nav = document.getElementById('cmy-nav');
    if (nav) {
      nav.innerHTML = VIEWS.map(function (v) {
        return '<button type="button" data-v="' + v[0] + '"' + (st.view === v[0] ? ' class="on"' : '') + '>' + v[1] + '</button>';
      }).join('');
    }
    var stEl = document.getElementById('cmy-status');
    if (stEl) {
      if (st.loading.overview || st.loading.units || st.loading.members || st.loading.financials || st.loading.records) stEl.textContent = '加载中…';
      else if (st.error) stEl.textContent = '加载失败';
      else stEl.textContent = (st.loadedAt ? ('已更新 ' + new Date(st.loadedAt).toTimeString().slice(0, 8)) : '未加载')
        + (st.legacy ? ' · 简易版后端' : '');
    }
    var btn = document.getElementById('cmy-refresh');
    if (btn) btn.disabled = !!st.loading.overview;
    var err = document.getElementById('cmy-err');
    if (err) {
      err.hidden = !st.error;
      err.textContent = st.error ? ('公司模块数据加载失败：' + st.error + '（确认工具栏 Bearer token / owner_entity_id，或点「刷新数据」重试）') : '';
    }
  }

  function showView(name) {
    st.view = name;
    VIEWS.forEach(function (v) {
      var d = document.getElementById('cmy-v-' + v[0]);
      if (d) d.hidden = v[0] !== name;
    });
    render();
  }

  function render() {
    var name = st.view;
    var box = document.getElementById('cmy-v-' + name);
    if (!box) return;
    if (st.rendered[name]) { paintBar(); return; }
    st.rendered[name] = true;
    var fn = {overview: vOverview, profile: vProfile, ops: vOps, market: vMarket,
              cash: vCash, units: vUnits, members: vMembers,
              financials: vFinancials, records: vRecords, api: vApi}[name] || vOverview;
    try { fn(box); } catch (e) {
      box.innerHTML = cardHtml('<div class="cmy-empty">渲染出错：' + esc(String((e && e.message) || e)) + '</div>');
    }
    paintBar();
  }

  function invalidate() {
    var keepApi = st.rendered.api;
    st.rendered = {api: keepApi};
    render();
  }

  /* ---- 视图：总览 ---- */
  function vOverview(box) {
    if (!st.legacy && !st.overview) {
      box.innerHTML = loadingCard();
      ensureData('overview').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.overview && !st.units) { box.innerHTML = errCard(); return; }
    if (st.legacy || !st.overview) {
      /* 简易版后端回退：只有单元 + 记录 */
      if (!st.units || !st.records) {
        box.innerHTML = loadingCard();
        ensureData(['units', 'records']).then(function () { invalidate(); }).catch(function () { invalidate(); });
        return;
      }
      var lu = unitsList().length, lr = (st.records.items || []).length;
      box.innerHTML = cardHtml('<div class="cmy-empty">后端还是简易版（仅组织单元 + 公司记录，共 ' + lu + ' 单元 / ' + lr
        + ' 条记录）。公司档案 / 公司成员 / 经营数据需要迁移 059 + 重建镜像。</div>')
        + '<div class="cmy-cols" style="margin-top:12px">' + recentUnitsCard() + recentRecordsCard(true) + '</div>';
      bindJumpClicks(box);
      return;
    }
    var ov = st.overview;
    var p = ov.profile;
    var html = '';
    if (!p) {
      html += cardHtml('<div class="cmy-empty">还没有公司档案 —— 到「公司详情」建一份（名称 / 行业 / 规模 / 状态），'
        + '总览与经营数据会围绕它展开。</div>');
    }
    var u = ov.units || {}, m = ov.members || {}, r = ov.records || {}, f = ov.financials || {};
    html += '<div class="cmy-kpis" style="margin-top:12px">'
      + kpi('公司', p ? p.company_name : '未建档案', p ? (zh(UNIT_STATUS_ZH, p.status) + (p.industry ? ' · ' + p.industry : '')) : '公司详情页创建')
      + kpi('规模', p && p.headcount != null ? (p.headcount + ' 人') : '—', p && p.scale ? p.scale : (p && p.hq ? p.hq : ''))
      + kpi('组织单元', u.total || 0, (u.active || 0) + ' 在营 · ' + Object.keys(u.by_type || {}).length + ' 种类型')
      + kpi('公司成员', m.active || 0, '在册 ' + (m.total || 0) + ' · 离职 ' + (m.left || 0))
      + kpi('营收合计', money(f.revenue_total), (f.periods || 0) + ' 个期间' + (f.last_period ? ' · 至 ' + f.last_period : ''))
      + kpi('利润合计', money(f.profit_total), '利润率 ' + pct(f.margin))
      + '</div>';
    var op = ov.ops;
    if (op) {
      html += '<div class="cmy-kpis" style="margin-top:10px">'
        + kpi('现金余额', money(op.cash_balance), '真实现金流总账')
        + kpi('应收账款', money(op.receivable_deals), '已交付未回款')
        + kpi('待批决策', op.pending_decisions || 0, '业务经营页拍板')
        + kpi('进行中交易', op.active_deals || 0, '已接单 / 开工中')
        + kpi('负债', money(op.debt), '融资未还')
        + '</div>';
    }
    html += '<div class="cmy-cols" style="margin-top:12px">' + recentRecordsCard() + recentUnitsCard() + '</div>';
    html += '<p class="cmy-note" style="margin-top:10px">公司记录 / 经营数据为只追加账本：更正以新记录追加（每期经营数据以最新一行为准）。'
      + '完整参数在「高级 API」。</p>';
    box.innerHTML = html;
    bindJumpClicks(box);
  }

  function recentRecordsCard(withLegacyFlag) {
    var recs = withLegacyFlag ? ((st.records && st.records.items) || []).slice(0, 5)
      : ((st.overview && st.overview.recent_records) || []);
    var html = '<div class="cmy-card"><h3>最近记录<span class="hint">点条目看详情</span></h3><div class="cmy-rows">';
    if (!recs.length) html += '<div class="cmy-empty">暂无记录</div>';
    recs.forEach(function (r) {
      html += '<div class="cmy-row" data-rec="' + esc(r.id) + '">' + recBadge(r.record_type)
        + '<span class="nm">' + esc(r.title) + '</span>'
        + '<span class="right sub">' + esc(r.recorded_on || fmtTs(r.created_at)) + '</span></div>';
    });
    return html + '</div></div>';
  }

  function recentUnitsCard() {
    var units = st.overview ? (st.overview.recent_units || []) : unitsList().slice(0, 5);
    var html = '<div class="cmy-card"><h3>最近单元<span class="hint">点条目看详情</span></h3><div class="cmy-rows">';
    if (!units.length) html += '<div class="cmy-empty">暂无单元</div>';
    units.forEach(function (u) {
      html += '<div class="cmy-row" data-unit="' + esc(u.id) + '">' + typeBadge(u.unit_type)
        + '<span class="nm">' + esc(u.unit_name) + '</span>' + statusBadge(u.status)
        + '<span class="right sub">' + esc(fmtTs(u.updated_at)) + '</span></div>';
    });
    return html + '</div></div>';
  }

  function bindJumpClicks(box) {
    box.addEventListener('click', function (e) {
      var r = e.target.closest('[data-rec]');
      if (r) {
        st.recDetail = r.getAttribute('data-rec');
        st.recType = 'ALL';
        st.recUnit = '';
        showView('records');
        return;
      }
      var u = e.target.closest('[data-unit]');
      if (u) {
        st.unitDetail = u.getAttribute('data-unit');
        st.orgFilter = '';
        showView('units');
      }
    });
  }

  /* ---- 视图：公司详情（档案） ---- */
  function profileFormHtml(p) {
    p = p || {};
    var statusOpts = UNIT_STATUSES.map(function (s) {
      return '<option value="' + s + '"' + (p.status === s ? ' selected' : '') + '>' + esc(zh(UNIT_STATUS_ZH, s) + ' ' + s) + '</option>';
    }).join('');
    return '<div class="cmy-form" style="margin-top:4px">'
      + '<label>公司名称 *<input id="cmy-p-name" value="' + esc(p.company_name || '') + '" placeholder="如：智慧幻方科技集团"/></label>'
      + '<label>行业<input id="cmy-p-industry" value="' + esc(p.industry || '') + '" placeholder="如：智能算力 / 大模型服务"/></label>'
      + '<label>规模<input id="cmy-p-scale" value="' + esc(p.scale || '') + '" placeholder="如：100-499 人"/></label>'
      + '<label>人数<input id="cmy-p-headcount" type="number" min="0" value="' + (p.headcount != null ? esc(p.headcount) : '') + '"/></label>'
      + '<label>状态<select id="cmy-p-status">' + statusOpts + '</select></label>'
      + '<label>成立<input id="cmy-p-founded" type="date" value="' + esc(p.founded_on || '') + '"/></label>'
      + '<label class="full">总部<input id="cmy-p-hq" value="' + esc(p.hq || '') + '" placeholder="如：贵阳·观山湖（总部）"/></label>'
      + '<label class="full">简介<textarea id="cmy-p-desc" placeholder="主营业务、里程碑概述…">' + esc(p.description || '') + '</textarea></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="save-profile">保存档案（upsert）</button>'
      + '<span class="cmy-note">owner 用工具栏全局值；一个 owner 一份档案，重复保存即更新。</span></div>';
  }

  function vProfile(box) {
    if (st.legacy) { box.innerHTML = legacyCard('公司详情'); return; }
    if (!st.overview) {
      box.innerHTML = loadingCard();
      ensureData('overview').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (!st.culture && !st.loading.culture && !st.cultureTried) {
      st.cultureTried = true;
      ensureData('culture').then(function () { invalidate(); }).catch(function () { invalidate(); });
    }
    if (st.error && !st.overview) { box.innerHTML = errCard(); return; }
    var p = st.overview.profile;
    var html = '';
    if (p) {
      var rows = [
        ['名称', p.company_name], ['行业', p.industry || '—'], ['规模', p.scale || '—'],
        ['人数', p.headcount != null ? p.headcount + ' 人' : '—'],
        ['状态', zh(UNIT_STATUS_ZH, p.status)], ['成立', p.founded_on || '—'],
        ['总部', p.hq || '—'], ['档案 ID', p.id], ['可见性', zh(VISIBILITY_ZH, p.visibility)],
        ['确认度', zh(VERIFICATION_ZH, p.verification)], ['更新', fmtTs(p.updated_at)],
      ];
      html += '<div class="cmy-card"><h3>公司档案<span class="hint">' + esc(p.company_name) + '</span></h3>';
      if (p.description) html += '<p style="font-size:12.5px;line-height:1.7;margin:0 0 10px;white-space:pre-wrap">' + esc(p.description) + '</p>';
      html += '<div class="cmy-kv">';
      rows.forEach(function (r) {
        html += '<div class="k">' + esc(r[0]) + '</div><div class="v' + (r[0] === '档案 ID' ? ' cmy-mono' : '') + '">' + esc(r[1]) + '</div>';
      });
      html += '</div></div>';
      html += '<div class="cmy-card" style="margin-top:12px"><h3>编辑档案</h3>' + profileFormHtml(p) + '</div>';
    } else {
      html += cardHtml('<h3>新建公司档案</h3><p class="cmy-note">档案是公司详情的主记录：名称 / 行业 / 规模 / 状态 / 成立 / 总部 / 简介。保存后可在「公司成员」「经营数据」里挂接单元与账目。</p>' + profileFormHtml(null));
    }
    html += cultureSectionHtml();
    box.innerHTML = html;
    box.addEventListener('click', function (e) {
      var act = e.target.closest('[data-act]');
      if (!act || act.getAttribute('data-act') !== 'save-profile') return;
      var g = function (id) { var el = box.querySelector('#' + id); return el ? el.value.trim() : ''; };
      var name = g('cmy-p-name');
      if (!name) { toast('公司名称不能为空', true); return; }
      if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
      var body = {owner_entity_id: owner(), company_name: name};
      var map = {industry: 'cmy-p-industry', scale: 'cmy-p-scale', hq: 'cmy-p-hq', founded_on: 'cmy-p-founded'};
      Object.keys(map).forEach(function (k) { var v = g(map[k]); if (v) body[k] = v; });
      var hc = g('cmy-p-headcount');
      if (hc !== '' && isFinite(Number(hc))) body.headcount = Number(hc);
      body.status = g('cmy-p-status') || 'ACTIVE';
      var desc = g('cmy-p-desc');
      if (desc) body.description = desc;
      api('POST', '/v1/company/profile', body).then(function () {
        toast('公司档案已保存');
        reloadAll();
      }).catch(function (e) { toast('保存失败：' + ((e && e.message) || e), true); });
    });
  }

  /* ---- 视图：业务经营（经营决策流：立项→接单→交付→回款→结案） ---- */
  var DEAL_STATUS_ZH = {DRAFT:'待批',APPROVED:'已接单',REJECTED:'已驳回',IN_PROGRESS:'进行中',DELIVERED:'已交付',COLLECTED:'已回款',CLOSED:'已结案',CANCELLED:'已取消'};
  var DEAL_ACTIONS = {
    DRAFT: [['decide-approve','批准接单'],['decide-reject','驳回'],['cancel','取消']],
    APPROVED: [['start','开工'],['cancel','取消']],
    IN_PROGRESS: [['deliver','交付']],
    DELIVERED: [['collect','回款']],
    COLLECTED: [['close','结案']],
    REJECTED: [['close','结案']],
    CANCELLED: [['close','结案']]
  };
  var DEAL_PATH = {start:'start',cancel:'cancel',deliver:'deliver',collect:'collect',close:'close'};
  var DEAL_MSG = {start:'已开工',cancel:'已取消',deliver:'已交付（应收产生）',collect:'已回款（现金流入）',close:'已结案'};

  function dealBadge(s) {
    var cls = 'cmy-badge';
    if (s === 'DRAFT') cls += ' warn';
    else if (s === 'APPROVED' || s === 'IN_PROGRESS') cls += ' info';
    else if (s === 'DELIVERED') cls += ' acc';
    else if (s === 'COLLECTED' || s === 'CLOSED') cls += ' ok';
    else if (s === 'REJECTED' || s === 'CANCELLED') cls += ' bad';
    return '<span class="' + cls + '">' + esc(zh(DEAL_STATUS_ZH, s)) + '</span>';
  }

  function vOps(box) {
    if (st.legacy) { box.innerHTML = legacyCard('业务经营'); return; }
    if (!st.deals) {
      box.innerHTML = loadingCard();
      ensureData('ops').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.deals) { box.innerHTML = errCard(); return; }
    var deals = st.deals.items || [];
    var customers = (st.market && st.market.customers) || [];
    var units = unitsList();
    var custName = function (id) {
      var c = null;
      customers.forEach(function (x) { if (x.id === id) c = x; });
      return c ? c.name : (id ? shortId(id) : '—');
    };
    var counts = {};
    deals.forEach(function (d) { counts[d.status] = (counts[d.status] || 0) + 1; });
    var html = '<div class="cmy-kpis">'
      + kpi('待批决策', counts.DRAFT || 0, '立项等总裁拍板')
      + kpi('进行中', (counts.APPROVED || 0) + (counts.IN_PROGRESS || 0), '已接单 / 开工')
      + kpi('已交付未回款', counts.DELIVERED || 0, '应收在此')
      + kpi('已回款', (counts.COLLECTED || 0) + (counts.CLOSED || 0), '真实现金流入')
      + '</div>';
    html += '<div class="cmy-card" style="margin-top:12px"><h3>经营决策流<span class="hint">立项 → 接单/批预算 → 开工 → 交付 → 回款 → 结案 · ' + deals.length + ' 笔</span></h3><div class="cmy-rows">';
    if (!deals.length) html += '<div class="cmy-empty">还没有交易 —— 下面立项第一笔。</div>';
    deals.forEach(function (d) {
      html += '<div class="cmy-row" style="cursor:default"><span class="nm">' + esc(d.title) + '</span>'
        + dealBadge(d.status)
        + '<span class="sub">' + esc(money(d.amount)) + '</span>'
        + (d.customer_id ? '<span class="sub">@ ' + esc(custName(d.customer_id)) + '</span>' : '')
        + '<span class="right">';
      (DEAL_ACTIONS[d.status] || []).forEach(function (a) {
        html += '<button class="cmy-btn" type="button" data-deal-act="' + a[0] + '" data-id="' + esc(d.id) + '">' + a[1] + '</button>';
      });
      html += '</span></div>';
    });
    html += '</div></div>';
    var custOpts = '<option value="">（不挂客户）</option>' + customers.map(function (c) {
      return '<option value="' + esc(c.id) + '">' + esc(c.name) + '</option>';
    }).join('');
    var unitOpts = '<option value="">（不挂单元）</option>' + units.map(function (u) {
      return '<option value="' + esc(u.id) + '">' + esc(u.unit_name) + '</option>';
    }).join('');
    html += '<details class="cmy-card" style="margin-top:12px"><summary>立项（新建经营决策）</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>标题 *<input id="cmy-d-title" placeholder="如：政企算力集群项目"/></label>'
      + '<label>金额<input id="cmy-d-amount" type="number" step="0.01" placeholder="0"/></label>'
      + '<label>客户<select id="cmy-d-customer">' + custOpts + '</select></label>'
      + '<label>负责单元<select id="cmy-d-unit">' + unitOpts + '</select></label>'
      + '<label class="full">备注<input id="cmy-d-note" placeholder="可选"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-deal">立项</button>'
      + '<span class="cmy-note">立项后进「待批」，总裁在上方批准接单（批预算）。</span></div>'
      + '</details>';
    box.innerHTML = html;
    box.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-deal-act]');
      if (btn) {
        var act = btn.getAttribute('data-deal-act');
        var id = btn.getAttribute('data-id');
        if (act === 'decide-approve' || act === 'decide-reject') {
          var note = prompt(act === 'decide-approve' ? '批预算备注（可留空）：' : '驳回理由（可留空）：', '');
          if (note == null) return;
          api('POST', '/v1/company/deals/' + encodeURIComponent(id) + '/decide',
               {decision: act === 'decide-approve' ? 'APPROVE' : 'REJECT', note: note || null})
            .then(function () {
              toast(act === 'decide-approve' ? '已接单（批了预算）' : '已驳回');
              reloadAll();
            })
            .catch(function (err) { toast('操作失败：' + ((err && err.message) || err), true); });
        } else {
          api('POST', '/v1/company/deals/' + encodeURIComponent(id) + '/' + DEAL_PATH[act], undefined)
            .then(function () { toast(DEAL_MSG[act] || '已操作'); reloadAll(); })
            .catch(function (err) { toast('操作失败：' + ((err && err.message) || err), true); });
        }
        return;
      }
      var act2 = e.target.closest('[data-act]');
      if (!act2 || act2.getAttribute('data-act') !== 'create-deal') return;
      var g = function (id2) { var el = box.querySelector('#' + id2); return el ? el.value.trim() : ''; };
      var title = g('cmy-d-title');
      if (!title) { toast('标题不能为空', true); return; }
      if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
      var body = {owner_entity_id: owner(), title: title};
      var amt = g('cmy-d-amount');
      if (amt !== '' && isFinite(Number(amt))) body.amount = Number(amt);
      var cust = g('cmy-d-customer');
      if (cust) body.customer_id = cust;
      var unit = g('cmy-d-unit');
      if (unit) body.unit_id = unit;
      var note2 = g('cmy-d-note');
      if (note2) body.note = note2;
      api('POST', '/v1/company/deals', body).then(function () {
        toast('已立项：' + title);
        reloadAll();
      }).catch(function (err) { toast('立项失败：' + ((err && err.message) || err), true); });
    });
  }

  /* ---- 视图：市场客户（customer → contract → invoice → payment 真流转） ---- */
  var CONTRACT_STATUS_ZH = {DRAFT:'草稿',SIGNED:'已签署',FULFILLED:'履行中',PAID:'已回款',CANCELLED:'已取消'};
  var INVOICE_STATUS_ZH = {ISSUED:'已开票',PAID:'已核销',VOID:'已作废'};

  function contractBadge(s) {
    var cls = 'cmy-badge';
    if (s === 'DRAFT') cls += ' warn';
    else if (s === 'SIGNED') cls += ' info';
    else if (s === 'FULFILLED') cls += ' acc';
    else if (s === 'PAID') cls += ' ok';
    else cls += ' bad';
    return '<span class="' + cls + '">' + esc(zh(CONTRACT_STATUS_ZH, s)) + '</span>';
  }
  function invoiceBadge(s) {
    var cls = 'cmy-badge';
    if (s === 'ISSUED') cls += ' warn';
    else if (s === 'PAID') cls += ' ok';
    else cls += ' bad';
    return '<span class="' + cls + '">' + esc(zh(INVOICE_STATUS_ZH, s)) + '</span>';
  }

  function vMarket(box) {
    if (st.legacy) { box.innerHTML = legacyCard('市场客户'); return; }
    if (!st.market) {
      box.innerHTML = loadingCard();
      ensureData('market').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.market) { box.innerHTML = errCard(); return; }
    var mkt = st.market;
    var customers = mkt.customers || [], contracts = mkt.contracts || [];
    var invoices = mkt.invoices || [], payments = mkt.payments || [];
    var custName = function (id) {
      var c = null;
      customers.forEach(function (x) { if (x.id === id) c = x; });
      return c ? c.name : (id ? shortId(id) : '—');
    };
    var html = '';
    html += '<div class="cmy-card"><h3>客户<span class="hint">' + customers.length + ' 家</span></h3><div class="cmy-rows">';
    if (!customers.length) html += '<div class="cmy-empty">还没有客户 —— 下面添加第一家政企客户。</div>';
    customers.forEach(function (c) {
      html += '<div class="cmy-row" style="cursor:default"><span class="nm">' + esc(c.name) + '</span>'
        + (c.sector ? '<span class="cmy-badge info">' + esc(c.sector) + '</span>' : '')
        + (c.status === 'INACTIVE' ? '<span class="cmy-badge bad">停用</span>' : '')
        + (c.contact ? '<span class="sub">' + esc(c.contact) + '</span>' : '')
        + '</div>';
    });
    html += '</div></div>';
    html += '<details class="cmy-card" style="margin-top:12px"><summary>添加客户</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>名称 *<input id="cmy-c-name" placeholder="如：云上省数据局"/></label>'
      + '<label>行业<input id="cmy-c-sector" placeholder="政企 / 金融 / 制造…"/></label>'
      + '<label>联系人<input id="cmy-c-contact" placeholder="可选"/></label>'
      + '<label class="full">备注<input id="cmy-c-note" placeholder="可选"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-customer">添加客户</button></div>'
      + '</details>';
    var custOpts = customers.map(function (c) {
      return '<option value="' + esc(c.id) + '">' + esc(c.name) + '</option>';
    }).join('');
    var dealOpts = '<option value="">（非源自交易）</option>' + ((st.deals && st.deals.items) || []).map(function (d) {
      return '<option value="' + esc(d.id) + '">' + esc(d.title) + '</option>';
    }).join('');
    html += '<div class="cmy-card" style="margin-top:12px"><h3>合同<span class="hint">' + contracts.length + ' 份 · 签署 → 履行 → 回款</span></h3><div class="cmy-rows">';
    if (!contracts.length) html += '<div class="cmy-empty">还没有合同。</div>';
    contracts.forEach(function (ct) {
      html += '<div class="cmy-row" style="cursor:default"><span class="nm">' + esc(ct.title) + '</span>'
        + contractBadge(ct.status)
        + '<span class="sub">@ ' + esc(custName(ct.customer_id)) + '</span>'
        + '<span class="sub">' + esc(money(ct.amount)) + ' · 已收 ' + esc(money(ct.received)) + '</span>'
        + '<span class="right">';
      if (ct.status === 'DRAFT') html += '<button class="cmy-btn" type="button" data-contract-act="SIGNED" data-id="' + esc(ct.id) + '">签署</button>'
        + '<button class="cmy-btn" type="button" data-contract-act="CANCELLED" data-id="' + esc(ct.id) + '">取消</button>';
      if (ct.status === 'SIGNED') html += '<button class="cmy-btn" type="button" data-contract-act="FULFILLED" data-id="' + esc(ct.id) + '">履行</button>'
        + '<button class="cmy-btn" type="button" data-contract-act="CANCELLED" data-id="' + esc(ct.id) + '">取消</button>';
      html += '</span></div>';
    });
    html += '</div></div>';
    html += '<details class="cmy-card" style="margin-top:12px"><summary>签合同</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>客户 *<select id="cmy-ct-customer"><option value="">选择客户…</option>' + custOpts + '</select></label>'
      + '<label>标题 *<input id="cmy-ct-title" placeholder="如：算力服务年框"/></label>'
      + '<label>金额<input id="cmy-ct-amount" type="number" step="0.01" placeholder="0"/></label>'
      + '<label>源自交易<select id="cmy-ct-deal">' + dealOpts + '</select></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-contract">签合同</button></div>'
      + '</details>';
    var ctOpts = contracts.map(function (ct) {
      return '<option value="' + esc(ct.id) + '">' + esc(ct.title) + '</option>';
    }).join('');
    html += '<div class="cmy-card" style="margin-top:12px"><h3>发票<span class="hint">' + invoices.length + ' 张 · 开票 → 回款核销</span></h3><div class="cmy-rows">';
    if (!invoices.length) html += '<div class="cmy-empty">还没有发票。</div>';
    invoices.forEach(function (iv) {
      html += '<div class="cmy-row" style="cursor:default">'
        + '<span class="nm">' + esc(money(iv.amount)) + '</span>'
        + invoiceBadge(iv.status)
        + (iv.contract_id ? '<span class="sub">合同 ' + esc(shortId(iv.contract_id)) + '</span>' : '')
        + '<span class="sub">' + esc(iv.issued_on || '') + '</span>'
        + '<span class="right">'
        + (iv.status === 'ISSUED' ? '<button class="cmy-btn" type="button" data-invoice-act="VOID" data-id="' + esc(iv.id) + '">作废</button>' : '')
        + '</span></div>';
    });
    html += '</div></div>';
    html += '<details class="cmy-card" style="margin-top:12px"><summary>开发票</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>合同<select id="cmy-iv-contract"><option value="">（不挂合同）</option>' + ctOpts + '</select></label>'
      + '<label>金额 *<input id="cmy-iv-amount" type="number" step="0.01" placeholder="0"/></label>'
      + '<label class="full">备注<input id="cmy-iv-note" placeholder="可选"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-invoice">开票</button></div>'
      + '</details>';
    var ivOpts2 = '<option value="">（不核销发票）</option>' + invoices.filter(function (iv) { return iv.status === 'ISSUED'; }).map(function (iv) {
      return '<option value="' + esc(iv.id) + '">' + esc(money(iv.amount)) + ' · ' + esc(iv.issued_on || '') + '</option>';
    }).join('');
    html += '<div class="cmy-card" style="margin-top:12px"><h3>回款<span class="hint">' + payments.length + ' 笔 · 真实现金流入</span></h3><div class="cmy-rows">';
    if (!payments.length) html += '<div class="cmy-empty">还没有回款。</div>';
    payments.slice(0, 20).forEach(function (pm) {
      html += '<div class="cmy-row" style="cursor:default">'
        + '<span class="nm">' + esc(money(pm.amount)) + '</span>'
        + '<span class="sub">' + esc(pm.received_on || '') + '</span>'
        + (pm.contract_id ? '<span class="sub">合同 ' + esc(shortId(pm.contract_id)) + '</span>' : '')
        + (pm.note ? '<span class="sub">' + esc(String(pm.note).slice(0, 24)) + '</span>' : '')
        + '</div>';
    });
    html += '</div></div>';
    html += '<details class="cmy-card" style="margin-top:12px"><summary>收回款（真实现金流入）</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>金额 *<input id="cmy-pm-amount" type="number" step="0.01" placeholder="0"/></label>'
      + '<label>合同<select id="cmy-pm-contract"><option value="">（不挂合同）</option>' + ctOpts + '</select></label>'
      + '<label>核销发票<select id="cmy-pm-invoice">' + ivOpts2 + '</select></label>'
      + '<label class="full">备注<input id="cmy-pm-note" placeholder="可选"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-payment">确认回款</button>'
      + '<span class="cmy-note">回款自动核销发票/合同并进现金流总账。</span></div>'
      + '</details>';
    box.innerHTML = html;
    box.addEventListener('click', function (e) {
      var cb = e.target.closest('[data-contract-act]');
      if (cb) {
        api('PATCH', '/v1/company/contracts/' + encodeURIComponent(cb.getAttribute('data-id')),
             {status: cb.getAttribute('data-contract-act')})
          .then(function () { toast('合同状态已更新'); reloadAll(); })
          .catch(function (err) { toast('操作失败：' + ((err && err.message) || err), true); });
        return;
      }
      var ib = e.target.closest('[data-invoice-act]');
      if (ib) {
        api('PATCH', '/v1/company/invoices/' + encodeURIComponent(ib.getAttribute('data-id')),
             {status: ib.getAttribute('data-invoice-act')})
          .then(function () { toast('发票已作废'); reloadAll(); })
          .catch(function (err) { toast('操作失败：' + ((err && err.message) || err), true); });
        return;
      }
      var act = e.target.closest('[data-act]');
      if (!act) return;
      var a = act.getAttribute('data-act');
      var g = function (id) { var el = box.querySelector('#' + id); return el ? el.value.trim() : ''; };
      if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
      if (a === 'create-customer') {
        var name = g('cmy-c-name');
        if (!name) { toast('客户名称不能为空', true); return; }
        var body = {owner_entity_id: owner(), name: name};
        var sector = g('cmy-c-sector'); if (sector) body.sector = sector;
        var contact = g('cmy-c-contact'); if (contact) body.contact = contact;
        var note = g('cmy-c-note'); if (note) body.note = note;
        api('POST', '/v1/company/customers', body)
          .then(function () { toast('客户已添加：' + name); reloadAll(); })
          .catch(function (err) { toast('添加失败：' + ((err && err.message) || err), true); });
      } else if (a === 'create-contract') {
        var customerId = g('cmy-ct-customer'), title = g('cmy-ct-title');
        if (!customerId) { toast('请选择客户', true); return; }
        if (!title) { toast('合同标题不能为空', true); return; }
        var body2 = {owner_entity_id: owner(), customer_id: customerId, title: title};
        var amt = g('cmy-ct-amount');
        if (amt !== '' && isFinite(Number(amt))) body2.amount = Number(amt);
        var deal = g('cmy-ct-deal');
        if (deal) body2.deal_id = deal;
        api('POST', '/v1/company/contracts', body2)
          .then(function () { toast('合同已建（草稿），可签署'); reloadAll(); })
          .catch(function (err) { toast('签约失败：' + ((err && err.message) || err), true); });
      } else if (a === 'create-invoice') {
        var amtIv = g('cmy-iv-amount');
        if (amtIv === '' || !isFinite(Number(amtIv)) || Number(amtIv) <= 0) { toast('开票金额需大于 0', true); return; }
        var body3 = {owner_entity_id: owner(), amount: Number(amtIv)};
        var ct = g('cmy-iv-contract');
        if (ct) body3.contract_id = ct;
        var noteIv = g('cmy-iv-note');
        if (noteIv) body3.note = noteIv;
        api('POST', '/v1/company/invoices', body3)
          .then(function () { toast('发票已开'); reloadAll(); })
          .catch(function (err) { toast('开票失败：' + ((err && err.message) || err), true); });
      } else if (a === 'create-payment') {
        var amtPm = g('cmy-pm-amount');
        if (amtPm === '' || !isFinite(Number(amtPm)) || Number(amtPm) <= 0) { toast('回款金额需大于 0', true); return; }
        var body4 = {owner_entity_id: owner(), amount: Number(amtPm)};
        var ctPm = g('cmy-pm-contract');
        if (ctPm) body4.contract_id = ctPm;
        var ivPm = g('cmy-pm-invoice');
        if (ivPm) body4.invoice_id = ivPm;
        var notePm = g('cmy-pm-note');
        if (notePm) body4.note = notePm;
        api('POST', '/v1/company/payments', body4)
          .then(function () { toast('回款已入账（现金流入）'); reloadAll(); })
          .catch(function (err) { toast('回款失败：' + ((err && err.message) || err), true); });
      }
    });
  }

  /* ---- 视图：现金流（真扣真记 + 应付 + 应收质押融资） ---- */
  var CASH_KIND_ZH = {COLLECTION:'回款',EXPENSE:'支出',PAYROLL:'发薪',LOAN_IN:'放款',LOAN_REPAY:'还款',PAYABLE_PAY:'付应付',OTHER:'其他'};
  var PAYABLE_STATUS_ZH = {PENDING:'待付',PAID:'已付',CANCELLED:'已取消'};

  function cashBadge(kind) {
    var negative = ['EXPENSE', 'PAYROLL', 'LOAN_REPAY', 'PAYABLE_PAY'];
    var cls = negative.indexOf(kind) >= 0 ? 'cmy-badge bad' : 'cmy-badge ok';
    return '<span class="' + cls + '">' + esc(zh(CASH_KIND_ZH, kind)) + '</span>';
  }

  function vCash(box) {
    if (st.legacy) { box.innerHTML = legacyCard('现金流'); return; }
    if (!st.cash) {
      box.innerHTML = loadingCard();
      ensureData('cash').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.cash) { box.innerHTML = errCard(); return; }
    var c = st.cash;
    var deals = (st.deals && st.deals.items) || [];
    var pledgedDeals = deals.filter(function (d) { return d.status === 'DELIVERED'; });
    var html = '<div class="cmy-kpis">'
      + kpi('现金余额', money(c.balance), '现金流总账 SUM')
      + kpi('应收账款', money(c.receivable && c.receivable.total), '交易 ' + money(c.receivable && c.receivable.deals) + ' + 发票 ' + money(c.receivable && c.receivable.invoices))
      + kpi('负债', money(c.debt), '融资未还')
      + kpi('待付应付', money(c.pending_payables && c.pending_payables.total), (c.pending_payables && c.pending_payables.count || 0) + ' 笔')
      + '</div>';
    html += '<div class="cmy-card" style="margin-top:12px"><h3>总裁动作<span class="hint">真扣真记，全部进现金流总账</span></h3>'
      + '<div class="cmy-actions" style="margin-top:0">'
      + '<button class="cmy-btn" type="button" data-act="expense">记支出</button>'
      + '<button class="cmy-btn" type="button" data-act="payroll">发薪</button>'
      + '<button class="cmy-btn" type="button" data-act="close-day">日结</button>'
      + '</div>'
      + '<p class="cmy-note">记支出/发薪直接扣现金；发薪缺省金额 = 在职成员薪资合计；日结汇总当日进出/流转/应收/负债并落审计。</p></div>';
    var events = c.recent_events || [];
    html += '<div class="cmy-card" style="margin-top:12px"><h3>现金流<span class="hint">最近 ' + events.length + ' 条 · 只追加</span></h3><div class="cmy-rows">';
    if (!events.length) html += '<div class="cmy-empty">还没有现金流水。</div>';
    events.forEach(function (ev) {
      html += '<div class="cmy-row" style="cursor:default">' + cashBadge(ev.kind)
        + '<span class="nm">' + esc((Number(ev.amount) >= 0 ? '+' : '') + money(ev.amount)) + '</span>'
        + (ev.note ? '<span class="sub">' + esc(String(ev.note).slice(0, 30)) + '</span>' : '')
        + '<span class="right sub">' + esc(fmtTs(ev.created_at)) + '</span></div>';
    });
    html += '</div></div>';
    var payables = (st.payables && st.payables.items) || [];
    html += '<div class="cmy-card" style="margin-top:12px"><h3>应付<span class="hint">PENDING 可付款（真扣现金）</span></h3><div class="cmy-rows">';
    if (!payables.length) html += '<div class="cmy-empty">还没有应付。</div>';
    payables.forEach(function (pb) {
      html += '<div class="cmy-row" style="cursor:default"><span class="nm">' + esc(pb.vendor) + '</span>'
        + '<span class="cmy-badge ' + (pb.status === 'PENDING' ? 'warn' : (pb.status === 'PAID' ? 'ok' : 'bad')) + '">' + esc(zh(PAYABLE_STATUS_ZH, pb.status)) + '</span>'
        + '<span class="sub">' + esc(money(pb.amount)) + '</span>'
        + (pb.due_on ? '<span class="sub">到期 ' + esc(pb.due_on) + '</span>' : '')
        + '<span class="right">'
        + (pb.status === 'PENDING' ? '<button class="cmy-btn" type="button" data-payable-pay="' + esc(pb.id) + '">付款</button>' : '')
        + '</span></div>';
    });
    html += '</div></div>';
    html += '<details class="cmy-card" style="margin-top:12px"><summary>挂应付</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>供应商 *<input id="cmy-pb-vendor" placeholder="如：机房电力"/></label>'
      + '<label>金额 *<input id="cmy-pb-amount" type="number" step="0.01" placeholder="0"/></label>'
      + '<label>到期<input id="cmy-pb-due" type="date"/></label>'
      + '<label class="full">备注<input id="cmy-pb-note" placeholder="可选"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-payable">挂应付</button></div>'
      + '</details>';
    var financings = c.active_financings || [];
    html += '<div class="cmy-card" style="margin-top:12px"><h3>融资 / 应收质押<span class="hint">' + financings.length + ' 笔在还 · 放款进现金，还款扣现金</span></h3><div class="cmy-rows">';
    if (!financings.length) html += '<div class="cmy-empty">没有在还融资。</div>';
    financings.forEach(function (fn) {
      var outstanding = Number(fn.principal) - Number(fn.repaid);
      html += '<div class="cmy-row" style="cursor:default"><span class="nm">' + esc(fn.lender || '银行') + '</span>'
        + '<span class="cmy-badge info">' + esc(fn.kind === 'PLEDGE_LOAN' ? '应收质押' : fn.kind) + '</span>'
        + '<span class="sub">本金 ' + esc(money(fn.principal)) + ' · 已还 ' + esc(money(fn.repaid)) + ' · 余 ' + esc(money(outstanding)) + '</span>'
        + (fn.deal_id ? '<span class="sub">质押交易 ' + esc(shortId(fn.deal_id)) + '</span>' : '')
        + '<span class="right"><button class="cmy-btn" type="button" data-fin-repay="' + esc(fn.id) + '">还款</button></span></div>';
    });
    html += '</div></div>';
    var dealOpts3 = '<option value="">（信用贷，不质押）</option>' + pledgedDeals.map(function (d) {
      return '<option value="' + esc(d.id) + '">' + esc(d.title) + ' · ' + esc(money(d.amount)) + '</option>';
    }).join('');
    html += '<details class="cmy-card" style="margin-top:12px"><summary>新增融资（应收质押 / 信用贷）</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>类型<select id="cmy-fn-kind"><option value="PLEDGE_LOAN">应收质押</option><option value="CREDIT_LOAN">信用贷</option><option value="OTHER">其他</option></select></label>'
      + '<label>出借方<input id="cmy-fn-lender" value="银行"/></label>'
      + '<label>本金 *<input id="cmy-fn-principal" type="number" step="0.01" placeholder="0"/></label>'
      + '<label>质押交易<select id="cmy-fn-deal">' + dealOpts3 + '</select></label>'
      + '<label class="full">备注<input id="cmy-fn-note" placeholder="可选：利率 / 期限"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-financing">放款入账</button>'
      + '<span class="cmy-note">质押需选「已交付未回款」的交易；放款即 LOAN_IN 真实现金流入。</span></div>'
      + '</details>';
    box.innerHTML = html;
    box.addEventListener('click', function (e) {
      var pp = e.target.closest('[data-payable-pay]');
      if (pp) {
        if (!confirm('确认付款？现金将真实扣减。')) return;
        api('POST', '/v1/company/payables/' + encodeURIComponent(pp.getAttribute('data-payable-pay')) + '/pay', undefined)
          .then(function (r) { toast('已付款，余额 ' + money(r && r.balance)); reloadAll(); })
          .catch(function (err) { toast('付款失败：' + ((err && err.message) || err), true); });
        return;
      }
      var fr = e.target.closest('[data-fin-repay]');
      if (fr) {
        var amt = prompt('还款金额：', '');
        if (amt == null || amt === '' || !isFinite(Number(amt)) || Number(amt) <= 0) return;
        api('POST', '/v1/company/financings/' + encodeURIComponent(fr.getAttribute('data-fin-repay')) + '/repay',
             {amount: Number(amt)})
          .then(function () { toast('已还款（现金扣减）'); reloadAll(); })
          .catch(function (err) { toast('还款失败：' + ((err && err.message) || err), true); });
        return;
      }
      var act = e.target.closest('[data-act]');
      if (!act) return;
      var a = act.getAttribute('data-act');
      var g = function (id) { var el = box.querySelector('#' + id); return el ? el.value.trim() : ''; };
      if (a === 'expense') {
        var amtE = prompt('支出金额：', '');
        if (amtE == null || amtE === '' || !isFinite(Number(amtE)) || Number(amtE) <= 0) return;
        var why = prompt('支出事由：', '经营支出') || '经营支出';
        if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
        api('POST', '/v1/company/ops/expense', {owner_entity_id: owner(), amount: Number(amtE), note: why})
          .then(function (r) { toast('已记支出，余额 ' + money(r && r.balance)); reloadAll(); })
          .catch(function (err) { toast('支出失败：' + ((err && err.message) || err), true); });
      } else if (a === 'payroll') {
        var amtP = prompt('发薪金额（留空 = 在职成员薪资合计）：', '');
        if (amtP == null) return;
        if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
        var bodyP = {owner_entity_id: owner()};
        if (amtP !== '' && isFinite(Number(amtP)) && Number(amtP) > 0) bodyP.amount = Number(amtP);
        api('POST', '/v1/company/ops/payroll', bodyP)
          .then(function (r) { toast('已发薪 ' + money(r && r.amount) + (r && r.employees != null ? '（' + r.employees + ' 人）' : '') + '，余额 ' + money(r && r.balance)); reloadAll(); })
          .catch(function (err) { toast('发薪失败：' + ((err && err.message) || err), true); });
      } else if (a === 'close-day') {
        api('POST', '/v1/company/ops/close-day' + ownerQs(), undefined)
          .then(function (r) {
            var s = (r && r.summary) || {};
            toast('日结：流入 ' + money(s.cash_in) + ' / 流出 ' + money(s.cash_out)
              + ' · 余额 ' + money(s.balance) + ' · 待批 ' + (s.pending_decisions || 0));
          })
          .catch(function (err) { toast('日结失败：' + ((err && err.message) || err), true); });
      } else if (a === 'create-payable') {
        var vendor = g('cmy-pb-vendor'), amtB = g('cmy-pb-amount');
        if (!vendor) { toast('供应商不能为空', true); return; }
        if (amtB === '' || !isFinite(Number(amtB))) { toast('金额需为数字', true); return; }
        if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
        var bodyB = {owner_entity_id: owner(), vendor: vendor, amount: Number(amtB)};
        var due = g('cmy-pb-due');
        if (due) bodyB.due_on = due;
        var noteB = g('cmy-pb-note');
        if (noteB) bodyB.note = noteB;
        api('POST', '/v1/company/payables', bodyB)
          .then(function () { toast('应付已挂'); reloadAll(); })
          .catch(function (err) { toast('挂应付失败：' + ((err && err.message) || err), true); });
      } else if (a === 'create-financing') {
        var amtF = g('cmy-fn-principal');
        if (amtF === '' || !isFinite(Number(amtF)) || Number(amtF) <= 0) { toast('融资本金需大于 0', true); return; }
        if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
        var bodyF = {owner_entity_id: owner(), kind: g('cmy-fn-kind') || 'PLEDGE_LOAN', principal: Number(amtF)};
        var lender = g('cmy-fn-lender');
        if (lender) bodyF.lender = lender;
        var dealF = g('cmy-fn-deal');
        if (dealF) { bodyF.deal_id = dealF; bodyF.kind = 'PLEDGE_LOAN'; }
        var noteF = g('cmy-fn-note');
        if (noteF) bodyF.note = noteF;
        api('POST', '/v1/company/financings', bodyF)
          .then(function () { toast('放款已入账（LOAN_IN）'); reloadAll(); })
          .catch(function (err) { toast('融资失败：' + ((err && err.message) || err), true); });
      }
    });
  }

  /* ---- 企业文化展示（公司详情页） ---- */
  function cultureSectionHtml() {
    if (st.culture) return cultureCard(st.culture);
    if (st.loading.culture) return cardHtml('<div class="cmy-empty">企业文化加载中…</div>');
    return cardHtml('<div class="cmy-empty">企业文化暂不可用（需迁移 062 + 重建镜像）。</div>');
  }

  function cultureCard(cult) {
    var items = (cult && cult.items) || [];
    if (!items.length) return cardHtml('<div class="cmy-empty">企业文化 canon 为空。</div>');
    var by = {};
    items.forEach(function (c) { by[c.section] = c.content || {}; });
    var html = '<div class="cmy-card" style="margin-top:12px"><h3>企业文化<span class="hint">智慧幻方科技集团 canon · 可检索 / 可修订</span></h3>';
    var brand = by.brand || {}, manifesto = by.manifesto || {};
    if (brand.brand) html += '<div class="cmy-culture-hero">' + esc(brand.brand)
      + (brand.brand_en ? ' <span class="cmy-note">' + esc(brand.brand_en) + '</span>' : '') + '</div>';
    if (manifesto.manifesto) html += '<div class="cmy-culture-hero">' + esc(manifesto.manifesto)
      + (manifesto.manifesto_en ? ' <span class="cmy-note">' + esc(manifesto.manifesto_en) + '</span>' : '') + '</div>';
    var spirit = by.spirit || {};
    if (spirit.spirit) html += '<div class="cmy-note" style="margin-top:6px">集团精神：' + esc(spirit.spirit) + '</div>';
    var pillars = (by.pillars || {}).pillars || [];
    if (pillars.length) {
      html += '<div class="cmy-chips" style="margin-top:8px">' + pillars.map(function (p) {
        return '<span class="cmy-chip">' + esc(p.name) + (p.note ? ' · ' + esc(p.note) : '') + '</span>';
      }).join('') + '</div>';
    }
    var mission = by.mission || {}, vision = by.vision || {}, values = (by.values || {}).values || [];
    if (mission.mission) html += '<div class="cmy-kv" style="margin-top:8px"><div class="k">使命</div><div class="v">' + esc(mission.mission) + '</div></div>';
    if (vision.vision) html += '<div class="cmy-kv"><div class="k">愿景</div><div class="v">' + esc(vision.vision) + '</div></div>';
    if (values.length) html += '<div class="cmy-kv"><div class="k">价值观</div><div class="v">' + esc(values.join(' / ')) + '</div></div>';
    var internal = by.internal_spirit || {};
    if (internal.internal_spirit) html += '<div class="cmy-kv"><div class="k">内部精神</div><div class="v">' + esc(internal.internal_spirit) + '</div></div>';
    var aiOrg = (by.ai_org || {}).ai_org || [];
    if (aiOrg.length) html += '<div class="cmy-kv"><div class="k">AI 融入组织</div><div class="v">' + esc(aiOrg.join('；')) + '</div></div>';
    var visual = (by.visual || {}).visual || [];
    if (visual.length) html += '<div class="cmy-kv"><div class="k">视觉方向</div><div class="v">' + esc(visual.join('；')) + '</div></div>';
    html += '</div>';
    return html;
  }

  /* ---- 视图：组织单元 ---- */
  function unitDetailHtml(u) {
    if (!u) return '';
    var rows = [
      ['ID', u.id], ['类型', zh(UNIT_TYPE_ZH, u.unit_type)], ['状态', zh(UNIT_STATUS_ZH, u.status)],
      ['负责人', u.lead_person || '—'],
      ['预算', u.budget != null ? money(u.budget) + ' /月' : '—'],
      ['上级单元', u.parent_unit_id ? unitName(u.parent_unit_id) : '—'],
      ['组织', u.organization_entity_id ? shortId(u.organization_entity_id) : '—'],
      ['所有者', shortId(u.owner_entity_id)], ['可见性', zh(VISIBILITY_ZH, u.visibility)],
      ['确认度', zh(VERIFICATION_ZH, u.verification)], ['现实模式', u.reality_mode],
      ['可变性', u.mutability],
      ['来源', (u.source_type || '') + (u.source_ref ? ' · ' + u.source_ref : '')],
      ['创建', fmtTs(u.created_at)], ['更新', fmtTs(u.updated_at)],
    ];
    var html = '<div class="cmy-card" style="margin-top:12px"><h3>单元详情 · ' + esc(u.unit_name)
      + '<span class="hint">' + esc(u.id) + '</span></h3><div class="cmy-kv">';
    rows.forEach(function (r) {
      html += '<div class="k">' + esc(r[0]) + '</div><div class="v' + (r[0] === 'ID' ? ' cmy-mono' : '') + '">' + esc(r[1]) + '</div>';
    });
    html += '</div>';
    html += '<div class="cmy-filters" style="margin-top:10px">'
      + '<select id="cmy-d-status">' + opts(UNIT_STATUSES, UNIT_STATUS_ZH, u.status) + '</select>'
      + '<input id="cmy-d-lead" placeholder="负责人" value="' + esc(u.lead_person || '') + '"/>'
      + '<input id="cmy-d-budget" type="number" step="0.01" placeholder="月度预算" value="' + (u.budget != null ? esc(u.budget) : '') + '"/>'
      + '<select id="cmy-d-parent"><option value="">上级单元：无</option>'
      + unitsList().filter(function (x) { return x.id !== u.id; }).map(function (x) {
          return '<option value="' + esc(x.id) + '"' + (x.id === u.parent_unit_id ? ' selected' : '') + '>' + esc(x.unit_name) + '</option>';
        }).join('') + '</select>'
      + '<button class="cmy-btn pri" type="button" data-act="patch-unit" data-id="' + esc(u.id) + '">保存变更</button>'
      + '</div>';
    html += '<div class="cmy-actions">'
      + '<button class="cmy-btn" type="button" data-act="unit-recs" data-id="' + esc(u.id) + '">查看关联记录</button>'
      + '<button class="cmy-btn" type="button" data-act="unit-newrec" data-id="' + esc(u.id) + '">为它记一条</button>'
      + '<button class="cmy-btn" type="button" data-act="unit-close">关闭详情</button>'
      + '</div>';
    html += '<p class="cmy-note">状态与负责人可直接改（MUTABLE）；其余字段走「高级 API」原始 JSON。</p></div>';
    return html;
  }

  function vUnits(box) {
    if (!st.units) {
      box.innerHTML = loadingCard();
      ensureData('units').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.units) { box.innerHTML = errCard(); return; }
    var units = unitsList();
    if (!Array.isArray(units)) units = [];
    var list = units.filter(function (u) {
      if (st.orgFilter && (u.organization_entity_id || u.owner_entity_id || '') !== st.orgFilter) return false;
      if (st.unitType && u.unit_type !== st.unitType) return false;
      if (st.unitStatus && u.status !== st.unitStatus) return false;
      if (st.kw) {
        var hay = (u.unit_name + ' ' + (u.lead_person || '')).toLowerCase();
        if (hay.indexOf(st.kw.toLowerCase()) < 0) return false;
      }
      return true;
    });
    var html = '<div class="cmy-card"><h3>组织单元<span class="hint">' + list.length + ' / ' + units.length + ' 个</span></h3>';
    if (st.orgFilter) {
      html += '<div class="cmy-filters"><button class="cmy-chip on" type="button" data-clear-org>组织 '
        + esc(shortId(st.orgFilter)) + ' ×</button><span class="cmy-note">已按组织过滤，点 × 取消</span></div>';
    }
    html += '<div class="cmy-filters">'
      + '<select id="cmy-u-type"><option value="">全部类型</option>' + opts(UNIT_TYPES, UNIT_TYPE_ZH, st.unitType) + '</select>'
      + '<select id="cmy-u-status"><option value="">全部状态</option>' + opts(UNIT_STATUSES, UNIT_STATUS_ZH, st.unitStatus) + '</select>'
      + '<input id="cmy-u-kw" placeholder="搜索名称 / 负责人（回车生效）" value="' + esc(st.kw) + '"/>'
      + '</div><div class="cmy-rows">';
    if (!list.length) html += '<div class="cmy-empty">没有匹配的单元</div>';
    list.forEach(function (u) {
      html += '<div class="cmy-row" data-unit="' + esc(u.id) + '">'
        + '<span class="nm">' + esc(u.unit_name) + '</span>' + typeBadge(u.unit_type) + statusBadge(u.status)
        + (u.lead_person ? '<span class="sub">负责人 ' + esc(u.lead_person) + '</span>' : '')
        + (u.budget != null ? '<span class="sub">预算 ' + esc(money(u.budget)) + '</span>' : '')
        + (u.parent_unit_id ? '<span class="sub">上级 ' + esc(unitName(u.parent_unit_id)) + '</span>' : '')
        + '<span class="right sub">' + esc(fmtTs(u.updated_at)) + '</span></div>';
    });
    html += '</div></div>';
    if (st.unitDetail) html += unitDetailHtml(unitById(st.unitDetail));
    html += '<details class="cmy-card" style="margin-top:12px"><summary>新建组织单元（owner 用工具栏全局值）</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>名称 *<input id="cmy-f-name" placeholder="如：算法部 / 知源一号"/></label>'
      + '<label>类型<select id="cmy-f-type">' + opts(UNIT_TYPES, UNIT_TYPE_ZH, 'DEPARTMENT') + '</select></label>'
      + '<label>组织实体 ID<input id="cmy-f-org" placeholder="organization_entity_id（可选）"/></label>'
      + '<label>负责人<input id="cmy-f-lead" placeholder="lead_person（可选）"/></label>'
      + '<label>状态<select id="cmy-f-status">' + opts(UNIT_STATUSES, UNIT_STATUS_ZH, 'ACTIVE') + '</select></label>'
      + '<label>月度预算<input id="cmy-f-budget" type="number" step="0.01" placeholder="可选"/></label>'
      + '<label>上级单元<select id="cmy-f-parent"><option value="">无（顶级）</option>'
      + unitsList().map(function (x) {
          return '<option value="' + esc(x.id) + '">' + esc(x.unit_name) + '</option>';
        }).join('') + '</select></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-unit">创建单元</button></div>'
      + '</details>';
    box.innerHTML = html;

    var t = box.querySelector('#cmy-u-type'), s2 = box.querySelector('#cmy-u-status'), k = box.querySelector('#cmy-u-kw');
    if (t) t.addEventListener('change', function () { st.unitType = t.value; invalidate(); });
    if (s2) s2.addEventListener('change', function () { st.unitStatus = s2.value; invalidate(); });
    if (k) k.addEventListener('change', function () { st.kw = k.value.trim(); invalidate(); });
    box.addEventListener('click', function (e) {
      var chip = e.target.closest('[data-clear-org]');
      if (chip) { st.orgFilter = ''; invalidate(); return; }
      var row = e.target.closest('.cmy-row[data-unit]');
      if (row) { st.unitDetail = row.getAttribute('data-unit'); invalidate(); return; }
      var act = e.target.closest('[data-act]');
      if (!act) return;
      var a = act.getAttribute('data-act');
      var id = act.getAttribute('data-id') || st.unitDetail || '';
      if (a === 'unit-close') { st.unitDetail = null; invalidate(); }
      else if (a === 'patch-unit') {
        var se = box.querySelector('#cmy-d-status'), le = box.querySelector('#cmy-d-lead');
        var body = {};
        if (se && se.value) body.status = se.value;
        if (le) body.lead_person = le.value.trim();
        var be = box.querySelector('#cmy-d-budget'), pe = box.querySelector('#cmy-d-parent');
        if (be && be.value !== '' && isFinite(Number(be.value))) body.budget = Number(be.value);
        if (pe) body.parent_unit_id = pe.value || null;
        if (!Object.keys(body).length) { toast('没有要保存的变更'); return; }
        api('PATCH', '/v1/company/units/' + encodeURIComponent(id), body).then(function () {
          toast('单元已更新');
          reloadAll();
        }).catch(function (err) { toast('更新失败：' + ((err && err.message) || err), true); });
      }
      else if (a === 'unit-recs') { st.recUnit = id; st.recType = 'ALL'; st.recDetail = null; showView('records'); }
      else if (a === 'unit-newrec') { st.recNewUnit = id; st.recUnit = ''; st.recType = 'ALL'; st.recDetail = null; showView('records'); }
      else if (a === 'create-unit') {
        var g = function (id2) { var el = box.querySelector('#' + id2); return el ? el.value.trim() : ''; };
        var name = g('cmy-f-name');
        if (!name) { toast('单元名称不能为空', true); return; }
        if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
        var body2 = {owner_entity_id: owner(), unit_name: name, unit_type: g('cmy-f-type') || 'DEPARTMENT'};
        var org = g('cmy-f-org');
        if (org) body2.organization_entity_id = org;
        var lead = g('cmy-f-lead');
        if (lead) body2.lead_person = lead;
        body2.status = g('cmy-f-status') || 'ACTIVE';
        var bud = g('cmy-f-budget');
        if (bud !== '' && isFinite(Number(bud))) body2.budget = Number(bud);
        var par = g('cmy-f-parent');
        if (par) body2.parent_unit_id = par;
        api('POST', '/v1/company/units', body2).then(function () {
          toast('单元已创建：' + name);
          reloadAll();
        }).catch(function (err) { toast('创建失败：' + ((err && err.message) || err), true); });
      }
    });
  }

  /* ---- 视图：公司成员 ---- */
  function vMembers(box) {
    if (!st.members) {
      box.innerHTML = loadingCard();
      ensureData('members').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.members) { box.innerHTML = errCard(); return; }
    var items = st.members.items || [];
    var list = items.filter(function (m) {
      if (st.mStatus && m.status !== st.mStatus) return false;
      if (st.mKw) {
        var hay = (m.name + ' ' + (m.role || '') + ' ' + (m.note || '')).toLowerCase();
        if (hay.indexOf(st.mKw.toLowerCase()) < 0) return false;
      }
      return true;
    });
    var html = '<div class="cmy-card"><h3>公司成员<span class="hint">' + list.length + ' / ' + items.length + ' 人 · 角色可编辑</span></h3>';
    html += '<div class="cmy-filters">'
      + '<select id="cmy-m-status"><option value="">全部状态</option>' + opts(MEMBER_STATUSES, MEMBER_STATUS_ZH, st.mStatus) + '</select>'
      + '<input id="cmy-m-kw" placeholder="搜索姓名 / 角色（回车生效）" value="' + esc(st.mKw) + '"/>'
      + '</div><div class="cmy-rows">';
    if (!list.length) html += '<div class="cmy-empty">还没有成员 —— 下面添加，或用「高级 API」批量导入。</div>';
    list.forEach(function (m) {
      html += '<div class="cmy-row" data-member="' + esc(m.id) + '">'
        + '<span class="nm">' + esc(m.name) + '</span>'
        + (m.role ? '<span class="cmy-badge acc">' + esc(m.role) + '</span>' : '')
        + memberBadge(m.status)
        + (m.unit_id ? '<span class="sub">@ ' + esc(unitName(m.unit_id)) + '</span>' : '')
        + (m.salary != null ? '<span class="sub">薪资 ' + esc(money(m.salary)) + '/月</span>' : '')
        + (m.reports_to ? '<span class="sub">汇报 ' + esc((memberById(m.reports_to) || {}).name || shortId(m.reports_to)) + '</span>' : '')
        + (m.joined_on ? '<span class="sub">' + esc(m.joined_on) + ' 入职</span>' : '')
        + '<span class="right sub">编辑 →</span></div>';
    });
    html += '</div></div>';
    if (st.memberDetail) {
      var m2 = null;
      items.forEach(function (x) { if (x.id === st.memberDetail) m2 = x; });
      if (m2) html += memberDetailHtml(m2);
    }
    var unitOpts = '<option value="">（不挂单元）</option>' + unitsList().map(function (u) {
      return '<option value="' + esc(u.id) + '">' + esc(u.unit_name) + '</option>';
    }).join('');
    html += '<details class="cmy-card" style="margin-top:12px"><summary>添加成员（owner 用工具栏全局值）</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>姓名 *<input id="cmy-mn-name" placeholder="如：林致远"/></label>'
      + '<label>角色<input id="cmy-mn-role" placeholder="如：常务副总裁·分管经营"/></label>'
      + '<label>所属单元<select id="cmy-mn-unit">' + unitOpts + '</select></label>'
      + '<label>状态<select id="cmy-mn-status">' + opts(MEMBER_STATUSES, MEMBER_STATUS_ZH, 'ACTIVE') + '</select></label>'
      + '<label>入职<input id="cmy-mn-joined" type="date"/></label>'
      + '<label>月薪<input id="cmy-mn-salary" type="number" step="0.01" placeholder="发薪口径（可选）"/></label>'
      + '<label>汇报给<select id="cmy-mn-reports">' + memberOpts('', null) + '</select></label>'
      + '<label class="full">备注<input id="cmy-mn-note" placeholder="可选"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-member">添加成员</button></div>'
      + '</details>';
    html += '<p class="cmy-note" style="margin-top:10px">「移除」= 状态改为已离职（LEFT，留审计）；硬删除仅 owner 运维（runtime 角色无 DELETE 授权）。</p>';
    box.innerHTML = html;

    var ms = box.querySelector('#cmy-m-status'), mk = box.querySelector('#cmy-m-kw');
    if (ms) ms.addEventListener('change', function () { st.mStatus = ms.value; invalidate(); });
    if (mk) mk.addEventListener('change', function () { st.mKw = mk.value.trim(); invalidate(); });
    box.addEventListener('click', function (e) {
      var row = e.target.closest('.cmy-row[data-member]');
      if (row) { st.memberDetail = row.getAttribute('data-member'); invalidate(); return; }
      var act = e.target.closest('[data-act]');
      if (!act) return;
      var a = act.getAttribute('data-act');
      var id = act.getAttribute('data-id') || st.memberDetail || '';
      if (a === 'member-close') { st.memberDetail = null; invalidate(); }
      else if (a === 'member-save') {
        var se = box.querySelector('#cmy-md-status'), re = box.querySelector('#cmy-md-role'),
            ne = box.querySelector('#cmy-md-name'), ue = box.querySelector('#cmy-md-unit'),
            je = box.querySelector('#cmy-md-joined'), ne2 = box.querySelector('#cmy-md-note');
        var body = {};
        if (se) body.status = se.value;
        if (re) body.role = re.value.trim();
        if (ne) body.name = ne.value.trim();
        if (ue) body.unit_id = ue.value || null;
        if (je && je.value) body.joined_on = je.value;
        if (ne2) body.note = ne2.value.trim();
        var sle = box.querySelector('#cmy-md-salary'), rle = box.querySelector('#cmy-md-reports');
        if (sle && sle.value !== '' && isFinite(Number(sle.value))) body.salary = Number(sle.value);
        if (rle) body.reports_to = rle.value || null;
        api('PATCH', '/v1/company/members/' + encodeURIComponent(id), body).then(function () {
          toast('成员已更新');
          st.memberDetail = null;
          reloadAll();
        }).catch(function (err) { toast('更新失败：' + ((err && err.message) || err), true); });
      }
      else if (a === 'member-left') {
        if (!confirm('将该成员标记为「已离职」？（留审计记录）')) return;
        api('PATCH', '/v1/company/members/' + encodeURIComponent(id), {status: 'LEFT'}).then(function () {
          toast('已标记离职');
          st.memberDetail = null;
          reloadAll();
        }).catch(function (err) { toast('操作失败：' + ((err && err.message) || err), true); });
      }
      else if (a === 'create-member') {
        var g = function (id2) { var el = box.querySelector('#' + id2); return el ? el.value.trim() : ''; };
        var name = g('cmy-mn-name');
        if (!name) { toast('姓名不能为空', true); return; }
        if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
        var body2 = {owner_entity_id: owner(), name: name, status: g('cmy-mn-status') || 'ACTIVE'};
        var role = g('cmy-mn-role');
        if (role) body2.role = role;
        var unit = g('cmy-mn-unit');
        if (unit) body2.unit_id = unit;
        var joined = g('cmy-mn-joined');
        if (joined) body2.joined_on = joined;
        var sal = g('cmy-mn-salary');
        if (sal !== '' && isFinite(Number(sal))) body2.salary = Number(sal);
        var rep = g('cmy-mn-reports');
        if (rep) body2.reports_to = rep;
        var note = g('cmy-mn-note');
        if (note) body2.note = note;
        api('POST', '/v1/company/members', body2).then(function () {
          toast('成员已添加：' + name);
          reloadAll();
        }).catch(function (err) { toast('添加失败：' + ((err && err.message) || err), true); });
      }
    });
  }

  function memberDetailHtml(m) {
    var unitOpts = '<option value="">（不挂单元）</option>' + unitsList().map(function (u) {
      return '<option value="' + esc(u.id) + '"' + (u.id === m.unit_id ? ' selected' : '') + '>' + esc(u.unit_name) + '</option>';
    }).join('');
    var html = '<div class="cmy-card" style="margin-top:12px"><h3>成员 · ' + esc(m.name)
      + '<span class="hint">' + esc(m.id) + '</span></h3>';
    if (m.note) html += '<p class="cmy-note" style="margin:0 0 8px">' + esc(m.note) + '</p>';
    html += '<div class="cmy-form">'
      + '<label>姓名<input id="cmy-md-name" value="' + esc(m.name) + '"/></label>'
      + '<label>角色<input id="cmy-md-role" value="' + esc(m.role || '') + '" placeholder="如：CTO"/></label>'
      + '<label>状态<select id="cmy-md-status">' + opts(MEMBER_STATUSES, MEMBER_STATUS_ZH, m.status) + '</select></label>'
      + '<label>所属单元<select id="cmy-md-unit">' + unitOpts + '</select></label>'
      + '<label>入职<input id="cmy-md-joined" type="date" value="' + esc(m.joined_on || '') + '"/></label>'
      + '<label>月薪<input id="cmy-md-salary" type="number" step="0.01" value="' + (m.salary != null ? esc(m.salary) : '') + '" placeholder="发薪口径"/></label>'
      + '<label>汇报给<select id="cmy-md-reports">' + memberOpts(m.reports_to, m.id) + '</select></label>'
      + '<label>备注<input id="cmy-md-note" value="' + esc(m.note || '') + '"/></label>'
      + '</div>'
      + '<div class="cmy-actions">'
      + '<button class="cmy-btn pri" type="button" data-act="member-save" data-id="' + esc(m.id) + '">保存</button>'
      + '<button class="cmy-btn" type="button" data-act="member-left" data-id="' + esc(m.id) + '">标记离职</button>'
      + '<button class="cmy-btn" type="button" data-act="member-close">关闭</button>'
      + '</div></div>';
    return html;
  }

  /* ---- 视图：经营数据 ---- */
  function vFinancials(box) {
    if (st.legacy) { box.innerHTML = legacyCard('经营数据'); return; }
    if (!st.financials) {
      box.innerHTML = loadingCard();
      ensureData('financials').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.financials) { box.innerHTML = errCard(); return; }
    var items = st.financials.items || [];
    var f = (st.overview && st.overview.financials) || {};
    var html = '<div class="cmy-kpis">'
      + kpi('期间数', f.periods || 0, (f.first_period || '—') + ' ~ ' + (f.last_period || '—'))
      + kpi('营收合计', money(f.revenue_total), '最新一期为准')
      + kpi('成本合计', money(f.cost_total), '')
      + kpi('利润合计', money(f.profit_total), '利润率 ' + pct(f.margin))
      + '</div>';
    html += '<div class="cmy-card" style="margin-top:12px"><h3>期间账目<span class="hint">' + items.length
      + ' 行 · 只追加，同月多行为更正</span></h3>';
    if (!items.length) html += '<div class="cmy-empty">还没有经营数据 —— 下面录入第一期（营收 / 成本）。</div>';
    else {
      html += '<div class="cmy-rows">';
      items.forEach(function (x) {
        var profit = Number(x.revenue) - Number(x.cost);
        html += '<div class="cmy-row" style="cursor:default">'
          + '<span class="nm" style="max-width:20%">' + esc(x.period) + '</span>'
          + '<span class="sub">营收 ' + esc(money(x.revenue)) + '</span>'
          + '<span class="sub">成本 ' + esc(money(x.cost)) + '</span>'
          + '<span class="cmy-badge ' + (profit >= 0 ? 'ok' : 'bad') + '">利润 ' + esc(money(profit)) + '</span>'
          + (x.note ? '<span class="sub">' + esc(String(x.note).slice(0, 30)) + '</span>' : '')
          + '<span class="right sub">' + esc(fmtTs(x.created_at)) + '</span></div>';
      });
      html += '</div>';
    }
    html += '</div>';
    var unitOpts = '<option value="">（公司整体）</option>' + unitsList().map(function (u) {
      return '<option value="' + esc(u.id) + '">' + esc(u.unit_name) + '</option>';
    }).join('');
    html += '<details class="cmy-card" style="margin-top:12px"' + (st.finNew ? ' open' : '')
      + '><summary>录入经营数据（营收 / 成本，只追加）</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>期间 *<input id="cmy-fin-period" type="month" placeholder="2026-12"/></label>'
      + '<label>营收<input id="cmy-fin-revenue" type="number" step="0.01" placeholder="0"/></label>'
      + '<label>成本<input id="cmy-fin-cost" type="number" step="0.01" placeholder="0"/></label>'
      + '<label>币种<input id="cmy-fin-currency" value="CNY"/></label>'
      + '<label>归属单元<select id="cmy-fin-unit">' + unitOpts + '</select></label>'
      + '<label class="full">备注<input id="cmy-fin-note" placeholder="可选：口径说明 / 更正原因"/></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-financial">录入</button>'
      + '<span class="cmy-note">利润 = 营收 − 成本（派生，不落库）；汇总是每期最新一行。</span></div>'
      + '</details>';
    box.innerHTML = html;
    box.addEventListener('click', function (e) {
      var act = e.target.closest('[data-act]');
      if (!act || act.getAttribute('data-act') !== 'create-financial') return;
      var g = function (id) { var el = box.querySelector('#' + id); return el ? el.value.trim() : ''; };
      var period = g('cmy-fin-period');
      if (!period || !/^[0-9]{4}-[0-9]{2}$/.test(period)) { toast('期间格式应为 YYYY-MM', true); return; }
      if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
      var body = {owner_entity_id: owner(), period: period,
                  revenue: Number(g('cmy-fin-revenue') || 0), cost: Number(g('cmy-fin-cost') || 0)};
      var cur = g('cmy-fin-currency');
      if (cur) body.currency = cur;
      var unit = g('cmy-fin-unit');
      if (unit) body.unit_id = unit;
      var note = g('cmy-fin-note');
      if (note) body.note = note;
      api('POST', '/v1/company/financials', body).then(function () {
        toast('经营数据已录入：' + period);
        st.finNew = '';
        reloadAll();
      }).catch(function (err) { toast('录入失败：' + ((err && err.message) || err), true); });
    });
  }

  /* ---- 视图：市场记录 ---- */
  function recordDetailHtml(r) {
    if (!r) return '';
    var rows = [
      ['ID', r.id], ['类型', zh(RECORD_TYPE_ZH, r.record_type)], ['日期', r.recorded_on || '—'],
      ['单元', r.unit_id ? unitName(r.unit_id) : '—'],
      ['金额', r.amount != null ? (money(r.amount) + ' ' + (r.currency || '')) : '—'],
      ['可见性', zh(VISIBILITY_ZH, r.visibility)], ['确认度', zh(VERIFICATION_ZH, r.verification)],
      ['现实模式', r.reality_mode],
      ['来源', (r.source_type || '') + (r.source_ref ? ' · ' + r.source_ref : '')],
      ['录入时间', fmtTs(r.created_at)],
    ];
    var html = '<div class="cmy-card" style="margin-top:12px"><h3>记录详情 · ' + esc(r.title) + '</h3>';
    if (r.description) html += '<p style="font-size:12.5px;line-height:1.7;margin:0 0 10px;white-space:pre-wrap">' + esc(r.description) + '</p>';
    html += '<div class="cmy-kv">';
    rows.forEach(function (x) {
      html += '<div class="k">' + esc(x[0]) + '</div><div class="v' + (x[0] === 'ID' ? ' cmy-mono' : '') + '">' + esc(x[1]) + '</div>';
    });
    html += '</div><div class="cmy-actions">'
      + (r.unit_id ? '<button class="cmy-btn" type="button" data-act="filter-unit" data-id="' + esc(r.unit_id) + '">只看这个单元</button>' : '')
      + '<button class="cmy-btn" type="button" data-act="close-rec">关闭</button></div>'
      + '<p class="cmy-note">公司记录是只追加账本：写错了不改原文，追加一条新记录作更正（对照组）。</p></div>';
    return html;
  }

  function vRecords(box) {
    if (!st.records) {
      box.innerHTML = loadingCard();
      ensureData('records').then(function () { invalidate(); }).catch(function () { invalidate(); });
      return;
    }
    if (st.error && !st.records) { box.innerHTML = errCard(); return; }
    var recs = st.records.items || [];
    var units = unitsList();
    var counts = {ALL: recs.length};
    recs.forEach(function (r) { counts[r.record_type] = (counts[r.record_type] || 0) + 1; });
    var chips = ['ALL'].concat(RECORD_TYPES).map(function (t) {
      if (t !== 'ALL' && !counts[t]) return '';
      return '<button type="button" class="cmy-chip' + (st.recType === t ? ' on' : '') + '" data-t="' + t + '">'
        + esc(t === 'ALL' ? '全部' : zh(RECORD_TYPE_ZH, t)) + ' ' + (counts[t] || 0) + '</button>';
    }).join('');
    var list = recs.filter(function (r) {
      if (st.recType !== 'ALL' && r.record_type !== st.recType) return false;
      if (st.recUnit && r.unit_id !== st.recUnit) return false;
      if (st.recFrom && (r.recorded_on || '') < st.recFrom) return false;
      if (st.recTo && (r.recorded_on || '') > st.recTo) return false;
      return true;
    });
    var html = '<div class="cmy-card"><h3>市场 · 业务记录<span class="hint">' + list.length + ' / ' + recs.length
      + ' 条 · 只追加 · 招聘/合作/融资可带金额</span></h3>';
    html += '<div class="cmy-chips" style="margin-bottom:10px">' + chips + '</div>';
    html += '<div class="cmy-filters">'
      + '<input id="cmy-r-from" type="date" value="' + esc(st.recFrom) + '" title="起始日期"/>'
      + '<input id="cmy-r-to" type="date" value="' + esc(st.recTo) + '" title="截止日期"/>'
      + '<select id="cmy-r-unitf"><option value="">全部单元</option>' + units.map(function (u) {
          return '<option value="' + esc(u.id) + '"' + (st.recUnit === u.id ? ' selected' : '') + '>' + esc(u.unit_name) + '</option>';
        }).join('') + '</select>'
      + (st.recUnit ? '<button class="cmy-chip on" type="button" data-clear-unit>单元过滤 ×</button>' : '')
      + '</div><div class="cmy-rows">';
    if (!list.length) html += '<div class="cmy-empty">没有匹配的记录</div>';
    list.slice(0, 100).forEach(function (r) {
      html += '<div class="cmy-row" data-rec="' + esc(r.id) + '">' + recBadge(r.record_type)
        + '<span class="nm">' + esc(r.title) + '</span>'
        + '<span class="sub">' + esc(r.recorded_on || fmtTs(r.created_at)) + '</span>'
        + (r.amount != null ? '<span class="cmy-badge acc">' + esc(money(r.amount)) + ' ' + esc(r.currency || '') + '</span>' : '')
        + (r.unit_id ? '<span class="sub">@ ' + esc(unitName(r.unit_id)) + '</span>' : '')
        + '<span class="right sub">' + esc(zh(VERIFICATION_ZH, r.verification)) + '</span></div>';
    });
    if (list.length > 100) html += '<div class="cmy-empty">仅显示前 100 条，用筛选缩小范围</div>';
    html += '</div></div>';
    if (st.recDetail) html += recordDetailHtml(recById(st.recDetail));
    var unitOpts2 = '<option value="">（不挂单元）</option>' + units.map(function (u) {
      return '<option value="' + esc(u.id) + '"' + (st.recNewUnit === u.id ? ' selected' : '') + '>' + esc(u.unit_name) + '</option>';
    }).join('');
    html += '<details class="cmy-card" style="margin-top:12px"' + (st.recNewUnit ? ' open' : '')
      + '><summary>录入公司记录（只追加；owner 用工具栏全局值）</summary>'
      + '<div class="cmy-form" style="margin-top:10px">'
      + '<label>类型 *<select id="cmy-r-type"><option value="">选择类型…</option>' + opts(RECORD_TYPES, RECORD_TYPE_ZH, '') + '</select></label>'
      + '<label>标题 *<input id="cmy-r-title" placeholder="如：完成 A 轮融资 / 知源一号量产"/></label>'
      + '<label>日期<input id="cmy-r-on" type="date"/></label>'
      + '<label>金额<input id="cmy-r-amount" type="number" step="0.01" placeholder="可选：融资/合作金额"/></label>'
      + '<label>币种<input id="cmy-r-currency" value="CNY"/></label>'
      + '<label>所属单元<select id="cmy-r-unit">' + unitOpts2 + '</select></label>'
      + '<label>可见性<select id="cmy-r-vis">' + opts(VISIBILITIES, VISIBILITY_ZH, 'PRIVATE') + '</select></label>'
      + '<label>确认度<select id="cmy-r-ver">' + opts(VERIFICATIONS, VERIFICATION_ZH, 'UNCONFIRMED') + '</select></label>'
      + '<label class="full">描述<textarea id="cmy-r-desc" placeholder="可选：金额、对手方、背景…"></textarea></label>'
      + '</div>'
      + '<div class="cmy-actions"><button class="cmy-btn pri" type="button" data-act="create-record">追加记录</button></div>'
      + '</details>';
    box.innerHTML = html;

    var chipEls = box.querySelectorAll('[data-t]');
    Array.prototype.forEach.call(chipEls, function (b) {
      b.addEventListener('click', function () { st.recType = b.getAttribute('data-t'); invalidate(); });
    });
    var fE = box.querySelector('#cmy-r-from'), tE = box.querySelector('#cmy-r-to'), uE = box.querySelector('#cmy-r-unitf');
    if (fE) fE.addEventListener('change', function () { st.recFrom = fE.value; invalidate(); });
    if (tE) tE.addEventListener('change', function () { st.recTo = tE.value; invalidate(); });
    if (uE) uE.addEventListener('change', function () { st.recUnit = uE.value; st.recNewUnit = ''; invalidate(); });
    box.addEventListener('click', function (e) {
      var cu = e.target.closest('[data-clear-unit]');
      if (cu) { st.recUnit = ''; st.recNewUnit = ''; invalidate(); return; }
      var row = e.target.closest('.cmy-row[data-rec]');
      if (row) { st.recDetail = row.getAttribute('data-rec'); invalidate(); return; }
      var act = e.target.closest('[data-act]');
      if (!act) return;
      var a = act.getAttribute('data-act');
      if (a === 'close-rec') { st.recDetail = null; invalidate(); }
      else if (a === 'filter-unit') { st.recUnit = act.getAttribute('data-id'); st.recDetail = null; invalidate(); }
      else if (a === 'create-record') {
        var g = function (id) { var el = box.querySelector('#' + id); return el ? el.value.trim() : ''; };
        var type = g('cmy-r-type'), title = g('cmy-r-title');
        if (!type) { toast('请选择记录类型', true); return; }
        if (!title) { toast('标题不能为空', true); return; }
        if (!owner()) { toast('请先在顶部工具栏填 owner_entity_id', true); return; }
        var body = {owner_entity_id: owner(), record_type: type, title: title};
        var desc = g('cmy-r-desc');
        if (desc) body.description = desc;
        var on = g('cmy-r-on');
        if (on) body.recorded_on = on;
        var unit = g('cmy-r-unit');
        if (unit) body.unit_id = unit;
        var amount = g('cmy-r-amount');
        if (amount !== '' && isFinite(Number(amount))) body.amount = Number(amount);
        var cur = g('cmy-r-currency');
        if (cur) body.currency = cur;
        var vis = g('cmy-r-vis');
        if (vis) body.visibility = vis;
        var ver = g('cmy-r-ver');
        if (ver) body.verification = ver;
        api('POST', '/v1/company/records', body).then(function () {
          toast('记录已追加（只追加账本）');
          st.recNewUnit = '';
          reloadAll();
        }).catch(function (err) { toast('录入失败：' + ((err && err.message) || err), true); });
      }
    });
  }

  /* ---- 视图：高级 API ---- */
  function vApi(box) {
    var panel = null;
    var panels = (typeof CONFIG !== 'undefined' && CONFIG && CONFIG.panels) || [];
    panels.forEach(function (p) { if (p.id === 'company') panel = p; });
    if (!panel) { box.innerHTML = cardHtml('<div class="cmy-empty">没有找到 company 面板配置</div>'); return; }
    box.innerHTML = cardHtml('<h3>高级 API<span class="hint">通用操作卡：直接打 /v1/company/*，可用原始 JSON 覆盖 body</span></h3>'
      + '<p class="cmy-note">专用页覆盖日常操作；这里保留全部原始参数（visibility / verification / reality_mode / source_ref / 日期范围 / 分页等）。</p>')
      + panel.ops.map(function (op, i) { return renderOp(panel, i); }).join('');
  }

  /* ---- 入口 ---- */
  function open() {
    var host = document.getElementById('company-module');
    if (!host) return;
    if (!st.inited) {
      st.inited = true;
      injectCss();
      buildShell(host);
    }
    paintBar();
    render();
    if (!st.overview && !st.loading.overview && !st.legacy) {
      ensure('overview', '/v1/company/overview' + ownerQs()).catch(function (e) {
        /* 老后端（无 059）：回退到简易版数据（单元 + 记录） */
        if (e && (e.status === 404 || e.status === 405)) {
          st.legacy = true;
          ensureData(['units', 'records']).catch(function () {});
          st.rendered = {};
          render();
        }
      });
    }
  }

  function onToolbarSave() {
    if (!st.inited) return;
    st.legacy = false;
    reloadAll();
  }

  return {open: open, onToolbarSave: onToolbarSave};
})();
