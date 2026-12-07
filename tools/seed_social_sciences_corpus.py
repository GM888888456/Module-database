#!/usr/bin/env python3
"""社会科学语料入库（social_sciences 域 · GROWTH 分区）。

读 ``knowledge/social_sciences/*.md``，用生产同款解析/分块管线
（``amo_data.local_document_ingest.extract_document`` / ``chunk_document``，
jieba 分词生成 search_text）写入：

  * knowledge_source_registry  —— 每文档一条来源记录（category 在 metadata）
  * knowledge_documents        —— 原文字节 + 校验和（domain=social_sciences）
  * knowledge_document_chunks  —— 分块正文（tags=[domain, category]）
  * knowledge_local_terms      —— 中英/别名同义词扩展（提升 local-search 召回）

INSERT 语句与 ``local_knowledge_routes.import_local_document`` 同构，
不改动任何现有接线；幂等：按 (domain, content_sha256, visibility) 跳过已存在文档。

用法（容器内，runtime DSN）::

    docker cp knowledge/social_sciences <api>:/tmp/social_sciences
    docker cp tools/seed_social_sciences_corpus.py <api>:/tmp/
    docker exec <api> python3 /tmp/seed_social_sciences_corpus.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, "/app/src") if Path("/app/src").is_dir() else None

import asyncpg  # noqa: E402
from amo_data.local_document_ingest import chunk_document, extract_document  # noqa: E402

DOMAIN = "social_sciences"
VISIBILITY = "PUBLIC"
PARTITION = "GROWTH"
CORPUS = os.environ.get("SOCIAL_SCIENCES_CORPUS_DIR", "/tmp/social_sciences")
TERMINAL_PRINCIPAL_ID = uuid.UUID("6b93773e-0279-433c-8827-b3cb7a5566fb")

# 文件名 -> (category, 标题, jurisdiction)
DOCUMENTS = {
    "politics_01_form_of_government.md": (
        "politics", "政体与国家制度总论：分类、原理与比较", None),
    "politics_02_china_system_international_relations.md": (
        "politics", "中国政治制度与国际关系常识", "CN"),
    "economics_01_micro_macro_principles.md": (
        "economics", "微观与宏观经济原理：供需、GDP、通胀、货币、财政", None),
    "economics_02_trade_and_finance.md": (
        "economics", "国际贸易与金融市场常识：贸易、股票、债券、基金、利率", None),
    "law_01_civil_and_labor_law.md": (
        "law", "民法常识（合同/婚姻/继承）与劳动法", "CN"),
    "law_02_criminal_and_economic_law.md": (
        "law", "刑法常识与经济法（公司法/税务/市场规制）", "CN"),
    "workplace_01_job_search_and_communication.md": (
        "workplace", "求职、简历、面试与职场沟通/向上管理", None),
    "workplace_02_labor_rights_and_teamwork.md": (
        "workplace", "职场劳动权益实务与团队协作", "CN"),
    "finance_01_savings_invest_insurance_tax.md": (
        "finance", "储蓄、投资、保险、税务基础原理", None),
    "finance_02_asset_allocation_management.md": (
        "finance", "资产配置与家庭/企业财务实操", "CN"),
}

# 检索同义词扩展（canonical <-> alias），供 /v1/knowledge/local-search 查询扩词。
LOCAL_TERMS = [
    ("国内生产总值", "GDP"),
    ("国内生产总值", "Gross Domestic Product"),
    ("消费者物价指数", "CPI"),
    ("生产者物价指数", "PPI"),
    ("个人所得税", "个税"),
    ("增值税", "VAT"),
    ("贷款市场报价利率", "LPR"),
    ("住房公积金", "公积金"),
    ("五险一金", "五项社会保险"),
    ("经济补偿金", "经济补偿"),
    ("违法解除赔偿金", "2N赔偿"),
    ("竞业限制", "竞业禁止"),
    ("劳务派遣", "人才派遣"),
    ("有限责任公司", "有限公司"),
    ("股份有限公司", "股份公司"),
    ("法人人格否认", "刺破公司面纱"),
    ("法人人格否认", "公司人格否认"),
    ("定期寿险", "定期人寿保险"),
    ("重大疾病保险", "重疾险"),
    ("指数基金", "被动基金"),
    ("量化宽松", "QE"),
    ("量化宽松", "quantitative easing"),
    ("比较优势", "comparative advantage"),
    ("人民代表大会", "人大"),
    ("政治协商会议", "政协"),
    ("民族区域自治", "民族自治"),
    ("离婚冷静期", "冷静期"),
    ("夫妻共同财产", "共同财产"),
    ("善意取得", "即时取得"),
    ("应急储备金", "紧急备用金"),
    ("应急储备金", "应急准备金"),
    ("资产配置", "资产分配"),
    ("再平衡", "再调整"),
    ("定投", "美元成本平均法"),
    ("净资产", "净财富"),
    ("现金转换周期", "现金周期"),
    ("非法吸收公众存款", "非吸"),
    ("虚开增值税专用发票", "虚开发票"),
    ("小型微利企业", "小微企业"),
    ("离婚经济补偿", "家务劳动补偿"),
]


async def main() -> None:
    dsn = os.environ["AMO_DATA_DATABASE_URL"]
    conn = await asyncpg.connect(dsn)
    inserted_docs = 0
    inserted_chunks = 0
    skipped = 0
    try:
        for file_name, (category, title, jurisdiction) in DOCUMENTS.items():
            path = Path(CORPUS) / file_name
            raw = path.read_bytes()
            extracted = extract_document(file_name, raw)
            chunks = chunk_document(extracted)
            if not chunks:
                raise RuntimeError(f"no chunks for {file_name}")
            source_ref = f"local://corpus/{DOMAIN}/{category}/{file_name}"
            async with conn.transaction():
                existing = await conn.fetchval(
                    "SELECT id FROM knowledge_documents"
                    " WHERE domain=$1 AND content_sha256=$2 AND visibility=$3",
                    DOMAIN, extracted.sha256, VISIBILITY,
                )
                if existing:
                    skipped += 1
                    print(f"SKIP  {file_name} (already imported)")
                    continue
                source = await conn.fetchrow(
                    """
                    INSERT INTO knowledge_source_registry(
                        domain, source_type, title, publisher, canonical_uri,
                        language_code, jurisdiction, reliability, applicability,
                        checksum, source_ref, verification, visibility,
                        partition, mutability, metadata, idempotency_key,
                        created_by, reality_mode, freshness
                    ) VALUES (
                        $1,'REFERENCE',$2,'LOCAL_CORPUS',NULL,$3,$4,'EDITORIAL',
                        $5::jsonb,$6,$7,'UNCONFIRMED',$8,$9,'APPEND_ONLY',
                        $10::jsonb,$11,$12,'REAL_WORLD_SOURCE','CURRENT'
                    )
                    RETURNING id
                    """,
                    DOMAIN, title, "zh", jurisdiction,
                    json.dumps({"category": category}),
                    extracted.sha256, source_ref, VISIBILITY, PARTITION,
                    json.dumps({
                        "category": category,
                        "file_name": file_name,
                        "media_type": "text/markdown",
                        "corpus": "social_sciences_v1",
                        "local_only": True,
                    }),
                    f"social-sciences:{extracted.sha256}:{VISIBILITY}",
                    TERMINAL_PRINCIPAL_ID,
                )
                document = await conn.fetchrow(
                    """
                    INSERT INTO knowledge_documents(
                        source_id, domain, title, file_name, media_type,
                        file_extension, content_sha256, original_bytes,
                        original_size_bytes, extracted_characters, parser_name,
                        parser_version, language_code, jurisdiction, edition,
                        visibility, partition, source_ref, imported_by
                    ) VALUES (
                        $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,
                        $16,$17,$18,$19
                    )
                    RETURNING id
                    """,
                    source["id"], DOMAIN, title, file_name, "text/markdown",
                    ".md", extracted.sha256, raw, extracted.byte_size,
                    sum(len(section.text) for section in extracted.sections),
                    extracted.parser_name, extracted.parser_version, "zh",
                    jurisdiction, None, VISIBILITY, PARTITION, source_ref,
                    TERMINAL_PRINCIPAL_ID,
                )
                await conn.executemany(
                    """
                    INSERT INTO knowledge_document_chunks(
                        document_id, source_id, domain, chunk_index,
                        section_title, page_start, page_end, character_start,
                        character_end, content, search_text, visibility,
                        partition, source_ref, reality_mode, freshness, tags
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,
                              'REAL_WORLD_SOURCE','CURRENT',$15::text[])
                    """,
                    [
                        (
                            document["id"], source["id"], DOMAIN,
                            chunk["chunk_index"], chunk["section_title"],
                            chunk["page_start"], chunk["page_end"],
                            chunk["character_start"], chunk["character_end"],
                            chunk["content"], chunk["search_text"],
                            VISIBILITY, PARTITION, source_ref,
                            [DOMAIN, category],
                        )
                        for chunk in chunks
                    ],
                )
            inserted_docs += 1
            inserted_chunks += len(chunks)
            print(f"OK    {file_name}: chunks={len(chunks)} sha={extracted.sha256[:12]}")

        term_rows = await conn.fetchval(
            "SELECT count(*) FROM knowledge_local_terms WHERE domain=$1", DOMAIN)
        if term_rows == 0:
            await conn.executemany(
                """
                INSERT INTO knowledge_local_terms(
                    domain, canonical_term, alias_term, language_code, weight,
                    visibility, partition, source_ref
                ) VALUES ($1,$2,$3,'zh',1.0,$4,$5,$6)
                ON CONFLICT (domain, canonical_term, alias_term, visibility)
                DO NOTHING
                """,
                [
                    (DOMAIN, canonical, alias, VISIBILITY, PARTITION,
                     f"local://corpus/{DOMAIN}/lexicon_v1")
                    for canonical, alias in LOCAL_TERMS
                ],
            )
            terms_added = len(LOCAL_TERMS)
        else:
            terms_added = 0
        print(f"TERMS added={terms_added} (existing={term_rows})")
    finally:
        await conn.close()
    print(json.dumps({
        "documents_inserted": inserted_docs,
        "chunks_inserted": inserted_chunks,
        "documents_skipped": skipped,
        "local_terms_added": terms_added,
        "domain": DOMAIN,
        "categories": sorted({c for c, _, _ in DOCUMENTS.values()}),
    }, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())