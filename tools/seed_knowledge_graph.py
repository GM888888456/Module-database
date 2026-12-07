#!/usr/bin/env python3
"""知识图谱种子数据（066 交叉引用基础设施验收用）。

灌入一批**带交叉引用**的知识节点，验证「课本知识 ↔ 人物 ↔ 事件 ↔ 抉择 ↔
生活常识 ↔ 科学概念」可顺着 related_*_ids 互相跳转：

- knowledge_concepts：8 个概念节点成图谱（算法复杂度 ↔ 离散数学 ↔ 她的抉择；
  拼音与汉字 ↔ 写字/作文；打猪草与喂猪；模型算力与数字阅读），并挂接
  entities/facts/timeline_events。
- knowledge_source_registry：2 条新来源（课本 TEXTBOOK / 生活常识 OTHER）。
- knowledge_documents + knowledge_document_chunks：3 篇文档 5 个块，
  块级 related_entity_ids/related_fact_ids/related_concept_ids/
  related_decision_ids 全部指向真实行。

固定 UUID + 先查后插（幂等）：重复运行不重复写入、不重复计存储。
DSN 从环境变量读取（绝不硬编码）：
  AMO_DATA_TEST_OWNER_DSN（回退 AMO_DATA_DATABASE_URL）
用法::

    AMO_DATA_TEST_OWNER_DSN=postgresql://amo_data:***@host/amo_data \
    python3 tools/seed_knowledge_graph.py
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

OWNER_DSN = (
    os.getenv("AMO_DATA_TEST_OWNER_DSN") or os.getenv("AMO_DATA_DATABASE_URL") or ""
)

# -- 真实行引用（现有库中已存在的 id） --------------------------------------
ENT_SHEN_XINMO = "0090fa37-e037-48b2-b696-f53f54ceb6b4"  # 沈心沫
ENT_LI_GUOFEN = "eff0ff70-2e1c-5344-9957-cfb302c3f9de"  # 李国芬（小学班主任）
FACT_PINYIN = "378af364-1624-59e2-9f3d-f1f0fb3eae95"  # BIO-KNW-001 拼音与汉字
FACT_WRITING = "f250317b-0973-5543-8068-096d2fc0eee3"  # BIO-KNW-002 写字习惯
FACT_COMPOSITION = "efc6eacb-5a35-5107-b69f-e24b9e321980"  # BIO-KNW-003 作文
FACT_LIFE_SKILL_PIG = "4f74bcdd-6f7a-5aaa-898d-085aeeeaadf9"  # 打猪草与喂猪
SRC_ALGO = "5a314fe3-d66a-5af0-9a51-e6bf4ccdf13e"  # 算法复杂度与P/NP问题
DEC_INVEST_COMPUTE = "12c619a5-952c-534f-805c-294f9d235399"  # 盈余全投模型算力
DEC_NO_FISSION = "374371a9-8003-54aa-8a91-34b8ad91ec1a"  # 决定不做社交裂变
DEC_ICU_NIGHT = "29ba3b1e-6fe8-5f29-8acc-1f6bd50786bf"  # 公进监护室当天的决定
DEC_PIG_GRASS_CYCLE = "164644ac-f6a9-54a6-8af6-2a69152f7ca0"  # 打猪草与喂猪惯例
DEC_FIRST_PIG_GRASS = "8d7389e6-a3df-5038-a950-5aa7c3492871"  # 第一次背猪草

# -- 固定 UUID（种子身份，幂等键） ------------------------------------------
CONCEPT_ALGO = "a1000000-0000-0000-0000-000000000001"
CONCEPT_DISCRETE = "a1000000-0000-0000-0000-000000000002"
CONCEPT_HER_DECISION = "a1000000-0000-0000-0000-000000000003"
CONCEPT_PINYIN = "a1000000-0000-0000-0000-000000000004"
CONCEPT_WRITING = "a1000000-0000-0000-0000-000000000005"
CONCEPT_COMPOSITION = "a1000000-0000-0000-0000-000000000006"
CONCEPT_PIG_GRASS = "a1000000-0000-0000-0000-000000000007"
CONCEPT_MODEL_COMPUTE = "a1000000-0000-0000-0000-000000000008"

SRC_TEXTBOOK = "b1000000-0000-0000-0000-000000000001"
SRC_LIFE_COMMON = "b1000000-0000-0000-0000-000000000002"
SRC_SCIENCE_READING = "b1000000-0000-0000-0000-000000000003"
DOC_CHINESE = "b2000000-0000-0000-0000-000000000001"
DOC_LIFE = "b2000000-0000-0000-0000-000000000002"
DOC_SCIENCE = "b2000000-0000-0000-0000-000000000003"


def _sha(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


CONCEPTS: list[dict] = [
    {
        "id": CONCEPT_ALGO,
        "domain": "science",
        "subject": "computer_science",
        "concept_key": "algorithm_complexity",
        "title": "算法复杂度",
        "definition": "算法随输入规模增长所消耗的时间与空间；O 记号给出上界，P vs NP 追问易验证是否易解。",
        "aliases": ["时间复杂度", "空间复杂度", "P/NP问题"],
        "related_concept_ids": [CONCEPT_DISCRETE],
        "related_entity_ids": [ENT_SHEN_XINMO],
    },
    {
        "id": CONCEPT_DISCRETE,
        "domain": "science",
        "subject": "computer_science",
        "concept_key": "discrete_mathematics",
        "title": "离散数学",
        "definition": "图灵机、有限状态机、正则语言、布尔代数与图论——编译原理与自动机的数学基础。",
        "aliases": ["图灵机", "有限状态机"],
        "related_concept_ids": [CONCEPT_ALGO, CONCEPT_HER_DECISION],
        "related_decision_ids": [DEC_NO_FISSION],
    },
    {
        "id": CONCEPT_HER_DECISION,
        "domain": "life",
        "subject": "decision_making",
        "concept_key": "her_decision",
        "title": "她的抉择",
        "definition": "她在关键节点的决断方式：读报告拆竞品、算清成本再拍板；决定不做社交裂变、盈余全投模型算力。",
        "aliases": ["她的决定", "关键抉择"],
        "related_concept_ids": [CONCEPT_DISCRETE],
        "related_entity_ids": [ENT_SHEN_XINMO],
        "related_decision_ids": [DEC_INVEST_COMPUTE, DEC_NO_FISSION, DEC_ICU_NIGHT],
    },
    {
        "id": CONCEPT_PINYIN,
        "domain": "chinese",
        "subject": "primary_school",
        "concept_key": "pinyin_and_characters",
        "title": "拼音与汉字",
        "definition": "23 个声母、24 个韵母、16 个整体认读音节；按笔顺规则在田字格里写字；用音序和部首查字典。",
        "aliases": ["声母", "韵母", "整体认读音节"],
        "related_concept_ids": [CONCEPT_WRITING, CONCEPT_COMPOSITION],
        "related_entity_ids": [ENT_SHEN_XINMO, ENT_LI_GUOFEN],
        "related_fact_ids": [FACT_PINYIN],
    },
    {
        "id": CONCEPT_WRITING,
        "domain": "chinese",
        "subject": "primary_school",
        "concept_key": "writing_habits",
        "title": "写字与书写习惯",
        "definition": "铅笔字转钢笔字；间架结构、横平竖直；写字姿势和握笔姿势。「手抬高些，字要写正」。",
        "aliases": ["钢笔字", "间架结构"],
        "related_concept_ids": [CONCEPT_PINYIN],
        "related_entity_ids": [ENT_LI_GUOFEN],
        "related_fact_ids": [FACT_WRITING],
    },
    {
        "id": CONCEPT_COMPOSITION,
        "domain": "chinese",
        "subject": "primary_school",
        "concept_key": "composition_basics",
        "title": "作文起步与修改",
        "definition": "从写一段话开始；按顺序写事；写事要写细，写细才有人信。红笔波浪线标好句、当堂念范文。",
        "aliases": ["写事要写细", "流水账"],
        "related_concept_ids": [CONCEPT_PINYIN],
        "related_entity_ids": [ENT_LI_GUOFEN],
        "related_fact_ids": [FACT_COMPOSITION],
    },
    {
        "id": CONCEPT_PIG_GRASS,
        "domain": "life",
        "subject": "daily_skill",
        "concept_key": "pig_grass_and_feeding",
        "title": "打猪草与喂猪",
        "definition": "农村日常：上午上坡打猪草，冬猪草硬割得慢；晚上喂猪敲着猪食盆喊「啰啰啰」；食不够猪会拱槽。",
        "aliases": ["猪草", "喂猪", "背篓"],
        "related_entity_ids": [ENT_SHEN_XINMO],
        "related_fact_ids": [FACT_LIFE_SKILL_PIG],
        "related_decision_ids": [DEC_PIG_GRASS_CYCLE, DEC_FIRST_PIG_GRASS],
    },
    {
        "id": CONCEPT_MODEL_COMPUTE,
        "domain": "science",
        "subject": "industry",
        "concept_key": "model_computing_and_digital_reading",
        "title": "模型算力与数字阅读",
        "definition": "数字阅读行业的产品与算力决策：拆竞品、算账单，盈余全部投模型算力；不做社交裂变。",
        "aliases": ["算力投入", "数字阅读"],
        "related_concept_ids": [CONCEPT_ALGO],
        "related_decision_ids": [DEC_INVEST_COMPUTE],
    },
]

SOURCES: list[dict] = [
    {
        "id": SRC_TEXTBOOK,
        "domain": "chinese",
        "source_type": "TEXTBOOK",
        "title": "人教版语文课本（一至六年级）",
        "source_ref": "seed:authorized_biography/knowledge_school.json",
        "reality_mode": "FICTIONAL_CANON",
        "visibility": "PRIVATE",
        "partition": "GROWTH",
    },
    {
        "id": SRC_LIFE_COMMON,
        "domain": "life",
        "source_type": "OTHER",
        "title": "生活常识记录（农事/灶房/日常）",
        "source_ref": "seed:life_history",
        "reality_mode": "FICTIONAL_CANON",
        "visibility": "PRIVATE",
        "partition": "GROWTH",
    },
    {
        # knowledge_documents.source_id 唯一：科学读物单独建源，不复用
        # 已被并行语料占用的 SRC_ALGO。
        "id": SRC_SCIENCE_READING,
        "domain": "science",
        "source_type": "REFERENCE",
        "title": "科学读物笔记：算法复杂度与离散数学",
        "source_ref": "seed:tools/seed_knowledge_graph.py",
        "reality_mode": "REAL_WORLD_SOURCE",
        "visibility": "PUBLIC",
        "partition": "GROWTH",
    },
]

DOCUMENTS: list[dict] = [
    {
        "id": DOC_CHINESE,
        "source_id": SRC_TEXTBOOK,
        "domain": "chinese",
        "title": "语文课本知识：拼音、汉字与作文",
        "file_name": "chinese_textbook_knowledge.md",
        "related_entity_ids": [ENT_SHEN_XINMO, ENT_LI_GUOFEN],
        "related_fact_ids": [FACT_PINYIN, FACT_WRITING, FACT_COMPOSITION],
        "related_concept_ids": [CONCEPT_PINYIN, CONCEPT_WRITING, CONCEPT_COMPOSITION],
    },
    {
        "id": DOC_LIFE,
        "source_id": SRC_LIFE_COMMON,
        "domain": "life",
        "title": "生活常识：打猪草与喂猪",
        "file_name": "life_common_sense_pig_grass.md",
        "related_entity_ids": [ENT_SHEN_XINMO],
        "related_fact_ids": [FACT_LIFE_SKILL_PIG],
        "related_concept_ids": [CONCEPT_PIG_GRASS],
        "related_decision_ids": [DEC_PIG_GRASS_CYCLE, DEC_FIRST_PIG_GRASS],
    },
    {
        "id": DOC_SCIENCE,
        "source_id": SRC_SCIENCE_READING,
        "domain": "science",
        "title": "科学读物：算法复杂度与离散数学",
        "file_name": "science_algorithm_complexity.md",
        "related_concept_ids": [CONCEPT_ALGO, CONCEPT_DISCRETE, CONCEPT_MODEL_COMPUTE],
        "related_decision_ids": [DEC_NO_FISSION, DEC_INVEST_COMPUTE],
    },
]

CHUNKS: list[dict] = [
    {
        "id": "b3000000-0000-0000-0000-000000000001",
        "document_id": DOC_CHINESE,
        "source_id": SRC_TEXTBOOK,
        "domain": "chinese",
        "chunk_index": 0,
        "section_title": "拼音与汉字",
        "content": (
            "人教版语文一年级上册（2007年修订本）：23个声母、24个韵母、16个整体认读音节；"
            "按笔顺规则在田字格里写字；用音序和部首查字典。"
            "她前后鼻音和平翘舌分不清，「n/l」在德江方言里常混；多音字靠死记。"
            "入学前奶奶用粉笔在洗衣旧木板上教她写「沈心沫」三个字；"
            "一二三年级班主任李国芬把拼音一个一个纠，写错一横就擦掉重写。"
        ),
        "related_entity_ids": [ENT_SHEN_XINMO, ENT_LI_GUOFEN],
        "related_fact_ids": [FACT_PINYIN],
        "related_concept_ids": [CONCEPT_PINYIN],
    },
    {
        "id": "b3000000-0000-0000-0000-000000000002",
        "document_id": DOC_CHINESE,
        "source_id": SRC_TEXTBOOK,
        "domain": "chinese",
        "chunk_index": 1,
        "section_title": "作文起步与修改",
        "content": (
            "从写一段话开始；按顺序写事。三年级作文《我的奶奶》被李国芬用红笔画波浪线念给全班听"
            "（「奶奶的手像树皮，可是摸我的头很轻」）。"
            "田应碧批过「流水账」，那句「写事要写细，写细才有人信」她花了一年才真正听懂。"
        ),
        "related_entity_ids": [ENT_LI_GUOFEN],
        "related_fact_ids": [FACT_COMPOSITION],
        "related_concept_ids": [CONCEPT_COMPOSITION],
    },
    {
        "id": "b3000000-0000-0000-0000-000000000003",
        "document_id": DOC_LIFE,
        "source_id": SRC_LIFE_COMMON,
        "domain": "life",
        "chunk_index": 0,
        "section_title": "打猪草与喂猪",
        "content": (
            "打猪草与喂猪是农村生活的日常课：上午上坡打猪草，冬猪草硬、割得慢；"
            "下午和同伴比赛，背篓装得冒尖。晚上喂猪，敲着猪食盆喊「啰啰啰」；"
            "猪食不够，猪拱槽，人心里发虚。第一次背猪草，背篓带子勒进肩膀。"
        ),
        "related_entity_ids": [ENT_SHEN_XINMO],
        "related_fact_ids": [FACT_LIFE_SKILL_PIG],
        "related_concept_ids": [CONCEPT_PIG_GRASS],
        "related_decision_ids": [DEC_PIG_GRASS_CYCLE, DEC_FIRST_PIG_GRASS],
    },
    {
        "id": "b3000000-0000-0000-0000-000000000004",
        "document_id": DOC_SCIENCE,
        "source_id": SRC_SCIENCE_READING,
        "domain": "science",
        "chunk_index": 0,
        "section_title": "算法复杂度",
        "content": (
            "算法复杂度描述算法随输入规模增长所消耗的时间与空间：O 记号给出上界，"
            "P vs NP 追问「解容易验证的问题是否也容易解」。"
            "她读数字阅读行业报告并拆了三个竞品，记了三条，决定不做社交裂变；"
            "审六月经营月报时决定盈余全部投模型算力——复杂度估算就是她的决策底账。"
        ),
        "related_entity_ids": [ENT_SHEN_XINMO],
        "related_concept_ids": [CONCEPT_ALGO, CONCEPT_MODEL_COMPUTE],
        "related_decision_ids": [DEC_NO_FISSION, DEC_INVEST_COMPUTE],
    },
    {
        "id": "b3000000-0000-0000-0000-000000000005",
        "document_id": DOC_SCIENCE,
        "source_id": SRC_SCIENCE_READING,
        "domain": "science",
        "chunk_index": 1,
        "section_title": "离散数学",
        "content": (
            "离散数学：图灵机、有限状态机与正则语言，加上布尔代数与图论，"
            "是编译原理、自动机与算法复杂度分析的数学基础。"
        ),
        "related_concept_ids": [CONCEPT_DISCRETE, CONCEPT_ALGO],
        "related_decision_ids": [DEC_NO_FISSION],
    },
]


async def _insert_missing(
    conn: asyncpg.Connection, table: str, rows: list[dict], columns: list[str]
) -> int:
    """先查后插（幂等）：只写入尚不存在的固定 id 行。"""
    if not rows:
        return 0
    existing = {
        str(record["id"])
        for record in await conn.fetch(
            f"SELECT id FROM {table} WHERE id = ANY($1::uuid[])",
            [row["id"] for row in rows],
        )
    }
    inserted = 0
    for row in rows:
        if row["id"] in existing:
            continue
        values = []
        for column in columns:
            value = row.get(column)
            # *_ids 数组列缺省补空数组（列 NOT NULL，显式 None 会绕过 DEFAULT）。
            if value is None and column.endswith("_ids"):
                value = []
            values.append(value)
        placeholders = ", ".join(f"${index + 1}" for index in range(len(columns)))
        await conn.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
            *values,
        )
        inserted += 1
    return inserted


async def main() -> int:
    if not OWNER_DSN:
        print("缺少 AMO_DATA_TEST_OWNER_DSN（或 AMO_DATA_DATABASE_URL）", file=sys.stderr)
        return 2
    conn = await asyncpg.connect(OWNER_DSN)
    try:
        n_sources = await _insert_missing(
            conn,
            "knowledge_source_registry",
            SOURCES,
            [
                "id", "domain", "source_type", "title", "source_ref",
                "reality_mode", "visibility", "partition",
            ],
        )
        n_concepts = await _insert_missing(
            conn,
            "knowledge_concepts",
            [
                {
                    **concept,
                    "prerequisites": concept.get("prerequisites", []),
                    "source_ids": [],
                    "verification": "INFERRED",
                    "visibility": "PRIVATE",
                    "partition": "GROWTH",
                    "source_ref": "seed:tools/seed_knowledge_graph.py",
                }
                for concept in CONCEPTS
            ],
            [
                "id", "domain", "subject", "concept_key", "title", "definition",
                "aliases", "prerequisites", "related_concept_ids",
                "related_entity_ids", "related_fact_ids", "related_decision_ids",
                "source_ids", "verification", "visibility", "partition",
                "source_ref",
            ],
        )
        n_docs = await _insert_missing(
            conn,
            "knowledge_documents",
            [
                {
                    **document,
                    "media_type": "text/markdown",
                    "file_extension": ".md",
                    "content_sha256": _sha(document["title"]),
                    "original_bytes": document["title"].encode("utf-8"),
                    "original_size_bytes": len(document["title"].encode("utf-8")),
                    "extracted_characters": len(document["title"]),
                    "parser_name": "seed_knowledge_graph",
                    "parser_version": "1",
                    "language_code": "zh",
                    "visibility": "PRIVATE",
                    "partition": "GROWTH",
                    "source_ref": "seed:tools/seed_knowledge_graph.py",
                }
                for document in DOCUMENTS
            ],
            [
                "id", "source_id", "domain", "title", "file_name", "media_type",
                "file_extension", "content_sha256", "original_bytes",
                "original_size_bytes", "extracted_characters", "parser_name",
                "parser_version", "language_code", "related_entity_ids",
                "related_fact_ids", "related_concept_ids",
                "related_decision_ids", "visibility", "partition", "source_ref",
            ],
        )
        n_chunks = await _insert_missing(
            conn,
            "knowledge_document_chunks",
            [
                {
                    **chunk,
                    "search_text": chunk["content"],
                    # character_start/end 为 NOT NULL（含 >= 校验）。
                    "character_start": 0,
                    "character_end": len(chunk["content"]),
                    "visibility": "PRIVATE",
                    "partition": "GROWTH",
                    "source_ref": "seed:tools/seed_knowledge_graph.py",
                }
                for chunk in CHUNKS
            ],
            [
                "id", "document_id", "source_id", "domain", "chunk_index",
                "section_title", "content", "search_text",
                "character_start", "character_end",
                "related_entity_ids", "related_fact_ids",
                "related_concept_ids", "related_decision_ids",
                "visibility", "partition", "source_ref",
            ],
        )
        print(
            f"seeded: sources+{n_sources} concepts+{n_concepts} documents+{n_docs} "
            f"chunks+{n_chunks}（幂等：已存在的行跳过）"
        )
        counts = await conn.fetch(
            "SELECT"
            " (SELECT count(*) FROM knowledge_concepts) AS concepts,"
            " (SELECT count(*) FROM knowledge_documents) AS documents,"
            " (SELECT count(*) FROM knowledge_document_chunks) AS chunks,"
            " (SELECT count(*) FROM knowledge_concepts WHERE array_length(related_concept_ids, 1) > 0) AS concept_edges"
        )
        print(f"now: {dict(counts[0])}")
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))