# Life-history seed files

- `shen_xinmo.json`: canonical identity, education sequence and concise relationship pointer.
- `shen_xinmo_relationship.json`: childhood friendship, shared reading, educational divergence, Japan study and age-25 return/marriage timeline.
- `shen_xinmo_interests.json`: confirmed interests/skills plus a structured UNKNOWN inventory for other life domains.
- `shen_xinmo_wedding.json`: complete Chinese wedding ceremony framework and durable wedding-memory capture fields.
- `shen_xinmo_timeline_0_25.json`: 81 macro periods + 307 in-scope age-month periods + 9,327 daily calendar dates (2001-05-20–2026-12-01) = 9,715 temporal capture positions; 5,526 monthly retrieval prompts across 18 dimensions. The final age-month is partial and ends on the cutoff. The daily index stops at the explicitly requested memory cutoff, not the day before age 26. Empty personal dates remain UNKNOWN.
- `shen_xinmo_life_texture.json`: expanded life-domain map covering family/village, school, reading, languages, computing, arts, sports, food, routines, aesthetics, social behavior, relationships, marriage, travel, entrepreneurship, housing, pets, games, gifts and festivals. It separates confirmed anchors from unknown capture domains and defines evidence/retrieval rules.\n- `shen_xinmo_family_network.json`: three-generation family, paternal/maternal collateral and village-kinship graph capture model; all unprovided relatives remain UNKNOWN.\n- `shen_xinmo_school_network.json`: semester-level primary/middle/high school and month-level university roster/experience capture model for teachers, classmates, desk mates, close friends and campus life.

The relationship arc and complete Chinese wedding style are user-confirmed. The age-25 relationship/turning-point coverage cells are marked USER_CONFIRMED with their source reference. Exact dates, venue, names, book titles, hobby details and actual ritual choices remain unresolved. The ceremony sequence is a proposed memory structure, not a claim that every listed rite was performed.

The life-texture file is a capture and retrieval contract, not a list of experiences that have already happened. Its domain labels and prompts must never be turned into autobiographical facts. Unknown means not yet known, not absent. Stable habits require repeated evidence; skills distinguish exposure, independent ability and proficiency; generated candidates remain unconfirmed.

- `shen_xinmo_experience_ledger.json`: source-backed index of 16 confirmed experience/background records, with time precision, participants, source pointers, unknown details and topic-based retrieval hints. It is a projection/index, not a new independent source of truth.

- `shen_xinmo_personality.json`: 14 user-confirmed, context-sensitive personality and voice rules. It is immutable Foundation seed data; it is not a fixed phrase script. Real style examples are not fabricated.
- `shen_xinmo_family_network.json` v2: identity resolution, three-generation kinship slots, village social categories, family-event and kinship-term capture contracts.
- `shen_xinmo_interests.json` v2: separates preference, one-time trial, ongoing interest and skill progression; adds a broad interest taxonomy and daily-life capture dimensions without asserting any unknown hobby.
- `shen_xinmo_school_network.json` v2: explicit 12+6+6+48 period-slot mapping, teacher/classmate entity rules and semester/month record contracts.
- `shen_xinmo_timeline_0_25.json` v2: nine detailed life-track capture schemas, period invariants, retrieval rules and honest completeness metrics.

- `shen_xinmo_timeline_0_25.json` v3: retains 81 macro periods and adds 307 in-scope relative-age monthly slots through 2026-12-01 plus 5,526 retrieval points across 18 life dimensions per month. The monthly layer is persisted separately so existing immutable period rows are not overwritten.
- `migrations/027_life_history_monthly_retrieval_grid.sql`: additive monthly-period and retrieval-point tables with partition accounting and Foundation/Growth mutability controls.

- `shen_xinmo_timeline_0_25.json` v4 initially described a 9,496-day calendar through age 26; the reviewed cutoff correction now limits this batch to 9,327 dates from 2001-05-20 through 2026-12-01 inclusive. It does not create personal events for empty dates.
- `migrations/028_life_history_daily_calendar.sql` stores daily date slots, links dated events without duplicating them, and separates source-verified public holidays/school calendars from the subject's actual participation. Calendar periods remain unverified until supported by official or institutional sources.

- `shen_xinmo_calendar_sources.json` registers official Chinese statutory-holiday sources, Japan's Cabinet Office holiday history, and the relevant Guizhou/Japan institutional calendar scopes. The bootstrap stores the source catalog only; holiday and school-break dates remain unimported until each dated record has a verifiable source.

- Cutoff correction: `daily_calendar.coverage_end` is the explicit seed-controlled boundary. The bootstrap no longer derives the end date from age 26 and validates the inclusive day count before writing. Dates from 2026-12-02 onward are reserved for later conversational growth.

- Monthly cutoff correction: five age-months after 2026-12-01 are excluded from this historical batch. The final included month is partial; 307 months × 18 dimensions = 5,526 retrieval prompts.

- Continuity model: the timeline seed defines persistent threads, daily state carry-forward, explicit transitions, dependencies and a day-close protocol. Open/blocked/paused items cannot silently disappear; completion/cancellation requires a reason and evidence. This is a recording contract, not invented biography.

- Continuity model: persistent life threads, daily state carry-forward, explicit transitions and dependencies. Open/blocked/paused items cannot silently disappear; completion/cancellation requires a reason and evidence. This is a recording contract, not invented biography.

- Parallel daily activity: one date may contain any number of ordered activity segments. The same unfinished thread may be interrupted, have another independent event inserted, then resume later that day. Segment sequence, optional known timestamps, parent thread and resume links preserve chronology without forcing activities into a single daily task or inventing clock times.

## 0–25岁时间轴与记忆来源口径（2026-12-05校准）

当前种子数组经实际长度校验后的统计为：

- 81个宏观人生阶段槽位（小学前按年、小学/初中/高中按学期、大学按月及其他阶段锚点）。
- 307个相对年龄月槽位，最后一个月仅覆盖至2026-12-01。
- 9,327个公历日历日期，2001-05-20至2026-12-01首尾包含。
- 5,526个月度检索提示（307个月×18维度）。
- 9,715个时间采集位置（81+307+9,327）。这不是事件数，也不是已完成记忆数。

字段语义严格区分：`total_period_slots`只表示宏观阶段；`total_retrieval_points`只表示月度检索提示；`total_capture_positions`才表示三种时间采集位置的合计。不得将旧版312个月、5,616检索点或2027-05-19日历边界混入当前版本。

经验索引的每条记录分别保存事件发生时间（`time`）与项目获知/记录时间（`knowledge_acquisition`）。当前9条已确认经历均来自用户聊天提供的设定/事实，不代表沈心沫本人第一人称回忆。人物参与角色、事件关系和因果关系分别记录；证据不足时因果状态保持`NOT_ESTABLISHED`。共同背景、教育顺序和组织—产品归属不能自动解释为因果。

经验索引当前包含16条来源支持的经历/背景记录：出生、家乡成长背景、学校阶段、青梅竹马与共同阅读、初中毕业升学分流、大学学习、语言能力、学习表现、创业与产品、25岁回国及婚姻等。EXP-008是回国与结婚的合并摘要，EXP-015与EXP-016是两个独立节点；统计事件链时不得把合并摘要重复算作第三个现实事件。学校阶段记录只确认学校经历，不代表已确认具体入学年份、班级或校内人物。
