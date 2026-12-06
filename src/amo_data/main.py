from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from amo_data.config import get_settings
from amo_data.context_routes import router as context_router
from amo_data.db import database
from amo_data.routes import router
from amo_data.relations_routes import router as relations_router
from amo_data.write_routes import router as write_router
from amo_data.schedule_routes import router as schedule_router
from amo_data.job_routes import router as job_router
from amo_data.verification_routes import router as verification_router
from amo_data.life_history_routes import router as life_history_router
from amo_data.life_history_evidence_routes import router as life_history_evidence_router
from amo_data.world_routes import router as world_router
from amo_data.local_knowledge_routes import router as local_knowledge_router
from amo_data.local_semantic_routes import router as local_semantic_router
from amo_data.finance_routes import router as finance_router
from amo_data.health_routes import router as health_router
from amo_data.company_routes import router as company_router
from amo_data.autonomy_routes import router as autonomy_router
from amo_data.memory_routes import router as memory_router
from amo_data.episodic_routes import router as episodic_router
from amo_data.motivation_routes import router as motivation_router
from amo_data.persona_routes import router as persona_router
from amo_data.webui import router as webui_router
from amo_data.ui import router as ui_router


# Tag descriptions render in the interactive docs (/docs) without changing its
# default style or colors; they only organize the operable surface by domain.
TAGS_METADATA = [
    {"name": "operations", "description": "健康检查与服务根信息。"},
    {"name": "context-engine", "description": "Context Retrieval Engine（065 五类表）：retrieve（识别→双检索合并→组装→模型 payload，原文/模型摘要来源分开）、recognize、assemble、update（记忆更新计划/执行）。/v1/context/retrieve 先于旧 FTS 路由注册，webui/SDK 入口命中引擎实现。"},
    {"name": "cognitive-data", "description": "核心认知数据读取：实体、事实、关系、时间线、记忆、检索上下文。"},
    {"name": "relations", "description": "关系模块完整版：图谱（带权重）、人物档案、关系权限/分组、群记忆、关系变迁（对照 private_companion 关系与记忆/关系与权限页）。"},
    {"name": "cognitive-writes", "description": "核心认知数据写入与修订：实体/关系/时间线/记忆的幂等创建、修订（对照组）与基础提升。"},
    {"name": "life-history", "description": "人生史采集：年龄带/期覆盖、日历、检索点。"},
    {"name": "life-history-evidence", "description": "证据 intake：来源、获知渠道、事件/事实链接、来源谱系。"},
    {"name": "verification", "description": "只追加的确认/争议/驳回历史。"},
    {"name": "dynamic-schedules", "description": "数据库驱动的动态日程（IANA 时区、错过策略）。"},
    {"name": "async-jobs", "description": "持久异步任务：租约、心跳、重试、死信、outbox。"},
    {"name": "world-model", "description": "世界模型与知识认知：画像、来源、概念、主张、解释、学习日志。"},
    {"name": "local-knowledge", "description": "本地文档语料与零外呼词法检索。"},
    {"name": "local-semantic", "description": "可选本地语义（pgvector）检索。"},
    {"name": "domain-finance", "description": "银行/金融操作界面：账户、交易（只追加账本）、余额。"},
    {"name": "domain-health", "description": "医院/健康操作界面：健康记录（只追加）、预约、用药。"},
    {"name": "domain-company", "description": "公司/组织操作界面：部门/产品单元、公司记录（只追加）。"},
    {"name": "autonomy", "description": "自主运行状态读取：打开/阻塞/暂停的线程、今日活动、最近状态迁移。"},
    {"name": "motivation", "description": "内在动机：状态维度→排序意愿（evidence+plan_change_reason），供插件动机驱动选点。"},
    {"name": "persona-state", "description": "人格内核与情绪连续性（V4-1）：稳定人格特征、经历驱动的情绪状态、缓慢微调审计；expression_hint 供回复层自然表达。"},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    await database.connect()
    try:
        yield
    finally:
        await database.close()


app = FastAPI(
    title="Amo Cognitive Data API",
    version="0.2.0",
    description=(
        "Shared data plane for all five Amo plugins; not a plugin itself. "
        "Operable console: open /docs (Swagger) or /redoc for interactive Try-it-out; "
        "see /ui for a module index. Ledger tables are append-only; corrections are "
        "appended as comparison groups below the original record."
    ),
    lifespan=lifespan,
    openapi_tags=TAGS_METADATA,
)
app.include_router(ui_router)
# Context Retrieval Engine 路由必须先于 routes.router 注册：/v1/context/retrieve
# 与 routes.py 旧 FTS 路由同路径同方法，FastAPI 按注册顺序首个匹配生效——
# 此顺序保证 webui/SDK 入口真正调到 context_retrieval.py 的引擎实现。
app.include_router(context_router)
app.include_router(router)
app.include_router(relations_router)
app.include_router(write_router)
app.include_router(schedule_router)
app.include_router(job_router)
app.include_router(verification_router)
app.include_router(life_history_router)
app.include_router(life_history_evidence_router)
app.include_router(world_router)
app.include_router(local_knowledge_router)
app.include_router(local_semantic_router)
app.include_router(finance_router)
app.include_router(health_router)
app.include_router(company_router)
app.include_router(autonomy_router)
app.include_router(memory_router)
app.include_router(episodic_router)
app.include_router(motivation_router)
app.include_router(persona_router)
app.include_router(webui_router)


@app.get("/health/live", tags=["operations"])
async def live() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready", tags=["operations"])
async def ready() -> dict[str, str]:
    if not await database.ping():
        raise HTTPException(status_code=503, detail="database_unavailable")
    return {"status": "ready"}


@app.get("/", tags=["operations"])
async def root() -> dict[str, str]:
    settings = get_settings()
    return {
        "service": "amo-cognitive-data",
        "environment": settings.env,
        "console": "/ui",
        "api_docs": "/docs",
        "openapi": "/openapi.json",
    }
