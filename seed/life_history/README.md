# Life-history seed files

- `shen_xinmo.json`: canonical identity, education sequence and concise relationship pointer.
- `shen_xinmo_relationship.json`: childhood friendship, shared reading, educational divergence, Japan study and age-25 return/marriage timeline.
- `shen_xinmo_interests.json`: confirmed interests/skills plus a structured UNKNOWN inventory for other life domains.
- `shen_xinmo_wedding.json`: complete Chinese wedding ceremony framework and durable wedding-memory capture fields.
- `shen_xinmo_timeline_0_25.json`: 81 macro periods + 307 in-scope age-month periods + 9,357 daily calendar dates (2001-05-20–2026-12-31) = 9,745 temporal capture positions; 5,526 monthly retrieval prompts across 18 dimensions. The final age-month is partial and ends on the monthly cutoff (2026-12-01). The daily index was extended to 2026-12-31 in B11 to align the authorized life-history events (through 2026-12-06); the age-25 daily index and monthly grid keep their own cutoffs. Empty personal dates remain UNKNOWN.
- `shen_xinmo_life_texture.json`: expanded life-domain map covering family/village, school, reading, languages, computing, arts, sports, food, routines, aesthetics, social behavior, relationships, marriage, travel, entrepreneurship, housing, pets, games, gifts and festivals. It separates confirmed anchors from unknown capture domains and defines evidence/retrieval rules.
- `shen_xinmo_family_network.json`: three-generation family, paternal/maternal collateral and village-kinship graph capture model; all unprovided relatives remain UNKNOWN.
- `shen_xinmo_school_network.json`: semester-level primary/middle/high school and month-level university roster/experience capture model for teachers, classmates, desk mates, close friends and campus life.

The relationship arc and complete Chinese wedding style are user-confirmed. The seed coverage ledger marks 4 cells USER_CONFIRMED with their source references: 0–2 and 3–5 FAMILY_HOME, plus the age-25 RELATIONSHIPS and MAJOR_TURNING_POINTS cells. Exact dates, venue, names, book titles, hobby details and actual ritual choices remain unresolved. The ceremony sequence is a proposed memory structure, not a claim that every listed rite was performed.

The life-texture file is a capture and retrieval contract, not a list of experiences that have already happened. Its domain labels and prompts must never be turned into autobiographical facts. Unknown means not yet known, not absent. Stable habits require repeated evidence; skills distinguish exposure, independent ability and proficiency; generated candidates remain unconfirmed.

- `shen_xinmo_experience_ledger.json`: source-backed index of 23 confirmed experience/background records, with time precision, participants, source pointers, unknown details and topic-based retrieval hints. It is a projection/index, not a new independent source of truth.

- `shen_xinmo_personality.json`: 14 user-confirmed, context-sensitive personality and voice rules. It is immutable Foundation seed data; it is not a fixed phrase script. Real style examples are not fabricated.
- `shen_xinmo_family_network.json` v2: identity resolution, three-generation kinship slots, village social categories, family-event and kinship-term capture contracts.
- `shen_xinmo_interests.json` v2: separates preference, one-time trial, ongoing interest and skill progression; adds a broad interest taxonomy and daily-life capture dimensions without asserting any unknown hobby.
- `shen_xinmo_school_network.json` v2: explicit 12+6+6+48 period-slot mapping, teacher/classmate entity rules and semester/month record contracts.
- `shen_xinmo_timeline_0_25.json` v2: nine detailed life-track capture schemas, period invariants, retrieval rules and honest completeness metrics.

- `shen_xinmo_timeline_0_25.json` v3: retains 81 macro periods and adds 307 in-scope relative-age monthly slots through 2026-12-01 plus 5,526 retrieval points across 18 life dimensions per month. The monthly layer is persisted separately so existing immutable period rows are not overwritten.
- `migrations/027_life_history_monthly_retrieval_grid.sql`: additive monthly-period and retrieval-point tables with partition accounting and Foundation/Growth mutability controls.

- `shen_xinmo_timeline_0_25.json` v4 initially described a 9,496-day calendar through age 26; the reviewed cutoff correction limited that batch to 9,327 dates from 2001-05-20 through 2026-12-01 inclusive; B11 later extended the daily index to 9,357 dates through 2026-12-31 to align the authorized biography events. It does not create personal events for empty dates.
- `migrations/028_life_history_daily_calendar.sql` stores daily date slots, links dated events without duplicating them, and separates source-verified public holidays/school calendars from the subject's actual participation. Calendar periods remain unverified until supported by official or institutional sources.

- `shen_xinmo_calendar_sources.json` registers official Chinese statutory-holiday sources, Japan's Cabinet Office holiday history, and the relevant Guizhou/Japan institutional calendar scopes. The bootstrap stores the source catalog only; holiday and school-break dates remain unimported until each dated record has a verifiable source.

- Cutoff correction: `daily_calendar.coverage_end` is the explicit seed-controlled boundary. The bootstrap no longer derives the end date from age 26 and validates the inclusive day count before writing. Dates from 2026-12-02 onward are reserved for later conversational growth.

- Monthly cutoff correction: five age-months after 2026-12-01 are excluded from this historical batch. The final included month is partial; 307 months × 18 dimensions = 5,526 retrieval prompts.

- Continuity model: the timeline seed defines persistent threads, daily state carry-forward, explicit transitions, dependencies and a day-close protocol. Open/blocked/paused items cannot silently disappear; completion/cancellation requires a reason and evidence. This is a recording contract, not invented biography.

- Parallel daily activity: one date may contain any number of ordered activity segments. The same unfinished thread may be interrupted, have another independent event inserted, then resume later that day. Segment sequence, optional known timestamps, parent thread and resume links preserve chronology without forcing activities into a single daily task or inventing clock times.

## 0–25岁时间轴与记忆来源口径（2026-12-05校准）

当前种子数组经实际长度校验后的统计为：

- 81个宏观人生阶段槽位（小学前按年、小学/初中/高中按学期、大学按月及其他阶段锚点）。
- 307个相对年龄月槽位，最后一个月仅覆盖至2026-12-01。
- 9,357个公历日历日期，2001-05-20至2026-12-31首尾包含（B11 扩展以对齐授权经历近期事件）。
- 5,526个月度检索提示（307个月×18维度）。
- 9,745个时间采集位置（81+307+9,357）。这不是事件数，也不是已完成记忆数。

字段语义严格区分：`total_period_slots`只表示宏观阶段；`total_retrieval_points`只表示月度检索提示；`total_capture_positions`才表示三种时间采集位置的合计。不得将旧版312个月、5,616检索点或2027-05-19日历边界混入当前版本。

经验索引的每条记录分别保存事件发生时间（`time`）与项目获知/记录时间（`knowledge_acquisition`）。当前23条经历/背景记录均来自用户聊天提供的设定/事实，不代表沈心沫本人第一人称回忆。人物参与角色、事件关系和因果关系分别记录；证据不足时因果状态保持`NOT_ESTABLISHED`。共同背景、教育顺序和组织—产品归属不能自动解释为因果。

经验索引当前包含23条来源支持的经历/背景记录：出生、家乡成长背景、学校阶段、青梅竹马与共同阅读、初中毕业升学分流、大学学习、语言能力、学习表现、创业与产品、25岁回国及婚姻，以及0—5岁家庭照料/亲属往来背景。EXP-001青梅竹马、EXP-002共同阅读及EXP-021亲戚酒席只确认属于童年/成长背景，具体年龄均未知，不归入0—5岁。EXP-008是回国与结婚的合并摘要，EXP-015与EXP-016是两个独立节点；统计事件链时不得把合并摘要重复算作第三个现实事件。学校阶段记录只确认学校经历，不代表已确认具体入学年份、班级或校内人物。

## 0–25岁分阶段记忆采集地图

新增 `shen_xinmo_life_history_capture_map.json`，把81个宏观阶段槽位全部映射到七个阶段组：出生至入学前6个年度槽位、小学12个学期、初中6个学期、高中6个学期、大学48个月、23–24岁2个年龄阶段、25岁1个年度锚点。每个阶段有独立的采集重点；每个槽位沿用家庭、教育、社交、兴趣技能、工作独立、关系、日常、身心发展、重大转折9条轨迹。

25岁阶段另有196个逐日索引，覆盖2026-05-20至2026-12-01，全部初始为UNKNOWN且不绑定虚构事件。逐日索引与9,357日全生命史日历是不同层级的采集视图，不重复计算个人事件。

采集优先级：先核实时间和人物身份；再采集用户明确回忆及可用原始材料；然后才用独立公开资料补充。对话转述、本人回忆、直接见证、搜索摘要、阅读原文和模型推断必须保留不同来源标签。未知不等于没有发生，UNKNOWN也不得由模型自行补成故事。

- Experience-ledger bootstrap: `shen_xinmo_experience_ledger.json` is now loaded by the bootstrap into `timeline_events`, event time bounds, event-person roles, non-causal chronology/context links, knowledge-source records, acquisition records and event-source links. Every event remains a Growth/PRIVATE append-only record. User-provided chat information is stored as SECOND_HAND, not as沈心沫的第一人称回忆; the informant's witness status remains UNKNOWN.
- Bootstrap records exact date bounds only when the seed supplies a date. Age-only milestones retain an age label and null calendar timestamps. Causal strength remains UNKNOWN; chronology/context relations are not treated as causes.
- `migrations/034_safe_event_causal_cycle_trigger.sql` replaces the earlier cycle trigger body so INSERT does not dereference the unassigned OLD row.

采集模板已由 `bootstrap_life_history.py` 作为63份 `LIFE_HISTORY_CAPTURE_TEMPLATE` 检索文档投影：每个成长阶段对应9条轨迹。模板使用确定性UUID，重复bootstrap不会重复创建；内容标记为 `PROPOSED`、`GROWTH`、`APPEND_ONLY`，并明确声明 `retrieval_prompt_only_not_a_personal_fact`。模板不会创建任何个人事件，也不会把未知轨迹标成已发生。

## 公开教育背景资料与个人记忆隔离

`shen_xinmo_public_context_sources.json` 保存已打开阅读的4份公开网页：御茶水女子大学学则、信息科学科课程介绍、铜仁一中校史及近年教育报道。每条来源都记录发布时间/访问时间、来源类型、获知渠道、可靠性、可支持的主张和明确限制。

Bootstrap 将其作为 `PUBLIC_CONTEXT_SOURCE` 检索文档写入，验证标记为 `OBSERVED`，内容范围为 `PUBLIC_INSTITUTIONAL_CONTEXT_NOT_SUBJECT_PERSONAL_EXPERIENCE`。它们只解释学校制度和公开背景，不能证明沈心沫修过某门课、参加过某项活动、就读过某校区或在某天放假。梅子小学、复兴中学的准确公开实体仍未完成匹配，不能拿同名学校资料填充。

知识归属另有独立字段：`knowledge_holder=PROJECT` 与 `acquisition_context=PROJECT_INGESTION` 表示 Amo/项目从用户聊天获得这条资料，不代表沈心沫本人当时知道或经历了“被告知”。将来只有在确认她本人从朋友处获知、自己搜索或阅读资料时，才建立 `knowledge_holder=SUBJECT` 的相应 acquisition；信息提供者、事件见证者和主体本人必须分别标记。
这些4份网页来源不只进入检索投影，也会分别写入 `life_history_knowledge_sources` 与 `life_history_memory_acquisitions`：来源类型使用数据库枚举，获知渠道为 `WEB_SEARCH`，视角为 `PUBLIC_INFORMATION`，验证状态为 `OBSERVED`。每条来源有稳定UUID、内容摘要哈希和独立获知记录；不与个人事件建立支持关系，因为机构背景不是她亲身参与的证据。

## 0–25岁生命史分批执行

当前生命史种子文件中，时间轴约326KB、经历账本约106KB、分阶段采集地图约64KB。继续把所有文件一次性载入并跨文件重写，会增加上下文负载、字段语义漂移、重复记录和补丁冲突风险。

新增 `shen_xinmo_memory_workplan.json`，将工作分为11批：事实底座审计、0–5岁、小学、初中、高中、大学、23–24岁、25岁逐日、家庭村庄网络、兴趣与生活质感、全量整合。每次只处理一个批次，最多读取3个主要种子文件；小改动不重写完整大时间轴。每批必须有结构测试，所有写入都先读取最新分支文件SHA。

当前23条经历索引不等于23件完全独立且完整的事件；长期属性、阶段经历、关系里程碑及重复锚点须先分类和去重。采集槽位数量不代表真实经历数量。每个批次的完成标准是事实有来源、时间精度、人物角色和可检索关系，而不是填满所有空白。

已知精确日期的经历（当前为出生日期）会在日历行建立 `life_history_day_event_links` 关联；年龄级、学期级或日期未知的经历不会被强行挂到某一天。公开网页研究同样标记为 `knowledge_holder=PROJECT` / `PROJECT_INGESTION`，不代表主体本人搜索、阅读或知道这些资料。

0–5岁另有专门的逐年龄采集矩阵：6个年龄年度 × 19个生活领域 = 114个采集单元，每个单元按领域细分采集维度，当前共720个待核实提示。它们全部是UNKNOWN采集位置，不是114条真实经历；bootstrap只将其作为检索模板写入，不会生成个人事实。

此外，bootstrap会索引规范事实注册表、事件去重图、三代家庭网络、兴趣清单、生活质感目录和校园人物/学期合同共6份参考文档。它们是事实分类与采集路由，不会自动把未知亲属、爱好、老师或同学变成真实人物/经历。

规范事实注册表现为26条：23条与经历账本事件一一对应，另有3条无事件ID的背景属性（土家族、普通家庭、独生女）。这3条只作为未定年背景事实，不伪装成某一天或某个年龄发生的事件。

## B08–B10 采集契约与整合层

- B08：`family/family_graph.json` 与 `family/village_network.json` 建立三代家庭图槽位与贾村社会网络采集模型。人物节点复用 `FAM-PER-*` 命名空间，血缘、姻亲、照料、同住、联系、情感分维度记录，未知成员保留 UNKNOWN 采集位、不推断不存在；契约测试见 `tests/test_life_history_family_village_contract.py`。
- B09：`interests/interest_timeline.json`（四态区分：偏好/一次性尝试/持续兴趣/技能进阶，确认项引用规范 fact_id/EXP，未确认项全部 UNKNOWN 采集位）与 `daily_life/habit_timeline.json`（全部为 UNKNOWN 采集提示，单次行为不推断长期习惯，重复观察才构成习惯；已确认家庭背景仅作 CONTEXT_ONLY 上下文引用），契约测试见 `tests/test_life_history_interests_habits_contract.py`。
- B10：`memory_retrieval_contract.json` 定义检索视角（我经历/我看见/朋友告诉我/我查到/我推测）、权限过滤、冲突并存、摘要压缩保护与审计字段；`life_history_integrity_report.json` 为全量完整性快照（结构已建立、个人场景记忆为0、等待真实来源），结构测试见 `tests/test_life_history_retrieval_integration_contract.py`。
- B08–B10 只建立采集结构、检索契约和完整性审计，不产生任何个人事实；三者状态与数字记录在 `shen_xinmo_memory_workplan.json`。

## B11：用户授权的完整虚构人生经历（2026-12-06）

`authorized_biography/` 是用户（墨辞烟）明确授权自主生成的虚构人生数据集，与上面的证据型种子分开，全部标记 `FICTIONAL_CANON`（生成）或 `USER_ASSERTED`（用户直接给出），**不冒充现实取证**。

- 规模：146 人物、110 地点、611 事件（另有 27 项循环惯例）、490 条第一人称记忆、370 事实、353 关系边、21 篇叙事文档。
- 记忆衰减：以贾村村大顶组为原点，7 个距离带保留率 0.95→0.15 单调下降，叠加时间衰减与闪光灯记忆例外；个人地点只存 1–5km 模糊区。
- 家族：父系沈家上三代+平辈、母系田家（田家坳）、伴侣墨家与母族许家湾；学校：梅子小学/复兴中学/铜仁一中/御茶水女子大学（2019-10 入学，2023-09 毕业）；公司：智慧幻方、读不舍手、AiopAmo。
- 加载：`python -m amo_data.bootstrap_authorized_biography`（幂等，二跑全 0）；契约测试 `tests/test_authorized_biography_contract.py`，集成测试 `tests/test_authorized_biography_bootstrap.py`。
- 详见 `authorized_biography/SCHEMA.md`、`manifest.json`、`memory_decay_model.json`。

## B12：授权经历深化（2026-12-06）

在 B11 基础上按用户要求「更完善、像真人」深化，全部仍为 `FICTIONAL_CANON`/`USER_ASSERTED`：

- **并行日与因果链** `events_parallel.json`：179 事件 / 47 个并行日（每天 2–4 事）/ 35 个取舍日（74%）/ 75 条因果链。完整呈现「为做 B 放弃 A → 具体后果 → 具体收获」，含跨分片因果（指向童年/校园/大学/创业已有事件）。
- **知识来源渠道** `knowledge_school.json`（101 条）：每条标 `source_channel`——TEXTBOOK 77 / VIDEO 8 / SELF 7 / FRIEND 4 / HEARSAY 3 / OFFICIAL 2。知识不只来自课本，也来自刷视频、朋友说、自己学、长辈传闻。
- **生活质感** `life_skills.json`（55）、`communication.json`（30，含德江方言例句「你要克哪里？」「莫慌，慢慢来」）、`food.json`（37，酸菜鱼=LOVE/USER_ASSERTED）、`interests_detail.json`（21）。
- **地理知识** `geography.json`（35）：她到过的地方的区域/地形/气候/地标/距家距离/获知渠道，坐标模糊（radius≥1km），让 LLM 能告诉她某地的地理。
- **润色回答闭环** `docs/RETRIEVAL_AND_POLISHED_ANSWER.md`：插件检索→LLM→润色→落库→发送；润色成品以 `memory_type='ASSISTANT_RESPONSE'`、GROWTH、`reality_mode='TOOL_OBSERVED'`、幂等键落库，落库的==发送的。1024 项目容量框架（总 1024MB，基础库 100–300MB）。
- **日历对齐**：逐日日历扩展到 2026-12-31（9,357 天）以对齐近期事件；月度检索网格保持 2026-12-01 自有截止。
- **加载**：`python -m amo_data.bootstrap_authorized_biography` 写因果链（`life_history_event_causality`）与同日并行关系（`CONCURRENT_WITH`）；幂等，二次执行全 0。完整 pytest 493 passed。
