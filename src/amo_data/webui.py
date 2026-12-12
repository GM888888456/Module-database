"""Amo 控制面板 WebUI（V4 用户要求：沿用现有 webUI 样式的全模块可操作控制台）。

路由 ``/panel``：单页应用，左侧模块导航 + 右侧操作面板。2026-12-06 审美升级：
与终端面板同一套 token（中性灰阶 + 玫红强调、白卡片、发丝线、柔影），
深浅主题自动跟随系统并可手动切换；操作配置与交互逻辑保持不变。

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
    ("relations", "关系模块（完整版）", "关系图谱 / 人物档案 / 权限·分组 / 群记忆 / 关系变迁"),
    ("cognitive-writes", "认知写入与修订", "幂等创建、修订对照组、Foundation 提升"),
    ("life-history", "人生史采集", "年龄带 / 期覆盖、日历、检索点"),
    ("life-history-evidence", "证据 intake", "来源、获知渠道、事件/事实链接、来源谱系"),
    ("verification", "确认与争议", "只追加的确认 / 争议 / 驳回历史"),
    ("dynamic-schedules", "动态日程", "数据库驱动、IANA 时区、错过策略"),
    ("async-jobs", "异步任务", "租约、心跳、重试、死信、outbox"),
    ("world-model-and-learning", "世界模型与知识", "画像、来源、概念、主张、解释、学习日志"),
    ("local-knowledge-corpus", "本地知识语料", "文档分块、零外呼词法检索"),
    ("local-semantic-retrieval", "本地语义检索", "可选 pgvector 向量检索"),
    ("domain-finance", "银行 / 金融", "账户、交易（只追加账本）、转账、余额/收支（实时同步）、账单、预算、授信/贷款、对账"),
    ("domain-health", "医院 / 健康", "健康档案、记录（只追加）、预约、用药提醒、体征、就诊历史"),
    ("domain-company", "公司 / 组织", "公司档案、组织单元、公司成员、经营数据、公司记录（只追加）"),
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
        "blurb": "关系图谱 / 人物档案 / 权限·分组 / 群记忆 / 关系变迁（对照 private_companion 关系页）",
        "view": "relations",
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
            {"label": "上下文检索（引擎）", "method": "POST", "path": "/v1/context/retrieve",
             "body": [{"k": "query", "req": True}, {"k": "conversation_id", "ph": "conv-1（时间检索必填）"},
                      {"k": "speaker"}, {"k": "recipient"}, {"k": "time_window", "ph": "last_turns|last_day|last_week"},
                      {"k": "scope_type", "ph": "PRIVATE"},
                      {"k": "domains", "ph": '["FINANCE"]'}, {"k": "limit", "ph": "10"}], "raw": True,
             "note": "Context Retrieval Engine：返回完整历史经历（谁/何时/对谁/说了啥＋前面发生啥＋为何提），原文与模型摘要来源分开（retrieval_mode=context_engine）"},
            {"label": "引擎·识别（步骤①）", "method": "POST", "path": "/v1/context/recognize",
             "body": [{"k": "text", "req": True}, {"k": "recent_speakers", "ph": '["沈心墨"]'},
                      {"k": "max_topics", "ph": "8"}], "raw": True,
             "note": "话题/人物/指代识别（纯逻辑）；known_persons 走原始 JSON"},
            {"label": "引擎·组装（步骤③）", "method": "POST", "path": "/v1/context/assemble",
             "body": [{"k": "budget_tokens", "ph": "2400"}, {"k": "persona_block"}], "raw": True,
             "note": "items 经原始 JSON 传入（ContextItem 形状）；来源保留分节渲染"},
            {"label": "引擎·记忆更新（步骤⑤）", "method": "POST", "path": "/v1/context/update",
             "body": [{"k": "conversation_id", "req": True}, {"k": "turn_index", "req": True},
                      {"k": "content", "req": True}, {"k": "speaker"}, {"k": "recipient"},
                      {"k": "speaker_role", "ph": "user|assistant|system|tool"},
                      {"k": "occurred_at", "ph": "ISO8601，空=现在"}, {"k": "embed", "ph": "true|false"},
                      {"k": "execute", "ph": "false=只产计划不写库"}], "raw": True,
             "note": "原文入库+事件入队+旧摘要失效+关系提炼+向量刷新；summary 字段附挂模型摘要（MODEL_SUMMARY 向量分开存）；重复 turn_index 409"},
            {"label": "提出关系理解记录", "method": "POST", "path": "/v1/relations/records",
             "body": [{"k": "from_entity_id", "req": True}, {"k": "to_entity_id", "req": True},
                      {"k": "interpretation", "req": True}, {"k": "kind", "ph": "CONTEXT|EMOTION_EPISODE"},
                      {"k": "emotion_subject"}, {"k": "sources", "ph": '[{"source_ref":"…"}]'},
                      {"k": "visibility"}], "raw": True,
             "note": "repo 语义：revision=1、PROPOSED、来源必填"},
            {"label": "记录命令（审阅/采用/更正/撤回）", "method": "POST",
             "path": "/v1/relations/records/{record_id}/command",
             "params": [{"k": "record_id", "req": True}],
             "body": [{"k": "action", "req": True, "ph": "review|adopt|revise|retract"},
                      {"k": "expected_revision", "ph": "CAS，冲突 409"},
                      {"k": "interpretation", "ph": "revise 时必填"},
                      {"k": "reason"}, {"k": "source_ref"}], "raw": True},
            {"label": "互动入账（更新边权重）", "method": "POST", "path": "/v1/relations/interactions",
             "body": [{"k": "from_entity_id", "req": True}, {"k": "to_entity_id", "req": True},
                      {"k": "channel", "ph": "PRIVATE|GROUP|SYSTEM"}, {"k": "group_key"},
                      {"k": "excerpt"}, {"k": "weight_delta", "ph": "0.1"},
                      {"k": "source_event_id", "ph": "幂等锚点"}], "raw": True},
            {"label": "关系授权（upsert）", "method": "POST", "path": "/v1/relations/grants",
             "body": [{"k": "grantee_entity_id", "req": True},
                      {"k": "grant_level", "ph": "DEFAULT|INNER|FAMILY|FRIEND|ACQUAINTANCE|STRANGER|CUSTOM"},
                      {"k": "scopes", "ph": '["memory:read","private:chat"]'},
                      {"k": "is_default", "ph": "true|false"}, {"k": "reason"}], "raw": True,
             "note": "一人一条活跃授权 = 唯一事实源；旧授权自动撤回"},
            {"label": "撤回授权", "method": "POST", "path": "/v1/relations/grants/{grant_id}/revoke",
             "params": [{"k": "grant_id", "req": True}], "query": [{"k": "reason"}]},
            {"label": "群记忆陈述入账", "method": "POST", "path": "/v1/relations/group-memory",
             "body": [{"k": "group_key", "req": True}, {"k": "author_entity_id"},
                      {"k": "statement", "req": True}, {"k": "sources", "ph": "[…]"},
                      {"k": "importance", "ph": "50"}], "raw": True},
            {"label": "群记忆命令", "method": "POST",
             "path": "/v1/relations/group-memory/{item_id}/command",
             "params": [{"k": "item_id", "req": True}],
             "body": [{"k": "action", "req": True, "ph": "review|dismiss|retract|flag_safety|clear_safety"},
                      {"k": "reason"}, {"k": "safety_note"}], "raw": True},
        ],
    },
    {
        "id": "finance",
        "name": "银行 · 金融",
        "blurb": "账户/交易（只追加账本，冲销以追加实现）/转账双分录/余额收支（063 起实时同步）/账单/预算（超支预警）/授信贷款全生命周期/对账",
        "custom": "bank",
        "ops": [
            {"label": "查询账户", "method": "GET", "path": "/v1/finance/accounts",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "account_type"},
                       {"k": "status"}, {"k": "limit", "ph": "50"}]},
            {"label": "创建账户", "method": "POST", "path": "/v1/finance/accounts",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "account_name", "req": True},
                      {"k": "institution"}, {"k": "account_type", "ph": "SAVINGS|CHECKING|CREDIT|..."},
                      {"k": "currency", "ph": "CNY"}, {"k": "balance_cents", "ph": "0"},
                      {"k": "status", "ph": "ACTIVE|FROZEN|CLOSED"}, {"k": "opened_on"}], "raw": True},
            {"label": "查询账户详情", "method": "GET", "path": "/v1/finance/accounts/{account_id}",
             "params": [{"k": "account_id"}]},
            {"label": "更新账户（PATCH）", "method": "PATCH", "path": "/v1/finance/accounts/{account_id}",
             "params": [{"k": "account_id"}], "body": [{"k": "status"}, {"k": "balance_cents"},
                      {"k": "institution"}], "raw": True},
            {"label": "查询余额", "method": "GET", "path": "/v1/finance/accounts/{account_id}/balance",
             "params": [{"k": "account_id"}]},
            {"label": "查询交易", "method": "GET", "path": "/v1/finance/transactions",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "account_id"},
                      {"k": "transaction_type"}, {"k": "tag"}, {"k": "time_from"}, {"k": "time_to"},
                      {"k": "limit", "ph": "20"}]},
            {"label": "记一笔交易", "method": "POST", "path": "/v1/finance/transactions",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "account_id", "req": True},
                      {"k": "transaction_type", "req": True, "ph": "INCOME|EXPENSE|TRANSFER|REFUND|PAYMENT|REVERSAL|OTHER|TRANSFER_IN"},
                      {"k": "amount_cents", "req": True}, {"k": "currency", "ph": "CNY"},
                      {"k": "counterparty"}, {"k": "category"}, {"k": "tags", "ph": '["标签1"]'},
                      {"k": "transaction_at"}, {"k": "note"}, {"k": "reverses_transaction_id"}],
             "raw": True},
            {"label": "收支汇总", "method": "GET", "path": "/v1/finance/summary",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "time_from"}, {"k": "time_to"}]},
            {"label": "账单（月/分类/类型）", "method": "GET", "path": "/v1/finance/accounts/{account_id}/statement",
             "params": [{"k": "account_id"}],
             "query": [{"k": "group_by", "ph": "month|category|type"}, {"k": "time_from"}, {"k": "time_to"}]},
            {"label": "转账（双分录）", "method": "POST", "path": "/v1/finance/transfers",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "from_account_id", "req": True},
                      {"k": "to_account_id", "req": True}, {"k": "amount_cents", "req": True},
                      {"k": "currency", "ph": "CNY"}, {"k": "category"}, {"k": "note"},
                      {"k": "tags", "ph": '["标签1"]'}, {"k": "transaction_at"}], "raw": True},
            {"label": "查询预算", "method": "GET", "path": "/v1/finance/budgets",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "period", "ph": "YYYY-MM"},
                      {"k": "status"}]},
            {"label": "创建预算", "method": "POST", "path": "/v1/finance/budgets",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "scope", "ph": "CATEGORY|ACCOUNT|TOTAL"},
                      {"k": "category"}, {"k": "account_id"}, {"k": "period", "req": True, "ph": "YYYY-MM"},
                      {"k": "limit_cents", "req": True}, {"k": "currency", "ph": "CNY"}, {"k": "status"}], "raw": True},
            {"label": "更新预算（PATCH）", "method": "PATCH", "path": "/v1/finance/budgets/{budget_id}",
             "params": [{"k": "budget_id"}], "body": [{"k": "limit_cents"}, {"k": "status"},
                      {"k": "category"}, {"k": "note"}], "raw": True},
            {"label": "查询授信额度", "method": "GET", "path": "/v1/finance/credit-lines",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "borrower_entity_id"},
                       {"k": "status", "ph": "ACTIVE|FROZEN|CLOSED|EXPIRED"}]},
            {"label": "创建授信额度", "method": "POST", "path": "/v1/finance/credit-lines",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "line_name", "req": True},
                      {"k": "borrower_entity_id"}, {"k": "limit_cents", "req": True},
                      {"k": "currency", "ph": "CNY"},
                      {"k": "status", "ph": "ACTIVE|FROZEN|CLOSED|EXPIRED"},
                      {"k": "expires_on", "ph": "YYYY-MM-DD"}, {"k": "note"}], "raw": True},
            {"label": "更新授信额度（PATCH）", "method": "PATCH", "path": "/v1/finance/credit-lines/{line_id}",
             "params": [{"k": "line_id"}], "body": [{"k": "limit_cents"}, {"k": "status"},
                      {"k": "note"}], "raw": True},
            {"label": "查询贷款", "method": "GET", "path": "/v1/finance/loans",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "borrower_entity_id"},
                       {"k": "credit_line_id"}, {"k": "loan_type"},
                       {"k": "status", "ph": "APPLIED|APPROVED|DISBURSED|REPAYING|SETTLED|..."}]},
            {"label": "创建贷款申请", "method": "POST", "path": "/v1/finance/loans",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "loan_name", "req": True},
                      {"k": "loan_type", "ph": "TERM|LINE|RECEIVABLE_PLEDGE|MORTGAGE|FACTORING|OTHER"},
                      {"k": "principal_cents", "req": True}, {"k": "currency", "ph": "CNY"},
                      {"k": "interest_rate_bp", "ph": "500=5%"}, {"k": "term_months"},
                      {"k": "credit_line_id"}, {"k": "disbursement_account_id"},
                      {"k": "repayment_account_id"}, {"k": "collateral_description"},
                      {"k": "pledged_receivables_cents"}, {"k": "note"}], "raw": True},
            {"label": "贷款详情", "method": "GET", "path": "/v1/finance/loans/{loan_id}",
             "params": [{"k": "loan_id"}]},
            {"label": "审批贷款", "method": "POST", "path": "/v1/finance/loans/{loan_id}/approve",
             "params": [{"k": "loan_id"}],
             "body": [{"k": "approved_cents"}, {"k": "interest_rate_bp"}, {"k": "decision_note"}],
             "raw": True, "note": "超授信 409；应收质押未登记质押应收 422"},
            {"label": "拒绝贷款", "method": "POST", "path": "/v1/finance/loans/{loan_id}/reject",
             "params": [{"k": "loan_id"}], "body": [{"k": "decision_note"}], "raw": True},
            {"label": "放款", "method": "POST", "path": "/v1/finance/loans/{loan_id}/disburse",
             "params": [{"k": "loan_id"}],
             "note": "占用授信 + LOAN_DISBURSE 放款出账（设了放款账户时）；币种与贷款不符 422"},
            {"label": "还款", "method": "POST", "path": "/v1/finance/loans/{loan_id}/repay",
             "params": [{"k": "loan_id"}],
             "body": [{"k": "amount_cents", "req": True}, {"k": "principal_cents"},
                      {"k": "interest_cents"}, {"k": "note"}, {"k": "transaction_at"}],
             "raw": True, "note": "先息后本自动分摊；按归还本金释放授信；LOAN_REPAYMENT 入账"},
            {"label": "贷款计息", "method": "POST", "path": "/v1/finance/loans/{loan_id}/accrue",
             "params": [{"k": "loan_id"}],
             "note": "未结本金 simple interest（365 天年、bp/10000）累入未结利息；不产生现金流"},
            {"label": "结清 / 核销贷款", "method": "POST", "path": "/v1/finance/loans/{loan_id}/settle",
             "params": [{"k": "loan_id"}],
             "body": [{"k": "write_off", "ph": "false=SETTLED true=WRITTEN_OFF"}, {"k": "note"}],
             "raw": True, "note": "剩余授信占用全部释放"},
            {"label": "标记贷款违约", "method": "POST", "path": "/v1/finance/loans/{loan_id}/default",
             "params": [{"k": "loan_id"}]},
            {"label": "对账报告", "method": "GET", "path": "/v1/finance/reconciliation",
             "query": [{"k": "owner_entity_id", "owner": True}],
             "note": "账实核对：存储余额 vs 账本净额、转账双腿平衡、贷款/授信完整性"},
        ],
    },
    {
        "id": "hospital",
        "name": "医院 · 健康",
        "blurb": "健康档案 / 记录 / 预约 / 用药提醒 / 体征 / 就诊历史 —— 全链路控制台",
        "custom": "hospital",
        "ops": [
            {"label": "模块总览（聚合）", "method": "GET", "path": "/v1/health/summary",
             "query": [{"k": "owner_entity_id", "owner": True}],
             "note": "一次拉取计数 + 待诊预约 + 在用药物 + 最近就诊 + 最新体征"},
            {"label": "查询健康记录", "method": "GET", "path": "/v1/health/records",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "record_type"},
                       {"k": "visibility"}, {"k": "limit", "ph": "50"}]},
            {"label": "录入健康记录", "method": "POST", "path": "/v1/health/records",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "record_type", "req": True},
                      {"k": "title", "req": True}, {"k": "description"}, {"k": "institution"},
                      {"k": "department"}, {"k": "recorded_on"}, {"k": "occurred_on"},
                      {"k": "visibility", "ph": "PRIVATE"}, {"k": "verification"}], "raw": True},
            {"label": "查询记录详情", "method": "GET", "path": "/v1/health/records/{record_id}",
             "params": [{"k": "record_id"}]},
            {"label": "查询预约", "method": "GET", "path": "/v1/health/appointments",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}, {"k": "limit", "ph": "50"}]},
            {"label": "创建预约", "method": "POST", "path": "/v1/health/appointments",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True},
                      {"k": "appointment_at", "req": True, "ph": "带时区 ISO 时间"}, {"k": "department"},
                      {"k": "doctor"}, {"k": "institution"}, {"k": "status"}, {"k": "note"}], "raw": True},
            {"label": "改期 / 改状态（PATCH）", "method": "PATCH", "path": "/v1/health/appointments/{appointment_id}",
             "params": [{"k": "appointment_id"}],
             "body": [{"k": "appointment_at", "ph": "带时区 ISO"}, {"k": "department"},
                      {"k": "doctor"}, {"k": "institution"}, {"k": "status"}, {"k": "note"}], "raw": True},
            {"label": "查询用药", "method": "GET", "path": "/v1/health/medications",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}]},
            {"label": "登记用药", "method": "POST", "path": "/v1/health/medications",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "name", "req": True},
                      {"k": "dosage"}, {"k": "frequency", "ph": "QD|BID|TID|每日一次…"}, {"k": "route"},
                      {"k": "started_on"}, {"k": "ended_on"}, {"k": "status"}], "raw": True},
            {"label": "更新用药（PATCH）", "method": "PATCH", "path": "/v1/health/medications/{medication_id}",
             "params": [{"k": "medication_id"}], "body": [{"k": "status"}], "raw": True},
            {"label": "用药提醒（排期 + 今日服药）", "method": "GET", "path": "/v1/health/medications/reminders",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status", "ph": "ACTIVE"}]},
            {"label": "记一笔服药", "method": "POST", "path": "/v1/health/medications/{medication_id}/doses",
             "params": [{"k": "medication_id", "req": True}],
             "body": [{"k": "scheduled_for"}, {"k": "taken_at"}, {"k": "outcome", "ph": "TAKEN|SKIPPED|MISSED|LATE"},
                      {"k": "note"}], "raw": True},
            {"label": "查询服药记录", "method": "GET", "path": "/v1/health/doses",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "medication_id"}, {"k": "limit", "ph": "50"}]},
            {"label": "查询健康档案", "method": "GET", "path": "/v1/health/profile/{owner_entity_id}",
             "params": [{"k": "owner_entity_id", "owner": True}]},
            {"label": "保存健康档案（PUT upsert）", "method": "PUT", "path": "/v1/health/profile",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "blood_type"},
                      {"k": "chronic_conditions", "ph": '["慢性病1"]'}, {"k": "known_allergies", "ph": '["过敏1"]'},
                      {"k": "primary_institution"}, {"k": "primary_doctor"},
                      {"k": "emergency_contact_name"}, {"k": "emergency_contact_phone"}, {"k": "notes"}],
             "raw": True},
            {"label": "记体征", "method": "POST", "path": "/v1/health/vitals",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True},
                      {"k": "metric", "req": True, "ph": "TEMPERATURE|HEART_RATE|BLOOD_PRESSURE…"},
                      {"k": "value"}, {"k": "secondary_value", "ph": "舒张压（血压必填）"},
                      {"k": "unit"}, {"k": "measured_on"}, {"k": "note"}], "raw": True},
            {"label": "查体征", "method": "GET", "path": "/v1/health/vitals",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "metric"}, {"k": "limit", "ph": "50"}]},
            {"label": "登记就诊", "method": "POST", "path": "/v1/health/visits",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "visited_on"},
                      {"k": "institution"}, {"k": "department"}, {"k": "doctor"}, {"k": "complaint"},
                      {"k": "diagnosis"}, {"k": "treatment_plan"},
                      {"k": "medicines", "ph": '[{"name":"…","dosage":"…"}]'},
                      {"k": "total_cost_cents", "ph": "0"}, {"k": "reimbursed_cents", "ph": "0"},
                      {"k": "self_pay_cents", "ph": "0"}, {"k": "note"}], "raw": True},
            {"label": "查询就诊历史", "method": "GET", "path": "/v1/health/visits",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "institution"},
                       {"k": "date_from"}, {"k": "date_to"}, {"k": "limit", "ph": "50"}]},
            {"label": "更新就诊（PATCH）", "method": "PATCH", "path": "/v1/health/visits/{visit_id}",
             "params": [{"k": "visit_id", "req": True}], "raw": True},
            {"label": "查询就诊详情", "method": "GET", "path": "/v1/health/visits/{visit_id}",
             "params": [{"k": "visit_id", "req": True}]},
            {"label": "病情分级评估", "method": "POST", "path": "/v1/health/conditions/assess",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "condition", "req": True},
                      {"k": "current_severity", "req": True, "ph": "MILD|MODERATE|SEVERE|CRITICAL"},
                      {"k": "proposed_severity", "req": True}, {"k": "institution"},
                      {"k": "department"}, {"k": "note"}], "raw": True,
             "note": "恶化仅相邻档；跳档 409；落 FOLLOWUP 账本"},
            {"label": "药费估算", "method": "POST", "path": "/v1/health/medications/cost-estimates",
             "body": [{"k": "medication_id"}, {"k": "frequency"}, {"k": "price_per_dose_cents", "req": True},
                      {"k": "days", "req": True, "ph": "14"}]},
            {"label": "医保报销测算", "method": "POST", "path": "/v1/health/insurance/assess",
             "body": [{"k": "total_cost_cents", "req": True}, {"k": "coverage_ratio", "req": True, "ph": "0.7"},
                      {"k": "deductible_cents", "ph": "0"}, {"k": "cap_cents"}, {"k": "used_cap_cents", "ph": "0"}]},
            # --- 062 运营式 ---
            {"label": "分诊", "method": "POST", "path": "/v1/health/visits/{visit_id}/triage",
             "params": [{"k": "visit_id", "req": True}], "body": [{"k": "note"}],
             "note": "REGISTERED→TRIAGED；非法跳段 409"},
            {"label": "就诊", "method": "POST", "path": "/v1/health/visits/{visit_id}/consult",
             "params": [{"k": "visit_id", "req": True}],
             "body": [{"k": "complaint"}, {"k": "diagnosis"}, {"k": "treatment_plan"}]},
            {"label": "开方", "method": "POST", "path": "/v1/health/visits/{visit_id}/prescribe",
             "params": [{"k": "visit_id", "req": True}],
             "body": [{"k": "diagnosis"}, {"k": "treatment_plan"}, {"k": "note"},
                      {"k": "items", "ph": '[{"name":"奥美拉唑","dosage":"20mg","frequency":"每日一次","quantity":14}]'}],
             "raw": True, "note": "IN_CONSULT→PRESCRIBED；items 必填"},
            {"label": "取药（药房）", "method": "POST", "path": "/v1/health/visits/{visit_id}/dispense",
             "params": [{"k": "visit_id", "req": True}],
             "note": "PRESCRIBED→DISPENSED；明细落成在用药物（source_ref=prescription:<id>）"},
            {"label": "安排复查", "method": "POST", "path": "/v1/health/visits/{visit_id}/followup",
             "params": [{"k": "visit_id", "req": True}], "body": [{"k": "followup_on"}, {"k": "note"}]},
            {"label": "关闭就诊", "method": "POST", "path": "/v1/health/visits/{visit_id}/close",
             "params": [{"k": "visit_id", "req": True}]},
            {"label": "就医链时间线", "method": "GET", "path": "/v1/health/visits/{visit_id}/journey",
             "params": [{"k": "visit_id", "req": True}], "note": "就诊单＋处方明细＋审计时间线"},
            {"label": "处方列表", "method": "GET", "path": "/v1/health/prescriptions",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}]},
            {"label": "作废处方", "method": "POST", "path": "/v1/health/prescriptions/{prescription_id}/cancel",
             "params": [{"k": "prescription_id", "req": True}]},
            {"label": "体征预警", "method": "GET", "path": "/v1/health/vitals/alerts",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "days", "ph": "7"}]},
            {"label": "服药依从性", "method": "GET", "path": "/v1/health/medications/adherence",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status", "ph": "ACTIVE"},
                       {"k": "days", "ph": "30"}]},
            {"label": "医生档案摘要", "method": "GET", "path": "/v1/health/profile/{owner_entity_id}/clinical-summary",
             "params": [{"k": "owner_entity_id", "owner": True}],
             "note": "过敏/慢性病/近诊/在用药物/体征预警/待诊预约 一次拉全"},
        ],
    },
    {
        "id": "company",
        "name": "公司 · 市场",
        "blurb": "公司档案 / 组织单元 / 公司成员 / 经营数据 / 市场记录（只追加）",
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
                      {"k": "description"}, {"k": "recorded_on"}, {"k": "amount"},
                      {"k": "currency", "ph": "CNY"}], "raw": True},
            {"label": "查询记录详情", "method": "GET", "path": "/v1/company/records/{record_id}",
             "params": [{"k": "record_id"}]},
            {"label": "公司档案（GET）", "method": "GET", "path": "/v1/company/profile",
             "query": [{"k": "owner_entity_id", "owner": True, "req": True}],
             "note": "迁移 059；无档案返回 404"},
            {"label": "公司档案 upsert（POST）", "method": "POST", "path": "/v1/company/profile",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "company_name", "req": True},
                      {"k": "industry"}, {"k": "scale"}, {"k": "headcount"}, {"k": "status"},
                      {"k": "founded_on"}, {"k": "hq"}, {"k": "description"}], "raw": True},
            {"label": "更新档案（PATCH）", "method": "PATCH", "path": "/v1/company/profile/{profile_id}",
             "params": [{"k": "profile_id"}], "raw": True},
            {"label": "查询公司成员", "method": "GET", "path": "/v1/company/members",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "unit_id"}, {"k": "role"},
                       {"k": "status", "ph": "ACTIVE|INACTIVE|LEFT"}]},
            {"label": "添加成员", "method": "POST", "path": "/v1/company/members",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "name", "req": True},
                      {"k": "role"}, {"k": "unit_id"}, {"k": "person_entity_id"}, {"k": "status"},
                      {"k": "joined_on"}, {"k": "note"}], "raw": True},
            {"label": "更新成员（PATCH）", "method": "PATCH", "path": "/v1/company/members/{member_id}",
             "params": [{"k": "member_id"}], "body": [{"k": "role"}, {"k": "status"}, {"k": "unit_id"}],
             "raw": True, "note": "移除成员 = status LEFT"},
            {"label": "删除成员（DELETE）", "method": "DELETE", "path": "/v1/company/members/{member_id}",
             "params": [{"k": "member_id"}], "note": "owner 受控运维；runtime 角色无 DELETE 授权"},
            {"label": "查询经营数据", "method": "GET", "path": "/v1/company/financials",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "unit_id"},
                       {"k": "period_from", "ph": "2026-01"}, {"k": "period_to", "ph": "2026-12"}]},
            {"label": "录入经营数据", "method": "POST", "path": "/v1/company/financials",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "period", "req": True,
                      "ph": "YYYY-MM"}, {"k": "revenue", "ph": "0"}, {"k": "cost", "ph": "0"},
                      {"k": "currency", "ph": "CNY"}, {"k": "unit_id"}, {"k": "note"}], "raw": True},
            {"label": "经营汇总 summary", "method": "GET", "path": "/v1/company/financials/summary",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "unit_id"}],
             "note": "每期最新一行为准（只追加更正语义）"},
            {"label": "市场聚合 market-summary", "method": "GET", "path": "/v1/company/market-summary",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "unit_id"}]},
            {"label": "公司总览 overview", "method": "GET", "path": "/v1/company/overview",
             "query": [{"k": "owner_entity_id", "owner": True}], "note": "面板一次拉全（档案/计数/财务/最近活动）"},
            # —— 062 运营层：经营决策流 / 市场链 / 现金流 / 应付 / 融资 / 文化 ——
            {"label": "立项 deal", "method": "POST", "path": "/v1/company/deals",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "title", "req": True},
                      {"k": "amount"}, {"k": "customer_id"}, {"k": "unit_id"}, {"k": "note"}], "raw": True},
            {"label": "查询 deals", "method": "GET", "path": "/v1/company/deals",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status", "ph": "DRAFT|APPROVED|IN_PROGRESS|DELIVERED|COLLECTED|CLOSED"},
                       {"k": "customer_id"}, {"k": "unit_id"}]},
            {"label": "deal 详情", "method": "GET", "path": "/v1/company/deals/{deal_id}",
             "params": [{"k": "deal_id", "req": True}]},
            {"label": "deal 接单/批预算", "method": "POST", "path": "/v1/company/deals/{deal_id}/decide",
             "params": [{"k": "deal_id", "req": True}],
             "body": [{"k": "decision", "req": True, "ph": "APPROVE|REJECT"}, {"k": "note"},
                      {"k": "decided_by", "ph": "总裁"}], "raw": True},
            {"label": "deal 开工/交付/回款/取消/结案", "method": "POST", "path": "/v1/company/deals/{deal_id}/start",
             "params": [{"k": "deal_id", "req": True}],
             "note": "把路径尾段换成 start|deliver|collect|cancel|close；回款=真实现金流入"},
            {"label": "添加客户", "method": "POST", "path": "/v1/company/customers",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "name", "req": True},
                      {"k": "sector"}, {"k": "contact"}, {"k": "note"}], "raw": True},
            {"label": "查询客户", "method": "GET", "path": "/v1/company/customers",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}]},
            {"label": "更新客户（PATCH）", "method": "PATCH", "path": "/v1/company/customers/{customer_id}",
             "params": [{"k": "customer_id"}], "raw": True},
            {"label": "签合同", "method": "POST", "path": "/v1/company/contracts",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "customer_id", "req": True},
                      {"k": "title", "req": True}, {"k": "amount"}, {"k": "deal_id"}], "raw": True},
            {"label": "查询合同", "method": "GET", "path": "/v1/company/contracts",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "customer_id"},
                       {"k": "status", "ph": "DRAFT|SIGNED|FULFILLED|PAID"}]},
            {"label": "合同状态机（PATCH）", "method": "PATCH", "path": "/v1/company/contracts/{contract_id}",
             "params": [{"k": "contract_id"}], "body": [{"k": "status", "req": True,
                      "ph": "DRAFT→SIGNED→FULFILLED→PAID"}], "raw": True},
            {"label": "开发票", "method": "POST", "path": "/v1/company/invoices",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "amount", "req": True},
                      {"k": "contract_id"}, {"k": "note"}], "raw": True},
            {"label": "查询发票", "method": "GET", "path": "/v1/company/invoices",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "contract_id"},
                       {"k": "status", "ph": "ISSUED|PAID|VOID"}]},
            {"label": "发票状态（PATCH）", "method": "PATCH", "path": "/v1/company/invoices/{invoice_id}",
             "params": [{"k": "invoice_id"}], "body": [{"k": "status", "ph": "PAID|VOID"}], "raw": True},
            {"label": "收回款（真实现金流入）", "method": "POST", "path": "/v1/company/payments",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "amount", "req": True},
                      {"k": "contract_id"}, {"k": "invoice_id"}, {"k": "received_on"}, {"k": "note"}],
             "raw": True, "note": "自动核销发票/合同 + COLLECTION 现金流"},
            {"label": "查询回款", "method": "GET", "path": "/v1/company/payments",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "contract_id"}]},
            {"label": "现金流总览 cash", "method": "GET", "path": "/v1/company/cash",
             "query": [{"k": "owner_entity_id", "owner": True}],
             "note": "余额/应收/负债/应付/在还融资/最近流水"},
            {"label": "记支出（真扣）", "method": "POST", "path": "/v1/company/ops/expense",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "amount", "req": True},
                      {"k": "note"}, {"k": "unit_id"}], "raw": True},
            {"label": "发薪（真扣）", "method": "POST", "path": "/v1/company/ops/payroll",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "amount",
                      "ph": "留空=在职成员薪资合计"}, {"k": "month"}], "raw": True},
            {"label": "日结 close-day", "method": "POST", "path": "/v1/company/ops/close-day",
             "query": [{"k": "owner_entity_id", "owner": True}],
             "note": "当日进出/流转/应收/负债汇总 + 审计"},
            {"label": "挂应付", "method": "POST", "path": "/v1/company/payables",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "vendor", "req": True},
                      {"k": "amount"}, {"k": "due_on"}, {"k": "note"}], "raw": True},
            {"label": "查询应付", "method": "GET", "path": "/v1/company/payables",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}]},
            {"label": "付应付（真扣）", "method": "POST", "path": "/v1/company/payables/{payable_id}/pay",
             "params": [{"k": "payable_id", "req": True}]},
            {"label": "融资/应收质押放款", "method": "POST", "path": "/v1/company/financings",
             "body": [{"k": "owner_entity_id", "owner": True, "req": True}, {"k": "principal", "req": True},
                      {"k": "kind", "ph": "PLEDGE_LOAN|CREDIT_LOAN"}, {"k": "lender"},
                      {"k": "deal_id", "ph": "质押=已交付 deal"}], "raw": True},
            {"label": "查询融资", "method": "GET", "path": "/v1/company/financings",
             "query": [{"k": "owner_entity_id", "owner": True}, {"k": "status"}]},
            {"label": "融资还款（真扣）", "method": "POST", "path": "/v1/company/financings/{financing_id}/repay",
             "params": [{"k": "financing_id", "req": True}],
             "body": [{"k": "amount", "req": True}], "raw": True},
            {"label": "市场一页拉全 market", "method": "GET", "path": "/v1/company/market",
             "query": [{"k": "owner_entity_id", "owner": True}], "note": "客户+合同+发票+回款"},
            {"label": "组织汇报链 org", "method": "GET", "path": "/v1/company/org",
             "query": [{"k": "owner_entity_id", "owner": True}], "note": "单元树+成员（汇报链/薪资）"},
            {"label": "企业文化 culture", "method": "GET", "path": "/v1/company/culture",
             "query": [{"k": "owner_entity_id", "owner": True}], "note": "口号/支柱/使命愿景价值观/内部精神"},
            {"label": "修订企业文化", "method": "POST", "path": "/v1/company/culture",
             "body": [{"k": "section", "req": True, "ph": "brand|pillars|mission…"},
                      {"k": "title", "req": True}, {"k": "content", "ph": "{}"}, {"k": "sort"}], "raw": True},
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
  /* ============================================================
     Amo 控制面板 · V2 视觉系统（2026-12-07 白色 seamless 重做）
     参照陪伴小屋 pages/ 的 tokens.css + shell.css + home.css 语汇：
     - --t-* 单一令牌源：模块注入样式（bk-*/cmy-*）经桥接别名接入；
     - 默认白色 seamless：卡片透明同底色、发丝线分区、无浮起阴影；
     - 暗色仅手动切换（localStorage 记忆），不再自动跟随系统；
     - #homeShell 栅格：左栏分组导航（图标＋ops 计数＋折叠＋移动抽屉）
       ＋ 首页总览（hero＋实时 stat 格＋12 模块直达卡）＋下方面板；
     - panelHead v2：渐变图标＋eyebrow＋meta 芯片；
     - master-detail（左清单右表单）、form-field、KPI 格；
     - confirmation-dialog（<dialog> 主题化＋danger）；
     - page-motion 渐显＋reduced-motion 降级。
     ============================================================ */
  :root {
    color-scheme: light;
    /* ---- 画布与表面：白色 seamless，表面与画布同底色 ---- */
    --t-canvas: #ffffff;
    --t-surface: #ffffff;
    --t-surface-soft: #fafafa;
    --t-surface-raised: #ffffff;
    --t-surface-sunken: #f6f6f7;
    --t-veil: rgba(255, 255, 255, .78);
    /* ---- 发丝线：分区靠线，不靠阴影 ---- */
    --t-line: #ececee;
    --t-line-firm: #d9d9de;
    /* ---- 文字 ---- */
    --t-text: #1d1b23;
    --t-text-strong: #131118;
    --t-text-soft: #56525f;
    --t-text-faint: #8b8794;
    --t-text-invert: #ffffff;
    /* ---- 强调（玫红）---- */
    --t-accent: #d5478f;
    --t-accent-hover: #c23d81;
    --t-accent-quiet: rgba(213, 71, 143, .07);
    --t-accent-ink: #b03a77;
    --accent-ring: rgba(213, 71, 143, .22);
    /* ---- 语义 ---- */
    --t-ok: #17966b;
    --t-ok-quiet: rgba(23, 150, 107, .09);
    --t-ok-ink: #147a58;
    --t-risk: #e5484d;
    --t-risk-quiet: rgba(229, 72, 77, .08);
    --t-risk-ink: #c93a3f;
    --t-warn: #a16207;
    --t-warn-quiet: rgba(161, 98, 7, .09);
    --t-warn-ink: #8a5406;
    --t-info: #3d5fc4;
    --t-info-quiet: rgba(61, 95, 196, .08);
    --t-info-ink: #34509f;
    --t-focus: #c23d81;
    /* seamless：默认无浮起阴影；阴影令牌只留给浮层（模态/toast） */
    --t-shadow: none;
    --t-shadow-lift: none;
    --t-shadow-deep: 0 2px 8px rgba(28, 24, 44, .08), 0 24px 64px rgba(28, 24, 44, .16);
    --ring: 0 0 0 3px var(--accent-ring);
    --scrim: rgba(24, 20, 32, .40);
    /* ---- 字体 ---- */
    --mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue",
            "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    /* ---- 间距 / 圆角 / 字号（抄陪伴小屋 tokens.css 的尺度）---- */
    --sp-1: 4px; --sp-2: 8px; --sp-3: 12px; --sp-4: 16px;
    --sp-5: 22px; --sp-6: 30px; --sp-7: 40px; --sp-8: 54px;
    --r-xs: 6px; --r-sm: 9px; --r-md: 12px; --r-lg: 16px; --r-pill: 999px;
    --fs-micro: 11px; --fs-tiny: 12px; --fs-body: 13px; --fs-lead: 14.5px;
    --fs-title: 16px; --fs-head: 20px; --fs-display: 26px; --fs-hero: 34px;
    /* ---- 动效 ---- */
    --dur-fast: .16s; --dur: .24s; --dur-slow: .4s; --dur-theme: .3s;
    --ease-out: cubic-bezier(.22, 1, .36, 1);
    --ease-std: cubic-bezier(.22, .72, .24, 1);
    /* ---- 外壳尺寸 ---- */
    --shell-rail: 236px;
    --shell-rail-collapsed: 64px;
    --main-pad: 26px;
    /* ============================================================
       桥接别名：银行 bk-* / 公司 cmy-* 注入样式引用的旧变量名
       全部接到 --t-* 令牌上——漏定义会让 var() 失效成透明/继承色，
       这里一次性接齐，模块样式即随主题走。
       seamless：--card 透明同底色；--shadow-sm/md 无阴影（浮层 lg 除外）。
       ============================================================ */
    --card: transparent;
    --card-2: var(--t-surface-soft);
    --line: var(--t-line);
    --line-strong: var(--t-line-firm);
    --muted: var(--t-text-faint);
    --text: var(--t-text);
    --text-2: var(--t-text-soft);
    --bg: var(--t-canvas);
    --accent: var(--t-accent);
    --accent-hi: var(--t-accent-hover);
    --accent-soft: var(--t-accent-quiet);
    --accent-ring: var(--accent-ring);
    --ring: 0 0 0 3px var(--accent-ring);
    --ok: var(--t-ok); --ok-soft: var(--t-ok-quiet);
    --warn: var(--t-warn); --warn-soft: var(--t-warn-quiet);
    --danger: var(--t-risk); --danger-soft: var(--t-risk-quiet);
    --info: var(--t-info); --info-soft: var(--t-info-quiet);
    --shadow-sm: none;
    --shadow-md: none;
    --shadow-lg: var(--t-shadow-deep);
  }
  /* ---- 暗色：仅手动切换（data-theme="dark"），不自动跟随系统 ---- */
  :root[data-theme="dark"] {
    color-scheme: dark;
    --t-canvas: #141318;
    --t-surface: #1c1b22;
    --t-surface-soft: #232229;
    --t-surface-raised: #26252e;
    --t-surface-sunken: #191820;
    --t-veil: rgba(20, 19, 24, .8);
    --t-line: #2a2932;
    --t-line-firm: #3b3a46;
    --t-text: #eceaf3;
    --t-text-strong: #f6f5fa;
    --t-text-soft: #b4afc2;
    --t-text-faint: #8b8698;
    --t-text-invert: #17161d;
    --t-accent: #ee6fae;
    --t-accent-hover: #f28cc0;
    --t-accent-quiet: rgba(238, 111, 174, .11);
    --t-accent-ink: #f0a3c9;
    --accent-ring: rgba(238, 111, 174, .26);
    --t-ok: #35c08b;
    --t-ok-quiet: rgba(53, 192, 139, .12);
    --t-ok-ink: #6fd3ab;
    --t-risk: #f0656a;
    --t-risk-quiet: rgba(240, 101, 106, .12);
    --t-risk-ink: #f2938f;
    --t-warn: #d9a441;
    --t-warn-quiet: rgba(217, 164, 65, .12);
    --t-warn-ink: #e2bc74;
    --t-info: #7d97e8;
    --t-info-quiet: rgba(125, 151, 232, .13);
    --t-info-ink: #a3b5ee;
    --t-focus: #ee6fae;
    /* 暗色下保留一点深度，浮层依旧最重 */
    --t-shadow: 0 1px 2px rgba(0, 0, 0, .3);
    --t-shadow-lift: 0 1px 2px rgba(0, 0, 0, .26), 0 6px 18px rgba(0, 0, 0, .3);
    --t-shadow-deep: 0 2px 8px rgba(0, 0, 0, .4), 0 24px 64px rgba(0, 0, 0, .55);
    --scrim: rgba(8, 7, 12, .62);
    --card: transparent;
    --card-2: var(--t-surface-soft);
    --line: var(--t-line);
    --line-strong: var(--t-line-firm);
    --muted: var(--t-text-faint);
    --text: var(--t-text);
    --text-2: var(--t-text-soft);
    --bg: var(--t-canvas);
    --accent: var(--t-accent);
    --accent-hi: var(--t-accent-hover);
    --accent-soft: var(--t-accent-quiet);
    --ok: var(--t-ok); --ok-soft: var(--t-ok-quiet);
    --warn: var(--t-warn); --warn-soft: var(--t-warn-quiet);
    --danger: var(--t-risk); --danger-soft: var(--t-risk-quiet);
    --info: var(--t-info); --info-soft: var(--t-info-quiet);
    --shadow-sm: none;
    --shadow-md: 0 1px 2px rgba(0, 0, 0, .28);
    --shadow-lg: var(--t-shadow-deep);
  }

  * { box-sizing: border-box; }
  html { background: var(--t-canvas); }
  body {
    margin: 0; background: var(--t-canvas); color: var(--t-text);
    font-family: var(--sans);
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
    line-height: 1.55;
    font-size: var(--fs-body);
  }
  ::selection { background: var(--t-accent-quiet); }
  ::-webkit-scrollbar { width: 8px; height: 8px; }
  ::-webkit-scrollbar-thumb { background: var(--t-line-firm); border-radius: 99px; }
  ::-webkit-scrollbar-track { background: transparent; }
  :focus-visible { outline: 2px solid var(--t-focus); outline-offset: 2px; }
  a { color: var(--t-accent); }
  code { background: var(--t-surface-soft); border: 1px solid var(--t-line); padding: 1px 6px; border-radius: 5px;
    font-size: var(--fs-tiny); font-family: var(--mono); }

  /* ============================================================
     #homeShell 外壳栅格：左栏 ＋ 主区
     ============================================================ */
  #homeShell {
    display: grid;
    grid-template-columns: var(--shell-rail) minmax(0, 1fr);
    grid-template-areas: "rail main";
    min-height: 100dvh;
    background: var(--t-canvas);
    transition: grid-template-columns var(--dur) var(--ease-std);
  }
  #homeShell.rail-collapsed { --shell-rail: var(--shell-rail-collapsed); }

  /* ---- 左栏 ---- */
  .rail {
    grid-area: rail;
    position: sticky; top: 0;
    align-self: start;
    height: 100dvh;
    display: flex; flex-direction: column;
    background: var(--t-surface);
    border-right: 1px solid var(--t-line);
    overflow: hidden;
    z-index: 30;
  }
  .rail-head {
    display: flex; align-items: center; gap: var(--sp-2);
    padding: var(--sp-4) var(--sp-3) var(--sp-3);
    border-bottom: 1px solid var(--t-line);
    flex: none;
  }
  .rail-brand {
    display: flex; align-items: center; gap: 10px;
    min-width: 0; text-decoration: none; color: var(--t-text);
  }
  .rail-brand .mark {
    flex: none; width: 30px; height: 30px; border-radius: 9px;
    display: grid; place-items: center; color: #fff;
    background: linear-gradient(135deg, #e0619e 0%, #d5478f 55%, #a83a72 100%);
  }
  .rail-brand .mark svg { width: 16px; height: 16px; }
  .rail-brand .nm { min-width: 0; }
  .rail-brand .nm strong { display: block; font-size: var(--fs-body); font-weight: 650; line-height: 1.3;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .rail-brand .nm small { display: block; font-size: var(--fs-micro); color: var(--t-text-faint); line-height: 1.4;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .rail-collapse {
    margin-left: auto; flex: none;
    width: 26px; height: 26px; padding: 0;
    display: grid; place-items: center;
    border: 1px solid var(--t-line); border-radius: var(--r-xs);
    background: transparent; color: var(--t-text-faint); cursor: pointer;
    transition: background var(--dur-fast) var(--ease-std), color var(--dur-fast);
  }
  .rail-collapse:hover { background: var(--t-surface-soft); color: var(--t-text); }
  .rail-collapse svg { width: 13px; height: 13px; transition: transform var(--dur) var(--ease-std); }
  #homeShell.rail-collapsed .rail-collapse svg { transform: rotate(180deg); }
  .rail-close { display: none; }

  .rail-scroll {
    flex: 1 1 auto; min-height: 0;
    overflow-y: auto; overscroll-behavior: contain;
    padding: var(--sp-3) var(--sp-2) var(--sp-4);
    display: flex; flex-direction: column; gap: 2px;
  }
  .nav-group { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
  .nav-group + .nav-group { border-top: 1px solid var(--t-line); margin-top: var(--sp-3); padding-top: var(--sp-3); }
  .nav-title {
    font-size: var(--fs-micro); font-weight: 650; letter-spacing: .1em; text-transform: uppercase;
    color: var(--t-text-faint); padding: 0 var(--sp-2) var(--sp-1);
    white-space: nowrap; overflow: hidden;
  }
  .rail button.nav-item, .rail a.nav-item {
    display: flex; align-items: center; gap: 10px;
    width: 100%; min-height: 34px;
    padding: var(--sp-2);
    border: 0; border-radius: var(--r-sm);
    background: transparent; color: var(--t-text-soft);
    font: inherit; font-size: var(--fs-body); font-weight: 500;
    text-align: left; text-decoration: none; cursor: pointer;
    transition: background var(--dur-fast) var(--ease-std), color var(--dur-fast) var(--ease-std);
  }
  .rail button.nav-item:hover, .rail a.nav-item:hover { background: var(--t-surface-soft); color: var(--t-text); }
  .rail button.nav-item.active {
    background: var(--t-accent-quiet); color: var(--t-accent-ink); font-weight: 650;
    box-shadow: inset 2.5px 0 0 var(--t-accent);
  }
  .nav-item .nico {
    flex: none; width: 17px; height: 17px; display: grid; place-items: center;
    color: var(--t-text-faint);
    transition: color var(--dur-fast);
  }
  .nav-item .nico svg { width: 15px; height: 15px; }
  .nav-item.active .nico { color: var(--t-accent); }
  .nav-item .nlabel { flex: 1 1 auto; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .nav-item .ncount {
    flex: none; font-size: var(--fs-micro); font-family: var(--mono);
    color: var(--t-text-faint); background: var(--t-surface-soft);
    border: 1px solid var(--t-line); border-radius: var(--r-pill);
    padding: 0 6px; line-height: 1.5; font-variant-numeric: tabular-nums;
  }
  .nav-item.active .ncount { color: var(--t-accent-ink); border-color: var(--accent-ring); background: transparent; }
  /* 折叠态：只留图标条 */
  #homeShell.rail-collapsed .rail-brand .nm,
  #homeShell.rail-collapsed .nav-title,
  #homeShell.rail-collapsed .nav-item .nlabel,
  #homeShell.rail-collapsed .nav-item .ncount,
  #homeShell.rail-collapsed .rail-foot .rf-label,
  #homeShell.rail-collapsed .rail-foot .rail-links { display: none; }
  #homeShell.rail-collapsed .rail-head { justify-content: center; padding-left: var(--sp-2); padding-right: var(--sp-2); }
  #homeShell.rail-collapsed .rail-collapse { margin-left: 0; }
  #homeShell.rail-collapsed .nav-item { justify-content: center; padding: var(--sp-2) 0; }
  #homeShell.rail-collapsed .rail-foot { align-items: center; }

  .rail-foot {
    flex: none;
    border-top: 1px solid var(--t-line);
    padding: var(--sp-3) var(--sp-2);
    display: flex; flex-direction: column; gap: var(--sp-2);
  }
  .rail-status {
    display: flex; align-items: center; gap: 8px;
    font-size: var(--fs-micro); color: var(--t-text-soft);
    padding: 0 var(--sp-2); min-width: 0;
  }
  .rail-status #status-text { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--t-text-faint); display: inline-block; flex: none; }
  .dot.ok { background: var(--t-ok); box-shadow: 0 0 0 3px var(--t-ok-quiet); }
  .dot.bad { background: var(--t-risk); box-shadow: 0 0 0 3px var(--t-risk-quiet); }
  .rail-foot-row { display: flex; align-items: center; gap: var(--sp-2); padding: 0 var(--sp-1); }
  .theme-toggle {
    flex: none; width: 30px; height: 30px; padding: 0; display: grid; place-items: center;
    border: 1px solid var(--t-line); border-radius: var(--r-xs); background: transparent; color: var(--t-text-soft);
    cursor: pointer; transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast);
  }
  .theme-toggle:hover { background: var(--t-surface-soft); border-color: var(--t-line-firm); }
  .theme-toggle svg { width: 15px; height: 15px; }
  .theme-toggle .ic-sun { display: none; }
  :root[data-theme="dark"] .theme-toggle .ic-sun { display: block; }
  :root[data-theme="dark"] .theme-toggle .ic-moon { display: none; }
  .rail-links { display: flex; gap: var(--sp-2); flex-wrap: wrap; padding: 0 var(--sp-2); }
  .rail-links a {
    font-size: var(--fs-micro); color: var(--t-text-faint); text-decoration: none;
    padding: 2px 6px; border-radius: var(--r-xs);
    transition: background var(--dur-fast), color var(--dur-fast);
  }
  .rail-links a:hover { background: var(--t-surface-soft); color: var(--t-text-soft); }

  .rail-scrim {
    display: none;
    position: fixed; inset: 0; z-index: 25;
    background: var(--scrim);
    opacity: 0; transition: opacity var(--dur) var(--ease-std);
  }
  .rail-scrim.show { opacity: 1; }

  /* ---- 主区 ---- */
  .main { grid-area: main; min-width: 0; display: flex; flex-direction: column; }
  .topbar {
    position: sticky; top: 0; z-index: 20;
    display: flex; align-items: center; gap: var(--sp-3);
    padding: var(--sp-3) var(--main-pad);
    background: var(--t-veil);
    -webkit-backdrop-filter: blur(8px); backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--t-line);
  }
  .topbar-title { font-size: var(--fs-lead); font-weight: 650; letter-spacing: -.01em; min-width: 0;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .topbar-title small { font-size: var(--fs-micro); font-weight: 400; color: var(--t-text-faint); margin-left: 8px; }
  .topbar-spacer { flex: 1 1 auto; }
  .topbar-chip {
    flex: none; font-size: var(--fs-micro); font-family: var(--mono);
    color: var(--t-text-faint); border: 1px solid var(--t-line); border-radius: var(--r-pill);
    padding: 2px 9px; white-space: nowrap; font-variant-numeric: tabular-nums;
  }
  .icon-btn {
    display: none; flex: none; width: 32px; height: 32px; padding: 0;
    place-items: center; border: 1px solid var(--t-line); border-radius: var(--r-xs);
    background: transparent; color: var(--t-text-soft); cursor: pointer;
  }
  .icon-btn svg { width: 16px; height: 16px; }

  /* ---- 工具栏（token / owner）：seamless 发丝线条带 ---- */
  .toolbar {
    display: flex; gap: 10px; align-items: center; flex-wrap: wrap;
    padding: var(--sp-3) var(--main-pad);
    background: transparent;
    border-bottom: 1px solid var(--t-line);
  }
  .toolbar label { font-size: var(--fs-micro); color: var(--t-text-faint); display: inline-flex; align-items: center; gap: 6px; }
  .toolbar input {
    font-size: var(--fs-tiny); border: 1px solid var(--t-line); border-radius: var(--r-xs); padding: 6px 10px;
    background: var(--t-surface); color: var(--t-text); min-width: 200px; font-family: inherit;
    transition: border-color var(--dur-fast) var(--ease-std), box-shadow var(--dur-fast);
  }
  .toolbar input::placeholder { color: var(--t-text-faint); opacity: .75; }
  .toolbar input:hover { border-color: var(--t-line-firm); }
  .toolbar input:focus { outline: none; border-color: var(--t-accent); box-shadow: var(--ring); }
  .toolbar a, .toolbar .btn {
    font-size: var(--fs-tiny); font-weight: 500; text-decoration: none; color: var(--t-text-soft);
    border: 1px solid var(--t-line); background: transparent; padding: 6px 12px; border-radius: var(--r-xs);
    cursor: pointer; transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast), color var(--dur-fast);
    display: inline-flex; align-items: center; gap: 6px;
  }
  .toolbar a:hover, .toolbar .btn:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); color: var(--t-text); }
  .toolbar .btn { font-family: inherit; }
  .toolbar .btn.primary { background: var(--t-accent); border-color: var(--t-accent); color: #fff; font-weight: 600; }
  .toolbar .btn.primary:hover { background: var(--t-accent-hover); border-color: var(--t-accent-hover); color: #fff; }

  /* ---- 内容区 ---- */
  .content { min-width: 0; padding: var(--sp-5) var(--main-pad) var(--sp-8); }

  /* ============================================================
     首页总览：hero ＋ 实时 stat 格 ＋ 12 模块直达卡
     ============================================================ */
  .home { min-width: 0; }
  .home[hidden] { display: none; }
  .hero {
    display: flex; align-items: flex-end; justify-content: space-between; gap: var(--sp-4);
    flex-wrap: wrap;
    padding: var(--sp-2) 0 var(--sp-5);
    border-bottom: 1px solid var(--t-line);
  }
  .hero-eyebrow {
    font-size: var(--fs-micro); font-weight: 650; letter-spacing: .14em; text-transform: uppercase;
    color: var(--t-accent); margin-bottom: 6px;
  }
  .hero h1 {
    margin: 0; font-size: var(--fs-hero); font-weight: 700; letter-spacing: -.02em; line-height: 1.15;
    color: var(--t-text-strong);
  }
  .hero .hero-sub { margin: 8px 0 0; font-size: var(--fs-body); color: var(--t-text-soft); max-width: 62ch; }
  .hero-side { display: flex; gap: var(--sp-2); align-items: center; flex-wrap: wrap; }
  .hero-btn {
    display: inline-flex; align-items: center; gap: 7px;
    font: inherit; font-size: var(--fs-tiny); font-weight: 600;
    padding: 8px 14px; border-radius: var(--r-sm); cursor: pointer;
    border: 1px solid var(--t-line); background: transparent; color: var(--t-text-soft);
    transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast), color var(--dur-fast), transform .12s var(--ease-std);
  }
  .hero-btn:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); color: var(--t-text); }
  .hero-btn:active { transform: translateY(1px) scale(.99); }
  .hero-btn.primary { background: var(--t-accent); border-color: var(--t-accent); color: #fff; }
  .hero-btn.primary:hover { background: var(--t-accent-hover); border-color: var(--t-accent-hover); color: #fff; }
  .hero-btn svg { width: 14px; height: 14px; }

  /* 实时 stat 格：发丝线网格，数字等宽 */
  .home-stats {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    border-bottom: 1px solid var(--t-line);
  }
  .stat-cell {
    padding: var(--sp-4) var(--sp-4) var(--sp-4) 0;
    min-width: 0;
    position: relative;
  }
  .stat-cell + .stat-cell { padding-left: var(--sp-4); }
  .stat-cell + .stat-cell::before {
    content: ""; position: absolute; left: 0; top: var(--sp-4); bottom: var(--sp-4);
    width: 1px; background: var(--t-line);
  }
  .stat-cell .k {
    font-size: var(--fs-micro); font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
    color: var(--t-text-faint); display: flex; align-items: center; gap: 6px;
  }
  .stat-cell .v {
    font-size: var(--fs-head); font-weight: 700; margin-top: 5px; line-height: 1.2;
    font-variant-numeric: tabular-nums; color: var(--t-text-strong);
    overflow-wrap: anywhere;
  }
  .stat-cell .v.ok { color: var(--t-ok-ink); }
  .stat-cell .v.bad { color: var(--t-risk-ink); }
  .stat-cell .v.warn { color: var(--t-warn-ink); }
  .stat-cell .s { font-size: var(--fs-micro); color: var(--t-text-faint); margin-top: 3px; }
  .stat-cell .v .unit { font-size: var(--fs-tiny); font-weight: 500; color: var(--t-text-faint); margin-left: 3px; }

  /* 12 模块直达卡：发丝线网格，透明底，hover 微染 */
  .home-band-head {
    display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-4); flex-wrap: wrap;
    padding: var(--sp-5) 0 var(--sp-3);
  }
  .home-band-head h2 { margin: 0; font-size: var(--fs-lead); font-weight: 650; color: var(--t-text-strong); }
  .home-band-head .note { margin: 0; font-size: var(--fs-micro); color: var(--t-text-faint); max-width: 62ch; }
  .home-cards {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    border-top: 1px solid var(--t-line); border-left: 1px solid var(--t-line);
  }
  .home-card {
    appearance: none; font: inherit; text-align: left; cursor: pointer;
    display: flex; flex-direction: column; gap: 7px;
    min-width: 0; min-height: 118px;
    padding: var(--sp-4);
    background: transparent;
    border: 0; border-right: 1px solid var(--t-line); border-bottom: 1px solid var(--t-line);
    color: var(--t-text);
    transition: background var(--dur-fast) var(--ease-std);
    position: relative;
  }
  .home-card:hover { background: var(--t-surface-soft); }
  .home-card:hover .hc-arrow { transform: translateX(3px); color: var(--t-accent); }
  .home-card:active { background: var(--t-accent-quiet); }
  .hc-top { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .hc-ico {
    flex: none; width: 30px; height: 30px; border-radius: var(--r-sm);
    display: grid; place-items: center; color: #fff;
    background: linear-gradient(135deg, var(--hc-a, #8b8794), var(--hc-b, #56525f));
  }
  .hc-ico svg { width: 15px; height: 15px; }
  .hc-name { font-size: var(--fs-body); font-weight: 650; min-width: 0;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .hc-count {
    margin-left: auto; flex: none; font-size: var(--fs-micro); font-family: var(--mono);
    color: var(--t-text-faint); font-variant-numeric: tabular-nums;
  }
  .hc-blurb {
    font-size: var(--fs-micro); color: var(--t-text-faint); line-height: 1.6;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
    min-width: 0;
  }
  .hc-arrow {
    margin-top: auto; font-size: var(--fs-micro); font-weight: 600; color: var(--t-text-faint);
    display: inline-flex; align-items: center; gap: 4px;
    transition: transform var(--dur-fast) var(--ease-std), color var(--dur-fast);
  }
  .hc-arrow svg { width: 12px; height: 12px; }
  .home-foot {
    display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-4); flex-wrap: wrap;
    padding-top: var(--sp-4); margin-top: var(--sp-5);
    border-top: 1px solid var(--t-line);
    font-size: var(--fs-micro); color: var(--t-text-faint); line-height: 1.7;
  }

  /* ============================================================
     面板（seamless）＋ panelHead v2
     ============================================================ */
  .panel { display: none; flex-direction: column; gap: var(--sp-4); min-width: 0; }
  .panel.show { display: flex; animation: panel-in var(--dur-slow) var(--ease-out); }
  @keyframes panel-in {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
  }
  /* panelHead v2：渐变图标＋eyebrow＋标题＋说明＋meta 芯片 */
  .panel-head {
    display: flex; align-items: flex-start; gap: 14px;
    padding: var(--sp-1) 0 var(--sp-4);
    border-bottom: 1px solid var(--t-line);
    background: transparent; box-shadow: none;
  }
  .panel-head.with-ico { display: flex; }
  .ph-ico {
    flex: none; width: 42px; height: 42px; border-radius: 12px;
    display: grid; place-items: center; color: #fff;
    background: linear-gradient(135deg, var(--ph-a, #9a95a5) 0%, var(--ph-b, #56525f) 100%);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, .28);
  }
  .ph-ico svg { width: 20px; height: 20px; }
  .panel-head > div { min-width: 0; flex: 1 1 auto; }
  .ph-eyebrow {
    display: block; font-size: var(--fs-micro); font-weight: 650;
    letter-spacing: .13em; text-transform: uppercase;
    color: var(--t-text-faint); margin-bottom: 3px;
  }
  .panel-head h2 { margin: 0 0 4px; font-size: var(--fs-title); font-weight: 700; letter-spacing: -.015em;
    color: var(--t-text-strong); }
  .panel-head p { margin: 0; font-size: var(--fs-tiny); color: var(--t-text-soft); max-width: 72ch; }
  .ph-meta { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 9px; }
  .chip {
    display: inline-flex; align-items: center; gap: 5px;
    font-size: var(--fs-micro); font-weight: 550;
    color: var(--t-text-soft); background: transparent;
    border: 1px solid var(--t-line); border-radius: var(--r-pill);
    padding: 2px 9px; line-height: 1.5; white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .chip svg { width: 11px; height: 11px; color: var(--t-text-faint); }
  .chip.accent { color: var(--t-accent-ink); border-color: var(--accent-ring); }
  .chip.mono { font-family: var(--mono); }
  /* 每个面板的渐变 hue（图标 + 直达卡共用） */
  [data-ph="status"], [data-hc="status"] { --ph-a: #e0619e; --ph-b: #a83a72; --hc-a: #e0619e; --hc-b: #a83a72; }
  [data-ph="life"], [data-hc="life"] { --ph-a: #58b892; --ph-b: #2c7a5b; --hc-a: #58b892; --hc-b: #2c7a5b; }
  [data-ph="relations"], [data-hc="relations"] { --ph-a: #7d97e8; --ph-b: #3d5fc4; --hc-a: #7d97e8; --hc-b: #3d5fc4; }
  [data-ph="finance"], [data-hc="finance"] { --ph-a: #4fb8a8; --ph-b: #2a7d72; --hc-a: #4fb8a8; --hc-b: #2a7d72; }
  [data-ph="hospital"], [data-hc="hospital"] { --ph-a: #e08a5e; --ph-b: #b05a35; --hc-a: #e08a5e; --hc-b: #b05a35; }
  [data-ph="company"], [data-hc="company"] { --ph-a: #8b78d8; --ph-b: #5a48a8; --hc-a: #8b78d8; --hc-b: #5a48a8; }
  [data-ph="memory-ops"], [data-hc="memory-ops"] { --ph-a: #d8a05e; --ph-b: #a8703a; --hc-a: #d8a05e; --hc-b: #a8703a; }
  [data-ph="persona"], [data-hc="persona"] { --ph-a: #d878a8; --ph-b: #a84878; --hc-a: #d878a8; --hc-b: #a84878; }
  [data-ph="ops"], [data-hc="ops"] { --ph-a: #6aa8d8; --ph-b: #3a72a8; --hc-a: #6aa8d8; --hc-b: #3a72a8; }
  [data-ph="knowledge"], [data-hc="knowledge"] { --ph-a: #9ab85e; --ph-b: #62803a; --hc-a: #9ab85e; --hc-b: #62803a; }
  [data-ph="index"], [data-hc="index"] { --ph-a: #8b8794; --ph-b: #56525f; --hc-a: #8b8794; --hc-b: #56525f; }
  [data-ph="context"], [data-hc="context"] { --ph-a: #5ec8d8; --ph-b: #2f8a99; --hc-a: #5ec8d8; --hc-b: #2f8a99; }
  :root[data-theme="dark"] [data-ph="status"], :root[data-theme="dark"] [data-hc="status"] { --ph-a: #ee6fae; --ph-b: #b04a80; --hc-a: #ee6fae; --hc-b: #b04a80; }

  /* 旧 .panel-ico 兼容（decorateHeads 注入路径） */
  .panel-ico { flex: none; width: 30px; height: 30px; border-radius: 8px; display: grid; place-items: center;
    background: var(--t-accent-quiet); color: var(--t-accent); }
  .panel-ico svg { width: 15px; height: 15px; }

  /* ---- 操作卡（seamless：透明底＋发丝线＋无浮起）---- */
  .panel-ops { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
  /* 离屏操作卡跳过渲染 */
  .op { content-visibility: auto; contain-intrinsic-size: auto 132px; }
  .op {
    background: transparent; border: 1px solid var(--t-line); border-radius: var(--r-md);
    padding: 13px 16px; display: flex; flex-direction: column; gap: 9px;
    box-shadow: none;
    transition: border-color var(--dur-fast) var(--ease-std), background var(--dur-fast) var(--ease-std);
  }
  .op:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); box-shadow: none; }
  .op .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .op .name { font-size: var(--fs-body); font-weight: 650; }
  .op .verb {
    font-size: var(--fs-micro); font-weight: 650; font-family: var(--mono); letter-spacing: .03em;
    padding: 2px 8px; border-radius: var(--r-pill); border: 1px solid transparent;
  }
  .op .verb.GET { color: var(--t-info-ink); background: var(--t-info-quiet); border-color: var(--t-info-quiet); }
  .op .verb.POST { color: var(--t-ok-ink); background: var(--t-ok-quiet); border-color: var(--t-ok-quiet); }
  .op .verb.PATCH, .op .verb.PUT { color: var(--t-warn-ink); background: var(--t-warn-quiet); border-color: var(--t-warn-quiet); }
  .op .verb.DELETE { color: var(--t-risk-ink); background: var(--t-risk-quiet); border-color: var(--t-risk-quiet); }
  .op .path { font-size: var(--fs-micro); color: var(--t-text-faint); font-family: var(--mono); }
  .op input, .op textarea {
    font-size: var(--fs-tiny); border: 1px solid var(--t-line); border-radius: var(--r-xs); padding: 6px 9px;
    background: var(--t-surface); color: var(--t-text); font-family: inherit;
    transition: border-color var(--dur-fast) var(--ease-std), box-shadow var(--dur-fast);
  }
  .op input::placeholder, .op textarea::placeholder { color: var(--t-text-faint); opacity: .75; }
  .op input:hover, .op textarea:hover { border-color: var(--t-line-firm); }
  .op input:focus, .op textarea:focus { outline: none; border-color: var(--t-accent); box-shadow: var(--ring); }
  .op input { min-width: 130px; }
  .op textarea { width: 100%; min-height: 54px; font-family: var(--mono); font-size: var(--fs-tiny); }
  .op .run {
    margin-left: auto; font-size: var(--fs-tiny); font-weight: 650; color: #fff; background: var(--t-accent);
    border: 1px solid var(--t-accent); padding: 6px 14px; border-radius: var(--r-xs); cursor: pointer;
    font-family: inherit;
    transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast), transform .12s var(--ease-std);
  }
  .op .run:hover { background: var(--t-accent-hover); border-color: var(--t-accent-hover); }
  .op .run:active { transform: translateY(1px) scale(.99); }
  .op .note { font-size: var(--fs-tiny); color: var(--t-text-faint); }
  .op .out {
    display: none; background: var(--t-surface-sunken); border: 1px solid var(--t-line); border-radius: var(--r-sm);
    padding: 10px 12px; font-size: var(--fs-tiny); font-family: var(--mono); line-height: 1.55;
    white-space: pre-wrap; word-break: break-all; max-height: 320px; overflow: auto; margin: 0;
    color: var(--t-text-soft);
  }
  .op .out.show { display: block; }
  .op .out.err { color: var(--t-risk-ink); }

  /* form-field（.ff）：小标签＋输入框，全局面板通用 */
  .ff { display: flex; flex-direction: column; gap: 4px; min-width: 130px; }
  .ff-k { font-size: var(--fs-micro); font-weight: 650; letter-spacing: .04em; color: var(--t-text-faint); }
  .ff input { width: 100%; }

  /* ---- 模块索引卡（seamless 网格）---- */
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 0;
    border-top: 1px solid var(--t-line); border-left: 1px solid var(--t-line); }
  .card {
    background: transparent; border: 0;
    border-right: 1px solid var(--t-line); border-bottom: 1px solid var(--t-line);
    border-radius: 0; padding: var(--sp-4);
    display: flex; flex-direction: column; gap: 6px; box-shadow: none;
    transition: background var(--dur-fast) var(--ease-std);
  }
  .card:hover { background: var(--t-surface-soft); box-shadow: none; transform: none; }
  .card h3 { font-size: var(--fs-body); margin: 0; font-weight: 650; letter-spacing: -.01em; }
  .card .tag { font-size: var(--fs-micro); color: var(--t-text-faint); font-family: var(--mono); }
  .card p { font-size: var(--fs-tiny); color: var(--t-text-soft); margin: 2px 0 6px; }
  .card a { font-size: var(--fs-tiny); font-weight: 550; color: var(--t-accent); text-decoration: none; }
  .card a:hover { text-decoration: underline; }
  .note-block { font-size: var(--fs-tiny); color: var(--t-text-faint); border-top: 1px solid var(--t-line);
    padding-top: var(--sp-3); line-height: 1.7; max-width: 78ch; }

  /* ============================================================
     master-detail（左清单右表单）：终端模块等使用
     ============================================================ */
  .md {
    display: grid; grid-template-columns: 288px minmax(0, 1fr);
    border: 1px solid var(--t-line); border-radius: var(--r-md);
    background: transparent; overflow: hidden;
    min-height: 380px;
  }
  .md-list {
    border-right: 1px solid var(--t-line);
    display: flex; flex-direction: column;
    max-height: 620px; overflow-y: auto; overscroll-behavior: contain;
    background: transparent;
  }
  .md-list-head {
    flex: none; padding: 10px 14px; border-bottom: 1px solid var(--t-line);
    font-size: var(--fs-micro); font-weight: 650; letter-spacing: .08em; text-transform: uppercase;
    color: var(--t-text-faint);
    display: flex; align-items: center; gap: 8px;
    position: sticky; top: 0; background: var(--t-surface); z-index: 1;
  }
  .md-item {
    appearance: none; font: inherit; text-align: left; cursor: pointer;
    display: flex; align-items: center; gap: 9px;
    padding: 10px 14px; min-width: 0;
    border: 0; border-bottom: 1px solid var(--t-line);
    background: transparent; color: var(--t-text-soft);
    transition: background var(--dur-fast) var(--ease-std), color var(--dur-fast);
  }
  .md-item:last-child { border-bottom: 0; }
  .md-item:hover { background: var(--t-surface-soft); color: var(--t-text); }
  .md-item.active { background: var(--t-accent-quiet); color: var(--t-accent-ink); box-shadow: inset 2.5px 0 0 var(--t-accent); }
  .md-item .mi-main { flex: 1 1 auto; min-width: 0; }
  .md-item .mi-name { font-size: var(--fs-tiny); font-weight: 600; color: var(--t-text);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .md-item.active .mi-name { color: var(--t-accent-ink); }
  .md-item .mi-path { font-size: var(--fs-micro); font-family: var(--mono); color: var(--t-text-faint);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 1px; }
  .md-item .verb {
    flex: none; font-size: 9.5px; font-weight: 700; font-family: var(--mono);
    padding: 1.5px 6px; border-radius: var(--r-pill); letter-spacing: .03em;
  }
  .md-item .verb.GET { color: var(--t-info-ink); background: var(--t-info-quiet); }
  .md-item .verb.POST { color: var(--t-ok-ink); background: var(--t-ok-quiet); }
  .md-item .verb.PUT, .md-item .verb.PATCH { color: var(--t-warn-ink); background: var(--t-warn-quiet); }
  .md-item .verb.DELETE { color: var(--t-risk-ink); background: var(--t-risk-quiet); }
  .md-detail { padding: var(--sp-4); min-width: 0; display: flex; flex-direction: column; gap: 12px; }
  .md-detail .md-empty { color: var(--t-text-faint); font-size: var(--fs-tiny); padding: var(--sp-5) 0; text-align: center; }
  /* md 内的操作卡去掉外层框（已是 detail 区） */
  .md-detail .op { border: 0; padding: 0; background: transparent; }
  .md-detail .op:hover { background: transparent; }
  .md-detail .op .out { max-height: 420px; }

  /* KPI 格（通用 .kpi-strip；医院/公司/银行自有 .hosp-kpis/.cmy-kpis/.bk-kpis 经桥接令牌统一） */
  .kpi-strip {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px;
  }
  .kpi-cell {
    background: transparent; border: 1px solid var(--t-line); border-radius: var(--r-md);
    padding: 12px 14px; min-width: 0;
    transition: border-color var(--dur-fast) var(--ease-std), background var(--dur-fast);
  }
  .kpi-cell:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); }
  .kpi-cell .k { font-size: var(--fs-micro); font-weight: 600; letter-spacing: .05em; text-transform: uppercase;
    color: var(--t-text-faint); display: flex; align-items: center; gap: 6px; }
  .kpi-cell .v { font-size: 19px; font-weight: 700; margin-top: 4px; line-height: 1.25;
    font-variant-numeric: tabular-nums; color: var(--t-text-strong); overflow-wrap: anywhere; }
  .kpi-cell .v.ok { color: var(--t-ok-ink); }
  .kpi-cell .v.bad { color: var(--t-risk-ink); }
  .kpi-cell .v.warn { color: var(--t-warn-ink); }
  .kpi-cell .v .unit { font-size: var(--fs-tiny); font-weight: 500; color: var(--t-text-faint); margin-left: 2px; }
  .kpi-cell .s { font-size: var(--fs-micro); color: var(--t-text-faint); margin-top: 3px; }
  .strip-head {
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    font-size: var(--fs-micro); color: var(--t-text-faint);
  }
  .strip-head .sp { margin-left: auto; display: flex; gap: 6px; }
  .mini-btn {
    font: inherit; font-size: var(--fs-micro); font-weight: 600;
    display: inline-flex; align-items: center; gap: 5px;
    border: 1px solid var(--t-line); background: transparent; color: var(--t-text-soft);
    padding: 4px 10px; border-radius: var(--r-xs); cursor: pointer;
    transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast), color var(--dur-fast);
  }
  .mini-btn:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); color: var(--t-text); }
  .mini-btn:disabled { opacity: .55; cursor: wait; }
  .mini-btn svg { width: 12px; height: 12px; }
  .mini-btn.primary { background: var(--t-accent); border-color: var(--t-accent); color: #fff; }
  .mini-btn.primary:hover { background: var(--t-accent-hover); border-color: var(--t-accent-hover); color: #fff; }

  /* ---- 高级操作 <details>（seamless）---- */
  .hosp-adv, .bank-adv { margin-top: 4px; }
  .hosp-adv > summary, .bank-adv > summary {
    cursor: pointer; font-size: var(--fs-tiny); font-weight: 600; color: var(--t-text-soft);
    background: transparent; border: 0; border-top: 1px solid var(--t-line); border-radius: 0;
    padding: 12px 2px; list-style: none;
    display: flex; align-items: center; gap: 8px;
    transition: color var(--dur-fast);
  }
  .hosp-adv > summary:hover, .bank-adv > summary:hover { color: var(--t-accent); }
  .hosp-adv > summary::-webkit-details-marker, .bank-adv > summary::-webkit-details-marker { display: none; }
  .hosp-adv > summary::before, .bank-adv > summary::before { content: "▸"; color: var(--t-text-faint); font-size: 10px;
    transition: transform var(--dur-fast) var(--ease-std); }
  .hosp-adv[open] > summary::before, .bank-adv[open] > summary::before { transform: rotate(90deg); }
  .hosp-adv .ops-wrap { display: flex; flex-direction: column; gap: 12px; margin-top: 12px; }

  /* ============================================================
     confirmation-dialog：<dialog> 主题化＋danger
     ============================================================ */
  .cd {
    width: min(440px, calc(100vw - 32px));
    max-width: 440px; margin: auto; padding: 0;
    color: var(--t-text); background: var(--t-surface-raised);
    border: 1px solid var(--t-line-firm); border-radius: var(--r-lg);
    box-shadow: var(--t-shadow-deep);
  }
  .cd::backdrop { background: var(--scrim); -webkit-backdrop-filter: blur(3px); backdrop-filter: blur(3px); }
  .cd[open] { animation: cd-in var(--dur) var(--ease-out); }
  @keyframes cd-in { from { opacity: 0; transform: translateY(10px) scale(.98); } to { opacity: 1; transform: none; } }
  .cd-copy { display: grid; grid-template-columns: 38px minmax(0, 1fr); gap: var(--sp-3); align-items: start;
    padding: var(--sp-5); }
  .cd-mark {
    width: 38px; height: 38px; display: grid; place-items: center;
    color: var(--t-accent-ink); background: var(--t-accent-quiet);
    border: 1px solid var(--accent-ring); border-radius: var(--r-sm);
  }
  .cd-mark svg { width: 19px; height: 19px; }
  .cd-copy h2 { margin: 1px 0 6px; color: var(--t-text-strong); font-size: var(--fs-lead); line-height: 1.45; }
  .cd-copy p { margin: 0; color: var(--t-text-soft); font-size: var(--fs-tiny); line-height: 1.75; overflow-wrap: anywhere; }
  .cd-copy code { font-size: var(--fs-micro); }
  .cd-actions {
    display: flex; justify-content: flex-end; gap: var(--sp-2); flex-wrap: wrap;
    padding: var(--sp-3) var(--sp-5);
    border-top: 1px solid var(--t-line); background: var(--t-surface-soft);
    border-radius: 0 0 calc(var(--r-lg) - 1px) calc(var(--r-lg) - 1px);
  }
  .cd-btn {
    font: inherit; font-size: var(--fs-tiny); font-weight: 600;
    min-height: 34px; padding: 6px 14px; border-radius: var(--r-xs); cursor: pointer;
    border: 1px solid var(--t-line); background: transparent; color: var(--t-text-soft);
    transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast), color var(--dur-fast);
    white-space: nowrap;
  }
  .cd-btn:hover { border-color: var(--t-line-firm); background: var(--t-surface); color: var(--t-text); }
  .cd-btn:disabled { opacity: .6; cursor: wait; }
  .cd-btn.accept { background: var(--t-accent); border-color: var(--t-accent); color: #fff; }
  .cd-btn.accept:hover { background: var(--t-accent-hover); border-color: var(--t-accent-hover); color: #fff; }
  .cd[data-intent="danger"] .cd-mark { color: var(--t-risk-ink); background: var(--t-risk-quiet); border-color: var(--t-risk-quiet); }
  .cd[data-intent="danger"] .cd-btn.accept { background: var(--t-risk); border-color: var(--t-risk); color: #fff; }
  .cd[data-intent="danger"] .cd-btn.accept:hover { background: var(--t-risk-ink); border-color: var(--t-risk-ink); }
  @media (max-width: 560px) {
    .cd-copy { padding: var(--sp-4); }
    .cd-actions { padding: var(--sp-3) var(--sp-4); }
  }

  /* ============================================================
     关系工作区（seamless 重绘；结构类名不变，模块 JS 不动）
     ============================================================ */
  .rel-workspace { display: flex; flex-direction: column; gap: var(--sp-3); min-width: 0; }
  .rel-tabs {
    display: flex; gap: 4px; flex-wrap: wrap;
    border-bottom: 1px solid var(--t-line); padding: 0 0 var(--sp-2);
    background: transparent; box-shadow: none;
  }
  .rel-tabs button {
    font-size: var(--fs-tiny); font-weight: 550; border: 1px solid transparent; background: transparent;
    color: var(--t-text-soft); padding: 6px 12px; border-radius: var(--r-sm); cursor: pointer; font-family: inherit;
    transition: background var(--dur-fast) var(--ease-std), color var(--dur-fast);
  }
  .rel-tabs button:hover { background: var(--t-surface-soft); color: var(--t-text); }
  .rel-tabs button.active { background: var(--t-accent-quiet); color: var(--t-accent-ink); font-weight: 650; }
  .rel-view { display: none; flex-direction: column; gap: var(--sp-3); }
  .rel-view.show { display: flex; }
  .rel-card {
    background: transparent; border: 1px solid var(--t-line); border-radius: var(--r-md);
    padding: 13px 16px; box-shadow: none;
  }
  .rel-card h3 { margin: 0 0 8px; font-size: var(--fs-body); font-weight: 650; }
  .rel-toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .rel-toolbar input, .rel-toolbar select, .rel-form input, .rel-form select, .rel-form textarea {
    font-size: var(--fs-tiny); border: 1px solid var(--t-line); border-radius: var(--r-xs); padding: 6px 9px;
    background: var(--t-surface); color: var(--t-text); font-family: inherit; min-width: 120px;
    transition: border-color var(--dur-fast) var(--ease-std), box-shadow var(--dur-fast);
  }
  .rel-toolbar input:focus, .rel-toolbar select:focus, .rel-form input:focus,
  .rel-form select:focus, .rel-form textarea:focus { outline: none; border-color: var(--t-accent); box-shadow: var(--ring); }
  .rel-toolbar textarea, .rel-form textarea {
    width: 100%; min-height: 54px; font-family: var(--mono); font-size: var(--fs-tiny); min-width: 0;
  }
  .rel-btn {
    font-size: var(--fs-tiny); font-weight: 550; border: 1px solid var(--t-line); background: transparent;
    color: var(--t-text-soft); padding: 6px 12px; border-radius: var(--r-xs); cursor: pointer; font-family: inherit;
    transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast), color var(--dur-fast);
  }
  .rel-btn:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); color: var(--t-text); }
  .rel-btn.primary { background: var(--t-accent); border-color: var(--t-accent); color: #fff; font-weight: 650; }
  .rel-btn.primary:hover { background: var(--t-accent-hover); border-color: var(--t-accent-hover); color: #fff; }
  .rel-btn.danger { color: var(--t-risk-ink); border-color: var(--t-risk-quiet); }
  .rel-btn.danger:hover { background: var(--t-risk-quiet); border-color: var(--t-risk); }
  .rel-btn.small { font-size: var(--fs-micro); padding: 3px 8px; }
  .rel-chip {
    font-size: var(--fs-micro); border: 1px solid var(--t-line); background: transparent; color: var(--t-text-soft);
    padding: 4px 10px; border-radius: var(--r-pill); cursor: pointer; font-family: inherit;
    transition: background var(--dur-fast), border-color var(--dur-fast), color var(--dur-fast);
  }
  .rel-chip:hover { border-color: var(--t-line-firm); color: var(--t-text); }
  .rel-chip.active { background: var(--t-accent-quiet); border-color: var(--accent-ring); color: var(--t-accent-ink); font-weight: 650; }
  .rel-badge {
    display: inline-block; font-size: var(--fs-micro); font-weight: 650; padding: 1.5px 7px; border-radius: var(--r-pill);
    border: 1px solid transparent; white-space: nowrap;
  }
  .rel-badge.type { color: var(--t-info-ink); background: var(--t-info-quiet); }
  .rel-badge.st-proposed, .rel-badge.st-pending { color: var(--t-warn-ink); background: var(--t-warn-quiet); }
  .rel-badge.st-reviewed { color: var(--t-info-ink); background: var(--t-info-quiet); }
  .rel-badge.st-adopted { color: var(--t-ok-ink); background: var(--t-ok-quiet); }
  .rel-badge.st-retracted, .rel-badge.st-dismissed { color: var(--t-text-faint); background: var(--t-surface-soft); }
  .rel-badge.st-disputed { color: var(--t-risk-ink); background: var(--t-risk-quiet); }
  .rel-badge.vis { color: var(--t-text-soft); background: var(--t-surface-soft); border-color: var(--t-line); }
  .rel-notice { font-size: var(--fs-tiny); color: var(--t-risk-ink); display: none; }
  .rel-notice.show { display: block; }
  .rel-notice.ok { color: var(--t-ok-ink); }
  /* 关系 KPI 格（新增：图谱视图顶部） */
  .rel-kpis { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 10px; }
  .rel-kpis[hidden] { display: none; }
  .rel-kpi {
    background: transparent; border: 1px solid var(--t-line); border-radius: var(--r-md);
    padding: 10px 13px; min-width: 0;
  }
  .rel-kpi .k { font-size: var(--fs-micro); font-weight: 600; letter-spacing: .05em; text-transform: uppercase;
    color: var(--t-text-faint); }
  .rel-kpi .v { font-size: 18px; font-weight: 700; margin-top: 3px; font-variant-numeric: tabular-nums;
    color: var(--t-text-strong); }
  .rel-kpi .s { font-size: var(--fs-micro); color: var(--t-text-faint); margin-top: 2px; }
  .rel-grid { display: grid; grid-template-columns: minmax(260px, 340px) minmax(0, 1fr); gap: var(--sp-3); align-items: start; }
  .rel-list { display: flex; flex-direction: column; gap: 4px; max-height: 560px; overflow-y: auto; }
  .rel-item {
    text-align: left; border: 1px solid var(--t-line); background: transparent; border-radius: var(--r-sm);
    padding: 8px 10px; cursor: pointer; font-family: inherit; display: flex; flex-direction: column; gap: 3px;
    transition: border-color var(--dur-fast) var(--ease-std), background var(--dur-fast);
  }
  .rel-item:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); }
  .rel-item.active { border-color: var(--accent-ring); background: var(--t-accent-quiet); }
  .rel-item .t1 { font-size: var(--fs-tiny); font-weight: 650; color: var(--t-text); overflow-wrap: anywhere; }
  .rel-item .t2 { font-size: var(--fs-micro); color: var(--t-text-faint); display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .rel-empty { font-size: var(--fs-tiny); color: var(--t-text-faint); padding: 18px 6px; text-align: center; }
  .rel-detail { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
  .rel-detail .sec { border-top: 1px solid var(--t-line); padding-top: 9px; }
  .rel-detail .sec:first-child { border-top: 0; padding-top: 0; }
  .rel-detail .sec h4 { margin: 0 0 6px; font-size: var(--fs-tiny); font-weight: 650; color: var(--t-text-soft); }
  .rel-kv { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 6px 14px; font-size: var(--fs-tiny); }
  .rel-kv .k { color: var(--t-text-faint); }
  .rel-rowline {
    display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; font-size: var(--fs-tiny);
    padding: 5px 0; border-bottom: 1px dashed var(--t-line); overflow-wrap: anywhere;
  }
  .rel-rowline:last-child { border-bottom: 0; }
  .rel-rowline .grow { flex: 1; min-width: 120px; }
  .graph-frame {
    position: relative; background: transparent; border: 1px solid var(--t-line); border-radius: var(--r-md);
    overflow: hidden; box-shadow: none;
  }
  .graph-frame canvas { display: block; width: 100%; height: 560px; cursor: grab; touch-action: none; }
  .graph-frame canvas.panning { cursor: grabbing; }
  .graph-meta {
    position: absolute; top: 10px; left: 12px; right: 12px; display: flex; gap: 10px;
    align-items: center; flex-wrap: wrap; pointer-events: none; font-size: var(--fs-micro); color: var(--t-text-faint);
  }
  .graph-meta .pill {
    pointer-events: auto; background: var(--t-veil); border: 1px solid var(--t-line); border-radius: var(--r-pill);
    padding: 3px 10px; box-shadow: none;
    -webkit-backdrop-filter: blur(6px); backdrop-filter: blur(6px);
  }
  .graph-legend {
    position: absolute; bottom: 10px; left: 12px; display: flex; gap: 12px; flex-wrap: wrap;
    font-size: var(--fs-micro); color: var(--t-text-faint); pointer-events: none;
  }
  .graph-legend .dotk { width: 9px; height: 9px; border-radius: 50%; display: inline-block; margin-right: 4px; vertical-align: -1px; }
  .graph-node-card {
    position: absolute; min-width: 190px; max-width: 280px; background: var(--t-surface-raised);
    border: 1px solid var(--t-line-firm); border-radius: var(--r-sm); box-shadow: var(--t-shadow-deep);
    padding: 10px 12px; font-size: var(--fs-tiny); display: none; z-index: 5;
  }
  .graph-node-card.show { display: block; }
  .graph-node-card .nm { font-weight: 650; font-size: var(--fs-tiny); margin-bottom: 4px; overflow-wrap: anywhere; }
  .graph-node-card .meta { color: var(--t-text-faint); font-size: var(--fs-micro); margin-bottom: 8px; line-height: 1.5; }
  .rel-table { width: 100%; border-collapse: collapse; font-size: var(--fs-tiny); }
  .rel-table th { text-align: left; color: var(--t-text-faint); font-weight: 550; padding: 5px 8px;
    border-bottom: 1px solid var(--t-line); white-space: nowrap; }
  .rel-table td { padding: 6px 8px; border-bottom: 1px dashed var(--t-line); vertical-align: top; overflow-wrap: anywhere; }
  .rel-form { display: flex; flex-direction: column; gap: 8px; }
  .rel-form label { font-size: var(--fs-tiny); color: var(--t-text-faint); display: flex; flex-direction: column; gap: 4px; }
  .rel-form .inline { flex-direction: row; align-items: center; gap: 8px; flex-wrap: wrap; }
  .rel-hint { font-size: var(--fs-micro); color: var(--t-text-faint); line-height: 1.6; }

  /* ============================================================
     医院 · 健康模块（seamless 重绘；结构类名不变）
     ============================================================ */
  .hosp-subnav {
    display: flex; gap: 4px; flex-wrap: wrap;
    border-bottom: 1px solid var(--t-line); padding: 0 0 var(--sp-2);
    background: transparent; box-shadow: none;
  }
  .hosp-subnav button {
    font-size: var(--fs-tiny); font-weight: 550; border: 1px solid transparent; background: transparent;
    color: var(--t-text-soft); padding: 6px 12px; border-radius: var(--r-sm); cursor: pointer; font-family: inherit;
    transition: background var(--dur-fast) var(--ease-std), color var(--dur-fast);
  }
  .hosp-subnav button:hover { background: var(--t-surface-soft); color: var(--t-text); }
  .hosp-subnav button.active { background: var(--t-accent-quiet); color: var(--t-accent-ink); font-weight: 650; }
  .hosp-view { display: flex; flex-direction: column; gap: var(--sp-3); }
  .hosp-card {
    background: transparent; border: 1px solid var(--t-line); border-radius: var(--r-md);
    padding: 13px 16px; box-shadow: none;
  }
  .hosp-card h3 { margin: 0 0 8px; font-size: var(--fs-body); font-weight: 650; letter-spacing: -.01em; }
  .hosp-kpis { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  .hosp-kpi {
    background: transparent; border: 1px solid var(--t-line); border-radius: var(--r-md);
    padding: 12px 14px; box-shadow: none;
    transition: border-color var(--dur-fast) var(--ease-std), background var(--dur-fast);
  }
  .hosp-kpi:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); }
  .hosp-kpi .k { font-size: var(--fs-micro); font-weight: 600; letter-spacing: .05em; text-transform: uppercase;
    color: var(--t-text-faint); }
  .hosp-kpi .v { font-size: 19px; font-weight: 700; margin-top: 4px; font-variant-numeric: tabular-nums;
    color: var(--t-text-strong); }
  .hosp-kpi .s { font-size: var(--fs-micro); color: var(--t-text-faint); margin-top: 2px; }
  .hosp-badge {
    display: inline-block; font-size: var(--fs-micro); font-weight: 650; padding: 1px 8px; border-radius: var(--r-pill);
    border: 1px solid var(--t-line); color: var(--t-text-soft); background: transparent; white-space: nowrap;
  }
  .hosp-badge.accent { color: var(--t-accent-ink); border-color: var(--accent-ring); }
  .hosp-badge.ok { color: var(--t-ok-ink); border-color: var(--t-ok-quiet); }
  .hosp-badge.warn { color: var(--t-warn-ink); border-color: var(--t-warn-quiet); }
  .hosp-badge.danger { color: var(--t-risk-ink); border-color: var(--t-risk-quiet); }
  .hosp-badge.info { color: var(--t-info-ink); border-color: var(--t-info-quiet); }
  .hosp-row {
    display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
    padding: 8px 0; border-bottom: 1px solid var(--t-line); font-size: var(--fs-tiny);
  }
  .hosp-row:last-child { border-bottom: 0; }
  .hosp-row .grow { flex: 1; min-width: 140px; }
  .hosp-row .meta { color: var(--t-text-faint); font-size: var(--fs-micro); }
  .hosp-form { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 8px; }
  .hosp-form label { display: flex; flex-direction: column; gap: 4px; font-size: var(--fs-micro);
    color: var(--t-text-faint); min-width: 0; }
  .hosp-form label.wide { grid-column: 1 / -1; }
  .hosp-form input, .hosp-form select, .hosp-form textarea {
    font-size: var(--fs-tiny); border: 1px solid var(--t-line); border-radius: var(--r-xs); padding: 6px 9px;
    background: var(--t-surface); color: var(--t-text); font-family: inherit; min-width: 0; width: 100%;
  }
  .hosp-form input:focus, .hosp-form select:focus, .hosp-form textarea:focus {
    outline: none; border-color: var(--t-accent); box-shadow: var(--ring);
  }
  .hosp-form textarea { resize: vertical; min-height: 44px; }
  .hosp-btn {
    font-size: var(--fs-micro); font-weight: 650; border: 1px solid var(--t-line); background: transparent;
    color: var(--t-text-soft); padding: 5px 11px; border-radius: var(--r-xs); cursor: pointer; font-family: inherit;
    transition: background var(--dur-fast) var(--ease-std), border-color var(--dur-fast), color var(--dur-fast);
  }
  .hosp-btn:hover { border-color: var(--t-line-firm); background: var(--t-surface-soft); color: var(--t-text); }
  .hosp-btn.primary { background: var(--t-accent); border-color: var(--t-accent); color: #fff; }
  .hosp-btn.primary:hover { background: var(--t-accent-hover); border-color: var(--t-accent-hover); color: #fff; }
  .hosp-btn:disabled { opacity: .55; cursor: wait; }
  .hosp-empty { font-size: var(--fs-tiny); color: var(--t-text-faint); padding: 10px 0; }
  .hosp-err { font-size: var(--fs-tiny); color: var(--t-risk-ink); }
  .hosp-note { font-size: var(--fs-micro); color: var(--t-text-faint); }
  .hosp-detail {
    font-size: var(--fs-tiny); color: var(--t-text-soft); background: var(--t-surface-sunken); border: 1px solid var(--t-line);
    border-radius: var(--r-xs); padding: 8px 10px; margin-top: 6px; white-space: pre-wrap; word-break: break-word;
  }
  .hosp-chips { display: flex; gap: 6px; flex-wrap: wrap; }
  .hosp-chip {
    font-size: var(--fs-micro); padding: 3px 10px; border-radius: var(--r-pill); border: 1px solid var(--t-line);
    background: transparent; color: var(--t-text-soft); cursor: pointer; font-family: inherit;
  }
  .hosp-chip:hover { border-color: var(--t-line-firm); }
  .hosp-chip.active { background: var(--t-accent-quiet); color: var(--t-accent-ink); border-color: var(--accent-ring); font-weight: 650; }
  .hosp-actions { display: flex; gap: 6px; flex-wrap: wrap; }
  .hosp-formrow { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 10px; }
  .hosp-spark { display: block; margin-top: 6px; }

  /* ============================================================
     page-motion：渐显（IntersectionObserver）＋动效降级
     ============================================================ */
  .reveal { opacity: 0; transform: translateY(10px); }
  .reveal.in {
    opacity: 1; transform: none;
    transition: opacity var(--dur-slow) var(--ease-out), transform var(--dur-slow) var(--ease-out);
    transition-delay: var(--rd, 0s);
  }
  /* 面板内区块：首访渐显由 JS 加 .reveal；无 JS / reduced-motion 时直接可见 */
  :root.no-motion .reveal { opacity: 1; transform: none; }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
      animation-duration: .01s !important;
      animation-iteration-count: 1 !important;
      transition-duration: .01s !important;
      scroll-behavior: auto !important;
    }
    .reveal { opacity: 1; transform: none; }
  }

  /* ============================================================
     响应式：移动抽屉／单列
     ============================================================ */
  @media (max-width: 900px) {
    #homeShell { grid-template-columns: minmax(0, 1fr); grid-template-areas: "main"; }
    .rail {
      position: fixed; top: 0; left: 0; bottom: 0; height: 100dvh;
      width: min(300px, 84vw);
      transform: translateX(-102%);
      transition: transform var(--dur) var(--ease-std);
      box-shadow: none;
      border-right: 1px solid var(--t-line);
    }
    #homeShell.rail-open .rail { transform: translateX(0); box-shadow: var(--t-shadow-deep); }
    #homeShell.rail-open .rail-scrim { display: block; }
    .rail-scrim { display: none; }
    .rail-close {
      display: grid; place-items: center;
      width: 28px; height: 28px; margin-left: auto; flex: none;
      border: 1px solid var(--t-line); border-radius: var(--r-xs);
      background: transparent; color: var(--t-text-faint); cursor: pointer;
    }
    .rail-collapse { display: none; }
    #homeShell.rail-collapsed { --shell-rail: 236px; }
    #homeShell.rail-collapsed .rail-brand .nm,
    #homeShell.rail-collapsed .nav-title,
    #homeShell.rail-collapsed .nav-item .nlabel,
    #homeShell.rail-collapsed .nav-item .ncount,
    #homeShell.rail-collapsed .rail-foot .rail-links { display: revert; }
    #homeShell.rail-collapsed .nav-item { justify-content: flex-start; padding: var(--sp-2); }
    #homeShell.rail-collapsed .rail-head { justify-content: flex-start; }
    .icon-btn { display: grid; }
    .main { padding-top: 0; }
    :root { --main-pad: 16px; }
    .content { padding: var(--sp-4) 16px var(--sp-7); }
    .toolbar { padding: var(--sp-3) 16px; }
    .topbar { padding: var(--sp-3) 16px; }
    .md { grid-template-columns: minmax(0, 1fr); }
    .md-list { max-height: 240px; border-right: 0; border-bottom: 1px solid var(--t-line); }
    .rel-grid { grid-template-columns: minmax(0, 1fr); }
    .graph-frame canvas { height: 420px; }
    .hero h1 { font-size: var(--fs-display); }
    .stat-cell + .stat-cell { padding-left: var(--sp-3); }
  }
  @media (max-width: 560px) {
    .home-cards { grid-template-columns: minmax(0, 1fr); }
    .home-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .stat-cell { padding: var(--sp-3) var(--sp-2); }
    .stat-cell + .stat-cell::before { top: var(--sp-3); bottom: var(--sp-3); }
    .topbar-chip { display: none; }
  }
</style>
<script>
/* V2 首帧主题：白色默认，暗色仅手动（localStorage 记忆）——在样式生效前写入 data-theme，避免闪白。 */
(function () {
  try {
    var t = localStorage.getItem('amo_panel_theme');
    document.documentElement.setAttribute('data-theme', t === 'dark' ? 'dark' : 'light');
  } catch (e) { document.documentElement.setAttribute('data-theme', 'light'); }
})();
</script>
</head>
<body>
<div id="homeShell">
  <aside class="rail" id="rail" aria-label="模块导航">
    <div class="rail-head">
      <a class="rail-brand" href="/panel" title="Amo Cognitive Data Platform">
        <span class="mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/></svg></span>
        <span class="nm"><strong>Amo Cognitive Data</strong><small>控制面板 · V2</small></span>
      </a>
      <button class="rail-collapse" id="railCollapse" type="button" title="折叠 / 展开左栏" aria-label="折叠 / 展开左栏">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>
      </button>
      <button class="rail-close" id="railClose" type="button" aria-label="关闭导航">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
      </button>
    </div>
    <div class="rail-scroll" id="railNav"><!-- JS：分组导航（图标＋ops 计数） --></div>
    <div class="rail-foot">
      <div class="rail-status"><span class="dot" id="dot"></span><span id="status-text">检测中…</span></div>
      <div class="rail-foot-row">
        <button class="theme-toggle" id="themeToggle" type="button" title="切换深浅主题（手动）" aria-label="切换深浅主题（手动）" aria-pressed="false">
          <svg class="ic-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
          <svg class="ic-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4.5"/><path d="M12 2.5V5M12 19v2.5M2.5 12H5M19 12h2.5M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M19.1 4.9l-1.8 1.8M6.7 17.3l-1.8 1.8"/></svg>
        </button>
        <span class="rf-label" style="font-size:var(--fs-micro);color:var(--t-text-faint)">主题 · 手动切换</span>
      </div>
      <div class="rail-links">
        <a href="/ui" target="_blank" rel="noopener">旧版 /ui</a>
        <a href="/docs" target="_blank" rel="noopener">Swagger /docs</a>
        <a href="/openapi.json" target="_blank" rel="noopener">OpenAPI</a>
      </div>
    </div>
  </aside>
  <div class="rail-scrim" id="railScrim"></div>
  <main class="main">
    <div class="topbar">
      <button class="icon-btn" id="railOpen" type="button" aria-label="打开导航">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
      </button>
      <div class="topbar-title" id="viewTitle">首页总览</div>
      <div class="topbar-spacer"></div>
      <span class="topbar-chip" id="topbarChip">—</span>
    </div>
    <div class="toolbar" id="toolbar">
      <label>Bearer token <input id="token-input" type="password" placeholder="API token（存 localStorage）"/></label>
      <label>owner_entity_id <input id="owner-input" placeholder="UUID，自动预填"/></label>
      <button class="btn primary" type="button" onclick="saveToolbar();checkHealth()">保存并刷新</button>
    </div>
    <section class="home" id="homeView" hidden><!-- JS：hero＋实时 stat 格＋12 模块直达卡 --></section>
    <div class="content" id="content"></div>
  </main>
</div>
<dialog id="confirmationDialog" class="cd" aria-labelledby="cdTitle">
  <div class="cd-copy">
    <span class="cd-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.8 1.9 18a2 2 0 0 0 1.7 3h16.8a2 2 0 0 0 1.7-3L13.7 3.8a2 2 0 0 0-3.4 0z"/></svg></span>
    <div>
      <h2 id="cdTitle">请确认此操作</h2>
      <p id="cdMessage"></p>
    </div>
  </div>
  <div class="cd-actions">
    <button class="cd-btn" id="cdCancel" type="button">取消</button>
    <button class="cd-btn accept" id="cdAccept" type="button">确认</button>
  </div>
</dialog>
<script>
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
    try { return JSON.parse(rawEl.value); }
    catch (e) { throw new Error('JSON 格式无效：' + e.message); }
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
    let body;
    try { body = buildBody(op, vals, rawEl); }
    catch (e) {
      outEl.classList.add('show', 'err');
      outEl.textContent = '请求未发送：' + e.message;
      return;
    }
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
</script>
<script>
/* ============================================================
   医院 · 健康页模块（2026-12-06 补全版）
   子页：总览 / 健康档案 / 健康记录 / 预约 / 药物·提醒 / 体征 /
         就诊历史 / 评估·医保。数据全走 /v1/health/*（含 059 扩展）。
   渲染策略：子页首次切入才拉数据并建 DOM；60s 内缓存，写操作后
   失效当前子页缓存；事件委托，无逐节点监听器。
   ============================================================ */
window.HospitalModule = (() => {
  "use strict";
  const RECORD_TYPES = [
    ["DIAGNOSIS", "诊断", "danger"], ["SYMPTOM", "症状", "warn"],
    ["ALLERGY", "过敏", "danger"], ["SURGERY", "手术", "accent"],
    ["MEDICATION_HISTORY", "用药史", "info"], ["IMMUNIZATION", "免疫", "ok"],
    ["FOLLOWUP", "随访", "info"], ["LAB_RESULT", "检验", "ok"],
    ["INSURANCE", "医保", "warn"], ["OTHER", "其他", ""],
  ];
  const APPT_STATUS = {
    SCHEDULED: ["待诊", "accent"], CONFIRMED: ["已确认", "info"],
    COMPLETED: ["已完成", "ok"], CANCELLED: ["已取消", ""], NO_SHOW: ["爽约", "danger"],
  };
  const MED_STATUS = {
    ACTIVE: ["在用", "ok"], COMPLETED: ["已完成", ""],
    PAUSED: ["暂停", "warn"], DISCONTINUED: ["停用", "danger"],
  };
  const VITAL_METRICS = [
    ["TEMPERATURE", "体温", "°C"], ["HEART_RATE", "心率", "次/分"],
    ["RESPIRATORY_RATE", "呼吸", "次/分"], ["BLOOD_OXYGEN", "血氧", "%"],
    ["BLOOD_GLUCOSE", "血糖", "mmol/L"], ["BLOOD_PRESSURE", "血压", "mmHg"],
    ["WEIGHT", "体重", "kg"], ["HEIGHT", "身高", "cm"],
    ["PAIN_SCALE", "疼痛评分", "分"], ["OTHER", "其他", ""],
  ];
  const VITAL_LABEL = Object.fromEntries(VITAL_METRICS.map(m => [m[0], m[1]]));
  const SLOT_LABELS = { MORNING: "上午", AFTERNOON: "下午", EVENING: "晚间" };
  const DOSE_OUTCOMES = { TAKEN: ["已服", "ok"], SKIPPED: ["跳过", "warn"], MISSED: ["漏服", "danger"], LATE: ["晚服", "warn"] };
  const VISIT_STAGES = [
    ["REGISTERED", "挂号"], ["TRIAGED", "分诊"], ["IN_CONSULT", "就诊"],
    ["PRESCRIBED", "开方"], ["DISPENSED", "取药"], ["FOLLOWUP_DUE", "复查"], ["CLOSED", "完成"],
  ];
  const VISIT_STAGE_LABEL = Object.fromEntries(VISIT_STAGES.map((s) => [s[0], s[1]]));
  const VISIT_STAGE_KIND = { REGISTERED: "accent", TRIAGED: "info", IN_CONSULT: "info", PRESCRIBED: "warn", DISPENSED: "ok", FOLLOWUP_DUE: "warn", CLOSED: "" };
  const VISIT_ACTIONS = {
    REGISTERED: [["triage", "分诊"]],
    TRIAGED: [["consult", "就诊"]],
    IN_CONSULT: [["prescribe", "开方"], ["close", "关闭"]],
    PRESCRIBED: [["dispense", "取药"], ["followup", "复查"], ["close", "关闭"]],
    DISPENSED: [["followup", "复查"], ["close", "关闭"]],
    FOLLOWUP_DUE: [["close", "关闭"]],
    CLOSED: [],
  };
  const SEVERITIES = ["MILD", "MODERATE", "SEVERE", "CRITICAL"];
  const SEVERITY_LABELS = { MILD: "轻度", MODERATE: "中度", SEVERE: "重度", CRITICAL: "危重" };
  const TTL = 60000;

  let root = null, opened = false, view = "overview";
  const cache = Object.create(null);
  let recordTypeFilter = "", medFilter = "ACTIVE", vitalFilter = "";

  /* ---- 基础 ---- */
  function owner() { return ownerDefault(); }
  function needOwner() {
    const o = owner();
    if (!o) throw new Error("请先在顶部工具栏填写 owner_entity_id 并保存");
    return o;
  }
  function authHeaders() {
    const h = { "Content-Type": "application/json" };
    const t = token();
    if (t) h["Authorization"] = "Bearer " + t;
    return h;
  }
  async function api(method, path, body) {
    const init = { method, headers: authHeaders() };
    if (body !== undefined) init.body = JSON.stringify(body);
    const resp = await fetch(path, init);
    const text = await resp.text();
    let data = null;
    try { data = JSON.parse(text); } catch (e) { data = text; }
    if (!resp.ok) {
      const d = data && data.detail !== undefined ? data.detail : text.slice(0, 200);
      throw new Error(typeof d === "string" ? d : JSON.stringify(d));
    }
    return data;
  }
  function qs(params) {
    const parts = [];
    for (const [k, v] of Object.entries(params || {})) {
      if (v !== undefined && v !== null && v !== "") parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(v));
    }
    return parts.length ? "?" + parts.join("&") : "";
  }
  function badge(text, kind) { return '<span class="hosp-badge ' + (kind || "") + '">' + esc(text) + "</span>"; }
  function fmtDT(iso) { return iso ? String(iso).replace("T", " ").slice(0, 16) : "—"; }
  function yuan(cents) { return "¥" + (Number(cents || 0) / 100).toFixed(2); }
  function nowIso() { return new Date().toISOString(); }
  function localToIso(v) { return v ? new Date(v).toISOString() : ""; }
  function todayStr() {
    const d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function nowLocalInput() {
    const d = new Date();
    return todayStr() + "T" + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }

  let noticeTimer = null;
  function say(msg, isErr) {
    const el = root && root.querySelector("#hospNotice");
    if (!el) return;
    el.textContent = msg || "";
    el.className = "hosp-note" + (isErr ? " hosp-err" : "");
    if (noticeTimer) clearTimeout(noticeTimer);
    if (msg && !isErr) noticeTimer = setTimeout(() => { el.textContent = ""; }, 6000);
  }
  function invalidate(v) { delete cache[v || view]; }

  /* ---- 总览 ---- */
  async function dataOverview() {
    const o = needOwner();
    return api("GET", "/v1/health/summary" + qs({ owner_entity_id: o }));
  }
  function htmlOverview(s) {
    const kpi = (k, v, sub) => '<div class="hosp-kpi"><div class="k">' + esc(k) + '</div><div class="v">' + esc(v) + '</div>' + (sub ? '<div class="s">' + esc(sub) + "</div>" : "") + "</div>";
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-kpis">'
      + kpi("健康记录", s.record_count, "只追加台账")
      + kpi("待诊预约", s.upcoming_appointment_count, "待诊 + 已确认")
      + kpi("在用药物", s.active_medication_count, "ACTIVE")
      + kpi("就诊历史", s.visit_count === null ? "未接入" : s.visit_count, s.visit_count === null ? "迁移 059 未应用" : "医疗就诊")
      + "</div>";
    const pipe = s.visit_pipeline || {};
    const inFlow = (pipe.TRIAGED || 0) + (pipe.IN_CONSULT || 0);
    if (s.visit_count !== null && s.visit_count !== undefined) {
      h += '<div class="hosp-kpis">'
        + kpi("诊疗中", inFlow, "分诊 + 就诊")
        + kpi("待取药", pipe.PRESCRIBED || 0, "已开方未取药")
        + kpi("待复查", pipe.FOLLOWUP_DUE || 0, "复查已安排")
        + kpi("待取处方", s.active_prescriptions === null ? "—" : s.active_prescriptions, "ACTIVE 处方")
        + "</div>";
    }
    const critAlerts = (s.vital_alerts || []).filter(a => a.alerts.some(x => x.level === "CRITICAL"));
    if (critAlerts.length) {
      h += '<div class="hosp-card" style="border-color:var(--t-risk)"><h3>⚠ 体征危重预警（' + critAlerts.length + "）</h3>";
      for (const a of critAlerts) {
        h += '<div class="hosp-row"><span class="grow">' + badge(a.label, "danger") + " <b>" + esc(a.display) + "</b> "
          + esc(a.alerts.filter(x => x.level === "CRITICAL").map(x => x.message).join("；")) + "</span></div>";
      }
      h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="vitals">去体征页</button></div></div>';
    }
    if (s.adherence_average !== null && s.adherence_average !== undefined) {
      h += '<div class="hosp-card"><h3>服药依从性</h3><div class="hosp-row"><span class="grow">近 30 天平均依从性 <b>'
        + Math.round(s.adherence_average * 100) + "%</b></span></div>"
        + '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="medications">去用药页</button></div></div>';
    }
    if (s.degraded && s.degraded.length) {
      h += '<div class="hosp-card"><span class="hosp-err">部分数据不可用（' + esc(s.degraded.join("、")) + '）——数据库迁移 059 可能尚未应用。</span></div>';
    }
    h += '<div class="hosp-card"><h3>健康档案</h3>';
    if (s.profile) {
      const p = s.profile;
      h += '<div class="hosp-row"><span class="grow">血型 ' + esc(p.blood_type || "—") + ' · 慢性病 ' + esc((p.chronic_conditions || []).join("、") || "无")
        + ' · 过敏 ' + esc((p.known_allergies || []).join("、") || "无") + '</span>'
        + '<span class="meta">' + esc(p.primary_institution || "") + (p.primary_doctor ? " · " + esc(p.primary_doctor) : "") + "</span></div>";
    } else {
      h += '<div class="hosp-empty">尚未建立健康档案。</div>';
    }
    h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="profile">去档案</button></div></div>';
    h += '<div class="hosp-card"><h3>近期预约</h3>';
    if (s.upcoming_appointments.length) {
      for (const a of s.upcoming_appointments) {
        h += '<div class="hosp-row"><span class="meta">' + esc(fmtDT(a.appointment_at)) + "</span>" + badge(SLOT_LABELS[a.time_slot] || a.time_slot, "info")
          + '<span class="grow">' + esc([a.department, a.doctor, a.institution].filter(Boolean).join(" · ") || "—") + "</span>"
          + badge((APPT_STATUS[a.status] || [a.status])[0], (APPT_STATUS[a.status] || ["", ""])[1]) + "</div>";
      }
    } else h += '<div class="hosp-empty">暂无待诊预约。</div>';
    h += "</div>";
    h += '<div class="hosp-card"><h3>在用药物</h3>';
    if (s.active_medications.length) {
      for (const m of s.active_medications) {
        const nd = m.next_dose ? (m.next_dose.today ? "今天 " : "明天 ") + m.next_dose.time : "无排期";
        h += '<div class="hosp-row"><span class="grow"><b>' + esc(m.name) + "</b> " + esc([m.dosage, m.frequency, m.route].filter(Boolean).join(" · ")) + "</span>"
          + '<span class="meta">下次服药：' + esc(nd) + "</span></div>";
      }
    } else h += '<div class="hosp-empty">暂无在用药物。</div>';
    h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="medications">去用药</button></div></div>';
    h += '<div class="hosp-card"><h3>最新体征</h3>';
    if (s.latest_vitals.length) {
      for (const v of s.latest_vitals) {
        h += '<div class="hosp-row"><span class="grow">' + badge(v.label || VITAL_LABEL[v.metric] || v.metric, "accent") + " <b>" + esc(v.display) + "</b></span>"
          + '<span class="meta">' + esc(fmtDT(v.measured_on)) + "</span></div>";
      }
    } else h += '<div class="hosp-empty">暂无体征记录。</div>';
    h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="vitals">去记体征</button></div></div>';
    h += "</div>";
    return h;
  }

  /* ---- 健康档案（含医生调用摘要） ---- */
  async function dataProfile() {
    const o = needOwner();
    const [profile, summary] = await Promise.all([
      api("GET", "/v1/health/profile/" + encodeURIComponent(o)),
      api("GET", "/v1/health/profile/" + encodeURIComponent(o) + "/clinical-summary")
        .catch(() => null),
    ]);
    return { profile, summary };
  }
  function htmlProfile(ctx) {
    const p = ctx.profile;
    const summary = ctx.summary;
    const v = (x) => esc(x == null ? "" : x);
    let h = '<div class="hosp-view"><div class="hosp-card"><h3>健康档案' + (p ? "" : "（尚未建立，填写后保存）") + "</h3>";
    h += '<form data-form="profile"><div class="hosp-form">'
      + '<label>血型<input name="blood_type" value="' + v(p && p.blood_type) + '" placeholder="A RhD阳性"/></label>'
      + '<label class="wide">慢性病（逗号分隔）<input name="chronic_conditions" value="' + v(p ? (p.chronic_conditions || []).join("，") : "") + '" placeholder="慢性胃炎，高血压"/></label>'
      + '<label class="wide">过敏（逗号分隔）<input name="known_allergies" value="' + v(p ? (p.known_allergies || []).join("，") : "") + '" placeholder="青霉素，海鲜"/></label>'
      + '<label class="wide">家族史（逗号分隔）<input name="family_history" value="' + v(p ? (p.family_history || []).join("，") : "") + '" placeholder="父亲：高血压，母亲：糖尿病"/></label>'
      + '<label class="wide">手术史（逗号分隔）<input name="surgical_history" value="' + v(p ? (p.surgical_history || []).join("，") : "") + '" placeholder="2019 阑尾切除术"/></label>'
      + '<label class="wide">体检报告（每行一条：日期|机构|摘要）<textarea name="checkup_reports" placeholder="2026-09-01|联合医院|年度体检未见重大异常">'
      + v(p ? (p.checkup_reports || []).map(r => [r.date, r.institution, r.summary].filter(Boolean).join("|")).join("\\n") : "") + "</textarea></label>"
      + '<label>常去机构<input name="primary_institution" value="' + v(p && p.primary_institution) + '"/></label>'
      + '<label>常去医生<input name="primary_doctor" value="' + v(p && p.primary_doctor) + '"/></label>'
      + '<label>紧急联系人<input name="emergency_contact_name" value="' + v(p && p.emergency_contact_name) + '"/></label>'
      + '<label>紧急联系电话<input name="emergency_contact_phone" value="' + v(p && p.emergency_contact_phone) + '"/></label>'
      + '<label class="wide">备注<textarea name="notes">' + v(p && p.notes) + "</textarea></label>"
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">保存档案</button>'
      + '<span class="hosp-note">PUT upsert：每人一份，重复保存覆盖。</span></div></form></div>';
    if (summary) {
      h += '<div class="hosp-card"><h3>医生调用摘要 <span class="hosp-note">（接诊时一次拉全：过敏 / 慢性病 / 近诊 / 在用药物 / 预警 / 待诊）</span></h3>';
      h += '<div class="hosp-row"><span class="grow">过敏：<b>' + esc((summary.allergies || []).join("、") || "无") + "</b></span></div>";
      h += '<div class="hosp-row"><span class="grow">慢性病：' + esc((summary.chronic_conditions || []).join("、") || "无") + "</span></div>";
      if ((summary.recent_diagnoses || []).length) {
        h += '<div class="hosp-row"><span class="grow">近诊：' + esc(summary.recent_diagnoses.map(d => (d.recorded_on || "") + " " + (d.title || "")).join("；")) + "</span></div>";
      }
      if ((summary.active_medications || []).length) {
        h += '<div class="hosp-row"><span class="grow">在用药物：' + esc(summary.active_medications.map(m => m.name + (m.dosage ? " " + m.dosage : "") + (m.frequency ? "（" + m.frequency + "）" : "")).join("、")) + "</span></div>";
      }
      for (const a of (summary.vital_alerts || [])) {
        h += '<div class="hosp-row"><span class="grow">' + badge("预警", "danger") + " " + esc(a.label) + " " + esc(a.display) + "：" + esc(a.alerts.map(x => x.message).join("；")) + "</span></div>";
      }
      if ((summary.upcoming_appointments || []).length) {
        h += '<div class="hosp-row"><span class="grow">待诊预约：' + esc(summary.upcoming_appointments.map(a => fmtDT(a.appointment_at) + " " + (a.department || "")).join("；")) + "</span></div>";
      }
      h += "</div>";
    }
    h += "</div>";
    return h;
  }

  /* ---- 健康记录 ---- */
  async function dataRecords() {
    const o = needOwner();
    return api("GET", "/v1/health/records" + qs({ owner_entity_id: o, record_type: recordTypeFilter, limit: 50 }));
  }
  function htmlRecords(data) {
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><div class="hosp-chips">'
      + '<button class="hosp-chip' + (recordTypeFilter === "" ? " active" : "") + '" data-act="rec-filter" data-type="">全部</button>'
      + RECORD_TYPES.map(t => '<button class="hosp-chip' + (recordTypeFilter === t[0] ? " active" : "") + '" data-act="rec-filter" data-type="' + t[0] + '">' + t[1] + "</button>").join("")
      + '</div></div>';
    h += '<div class="hosp-card"><h3>录入健康记录 <span class="hosp-note">（只追加；更正请录新记录）</span></h3>'
      + '<form data-form="record"><div class="hosp-form">'
      + '<label>类型<select name="record_type">' + RECORD_TYPES.map(t => '<option value="' + t[0] + '">' + t[1] + "</option>").join("") + "</select></label>"
      + '<label class="wide">标题<input name="title" required placeholder="如：急性胃炎复诊"/></label>'
      + '<label class="wide">描述<textarea name="description" placeholder="检查结果、医嘱…"></textarea></label>'
      + '<label>机构<input name="institution"/></label>'
      + '<label>科室<input name="department"/></label>'
      + '<label>记录日期<input type="date" name="recorded_on"/></label>'
      + '<label>发生日期<input type="date" name="occurred_on"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">录入</button></div></form></div>';
    h += '<div class="hosp-card"><h3>记录（' + data.count + "）</h3>";
    if (!data.items.length) h += '<div class="hosp-empty">暂无记录。</div>';
    for (const r of data.items) {
      const t = RECORD_TYPES.find(x => x[0] === r.record_type) || ["", r.record_type, ""];
      h += '<div class="hosp-row"><span class="grow">' + badge(t[1], t[2]) + " <b>" + esc(r.title) + "</b>"
        + '<div class="meta">' + esc([fmtDT(r.recorded_on ? r.recorded_on + "T00:00:00" : "") , r.institution, r.department].filter(x => x && x !== "—").join(" · ") || "—") + "</div></span>"
        + '<button class="hosp-btn" data-act="toggle" data-target="rd-' + esc(r.id) + '">详情</button></div>'
        + '<div class="hosp-detail" id="rd-' + esc(r.id) + '" hidden>' + esc(r.description || "（无描述）")
        + (r.source_ref ? "\\n来源：" + esc(r.source_ref) : "") + "</div>";
    }
    h += "</div></div>";
    return h;
  }

  /* ---- 预约 ---- */
  async function dataAppointments() {
    const o = needOwner();
    return api("GET", "/v1/health/appointments" + qs({ owner_entity_id: o, limit: 100 }));
  }
  function htmlAppointments(data) {
    const now = Date.now();
    const upcoming = data.items.filter(a => ["SCHEDULED", "CONFIRMED"].includes(a.status) && new Date(a.appointment_at).getTime() >= now)
      .sort((x, y) => new Date(x.appointment_at) - new Date(y.appointment_at));
    const history = data.items.filter(a => !upcoming.includes(a))
      .sort((x, y) => new Date(y.appointment_at) - new Date(x.appointment_at));
    const row = (a, editable) => {
      const st = APPT_STATUS[a.status] || [a.status, ""];
      let h = '<div class="hosp-row"><span class="meta">' + esc(fmtDT(a.appointment_at)) + "</span>"
        + badge(SLOT_LABELS[a.time_slot] || a.time_slot || "", "info")
        + '<span class="grow">' + esc([a.department, a.doctor, a.institution].filter(Boolean).join(" · ") || "—")
        + (a.note ? '<div class="meta">' + esc(a.note) + "</div>" : "") + "</span>"
        + badge(st[0], st[1]);
      if (editable) {
        h += '<span class="hosp-actions">';
        if (a.status === "SCHEDULED") h += '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="CONFIRMED">确认</button>';
        if (a.status === "SCHEDULED" || a.status === "CONFIRMED") {
          h += '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="COMPLETED">完成</button>'
            + '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="CANCELLED">取消</button>'
            + '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="NO_SHOW">爽约</button>'
            + '<button class="hosp-btn" data-act="toggle" data-target="ae-' + esc(a.id) + '">改期</button>';
        }
        h += "</span>";
      }
      h += "</div>";
      if (editable) {
        const dt = String(a.appointment_at).slice(0, 16);
        h += '<form class="hosp-form" data-form="appt-edit" data-id="' + esc(a.id) + '" id="ae-' + esc(a.id) + '" hidden style="margin:4px 0 8px">'
          + '<label>时间<input type="datetime-local" name="appointment_at" required value="' + esc(dt) + '"/></label>'
          + '<label>科室<input name="department" value="' + esc(a.department || "") + '"/></label>'
          + '<label>医生<input name="doctor" value="' + esc(a.doctor || "") + '"/></label>'
          + '<label>机构<input name="institution" value="' + esc(a.institution || "") + '"/></label>'
          + '<label class="wide">备注<input name="note" value="' + esc(a.note || "") + '"/></label>'
          + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">保存改期</button></div></form>';
      }
      return h;
    };
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><h3>新建预约</h3><form data-form="appt"><div class="hosp-form">'
      + '<label>时间<input type="datetime-local" name="appointment_at" required/></label>'
      + '<label>科室<input name="department" placeholder="消化内科"/></label>'
      + '<label>医生<input name="doctor"/></label>'
      + '<label>机构<input name="institution" placeholder="联合医院"/></label>'
      + '<label class="wide">备注<textarea name="note"></textarea></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">预约</button></div></form></div>';
    h += '<div class="hosp-card"><h3>待诊（' + upcoming.length + "）</h3>";
    if (!upcoming.length) h += '<div class="hosp-empty">没有待诊预约。</div>';
    for (const a of upcoming) h += row(a, true);
    h += "</div>";
    h += '<div class="hosp-card"><h3>历史（' + history.length + "）</h3>";
    if (!history.length) h += '<div class="hosp-empty">暂无历史预约。</div>';
    for (const a of history) h += row(a, false);
    h += "</div></div>";
    return h;
  }

  /* ---- 药物 · 提醒（含依从性） ---- */
  async function dataMedications() {
    const o = needOwner();
    const [meds, reminders, adherence] = await Promise.all([
      api("GET", "/v1/health/medications" + qs({ owner_entity_id: o, limit: 100 })),
      api("GET", "/v1/health/medications/reminders" + qs({ owner_entity_id: o, status: "ACTIVE", limit: 50 })),
      api("GET", "/v1/health/medications/adherence" + qs({ owner_entity_id: o, status: "ACTIVE", days: 30 }))
        .catch(() => ({ items: [], average_rate: null })),
    ]);
    return { meds, reminders, adherence };
  }
  function adherenceBadge(rate) {
    if (rate === null || rate === undefined) return badge("依从性 —", "");
    const pct = Math.round(rate * 100);
    const kind = pct >= 90 ? "ok" : pct >= 70 ? "warn" : "danger";
    return badge("依从性 " + pct + "%", kind);
  }
  function htmlMedications(ctx) {
    const meds = ctx.meds.items.filter(m => medFilter === "" || m.status === medFilter);
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><div class="hosp-chips">'
      + '<button class="hosp-chip' + (medFilter === "ACTIVE" ? " active" : "") + '" data-act="med-filter" data-f="ACTIVE">在用</button>'
      + '<button class="hosp-chip' + (medFilter === "" ? " active" : "") + '" data-act="med-filter" data-f="">全部</button>'
      + '</div></div>';
    h += '<div class="hosp-card"><h3>登记用药</h3><form data-form="med"><div class="hosp-form">'
      + '<label>药名<input name="name" required placeholder="奥美拉唑"/></label>'
      + '<label>剂量<input name="dosage" placeholder="20mg"/></label>'
      + '<label>频次<input name="frequency" list="freqList" placeholder="每日一次 / BID"/></label>'
      + '<datalist id="freqList"><option value="每日一次"><option value="每日两次"><option value="每日三次"><option value="QD"><option value="BID"><option value="TID"><option value="QID"></datalist>'
      + '<label>途径<input name="route" placeholder="口服"/></label>'
      + '<label>开始日期<input type="date" name="started_on" value="' + todayStr() + '"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">登记</button></div></form></div>';
    h += '<div class="hosp-card"><h3>用药提醒（ACTIVE）</h3>';
    if (!ctx.reminders.items.length) h += '<div class="hosp-empty">暂无在用药物。</div>';
    for (const r of ctx.reminders.items) {
      h += '<div class="hosp-row"><span class="grow"><b>' + esc(r.name) + "</b> " + esc([r.dosage, r.frequency, r.route].filter(Boolean).join(" · "))
        + '<div class="meta">' + (r.schedule.length ? "排期：" + r.schedule.join(" / ") : "频次无法解析，无排期")
        + (r.next_dose ? " · 下次：" + (r.next_dose.today ? "今天 " : "明天 ") + r.next_dose.time : "")
        + (r.days_remaining !== null && r.days_remaining !== undefined ? " · 剩余 " + r.days_remaining + " 天" : "") + "</div></span>";
      const taken = r.today_doses.filter(d => d.outcome === "TAKEN").length;
      if (r.today_doses.length) {
        h += '<span class="meta">今日：' + r.today_doses.map(d => {
          const o = DOSE_OUTCOMES[d.outcome] || [d.outcome, ""];
          return badge(o[0], o[1]);
        }).join(" ") + "（" + taken + "/" + r.today_doses.length + "）</span>";
      }
      h += '<span class="hosp-actions">'
        + '<button class="hosp-btn" data-act="dose" data-id="' + esc(r.medication_id) + '" data-outcome="TAKEN">已服</button>'
        + '<button class="hosp-btn" data-act="dose" data-id="' + esc(r.medication_id) + '" data-outcome="SKIPPED">跳过</button>'
        + "</span></div>";
    }
    h += "</div>";
    const adhByMed = {};
    for (const a of (ctx.adherence.items || [])) adhByMed[String(a.medication_id)] = a.adherence_rate;
    h += '<div class="hosp-card"><h3>药物清单（' + meds.length + "）"
      + (ctx.adherence.average_rate !== null && ctx.adherence.average_rate !== undefined
          ? ' <span class="hosp-note">平均依从性 ' + Math.round(ctx.adherence.average_rate * 100) + "%（近 30 天）</span>" : "")
      + "</h3>";
    if (!meds.length) h += '<div class="hosp-empty">暂无药物。</div>';
    for (const m of meds) {
      const st = MED_STATUS[m.status] || [m.status, ""];
      const fromRx = String(m.source_ref || "").startsWith("prescription:");
      h += '<div class="hosp-row"><span class="grow"><b>' + esc(m.name) + "</b> " + esc([m.dosage, m.frequency, m.route].filter(Boolean).join(" · "))
        + (fromRx ? " " + badge("处方", "info") : "")
        + '<div class="meta">开始 ' + esc(m.started_on || "—") + (m.ended_on ? " · 结束 " + esc(m.ended_on) : "") + "</div></span>"
        + (m.status === "ACTIVE" ? adherenceBadge(adhByMed[String(m.id)]) : "")
        + badge(st[0], st[1]);
      h += '<span class="hosp-actions">';
      if (m.status === "ACTIVE") h += '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="PAUSED">暂停</button>';
      if (m.status === "PAUSED") h += '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="ACTIVE">恢复</button>';
      if (m.status === "ACTIVE" || m.status === "PAUSED") {
        h += '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="COMPLETED">完成</button>'
          + '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="DISCONTINUED">停用</button>';
      }
      h += "</span></div>";
    }
    h += "</div>";
    h += '<div class="hosp-card"><h3>药费估算</h3><form data-form="cost"><div class="hosp-form">'
      + '<label>药物<select name="medication_id"><option value="">（手动频次）</option>'
      + ctx.meds.items.filter(m => m.status === "ACTIVE").map(m => '<option value="' + esc(m.id) + '">' + esc(m.name) + (m.frequency ? "（" + esc(m.frequency) + "）" : "") + "</option>").join("")
      + "</select></label>"
      + '<label>频次（覆盖）<input name="frequency" placeholder="留空用药物频次"/></label>'
      + '<label>单次价格（元）<input name="price" type="number" step="0.01" min="0" required placeholder="1.50"/></label>'
      + '<label>天数<input name="days" type="number" min="1" value="14" required/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">估算</button><span class="hosp-note" id="costOut"></span></div></form></div>';
    h += "</div>";
    return h;
  }

  /* ---- 体征（含异常预警） ---- */
  async function dataVitals() {
    const o = needOwner();
    const [vitals, alerts] = await Promise.all([
      api("GET", "/v1/health/vitals" + qs({ owner_entity_id: o, metric: vitalFilter, limit: 50 })),
      api("GET", "/v1/health/vitals/alerts" + qs({ owner_entity_id: o, days: 7 }))
        .catch(() => ({ items: [], critical_count: 0, warn_count: 0 })),
    ]);
    return { vitals, alerts };
  }
  function sparkSvg(points) {
    if (points.length < 2) return "";
    const min = Math.min(...points), max = Math.max(...points);
    const span = max - min || 1;
    const pts = points.map((v, i) => {
      const x = (i / (points.length - 1)) * 100;
      const y = 22 - ((v - min) / span) * 20;
      return x.toFixed(1) + "," + y.toFixed(1);
    }).join(" ");
    return '<svg class="hosp-spark" width="100%" height="28" viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden="true">'
      + '<polyline points="' + pts + '" fill="none" stroke="currentColor" stroke-width="1.2" style="color:var(--t-accent)"/></svg>';
  }
  function htmlVitals(ctx) {
    const data = ctx.vitals;
    const alerts = ctx.alerts || { items: [], critical_count: 0, warn_count: 0 };
    let h = '<div class="hosp-view">';
    if (alerts.items.length) {
      const crit = alerts.critical_count > 0;
      h += '<div class="hosp-card" style="border-color:' + (crit ? "var(--t-risk)" : "var(--t-warn)") + '"><h3>'
        + (crit ? "⚠ 体征预警（危重 " + alerts.critical_count + " 项）" : "⚠ 体征预警（注意 " + alerts.warn_count + " 项）") + "</h3>";
      for (const a of alerts.items) {
        const hasCrit = a.alerts.some(x => x.level === "CRITICAL");
        h += '<div class="hosp-row"><span class="grow">' + badge(a.label || VITAL_LABEL[a.metric] || a.metric, hasCrit ? "danger" : "warn")
          + ' <b style="font-family:var(--mono)">' + esc(a.display) + "</b> "
          + esc(a.alerts.map(x => x.message).join("；"))
          + '</span><span class="meta">' + esc(fmtDT(a.measured_on)) + "</span></div>";
      }
      h += '<div class="hosp-note">近 7 天异常读数；阈值仅供参考，持续异常请就医。</div></div>';
    }
    h += '<div class="hosp-card"><h3>记体征</h3><form data-form="vital"><div class="hosp-form">'
      + '<label>指标<select name="metric" id="vitalMetric">' + VITAL_METRICS.map(m => '<option value="' + m[0] + '">' + m[1] + "（" + m[2] + "）</option>").join("") + "</select></label>"
      + '<label>数值<input name="value" type="number" step="any" required placeholder="如 36.8"/></label>'
      + '<label>舒张压（血压用）<input name="secondary_value" type="number" step="any" placeholder="如 80"/></label>'
      + '<label>测量时间<input type="datetime-local" name="measured_on" value="' + nowLocalInput() + '"/></label>'
      + '<label class="wide">备注<input name="note" placeholder="晨起自测…"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">记录</button>'
      + '<span class="hosp-note">血压需填两个值；录入即评估预警；体征入只追加台账（体征标记）。</span></div></form></div>';
    const metrics = [...new Set(data.items.map(i => i.metric))];
    if (metrics.length > 1) {
      h += '<div class="hosp-card"><div class="hosp-chips">'
        + '<button class="hosp-chip' + (vitalFilter === "" ? " active" : "") + '" data-act="vital-filter" data-m="">全部</button>'
        + metrics.map(m => '<button class="hosp-chip' + (vitalFilter === m ? " active" : "") + '" data-act="vital-filter" data-m="' + esc(m) + '">' + esc(VITAL_LABEL[m] || m) + "</button>").join("")
        + "</div></div>";
    }
    const alertByVital = {};
    for (const a of alerts.items) {
      if (a.vital_id) alertByVital[String(a.vital_id)] = a.alerts.some(x => x.level === "CRITICAL") ? "danger" : "warn";
    }
    h += '<div class="hosp-card"><h3>体征记录（' + data.count + "）</h3>";
    if (!data.items.length) h += '<div class="hosp-empty">暂无体征记录。</div>';
    for (const it of data.items) {
      const ab = alertByVital[String(it.id)];
      h += '<div class="hosp-row"' + (ab ? ' style="border-left:3px solid ' + (ab === "danger" ? "var(--t-risk)" : "var(--t-warn)") + ';padding-left:8px"' : "") + '><span class="grow">'
        + badge(it.label || VITAL_LABEL[it.metric] || it.metric, ab || "accent")
        + ' <b style="font-family:var(--mono)">' + esc(it.display) + "</b>"
        + (it.note ? '<span class="meta"> · ' + esc(it.note) + "</span>" : "")
        + '<div class="meta">' + esc(fmtDT(it.measured_on)) + "</div></span></div>";
    }
    const trendMetric = vitalFilter || (data.items.length && data.items[0].metric);
    const numeric = data.items.filter(i => {
      if (!trendMetric || i.metric !== trendMetric) return false;
      return i.value !== null && i.value !== undefined;
    });
    if (numeric.length >= 2) {
      const points = numeric.slice().reverse().map(i => i.value);
      h += '<div class="hosp-card"><h3>趋势 · ' + esc(VITAL_LABEL[trendMetric] || trendMetric) + "（最近 " + points.length + " 次）</h3>" + sparkSvg(points) + "</div>";
    }
    h += "</div></div>";
    return h;
  }

  /* ---- 就诊流程（挂号→分诊→就诊→开方→取药→复查→关闭） ---- */
  async function dataVisits() {
    const o = needOwner();
    return api("GET", "/v1/health/visits" + qs({ owner_entity_id: o, limit: 50 }));
  }
  function rxItemRow() {
    return '<div class="hosp-row rx-item" style="padding:4px 0">'
      + '<input name="rx_name" placeholder="药名" style="flex:2;min-width:90px"/>'
      + '<input name="rx_dosage" placeholder="剂量" style="flex:1;min-width:60px"/>'
      + '<input name="rx_frequency" placeholder="频次" style="flex:1;min-width:60px"/>'
      + '<input name="rx_quantity" type="number" min="1" value="1" style="width:64px"/>'
      + "</div>";
  }
  function htmlVisits(data) {
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><h3>挂号 · 新建就诊 <span class="hosp-note">（新建即 REGISTERED，随后按阶段推进）</span></h3>'
      + '<form data-form="visit"><div class="hosp-form">'
      + '<label>就诊日期<input type="date" name="visited_on" value="' + todayStr() + '"/></label>'
      + '<label>机构<input name="institution" placeholder="联合医院"/></label>'
      + '<label>科室<input name="department"/></label>'
      + '<label>医生<input name="doctor"/></label>'
      + '<label class="wide">主诉<input name="complaint" placeholder="反酸、上腹痛三天"/></label>'
      + '<label>总费用（元）<input name="total" type="number" step="0.01" min="0" placeholder="0"/></label>'
      + '<label>医保报销（元）<input name="reimbursed" type="number" step="0.01" min="0" placeholder="0"/></label>'
      + '<label>自付（元）<input name="self_pay" type="number" step="0.01" min="0" placeholder="0"/></label>'
      + '<label class="wide">备注<input name="note"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">挂号</button></div></form></div>';
    h += '<div class="hosp-card"><h3>就诊流程（' + data.count + "）</h3>";
    if (!data.items.length) h += '<div class="hosp-empty">暂无就诊。点上方「挂号」开始一段就医链。</div>';
    for (const v of data.items) {
      const stage = v.visit_status || "REGISTERED";
      const stageIdx = VISIT_STAGES.findIndex((s) => s[0] === stage);
      h += '<div class="hosp-row"><span class="grow"><b>' + esc(v.visited_on) + "</b> "
        + esc([v.institution, v.department, v.doctor].filter(Boolean).join(" · ") || "—")
        + (v.diagnosis ? '<div class="meta">诊断：' + esc(v.diagnosis) + "</div>" : "")
        + (v.triage_note ? '<div class="meta">分诊：' + esc(v.triage_note) + "</div>" : "")
        + (stage === "FOLLOWUP_DUE" && v.followup_on ? '<div class="meta">复查日：' + esc(v.followup_on) + (v.followup_note ? " · " + esc(v.followup_note) : "") + "</div>" : "")
        + (v.total_cost_cents ? '<div class="meta">费用 ' + esc(yuan(v.total_cost_cents)) + "（自付 " + esc(yuan(v.self_pay_cents)) + "）</div>" : "")
        + '</span>'
        + '<span class="hosp-note">' + VISIT_STAGES.map((s, i) =>
            '<span style="opacity:' + (i <= stageIdx ? "1" : ".3") + (i === stageIdx ? ";font-weight:700" : "") + '">' + esc(s[1]) + "</span>"
          ).join('<span style="opacity:.3">→</span>') + "</span>"
        + '<span class="hosp-badge ' + (VISIT_STAGE_KIND[stage] || "") + '">' + esc(VISIT_STAGE_LABEL[stage] || stage) + "</span>"
        + '<button class="hosp-btn" data-act="visit-journey" data-id="' + esc(v.id) + '" data-target="vj-' + esc(v.id) + '">就医链</button></div>';
      const actions = VISIT_ACTIONS[stage] || [];
      h += '<div class="hosp-formrow" style="margin-top:2px">';
      {
        h += '<button class="hosp-btn" data-act="toggle" data-target="ve-' + esc(v.id) + '">费用 / 备注</button>';
        h += '<form class="hosp-form" data-form="visit-edit" data-id="' + esc(v.id) + '" id="ve-' + esc(v.id) + '" hidden style="margin:4px 0 8px;width:100%">'
          + '<label>就诊日期<input type="date" name="visited_on" value="' + esc(v.visited_on) + '"/></label>'
          + '<label>机构<input name="institution" value="' + esc(v.institution || "") + '"/></label>'
          + '<label>科室<input name="department" value="' + esc(v.department || "") + '"/></label>'
          + '<label>医生<input name="doctor" value="' + esc(v.doctor || "") + '"/></label>'
          + '<label class="wide">主诉<input name="complaint" value="' + esc(v.complaint || "") + '"/></label>'
          + '<label class="wide">诊断<input name="diagnosis" value="' + esc(v.diagnosis || "") + '"/></label>'
          + '<label class="wide">治疗方案<textarea name="treatment_plan">' + esc(v.treatment_plan || "") + "</textarea></label>"
          + '<label>总费用（元）<input name="total" type="number" step="0.01" value="' + (v.total_cost_cents / 100) + '"/></label>'
          + '<label>医保报销（元）<input name="reimbursed" type="number" step="0.01" value="' + (v.reimbursed_cents / 100) + '"/></label>'
          + '<label>自付（元）<input name="self_pay" type="number" step="0.01" value="' + (v.self_pay_cents / 100) + '"/></label>'
          + '<label class="wide">备注<input name="note" value="' + esc(v.note || "") + '"/></label>'
          + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">保存</button></div></form>';
      }
      if (actions.length) {
        for (const [act, label] of actions) {
          if (act === "dispense" || act === "close") {
            h += '<button class="hosp-btn' + (act === "dispense" ? " primary" : "") + '" data-act="visit-act" data-id="' + esc(v.id) + '" data-vact="' + act + '">' + label + "</button>";
          } else {
            h += '<button class="hosp-btn" data-act="toggle" data-target="va-' + esc(v.id) + "-" + act + '">' + label + "</button>";
          }
        }
      }
      h += "</div>";
      if (actions.length) {
        if (actions.some((a) => a[0] === "triage")) {
          h += '<form class="hosp-form" data-form="visit-triage" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-triage" hidden style="margin:4px 0 8px">'
            + '<label class="wide">分诊记录（症状 / 初步评估 / 实测体征）<textarea name="note"></textarea></label>'
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">确认分诊</button></div></form>';
        }
        if (actions.some((a) => a[0] === "consult")) {
          h += '<form class="hosp-form" data-form="visit-consult" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-consult" hidden style="margin:4px 0 8px">'
            + '<label>主诉<input name="complaint" value="' + esc(v.complaint || "") + '"/></label>'
            + '<label>诊断<input name="diagnosis" value="' + esc(v.diagnosis || "") + '"/></label>'
            + '<label class="wide">治疗方案<textarea name="treatment_plan">' + esc(v.treatment_plan || "") + "</textarea></label>"
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">确认就诊</button></div></form>';
        }
        if (actions.some((a) => a[0] === "prescribe")) {
          h += '<form class="hosp-form" data-form="visit-prescribe" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-prescribe" hidden style="margin:4px 0 8px">'
            + '<label>诊断<input name="diagnosis" value="' + esc(v.diagnosis || "") + '"/></label>'
            + '<div class="wide" style="grid-column:1/-1">'
            + '<div class="hosp-note" style="margin-bottom:4px">处方明细（药名 / 剂量 / 频次 / 数量）</div>'
            + '<div id="rxItems-' + esc(v.id) + '">' + rxItemRow() + "</div>"
            + '<button class="hosp-btn" type="button" data-act="rx-add-item" data-target="rxItems-' + esc(v.id) + '" style="margin-top:6px">＋ 添加药品</button>'
            + "</div>"
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">开方</button>'
            + '<span class="hosp-note">开方后进入「待取药」。</span></div></form>';
        }
        if (actions.some((a) => a[0] === "followup")) {
          h += '<form class="hosp-form" data-form="visit-followup" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-followup" hidden style="margin:4px 0 8px">'
            + '<label>复查日期<input type="date" name="followup_on" value="' + todayStr() + '"/></label>'
            + '<label class="wide">医嘱<input name="note" placeholder="四周后复查胃镜"/></label>'
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">安排复查</button></div></form>';
        }
      }
      h += '<div class="hosp-detail" id="vj-' + esc(v.id) + '" hidden></div>';
    }
    h += "</div></div>";
    return h;
  }

  /* ---- 评估 · 医保 ---- */
  function htmlTools() {
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><h3>病情分级评估</h3><form data-form="cond"><div class="hosp-form">'
      + '<label class="wide">病症<input name="condition" required placeholder="慢性胃炎"/></label>'
      + '<label>当前分级<select name="current_severity">' + SEVERITIES.map(s => '<option value="' + s + '">' + SEVERITY_LABELS[s] + " " + s + "</option>").join("") + "</select></label>"
      + '<label>拟评分级<select name="proposed_severity">' + SEVERITIES.map(s => '<option value="' + s + '">' + SEVERITY_LABELS[s] + " " + s + "</option>").join("") + "</select></label>"
      + '<label class="wide">备注<input name="note"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">评估</button>'
      + '<span class="hosp-note">恶化仅允许相邻档（跳档 409）；结果落 FOLLOWUP 台账。<span id="condOut"></span></span></div></form></div>';
    h += '<div class="hosp-card"><h3>医保报销测算</h3><form data-form="ins"><div class="hosp-form">'
      + '<label>总费用（元）<input name="total" type="number" step="0.01" min="0" required placeholder="300"/></label>'
      + '<label>报销比例（%）<input name="ratio" type="number" step="1" min="0" max="100" value="70" required/></label>'
      + '<label>起付线（元）<input name="deductible" type="number" step="0.01" min="0" value="0"/></label>'
      + '<label>年度封顶（元）<input name="cap" type="number" step="0.01" min="0" placeholder="可选"/></label>'
      + '<label>年度已用（元）<input name="used" type="number" step="0.01" min="0" value="0"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">测算</button>'
      + '<span class="hosp-note" id="insOut"></span></div></form></div>';
    h += "</div>";
    return h;
  }

  /* ---- 视图调度 ---- */
  const VIEWS = {
    overview: { label: "总览", fetch: dataOverview, html: htmlOverview },
    profile: { label: "健康档案", fetch: dataProfile, html: htmlProfile },
    records: { label: "健康记录", fetch: dataRecords, html: htmlRecords },
    appointments: { label: "预约", fetch: dataAppointments, html: htmlAppointments },
    medications: { label: "药物 · 提醒", fetch: dataMedications, html: htmlMedications },
    vitals: { label: "体征", fetch: dataVitals, html: htmlVitals },
    visits: { label: "就诊流程", fetch: dataVisits, html: htmlVisits },
    tools: { label: "评估 · 医保", fetch: null, html: htmlTools },
  };

  async function renderView(force) {
    const v = VIEWS[view];
    if (!root) return;
    const host = root.querySelector("#hospView");
    if (!host) return;
    const cached = cache[view];
    if (!force && cached && Date.now() - cached.ts < TTL) {
      host.innerHTML = cached.html;
      return;
    }
    host.innerHTML = '<div class="hosp-empty">加载中…</div>';
    const vKey = view;
    try {
      const data = v.fetch ? await v.fetch() : null;
      const html = v.html(data);
      cache[vKey] = { ts: Date.now(), html };
      /* 异步返回时用户可能已切走子页：只回写仍然可见的视图 */
      if (view === vKey && root.querySelector("#hospView")) {
        root.querySelector("#hospView").innerHTML = html;
      }
    } catch (err) {
      if (view === vKey && host.isConnected) {
        host.innerHTML = '<div class="hosp-card"><span class="hosp-err">' + esc(String(err && err.message || err)) + "</span></div>";
      }
    }
  }

  function setView(next) {
    view = next;
    renderSubnav();
    renderView(false);
  }

  function renderSubnav() {
    const nav = root.querySelector("#hospSubnav");
    if (!nav) return;
    nav.innerHTML = Object.entries(VIEWS).map(([id, v]) =>
      '<button class="' + (view === id ? "active" : "") + '" data-act="goto" data-view="' + id + '">' + esc(v.label) + "</button>"
    ).join("");
  }

  /* ---- 事件 ---- */
  function onClick(e) {
    const btn = e.target.closest("[data-act]");
    if (!btn || !root.contains(btn)) return;
    const act = btn.dataset.act;
    if (act === "goto") { setView(btn.dataset.view); return; }
    if (act === "refresh") { invalidate(); renderView(true); return; }
    if (act === "toggle") {
      const el = root.querySelector("#" + btn.dataset.target);
      if (el) el.hidden = !el.hidden;
      return;
    }
    if (act === "rec-filter") { recordTypeFilter = btn.dataset.type; invalidate("records"); renderView(true); return; }
    if (act === "med-filter") { medFilter = btn.dataset.f; invalidate("medications"); renderView(true); return; }
    if (act === "vital-filter") { vitalFilter = btn.dataset.m; invalidate("vitals"); renderView(true); return; }
    if (act === "appt-status") { void run(api("PATCH", "/v1/health/appointments/" + btn.dataset.id, { status: btn.dataset.status }), "预约状态已更新"); return; }
    if (act === "med-status") { void run(api("PATCH", "/v1/health/medications/" + btn.dataset.id, { status: btn.dataset.status }), "用药状态已更新"); return; }
    if (act === "dose") {
      void run(api("POST", "/v1/health/medications/" + btn.dataset.id + "/doses",
        { outcome: btn.dataset.outcome, taken_at: nowIso() }), "服药记录已写入");
      return;
    }
    if (act === "visit-act") {
      const id = btn.dataset.id;
      if (btn.dataset.vact === "dispense") {
        void run(api("POST", "/v1/health/visits/" + id + "/dispense"), "已取药：处方转为在用药物，提醒/依从性已生效");
      } else if (btn.dataset.vact === "close") {
        void run(api("POST", "/v1/health/visits/" + id + "/close"), "就诊已关闭");
      }
      return;
    }
    if (act === "visit-journey") { void loadJourney(btn.dataset.id, btn.dataset.target); return; }
    if (act === "rx-add-item") {
      const host = root.querySelector("#" + btn.dataset.target);
      if (host) host.insertAdjacentHTML("beforeend", rxItemRow());
      return;
    }
  }

  async function loadJourney(id, targetId) {
    const el = root.querySelector("#" + targetId);
    if (!el) return;
    el.hidden = false;
    el.textContent = "就医链加载中…";
    try {
      const j = await api("GET", "/v1/health/visits/" + encodeURIComponent(id) + "/journey");
      const rxText = j.prescriptions.length
        ? j.prescriptions.map((rx) => {
            const st = rx.status === "ACTIVE" ? "待取药" : rx.status === "DISPENSED" ? "已取药" : "已作废";
            const items = rx.items.map((i) => esc(i.name) + (i.dosage ? " " + esc(i.dosage) : "") + (i.dispensed ? " ✓" : "")).join("、");
            return esc(st) + "：" + items;
          }).join("；")
        : "无处方";
      const tl = j.timeline.length
        ? j.timeline.map((e) => esc(e.action) + " " + esc(fmtDT(e.created_at))).join(" → ")
        : "（无审计记录）";
      el.innerHTML = "<b>处方</b>：" + rxText + "<br><b>时间线</b>：" + tl;
    } catch (err) {
      el.innerHTML = '<span class="hosp-err">' + esc(String(err && err.message || err)) + "</span>";
    }
  }

  async function run(promise, okMsg) {
    try {
      await promise;
      invalidate();
      say(okMsg || "已保存");
      await renderView(true);
    } catch (err) {
      say(String(err && err.message || err), true);
    }
  }

  function formValues(form) {
    const out = {};
    new FormData(form).forEach((v, k) => {
      const s = String(v).trim();
      if (s !== "") out[k] = s;
    });
    return out;
  }
  function splitList(s) {
    return String(s || "").split(/[,，、;；]/).map(x => x.trim()).filter(Boolean);
  }

  async function onSubmit(e) {
    const form = e.target.closest("form[data-form]");
    if (!form || !root.contains(form)) return;
    e.preventDefault();
    const kind = form.dataset.form;
    const vals = formValues(form);
    try {
      if (kind === "profile") {
        const owner_id = needOwner();
        const checkup_reports = String(vals.checkup_reports || "").split("\\n")
          .map((line) => line.trim()).filter(Boolean)
          .map((line) => {
            const [date, institution, summary] = line.split("|").map((x) => (x || "").trim());
            return { date: date || null, institution: institution || null, summary: summary || line };
          });
        const body = {
          owner_entity_id: owner_id,
          blood_type: vals.blood_type || null,
          chronic_conditions: splitList(vals.chronic_conditions),
          known_allergies: splitList(vals.known_allergies),
          family_history: splitList(vals.family_history),
          surgical_history: splitList(vals.surgical_history),
          checkup_reports: checkup_reports,
          primary_institution: vals.primary_institution || null,
          primary_doctor: vals.primary_doctor || null,
          emergency_contact_name: vals.emergency_contact_name || null,
          emergency_contact_phone: vals.emergency_contact_phone || null,
          notes: vals.notes || null,
        };
        await run(api("PUT", "/v1/health/profile", body), "健康档案已保存");
      } else if (kind === "record") {
        vals.owner_entity_id = needOwner();
        await run(api("POST", "/v1/health/records", vals), "健康记录已录入");
      } else if (kind === "appt") {
        vals.owner_entity_id = needOwner();
        vals.appointment_at = localToIso(vals.appointment_at);
        await run(api("POST", "/v1/health/appointments", vals), "预约已创建");
      } else if (kind === "appt-edit") {
        const id = form.dataset.id;
        if (vals.appointment_at) vals.appointment_at = localToIso(vals.appointment_at);
        await run(api("PATCH", "/v1/health/appointments/" + id, vals), "预约已更新");
      } else if (kind === "med") {
        vals.owner_entity_id = needOwner();
        await run(api("POST", "/v1/health/medications", vals), "用药已登记");
      } else if (kind === "vital") {
        vals.owner_entity_id = needOwner();
        if (vals.value !== undefined) vals.value = Number(vals.value);
        if (vals.secondary_value !== undefined) vals.secondary_value = Number(vals.secondary_value);
        if (vals.measured_on) vals.measured_on = localToIso(vals.measured_on);
        await run(api("POST", "/v1/health/vitals", vals), "体征已记录");
      } else if (kind === "visit") {
        vals.owner_entity_id = needOwner();
        const body = {
          owner_entity_id: vals.owner_entity_id,
          visited_on: vals.visited_on || null,
          institution: vals.institution || null, department: vals.department || null,
          doctor: vals.doctor || null, complaint: vals.complaint || null,
          diagnosis: vals.diagnosis || null, treatment_plan: vals.treatment_plan || null,
          total_cost_cents: Math.round(Number(vals.total || 0) * 100),
          reimbursed_cents: Math.round(Number(vals.reimbursed || 0) * 100),
          self_pay_cents: Math.round(Number(vals.self_pay || 0) * 100),
          note: vals.note || null,
        };
        await run(api("POST", "/v1/health/visits", body), "就诊已登记");
      } else if (kind === "visit-edit") {
        const id = form.dataset.id;
        const body = {};
        if (vals.visited_on) body.visited_on = vals.visited_on;
        for (const k of ["institution", "department", "doctor", "complaint", "diagnosis", "treatment_plan", "note"]) {
          if (vals[k] !== undefined) body[k] = vals[k];
        }
        for (const [src, dst] of [["total", "total_cost_cents"], ["reimbursed", "reimbursed_cents"], ["self_pay", "self_pay_cents"]]) {
          if (vals[src] !== undefined) body[dst] = Math.round(Number(vals[src]) * 100);
        }
        await run(api("PATCH", "/v1/health/visits/" + id, body), "就诊已更新");
      } else if (kind === "visit-triage") {
        await run(api("POST", "/v1/health/visits/" + form.dataset.id + "/triage",
          { note: vals.note || null }), "已分诊");
      } else if (kind === "visit-consult") {
        await run(api("POST", "/v1/health/visits/" + form.dataset.id + "/consult",
          { complaint: vals.complaint || null, diagnosis: vals.diagnosis || null, treatment_plan: vals.treatment_plan || null }),
          "就诊已记录");
      } else if (kind === "visit-prescribe") {
        const id = form.dataset.id;
        const items = [];
        form.querySelectorAll(".rx-item").forEach((row) => {
          const get = (n) => {
            const el = row.querySelector('[name="rx_' + n + '"]');
            return el ? el.value.trim() : "";
          };
          const name = get("name");
          if (!name) return;
          items.push({
            name: name,
            dosage: get("dosage") || null,
            frequency: get("frequency") || null,
            quantity: Math.max(Number(get("quantity") || 1), 1),
          });
        });
        if (!items.length) { say("请至少填写一种药品", true); return; }
        const body = { items: items };
        const dg = form.querySelector('[name="diagnosis"]');
        if (dg && dg.value.trim()) body.diagnosis = dg.value.trim();
        await run(api("POST", "/v1/health/visits/" + id + "/prescribe", body), "已开方：进入待取药");
      } else if (kind === "visit-followup") {
        const body = { note: vals.note || null };
        if (vals.followup_on) body.followup_on = vals.followup_on;
        await run(api("POST", "/v1/health/visits/" + form.dataset.id + "/followup", body), "复查已安排");
      } else if (kind === "cond") {
        vals.owner_entity_id = needOwner();
        const res = await api("POST", "/v1/health/conditions/assess", vals);
        const map = { DETERIORATED: "恶化（相邻档）", IMPROVED: "好转", UNCHANGED: "持平" };
        const out = root.querySelector("#condOut");
        if (out) out.textContent = " → " + (map[res.transition] || res.transition) + " · 台账记录 " + String(res.record_id).slice(0, 8) + "…";
        invalidate();
        say("评估已落 FOLLOWUP 台账");
      } else if (kind === "cost") {
        const body = { price_per_dose_cents: Math.round(Number(vals.price || 0) * 100), days: Number(vals.days || 1) };
        if (vals.medication_id) body.medication_id = vals.medication_id;
        if (vals.frequency) body.frequency = vals.frequency;
        const res = await api("POST", "/v1/health/medications/cost-estimates", body);
        const out = root.querySelector("#costOut");
        if (out) out.textContent = " → 共 " + res.total_doses + " 次 · " + yuan(res.total_cost_cents);
        say("估算完成");
      } else if (kind === "ins") {
        const body = {
          total_cost_cents: Math.round(Number(vals.total || 0) * 100),
          coverage_ratio: Number(vals.ratio || 0) / 100,
          deductible_cents: Math.round(Number(vals.deductible || 0) * 100),
          used_cap_cents: Math.round(Number(vals.used || 0) * 100),
        };
        if (vals.cap) body.cap_cents = Math.round(Number(vals.cap) * 100);
        const res = await api("POST", "/v1/health/insurance/assess", body);
        const out = root.querySelector("#insOut");
        if (out) out.textContent = " → 可报 " + yuan(res.reimbursable_cents) + " · 自付 " + yuan(res.out_of_pocket_cents)
          + (res.remaining_cap_cents !== null && res.remaining_cap_cents !== undefined ? " · 封顶剩余 " + yuan(res.remaining_cap_cents) : "");
        say("测算完成");
      }
    } catch (err) {
      say(String(err && err.message || err), true);
    }
  }

  /* ---- 生命周期 ---- */
  function open() {
    if (!root) root = document.getElementById("hospital-module");
    if (!root) return;
    if (!opened) {
      opened = true;
      root.addEventListener("click", onClick);
      root.addEventListener("submit", onSubmit);
      root.innerHTML = '<div class="hosp-view">'
        + '<div class="hosp-subnav" id="hospSubnav" role="tablist"></div>'
        + '<div class="hosp-formrow" style="margin-top:0"><button class="hosp-btn" data-act="refresh">刷新当前页</button>'
        + '<span class="hosp-note" id="hospNotice" role="status" aria-live="polite"></span></div>'
        + '<div id="hospView"></div></div>';
      renderSubnav();
    }
    renderView(false);
  }
  function onToolbarSave() {
    for (const k of Object.keys(cache)) delete cache[k];
    if (root && root.closest(".panel") && root.closest(".panel").classList.contains("show")) {
      renderView(true);
    }
  }
  return { open, onToolbarSave, ensureMounted: open, setView };
})();
</script>

<script>
/* ===== 银行模块 · 页模块（懒加载） =====
 * 结构参考 astrbot_plugin_private_companion 的 pages/ 模块页 + CompanyModule：
 * 子页：账户（列表/详情/新建/记一笔/转账/冻结）/ 交易流水（筛选/冲销）/
 * 收支汇总（/v1/finance/summary）/ 账单（/statement 按月·分类·类型）/ 预算
 * （/v1/finance/budgets 限额+实时已用+超支预警）/ 信贷（/v1/finance/credit-lines
 * 授信额度 + /v1/finance/loans 贷款全生命周期：申请→审批→放款→还款→计息→
 * 结清/核销/违约）/ 对账（/v1/finance/reconciliation 账实核对）。
 * 063 起账户余额由账本触发器实时同步。样式 bk-* 前缀由 injectCss() 注入。
 * 渲染策略：首次点「银行 · 金融」才初始化；数据按子页懒加载并缓存；
 * 子页切换只切显隐；写操作后只重画当前视图，不整页重渲染。
 * 「高级操作」在面板 <details> 里复用配置驱动 ops（data-ops-for=finance）。
 */
window.BankModule = (function () {
  'use strict';

  var ACCOUNT_TYPES = {SAVINGS:'储蓄',CHECKING:'活期',CREDIT:'信贷',CREDIT_CARD:'信用卡',DIGITAL_WALLET:'数字钱包',INVESTMENT:'投资',LOAN:'贷款',ESCROW:'托管',OTHER:'其他'};
  var ACCOUNT_STATUSES = {ACTIVE:'正常',FROZEN:'冻结',CLOSED:'关闭'};
  var TX_TYPES = {INCOME:'收入',EXPENSE:'支出',TRANSFER:'转账',REFUND:'退款',PAYMENT:'付款',REVERSAL:'冲销',OTHER:'其他',TRANSFER_IN:'转入',LOAN_DISBURSE:'放款',LOAN_REPAYMENT:'还款'};
  var TX_IN = {INCOME:1,REFUND:1,TRANSFER_IN:1,LOAN_REPAYMENT:1};
  var TX_OUT = {EXPENSE:1,PAYMENT:1,TRANSFER:1,LOAN_DISBURSE:1};
  var CCY = {CNY:'¥',USD:'$',EUR:'€',HKD:'HK$',JPY:'¥',GBP:'£',CHF:'Fr',AUD:'A$',CAD:'C$'};
  var VIEWS = [['accounts','账户'],['tx','交易流水'],['summary','收支汇总'],['statement','账单'],['budgets','预算'],['credit','信贷'],['recon','对账']];
  var BUDGET_SCOPES = {CATEGORY:'分类',ACCOUNT:'账户',TOTAL:'总计'};
  var BUDGET_STATUSES = {ACTIVE:'生效',PAUSED:'暂停',CLOSED:'关闭'};
  var LOAN_TYPES = {TERM:'定期贷款',LINE:'循环额度',RECEIVABLE_PLEDGE:'应收质押',MORTGAGE:'抵押',FACTORING:'保理',OTHER:'其他'};
  var LOAN_STATUSES = {APPLIED:'申请中',UNDER_REVIEW:'审核中',APPROVED:'已审批',REJECTED:'已拒绝',DISBURSED:'已放款',REPAYING:'还款中',SETTLED:'已结清',DEFAULTED:'已违约',WRITTEN_OFF:'已核销'};
  var LOAN_STATUS_CLS = {APPLIED:'mut',UNDER_REVIEW:'warn',APPROVED:'info',REJECTED:'bad',DISBURSED:'ok',REPAYING:'ok',SETTLED:'mut',DEFAULTED:'bad',WRITTEN_OFF:'mut'};
  var CREDIT_LINE_STATUSES = {ACTIVE:'生效',FROZEN:'冻结',CLOSED:'关闭',EXPIRED:'过期'};

  var st = {
    inited:false, view:'accounts',
    accounts:null, acctMap:{}, selected:null, detail:null, detailId:null, balance:null, recent:null,
    tx:{items:[],count:0,offset:0,acct:'',type:'',tag:'',from:'',to:''},
    summary:null, sumFrom:'', sumTo:'',
    statement:null, stAcct:'', stGroup:'month', stFrom:'', stTo:'',
    budgets:null, budPeriod:'', budStatus:'',
    creditLines:null, loans:null, loanFilter:'', loanDetail:null, recon:null,
    loading:{}, error:'', loadedAt:0, rendered:{}, modalKind:''
  };

  /* ---- 基础工具 ---- */
  function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function zh(map,k){return map[k]||k||'—';}
  function shortId(id){return id?String(id).slice(0,8):'—';}
  function fmtTs(s){return s?String(s).replace('T',' ').slice(0,16):'—';}
  function sym(c){return CCY[c]||(c?esc(c)+' ':'');}
  function money(cents,currency){
    if(cents==null||!isFinite(Number(cents)))return '—';
    var n=Number(cents),neg=n<0,v=Math.abs(n)/100;
    return (neg?'-':'')+sym(currency)+v.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
  }
  function signed(cents,currency){
    var cls=cents>0?'in':(cents<0?'out':'zero');
    return '<span class="bk-amt '+cls+'">'+(cents>0?'+':'')+money(cents,currency)+'</span>';
  }
  function owner(){try{return ((window.ownerDefault?ownerDefault():'')||'').trim();}catch(e){return '';}}
  function tk(){try{return ((window.token?token():'')||'').trim();}catch(e){return '';}}
  function ownerQs(){var o=owner();return o?('?owner_entity_id='+encodeURIComponent(o)):'';}
  function g(id){return document.getElementById(id);}
  function val(id){var e=g(id);return e?String(e.value).trim():'';}
  function num(id){var v=val(id);return v===''?null:(isFinite(Number(v))?Number(v):null);}

  function api(method,path,body){
    var headers={'Content-Type':'application/json'};
    var t=tk();
    if(t)headers['Authorization']='Bearer '+t;
    var init={method:method,headers:headers};
    if(body!==undefined)init.body=JSON.stringify(body);
    return fetch(path,init).then(function(r){
      return r.text().then(function(txt){
        var d=null;
        try{d=JSON.parse(txt);}catch(e){d=txt;}
        if(!r.ok){
          var m='HTTP '+r.status;
          if(d&&typeof d==='object'&&d.detail!=null){
            m=(typeof d.detail==='string')?d.detail:JSON.stringify(d.detail);
          }
          var err=new Error(m);err.status=r.status;
          throw err;
        }
        return d;
      });
    });
  }

  function toast(msg,bad){
    var t=document.createElement('div');
    t.className='bk-toast '+(bad?'bad':'ok');
    t.textContent=msg;
    document.body.appendChild(t);
    setTimeout(function(){if(t.parentNode)t.parentNode.removeChild(t);},2800);
  }

  function cardHtml(inner){return '<div class="bk-card">'+inner+'</div>';}
  function loadingCard(){return cardHtml('<div class="bk-empty">加载中…</div>');}
  function errCard(){return cardHtml('<div class="bk-empty">加载失败：'+esc(st.error)+'（确认工具栏 Bearer token / owner_entity_id，或点「刷新」重试）</div>');}

  /* ---- 数据懒加载（带缓存） ---- */
  function ensure(key,path){
    if(st[key]!==null&&st[key]!==undefined)return Promise.resolve(st[key]);
    if(st.loading[key])return st.loading[key];
    st.loading[key]=api('GET',path).then(function(d){
      delete st.loading[key];
      st[key]=d;
      st.loadedAt=Date.now();
      return d;
    }).catch(function(e){
      delete st.loading[key];
      st.error=String((e&&e.message)||e);
      st.errorStatus=e&&e.status;
      paintBar();
      throw e;
    });
    return st.loading[key];
  }

  function ensureAccounts(){
    if(st.accounts)return Promise.resolve(st.accounts);
    return ensure('accounts','/v1/finance/accounts'+(owner()?ownerQs():'?limit=200')).then(function(d){
      st.accounts=(d&&d.items)||[];
      st.acctMap={};
      st.accounts.forEach(function(a){st.acctMap[a.id]=a;});
      return st.accounts;
    });
  }

  function acctName(id){var a=st.acctMap[id];return a?a.account_name:shortId(id);}

  /* 账本符号：INCOME/REFUND/TRANSFER_IN 流入，EXPENSE/PAYMENT/TRANSFER 流出，
     REVERSAL 取被冲销交易的反号（同页可查则取反，否则中性）。 */
  function txSign(t,pool){
    var ty=t.transaction_type;
    if(TX_IN[ty])return 1;
    if(TX_OUT[ty])return -1;
    if(ty==='REVERSAL'&&t.reverses_transaction_id&&pool){
      for(var i=0;i<pool.length;i++){
        if(pool[i].id===t.reverses_transaction_id){
          var rt=pool[i].transaction_type;
          if(TX_IN[rt])return -1;
          if(TX_OUT[rt])return 1;
        }
      }
    }
    return 0;
  }

  function txRow(t,pool,withAcct){
    var sign=txSign(t,pool);
    var cents=sign*(t.amount_cents||0);
    var tags=(t.tags||[]).map(function(x){return '<span class="bk-tag">'+esc(x)+'</span>';}).join('');
    var grp=t.transfer_group_id?'<span class="bk-badge info">转账</span>':'';
    var act=(t.transaction_type!=='REVERSAL')
      ?'<button class="bk-btn sm" data-rev="'+esc(t.id)+'" type="button">冲销</button>':'';
    return '<tr>'
      +'<td class="bk-nowrap bk-muted">'+esc(fmtTs(t.transaction_at))+'</td>'
      +'<td><span class="bk-tx bk-tx-'+esc(t.transaction_type)+'">'+esc(zh(TX_TYPES,t.transaction_type))+'</span>'+grp+'</td>'
      +'<td class="bk-num">'+(sign===0?'<span class="bk-amt zero">'+money(t.amount_cents,t.currency)+'</span>':signed(cents,t.currency))+'</td>'
      +'<td>'+esc(t.counterparty||'—')+'</td>'
      +'<td>'+esc(t.category||'—')+'</td>'
      +(withAcct?'<td>'+esc(acctName(t.account_id))+'</td>':'')
      +'<td>'+tags+'</td>'
      +'<td class="bk-muted">'+esc(t.note||'')+'</td>'
      +'<td>'+act+'</td>'
      +'</tr>';
  }

  function txTableHead(withAcct){
    return '<thead><tr><th>时间</th><th>类型</th><th class="bk-num">金额</th><th>对方</th><th>分类</th>'
      +(withAcct?'<th>账户</th>':'')+'<th>标签</th><th>备注</th><th></th></tr></thead>';
  }

  /* ---- 模态框 ---- */
  function openModal(kind,html){
    closeModal();
    st.modalKind=kind;
    var m=document.createElement('div');
    m.className='bk-modal';
    m.id='bk-modal';
    m.innerHTML='<div class="bk-sheet">'+html+'</div>';
    m.addEventListener('click',function(e){if(e.target===m)closeModal();});
    document.body.appendChild(m);
    document.addEventListener('keydown',modalEsc);
  }
  function modalEsc(e){if(e.key==='Escape')closeModal();}
  function closeModal(){
    var m=g('bk-modal');
    if(m&&m.parentNode)m.parentNode.removeChild(m);
    st.modalKind='';
    document.removeEventListener('keydown',modalEsc);
  }
  function sheetHead(title){return '<div class="bk-sheet-head"><strong>'+esc(title)+'</strong><button class="bk-btn sm" data-close type="button">关闭</button></div>';}

  /* ---- 动作：新建账户 ---- */
  function formNewAccount(){
    var typeOpts=Object.keys(ACCOUNT_TYPES).map(function(k){return '<option value="'+k+'">'+ACCOUNT_TYPES[k]+'</option>';}).join('');
    var stOpts=['ACTIVE','FROZEN','CLOSED'].map(function(k){return '<option value="'+k+'">'+ACCOUNT_STATUSES[k]+'</option>';}).join('');
    openModal('account',sheetHead('新建账户')
      +'<div class="bk-form">'
      +'<label>账户名 *<input id="bk-na-name" placeholder="如：招商储蓄卡"/></label>'
      +'<label>机构<input id="bk-na-inst" placeholder="如：招商银行"/></label>'
      +'<label>类型<select id="bk-na-type">'+typeOpts+'</select></label>'
      +'<label>币种<input id="bk-na-currency" value="CNY"/></label>'
      +'<label>初始余额（元）<input id="bk-na-bal" type="number" step="0.01" value="0"/></label>'
      +'<label>状态<select id="bk-na-status">'+stOpts+'</select></label>'
      +'<label>开户日<input id="bk-na-opened" type="date"/></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="account" type="button">创建</button></div>');
  }
  function submitNewAccount(){
    var name=val('bk-na-name');
    if(!name){toast('账户名必填',true);return;}
    var o=owner();
    if(!o){toast('请先在工具栏填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,account_name:name,
      institution:val('bk-na-inst')||null,
      account_type:val('bk-na-type')||'OTHER',
      currency:(val('bk-na-currency')||'CNY').toUpperCase(),
      balance_cents:Math.round((num('bk-na-bal')||0)*100)||0,
      status:val('bk-na-status')||'ACTIVE'};
    var opened=val('bk-na-opened');
    if(opened)body.opened_on=opened;
    api('POST','/v1/finance/accounts',body).then(function(){
      closeModal();toast('账户已创建');reloadAll();
    }).catch(function(e){toast('创建失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：记一笔 / 冲销 ---- */
  function formRecordTx(accountId,reverseOf){
    ensureAccounts().then(function(){
      var acctOpts=st.accounts.map(function(a){
        return '<option value="'+esc(a.id)+'"'+(a.id===accountId?' selected':'')+'>'+esc(a.account_name)+'（'+esc(a.currency)+'）</option>';
      }).join('');
      var typeOpts=['INCOME','EXPENSE','TRANSFER','REFUND','PAYMENT','REVERSAL','OTHER','TRANSFER_IN']
        .map(function(k){return '<option value="'+k+'">'+TX_TYPES[k]+'</option>';}).join('');
      var revId=reverseOf?reverseOf.id:'';
      var preType=reverseOf?'REVERSAL':'EXPENSE';
      var preAmt=reverseOf?(reverseOf.amount_cents/100).toFixed(2):'';
      var preNote=reverseOf?('冲销'+zh(TX_TYPES,reverseOf.transaction_type)+' '+(reverseOf.counterparty||'')):'';
      openModal('tx',sheetHead(reverseOf?'冲销交易':'记一笔')
        +'<input type="hidden" id="bk-tx-rev" value="'+esc(revId)+'"/>'
        +'<div class="bk-form">'
        +'<label>账户 *<select id="bk-tx-acct">'+acctOpts+'</select></label>'
        +'<label>类型 *<select id="bk-tx-type">'+typeOpts+'</select></label>'
        +'<label>金额（元）*<input id="bk-tx-amt" type="number" step="0.01" min="0" placeholder="0.00" value="'+preAmt+'"/></label>'
        +'<label>对方<input id="bk-tx-cp" placeholder="收款方 / 付款方"/></label>'
        +'<label>分类<input id="bk-tx-cat" placeholder="如：餐饮 / 工资"/></label>'
        +'<label>标签<input id="bk-tx-tags" placeholder="逗号分隔，如：日常,必要"/></label>'
        +'<label>时间<input id="bk-tx-at" type="datetime-local"/></label>'
        +'<label class="full">备注<textarea id="bk-tx-note" rows="2">'+esc(preNote)+'</textarea></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="tx" type="button">入账</button></div>');
      var typeSel=g('bk-tx-type');
      if(typeSel)typeSel.value=preType;
      if(accountId){var a=g('bk-tx-acct');if(a)a.value=accountId;}
    }).catch(function(e){toast('账户列表加载失败：'+((e&&e.message)||e),true);});
  }
  function localToIso(v){
    if(!v)return null;
    var d=new Date(v);
    return isNaN(d.getTime())?null:d.toISOString();
  }
  function submitRecordTx(){
    var accountId=val('bk-tx-acct');
    var type=val('bk-tx-type');
    var amt=num('bk-tx-amt');
    if(!accountId){toast('请选择账户',true);return;}
    if(!type){toast('请选择类型',true);return;}
    if(!(amt>0)){toast('金额需大于 0',true);return;}
    var acct=st.acctMap[accountId];
    var o=owner()||(acct?acct.owner_entity_id:'');
    if(!o){toast('无法确定 owner_entity_id',true);return;}
    var tags=val('bk-tx-tags');
    var body={owner_entity_id:o,account_id:accountId,transaction_type:type,
      amount_cents:Math.round(amt*100),
      currency:acct?acct.currency:'CNY',
      counterparty:val('bk-tx-cp')||null,
      category:val('bk-tx-cat')||null,
      tags:tags?tags.split(/[,，]/).map(function(s){return s.trim();}).filter(Boolean):[],
      note:val('bk-tx-note')||null};
    var at=localToIso(val('bk-tx-at'));
    if(at)body.transaction_at=at;
    var rev=val('bk-tx-rev');
    if(rev)body.reverses_transaction_id=rev;
    api('POST','/v1/finance/transactions',body).then(function(){
      closeModal();toast(type==='REVERSAL'?'冲销已追加（账本不改原文）':'已入账');reloadAll();
    }).catch(function(e){toast('入账失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：转账 ---- */
  function formTransfer(){
    ensureAccounts().then(function(){
      var active=st.accounts.filter(function(a){return a.status==='ACTIVE';});
      if(active.length<2){toast('需要至少两个正常（ACTIVE）账户才能转账',true);return;}
      var opts=active.map(function(a){return '<option value="'+esc(a.id)+'">'+esc(a.account_name)+'（'+esc(a.currency)+'）</option>';}).join('');
      openModal('transfer',sheetHead('转账（双分录）')
        +'<div class="bk-note">同 owner 账户间原子转账：源账户记 TRANSFER 流出，目的账户记 TRANSFER_IN 流入，共享一个转账组 id。</div>'
        +'<div class="bk-form">'
        +'<label>转出账户 *<select id="bk-tr-from">'+opts+'</select></label>'
        +'<label>转入账户 *<select id="bk-tr-to">'+opts+'</select></label>'
        +'<label>金额（元）*<input id="bk-tr-amt" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
        +'<label>分类<input id="bk-tr-cat" placeholder="如：转账"/></label>'
        +'<label class="full">备注<input id="bk-tr-note" placeholder="选填"/></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="transfer" type="button">确认转账</button></div>');
      var to=g('bk-tr-to');
      if(to&&active.length>1)to.value=active[1].id;
    }).catch(function(e){toast('账户加载失败：'+((e&&e.message)||e),true);});
  }
  function submitTransfer(){
    var from=val('bk-tr-from'),to=val('bk-tr-to');
    var amt=num('bk-tr-amt');
    if(!from||!to){toast('请选择转出与转入账户',true);return;}
    if(from===to){toast('转出与转入不能是同一账户',true);return;}
    if(!(amt>0)){toast('金额需大于 0',true);return;}
    var o=owner();
    var fa=st.acctMap[from];
    if(!o){toast('请先填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,from_account_id:from,to_account_id:to,
      amount_cents:Math.round(amt*100),
      currency:fa?fa.currency:'CNY',
      category:val('bk-tr-cat')||null,
      note:val('bk-tr-note')||null};
    api('POST','/v1/finance/transfers',body).then(function(d){
      closeModal();toast('转账成功：'+money(d.amount_cents,d.currency));reloadAll();
    }).catch(function(e){toast('转账失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：账户状态 ---- */
  function setStatus(id,status){
    api('PATCH','/v1/finance/accounts/'+id,{status:status}).then(function(){
      toast(status==='FROZEN'?'账户已冻结':'账户已恢复');reloadAll();
    }).catch(function(e){toast('更新失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：预算 ---- */
  function formBudget(){
    ensureAccounts().then(function(){
      var scopeOpts=['CATEGORY','ACCOUNT','TOTAL'].map(function(k){return '<option value="'+k+'">'+BUDGET_SCOPES[k]+'</option>';}).join('');
      var acctOpts='<option value="">（不限账户）</option>'+st.accounts.map(function(a){return '<option value="'+esc(a.id)+'">'+esc(a.account_name)+'</option>';}).join('');
      var period=st.budPeriod||new Date().toISOString().slice(0,7);
      openModal('budget',sheetHead('新建预算')
        +'<div class="bk-form">'
        +'<label>范围<select id="bk-bu-scope" onchange="BankModule.onScopeChange()">'+scopeOpts+'</select></label>'
        +'<label>月份 *<input id="bk-bu-period" type="month" value="'+esc(period)+'"/></label>'
        +'<label id="bk-bu-cat-wrap">分类<input id="bk-bu-cat" placeholder="如：餐饮（范围=分类时必填）"/></label>'
        +'<label id="bk-bu-acct-wrap">账户<select id="bk-bu-acct">'+acctOpts+'</select></label>'
        +'<label>限额（元）*<input id="bk-bu-limit" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
        +'<label>币种<input id="bk-bu-currency" value="CNY"/></label>'
        +'<label class="full">备注<input id="bk-bu-note" placeholder="选填"/></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="budget" type="button">创建</button></div>');
      onScopeChange();
    }).catch(function(e){toast('账户加载失败：'+((e&&e.message)||e),true);});
  }
  function onScopeChange(){
    var scope=val('bk-bu-scope');
    var cw=g('bk-bu-cat-wrap'),aw=g('bk-bu-acct-wrap');
    if(cw)cw.style.display=(scope==='CATEGORY')?'':'none';
    if(aw)aw.style.display=(scope==='ACCOUNT')?'':'none';
  }
  function submitBudget(){
    var scope=val('bk-bu-scope')||'CATEGORY';
    var period=val('bk-bu-period');
    var limit=num('bk-bu-limit');
    if(!period||!/^\\d{4}-\\d{2}$/.test(period)){toast('请选择月份（YYYY-MM）',true);return;}
    if(limit==null||limit<0){toast('请填写限额',true);return;}
    if(scope==='CATEGORY'&&!val('bk-bu-cat')){toast('分类范围需填写分类',true);return;}
    if(scope==='ACCOUNT'&&!val('bk-bu-acct')){toast('账户范围需选择账户',true);return;}
    var o=owner();
    if(!o){toast('请先填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,scope:scope,period:period,
      limit_cents:Math.round(limit*100),
      currency:(val('bk-bu-currency')||'CNY').toUpperCase(),
      note:val('bk-bu-note')||null};
    if(scope==='CATEGORY')body.category=val('bk-bu-cat');
    if(scope==='ACCOUNT')body.account_id=val('bk-bu-acct');
    api('POST','/v1/finance/budgets',body).then(function(){
      closeModal();toast('预算已创建');reloadAll();
    }).catch(function(e){toast('创建失败：'+((e&&e.message)||e),true);});
  }
  function patchBudget(id,patch){
    api('PATCH','/v1/finance/budgets/'+id,patch).then(function(){
      toast('预算已更新');reloadAll();
    }).catch(function(e){toast('更新失败：'+((e&&e.message)||e),true);});
  }
  function formEditBudget(b){
    openModal('editbudget',sheetHead('编辑预算 · '+esc(b.category||acctName(b.account_id)||BUDGET_SCOPES[b.scope]))
      +'<div class="bk-form">'
      +'<label>限额（元）<input id="bk-eb-limit" type="number" step="0.01" min="0" value="'+(b.limit_cents/100).toFixed(2)+'"/></label>'
      +'<label>状态<select id="bk-eb-status">'
      +['ACTIVE','PAUSED','CLOSED'].map(function(k){return '<option value="'+k+'"'+(k===b.status?' selected':'')+'>'+BUDGET_STATUSES[k]+'</option>';}).join('')
      +'</select></label>'
      +'<label class="full">备注<input id="bk-eb-note" value="'+esc(b.note||'')+'"/></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="editbudget" data-id="'+esc(b.id)+'" type="button">保存</button></div>');
  }
  function submitEditBudget(id){
    var limit=num('bk-eb-limit');
    var patch={};
    if(limit!=null)patch.limit_cents=Math.round(limit*100);
    patch.status=val('bk-eb-status')||undefined;
    var note=val('bk-eb-note');
    patch.note=note=== ''?null:note;
    patchBudget(id,patch);
  }

  /* ---- 外壳 ---- */
  function injectCss(){
    if(document.getElementById('bk-style'))return;
    var s=document.createElement('style');
    s.id='bk-style';
    s.textContent=[
      '.bk{display:flex;flex-direction:column;gap:12px;}',
      '.bk-bar{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;box-shadow:var(--shadow-sm);}',
      '.bk-nav{display:flex;gap:4px;flex-wrap:wrap;}',
      '.bk-nav button{font-size:12.5px;font-weight:500;border:1px solid transparent;background:transparent;color:var(--text-2);padding:6px 12px;border-radius:8px;cursor:pointer;font-family:inherit;}',
      '.bk-nav button:hover{background:var(--card-2);color:var(--text);}',
      '.bk-nav button.on{background:var(--accent-soft);color:var(--accent);font-weight:600;}',
      '.bk-meta{margin-left:auto;font-size:11.5px;color:var(--muted);display:flex;align-items:center;gap:8px;}',
      '.bk-btn{font-size:12px;border:1px solid var(--line);background:var(--card);color:var(--text-2);padding:5px 11px;border-radius:8px;cursor:pointer;font-family:inherit;}',
      '.bk-btn:hover{border-color:var(--line-strong);background:var(--card-2);color:var(--text);}',
      '.bk-btn.pri{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600;}',
      '.bk-btn.pri:hover{background:var(--accent-hi);border-color:var(--accent-hi);}',
      '.bk-btn.sm{font-size:11px;padding:3px 8px;}',
      '.bk-btn:disabled{opacity:.55;cursor:wait;}',
      '.bk-err{background:var(--danger-soft);border:1px solid var(--danger);color:var(--danger);border-radius:10px;padding:9px 12px;font-size:12.5px;}',
      '.bk-card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow-sm);}',
      '.bk-card h3{margin:0 0 10px;font-size:13.5px;font-weight:650;}',
      '.bk-card h3 .hint{font-weight:400;color:var(--muted);font-size:11.5px;margin-left:8px;}',
      '.bk-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;}',
      '.bk-acct{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:8px;box-shadow:var(--shadow-sm);cursor:pointer;transition:border-color .15s,box-shadow .15s,transform .15s;}',
      '.bk-acct:hover{border-color:var(--line-strong);box-shadow:var(--shadow-md);transform:translateY(-1px);}',
      '.bk-acct .top{display:flex;align-items:baseline;gap:8px;}',
      '.bk-acct .nm{font-size:14px;font-weight:650;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.bk-acct .inst{font-size:11.5px;color:var(--muted);}',
      '.bk-acct .bal{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:-.01em;}',
      '.bk-acct .meta{display:flex;gap:6px;flex-wrap:wrap;align-items:center;}',
      '.bk-acct .acts{display:flex;gap:6px;margin-top:2px;}',
      '.bk-badge{display:inline-block;font-size:10.5px;font-weight:600;padding:1px 7px;border-radius:6px;border:1px solid transparent;white-space:nowrap;}',
      '.bk-badge.type{color:var(--info);background:var(--info-soft);}',
      '.bk-badge.info{color:var(--info);background:var(--info-soft);}',
      '.bk-badge.ok{color:var(--ok);background:var(--ok-soft);}',
      '.bk-badge.warn{color:var(--warn);background:var(--warn-soft);}',
      '.bk-badge.bad{color:var(--danger);background:var(--danger-soft);}',
      '.bk-badge.mut{color:var(--muted);background:var(--card-2);}',
      '.bk-tx{display:inline-block;font-size:10.5px;font-weight:600;padding:1px 7px;border-radius:6px;white-space:nowrap;}',
      '.bk-tx-INCOME,.bk-tx-REFUND,.bk-tx-TRANSFER_IN{color:var(--ok);background:var(--ok-soft);}',
      '.bk-tx-EXPENSE,.bk-tx-PAYMENT,.bk-tx-TRANSFER{color:var(--danger);background:var(--danger-soft);}',
      '.bk-tx-REVERSAL{color:var(--warn);background:var(--warn-soft);}',
      '.bk-tx-OTHER{color:var(--muted);background:var(--card-2);}',
      '.bk-amt{font-variant-numeric:tabular-nums;font-weight:600;}',
      '.bk-amt.in{color:var(--ok);}.bk-amt.out{color:var(--danger);}.bk-amt.zero{color:var(--muted);}',
      '.bk-tag{display:inline-block;font-size:10px;color:var(--text-2);background:var(--card-2);border:1px solid var(--line);border-radius:5px;padding:0 5px;margin:1px 2px 1px 0;}',
      '.bk-table-wrap{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:auto;box-shadow:var(--shadow-sm);}',
      '.bk-table{width:100%;border-collapse:collapse;font-size:12.5px;}',
      '.bk-table th{text-align:left;font-size:11px;color:var(--muted);font-weight:600;padding:9px 12px;border-bottom:1px solid var(--line);white-space:nowrap;background:var(--card-2);position:sticky;top:0;}',
      '.bk-table td{padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top;}',
      '.bk-table tr:last-child td{border-bottom:0;}',
      '.bk-table tr:hover td{background:var(--card-2);}',
      '.bk-table .bk-num{text-align:right;white-space:nowrap;}',
      '.bk-table .bk-nowrap{white-space:nowrap;}',
      '.bk-table .bk-muted{color:var(--muted);}',
      '.bk-empty{color:var(--muted);font-size:12.5px;padding:18px 0;text-align:center;}',
      '.bk-kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;}',
      '.bk-kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;box-shadow:var(--shadow-sm);min-width:0;}',
      '.bk-kpi .k{font-size:11.5px;color:var(--muted);}',
      '.bk-kpi .v{font-size:18px;font-weight:700;margin-top:3px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;}',
      '.bk-kpi .v.in{color:var(--ok);}.bk-kpi .v.out{color:var(--danger);}',
      '.bk-kpi .s{font-size:11px;color:var(--muted);margin-top:2px;}',
      '.bk-filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;}',
      '.bk-filters select,.bk-filters input{font-size:12.5px;border:1px solid var(--line);border-radius:8px;padding:5px 9px;background:var(--card);color:var(--text);font-family:inherit;}',
      '.bk-filters select:focus,.bk-filters input:focus{outline:none;border-color:var(--accent);box-shadow:var(--ring);}',
      '.bk-bars{display:flex;flex-direction:column;gap:2px;}',
      '.bk-bar-row{display:grid;grid-template-columns:110px minmax(0,1fr) 120px;gap:8px;align-items:center;font-size:12px;padding:3px 0;}',
      '.bk-bar-row .lbl{color:var(--text-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.bk-bar-row .track{height:8px;border-radius:99px;background:var(--card-2);overflow:hidden;}',
      '.bk-bar-row .fill{height:100%;border-radius:99px;}',
      '.bk-bar-row .fill.in{background:var(--ok);}.bk-bar-row .fill.out{background:var(--danger);}',
      '.bk-bar-row .val{text-align:right;font-variant-numeric:tabular-nums;color:var(--text-2);}',
      '.bk-form{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;}',
      '.bk-form label{display:flex;flex-direction:column;gap:4px;font-size:11.5px;color:var(--muted);min-width:0;}',
      '.bk-form input,.bk-form select,.bk-form textarea{font-size:12.5px;border:1px solid var(--line);border-radius:8px;padding:6px 9px;background:var(--card);color:var(--text);font-family:inherit;width:100%;}',
      '.bk-form textarea{min-height:48px;resize:vertical;}',
      '.bk-form input:focus,.bk-form select:focus,.bk-form textarea:focus{outline:none;border-color:var(--accent);box-shadow:var(--ring);}',
      '.bk-form .full{grid-column:1/-1;}',
      '.bk-kv{display:grid;grid-template-columns:96px minmax(0,1fr);gap:4px 10px;font-size:12.5px;}',
      '.bk-kv .k{color:var(--muted);}.bk-kv .v{overflow-wrap:anywhere;}',
      '.bk-note{font-size:12px;color:var(--muted);line-height:1.6;margin-bottom:8px;}',
      '.bk-detail-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}',
      '.bk-detail-head .nm{font-size:15px;font-weight:650;}',
      '.bk-detail-head .sp{margin-left:auto;display:flex;gap:6px;}',
      '.bk-modal{position:fixed;inset:0;background:rgba(20,16,32,.45);display:flex;align-items:center;justify-content:center;z-index:60;padding:16px;}',
      '.bk-sheet{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow-lg);width:100%;max-width:480px;max-height:90vh;overflow:auto;padding:16px;display:flex;flex-direction:column;gap:12px;}',
      '.bk-sheet-head{display:flex;align-items:center;justify-content:space-between;gap:8px;}',
      '.bk-sheet-head strong{font-size:14px;}',
      '.bk-sheet-actions{display:flex;gap:8px;justify-content:flex-end;}',
      '.bk-toast{position:fixed;right:22px;bottom:22px;z-index:70;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow-lg);padding:10px 14px;font-size:12.5px;max-width:320px;}',
      '.bk-toast.ok{border-color:var(--ok);}.bk-toast.bad{border-color:var(--danger);}',
      '.bank-adv{margin-top:4px;}',
      '.bank-adv>summary{cursor:pointer;font-size:12.5px;color:var(--muted);padding:8px 2px;}',
      '@media (max-width:640px){.bk-bar-row{grid-template-columns:90px minmax(0,1fr) 96px;}}'
    ].join('');
    document.head.appendChild(s);
  }

  function buildShell(host){
    host.innerHTML='';
    var wrap=document.createElement('div');
    wrap.className='bk';
    var bar=document.createElement('div');
    bar.className='bk-bar';
    bar.innerHTML='<div class="bk-nav" id="bk-nav"></div>'
      +'<div class="bk-meta"><span id="bk-status"></span>'
      +'<button class="bk-btn" id="bk-refresh" type="button">刷新</button></div>';
    wrap.appendChild(bar);
    var err=document.createElement('div');
    err.className='bk-err';err.id='bk-err';err.hidden=true;
    wrap.appendChild(err);
    VIEWS.forEach(function(v){
      var d=document.createElement('div');
      d.className='bk-view';d.id='bk-v-'+v[0];
      if(v[0]!==st.view)d.hidden=true;
      wrap.appendChild(d);
    });
    host.appendChild(wrap);
    g('bk-nav').addEventListener('click',function(e){
      var b=e.target.closest('button[data-v]');
      if(b)showView(b.getAttribute('data-v'));
    });
    g('bk-refresh').addEventListener('click',function(){reloadAll();});
    /* 事件委托挂 document：模态框挂在 body 上（host 之外），需同时覆盖面板内
       按钮与模态框按钮；closest 限定只处理银行面板 / 银行模态的点击。 */
    document.addEventListener('click',function(e){
      var t=e.target;
      if(!t.closest)return;
      if(!t.closest('#bank-module')&&!t.closest('#bk-modal'))return;
      if(t.closest('[data-close]')){closeModal();return;}
      var act=t.closest('[data-act]');
      if(act){
        var kind=act.getAttribute('data-act');
        var aid=act.getAttribute('data-id');
        if(kind==='newaccount')formNewAccount();
        else if(kind==='newtransfer')formTransfer();
        else if(kind==='account')submitNewAccount();
        else if(kind==='tx')submitRecordTx();
        else if(kind==='transfer')submitTransfer();
        else if(kind==='budget')submitBudget();
        else if(kind==='editbudget')submitEditBudget(aid);
        else if(kind==='creditline')formNewCreditLine();
        else if(kind==='editcreditline')formEditCreditLine(aid);
        else if(kind==='submitcreditline')submitCreditLine(aid);
        else if(kind==='loan')formNewLoan();
        else if(kind==='submitloan')submitNewLoan();
        else if(kind==='submitapprove')submitApprove(aid);
        else if(kind==='submitreject')submitReject(aid);
        else if(kind==='submitrepay')submitRepay(aid);
        else if(kind==='submitsettle')submitSettle(aid);
        return;
      }
      var loanact=t.closest('[data-loanact]');
      if(loanact){
        loanAction(loanact.getAttribute('data-loanact'),loanact.getAttribute('data-id'));
        return;
      }
      var editcl=t.closest('[data-editcl]');
      if(editcl){formEditCreditLine(editcl.getAttribute('data-editcl'));return;}
      var openLoan=t.closest('[data-loan]');
      if(openLoan){openLoanDetail(openLoan.getAttribute('data-loan'));return;}
      var rev=t.closest('[data-rev]');
      if(rev){
        var id=rev.getAttribute('data-rev');
        var pool=st.tx.items;
        var found=null;
        for(var i=0;i<pool.length;i++){if(pool[i].id===id){found=pool[i];break;}}
        var rp=(st.recent&&st.recent.items)||[];
        if(!found){for(var j=0;j<rp.length;j++){if(rp[j].id===id){found=rp[j];break;}}}
        if(found)formRecordTx(found.account_id,found);
        return;
      }
      var rec=t.closest('[data-rec]');
      if(rec){formRecordTx(rec.getAttribute('data-rec'));return;}
      var openAcct=t.closest('[data-acct]');
      if(openAcct){openDetail(openAcct.getAttribute('data-acct'));return;}
      var stBtn=t.closest('[data-status]');
      if(stBtn){setStatus(stBtn.getAttribute('data-id'),stBtn.getAttribute('data-status'));return;}
      var eb=t.closest('[data-eb]');
      if(eb){
        var bid=eb.getAttribute('data-eb');
        var b=findBudget(bid);
        if(b)formEditBudget(b);
        return;
      }
    });
  }

  function paintBar(){
    var nav=g('bk-nav');
    if(nav){
      nav.innerHTML=VIEWS.map(function(v){
        return '<button type="button" data-v="'+v[0]+'"'+(st.view===v[0]?' class="on"':'')+'>'+v[1]+'</button>';
      }).join('');
    }
    var stEl=g('bk-status');
    if(stEl){
      var busy=Object.keys(st.loading).length>0;
      if(busy)stEl.textContent='加载中…';
      else if(st.error)stEl.textContent='加载失败';
      else stEl.textContent=(st.loadedAt?('已更新 '+new Date(st.loadedAt).toTimeString().slice(0,8)):'未加载');
    }
    var btn=g('bk-refresh');
    if(btn)btn.disabled=Object.keys(st.loading).length>0;
    var err=g('bk-err');
    if(err){
      err.hidden=!st.error;
      err.textContent=st.error?('银行模块数据加载失败：'+st.error+'（确认工具栏 Bearer token / owner_entity_id，或点「刷新」重试）'):'';
    }
  }

  function showView(name){
    st.view=name;
    VIEWS.forEach(function(v){
      var d=g('bk-v-'+v[0]);
      if(d)d.hidden=(v[0]!==name);
    });
    render();
  }

  function render(){
    var name=st.view;
    var box=g('bk-v-'+name);
    if(!box)return;
    if(st.rendered[name]){paintBar();return;}
    st.rendered[name]=true;
    var fn={accounts:vAccounts,tx:vTx,summary:vSummary,statement:vStatement,budgets:vBudgets,credit:vCredit,recon:vRecon}[name]||vAccounts;
    try{fn(box);}catch(e){
      box.innerHTML=cardHtml('<div class="bk-empty">渲染出错：'+esc(String((e&&e.message)||e))+'</div>');
    }
    paintBar();
  }

  function invalidate(){st.rendered={};render();}
  function reloadAll(){
    st.accounts=null;st.acctMap={};st.selected=null;st.detail=null;st.detailId=null;st.balance=null;st.recent=null;
    st.summary=null;st.statement=null;st.budgets=null;
    st.creditLines=null;st.loans=null;st.loanDetail=null;st.recon=null;
    st.tx={items:[],count:0,offset:0,acct:st.tx.acct,type:st.tx.type,tag:st.tx.tag,from:st.tx.from,to:st.tx.to};
    st.error='';st.loadedAt=0;
    invalidate();
  }

  function findBudget(id){
    if(!st.budgets)return null;
    var items=st.budgets.items||[];
    for(var i=0;i<items.length;i++){if(items[i].id===id)return items[i];}
    return null;
  }

  function bars(map,currency,labelMap){
    var entries=Object.keys(map||{}).map(function(k){return [k,map[k]];}).filter(function(e){return e[1]!==0;});
    if(!entries.length)return '<div class="bk-empty">暂无数据</div>';
    var max=1;
    entries.forEach(function(e){max=Math.max(max,Math.abs(e[1]));});
    entries.sort(function(a,b){return Math.abs(b[1])-Math.abs(a[1]);});
    return '<div class="bk-bars">'+entries.map(function(e){
      var k=e[0],v=e[1];
      var pct=Math.round(Math.abs(v)/max*100);
      var cls=v>0?'in':'out';
      var lbl=(labelMap&&labelMap[k])?labelMap[k]:k;
      return '<div class="bk-bar-row"><span class="lbl" title="'+esc(k)+'">'+esc(lbl)+'</span>'
        +'<span class="track"><span class="fill '+cls+'" style="width:'+pct+'%"></span></span>'
        +'<span class="val">'+signed(v,currency)+'</span></div>';
    }).join('')+'</div>';
  }

  /* ---- 视图：账户 ---- */
  function vAccounts(box){
    if(st.selected){vAccountDetail(box);return;}
    /* 错误优先于重试：accounts 从未加载成功时直接报错卡，
       避免 catch→invalidate→重渲染 的静默重试循环。 */
    if(st.error&&!st.accounts){box.innerHTML=errCard();return;}
    if(!st.accounts&&!st.loading.accounts){
      box.innerHTML=loadingCard();
      ensureAccounts().then(function(){invalidate();}).catch(function(){invalidate();});
      return;
    }
    var head=cardHtml('<div class="bk-detail-head"><h3 style="margin:0">账户<span class="hint">点击卡片看详情 / 余额 / 流水</span></h3>'
      +'<div class="sp"><button class="bk-btn" data-act="transfer" type="button">转账</button>'
      +'<button class="bk-btn pri" data-act="account" type="button">＋ 新建账户</button></div></div>');
    if(!st.accounts.length){
      box.innerHTML=head+cardHtml('<div class="bk-empty">暂无账户。点「＋ 新建账户」创建，或检查工具栏 owner_entity_id / token。</div>');
      return;
    }
    var cards=st.accounts.map(function(a){
      var stCls=a.status==='ACTIVE'?'ok':(a.status==='FROZEN'?'warn':'mut');
      return '<div class="bk-acct" data-acct="'+esc(a.id)+'">'
        +'<div class="top"><span class="nm">'+esc(a.account_name)+'</span><span class="inst">'+esc(a.institution||'—')+'</span></div>'
        +'<div class="bal">'+money(a.balance_cents,a.currency)+'</div>'
        +'<div class="meta"><span class="bk-badge type">'+esc(zh(ACCOUNT_TYPES,a.account_type))+'</span>'
        +'<span class="bk-badge '+stCls+'">'+esc(zh(ACCOUNT_STATUSES,a.status))+'</span>'
        +'<span class="inst">'+esc(a.currency)+(a.opened_on?(' · 开户 '+esc(a.opened_on)):'')+'</span></div>'
        +'<div class="acts"><button class="bk-btn sm" data-acct="'+esc(a.id)+'" type="button">详情</button>'
        +'<button class="bk-btn sm" data-rec="'+esc(a.id)+'" type="button">记一笔</button></div>'
        +'</div>';
    }).join('');
    /* V2：账户视图顶部 KPI 格（账户数 / 状态分布 / 分币种余额）——数据同源 st.accounts，只读展示 */
    var byCcy={},kAct=0,kFro=0,kClo=0;
    st.accounts.forEach(function(a){
      var c=a.currency||'CNY';
      byCcy[c]=(byCcy[c]||0)+(a.balance_cents||0);
      if(a.status==='ACTIVE')kAct++;else if(a.status==='FROZEN')kFro++;else kClo++;
    });
    var kpiHtml='<div class="bk-kpis" style="margin-bottom:12px">'
      +'<div class="bk-kpi"><div class="k">账户总数</div><div class="v">'+st.accounts.length+'</div>'
      +'<div class="s">正常 '+kAct+' · 冻结 '+kFro+' · 关闭 '+kClo+'</div></div>'
      +Object.keys(byCcy).slice(0,3).map(function(c){
        return '<div class="bk-kpi"><div class="k">余额 · '+esc(c)+'</div><div class="v">'+money(byCcy[c],c)+'</div></div>';
      }).join('')
      +'</div>';
    box.innerHTML=head+kpiHtml+'<div class="bk-grid">'+cards+'</div>';
  }

  var detailSeq=0;
  function openDetail(id){
    st.selected=id;st.detail=null;st.balance=null;st.recent=null;st.detailId=null;
    st.rendered={};
    render();
  }

  /* 详情加载用序号令牌防竞态：快速切换账户时丢弃旧请求的响应。 */
  function vAccountDetail(box){
    var id=st.selected;
    if(st.detailId===id&&st.detail){paintDetail(box);return;}
    var seq=++detailSeq;
    box.innerHTML=loadingCard();
    Promise.all([
      api('GET','/v1/finance/accounts/'+id),
      api('GET','/v1/finance/accounts/'+id+'/balance'),
      api('GET','/v1/finance/transactions?account_id='+encodeURIComponent(id)+'&limit=10')
    ]).then(function(res){
      if(seq!==detailSeq)return;
      st.detail=res[0];st.detailId=id;st.balance=res[1];st.recent=res[2];
      st.loadedAt=Date.now();
      invalidate();
    }).catch(function(e){
      if(seq!==detailSeq)return;
      st.error=String((e&&e.message)||e);
      invalidate();
    });
  }

  function paintDetail(box){
    if(st.error&&!st.detail){box.innerHTML=errCard();return;}
    var a=st.detail,b=st.balance,r=(st.recent&&st.recent.items)||[];
    var stCls=a.status==='ACTIVE'?'ok':(a.status==='FROZEN'?'warn':'mut');
    var rows=r.map(function(t){return txRow(t,r,false);}).join('')
      ||'<tr><td colspan="8" class="bk-empty">暂无交易</td></tr>';
    var netCls=(b&&b.transaction_net_cents>=0)?'in':'out';
    box.innerHTML=
      '<div class="bk-detail-head"><button class="bk-btn" data-back type="button">← 账户列表</button>'
      +'<span class="nm">'+esc(a.account_name)+'</span>'
      +'<span class="bk-badge type">'+esc(zh(ACCOUNT_TYPES,a.account_type))+'</span>'
      +'<span class="bk-badge '+stCls+'">'+esc(zh(ACCOUNT_STATUSES,a.status))+'</span>'
      +'<div class="sp"><button class="bk-btn" data-act="transfer" type="button">转账</button>'
      +'<button class="bk-btn pri" data-rec="'+esc(a.id)+'" type="button">记一笔</button>'
      +(a.status==='FROZEN'
        ?'<button class="bk-btn" data-status="ACTIVE" data-id="'+esc(a.id)+'" type="button">解冻</button>'
        :'<button class="bk-btn" data-status="FROZEN" data-id="'+esc(a.id)+'" type="button">冻结</button>')
      +'</div></div>'
      +'<div class="bk-kpis">'
      +'<div class="bk-kpi"><div class="k">存储余额</div><div class="v">'+money(b?b.balance_cents:a.balance_cents,b?b.currency:a.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">账本净额</div><div class="v '+netCls+'">'+(b?signed(b.transaction_net_cents,b.currency):'—')+'</div><div class="s">收支流水推算</div></div>'
      +'<div class="bk-kpi"><div class="k">交易笔数</div><div class="v">'+(b?b.transaction_count:0)+'</div></div>'
      +'</div>'
      +'<div class="bk-card"><h3>账户信息</h3><div class="bk-kv">'
      +kv('机构',a.institution||'—')+kv('币种',a.currency)+kv('开户日',a.opened_on||'—')
      +kv('分区',a.partition)+kv('可见性',a.visibility)+kv('确认',a.verification)
      +kv('可变性',a.mutability)+kv('现实模式',a.reality_mode)
      +kv('来源',a.source_type+(a.source_ref?(' · '+a.source_ref):''))
      +kv('创建',fmtTs(a.created_at))+kv('更新',fmtTs(a.updated_at))
      +'</div></div>'
      +'<div class="bk-card"><h3>最近交易<span class="hint">只追加账本 · 冲销以追加实现</span></h3>'
      +'<div class="bk-table-wrap"><table class="bk-table">'+txTableHead(false)+'<tbody>'+rows+'</tbody></table></div></div>';
    var back=box.querySelector('[data-back]');
    if(back)back.addEventListener('click',function(){st.selected=null;st.rendered={};render();});
  }
  function kv(k,v){return '<div class="k">'+esc(k)+'</div><div class="v">'+esc(v)+'</div>';}

  /* ---- 视图：交易流水 ---- */
  function vTx(box){
    if(st.error&&!st.accounts){box.innerHTML=errCard();return;}
    if(!st.accounts&&!st.loading.accounts){
      box.innerHTML=loadingCard();
      ensureAccounts().then(function(){invalidate();}).catch(function(){invalidate();});
      return;
    }
    var acctOpts='<option value="">全部账户</option>'+st.accounts.map(function(a){
      return '<option value="'+esc(a.id)+'"'+(a.id===st.tx.acct?' selected':'')+'>'+esc(a.account_name)+'</option>';
    }).join('');
    var typeOpts='<option value="">全部类型</option>'+Object.keys(TX_TYPES).map(function(k){
      return '<option value="'+k+'"'+(k===st.tx.type?' selected':'')+'>'+TX_TYPES[k]+'</option>';
    }).join('');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<select id="bk-tf-acct">'+acctOpts+'</select>'
      +'<select id="bk-tf-type">'+typeOpts+'</select>'
      +'<input id="bk-tf-tag" placeholder="标签" value="'+esc(st.tx.tag)+'"/>'
      +'<input id="bk-tf-from" type="date" value="'+esc(st.tx.from)+'" title="从"/>'
      +'<input id="bk-tf-to" type="date" value="'+esc(st.tx.to)+'" title="至"/>'
      +'<button class="bk-btn pri" id="bk-tf-go" type="button">查询</button>'
      +'<button class="bk-btn" id="bk-tf-reset" type="button">重置</button>'
      +'<span class="bk-meta" id="bk-tf-count"></span>'
      +'</div></div>'
      +'<div id="bk-tx-box"></div>';
    g('bk-tf-go').addEventListener('click',function(){
      st.tx.acct=val('bk-tf-acct');st.tx.type=val('bk-tf-type');st.tx.tag=val('bk-tf-tag');
      st.tx.from=val('bk-tf-from');st.tx.to=val('bk-tf-to');
      loadTx(0);
    });
    g('bk-tf-reset').addEventListener('click',function(){
      st.tx={items:[],count:0,offset:0,acct:'',type:'',tag:'',from:'',to:''};
      st.rendered={};render();
    });
    var txBox=g('bk-tx-box');
    if(!st.tx.items.length&&st.tx.offset===0){
      txBox.innerHTML=loadingCard();
      loadTx(0);
    }else{
      paintTx(txBox);
    }
  }

  function loadTx(offset){
    var qs=[];
    if(st.tx.acct)qs.push('account_id='+encodeURIComponent(st.tx.acct));
    if(st.tx.type)qs.push('transaction_type='+encodeURIComponent(st.tx.type));
    if(st.tx.tag)qs.push('tag='+encodeURIComponent(st.tx.tag));
    if(st.tx.from)qs.push('time_from='+encodeURIComponent(new Date(st.tx.from+'T00:00:00').toISOString()));
    if(st.tx.to)qs.push('time_to='+encodeURIComponent(new Date(st.tx.to+'T23:59:59').toISOString()));
    qs.push('limit=30');qs.push('offset='+offset);
    var box=g('bk-tx-box');
    if(box&&offset===0)box.innerHTML=loadingCard();
    api('GET','/v1/finance/transactions?'+qs.join('&')).then(function(d){
      st.tx.items=offset?st.tx.items.concat(d.items||[]):(d.items||[]);
      st.tx.count=d.count||0;
      st.tx.offset=offset+st.tx.items.length;
      st.loadedAt=Date.now();
      paintTx(g('bk-tx-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintTx(box){
    if(!box)return;
    if(!st.tx.items.length){
      box.innerHTML=cardHtml('<div class="bk-empty">没有匹配的交易。调整筛选条件后点「查询」。</div>');
      return;
    }
    var rows=st.tx.items.map(function(t){return txRow(t,st.tx.items,true);}).join('');
    var more=st.tx.items.length<st.tx.count
      ?'<div style="padding:10px;text-align:center"><button class="bk-btn" id="bk-tx-more" type="button">加载更多（剩余 '+(st.tx.count-st.tx.items.length)+' 笔）</button></div>'
      :'';
    box.innerHTML='<div class="bk-table-wrap"><table class="bk-table">'+txTableHead(true)+'<tbody>'+rows+'</tbody></table></div>'+more;
    var cnt=g('bk-tf-count');
    if(cnt)cnt.textContent='共 '+st.tx.count+' 笔 · 已显示 '+st.tx.items.length;
    var moreBtn=g('bk-tx-more');
    if(moreBtn)moreBtn.addEventListener('click',function(){loadTx(st.tx.offset);});
  }

  /* ---- 视图：收支汇总 ---- */
  function vSummary(box){
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<span class="bk-note" style="margin:0">owner：'+esc(owner()||'（未设置）')+'</span>'
      +'<input id="bk-sum-from" type="date" value="'+esc(st.sumFrom)+'" title="从"/>'
      +'<input id="bk-sum-to" type="date" value="'+esc(st.sumTo)+'" title="至"/>'
      +'<button class="bk-btn pri" id="bk-sum-go" type="button">查询</button>'
      +'</div></div>'
      +'<div id="bk-sum-box"></div>';
    g('bk-sum-go').addEventListener('click',function(){
      st.sumFrom=val('bk-sum-from');st.sumTo=val('bk-sum-to');
      st.summary=null;st.rendered={};
      loadSummary();
    });
    var sumBox=g('bk-sum-box');
    if(!st.summary){sumBox.innerHTML=loadingCard();loadSummary();}
    else paintSummary(sumBox);
  }

  function loadSummary(){
    var qs=owner()?ownerQs():'';
    if(st.sumFrom)qs+=(qs?'&':'?')+'time_from='+encodeURIComponent(new Date(st.sumFrom+'T00:00:00').toISOString());
    if(st.sumTo)qs+=(qs?'&':'?')+'time_to='+encodeURIComponent(new Date(st.sumTo+'T23:59:59').toISOString());
    var box=g('bk-sum-box');
    if(box)box.innerHTML=loadingCard();
    api('GET','/v1/finance/summary'+qs).then(function(d){
      st.summary=d;st.loadedAt=Date.now();
      paintSummary(g('bk-sum-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintSummary(box){
    if(!box)return;
    var d=st.summary;
    if(!d){box.innerHTML=cardHtml('<div class="bk-empty">暂无汇总数据</div>');return;}
    var acc=d.accounts||{},tx=d.transactions||{};
    var ccy=Object.keys(acc.balance_by_currency||{})[0]||'CNY';
    var balTotal=0;
    Object.keys(acc.balance_by_currency||{}).forEach(function(k){balTotal+=acc.balance_by_currency[k];});
    box.innerHTML=
      '<div class="bk-kpis">'
      +'<div class="bk-kpi"><div class="k">账户总数</div><div class="v">'+(acc.total||0)+'</div><div class="s">正常 '+(acc.active||0)+' · 冻结 '+(acc.frozen||0)+' · 关闭 '+(acc.closed||0)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">账户余额合计</div><div class="v">'+money(balTotal,ccy)+'</div><div class="s">按币种：'+esc(Object.keys(acc.balance_by_currency||{}).join(' / ')||'—')+'</div></div>'
      +'<div class="bk-kpi"><div class="k">总收入</div><div class="v in">'+money(tx.income_cents,ccy)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">总支出</div><div class="v out">'+money(tx.expense_cents,ccy)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">净额</div><div class="v '+((tx.net_cents||0)>=0?'in':'out')+'">'+signed(tx.net_cents||0,ccy)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">交易笔数</div><div class="v">'+(tx.count||0)+'</div></div>'
      +'</div>'
      +'<div class="bk-card"><h3>按类型<span class="hint"> signed 净额（含冲销）</span></h3>'+bars(tx.by_type,ccy,TX_TYPES)+'</div>'
      +'<div class="bk-card"><h3>按分类</h3>'+bars(tx.by_category,ccy,null)+'</div>';
  }

  /* ---- 视图：账单 ---- */
  function vStatement(box){
    if(st.error&&!st.accounts){box.innerHTML=errCard();return;}
    if(!st.accounts&&!st.loading.accounts){
      box.innerHTML=loadingCard();
      ensureAccounts().then(function(){invalidate();}).catch(function(){invalidate();});
      return;
    }
    var acctOpts='<option value="">选择账户…</option>'+st.accounts.map(function(a){
      return '<option value="'+esc(a.id)+'"'+(a.id===st.stAcct?' selected':'')+'>'+esc(a.account_name)+'</option>';
    }).join('');
    var groupOpts=[['month','按月'],['category','按分类'],['type','按类型']].map(function(g0){
      return '<option value="'+g0[0]+'"'+(g0[0]===st.stGroup?' selected':'')+'>'+g0[1]+'</option>';
    }).join('');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<select id="bk-st-acct">'+acctOpts+'</select>'
      +'<select id="bk-st-group">'+groupOpts+'</select>'
      +'<input id="bk-st-from" type="date" value="'+esc(st.stFrom)+'" title="从"/>'
      +'<input id="bk-st-to" type="date" value="'+esc(st.stTo)+'" title="至"/>'
      +'<button class="bk-btn pri" id="bk-st-go" type="button">生成账单</button>'
      +'</div></div>'
      +'<div id="bk-st-box"></div>';
    g('bk-st-go').addEventListener('click',function(){
      st.stAcct=val('bk-st-acct');st.stGroup=val('bk-st-group');
      st.stFrom=val('bk-st-from');st.stTo=val('bk-st-to');
      st.statement=null;
      loadStatement();
    });
    var stBox=g('bk-st-box');
    if(st.stAcct&&!st.statement){stBox.innerHTML=loadingCard();loadStatement();}
    else if(st.statement)paintStatement(stBox);
    else stBox.innerHTML=cardHtml('<div class="bk-empty">选择账户后点「生成账单」。</div>');
  }

  function loadStatement(){
    if(!st.stAcct){toast('请先选择账户',true);return;}
    var qs='?group_by='+encodeURIComponent(st.stGroup||'month');
    if(st.stFrom)qs+='&time_from='+encodeURIComponent(new Date(st.stFrom+'T00:00:00').toISOString());
    if(st.stTo)qs+='&time_to='+encodeURIComponent(new Date(st.stTo+'T23:59:59').toISOString());
    var box=g('bk-st-box');
    if(box)box.innerHTML=loadingCard();
    api('GET','/v1/finance/accounts/'+encodeURIComponent(st.stAcct)+'/statement'+qs).then(function(d){
      st.statement=d;st.loadedAt=Date.now();
      paintStatement(g('bk-st-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintStatement(box){
    if(!box)return;
    var d=st.statement;
    if(!d){box.innerHTML=cardHtml('<div class="bk-empty">暂无账单数据</div>');return;}
    var groups=d.groups||[];
    var groupLabel={month:'月份',category:'分类',type:'类型'}[d.group_by]||'分组';
    var labelMap=d.group_by==='type'?TX_TYPES:null;
    var rows=groups.map(function(gr){
      var lbl=labelMap&&labelMap[gr.key]?labelMap[gr.key]:gr.key;
      return '<tr><td>'+esc(lbl)+'</td>'
        +'<td class="bk-num bk-amt in">'+money(gr.income_cents,d.currency)+'</td>'
        +'<td class="bk-num bk-amt out">'+money(gr.expense_cents,d.currency)+'</td>'
        +'<td class="bk-num">'+signed(gr.net_cents,d.currency)+'</td>'
        +'<td class="bk-num bk-muted">'+gr.count+'</td></tr>';
    }).join('')||'<tr><td colspan="5" class="bk-empty">该时间范围内没有交易</td></tr>';
    box.innerHTML=
      '<div class="bk-kpis">'
      +'<div class="bk-kpi"><div class="k">存储余额</div><div class="v">'+money(d.balance_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">收入</div><div class="v in">'+money(d.income_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">支出</div><div class="v out">'+money(d.expense_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">净额</div><div class="v '+((d.net_cents||0)>=0?'in':'out')+'">'+signed(d.net_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">交易笔数</div><div class="v">'+d.transaction_count+'</div></div>'
      +'</div>'
      +'<div class="bk-card"><h3>账单明细<span class="hint">按'+esc(groupLabel)+'分组</span></h3>'
      +'<div class="bk-table-wrap"><table class="bk-table"><thead><tr><th>'+esc(groupLabel)+'</th><th class="bk-num">收入</th><th class="bk-num">支出</th><th class="bk-num">净额</th><th class="bk-num">笔数</th></tr></thead><tbody>'+rows+'</tbody></table></div></div>';
  }

  /* ---- 视图：预算 ---- */
  function vBudgets(box){
    var periodOpts='<option value="">全部月份</option>';
    var now=new Date();
    for(var i=0;i<12;i++){
      var dt=new Date(now.getFullYear(),now.getMonth()-i,1);
      var p=dt.toISOString().slice(0,7);
      periodOpts+='<option value="'+p+'"'+(p===st.budPeriod?' selected':'')+'>'+p+'</option>';
    }
    var statusOpts='<option value="">全部状态</option>'+['ACTIVE','PAUSED','CLOSED'].map(function(k){
      return '<option value="'+k+'"'+(k===st.budStatus?' selected':'')+'>'+BUDGET_STATUSES[k]+'</option>';
    }).join('');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<span class="bk-note" style="margin:0">owner：'+esc(owner()||'（未设置）')+'</span>'
      +'<select id="bk-bu-period-f">'+periodOpts+'</select>'
      +'<select id="bk-bu-status-f">'+statusOpts+'</select>'
      +'<button class="bk-btn pri" id="bk-bu-new" type="button">＋ 新建预算</button>'
      +'<span class="bk-meta" id="bk-bu-count"></span>'
      +'</div></div>'
      +'<div id="bk-bu-box"></div>';
    g('bk-bu-new').addEventListener('click',formBudget);
    g('bk-bu-period-f').addEventListener('change',function(){st.budPeriod=val('bk-bu-period-f');st.budgets=null;loadBudgets();});
    g('bk-bu-status-f').addEventListener('change',function(){st.budStatus=val('bk-bu-status-f');st.budgets=null;loadBudgets();});
    if(!st.budgets&&!st.loading.budgets){
      g('bk-bu-box').innerHTML=loadingCard();
      loadBudgets();
    }else{
      paintBudgets(g('bk-bu-box'));
    }
  }

  function loadBudgets(){
    var qs=owner()?ownerQs():'';
    if(st.budPeriod)qs+=(qs?'&':'?')+'period='+encodeURIComponent(st.budPeriod);
    if(st.budStatus)qs+=(qs?'&':'?')+'status='+encodeURIComponent(st.budStatus);
    var box=g('bk-bu-box');
    if(box)box.innerHTML=loadingCard();
    api('GET','/v1/finance/budgets'+qs).then(function(d){
      st.budgets=d;st.loadedAt=Date.now();
      paintBudgets(g('bk-bu-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintBudgets(box){
    if(!box)return;
    var d=st.budgets;
    if(!d){box.innerHTML=cardHtml('<div class="bk-empty">暂无预算数据</div>');return;}
    var items=d.items||[];
    var cnt=g('bk-bu-count');
    if(cnt)cnt.textContent='共 '+d.count+' 条';
    if(!items.length){
      box.innerHTML=cardHtml('<div class="bk-empty">该月份暂无预算。点「＋ 新建预算」设置分类 / 账户 / 总限额。</div>');
      return;
    }
    var cards=items.map(function(b){
      var usage=b.usage_pct;
      var alert=b.alert_level||'OK';
      var over=(alert==='EXCEEDED');
      var warn=(alert==='WARN');
      var pctW=usage==null?0:Math.min(100,Math.round(usage));
      var stCls=b.status==='ACTIVE'?'ok':(b.status==='PAUSED'?'warn':'mut');
      var scopeDesc=b.scope==='CATEGORY'?('分类 · '+esc(b.category||'—'))
        :(b.scope==='ACCOUNT'?('账户 · '+esc(acctName(b.account_id))):'总计');
      var alertBadge=over?'<span class="bk-badge bad">超支预警</span>'
        :(warn?'<span class="bk-badge warn">接近上限</span>':'');
      var fillCls=over?'out':(warn?'warn':'in');
      return '<div class="bk-card">'
        +'<div class="bk-detail-head"><strong>'+scopeDesc+'</strong>'
        +'<span class="bk-badge '+stCls+'">'+esc(zh(BUDGET_STATUSES,b.status))+'</span>'
        +'<span class="bk-badge mut">'+esc(b.period)+'</span>'
        +alertBadge
        +'<div class="sp"><button class="bk-btn sm" data-eb="'+esc(b.id)+'" type="button">编辑</button></div></div>'
        +'<div class="bk-kpis" style="margin-top:10px">'
        +'<div class="bk-kpi"><div class="k">限额</div><div class="v">'+money(b.limit_cents,b.currency)+'</div></div>'
        +'<div class="bk-kpi"><div class="k">已用</div><div class="v out">'+money(b.spent_cents,b.currency)+'</div></div>'
        +'<div class="bk-kpi"><div class="k">剩余</div><div class="v '+((b.remaining_cents||0)>=0?'in':'out')+'">'+money(b.remaining_cents,b.currency)+'</div></div>'
        +'<div class="bk-kpi"><div class="k">使用率</div><div class="v">'+(usage==null?'—':usage+'%')+'</div></div>'
        +'</div>'
        +'<div class="bk-bar-row" style="margin-top:8px"><span class="lbl"></span>'
        +'<span class="track"><span class="fill '+fillCls+'" style="width:'+pctW+'%"></span></span>'
        +'<span class="val">'+(usage==null?'—':usage+'%')+'</span></div>'
        +(b.note?('<div class="bk-note" style="margin-top:6px">'+esc(b.note)+'</div>'):'')
        +'</div>';
    }).join('');
    box.innerHTML='<div class="bk-grid">'+cards+'</div>';
  }

  /* ---- 视图：信贷（授信额度 + 贷款全生命周期，062/063） ---- */
  function ensureCreditLines(){
    if(st.creditLines)return Promise.resolve(st.creditLines);
    return ensure('creditLines','/v1/finance/credit-lines'+(owner()?ownerQs():'?limit=200'));
  }
  function ensureLoans(){
    if(st.loans)return Promise.resolve(st.loans);
    return ensure('loans','/v1/finance/loans'+(owner()?ownerQs():'?limit=200'));
  }
  function findLoan(id){
    if(!st.loans)return null;
    var items=st.loans.items||[];
    for(var i=0;i<items.length;i++){if(items[i].id===id)return items[i];}
    return null;
  }
  function findCreditLine(id){
    if(!st.creditLines)return null;
    var items=st.creditLines.items||[];
    for(var i=0;i<items.length;i++){if(items[i].id===id)return items[i];}
    return null;
  }
  /* 写操作（授信/贷款）后：清空两类缓存并整块重画；贷款详情打开时保持详情。 */
  function afterLoanChange(){
    st.loans=null;st.creditLines=null;st.rendered={};
    render();
  }

  function loanActionsHtml(l){
    var acts=[];
    if(l.status==='APPLIED'||l.status==='UNDER_REVIEW'){
      acts.push('<button class="bk-btn sm" data-loanact="approve" data-id="'+esc(l.id)+'" type="button">审批</button>');
      acts.push('<button class="bk-btn sm" data-loanact="reject" data-id="'+esc(l.id)+'" type="button">拒绝</button>');
    }
    if(l.status==='APPROVED'){
      acts.push('<button class="bk-btn sm pri" data-loanact="disburse" data-id="'+esc(l.id)+'" type="button">放款</button>');
    }
    if(l.status==='DISBURSED'||l.status==='REPAYING'){
      acts.push('<button class="bk-btn sm" data-loanact="repay" data-id="'+esc(l.id)+'" type="button">还款</button>');
      acts.push('<button class="bk-btn sm" data-loanact="accrue" data-id="'+esc(l.id)+'" type="button">计息</button>');
      acts.push('<button class="bk-btn sm" data-loanact="default" data-id="'+esc(l.id)+'" type="button">违约</button>');
      acts.push('<button class="bk-btn sm" data-loanact="settle" data-id="'+esc(l.id)+'" type="button">结清</button>');
    }
    if(l.status==='DEFAULTED'){
      acts.push('<button class="bk-btn sm" data-loanact="accrue" data-id="'+esc(l.id)+'" type="button">计息</button>');
      acts.push('<button class="bk-btn sm" data-loanact="settle" data-id="'+esc(l.id)+'" type="button">结清/核销</button>');
    }
    return acts.join('');
  }

  function vCredit(box){
    if(st.error&&!st.creditLines&&!st.loans){box.innerHTML=errCard();return;}
    if(!st.creditLines||!st.loans){
      if(st.loading.creditLines||st.loading.loans){box.innerHTML=loadingCard();return;}
      box.innerHTML=loadingCard();
      Promise.all([ensureCreditLines(),ensureLoans()]).then(function(){invalidate();})
        .catch(function(){invalidate();});
      return;
    }
    if(st.loanDetail){vLoanDetail(box);return;}
    var lines=st.creditLines.items||[];
    var loans=st.loans.items||[];
    var shown=st.loanFilter?loans.filter(function(l){return l.status===st.loanFilter;}):loans;
    var head=cardHtml('<div class="bk-detail-head"><h3 style="margin:0">信贷 · 贷款<span class="hint">授信额度 → 申请 → 审批 → 放款 → 还款 → 结清；放款占用额度、还款/结清释放，超额审批拦截</span></h3>'
      +'<div class="sp"><button class="bk-btn" data-act="creditline" type="button">＋ 新建授信</button>'
      +'<button class="bk-btn pri" data-act="loan" type="button">＋ 新建贷款申请</button></div></div>');
    var linesHtml;
    if(!lines.length){
      linesHtml=cardHtml('<div class="bk-empty">暂无授信额度。点「＋ 新建授信」给借款方设总限额（放款占用 / 还款释放 / 超额拦截）。</div>');
    }else{
      linesHtml='<div class="bk-grid">'+lines.map(function(cl){
        var stCls=cl.status==='ACTIVE'?'ok':(cl.status==='FROZEN'?'warn':'mut');
        var usedPct=cl.limit_cents>0?Math.min(100,Math.round(cl.used_cents/cl.limit_cents*100)):0;
        var fillCls=usedPct>=90?'out':(usedPct>=70?'warn':'in');
        return '<div class="bk-card">'
          +'<div class="bk-detail-head"><strong>'+esc(cl.line_name)+'</strong>'
          +'<span class="bk-badge '+stCls+'">'+esc(zh(CREDIT_LINE_STATUSES,cl.status))+'</span>'
          +'<div class="sp"><button class="bk-btn sm" data-editcl="'+esc(cl.id)+'" type="button">编辑</button></div></div>'
          +'<div class="bk-kpis" style="margin-top:10px">'
          +'<div class="bk-kpi"><div class="k">额度</div><div class="v">'+money(cl.limit_cents,cl.currency)+'</div></div>'
          +'<div class="bk-kpi"><div class="k">已用</div><div class="v '+(cl.used_cents>0?'out':'')+'">'+money(cl.used_cents,cl.currency)+'</div></div>'
          +'<div class="bk-kpi"><div class="k">可用</div><div class="v in">'+money(cl.available_cents,cl.currency)+'</div></div>'
          +'</div>'
          +'<div class="bk-bar-row" style="margin-top:8px"><span class="lbl">占用率</span>'
          +'<span class="track"><span class="fill '+fillCls+'" style="width:'+usedPct+'%"></span></span>'
          +'<span class="val">'+usedPct+'%</span></div>'
          +(cl.expires_on?('<div class="bk-note" style="margin-top:6px">到期：'+esc(cl.expires_on)+'</div>'):'')
          +(cl.note?('<div class="bk-note" style="margin-top:4px">'+esc(cl.note)+'</div>'):'')
          +'</div>';
      }).join('')+'</div>';
    }
    var filterOpts='<option value="">全部状态</option>'+Object.keys(LOAN_STATUSES).map(function(k){
      return '<option value="'+k+'"'+(st.loanFilter===k?' selected':'')+'>'+LOAN_STATUSES[k]+'</option>';}).join('');
    var rows=shown.map(function(l){
      var stCls=LOAN_STATUS_CLS[l.status]||'mut';
      var cl=l.credit_line_id?findCreditLine(l.credit_line_id):null;
      return '<tr>'
        +'<td><a href="javascript:void(0)" data-loan="'+esc(l.id)+'" style="color:var(--accent);text-decoration:none;font-weight:600">'+esc(l.loan_name)+'</a>'
        +'<div class="bk-muted" style="font-size:11px">'+esc(zh(LOAN_TYPES,l.loan_type))+(cl?(' · '+esc(cl.line_name)):'')+'</div></td>'
        +'<td><span class="bk-badge '+stCls+'">'+esc(zh(LOAN_STATUSES,l.status))+'</span></td>'
        +'<td class="bk-num">'+money(l.principal_cents,l.currency)+'</td>'
        +'<td class="bk-num">'+(l.approved_cents?money(l.approved_cents,l.currency):'—')+'</td>'
        +'<td class="bk-num">'+(l.outstanding_principal_cents?money(l.outstanding_principal_cents,l.currency):'—')+'</td>'
        +'<td class="bk-num">'+(l.outstanding_interest_cents?money(l.outstanding_interest_cents,l.currency):'—')+'</td>'
        +'<td class="bk-num bk-muted">'+(l.interest_rate_bp?(l.interest_rate_bp/100)+'%':'—')+'</td>'
        +'<td class="bk-nowrap">'+loanActionsHtml(l)+'</td>'
        +'</tr>';
    }).join('');
    var loansHtml=cardHtml('<div class="bk-filters" style="margin-bottom:10px">'
      +'<span class="bk-note" style="margin:0">贷款</span>'
      +'<select id="bk-loan-status-f">'+filterOpts+'</select>'
      +'<span class="bk-meta">显示 '+shown.length+' / '+loans.length+' 笔</span></div>'
      +(shown.length
        ?('<div class="bk-table-wrap"><table class="bk-table"><thead><tr>'
          +'<th>贷款</th><th>状态</th><th class="bk-num">本金</th><th class="bk-num">核准</th>'
          +'<th class="bk-num">未结本金</th><th class="bk-num">未结利息</th><th class="bk-num">利率</th><th>操作</th>'
          +'</tr></thead><tbody>'+rows+'</tbody></table></div>')
        :'<div class="bk-empty">'+(loans.length?'该状态下暂无贷款。':'暂无贷款。点「＋ 新建贷款申请」走 申请→审批→放款→还款→结清 全流程。')+'</div>'));
    box.innerHTML=head+linesHtml+'<div style="margin-top:12px">'+loansHtml+'</div>';
    var f=g('bk-loan-status-f');
    if(f)f.addEventListener('change',function(){st.loanFilter=val('bk-loan-status-f');invalidate();});
  }

  function openLoanDetail(id){
    st.loanDetail=id;
    st.rendered={};
    render();
  }

  function vLoanDetail(box){
    var l=findLoan(st.loanDetail);
    if(!l){st.loanDetail=null;invalidate();return;}
    var stCls=LOAN_STATUS_CLS[l.status]||'mut';
    var cl=l.credit_line_id?findCreditLine(l.credit_line_id):null;
    box.innerHTML=cardHtml('<div class="bk-detail-head">'
      +'<button class="bk-btn sm" id="bk-loan-back" type="button">← 返回</button>'
      +'<span class="nm" style="margin-left:8px">'+esc(l.loan_name)+'</span>'
      +'<span class="bk-badge '+stCls+'">'+esc(zh(LOAN_STATUSES,l.status))+'</span>'
      +'<div class="sp">'+loanActionsHtml(l)+'</div></div>'
      +'<div class="bk-kpis" style="margin-top:10px">'
      +'<div class="bk-kpi"><div class="k">本金</div><div class="v">'+money(l.principal_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">核准额</div><div class="v">'+(l.approved_cents?money(l.approved_cents,l.currency):'—')+'</div></div>'
      +'<div class="bk-kpi"><div class="k">未结本金</div><div class="v '+(l.outstanding_principal_cents>0?'out':'')+'">'+money(l.outstanding_principal_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">未结利息</div><div class="v">'+money(l.outstanding_interest_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">已还本金</div><div class="v in">'+money(l.total_repaid_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">已还利息</div><div class="v">'+money(l.total_interest_paid_cents,l.currency)+'</div></div>'
      +'</div>'
      +'<div class="bk-card" style="margin-top:10px"><h3>贷款信息</h3><div class="bk-kv">'
      +kv('类型',zh(LOAN_TYPES,l.loan_type))
      +kv('年利率',l.interest_rate_bp?((l.interest_rate_bp/100)+'%（'+l.interest_rate_bp+'bp）'):'—')
      +kv('期限',l.term_months?(l.term_months+' 个月'):'—')
      +kv('授信额度',cl?cl.line_name:(l.credit_line_id?shortId(l.credit_line_id):'未挂'))
      +kv('放款账户',l.disbursement_account_id?acctName(l.disbursement_account_id):'未设')
      +kv('还款账户',l.repayment_account_id?acctName(l.repayment_account_id):'未设')
      +kv('质押应收',money(l.pledged_receivables_cents,l.currency))
      +kv('担保/质押',l.collateral_description||'—')
      +kv('申请时间',fmtTs(l.applied_at))
      +kv('审批时间',fmtTs(l.decided_at))
      +kv('放款时间',fmtTs(l.disbursed_at))
      +kv('结清时间',fmtTs(l.settled_at))
      +kv('备注',l.note||'—')
      +'</div>'
      +(l.decision_note?('<div class="bk-note" style="margin-top:8px">决定备注：'+esc(l.decision_note)+'</div>'):'')
      +'</div>'
      +'<div class="bk-card" style="margin-top:10px"><h3>该贷款账本流水<span class="hint">放款/还款落账（LOAN_DISBURSE / LOAN_REPAYMENT）</span></h3>'
      +'<div id="bk-loan-tx"><div class="bk-empty">加载中…</div></div></div>');
    var back=g('bk-loan-back');
    if(back)back.addEventListener('click',function(){st.loanDetail=null;st.rendered={};render();});
    api('GET','/v1/finance/transactions?loan_id='+encodeURIComponent(l.id)+'&limit=20').then(function(d){
      var txBox=g('bk-loan-tx');
      if(!txBox)return;
      var items=d.items||[];
      if(!items.length){
        txBox.innerHTML='<div class="bk-empty">暂无账本流水（未设放款/还款账户，或尚无放款/还款）。</div>';
        return;
      }
      txBox.innerHTML='<div class="bk-table-wrap"><table class="bk-table"><thead><tr>'
        +'<th>时间</th><th>类型</th><th class="bk-num">金额</th><th>账户</th><th>备注</th></tr></thead><tbody>'
        +items.map(function(t){
          var sign=TX_IN[t.transaction_type]?1:(TX_OUT[t.transaction_type]?-1:0);
          return '<tr><td class="bk-nowrap bk-muted">'+esc(fmtTs(t.transaction_at))+'</td>'
            +'<td>'+esc(zh(TX_TYPES,t.transaction_type))+'</td>'
            +'<td class="bk-num">'+(sign===0?money(t.amount_cents,t.currency):signed(sign*t.amount_cents,t.currency))+'</td>'
            +'<td>'+esc(acctName(t.account_id))+'</td>'
            +'<td class="bk-muted">'+esc(t.note||'')+'</td></tr>';
        }).join('')+'</tbody></table></div>';
    }).catch(function(e){
      var txBox=g('bk-loan-tx');
      if(txBox)txBox.innerHTML='<div class="bk-empty">流水加载失败：'+esc(String((e&&e.message)||e))+'</div>';
    });
  }

  /* ---- 动作：授信额度 ---- */
  function formNewCreditLine(){
    openModal('creditline',sheetHead('新建授信额度')
      +'<div class="bk-note">授信额度 = 给借款方的总限额。放款占用、还款/结清释放；审批与放款时超额拦截（409）。</div>'
      +'<div class="bk-form">'
      +'<label>额度名 *<input id="bk-cl-name" placeholder="如：某某公司综合授信"/></label>'
      +'<label>额度（元）*<input id="bk-cl-limit" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
      +'<label>币种<input id="bk-cl-currency" value="CNY"/></label>'
      +'<label>借款方实体 ID<input id="bk-cl-borrower" placeholder="选填，UUID"/></label>'
      +'<label>到期日<input id="bk-cl-expires" type="date"/></label>'
      +'<label class="full">备注<textarea id="bk-cl-note" rows="2"></textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitcreditline" type="button">创建</button></div>');
  }
  function formEditCreditLine(id){
    var cl=findCreditLine(id);
    if(!cl){toast('未找到授信额度（点「刷新」重试）',true);return;}
    var stOpts=Object.keys(CREDIT_LINE_STATUSES).map(function(k){
      return '<option value="'+k+'"'+(cl.status===k?' selected':'')+'>'+CREDIT_LINE_STATUSES[k]+'</option>';}).join('');
    openModal('creditline',sheetHead('编辑授信 · '+cl.line_name)
      +'<div class="bk-form">'
      +'<label>额度（元）<input id="bk-cl-limit" type="number" step="0.01" min="0" value="'+(cl.limit_cents/100).toFixed(2)+'"/></label>'
      +'<label>状态<select id="bk-cl-status">'+stOpts+'</select></label>'
      +'<label class="full">备注<textarea id="bk-cl-note" rows="2">'+esc(cl.note||'')+'</textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitcreditline" data-id="'+esc(cl.id)+'" type="button">保存</button></div>');
  }
  function submitCreditLine(aid){
    var o=owner();
    if(!o){toast('请先在工具栏填写 owner_entity_id',true);return;}
    if(aid){
      var patch={};
      var lim=num('bk-cl-limit');
      if(lim!=null&&lim>=0)patch.limit_cents=Math.round(lim*100);
      var stt=val('bk-cl-status');
      if(stt)patch.status=stt;
      patch.note=val('bk-cl-note')||null;
      api('PATCH','/v1/finance/credit-lines/'+aid,patch).then(function(){
        closeModal();toast('授信额度已更新');afterLoanChange();
      }).catch(function(e){toast('更新失败：'+((e&&e.message)||e),true);});
      return;
    }
    var name=val('bk-cl-name');
    var limit=num('bk-cl-limit');
    if(!name){toast('额度名必填',true);return;}
    if(limit==null||!(limit>=0)){toast('请填写额度',true);return;}
    var body={owner_entity_id:o,line_name:name,
      limit_cents:Math.round(limit*100),
      currency:(val('bk-cl-currency')||'CNY').toUpperCase(),
      status:'ACTIVE'};
    var b=val('bk-cl-borrower');
    if(b)body.borrower_entity_id=b;
    var ex=val('bk-cl-expires');
    if(ex)body.expires_on=ex;
    var note=val('bk-cl-note');
    if(note)body.note=note;
    api('POST','/v1/finance/credit-lines',body).then(function(){
      closeModal();toast('授信额度已创建');afterLoanChange();
    }).catch(function(e){toast('创建失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：贷款 ---- */
  function formNewLoan(){
    Promise.all([ensureCreditLines(),ensureAccounts()]).then(function(){
      var lineOpts='<option value="">不挂授信</option>'+(st.creditLines.items||[])
        .filter(function(cl){return cl.status==='ACTIVE';})
        .map(function(cl){
          return '<option value="'+esc(cl.id)+'">'+esc(cl.line_name)+'（可用 '+money(cl.available_cents,cl.currency)+'）</option>';}).join('');
      var acctOpts='<option value="">不设</option>'+(st.accounts||[])
        .filter(function(a){return a.status==='ACTIVE';})
        .map(function(a){
          return '<option value="'+esc(a.id)+'">'+esc(a.account_name)+'（'+esc(a.currency)+'）</option>';}).join('');
      var typeOpts=Object.keys(LOAN_TYPES).map(function(k){
        return '<option value="'+k+'">'+LOAN_TYPES[k]+'</option>';}).join('');
      openModal('loan',sheetHead('新建贷款申请')
        +'<div class="bk-note">流程：申请 → 审批（超额/质押缺失拦截）→ 放款（占用授信 + 落放款出账）→ 还款（先息后本 + 释放授信）→ 结清/核销。应收质押类须登记质押应收金额。</div>'
        +'<div class="bk-form">'
        +'<label>贷款名 *<input id="bk-ln-name" placeholder="如：某某公司流动资金贷"/></label>'
        +'<label>类型<select id="bk-ln-type">'+typeOpts+'</select></label>'
        +'<label>本金（元）*<input id="bk-ln-principal" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
        +'<label>年利率 %<input id="bk-ln-rate" type="number" step="0.01" min="0" placeholder="如 4.35（=435bp）"/></label>'
        +'<label>期限（月）<input id="bk-ln-term" type="number" min="1" placeholder="选填"/></label>'
        +'<label>授信额度<select id="bk-ln-line">'+lineOpts+'</select></label>'
        +'<label>放款账户<select id="bk-ln-disb">'+acctOpts+'</select></label>'
        +'<label>还款账户<select id="bk-ln-repay">'+acctOpts+'</select></label>'
        +'<label>质押应收（元）<input id="bk-ln-pledged" type="number" step="0.01" min="0" placeholder="应收质押必填"/></label>'
        +'<label class="full">担保/质押说明<textarea id="bk-ln-collateral" rows="2" placeholder="抵押物 / 质押 / 保证说明"></textarea></label>'
        +'<label class="full">备注<textarea id="bk-ln-note" rows="2"></textarea></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="submitloan" type="button">提交申请</button></div>');
    }).catch(function(e){toast('加载失败：'+((e&&e.message)||e),true);});
  }
  function submitNewLoan(){
    var name=val('bk-ln-name');
    var principal=num('bk-ln-principal');
    if(!name){toast('贷款名必填',true);return;}
    if(principal==null||!(principal>=0)){toast('请填写本金',true);return;}
    var o=owner();
    if(!o){toast('请先在工具栏填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,loan_name:name,
      loan_type:val('bk-ln-type')||'TERM',
      principal_cents:Math.round(principal*100)};
    var rate=num('bk-ln-rate');
    if(rate!=null)body.interest_rate_bp=Math.round(rate*100);
    var term=num('bk-ln-term');
    if(term!=null&&term>0)body.term_months=Math.round(term);
    var line=val('bk-ln-line');
    if(line)body.credit_line_id=line;
    var disb=val('bk-ln-disb');
    if(disb)body.disbursement_account_id=disb;
    var rep=val('bk-ln-repay');
    if(rep)body.repayment_account_id=rep;
    var pledged=num('bk-ln-pledged');
    if(pledged!=null&&pledged>0)body.pledged_receivables_cents=Math.round(pledged*100);
    var coll=val('bk-ln-collateral');
    if(coll)body.collateral_description=coll;
    var note=val('bk-ln-note');
    if(note)body.note=note;
    api('POST','/v1/finance/loans',body).then(function(){
      closeModal();toast('贷款申请已提交（APPLIED），去审批');afterLoanChange();
    }).catch(function(e){toast('提交失败：'+((e&&e.message)||e),true);});
  }
  function formApprove(l){
    openModal('loan',sheetHead('审批 · '+l.loan_name)
      +'<div class="bk-note">核准额默认本金；超授信额度将被拦截（409）。应收质押贷须已登记质押应收金额，否则 422。</div>'
      +'<div class="bk-form">'
      +'<label>核准额（元）<input id="bk-ln-appr" type="number" step="0.01" min="0" value="'+(l.principal_cents/100).toFixed(2)+'"/></label>'
      +'<label>年利率 %<input id="bk-ln-appr-rate" type="number" step="0.01" min="0" value="'+(l.interest_rate_bp/100).toFixed(2)+'"/></label>'
      +'<label class="full">审批备注<textarea id="bk-ln-appr-note" rows="2"></textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitapprove" data-id="'+esc(l.id)+'" type="button">确认审批</button></div>');
  }
  function submitApprove(aid){
    var body={};
    var appr=num('bk-ln-appr');
    if(appr!=null)body.approved_cents=Math.round(appr*100);
    var rate=num('bk-ln-appr-rate');
    if(rate!=null)body.interest_rate_bp=Math.round(rate*100);
    var note=val('bk-ln-appr-note');
    if(note)body.decision_note=note;
    api('POST','/v1/finance/loans/'+aid+'/approve',body).then(function(d){
      closeModal();toast('已审批：'+money(d.approved_cents,d.currency));afterLoanChange();
    }).catch(function(e){toast('审批失败：'+((e&&e.message)||e),true);});
  }
  function formReject(l){
    openModal('loan',sheetHead('拒绝 · '+l.loan_name)
      +'<div class="bk-form"><label class="full">拒绝理由<textarea id="bk-ln-rej-note" rows="3"></textarea></label></div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitreject" data-id="'+esc(l.id)+'" type="button">确认拒绝</button></div>');
  }
  function submitReject(aid){
    var body={};
    var note=val('bk-ln-rej-note');
    if(note)body.decision_note=note;
    api('POST','/v1/finance/loans/'+aid+'/reject',body).then(function(){
      closeModal();toast('贷款已拒绝');afterLoanChange();
    }).catch(function(e){toast('操作失败：'+((e&&e.message)||e),true);});
  }
  function formRepay(l){
    openModal('loan',sheetHead('还款 · '+l.loan_name)
      +'<div class="bk-note">未结本金 '+money(l.outstanding_principal_cents,l.currency)+' / 未结利息 '+money(l.outstanding_interest_cents,l.currency)
      +'。默认先息后本自动分摊；还款落 LOAN_REPAYMENT 入账并按归还本金释放授信。</div>'
      +'<div class="bk-form">'
      +'<label>还款额（元）*<input id="bk-ln-rp-amt" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
      +'<label>其中本金（元）<input id="bk-ln-rp-prin" type="number" step="0.01" min="0" placeholder="选填，空则自动"/></label>'
      +'<label>其中利息（元）<input id="bk-ln-rp-int" type="number" step="0.01" min="0" placeholder="选填，空则自动"/></label>'
      +'<label class="full">备注<input id="bk-ln-rp-note" placeholder="选填"/></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitrepay" data-id="'+esc(l.id)+'" type="button">确认还款</button></div>');
  }
  function submitRepay(aid){
    var amt=num('bk-ln-rp-amt');
    if(amt==null||!(amt>0)){toast('还款额需大于 0',true);return;}
    var body={amount_cents:Math.round(amt*100)};
    var prin=num('bk-ln-rp-prin');
    if(prin!=null)body.principal_cents=Math.round(prin*100);
    var inte=num('bk-ln-rp-int');
    if(inte!=null)body.interest_cents=Math.round(inte*100);
    var note=val('bk-ln-rp-note');
    if(note)body.note=note;
    api('POST','/v1/finance/loans/'+aid+'/repay',body).then(function(d){
      closeModal();toast('已还款，当前状态：'+zh(LOAN_STATUSES,d.status));afterLoanChange();
    }).catch(function(e){toast('还款失败：'+((e&&e.message)||e),true);});
  }
  function formSettle(l){
    openModal('loan',sheetHead('结清 / 核销 · '+l.loan_name)
      +'<div class="bk-note">剩余未结本金 '+money(l.outstanding_principal_cents,l.currency)+' 将清零，授信占用全部释放。'
      +'结清=贷款结束（正常应先通过「还款」还清）；核销=确认为坏账清零（WRITTEN_OFF）。</div>'
      +'<div class="bk-form">'
      +'<label>方式<select id="bk-ln-st-mode"><option value="0">结清（SETTLED）</option><option value="1">核销（WRITTEN_OFF）</option></select></label>'
      +'<label class="full">备注<textarea id="bk-ln-st-note" rows="2"></textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitsettle" data-id="'+esc(l.id)+'" type="button">确认</button></div>');
  }
  function submitSettle(aid){
    var body={write_off:val('bk-ln-st-mode')==='1'};
    var note=val('bk-ln-st-note');
    if(note)body.note=note;
    api('POST','/v1/finance/loans/'+aid+'/settle',body).then(function(d){
      closeModal();toast(d.status==='WRITTEN_OFF'?'已核销':'已结清');afterLoanChange();
    }).catch(function(e){toast('操作失败：'+((e&&e.message)||e),true);});
  }
  function loanAction(action,id){
    var l=findLoan(id);
    if(!l){toast('未找到贷款（点「刷新」重试）',true);return;}
    if(action==='approve'){formApprove(l);return;}
    if(action==='reject'){formReject(l);return;}
    if(action==='repay'){formRepay(l);return;}
    if(action==='settle'){formSettle(l);return;}
    if(action==='disburse'){
      if(!confirm('确认放款「'+l.loan_name+'」'+money(l.approved_cents,l.currency)+'？\\n将占用授信额度，并'+(l.disbursement_account_id?'在放款账户落一笔放款出账。':'（未设放款账户，不落账）。')))return;
      api('POST','/v1/finance/loans/'+id+'/disburse').then(function(d){
        toast('已放款，状态：'+zh(LOAN_STATUSES,d.status));afterLoanChange();
      }).catch(function(e){toast('放款失败：'+((e&&e.message)||e),true);});
      return;
    }
    if(action==='default'){
      if(!confirm('确认将「'+l.loan_name+'」标记为违约？（留审计记录）'))return;
      api('POST','/v1/finance/loans/'+id+'/default').then(function(){
        toast('已标记违约');afterLoanChange();
      }).catch(function(e){toast('操作失败：'+((e&&e.message)||e),true);});
      return;
    }
    if(action==='accrue'){
      api('POST','/v1/finance/loans/'+id+'/accrue').then(function(d){
        toast('已计息：未结利息 '+money(d.outstanding_interest_cents,d.currency));afterLoanChange();
      }).catch(function(e){toast('计息失败：'+((e&&e.message)||e),true);});
      return;
    }
  }

  /* ---- 视图：对账（062 对账 + 063 余额实时同步） ---- */
  function vRecon(box){
    if(st.error&&!st.recon){box.innerHTML=errCard();return;}
    if(!st.recon&&!st.loading.recon){
      box.innerHTML=loadingCard();
      ensure('recon','/v1/finance/reconciliation'+(owner()?ownerQs():'?')).then(function(){invalidate();})
        .catch(function(){invalidate();});
      return;
    }
    if(st.loading.recon){box.innerHTML=loadingCard();return;}
    var d=st.recon;
    if(!d){box.innerHTML=errCard();return;}
    var accts=d.accounts||[];
    var issues=d.issues||[];
    var issueCls={error:'bad',warn:'warn'};
    var acctRows=accts.map(function(a){
      var drift=(a.stored_balance_cents||0)-(a.ledger_net_cents||0);
      var stCls=a.status==='ACTIVE'?'ok':(a.status==='FROZEN'?'warn':'mut');
      return '<tr>'
        +'<td><a href="javascript:void(0)" data-acct="'+esc(a.account_id)+'" style="color:var(--accent);text-decoration:none;font-weight:600">'+esc(a.account_name)+'</a></td>'
        +'<td>'+esc(a.currency)+'</td>'
        +'<td><span class="bk-badge '+stCls+'">'+esc(zh(ACCOUNT_STATUSES,a.status))+'</span></td>'
        +'<td class="bk-num">'+money(a.stored_balance_cents,a.currency)+'</td>'
        +'<td class="bk-num">'+money(a.ledger_net_cents,a.currency)+'</td>'
        +'<td class="bk-num '+(drift===0?'bk-muted':(drift>0?'in':'out'))+'">'+(drift===0?'✓ 平':(drift>0?'+':'')+money(drift,a.currency))+'</td>'
        +'<td class="bk-num bk-muted">'+a.transaction_count+'</td>'
        +'<td class="bk-nowrap bk-muted">'+fmtTs(a.last_transaction_at)+'</td>'
        +'</tr>';
    }).join('');
    var issueHtml=issues.length
      ?('<div class="bk-card"><h3>问题清单<span class="hint">共 '+issues.length+' 项</span></h3>'
        +issues.map(function(iss){
          return '<div class="bk-note" style="margin-top:6px">'
            +'<span class="bk-badge '+(issueCls[iss.severity]||'mut')+'">'+esc(iss.severity==='error'?'错误':(iss.severity==='warn'?'警告':iss.severity))+'</span> '
            +'<code style="font-size:11px">'+esc(iss.code)+'</code>：'+esc(iss.detail)+'</div>';
        }).join('')+'</div>')
      :cardHtml('<div class="bk-empty" style="color:var(--ok)">✓ 未发现对账问题：账实一致、转账双腿平衡、贷款/授信完整。</div>');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-detail-head"><h3 style="margin:0">对账 · 账实核对<span class="hint">063 起余额由账本触发器实时同步，账实应恒一致；差异 ≠ 0 说明余额被手工改动过</span></h3>'
      +'<div class="sp"><button class="bk-btn" id="bk-recon-refresh" type="button">重新对账</button></div></div>'
      +'<div class="bk-kpis" style="margin-top:10px">'
      +'<div class="bk-kpi"><div class="k">账户总数</div><div class="v">'+d.total_accounts+'</div></div>'
      +'<div class="bk-kpi"><div class="k">对账问题</div><div class="v '+(d.issue_count>0?'out':'in')+'">'+d.issue_count+'</div></div>'
      +'<div class="bk-kpi"><div class="k">负余额账户</div><div class="v '+(d.negative_balance_count>0?'out':'in')+'">'+d.negative_balance_count+'</div></div>'
      +'</div></div>'
      +'<div class="bk-card" style="margin-top:10px"><h3>账户账实核对</h3>'
      +(accts.length
        ?('<div class="bk-table-wrap"><table class="bk-table"><thead><tr>'
          +'<th>账户</th><th>币种</th><th>状态</th><th class="bk-num">存储余额</th><th class="bk-num">账本净额</th>'
          +'<th class="bk-num">差异</th><th class="bk-num">笔数</th><th>最近交易</th></tr></thead><tbody>'
          +acctRows+'</tbody></table></div>')
        :'<div class="bk-empty">暂无账户。</div>')
      +'</div>'
      +'<div style="margin-top:10px">'+issueHtml+'</div>';
    var rb=g('bk-recon-refresh');
    if(rb)rb.addEventListener('click',function(){st.recon=null;invalidate();});
  }

  /* ---- 入口 ---- */
  function open(){
    var host=document.getElementById('bank-module');
    if(!host)return;
    if(!st.inited){
      st.inited=true;
      injectCss();
      buildShell(host);
    }
    paintBar();
    render();
  }

  function onToolbarSave(){
    if(!st.inited)return;
    reloadAll();
  }

  return {open:open,onToolbarSave:onToolbarSave,onScopeChange:onScopeChange};
})();
</script>
<script>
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
</script>
<script>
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
</script>
<script>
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
</script>
</body>
</html>
"""


@router.get("/panel", response_class=HTMLResponse)
async def control_panel() -> str:
    return _PAGE.replace("__CONFIG__", json.dumps(_CONFIG, ensure_ascii=False))