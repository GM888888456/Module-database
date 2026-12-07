# customs_current 语料清单

风土人情 / 时事 / 实用技能 / 网络文化 四类可检索语料。

- domain：`customs_current`（全部文档与 chunks）。
- 分类（category）存于两处：
  - `knowledge_source_registry.metadata->>'category'`（文档级）；
  - `knowledge_document_chunks.tags`（chunk 级，形如 `{category:家乡风土,place:德江}`）。
- 四类：`家乡风土`（hometown/）、`时事常识`（current/）、`实用技能`（skills/）、`网络文化`（netculture/）。
- reality_mode：`REAL_WORLD_SOURCE`（公开常识，模型生成）；verification：`UNCONFIRMED`（未逐条人工核实）。
- freshness：`CURRENT`（风土/技能/网络文化等稳定知识）或 `NEEDS_REVIEW`（时事类，时效敏感，需定期复核）。
- 加载方式：`tools/seed_customs_current.py`（复用 `amo_data.local_document_ingest` 的 jieba 分词与 chunk 管线，写入 knowledge_source_registry + knowledge_documents + knowledge_document_chunks，幂等）。
- 词表：`lexicon_terms.json` → `knowledge_local_terms`（检索扩展用别名，domain=customs_current）。

## 文件清单
- hometown/01_dejiang.md 德江县风土（天麻/傩戏/土家习俗/方言/气候）
- hometown/02_tongren.md 铜仁市风土（梵净山/石阡温泉/万山汞都/区县）
- hometown/03_guiyang.md 贵阳市风土（小吃谱系/地标/方言/气候）
- hometown/04_guizhou_food.md 贵州美食地图（酸汤/辣子鸡/蘸水/折耳根）
- hometown/05_jinhua_overview.md 金华市风土（方言/气候/煲汤文化）
- hometown/06_jinhua_food.md 金华美食（火腿/酥饼/县市美食）
- hometown/07_jinhua_places.md 金华景点（横店/双龙洞/诸葛八卦村/义乌）
- hometown/08_south_climate.md 南方气候（湿冷/回南天/梅雨/凝冻）
- hometown/09_dialect_glossary.md 方言速查（德江/铜仁/贵阳+金华）
- current/01_news_framework.md 怎么读新闻（锚点/热词/辨伪）
- current/02_ai_tech.md AI 与科技进展（大模型/航天重器/新能源）
- current/03_society.md 社会民生热点（就业/人口/消费/健康/文体）
- current/04_macro_intl.md 国际与宏观常识（国际新闻/经济指标/信息源分级）
- current/05_calendar_festivals.md 节日节气与生活日历
- skills/01_hair_outfit.md 理发与穿搭
- skills/02_makeup_skincare.md 化妆与护肤
- skills/03_storage_repair.md 收纳与维修 basics
- skills/04_first_aid.md 急救与应急
- skills/05_documents_travel.md 证件办理与高铁/飞机出行
- netculture/01_weibo_hotsearch.md 微博热搜与热搜文化
- netculture/02_memes_2020_2022.md 梗的来龙去脉 2020-2022
- netculture/03_memes_2023_2025.md 梗的来龙去脉 2023-2025
- netculture/04_bilibili.md B 站生态与术语
- netculture/05_weibo_ecosystem.md 微博生态与术语
- netculture/06_douyin.md 抖音生态与术语
- netculture/07_tieba.md 贴吧生态与术语
- netculture/08_platform_compare_xiaohongshu.md 平台对比与小红书/知乎