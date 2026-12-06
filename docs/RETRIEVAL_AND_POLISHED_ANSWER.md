# 检索 → LLM → 润色 → 落库 → 发送（1024 项目）

本文档定义 Amo 数据平台的运行时闭环，以及「润色后的回答也要落库」的持久化契约。
插件（Terminal / AstrBot / Finance / Market / Medical / Relationship）只负责编排；
检索、证据、润色回答的持久化都在本数据平台。

## 1. 闭环流程

```
用户消息
  → 插件调用 scoped 检索端点（/v1/context 或 domain 检索），带 token 预算与可见性 scope
  → 数据库返回按相关性排序的证据（memory_items / timeline_events / facts / retrieval_documents），
    每条带 provenance（来源、时间精度、视角、现实模式、距离带）
  → 编排器组装提示词 = 人设（personality_traits）+ 检索证据 + 用户消息
  → LLM 以沈心沫自己的声音生成回答（遵循 KNOWLEDGE_LEARNING_PROTOCOL：事实/推断分离、
    保留不确定、不编造个人经历）
  → 润色（polish）：把回答整理成自然、符合人设、不夹带未证实事实的成品
  → **八股文拦截门（polish gate）**：`check_polished_answer()` fail-closed 校验；
    命中助手/客服/检索腔或模板化八股超阈值 → **打回重生成**，绝不发送八股文
  → 落库：把「润色后的成品」作为 append-only 记录写入数据库（见 §2）
  → 发送：把同一份润色文本发给用户
```

核心不变量：

- **落库的 == 发送的**：保存的是润色后的成品，数据库因此忠实反映真实对话，而不是草稿。
- **回答不是事实**：润色回答是 GROWTH / UNCONFIRMED，永远不进 FOUNDATION，不参与覆盖率统计。
- **可追溯**：每条落库回答引用它用到的证据 ID，能审计「LLM 为什么这么说」。
- **幂等**：同一轮重试不产生重复记录（idempotency_key）。

## 2. 润色回答的持久化契约

润色回答复用 `memory_items`（无需新表、无需迁移），约定如下：

| 字段 | 取值 | 说明 |
|---|---|---|
| `memory_type` | `ASSISTANT_RESPONSE` | 区别于 EPISODIC/LIFE_EVENT 等个人记忆 |
| `partition` | `GROWTH` | 回答是增长数据，不是基础事实 |
| `verification` | `UNCONFIRMED`（默认）或 `PROPOSED` | 用户确认/纠正后才升级，走既有 verification 流程 |
| `reality_mode` | `TOOL_OBSERVED` | LLM 生成内容，明确非现实取证、非用户断言 |
| `visibility` | 跟随会话（PRIVATE / RELATIONSHIP / GROUP） | 私聊/群聊边界 |
| `idempotency_key` | 轮级唯一键（如 `chat:{session}:{turn}`） | 重试去重 |
| `source_ref` | 指向检索证据的引用（证据 ID 列表或 intake 记录） | provenance |
| `participants` | [沈心沫, 对方] | 对话双方 |
| `mutability` | `APPEND_ONLY` | 只追加；纠正用修订/取代，不改原文 |
| `life_track` / `event_category` | 按主题路由（如 RELATIONSHIPS / OTHER） | 检索路由 |

同时写一条 `retrieval_documents` 投影（`source_type='ASSISTANT_RESPONSE'`），让后续轮次
能检索到「上次是怎么回答的」，避免重复、保持连续性。

可选：用户对回答表示认可/纠正时，走既有 `record_verification_events` 与
`/v1/records/memory/{id}/verification`，把该回答升级为 CONFIRMED 或被取代——
**升级的是「这条回答被用户认可」这一事实，而不是把回答变成个人经历事实。**

## 3. 为什么这样设计

- `memory_type` 是自由文本（无 CHECK 约束），`reality_mode` 已有 `TOOL_OBSERVED` 枚举，
  因此该契约**零迁移**即可落库。
- 回答与个人记忆同表但用 `memory_type` 隔离，检索时可按类型过滤：
  「她记得的事」vs「她（作为角色）说过的话」。
- GROWTH / APPEND_ONLY / UNCONFIRMED 三重保护确保 LLM 输出不会污染 FOUNDATION，
  也不会被运行时角色篡改（运行角色对 schema_migrations 只读、对审计表只追加）。

## 4. 1024 项目容量框架

- **总大小目标：1024 MB（1 GiB）**。当前分配 FOUNDATION 300 MB + GROWTH 700 MB = 1000 MB；
  如需精确对齐 1024 MB，可由 bootstrap 角色把 GROWTH 上限调到 724 MB（`knowledge_partition_usage`
  受 `protect_knowledge_partition_usage` 触发器保护，仅 bootstrap 可改）。
- **基础库（FOUNDATION）目标区间：100–300 MB**。当前 FOUNDATION 上限 300 MB，实际占用约 64 MB，
  仍有充足余量承载规范事实、人格设定、学校/家庭基础骨架与授权虚构人生经历的基础层。
- **增长库（GROWTH）**：承载对话润色回答、采集中的个人场景记忆、知识获取记录等持续增长数据；
  当前占用很低（<3%），随运行时接入与真实记忆采集逐步增长。
- 容量强制：`account_knowledge_storage()` 在每次写入时在同一事务内校验分区上限并追加
  `knowledge_storage_events`；超限写入被拒绝，保证 1024 MB 框架不被突破。

## 5. 与现有端点的对应

| 环节 | 端点 / 机制 |
|---|---|
| 检索 | `/v1/context`、domain 检索、`retrieval_documents` FTS/trigram、（可选）pgvector 语义 |
| 写入回答 | `/v1/memories`（幂等创建）或证据 intake `/v1/life-history/evidence/intake` |
| 确认/纠正 | `/v1/records/memory/{id}/verification`、`record_verification_events` |
| 容量 | `knowledge_partition_usage` + `account_knowledge_storage()` 触发器 |
| 审计 | `audit_events`、`knowledge_storage_events` |

运行时接入（插件侧编排、token 注入、网络拓扑）见 `amo/reports/E3_data_integration_readiness.md`，
属于独立的显式步骤；本文档只定义数据平台的检索与润色回答落库契约。

## 6. 八股文拦截门（polish gate）

用户要求：**宁愿打回重生成，也不要发送八股文。** `src/amo_data/polish_gate.py` 提供
fail-closed 校验 `check_polished_answer(text)`：

- **硬拦截**（命中即打回）：助手/客服腔（「作为一个人工智能」「很高兴为您服务」「如果您还有其他问题」）、
  检索腔（「根据检索到的信息」「结合上下文」）、AI 自指与元话语（「让我为您介绍」）。
- **软性八股**（累计超阈值 `soft_threshold=3` 打回）：模板化起承转合（「首先…其次…最后」「一方面…另一方面」）、
  模板结论（「综上所述」「总的来说」）、填充强调（「值得注意的是」「至关重要」）、生硬连接词堆叠。
- **真人声音通过**：德江方言/口语（「要得嘛」「莫慌」）、具体感官细节、不完美表达。

返回 `PolishGateResult(passed, violations, soft_total, regeneration_hint)`；`passed=False` 时编排器
**打回重生成**，`regeneration_hint` 指明应避免的模式。门在落库与发送之前调用。

## 7. 标签卫生（label hygiene）

用户要求：**哪些标签清洗一定要干净。** 核心矛盾（实测生产库曾存在 1,939 条）：
`reality_mode=FICTIONAL_CANON`（虚构）的记录被标 `verification=CONFIRMED_BY_USER`（用户确认为真实）——
虚构不可能是「用户确认为真」的事实。

`src/amo_data/label_hygiene.py`：

- **干净词表** `VOCABULARY`：与数据库 CHECK 约束一致（reality_mode / verification / partition /
  visibility / mutability / coverage_status / life_track / event_category / knowledge_holder / source_channel）。
- **矛盾规则**：`FICTIONAL_CANON/FICTIONAL_PROPOSAL` 不得携带 `CONFIRMED_BY_USER/CONFIRMED_BY_ADMIN/OBSERVED`；
  FOUNDATION 不得为 `PROPOSED/UNCONFIRMED`。
- **清洗**：`clean_database()` 幂等把矛盾记录的 `verification` 改为 `UNCONFIRMED`（虚构的「用户授权」由
  `reality_mode=FICTIONAL_CANON` 与审计事件承载，不由 verification 承载）；`USER_ASSERTED/REAL_WORLD_SOURCE`
  保留 `CONFIRMED_BY_USER`。
- **接线**：`bootstrap_authorized_biography` 在落库末尾自动清洗（`labels_cleaned` 计数）；
  也可单独运行 `python -m amo_data.label_hygiene --clean`（或 `--dry-run` 先看数量）。

## 8. 对照组（不可修改 + 追加修正）

用户要求：**以前的事不可修改、只可读取；后续记载记录了就不可修改；需要改时在原文下面追加一个
已修改的对照组，她自己思考。**

- 核心认知记录（memory/timeline/fact）内容**只追加**：修订经 `/v1/memories/{id}/revisions` 追加新行并以
  `supersedes_id` 链接原文，原文永不就地编辑。
- `GET /v1/memories/{memory_id}/correction-group` 返回**对照组**：原文 + 其下所有追加修正，按 revision 排序，
  每条带 `verification` 与 `effective_verification`（经 `record_verification_events` 计算），并标出 `active_id`
  （最新被确认者）。LLM 据此「自己思考」：原文是什么、被改成了什么、哪个生效、为何。
- 领域账本（交易/健康记录/公司记录）在数据库层只追加（触发器拒绝 UPDATE/DELETE），更正以补偿记录追加。
