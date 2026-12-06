"""Amo 控制面板 WebUI（V4 用户要求：沿用现有 webUI 样式的全模块可操作控制台）。

路由 ``/panel``：单页应用，左侧模块导航 + 右侧操作面板。风格沿用 ui.py 的
轻量控制台 aesthetic（浅色、白卡片、细边框、蓝色链接、系统字体）。

设计：
  - 配置驱动：PANELS 数组描述每个模块的操作（method/path/字段），JS 通用渲染与执行；
  - 所有数据平台 API 面（finance/health/company/life_history/memory/persona/
    motivation/episodic/autonomy/schedules/jobs/knowledge/world 等）都有入口；
  - 鉴权：工具栏输入 Bearer token（localStorage 持久化），随请求附 Authorization；
  - owner_entity_id 全局默认值自动预填到对应字段；
  - 每个操作支持「原始 JSON body」覆盖，满足高级参数。

分步交付：本文件先落骨架 + 核心模块（生活流/关系/金融/健康/公司），
记忆操作/人格情绪/日程任务/知识世界/动机面板随后追加。
"""

from __future__ import annotations

import json

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(include_in_schema=False)

# 旧 /ui 的模块索引（控制面板最后一格复用）。
MODULES = [
    ("cognitive-data", "核心认知数据", "实体 / 事实 / 关系 / 时间线 / 记忆 / 上下文检索"),
    ("cognitive-writes", "认知写入与修订", "幂等创建、修订对照组、Foundation 提升"),
    ("life-history", "人生史采集", "年龄带 / 期覆盖、日历、检索点"),
    ("life-history-evidence", "证据 intake", "来源、获知渠道、事件/事实链接、来源谱系"),
    ("verification", "确认与争议", "只追加的确认 / 争议 / 驳回历史"),
    ("dynamic-schedules", "动态日程", "数据库驱动、IANA 时区、错过策略"),
    ("async-jobs", "异步任务", "租约、心跳、重试、死信、outbox"),
    ("world-model-and-learning", "世界模型与知识", "画像、来源、概念、主张、解释、学习日志"),
    ("local-knowledge-corpus", "本地知识语料", "文档分块、零外呼词法检索"),
    ("local-semantic-retrieval", "本地语义检索", "可选 pgvector 向量检索"),
    ("domain-finance", "银行 / 金融", "账户、交易（只追加账本）、余额"),
    ("domain-health", "医院 / 健康", "健康记录（只追加）、预约、用药"),
    ("domain-company", "公司 / 组织", "部门 / 产品单元、公司记录（只追加）"),
    ("autonomy", "自主运行状态", "打开/阻塞/暂停线程、今日活动、状态迁移"),
    ("active-memory", "主动记忆", "事件管线、检索、巩固、维护、observability"),
    ("persona-state", "人格与情绪", "稳定人格、情绪连续、内外分离"),
    ("episodic-memory", "情景记忆", "情景经历录入与召回"),
    ("motivation", "内在动机", "状态维度→排序意愿"),
]

# 操作面板配置：每项 {id, name, blurb, ops:[...]}。
# op: {label, method, path, note, params:[{k,owner}], query:[{k,owner,req}],
#      body:[{k,owner,req,ph}], raw:bool(原始JSON覆盖)}
# k 为字段名；owner=true 表示用全局 owner_entity_id 预填。
PANELS = [
    {
        "id": "status",
        "name": "状态总览",
        "blurb": "服务健康、自主运行、记忆与人格状态（只读查询）",
        "ops": [
            {"label": "服务根信息", "method": "GET", "path": "/"},
            {"label": "存活检查", "method": "GET", "path": "/health/live"},
            {"label": "就绪检查（DB）", "method": "GET", "path": "/health/ready"},
            {"label": "自主运行状态", "method": "GET", "path": "/v1/autonomy/state/{owner_entity_id}",
             "params": [{"k": "owner_entity_id", "owner": True}], "note": "owner_entity_id 为 UUID"},
            {"label": "记忆系统健康", "method": "GET", "path": "/v1/memory/health"},
        ],
    },
    {
        "id": "life",
        "name": "生活流 · 人生史",
        "blurb": "人生史覆盖/日历查询、证据 intake、时间线录入",
        "ops": [
            {"label": "初始化覆盖", "method": "POST", "path": "/v1/life-history/coverage/initialize",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}]},
            {"label": "查询年龄带覆盖", "method": "GET", "path": "/v1/life-history/coverage/{owner_entity_id}",
             "params": [{"k": "owner_entity_id", "owner": True}]},
            {"label": "更新覆盖（PUT）", "method": "PUT", "path": "/v1/life-history/coverage",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}], "raw": True},
            {"label": "查询期覆盖", "method": "GET", "path": "/v1/life-history/period-coverage/{owner_entity_id}",
             "params": [{"k": "owner_entity_id", "owner": True}]},
            {"label": "更新期覆盖（PUT）", "method": "PUT", "path": "/v1/life-history/period-coverage",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}], "raw": True},
            {"label": "查询生活日历", "method": "GET", "path": "/v1/life-history/calendar/{owner_entity_id}",
             "params": [{"k": "owner_entity_id", "owner": True}]},
            {"label": "证据 intake", "method": "POST", "path": "/v1/life-history/evidence/intake",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True},
                      {"k": "event_id"}, {"k": "source_ref"}, {"k": "source_kind"},
                      {"k": "acquisition_channel"}, {"k": "excerpt_or_summary"}], "raw": True},
            {"label": "录入时间线事件", "method": "POST", "path": "/v1/timeline",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "title", "req": True},
                      {"k": "narrative"}, {"k": "domain"}, {"k": "precision"}, {"k": "start_at"},
                      {"k": "calendar_date"}, {"k": "life_stage"}, {"k": "life_track"}], "raw": True},
        ],
    },
    {
        "id": "relations",
        "name": "关系 · 认知核心",
        "blurb": "实体解析/创建、事实、关系、上下文检索",
        "ops": [
            {"label": "解析实体", "method": "GET", "path": "/v1/entities/resolve",
             "query": [{"k": "canonical_name", "req": True, "ph": "canonical_name"}]},
            {"label": "创建实体", "method": "POST", "path": "/v1/entities",
             "body": [{"k": "entity_type", "req": True}, {"k": "canonical_name", "req": True},
                      {"k": "aliases", "ph": '["别名1"]'}, {"k": "domain"}, {"k": "visibility"},
                      {"k": "verification"}, {"k": "confidence"}, {"k": "source_ref"}], "raw": True},
            {"label": "写入事实", "method": "POST", "path": "/v1/facts",
             "body": [{"k": "subject_id", "req": True}, {"k": "predicate", "req": True},
                      {"k": "object_value", "req": True}, {"k": "domain"}, {"k": "visibility"},
                      {"k": "verification"}, {"k": "confidence"}, {"k": "source_ref"}], "raw": True},
            {"label": "写入关系", "method": "POST", "path": "/v1/relationships",
             "body": [{"k": "from_entity_id", "req": True}, {"k": "to_entity_id", "req": True},
                      {"k": "relation_type", "req": True}, {"k": "directionality"}, {"k": "status"},
                      {"k": "visibility"}, {"k": "verification"}, {"k": "source_ref"}], "raw": True},
            {"label": "上下文检索", "method": "POST", "path": "/v1/context/retrieve",
             "body": [{"k": "query", "req": True}, {"k": "scope_type", "ph": "PRIVATE"},
                      {"k": "domains", "ph": '["FINANCE"]'}, {"k": "limit", "ph": "10"}], "raw": True},
        ],
    },
    {
        "id": "finance",
        "name": "金融 · 银行",
        "blurb": "账户与交易（只追加账本）、余额查询",
        "ops": [
            {"label": "查询账户", "method": "GET", "path": "/v1/finance/accounts",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "account_type"}]},
            {"label": "创建账户", "method": "POST", "path": "/v1/finance/accounts",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "account_name", "req": True},
                      {"k": "institution"}, {"k": "account_type"}, {"k": "currency", "ph": "CNY"},
                      {"k": "balance_cents", "ph": "0"}, {"k": "status"}, {"k": "opened_on"}], "raw": True},
            {"label": "查询账户详情", "method": "GET", "path": "/v1/finance/accounts/{account_id}",
             "params": [{"k": "account_id"}]},
            {"label": "更新账户（PATCH）", "method": "PATCH", "path": "/v1/finance/accounts/{account_id}",
             "params": [{"k": "account_id"}], "body": [{"k": "status"}, {"k": "account_name"}], "raw": True},
            {"label": "查询余额", "method": "GET", "path": "/v1/finance/accounts/{account_id}/balance",
             "params": [{"k": "account_id"}]},
            {"label": "查询交易", "method": "GET", "path": "/v1/finance/transactions",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "account_id"}, {"k": "limit", "ph": "20"}]},
            {"label": "记一笔交易", "method": "POST", "path": "/v1/finance/transactions",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "account_id", "req": True},
                      {"k": "transaction_type", "req": True, "ph": "DEBIT|CREDIT"},
                      {"k": "amount_cents", "req": True}, {"k": "currency", "ph": "CNY"},
                      {"k": "counterparty"}, {"k": "category"}, {"k": "transaction_at"}, {"k": "note"}],
             "raw": True},
        ],
    },
    {
        "id": "health",
        "name": "健康 · 医院",
        "blurb": "健康记录（只追加）、预约、用药",
        "ops": [
            {"label": "查询健康记录", "method": "GET", "path": "/v1/health/records",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "record_type"}]},
            {"label": "录入健康记录", "method": "POST", "path": "/v1/health/records",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "record_type", "req": True},
                      {"k": "title", "req": True}, {"k": "description"}, {"k": "institution"},
                      {"k": "department"}, {"k": "recorded_on"}, {"k": "occurred_on"}], "raw": True},
            {"label": "查询记录详情", "method": "GET", "path": "/v1/health/records/{record_id}",
             "params": [{"k": "record_id"}]},
            {"label": "查询预约", "method": "GET", "path": "/v1/health/appointments",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}]},
            {"label": "创建预约", "method": "POST", "path": "/v1/health/appointments",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True},
                      {"k": "appointment_at", "req": True, "ph": "ISO 时间"}, {"k": "department"},
                      {"k": "doctor"}, {"k": "institution"}, {"k": "status"}, {"k": "note"}], "raw": True},
            {"label": "更新预约（PATCH）", "method": "PATCH", "path": "/v1/health/appointments/{appointment_id}",
             "params": [{"k": "appointment_id"}], "body": [{"k": "status"}, {"k": "note"}], "raw": True},
            {"label": "查询用药", "method": "GET", "path": "/v1/health/medications",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}]},
            {"label": "登记用药", "method": "POST", "path": "/v1/health/medications",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "name", "req": True},
                      {"k": "dosage"}, {"k": "frequency"}, {"k": "route"}, {"k": "started_on"},
                      {"k": "status"}], "raw": True},
            {"label": "更新用药（PATCH）", "method": "PATCH", "path": "/v1/health/medications/{medication_id}",
             "params": [{"k": "medication_id"}], "body": [{"k": "status"}, {"k": "ended_on"}], "raw": True},
        ],
    },
    {
        "id": "company",
        "name": "公司 · 市场",
        "blurb": "组织单元与记录（只追加）",
        "ops": [
            {"label": "查询单元", "method": "GET", "path": "/v1/company/units",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "unit_type"}, {"k": "status"}]},
            {"label": "创建单元", "method": "POST", "path": "/v1/company/units",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "unit_name", "req": True},
                      {"k": "organization_entity_id"}, {"k": "unit_type"}, {"k": "lead_person"},
                      {"k": "status"}], "raw": True},
            {"label": "更新单元（PATCH）", "method": "PATCH", "path": "/v1/company/units/{unit_id}",
             "params": [{"k": "unit_id"}], "body": [{"k": "status"}, {"k": "lead_person"}], "raw": True},
            {"label": "查询公司记录", "method": "GET", "path": "/v1/company/records",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "unit_id"}, {"k": "record_type"}]},
            {"label": "录入公司记录", "method": "POST", "path": "/v1/company/records",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "unit_id"},
                      {"k": "record_type", "req": True}, {"k": "title", "req": True},
                      {"k": "description"}, {"k": "recorded_on"}], "raw": True},
            {"label": "查询记录详情", "method": "GET", "path": "/v1/company/records/{record_id}",
             "params": [{"k": "record_id"}]},
        ],
    },
    {
        "id": "memory-ops",
        "name": "记忆操作",
        "blurb": "事件管线、记忆检索、巩固/维护触发、情景记忆、修订与确认",
        "ops": [
            {"label": "记忆检索", "method": "POST", "path": "/v1/memory/retrieve",
             "body": [{"k": "query", "req": True}, {"k": "owner_entity_id", "owner": True},
                      {"k": "scope_type", "ph": "PRIVATE"}, {"k": "limit", "ph": "20"}], "raw": True},
            {"label": "事件 ingest", "method": "POST", "path": "/v1/memory/events",
             "body": [{"k": "event_type", "req": True, "ph": "ConversationTurn…"}, {"k": "source"},
                      {"k": "dedup_key"}, {"k": "owner_entity_id", "owner": True},
                      {"k": "entity_ids", "ph": "[]"}, {"k": "payload", "ph": "{}"}], "raw": True},
            {"label": "触发巩固 consolidate", "method": "POST", "path": "/v1/memory/consolidate",
             "note": "无 body；摘要保留来源指针，原文不动"},
            {"label": "触发维护 maintain", "method": "POST", "path": "/v1/memory/maintain",
             "note": "无 body；破坏性动作仅标记待审批"},
            {"label": "录入情景记忆", "method": "POST", "path": "/v1/episodic/record",
             "body": [{"k": "title", "req": True}, {"k": "owner_entity_id", "owner": True},
                      {"k": "domain"}, {"k": "why"}, {"k": "choice"}, {"k": "feeling"},
                      {"k": "worth_revisiting"}], "raw": True},
            {"label": "情景召回", "method": "GET", "path": "/v1/episodic/retrieve",
             "query": [{"k": "query", "req": True}, {"k": "subject_id", "ph": "可选"},
                       {"k": "limit", "ph": "10"}]},
            {"label": "创建记忆", "method": "POST", "path": "/v1/memories",
             "body": [{"k": "owner_entity_id", "owner": True}, {"k": "memory_type"}, {"k": "domain"},
                      {"k": "title"}, {"k": "summary"}, {"k": "content"}, {"k": "importance"},
                      {"k": "idempotency_key"}], "raw": True},
            {"label": "提升为 Foundation", "method": "POST", "path": "/v1/memories/{memory_id}/promote-to-foundation",
             "params": [{"k": "memory_id", "req": True}],
             "body": [{"k": "owner_entity_id", "owner": True}, {"k": "slot_id"}, {"k": "life_track"},
                      {"k": "source_ref"}, {"k": "idempotency_key"}], "raw": True},
            {"label": "修订记忆（对照组）", "method": "POST", "path": "/v1/memories/{memory_id}/revisions",
             "params": [{"k": "memory_id", "req": True}],
             "body": [{"k": "owner_entity_id", "owner": True}, {"k": "title"}, {"k": "summary"},
                      {"k": "content"}, {"k": "source_ref"}, {"k": "idempotency_key"}], "raw": True},
            {"label": "查询修订对照组", "method": "GET", "path": "/v1/memories/{memory_id}/correction-group",
             "params": [{"k": "memory_id", "req": True}]},
            {"label": "确认 / 争议 / 驳回", "method": "POST", "path": "/v1/records/{record_type}/{record_id}/verification",
             "params": [{"k": "record_type", "req": True}, {"k": "record_id", "req": True}],
             "body": [{"k": "new_status", "req": True}, {"k": "reason"}, {"k": "source_ref"}], "raw": True},
        ],
    },
    {
        "id": "persona",
        "name": "人格 · 情绪",
        "blurb": "稳定人格状态、情绪连续（经历驱动）、内外分离表达倾向",
        "ops": [
            {"label": "人格 + 表达倾向", "method": "GET", "path": "/v1/persona/state",
             "query": [{"k": "subject_id", "ph": "沈心沫"}],
             "note": "expression_hint 供回复层直接消费"},
            {"label": "情绪状态", "method": "GET", "path": "/v1/emotion/state",
             "query": [{"k": "subject_id", "ph": "沈心沫"}]},
            {"label": "经历驱动情绪", "method": "POST", "path": "/v1/emotion/apply-experience",
             "body": [{"k": "subject_id", "ph": "沈心沫"}, {"k": "event_ref", "req": True},
                      {"k": "description"}, {"k": "valence", "ph": "-1..1"}, {"k": "arousal", "ph": "0..1"},
                      {"k": "emotion_hint"}, {"k": "kind", "ph": "experience|physical"},
                      {"k": "magnitude"}], "raw": True},
            {"label": "人格缓慢微调", "method": "POST", "path": "/v1/persona/drift",
             "body": [{"k": "subject_id", "ph": "沈心沫"}, {"k": "trait_key", "req": True},
                      {"k": "new_value", "ph": '{"...": "..."}', "req": True},
                      {"k": "trigger_event_ref", "req": True}, {"k": "reason"}], "raw": True,
             "note": "FOUNDATION 不可变 → 追加 GROWTH 新版本 + 审计"},
        ],
    },
    {
        "id": "ops",
        "name": "日程 · 异步任务",
        "blurb": "动态日程创建/更新、异步任务入队/租约/心跳/完成/失败",
        "ops": [
            {"label": "创建日程", "method": "POST", "path": "/v1/schedules",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "name", "req": True},
                      {"k": "description"}, {"k": "timezone", "ph": "Asia/Shanghai"},
                      {"k": "recurrence"}, {"k": "effective_from"}, {"k": "priority"}], "raw": True},
            {"label": "更新日程（PATCH）", "method": "PATCH", "path": "/v1/schedules/{schedule_id}",
             "params": [{"k": "schedule_id", "req": True}], "raw": True},
            {"label": "任务入队", "method": "POST", "path": "/v1/jobs",
             "body": [{"k": "job_type", "req": True}, {"k": "payload", "ph": "{}"},
                      {"k": "idempotency_key"}, {"k": "priority"}, {"k": "max_attempts"},
                      {"k": "available_at"}], "raw": True},
            {"label": "领取任务 claim", "method": "POST", "path": "/v1/jobs/claim",
             "note": "无 body；按令牌 scope 过滤 job_type"},
            {"label": "租约心跳", "method": "POST", "path": "/v1/jobs/{job_id}/heartbeat",
             "params": [{"k": "job_id", "req": True}],
             "body": [{"k": "lease_owner", "req": True, "ph": "principal:worker"}]},
            {"label": "任务完成", "method": "POST", "path": "/v1/jobs/{job_id}/complete",
             "params": [{"k": "job_id", "req": True}],
             "body": [{"k": "lease_owner", "req": True}, {"k": "result_ref"}]},
            {"label": "任务失败", "method": "POST", "path": "/v1/jobs/{job_id}/fail",
             "params": [{"k": "job_id", "req": True}],
             "body": [{"k": "lease_owner", "req": True}, {"k": "error_code"},
                      {"k": "error_summary"}, {"k": "permanent", "ph": "true|false"}]},
        ],
    },
    {
        "id": "knowledge",
        "name": "知识 · 世界模型",
        "blurb": "世界画像/来源/概念/主张/检索、本地语料与语义检索、动机",
        "ops": [
            {"label": "知识检索", "method": "GET", "path": "/v1/knowledge/search",
             "query": [{"k": "q", "req": True}, {"k": "domain", "req": True}, {"k": "limit", "ph": "12"}]},
            {"label": "创建世界画像", "method": "POST", "path": "/v1/world/profiles",
             "body": [{"k": "entity_id", "req": True}, {"k": "entity_kind", "req": True},
                      {"k": "parent_entity_id"}, {"k": "administrative_level"}, {"k": "country_code"},
                      {"k": "timezone"}, {"k": "source_ref"}], "raw": True},
            {"label": "登记知识来源", "method": "POST", "path": "/v1/knowledge/sources",
             "body": [{"k": "domain", "req": True}, {"k": "source_type"}, {"k": "title"},
                      {"k": "publisher"}, {"k": "canonical_uri"}, {"k": "reliability"},
                      {"k": "source_ref"}, {"k": "idempotency_key"}], "raw": True},
            {"label": "创建概念", "method": "POST", "path": "/v1/knowledge/concepts",
             "body": [{"k": "domain", "req": True}, {"k": "subject"}, {"k": "concept_key"},
                      {"k": "title"}, {"k": "definition"}, {"k": "education_level"},
                      {"k": "source_ref"}], "raw": True},
            {"label": "创建主张", "method": "POST", "path": "/v1/knowledge/claims",
             "body": [{"k": "domain", "req": True}, {"k": "concept_id"}, {"k": "claim_kind"},
                      {"k": "claim_text", "req": True}, {"k": "normalized_key"}, {"k": "confidence"},
                      {"k": "source_ref"}], "raw": True},
            {"label": "知识解释", "method": "POST", "path": "/v1/knowledge/interpretations", "raw": True},
            {"label": "学习日志", "method": "POST", "path": "/v1/knowledge/learning-logs", "raw": True},
            {"label": "获取路径（acquisition routes）", "method": "GET", "path": "/v1/knowledge/acquisition-routes"},
            {"label": "本地词法检索", "method": "GET", "path": "/v1/knowledge/local-search",
             "query": [{"k": "q", "req": True}, {"k": "domain", "req": True}, {"k": "limit", "ph": "8"}]},
            {"label": "查询本地文档", "method": "GET", "path": "/v1/knowledge/local-documents/{document_id}",
             "params": [{"k": "document_id", "req": True}]},
            {"label": "查询文档分块", "method": "GET", "path": "/v1/knowledge/local-documents/{document_id}/chunks",
             "params": [{"k": "document_id", "req": True}]},
            {"label": "下载文档", "method": "GET", "path": "/v1/knowledge/local-documents/{document_id}/download",
             "params": [{"k": "document_id", "req": True}], "note": "返回文件流"},
            {"label": "添加同义词条", "method": "POST", "path": "/v1/knowledge/local-terms",
             "body": [{"k": "canonical_term", "req": True}, {"k": "alias_term", "req": True}]},
            {"label": "语义索引（按 domain）", "method": "POST", "path": "/v1/knowledge/local-semantic-index",
             "query": [{"k": "domain", "req": True}, {"k": "batch_size", "ph": "32"}],
             "note": "可选 pgvector；无 body"},
            {"label": "语义检索", "method": "GET", "path": "/v1/knowledge/local-semantic-search",
             "query": [{"k": "q", "req": True}, {"k": "domain", "req": True}, {"k": "limit", "ph": "8"}]},
            {"label": "动机排序 intend", "method": "POST", "path": "/v1/motivation/intend",
             "body": [{"k": "mood"}, {"k": "energy"}, {"k": "money"}, {"k": "weather"},
                      {"k": "interests"}, {"k": "needs"}, {"k": "time_of_day"},
                      {"k": "max_distance_km"}, {"k": "time_budget_min"}], "raw": True,
             "note": "状态维度→排序意愿，供插件生活模拟"},
        ],
    },
]

_CONFIG = {"panels": PANELS, "modules": MODULES}

_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Amo Cognitive Data · 控制面板</title>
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
    background: #ffffff; border-bottom: 1px solid #e4e7ec; padding: 16px 28px;
    display: flex; align-items: baseline; gap: 16px; flex-wrap: wrap;
  }
  header h1 { font-size: 19px; margin: 0; font-weight: 650; }
  header .sub { color: #667085; font-size: 13px; }
  .status { margin-left: auto; font-size: 13px; display: flex; align-items: center; gap: 8px; }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: #98a2b3; display: inline-block; }
  .dot.ok { background: #12b76a; } .dot.bad { background: #f04438; }
  .toolbar {
    display: flex; gap: 10px; align-items: center; margin-bottom: 18px; flex-wrap: wrap;
  }
  .toolbar a, .btn {
    font-size: 13px; text-decoration: none; color: #2f6feb; border: 1px solid #d0d7e2;
    background: #fff; padding: 6px 12px; border-radius: 8px; cursor: pointer;
  }
  .toolbar a:hover, .btn:hover { border-color: #2f6feb; }
  .toolbar input {
    font-size: 13px; border: 1px solid #d0d7e2; border-radius: 8px; padding: 6px 10px;
    background: #fff; color: #17171c; min-width: 220px;
  }
  .toolbar label { font-size: 12.5px; color: #667085; }
  .layout { display: flex; gap: 18px; max-width: 1440px; margin: 0 auto; padding: 20px 28px 60px; }
  nav {
    flex: 0 0 190px; align-self: flex-start; position: sticky; top: 16px;
    background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 10px;
    display: flex; flex-direction: column; gap: 2px;
  }
  nav button {
    text-align: left; font-size: 13px; border: 0; background: transparent; color: #475467;
    padding: 8px 10px; border-radius: 8px; cursor: pointer;
  }
  nav button:hover { background: #f2f4f7; }
  nav button.active { background: #eff4ff; color: #2f6feb; font-weight: 600; }
  .content { flex: 1; min-width: 0; }
  .panel { display: none; flex-direction: column; gap: 14px; }
  .panel.show { display: flex; }
  .panel-head { background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 14px 18px; }
  .panel-head h2 { margin: 0 0 4px; font-size: 16px; font-weight: 640; }
  .panel-head p { margin: 0; font-size: 13px; color: #667085; }
  .op {
    background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 12px 16px;
    display: flex; flex-direction: column; gap: 8px;
  }
  .op .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .op .name { font-size: 13.5px; font-weight: 600; }
  .op .verb {
    font-size: 11px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    padding: 1px 7px; border-radius: 6px; border: 1px solid #d0d7e2; color: #475467; background: #f9fafb;
  }
  .op .verb.GET { color: #175cd3; } .op .verb.POST { color: #12923c; }
  .op .verb.PATCH, .op .verb.PUT { color: #b54708; }
  .op .path { font-size: 11.5px; color: #98a2b3; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .op input, .op textarea {
    font-size: 12.5px; border: 1px solid #d0d7e2; border-radius: 7px; padding: 5px 8px;
    background: #fff; color: #17171c;
  }
  .op input { min-width: 130px; }
  .op textarea { width: 100%; min-height: 54px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .op .run {
    margin-left: auto; font-size: 12.5px; color: #fff; background: #2f6feb; border: 0;
    padding: 6px 14px; border-radius: 8px; cursor: pointer;
  }
  .op .run:hover { background: #255ad0; }
  .op .note { font-size: 12px; color: #98a2b3; }
  .op .out {
    display: none; background: #f9fafb; border: 1px solid #e4e7ec; border-radius: 8px;
    padding: 10px 12px; font-size: 12px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    white-space: pre-wrap; word-break: break-all; max-height: 320px; overflow: auto; margin: 0;
  }
  .op .out.show { display: block; }
  .op .out.err { color: #b42318; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; }
  .card {
    background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 14px 16px;
    display: flex; flex-direction: column; gap: 6px;
  }
  .card h3 { font-size: 14px; margin: 0; font-weight: 640; }
  .card .tag { font-size: 11px; color: #98a2b3; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .card p { font-size: 12.5px; color: #475467; margin: 2px 0 6px; }
  .card a { font-size: 12.5px; color: #2f6feb; text-decoration: none; }
  .card a:hover { text-decoration: underline; }
  code { background: #f2f4f7; padding: 1px 6px; border-radius: 5px; font-size: 12px; }
  .note-block { font-size: 12.5px; color: #667085; border-top: 1px solid #e4e7ec; padding-top: 12px; }
</style>
</head>
<body>
<header>
  <h1>Amo Cognitive Data Platform</h1>
  <span class="sub">全模块操作控制面板 · 查询 / 录入 / 触发 / 检索</span>
  <span class="status"><span class="dot" id="dot"></span><span id="status-text">检测中…</span></span>
</header>
<div class="layout">
  <nav id="nav"></nav>
  <div class="content" id="content"></div>
</div>
<script>
const CONFIG = __CONFIG__;
const $ = (s, el) => (el || document).querySelector(s);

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

function renderOp(panel, idx){
  const op = panel.ops[idx];
  const fields = [];
  for (const p of (op.params || [])) {
    const pre = p.owner ? ' value="' + esc(ownerDefault()) + '"' : '';
    fields.push('<input data-k="__p_' + p.k + '" placeholder="' + esc(p.k) + '"' + pre + '/>');
  }
  for (const q of (op.query || [])) {
    const pre = q.owner ? ' value="' + esc(ownerDefault()) + '"' : '';
    fields.push('<input data-k="' + esc(q.k) + '" placeholder="' + esc(q.k) + (q.ph ? ' · ' + esc(q.ph) : '') + '"' + pre + '/>');
  }
  const hasBody = (op.body || []).length > 0;
  const bodyInputs = (op.body || []).map(f => {
    const pre = f.owner ? ' value="' + esc(ownerDefault()) + '"' : '';
    return '<input data-k="' + esc(f.k) + '" placeholder="' + esc(f.k) + (f.ph ? ' · ' + esc(f.ph) : '') + (f.req ? ' *' : '') + '"' + pre + '/>';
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
    + '<button class="run" onclick="runOp(\'' + panel.id + '\',' + idx + ',this.parentNode.nextElementSibling)">执行</button></div>'
    + rawBlock
    + '<pre class="out"></pre>'
    + '</div>';
}

function renderPanel(panel){
  const ops = panel.ops.map((op, i) => renderOp(panel, i)).join('');
  return '<div class="panel" id="panel-' + panel.id + '">'
    + '<div class="panel-head"><h2>' + esc(panel.name) + '</h2><p>' + esc(panel.blurb) + '</p></div>'
    + ops + '</div>';
}

function renderIndexPanel(){
  return '<div class="panel" id="panel-index">'
    + '<div class="panel-head"><h2>模块索引</h2><p>全部数据平台模块（完整参数与 Try it out 在 /docs）</p></div>'
    + '<div class="grid" id="index-grid"></div>'
    + '<p class="note-block">账本类表（交易 / 健康记录 / 公司记录）为只追加，修改以「对照组」追加在原文之下。'
    + '操作需 Bearer token（工具栏输入，存 localStorage）；owner_entity_id 为全局默认，自动预填。</p>'
    + '</div>';
}

async function loadIndex(){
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

function show(id){
  document.querySelectorAll('.panel').forEach(p => p.classList.toggle('show', p.id === 'panel-' + id));
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('active', b.dataset.id === id));
  if (id === 'index') loadIndex();
}

function render(){
  const nav = $('#nav');
  const content = $('#content');
  nav.innerHTML = CONFIG.panels.map(p =>
    '<button data-id="' + p.id + '" onclick="show(\'' + p.id + '\')">' + esc(p.name) + '</button>'
  ).join('') + '<button data-id="index" onclick="show(\'index\')">模块索引</button>';
  content.innerHTML = CONFIG.panels.map(renderPanel).join('') + renderIndexPanel();
  show(CONFIG.panels[0].id);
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
}

function initToolbar(){
  const tb = document.createElement('div');
  tb.className = 'toolbar';
  tb.innerHTML =
    '<label>Bearer token <input id="token-input" type="password" placeholder="API token（存 localStorage）"/></label>'
    + '<label>owner_entity_id <input id="owner-input" placeholder="UUID，自动预填"/></label>'
    + '<span class="btn" onclick="saveToolbar();checkHealth()">保存并刷新</span>'
    + '<a href="/ui" target="_blank" rel="noopener">旧版 /ui</a>'
    + '<a href="/docs" target="_blank" rel="noopener">Swagger /docs</a>'
    + '<a href="/openapi.json" target="_blank" rel="noopener">OpenAPI</a>';
  $('#content').parentNode.insertBefore(tb, $('#content'));
  $('#token-input').value = token();
  $('#owner-input').value = ownerDefault();
}

initToolbar();
render();
checkHealth();
</script>
</body>
</html>
"""


@router.get("/panel", response_class=HTMLResponse)
async def control_panel() -> str:
    return _PAGE.replace("__CONFIG__", json.dumps(_CONFIG, ensure_ascii=False))