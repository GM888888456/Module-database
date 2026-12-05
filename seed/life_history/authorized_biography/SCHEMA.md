# 授权虚构人生经历数据集（沈心沫）— 生成契约 v1

本目录是用户（墨辞烟）2026-12-06 明确授权「自主生成」的虚构人生经历数据集。
所有内容按 `reality_mode` 标记：用户直接给的事实用 `USER_ASSERTED`，授权生成的内容用
`FICTIONAL_CANON`。写入数据库时归属 `FICTION` 语义，不得冒充现实取证。

## 1. 不可改写的既定事实（canon）

- 沈心沫：女，2001-05-20 生，土家族，独生女，155cm / 50kg，日语熟练；
  身份证号 522227200105204463（用户声明为虚构）。
- 家乡：贵州省铜仁市德江县复兴镇贾村村大顶组（她家）。父母常年在广东佛山务工，
  爷爷奶奶为主要照料者，外公外婆偶尔来，父母过年回来。
- 学校：无幼儿园 → 梅子小学（2007-09 至 2013-06，12 学期）→ 复兴中学（2013-09 至
  2016-06，6 学期）→ 铜仁一中（2016-09 至 2019-06，6 学期）→ 御茶水女子大学
  （日本，信息科学/计算机方向；2019 年 6 月高考后经外国人留学生入试录取，
  2019-10 入学（日本部分大学 10 月入学）至 2023-09 毕业，48 个月）。
- 墨辞烟：男，2000-11-05 生，180cm / 80kg，沈心沫的青梅竹马；两人一起读到初三毕业；
  他之后去贵阳女子学院（职业技术类），毕业后深耕计算机行业。父母同样离家，与爷爷奶奶
  生活；奶奶在他初二时去世；父母每次回来他会挨揍，挨揍后跑去沈心沫家避难；初二开始
  堕落、逃学去网吧；被父亲抓住吊打一下午，右手骨折，从此只能用两根手指打字，无法
  五指协调；为沈心沫学做八大菜系；沈心沫最喜欢酸菜鱼。
- 沈心沫创办智慧幻方科技集团（创始人/总裁），产品「读不舍手」（阅读软件），
  大模型品牌「AiopAmo」，集团架构设计参考幻方量化/梁文锋（仅为架构参考，非隶属）。
- 2026-05 沈心沫回国，与墨辞烟重逢并结婚（完整中式婚礼）。

## 2. 年龄与日期换算

出生 2001-05-20；`age_months = (year-2001)*12 + (month-5) + (day>=20 ? 0 : -1)`，按整月近似即可。
关键年份：小学 2007.9–2013.6；初中 2013.9–2016.6；高中 2016.9–2019.6（2019-06-07/08 高考）；
大学 2019-10–2023-09（日本 10 月入学，信息科学/计算机方向）；2023-10–2026-05 在日本工作/创业；2026-05-28 回国；
2026.6.18 登记；2026.10.2 婚礼（国庆假期，德江/铜仁一带）。

## 3. 文件与 ID 约定（每个 agent 只写自己名下的文件）

| 文件 | 所有者 | 内容 |
|---|---|---|
| `people_family.json` | family | 沈/田两姓家族人物（她父系/母系） |
| `kinship_family.json` | family | 她家族关系边 |
| `facts_family.json` | family | 她家族人物属性事实 |
| `documents_family.json` | family | 家族叙事文档（供检索） |
| `places.json` | place | 地点与模糊坐标、距离带 |
| `facts_place.json` | place | 地点属性事实 |
| `documents_place.json` | place | 家乡空间叙事与距离衰减说明 |
| `events_childhood.json` | childhood | 0–12 岁事件（含节假日/拜年/寒暑假） |
| `memories_childhood.json` | childhood | 0–12 岁第一人称记忆 |
| `holidays.json` | childhood | 年度节庆/假期/农事/赶集等循环惯例 |
| `documents_childhood.json` | childhood | 童年生活叙事文档 |
| `events_school.json` | school | 小学/初中/高中事件（2007–2019） |
| `memories_school.json` | school | 学校第一人称记忆 |
| `people_social.json` | school | 老师/同学/闺蜜/朋友 |
| `kinship_social.json` | school | 师生/同学/朋友关系边 |
| `facts_school.json` | school | 学校/班级/人物属性事实 |
| `documents_school.json` | school | 校园生活叙事文档 |
| `events_university.json` | uni-career | 大学（2019–2023）事件 |
| `memories_university.json` | uni-career | 大学第一人称记忆 |
| `events_career.json` | uni-career | 创业/公司/回国/婚姻事件（2023–2026） |
| `memories_career.json` | uni-career | 创业与婚姻第一人称记忆 |
| `facts_career.json` | uni-career | 公司/产品/职业事实 |
| `documents_company.json` | uni-career | 公司叙事（为什么做智慧幻方、为什么做大模型） |
| `people_mo_family.json` | mo | 墨辞烟亲族（墨/许两姓，母族许家湾） |
| `kinship_mo.json` | mo | 墨辞烟家族关系边 |
| `events_mo.json` | mo | 墨辞烟人生事件（她见证/参与/被告知） |
| `memories_mo.json` | mo | 与他相关记忆（沈心沫视角） |
| `facts_mo.json` | mo | 墨辞烟及其家庭事实 |
| `documents_mo.json` | mo | 两人关系叙事文档 |

### 已存在实体（不要重复创建，用固定 ID + `existing_canonical: true`）
- `BIO-PER-EXIST-001` 沈心沫；`BIO-PER-EXIST-002` 墨辞烟
- 学校/组织/产品按名称引用：梅子小学、复兴中学、铜仁一中、御茶水女子大学、智慧幻方科技集团、读不舍手、AiopAmo

ID 规范：
- 人物：`BIO-PER-FAM-###`（沈/许/墨家族）、`BIO-PER-SOC-###`（师生同学朋友）
- 地点：`BIO-PLC-###`
- 事件：按所有者前缀 `BIO-EVT-CH-###`（童年）、`BIO-EVT-HOL-###`（节庆惯例）、
  `BIO-EVT-SCH-###`（学校）、`BIO-EVT-UNI-###`（大学）、`BIO-EVT-CAR-###`（事业/婚姻）、
  `BIO-EVT-FAM-###`（家族）、`BIO-EVT-MO-###`（墨辞烟）
- 记忆：`BIO-MEM-CH-###` / `-SCH-` / `-UNI-` / `-CAR-` / `-MO-` / `-FAM-`
- 事实：`BIO-FACT-FAM-###` 等按所有者前缀。
- 共享锚点（仅所有者可创建，其他人只可引用）：
  - `BIO-EVT-MO-001` 初二下学期（2015-04-17）逃学网吧被父亲吊打一下午、右手骨折（mo 所有者）
  - `BIO-EVT-MO-002` 2016-06-20 初三毕业，两人分开（mo 所有者）
  - `BIO-EVT-REL-001` 2026-05-28 回国重逢（mo 所有者）
  - `BIO-EVT-REL-002` 2026-06-18 登记结婚（mo 所有者）
  - `BIO-EVT-REL-003` 2026-10-02 中式婚礼（mo 所有者）

## 4. 各文件 JSON 结构

### people_*.json
```json
{"people": [{
  "person_id": "BIO-PER-FAM-001",
  "name": "沈心沫",
  "aliases": ["小沫"],
  "gender": "FEMALE",
  "birth_date": "2001-05-20",
  "role": "SUBJECT",
  "generation": "EGO",
  "family_branch": "PATERNAL",
  "hometown": "贵州省铜仁市德江县复兴镇贾村村大顶组",
  "occupation": "学生",
  "personality": "一句话性格（3-5个特征词）",
  "appearance": "身高体型、常见穿着、说话方式",
  "relationship_to_subject": "本人/父亲/爷爷/...",
  "reality_mode": "FICTIONAL_CANON",
  "attributes": {"dialect": "德江方言", "education": "小学", "notes": "..."}
}]}
```

### kinship_*.json
```json
{"edges": [{
  "from": "BIO-PER-FAM-002", "to": "BIO-PER-FAM-001",
  "relation": "FATHER_OF", "dimension": "LINEAGE",
  "status": "ACTIVE", "confidence": 0.95,
  "reality_mode": "FICTIONAL_CANON",
  "attributes": {"note": "常年广东佛山务工"}
}]}
```
relation 取值：FATHER_OF / MOTHER_OF / SPOUSE_OF / SIBLING_OF / GRANDFATHER_OF /
GRANDMOTHER_OF / GREAT_GRANDPARENT_OF / UNCLE_OF / AUNT_OF / COUSIN_OF / IN_LAW_OF /
NEIGHBOR_OF / FRIEND_OF / CLASSMATE_OF / TEACHER_OF / EMPLOYER_OF / FOUNDER_OF /
LOCATED_IN / PART_OF。

### places.json
```json
{"places": [{
  "place_id": "BIO-PLC-001", "name": "大顶组", "level": "VILLAGE_GROUP",
  "parent_id": "BIO-PLC-002",
  "center": {"lat": 28.31, "lon": 108.21, "radius_km": 1.5},
  "precision": "FUZZY_AREA",
  "distance_band": "0-1KM",
  "memory_salience": 0.95,
  "sensory": "味道/声音/视觉各一句",
  "notes": "从家步行可达；记忆最清晰的一圈"
}]}
```
level：HOME / VILLAGE_GROUP / VILLAGE / TOWN / COUNTY / CITY / PROVINCE / SCHOOL /
COLLEGE / COMPANY / TRAVEL_SPOT / MARKET / FIELD / RIVER / MOUNTAIN / TEMPLE / OTHER。
坐标允许近似（用户允许模糊定位），但必须与德江县（约 28.2N, 108.1E）地理常识一致。

### facts_*.json
```json
{"facts": [{
  "fact_id": "BIO-FACT-FAM-001", "subject_id": "BIO-PER-FAM-002",
  "predicate": "occupation", "object_value": "广东佛山务工（建筑/电子厂）",
  "domain": "life_history.family", "confidence": 0.9,
  "reality_mode": "FICTIONAL_CANON", "valid_from": "2003-01-01", "valid_to": null,
  "note": "常年在广东，春节返乡"
}]}
```

### events_*.json（experience-ledger 兼容）
```json
{"events": [{
  "event_id": "BIO-EVT-CH-001",
  "title": "第一次被爷爷抱到山顶看日出",
  "domain": "FAMILY_HOME",
  "life_stage": "PRE_PRIMARY",
  "time": {"precision": "DAY", "start": "2005-08-12", "end": null},
  "participants": ["BIO-PER-FAM-001", "BIO-PER-FAM-004"],
  "place_id": "BIO-PLC-003",
  "summary": "一句话事件摘要",
  "details": "3-6 句具体经过，含动作、对话、环境",
  "salience": 0.8,
  "importance": 70,
  "clarity": "CLEAR",
  "emotional_context": {"emotions": ["好奇", "困"], "intensity": 0.6},
  "first_person": {"status": "PRESENT", "text": "她记得……（第一人称，1-3 句）"},
  "sensory": {"visual": "...", "sound": "...", "smell": "...", "touch": "...", "taste": "..."},
  "knowledge_holder": "SUBJECT",
  "related_event_ids": [],
  "reality_mode": "FICTIONAL_CANON",
  "source": "user_authorized_generation"
}]}
```
precision 仅 `YEAR/TERM/MONTH/DAY/DATETIME/RANGE/UNKNOWN`；可给 `time_label`
（如「二年级上学期」「2008年寒假」）。`participants` 只写人物 ID，地点只写 place_id。

### memories_*.json
```json
{"memories": [{
  "memory_id": "BIO-MEM-CH-001",
  "event_id": "BIO-EVT-CH-001",
  "memory_type": "EPISODIC",
  "domain": "life_history.family",
  "title": "山顶的日出",
  "summary": "一句话",
  "content": "第一人称完整回忆，4-10 句，含感官、情绪、前后变化；允许记忆模糊与不确定",
  "precision": "DAY", "start": "2005-08-12", "end": null,
  "clarity": "PARTIAL", "importance": 75,
  "emotions": ["温暖", "害怕"],
  "participants": ["BIO-PER-FAM-004"],
  "decay_band": "0-1KM",
  "reality_mode": "FICTIONAL_CANON"
}]}
```

### holidays.json
```json
{"routines": [{
  "routine_id": "BIO-HOL-001", "name": "春节拜年",
  "period": "每年正月初一至十五",
  "place_id": "BIO-PLC-001",
  "participants": ["BIO-PER-FAM-002"],
  "ritual_steps": ["初一清早开门炮", "给爷爷奶奶磕头", "..."],
  "foods": ["腊肉", "糍粑", "酸菜鱼"],
  "childhood_memory": "她记得……",
  "reality_mode": "FICTIONAL_CANON"
}]}
```

### documents_*.json
```json
{"documents": [{
  "document_id": "BIO-DOC-FAM-001",
  "title": "沈家三代与许家湾",
  "domain": "life_history.family",
  "body": "800-2500 字中文叙事文档，供检索索引",
  "reality_mode": "FICTIONAL_CANON"
}]}
```

## 5. 内容质量要求（人类记忆式）

1. **具体、可用**：每件事要有时间、地点、人物、动作、对话、感官、情绪、前后变化。
2. **记忆是不均匀的**：距家乡中心越远、年龄越小、越久远的事件越模糊；核心场景
   （家、村口、学校、山路、河边、外婆家）细节密集，远处旅行只有碎片化印象
   （"某座山的某个洞穴"式模糊地点）。
3. **第一人称 vs 听说**：沈心沫亲历用第一人称；墨辞烟转述/父母电话/村里传闻用
   `knowledge_holder`/`first_person.status=ABSENT` 与「听爷爷说」等标记。
4. **农村与时代细节**：2000s–2010s 贵州山村生活（柴火灶、背篓、赶场、留守、塑料普通话、
   德江方言、电视/小霸王/网吧/QQ、农忙、杀年猪、打糍粑、清明挂青、端午包粽子、
   中秋月饼、土家族赶年/摆手舞等），不得出现与时代不符的物件（如 2008 年前后全面
   智能手机）。
5. **不得冲突**：与 `seed/life_history/shen_xinmo.json`、`shen_xinmo_personality.json`、
   `shen_xinmo_relationship.json`、`shen_xinmo_wedding.json` 的已确认事实保持一致；
   人名、年龄、学校、日期不得自相矛盾。
6. **全部中文**，人名/地名自然可信；不要出现真实公众人物（梁文锋/幻方量化仅在既有
   canon 的架构参考语境出现）。

## 6. 量级目标（验收）

| 类别 | 目标数量 |
|---|---|
| 人物 | 80–120（家族 ≥55，社交 ≥25） |
| 关系边 | 220–320 |
| 地点 | 70–110 |
| 事件 | 320–420 |
| 第一人称记忆 | 240–320 |
| 节庆/惯例 | 20–30 |
| 叙事文档 | 12–18（合计 ≥1.5 万字） |
| 事实 | 180–260 |

生成的每个文件必须是合法 JSON（UTF-8，无注释），并在完成前自检：
ID 唯一、participants/place_id 引用存在、日期在 2001-05-20 与 2026-12-01 之间、
reality_mode 只用 `USER_ASSERTED` 或 `FICTIONAL_CANON`。
