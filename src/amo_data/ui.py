"""Lightweight operable web console for the Amo Cognitive Data Platform.

Serves a single neutral-styled page at ``/ui`` that indexes every domain module,
shows live database health and per-tag endpoint counts (from ``/openapi.json``),
and deep-links each module into the existing interactive Swagger console at
``/docs`` (Try it out). The page intentionally mirrors the FastAPI/Swagger
aesthetic (system fonts, light surfaces, subtle borders, blue links) so it reads
as an extension of the built-in docs rather than a separate design.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(include_in_schema=False)

# tag -> (display name, blurb). Deep-link anchors match the OpenAPI tag ids used
# by the routers (domain-finance, domain-health, ...).
MODULES = [
    ("cognitive-data", "核心认知数据", "实体 / 事实 / 关系 / 时间线 / 记忆 / 上下文检索"),
    ("cognitive-writes", "认知写入与修订", "幂等创建、修订对照组、Foundation 提升"),
    ("life-history", "人生史采集", "年龄带 / 期覆盖、日历、检索点"),
    ("life-history-evidence", "证据 intake", "来源、获知渠道、事件/事实链接、来源谱系"),
    ("verification", "确认与争议", "只追加的确认 / 争议 / 驳回历史"),
    ("dynamic-schedules", "动态日程", "数据库驱动、IANA 时区、错过策略"),
    ("async-jobs", "异步任务", "租约、心跳、重试、死信、outbox"),
    ("world-model", "世界模型与知识", "画像、来源、概念、主张、解释、学习日志"),
    ("local-knowledge", "本地知识语料", "文档分块、零外呼词法检索"),
    ("local-semantic", "本地语义检索", "可选 pgvector 向量检索"),
    ("domain-finance", "银行 / 金融", "账户、交易（只追加账本）、余额"),
    ("domain-health", "医院 / 健康", "健康记录（只追加）、预约、用药"),
    ("domain-company", "公司 / 组织", "部门 / 产品单元、公司记录（只追加）"),
    ("autonomy", "自主运行状态", "打开/阻塞/暂停线程、今日活动、状态迁移"),
]

_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Amo Cognitive Data · Console</title>
<style>
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: #fafafa; color: #17171c;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue",
                 "PingFang SC", "Microsoft YaHei", sans-serif;
    line-height: 1.5;
  }
  header {
    background: #ffffff; border-bottom: 1px solid #e4e7ec; padding: 20px 28px;
    display: flex; align-items: baseline; gap: 16px; flex-wrap: wrap;
  }
  header h1 { font-size: 20px; margin: 0; font-weight: 650; }
  header .sub { color: #667085; font-size: 13px; }
  .status { margin-left: auto; font-size: 13px; display: flex; align-items: center; gap: 8px; }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: #98a2b3; display: inline-block; }
  .dot.ok { background: #12b76a; } .dot.bad { background: #f04438; }
  main { max-width: 1180px; margin: 0 auto; padding: 24px 28px 60px; }
  .toolbar { display: flex; gap: 12px; align-items: center; margin-bottom: 20px; flex-wrap: wrap; }
  .toolbar a, .btn {
    font-size: 13px; text-decoration: none; color: #2f6feb; border: 1px solid #d0d7e2;
    background: #fff; padding: 7px 14px; border-radius: 8px; cursor: pointer;
  }
  .toolbar a:hover, .btn:hover { border-color: #2f6feb; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 14px; }
  .card {
    background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 16px 18px;
    display: flex; flex-direction: column; gap: 6px;
  }
  .card h2 { font-size: 15px; margin: 0; font-weight: 640; }
  .card .tag { font-size: 11px; color: #98a2b3; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .card p { font-size: 13px; color: #475467; margin: 2px 0 8px; }
  .card .foot { display: flex; align-items: center; gap: 10px; margin-top: auto; }
  .count { font-size: 12px; color: #667085; }
  .count b { color: #17171c; }
  .card a.open { margin-left: auto; font-size: 13px; color: #2f6feb; text-decoration: none; }
  .card a.open:hover { text-decoration: underline; }
  .note { font-size: 12.5px; color: #667085; margin-top: 22px; border-top: 1px solid #e4e7ec; padding-top: 14px; }
  code { background: #f2f4f7; padding: 1px 6px; border-radius: 5px; font-size: 12px; }
</style>
</head>
<body>
<header>
  <h1>Amo Cognitive Data Platform</h1>
  <span class="sub">共享认知数据底座 · 五插件操作控制台</span>
  <span class="status"><span class="dot" id="dot"></span><span id="status-text">检测中…</span></span>
</header>
<main>
  <div class="toolbar">
    <a href="/docs" target="_blank" rel="noopener">Swagger 操作台 /docs</a>
    <a href="/redoc" target="_blank" rel="noopener">ReDoc /redoc</a>
    <a href="/openapi.json" target="_blank" rel="noopener">OpenAPI JSON</a>
    <span class="btn" onclick="load()">刷新</span>
  </div>
  <div class="grid" id="grid"></div>
  <p class="note">
    每个模块的完整可操作界面（参数、示例、Try it out）在 <a href="/docs" target="_blank" rel="noopener">/docs</a>
    中按上方标签分组呈现；账本类表（交易 / 健康记录 / 公司记录）为只追加，修改以「对照组」追加在原文之下。
    数据库健康与端点计数实时读取自 <code>/health/ready</code> 与 <code>/openapi.json</code>。
  </p>
</main>
<script>
const MODULES = __MODULES__;
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
async function load(){
  const grid = document.getElementById('grid');
  const dot = document.getElementById('dot');
  const st = document.getElementById('status-text');
  let counts = {};
  try {
    const r = await fetch('/health/ready');
    if (r.ok) { dot.classList.add('ok'); st.textContent = '数据库就绪'; }
    else { dot.classList.add('bad'); st.textContent = '数据库不可用 (' + r.status + ')'; }
  } catch(e) { dot.classList.add('bad'); st.textContent = '无法连接'; }
  try {
    const spec = await fetch('/openapi.json').then(r=>r.json());
    for (const [path, ops] of Object.entries(spec.paths||{})) {
      for (const [method, op] of Object.entries(ops)) {
        for (const tag of (op.tags||[])) counts[tag] = (counts[tag]||0)+1;
      }
    }
  } catch(e) {}
  grid.innerHTML = MODULES.map(([tag,name,blurb]) => {
    const n = counts[tag]||0;
    return `<div class="card">
      <span class="tag">${esc(tag)}</span>
      <h2>${esc(name)}</h2>
      <p>${esc(blurb)}</p>
      <div class="foot">
        <span class="count">端点 <b>${n}</b></span>
        <a class="open" href="/docs#tag/${encodeURIComponent(tag)}" target="_blank" rel="noopener">打开操作台 →</a>
      </div>
    </div>`;
  }).join('');
}
load();
</script>
</body>
</html>
"""


@router.get("/ui", response_class=HTMLResponse)
async def console() -> str:
    import json

    return _PAGE.replace("__MODULES__", json.dumps(MODULES, ensure_ascii=False))
