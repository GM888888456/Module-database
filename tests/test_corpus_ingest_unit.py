"""corpus_ingest 单元测试：幂等重跑 / 去重 / 撤回 / 下架 / 分域 / 认识论派生。

纯逻辑用例不依赖数据库；数据库用例仅在配置 ``AMO_DATA_TEST_RUNTIME_DSN``
（指向已应用 001–054 迁移的库）时运行，否则 skip。
"""
from __future__ import annotations

import csv
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from amo_data import corpus_ingest as ci


# --------------------------------------------------------------------------- #
# 测试夹具
# --------------------------------------------------------------------------- #

MANIFEST_COLS = [
    "source_id", "document_id", "title", "source_uri", "source_type", "owner",
    "license", "created_at", "published_at", "ingested_at", "content_sha256",
    "normalized_sha256", "language", "project_id", "topic", "entities",
    "trust_level", "verification_status", "sensitivity", "version", "raw_bytes",
    "normalized_bytes", "deduplicated_bytes", "provenance", "supersedes",
    "conflicts_with", "dedup_status",
]


def _row(**overrides) -> ci.ManifestRow:
    base = {
        "source_id": "s" * 64,
        "document_id": "doc-" + "c" * 16,
        "title": "测试文档",
        "source_uri": "https://example.test/doc",
        "source_type": "official-docs",
        "owner": "Example",
        "license": "MIT License",
        "created_at": "2026-12-01T00:00:00Z",
        "published_at": "",
        "ingested_at": "2026-12-06T00:00:00Z",
        "content_sha256": "c" * 64,
        "normalized_sha256": "n" * 64,
        "language": "zh",
        "project_id": "amo",
        "topic": "test",
        "entities": "",
        "trust_level": "verified-official",
        "verification_status": "verified",
        "sensitivity": "public",
        "version": "staging-v1",
        "raw_bytes": "100",
        "normalized_bytes": "90",
        "deduplicated_bytes": "90",
        "provenance": "raw=raw/official_docs/test/doc.txt;normalized=normalized/official_docs/doc-c.txt;parser=identity-v1",
        "supersedes": "",
        "conflicts_with": "",
        "dedup_status": "kept",
    }
    base.update(overrides)
    return ci.ManifestRow.from_csv(base)


def _write_manifest(tmp_path: Path, rows: list[dict]) -> Path:
    path = tmp_path / "memory_corpus_manifest.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_COLS)
        writer.writeheader()
        for row in rows:
            full = {c: row.get(c, "") for c in MANIFEST_COLS}
            writer.writerow(full)
    return path


# --------------------------------------------------------------------------- #
# 清单解析与派生（纯逻辑）
# --------------------------------------------------------------------------- #

def test_load_manifest_parses_all_columns(tmp_path):
    path = _write_manifest(tmp_path, [
        {"document_id": "doc-a", "dedup_status": "kept", "source_type": "official-docs"},
        {"document_id": "doc-b", "dedup_status": "exact_duplicate"},
    ])
    rows = ci.load_manifest(path)
    assert len(rows) == 2
    assert rows[0].document_id == "doc-a"
    assert rows[0].dedup_status == "kept"
    assert rows[1].dedup_status == "exact_duplicate"
    # 缺失列 -> 空串（健壮）
    assert rows[1].source_type == ""


def test_load_manifest_handles_missing_and_extra_columns(tmp_path):
    path = tmp_path / "m.csv"
    path.write_text("document_id,dedup_status,unexpected\nx,kept,y\n", encoding="utf-8")
    rows = ci.load_manifest(path)
    assert rows[0].document_id == "x"
    assert rows[0].title == ""  # 缺失列置空


def test_parse_provenance():
    prov = "raw=raw/official_docs/a.txt;normalized=normalized/official_docs/doc-x.txt;parser=identity-v1;norm_rule=norm-v2"
    parsed = ci.parse_provenance(prov)
    assert parsed["raw"] == "raw/official_docs/a.txt"
    assert parsed["normalized"] == "normalized/official_docs/doc-x.txt"
    assert parsed["parser"] == "identity-v1"
    assert ci.parse_provenance("") == {}


def test_derive_domain_from_provenance():
    row = _row(provenance="raw=raw/official_docs/postgresql/x.html;normalized=normalized/official_docs/doc-y.txt")
    assert ci.derive_domain(row) == "official_docs"
    row2 = _row(provenance="raw=raw/domain_knowledge/wikipedia/侗族.txt")
    assert ci.derive_domain(row2) == "domain_knowledge"
    row3 = _row(provenance="raw=raw/project_engineering/dsh_docs/core/a.md")
    assert ci.derive_domain(row3) == "project_engineering"


def test_derive_domain_fallback_by_source_type():
    # 无 provenance raw 路径时按 source_type 回退
    assert ci.derive_domain(_row(provenance="", source_type="encyclopedic")) == "domain_knowledge"
    assert ci.derive_domain(_row(provenance="", source_type="dsh-docs")) == "project_engineering"
    assert ci.derive_domain(_row(provenance="", source_type="mystery")) == "uncategorized"


def test_derive_epistemic_status_conservative():
    # 已核验官方 -> SOURCE_VERIFIED
    assert ci.derive_epistemic_status(_row(verification_status="verified", trust_level="verified-official")) == "SOURCE_VERIFIED"
    # 用户授权内部 -> SOURCE_VERIFIED
    assert ci.derive_epistemic_status(_row(verification_status="internal", trust_level="internal")) == "SOURCE_VERIFIED"
    assert ci.derive_epistemic_status(_row(verification_status="x", trust_level="user-authorized")) == "SOURCE_VERIFIED"
    # 外部待审 / 未评级 -> UNKNOWN（绝不自动扩信任）
    assert ci.derive_epistemic_status(_row(verification_status="external-pending-review", trust_level="external-cc-by-sa", source_type="encyclopedic")) == "UNKNOWN"
    assert ci.derive_epistemic_status(_row(verification_status="pending", trust_level="unrated", source_type="unknown")) == "UNKNOWN"


def test_map_verification_is_conservative():
    assert ci.map_verification("SOURCE_VERIFIED") == "OBSERVED"
    assert ci.map_verification("UNKNOWN") == "UNCONFIRMED"
    assert ci.map_verification("INFERRED") == "INFERRED"
    assert ci.map_verification("SOMETHING_ELSE") == "UNCONFIRMED"  # 未知落最低
    # 自动入库绝不产出 CONFIRMED_*
    assert not ci.map_verification("SOURCE_VERIFIED").startswith("CONFIRMED")


def test_map_sensitivity_public_to_normal():
    assert ci.map_sensitivity("public") == "NORMAL"
    assert ci.map_sensitivity("PUBLIC") == "NORMAL"
    assert ci.map_sensitivity("internal") == "CONFIDENTIAL"
    assert ci.map_sensitivity("restricted") == "RESTRICTED"
    assert ci.map_sensitivity("whatever") == "NORMAL"  # 未知保守落 NORMAL
    assert ci.map_sensitivity("") == "NORMAL"


def test_derive_visibility():
    assert ci.derive_visibility(_row(source_type="official-docs")) == "PUBLIC"
    assert ci.derive_visibility(_row(source_type="encyclopedic")) == "PUBLIC"
    assert ci.derive_visibility(_row(source_type="audit-report")) == "PRIVATE"
    assert ci.derive_visibility(_row(source_type="server-forensics")) == "PRIVATE"


def test_derive_source_id_deterministic_and_distinct():
    a = ci.derive_source_id("https://example.test/x")
    b = ci.derive_source_id("https://example.test/x")
    c = ci.derive_source_id("https://example.test/y")
    assert a == b  # 同来源恒定
    assert a != c
    assert isinstance(a, uuid.UUID)


def test_parse_timestamp():
    from datetime import datetime, timezone
    dt = ci.parse_timestamp("2026-12-01T00:00:00Z")
    assert dt is not None and dt.tzinfo is not None
    assert ci.parse_timestamp("2026-12-01T00:00:00+00:00") == dt
    assert ci.parse_timestamp("") is None
    assert ci.parse_timestamp("not-a-date") is None


def test_build_ingest_record_maps_fields():
    row = _row()
    rec = ci.build_ingest_record(row, "正文内容")
    assert rec.body == "正文内容"
    assert rec.partition == "GROWTH"
    assert rec.content_hash == "c" * 64
    assert rec.normalized_hash == "n" * 64
    assert rec.sensitivity == "NORMAL"  # public -> NORMAL
    assert rec.verification == "OBSERVED"  # SOURCE_VERIFIED -> OBSERVED
    assert rec.visibility == "PUBLIC"  # official-docs
    assert rec.domain == "official_docs"
    assert rec.source_id == ci.derive_source_id(row.source_uri)
    assert rec.valid_from is not None  # created_at 解析成功
    assert "epistemic_status=SOURCE_VERIFIED" in rec.source_ref
    assert len(rec.as_tuple()) == 15


def test_build_ingest_record_valid_from_prefers_published():
    from datetime import datetime, timezone
    row = _row(published_at="2026-01-01T00:00:00Z", created_at="2026-02-02T00:00:00Z")
    rec = ci.build_ingest_record(row, "x")
    assert rec.valid_from == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_build_ingest_record_strips_null_bytes():
    # Postgres UTF8 拒绝 0x00；入库前必须从正文剥离 NUL，保留其余内容
    row = _row()
    rec = ci.build_ingest_record(row, "正文\x00含空字节\x00结尾")
    assert "\x00" not in rec.body
    assert rec.body == "正文含空字节结尾"


def test_is_binary_content_detects_png_like_junk():
    # 图片等二进制经 errors='replace' 解码 -> 高密度 U+FFFD（实测图标 ratio≥0.35）
    png_like = "PNG" + "\ufffd" * 500 + "IHDR" + "\ufffd" * 500
    assert ci.is_binary_content(png_like) is True


def test_is_binary_content_normal_text_false():
    normal = "RFC 237 Specification for IPv6 addressing and routing." * 40
    assert ci.is_binary_content(normal) is False
    # 正常文档偶发少量替换符（远低于 10% 阈值）不应误判
    assert ci.is_binary_content(normal + "\ufffd\ufffd") is False


def test_is_binary_content_control_chars():
    # 高比例控制字符（除 \t\n\r）也判为二进制
    assert ci.is_binary_content("text" + "\x01\x02\x03\x04" * 100) is True


def test_plan_ingest_skips_binary_body():
    rows = [_row(document_id="doc-bin")]
    plan_bin = ci.plan_ingest(rows, body_resolver=lambda r: "PNG" + "\ufffd" * 500)
    assert plan_bin[0].action == "skip_binary"
    plan_ok = ci.plan_ingest(rows, body_resolver=lambda r: "正常文本内容。" * 20)
    assert plan_ok[0].action == "insert"


# --------------------------------------------------------------------------- #
# 去重与入库规划（纯逻辑）
# --------------------------------------------------------------------------- #

def _body_resolver(text="正文"):
    return lambda row: text


def test_plan_ingest_only_ingests_kept():
    rows = [
        _row(document_id="doc-1", dedup_status="kept"),
        _row(document_id="doc-2", dedup_status="exact_duplicate", content_sha256="d" * 64),
        _row(document_id="doc-3", dedup_status="near_duplicate", content_sha256="e" * 64),
    ]
    plan = ci.plan_ingest(rows, body_resolver=_body_resolver())
    actions = {p.row.document_id: p.action for p in plan}
    assert actions["doc-1"] == "insert"
    assert actions["doc-2"] == "skip_not_ingestible"
    assert actions["doc-3"] == "skip_not_ingestible"


def test_plan_ingest_dedup_against_existing_hashes():
    rows = [_row(document_id="doc-1", content_sha256="a" * 64, normalized_sha256="b" * 64)]
    existing = ci.ExistingHashes(content=frozenset({"a" * 64}), normalized=frozenset())
    plan = ci.plan_ingest(rows, existing=existing, body_resolver=_body_resolver())
    assert plan[0].action == "skip_duplicate"
    assert plan[0].reason == "hash_in_db"
    # normalized 命中也去重
    existing2 = ci.ExistingHashes(content=frozenset(), normalized=frozenset({"b" * 64}))
    plan2 = ci.plan_ingest(rows, existing=existing2, body_resolver=_body_resolver())
    assert plan2[0].action == "skip_duplicate"


def test_plan_ingest_intra_batch_dedup():
    # 同一批内两条相同 content_sha256（清单未标 duplicate 的边界情形）
    rows = [
        _row(document_id="doc-1", content_sha256="z" * 64, normalized_sha256="y" * 64),
        _row(document_id="doc-2", content_sha256="z" * 64, normalized_sha256="y" * 64, source_uri="https://other"),
    ]
    plan = ci.plan_ingest(rows, body_resolver=_body_resolver())
    assert plan[0].action == "insert"
    assert plan[1].action == "skip_duplicate"
    assert plan[1].reason == "intra_batch"


def test_plan_ingest_checkpoint_resume():
    cp = ci.Checkpoint(path=None)
    rows = [
        _row(document_id="doc-1", content_sha256="c1" + "0" * 62, normalized_sha256="n1" + "0" * 62),
        _row(document_id="doc-2", content_sha256="d1" + "0" * 62, normalized_sha256="d1" + "1" * 62),
    ]
    # 首轮：都入库（两行哈希互异，不触发批内去重）
    plan1 = ci.plan_ingest(rows, checkpoint=cp, body_resolver=_body_resolver())
    assert all(p.action == "insert" for p in plan1)
    # 标记 doc-1 完成后重跑：doc-1 跳过，doc-2 仍入库
    cp.mark_done("doc-1")
    plan2 = ci.plan_ingest(rows, checkpoint=cp, body_resolver=_body_resolver())
    actions = {p.row.document_id: p.action for p in plan2}
    assert actions["doc-1"] == "skip_checkpoint"
    assert actions["doc-2"] == "insert"


def test_checkpoint_persistence_roundtrip(tmp_path):
    path = tmp_path / "cp.json"
    cp = ci.Checkpoint(path=path)
    cp.mark_done("doc-a")
    cp.mark_done("doc-b")
    cp.save()
    assert path.exists()
    loaded = ci.Checkpoint.load(path)
    assert loaded.is_done("doc-a") and loaded.is_done("doc-b")
    assert not loaded.is_done("doc-c")


def test_plan_ingest_missing_body_skipped():
    rows = [_row(document_id="doc-1")]
    plan = ci.plan_ingest(rows, body_resolver=lambda r: None)
    assert plan[0].action == "skip_missing_body"
    plan2 = ci.plan_ingest(rows, body_resolver=lambda r: "   ")  # 空白正文
    assert plan2[0].action == "skip_missing_body"


def test_plan_ingest_limit():
    rows = [_row(document_id=f"doc-{i}", content_sha256=f"{i}" + "0" * 63,
                 normalized_sha256=f"{i}" + "1" * 63) for i in range(5)]
    plan = ci.plan_ingest(rows, body_resolver=_body_resolver(), limit=2)
    assert sum(1 for p in plan if p.action == "insert") == 2


def test_idempotent_rerun_no_double_insert():
    """模拟幂等重跑：首轮入库后，库中已有哈希 -> 次轮全部 skip_duplicate。"""
    rows = [_row(document_id="doc-1", content_sha256="f" * 64, normalized_sha256="g" * 64)]
    # 首轮：库空
    plan1 = ci.plan_ingest(rows, existing=ci.ExistingHashes(), body_resolver=_body_resolver())
    assert plan1[0].action == "insert"
    # 次轮：库中已有该 content/normalized 哈希
    existing_after = ci.ExistingHashes(content=frozenset({"f" * 64}), normalized=frozenset({"g" * 64}))
    plan2 = ci.plan_ingest(rows, existing=existing_after, body_resolver=_body_resolver())
    assert plan2[0].action == "skip_duplicate"


# --------------------------------------------------------------------------- #
# 撤回 / 下架 / 审计（纯逻辑）
# --------------------------------------------------------------------------- #

def test_plan_revoke_source_hits_all_matching():
    rows = [
        _row(document_id="doc-1", source_uri="https://src.test/a"),
        _row(document_id="doc-2", source_uri="https://src.test/a", dedup_status="exact_duplicate"),
        _row(document_id="doc-3", source_uri="https://src.test/b"),
    ]
    hits = ci.plan_revoke_source(rows, "https://src.test/a")
    assert {r.document_id for r in hits} == {"doc-1", "doc-2"}


def test_plan_takedown_by_document_id_and_hash():
    rows = [_row(document_id="doc-1", content_sha256="h" * 64), _row(document_id="doc-2", content_sha256="i" * 64)]
    assert [r.document_id for r in ci.plan_takedown(rows, document_id="doc-1")] == ["doc-1"]
    assert [r.document_id for r in ci.plan_takedown(rows, content_hash="i" * 64)] == ["doc-2"]
    assert ci.plan_takedown(rows, document_id="nope") == []


def test_audit_entry_shape():
    entry = ci.build_audit_entry("CORPUS_INGEST", metadata={"inserted": 3})
    assert entry["action"] == "CORPUS_INGEST"
    assert entry["outcome"] == "ALLOW"
    assert entry["resource_type"] == "retrieval_document"
    assert json.loads(entry["metadata"]) == {"inserted": 3}


# --------------------------------------------------------------------------- #
# 数据库集成（可选；需 AMO_DATA_TEST_RUNTIME_DSN 指向已迁移库）
# --------------------------------------------------------------------------- #

_RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")
_OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (_RUNTIME_DSN and _OWNER_DSN),
    reason="need AMO_DATA_TEST_RUNTIME_DSN (insert) and AMO_DATA_TEST_OWNER_DSN (revoke/trigger)",
)
async def test_db_ingest_idempotent_dedup_and_revoke(tmp_path):
    import asyncpg

    # ingest/UPDATE 走 runtime 角色（grant_runtime 授予 SELECT/INSERT/UPDATE，无 DELETE）；
    # revoke 走 owner 连接（ALTER TABLE DISABLE TRIGGER 需 owner，且 DELETE 权限仅 owner 有）。
    rt = await asyncpg.connect(_RUNTIME_DSN)
    try:
        owner = await asyncpg.connect(_OWNER_DSN)
    except Exception:
        await rt.close()
        raise

    try:
        suffix = uuid.uuid4().hex
        content_hash = "testcontent" + suffix
        normalized_hash = "testnorm" + suffix
        source_uri = f"https://corpus-ingest.test/{suffix}"
        document_id = "doc-" + content_hash[:16]
        rows = [
            _row(document_id=document_id, content_sha256=content_hash,
                 normalized_sha256=normalized_hash, source_uri=source_uri,
                 title="集成测试文档", dedup_status="kept"),
        ]
        cp = ci.Checkpoint(path=tmp_path / "cp.json")
        body = lambda row: "集成测试正文内容。" * 5

        # 首轮导入（runtime 角色 INSERT）
        s1 = await ci.run_ingest(rt, rows, staging_root=tmp_path, checkpoint=cp,
                                 body_resolver=body, audit=False)
        assert s1.inserted == 1, s1.as_dict()
        exists = await rt.fetchval(
            "SELECT count(*) FROM retrieval_documents WHERE content_hash = $1", content_hash)
        assert exists == 1

        # 幂等重跑（runtime）：库中已有哈希 -> 跳过，不重复插入
        s2 = await ci.run_ingest(rt, rows, staging_root=tmp_path, checkpoint=ci.Checkpoint(path=None),
                                 body_resolver=body, audit=False)
        assert s2.inserted == 0 and s2.skipped_duplicate == 1, s2.as_dict()
        exists2 = await rt.fetchval(
            "SELECT count(*) FROM retrieval_documents WHERE content_hash = $1", content_hash)
        assert exists2 == 1  # 仍只有一行

        # 审计落库（runtime：audit_events 仅 INSERT）
        await ci.write_audit(rt, ci.build_audit_entry("CORPUS_INGEST_TEST", resource_id=document_id,
                                                       metadata={"t": 1}))
        audited = await rt.fetchval(
            "SELECT count(*) FROM audit_events WHERE action = 'CORPUS_INGEST_TEST'")
        assert audited >= 1

        # 回归场景：把行置为 APPEND_ONLY（005 守卫对该 mutability 拒绝 DELETE）。
        # 守卫触发器此刻应为启用态，否则回归不成立。
        await rt.execute(
            "UPDATE retrieval_documents SET mutability = 'APPEND_ONLY' WHERE content_hash = $1",
            content_hash)
        mut = await rt.fetchval(
            "SELECT mutability FROM retrieval_documents WHERE content_hash = $1", content_hash)
        assert mut == "APPEND_ONLY"
        guard_before = await ci.mutation_trigger_state(owner)
        assert guard_before and all(guard_before.values()), guard_before

        # 撤回：owner 连接（禁用守卫触发器）-> APPEND_ONLY 行也能删除
        deleted = await ci.run_revoke_source(owner, source_uri)
        assert deleted >= 1
        gone = await rt.fetchval(
            "SELECT count(*) FROM retrieval_documents WHERE content_hash = $1", content_hash)
        assert gone == 0

        # 撤回后守卫触发器必须恢复启用
        guard_after = await ci.mutation_trigger_state(owner)
        assert guard_after and all(guard_after.values()), guard_after
    finally:
        # 兜底清理（owner＋禁用守卫，兼容 APPEND_ONLY 行）
        async with ci.mutation_triggers_disabled(owner):
            await owner.execute("DELETE FROM retrieval_documents WHERE source_uri LIKE $1",
                                "https://corpus-ingest.test/%")
        await owner.close()
        await rt.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not _OWNER_DSN, reason="need AMO_DATA_TEST_OWNER_DSN (ALTER TABLE requires owner)")
async def test_db_mutation_trigger_disable_restore():
    """直接核验上下文管理器：进入时禁用守卫触发器，退出后恢复启用（需 owner）。"""
    import asyncpg

    owner = await asyncpg.connect(_OWNER_DSN)
    try:
        state0 = await ci.mutation_trigger_state(owner)
        assert state0 and all(state0.values())  # 初始为启用

        async with ci.mutation_triggers_disabled(owner) as disabled_names:
            assert disabled_names, "应找到 reject_foundation_mutation 守卫触发器"
            state_mid = await ci.mutation_trigger_state(owner)
            assert state_mid and not any(state_mid.values())  # 上下文内已禁用

        state1 = await ci.mutation_trigger_state(owner)
        assert state1 and all(state1.values())  # 退出后恢复启用
    finally:
        await owner.close()