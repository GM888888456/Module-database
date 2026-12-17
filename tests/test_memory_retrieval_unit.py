"""memory_retrieval 纯逻辑单测（不依赖数据库）。

覆盖 §2.5 管线的可单测环节：指代/时间/意图解析（第 1 步）、记忆域路由（第 2 步）、
RRF 融合与冲突检测（第 4 步）、rerank 排序与权限过滤（第 5 步）、
证据包组装与 token budget 截断（第 6 步）、abstain 阈值（第 7 步）。
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from amo_data.auth import Principal
from amo_data.memory_retrieval import (
    ABSTAIN_ALL_DISPUTED,
    ABSTAIN_ALL_EXPIRED,
    ABSTAIN_INSUFFICIENT_RELEVANCE,
    ABSTAIN_INSUFFICIENT_TRUST,
    ABSTAIN_NO_EVIDENCE,
    MEMORY_DOMAIN_EPISODIC,
    MEMORY_DOMAIN_PROJECT,
    MEMORY_DOMAIN_SELF,
    MEMORY_DOMAIN_USER,
    RRF_K,
    TEMPORAL_MATCH_FRESHNESS,
    TRUST_BY_VERIFICATION,
    ConflictReport,
    FusedItem,
    RankedItem,
    RetrievalCandidate,
    RouteResult,
    build_evidence_pack,
    compute_corroboration,
    detect_conflicts,
    estimate_tokens,
    hybrid_retrieve,
    parse_query,
    rerank,
    route_domains,
    rrf_fuse,
    should_abstain,
)

# 固定基准时间：2026-06-15 是星期一，便于"上周/本月"的确定性断言。
NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


def make_candidate(
    cid: str,
    *,
    verification: str = "UNCONFIRMED",
    visibility: str = "PRIVATE",
    domain: str = "life_history.family",
    title: str = "标题",
    body: str = "正文",
    confidence: float | None = None,
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
    paths=("fts",),
    entity_ids=(),
    conflict_group: str | None = None,
    source_ref: str | None = None,
    updated_at: datetime | None = None,
    dedup_key: str | None = None,
    source_id: str | None = None,
    time_label: str | None = None,
) -> RetrievalCandidate:
    return RetrievalCandidate(
        id=cid,
        source_type="FACT",
        source_id=source_id or cid,
        domain=domain,
        title=title,
        body=body,
        visibility=visibility,
        verification=verification,
        confidence=confidence,
        valid_from=valid_from,
        valid_to=valid_to,
        updated_at=updated_at,
        entity_ids=list(entity_ids),
        conflict_group=conflict_group,
        source_ref=source_ref,
        paths=list(paths),
        dedup_key=dedup_key,
        time_label=time_label,
    )


def make_ranked(
    cid: str,
    *,
    score: float = 0.5,
    verification: str = "UNCONFIRMED",
    expired: bool = False,
    visibility: str = "PRIVATE",
    corroboration: int = 0,
    ranks=None,
    **candidate_kwargs,
) -> RankedItem:
    candidate = make_candidate(cid, verification=verification, visibility=visibility, **candidate_kwargs)
    return RankedItem(
        candidate=candidate,
        rrf_score=0.016,
        norm_rrf=1.0,
        trust=TRUST_BY_VERIFICATION.get(verification, 0.3),
        freshness=0.5,
        confidence_score=0.5,
        domain_match=0.0,
        score=score,
        expired=expired,
        ranks=ranks if ranks is not None else {"fts": 1},
        corroboration=corroboration,
    )


# ---------------------------------------------------------------------------
# 第 4 步：RRF 融合
# ---------------------------------------------------------------------------


def test_rrf_fuse_scores_and_order():
    x, y, z, w = (make_candidate(c) for c in ("x", "y", "z", "w"))
    fused = rrf_fuse([("fts", [x, y, z]), ("entity", [y, z, w])])
    scores = {item.candidate.id: item.rrf_score for item in fused}
    assert scores["x"] == pytest.approx(1.0 / (RRF_K + 1))
    assert scores["y"] == pytest.approx(1.0 / (RRF_K + 2) + 1.0 / (RRF_K + 1))
    assert scores["z"] == pytest.approx(1.0 / (RRF_K + 3) + 1.0 / (RRF_K + 2))
    assert scores["w"] == pytest.approx(1.0 / (RRF_K + 3))
    # 两路都命中的 y、z 高于单路命中的 x、w。
    assert [item.candidate.id for item in fused] == ["y", "z", "x", "w"]


def test_rrf_fuse_dedupes_and_merges_paths():
    first = make_candidate("dup", paths=["fts"])
    second = make_candidate("dup", paths=["entity"])
    fused = rrf_fuse([("fts", [first]), ("entity", [second])])
    assert len(fused) == 1
    item = fused[0]
    assert sorted(item.candidate.paths) == ["entity", "fts"]
    assert item.ranks == {"fts": 1, "entity": 1}


def test_rrf_fuse_empty_rankings():
    assert rrf_fuse([]) == []


def test_rrf_fuse_accepts_route_result_objects():
    x, y = make_candidate("x"), make_candidate("y")
    rankings = [
        RouteResult("fts", "ok", None, [x, y]),
        RouteResult("entity", "ok", None, [y]),
    ]
    fused = rrf_fuse(rankings)
    by_id = {item.candidate.id: item for item in fused}
    assert by_id["y"].ranks == {"fts": 2, "entity": 1}
    assert by_id["x"].ranks == {"fts": 1}


def test_detect_conflicts_shared_group():
    a = make_candidate("a", conflict_group="cg1")
    b = make_candidate("b", conflict_group="cg1")
    reports = detect_conflicts(rrf_fuse([("fts", [a, b])]))
    assert len(reports) == 1
    assert reports[0].reason == "conflict_group"
    assert reports[0].item_ids == ["a", "b"]


def test_detect_conflicts_divergent_bodies_same_title():
    a = make_candidate("a", title="爷爷的年龄", body="82 岁")
    b = make_candidate("b", title="爷爷的年龄", body="85 岁")
    reports = detect_conflicts(rrf_fuse([("fts", [a, b])]))
    reasons = {report.reason for report in reports}
    assert "divergent_bodies_same_title" in reasons


def test_detect_conflicts_trust_on_shared_entity():
    a = make_candidate("a", verification="CONFIRMED_BY_USER", entity_ids=["e1"])
    b = make_candidate("b", verification="DISPUTED", entity_ids=["e1"])
    reports = detect_conflicts(rrf_fuse([("fts", [a, b])]))
    reasons = {report.reason for report in reports}
    assert "trust_conflict_on_shared_entity" in reasons


def test_detect_conflicts_none():
    a = make_candidate("a")
    b = make_candidate("b", domain="knowledge.x", title="别的标题", body="别的正文")
    assert detect_conflicts(rrf_fuse([("fts", [a, b])])) == []


# ---------------------------------------------------------------------------
# 第 5 步：rerank 排序 / 权限过滤 / 时效性
# ---------------------------------------------------------------------------


def _equal_rrf_fused(*candidates: RetrievalCandidate):
    from amo_data.memory_retrieval import FusedItem

    return [FusedItem(candidate=c, rrf_score=0.0164, ranks={"fts": 1}) for c in candidates]


def test_rerank_trust_outranks_at_equal_relevance():
    confirmed = make_candidate("confirmed", verification="CONFIRMED_BY_USER")
    weak = make_candidate("weak", verification="UNCONFIRMED")
    result = rerank(
        _equal_rrf_fused(confirmed, weak),
        allowed_visibility=["PRIVATE"],
        now=NOW,
    )
    assert [item.candidate.id for item in result.items] == ["confirmed", "weak"]


def test_rerank_filters_unauthorized_visibility():
    private_item = make_candidate("private", visibility="PRIVATE")
    public_item = make_candidate("public", visibility="PUBLIC")
    result = rerank(
        _equal_rrf_fused(private_item, public_item),
        allowed_visibility=["PRIVATE"],
        now=NOW,
    )
    # §7 "权限越权召回 = 0"：权限之外的候选必须被硬过滤。
    assert [item.candidate.id for item in result.items] == ["private"]
    assert [c.id for c in result.permission_filtered] == ["public"]


def test_rerank_drops_invalid_statuses():
    rejected = make_candidate("rejected", verification="REJECTED")
    superseded = make_candidate("superseded", verification="SUPERSEDED")
    ok = make_candidate("ok", verification="OBSERVED")
    result = rerank(
        _equal_rrf_fused(rejected, superseded, ok),
        allowed_visibility=["PRIVATE"],
        now=NOW,
    )
    assert [item.candidate.id for item in result.items] == ["ok"]
    assert sorted(c.id for c in result.invalid_filtered) == ["rejected", "superseded"]


def test_rerank_status_intent_penalizes_expired_evidence():
    expired = make_candidate(
        "expired", valid_from=datetime(2020, 1, 1, tzinfo=timezone.utc),
        valid_to=datetime(2023, 1, 1, tzinfo=timezone.utc),
    )
    fresh = make_candidate("fresh")
    result = rerank(
        _equal_rrf_fused(expired, fresh),
        allowed_visibility=["PRIVATE"],
        now=NOW,
        intent="status",
    )
    by_id = {item.candidate.id: item for item in result.items}
    assert by_id["expired"].expired is True
    assert by_id["expired"].freshness == 0.0
    assert result.items[0].candidate.id == "fresh"


def test_rerank_temporal_window_boost_for_historical_intent():
    window = (datetime(2020, 3, 1, tzinfo=timezone.utc), datetime(2020, 4, 1, tzinfo=timezone.utc))
    in_window = make_candidate(
        "in_window",
        valid_from=datetime(2020, 2, 1, tzinfo=timezone.utc),
        valid_to=datetime(2020, 6, 1, tzinfo=timezone.utc),
    )
    unrelated = make_candidate(
        "unrelated",
        valid_from=datetime(2010, 1, 1, tzinfo=timezone.utc),
        valid_to=datetime(2010, 6, 1, tzinfo=timezone.utc),
    )
    result = rerank(
        _equal_rrf_fused(unrelated, in_window),
        allowed_visibility=["PRIVATE"],
        now=NOW,
        intent="historical_fact",
        window=window,
    )
    assert result.items[0].candidate.id == "in_window"
    assert result.items[0].freshness == TEMPORAL_MATCH_FRESHNESS
    # 历史事实问题：与问题时间窗重叠的过期证据仍排第一（它恰恰是历史答案）。
    assert result.items[0].expired is True


def test_rerank_domain_match_boost():
    home = make_candidate("home", domain="life_history.family")
    other = make_candidate("other", domain="knowledge.manual")
    result = rerank(
        _equal_rrf_fused(other, home),
        allowed_visibility=["PRIVATE"],
        now=NOW,
        routed_prefixes=("life_history",),
    )
    assert result.items[0].candidate.id == "home"
    assert result.items[0].domain_match == 1.0
    assert result.items[1].domain_match == 0.0


# ---------------------------------------------------------------------------
# 第 7 步：abstain 阈值
# ---------------------------------------------------------------------------


def test_abstain_no_evidence():
    decision = should_abstain([], intent="historical_fact", strict_mode=True, now=NOW)
    assert decision.abstain is True
    assert decision.reason == ABSTAIN_NO_EVIDENCE


def test_abstain_lightweight_chitchat_needs_no_evidence():
    decision = should_abstain([], intent="chitchat", lightweight_mode=True, now=NOW)
    assert decision.abstain is False
    # 但闲聊模式不豁免历史事实问题。
    decision_historical = should_abstain([], intent="historical_fact", lightweight_mode=True, now=NOW)
    assert decision_historical.abstain is True


def test_abstain_strict_requires_trusted_evidence():
    items = [
        make_ranked("weak1", score=0.9, verification="UNCONFIRMED"),
        make_ranked("weak2", score=0.8, verification="PROPOSED"),
    ]
    decision = should_abstain(items, intent="historical_fact", strict_mode=True, now=NOW)
    assert decision.abstain is True
    assert decision.reason == ABSTAIN_INSUFFICIENT_TRUST


def test_abstain_strict_passes_with_confirmed_evidence():
    items = [make_ranked("good", score=0.5, verification="CONFIRMED_BY_USER")]
    decision = should_abstain(items, intent="historical_fact", strict_mode=True, now=NOW)
    assert decision.abstain is False
    assert decision.qualifying_count == 1


def test_abstain_strict_threshold_boundary_is_inclusive():
    good = make_ranked("good", score=0.5, verification="OBSERVED")
    decision = should_abstain(
        [good], strict_mode=True, min_strict_score=0.5, now=NOW
    )
    assert decision.abstain is False

    borderline = make_ranked("borderline", score=0.49, verification="OBSERVED")
    decision_low = should_abstain(
        [borderline], strict_mode=True, min_strict_score=0.5, now=NOW
    )
    assert decision_low.abstain is True
    # 有可信证据但分数不够 → 相关性不足（而非可信度不足）。
    assert decision_low.reason == ABSTAIN_INSUFFICIENT_RELEVANCE


def test_abstain_all_expired_for_status_intent():
    items = [
        make_ranked("old1", score=0.9, expired=True, verification="CONFIRMED_BY_USER"),
        make_ranked("old2", score=0.8, expired=True, verification="OBSERVED"),
    ]
    decision = should_abstain(items, intent="status", now=NOW)
    assert decision.abstain is True
    assert decision.reason == ABSTAIN_ALL_EXPIRED


def test_abstain_historical_all_expired_still_answerable():
    # 历史事实问题的证据本来就"过期"，不应拒答。
    items = [make_ranked("history", score=0.6, expired=True, verification="CONFIRMED_BY_USER")]
    decision = should_abstain(items, intent="historical_fact", strict_mode=True, now=NOW)
    assert decision.abstain is False


def test_abstain_relaxed_low_relevance():
    items = [make_ranked("weak", score=0.01)]
    decision = should_abstain(items, intent="general", now=NOW)
    assert decision.abstain is True
    assert decision.reason == ABSTAIN_INSUFFICIENT_RELEVANCE


# ---------------------------------------------------------------------------
# 第 1 步：指代 / 时间 / 意图 / 实体解析
# ---------------------------------------------------------------------------


def test_parse_anaphora_markers():
    parsed = parse_query("上次说的那个方案后来怎么样了", now=NOW)
    assert parsed.has_anaphora is True
    assert "上次" in parsed.anaphora
    assert "那个" in parsed.anaphora
    assert parsed.intent == "historical_fact"
    assert parsed.strict_mode is True


def test_parse_time_absolute():
    parsed = parse_query("2023年3月5日去了北京", now=NOW)
    assert parsed.time_from == datetime(2023, 3, 5, tzinfo=timezone.utc)
    assert parsed.time_to == datetime(2023, 3, 6, tzinfo=timezone.utc)

    parsed = parse_query("2023年3月的安排", now=NOW)
    assert parsed.time_from == datetime(2023, 3, 1, tzinfo=timezone.utc)
    assert parsed.time_to == datetime(2023, 4, 1, tzinfo=timezone.utc)

    parsed = parse_query("2023年发生了什么", now=NOW)
    assert parsed.time_from == datetime(2023, 1, 1, tzinfo=timezone.utc)
    assert parsed.time_to == datetime(2024, 1, 1, tzinfo=timezone.utc)


def test_parse_time_relative_against_fixed_now():
    parsed = parse_query("昨天做了什么", now=NOW)
    assert parsed.time_from == datetime(2026, 6, 14, 0, 0, tzinfo=timezone.utc)
    assert parsed.time_to == datetime(2026, 6, 15, 0, 0, tzinfo=timezone.utc)

    parsed = parse_query("上周的会议", now=NOW)  # 2026-06-15 是星期一
    assert parsed.time_from == datetime(2026, 6, 8, 0, 0, tzinfo=timezone.utc)
    assert parsed.time_to == datetime(2026, 6, 15, 0, 0, tzinfo=timezone.utc)

    parsed = parse_query("上个月的事", now=NOW)
    assert parsed.time_from == datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)
    assert parsed.time_to == datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)

    parsed = parse_query("最近怎么样", now=NOW)
    assert parsed.time_from == NOW - timedelta(days=30)
    assert parsed.time_to == NOW

    parsed = parse_query("去年去哪了", now=NOW)
    assert parsed.time_from == datetime(2025, 1, 1, tzinfo=timezone.utc)
    assert parsed.time_to == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_parse_intent_and_modes():
    assert parse_query("我去年去过哪里", now=NOW).intent == "historical_fact"
    assert parse_query("我去年去过哪里", now=NOW).strict_mode is True

    chitchat = parse_query("你好呀", now=NOW)
    assert chitchat.intent == "chitchat"
    assert chitchat.lightweight_mode is True

    assert parse_query("项目进展如何", now=NOW).intent == "status"
    assert parse_query("你能做什么", now=NOW).intent == "self_knowledge"
    # 闲聊 + 实质内容不算闲聊。
    assert parse_query("你好，帮我查下项目进展", now=NOW).intent != "chitchat"


def test_parse_projects_entities_and_known_names():
    parsed = parse_query("项目：阿波罗 部署好了吗", now=NOW)
    assert parsed.projects == ["阿波罗"]
    assert "阿波罗" in parsed.entities

    parsed = parse_query("他提到了「北京」的医院", now=NOW)
    assert "北京" in parsed.entities

    parsed = parse_query("爷爷最近身体怎么样", now=NOW, known_entities=["爷爷"])
    assert "爷爷" in parsed.entities


# ---------------------------------------------------------------------------
# 第 2 步：记忆域路由
# ---------------------------------------------------------------------------


def test_route_domains_baseline_and_triggers():
    parsed = parse_query("我去年去过哪里", now=NOW)
    domains = {route.domain for route in route_domains(parsed)}
    assert MEMORY_DOMAIN_USER in domains  # 基线域始终存在
    assert MEMORY_DOMAIN_EPISODIC in domains  # 时间表达 + 历史意图

    self_routes = {route.domain for route in route_domains(parse_query("你能做什么", now=NOW))}
    assert MEMORY_DOMAIN_SELF in self_routes

    project_routes = {route.domain for route in route_domains(parse_query("项目：阿波罗 部署好了吗", now=NOW))}
    assert MEMORY_DOMAIN_PROJECT in project_routes

    # 每条路由必须带理由（可审计）。
    for route in route_domains(parsed):
        assert route.reason


# ---------------------------------------------------------------------------
# 第 6 步：证据包组装 / token budget / provenance 覆盖率
# ---------------------------------------------------------------------------


def test_estimate_tokens():
    assert estimate_tokens("") == 0
    assert estimate_tokens("你好世界") == 4  # 4 个 CJK 字符各计 1
    assert estimate_tokens("hello world") == 2  # 2 个拉丁词各计 1
    assert estimate_tokens("hello world 你好") == 4  # 2 词 + 2 CJK 字符


def test_evidence_pack_truncates_by_token_budget():
    items = [
        make_ranked(f"item{i}", body="记" * 200, title="标题")
        for i in range(3)
    ]
    pack = build_evidence_pack(items, token_budget=300, request_id="req-1")
    assert pack.count == 2  # 第一条完整，第二条截断，第三条丢弃
    assert pack.tokens_used <= 300
    assert pack.truncated_count == 1
    assert pack.dropped_count == 1
    assert pack.items[0].truncated_body is False
    assert pack.items[1].truncated_body is True
    assert len(pack.items[1].body) < 200


def test_evidence_pack_provenance_coverage():
    a = make_ranked("a", source_ref="file:///docs/a.md")
    b = make_ranked("b")
    pack = build_evidence_pack([a, b], token_budget=10_000, request_id="req-2")
    assert pack.count == 2
    for record in pack.items:
        # §4/§7：每条证据必须带来源（source_uri / provenance / epistemic_status）。
        assert record.source_uri
        assert record.provenance.get("source_type")
        assert record.provenance.get("source_id") is not None
        assert record.epistemic_status in {
            "CONFIRMED", "OBSERVED", "UNVERIFIED", "INFERRED",
            "PROPOSED", "DISPUTED", "INVALID",
        }
    by_id = {record.id: record for record in pack.items}
    assert by_id["a"].source_uri == "file:///docs/a.md"  # source_ref 优先
    assert by_id["b"].source_uri == "amo-data://FACT/b"  # 否则合成来源 URI


def test_evidence_pack_records_conflicts_and_path_stats():
    from amo_data.memory_retrieval import ConflictReport

    pack = build_evidence_pack(
        [make_ranked("a")],
        token_budget=1000,
        request_id="req-3",
        conflicts=[ConflictReport(item_ids=["a", "b"], reason="conflict_group")],
        path_stats=[{"path": "fts", "status": "ok", "count": 1}],
    )
    assert len(pack.conflicts) == 1
    assert pack.path_stats[0]["path"] == "fts"
    payload = pack.to_dict()
    assert payload["count"] == 1
    assert payload["items"][0]["provenance"]["rank"] == 1

# ---------------------------------------------------------------------------
# 深化①：跨源 dedup_key 合并（镜像事件 + timeline 原件）
# ---------------------------------------------------------------------------


def test_rrf_fuse_dedup_key_merges_cross_source():
    mirror = make_candidate("doc-1", dedup_key="timeline:9", paths=["fts"])
    original = make_candidate(
        "tl-9",
        dedup_key="timeline:9",
        paths=["timeline"],
        valid_from=datetime(2000, 1, 1, tzinfo=timezone.utc),
        time_label="2000年立冬",
    )
    fused = rrf_fuse([("fts", [mirror]), ("timeline", [original])])
    assert len(fused) == 1
    item = fused[0]
    # 代表候选为先到者，但空字段由后到者回填（时间精度不丢）。
    assert item.candidate.id == "doc-1"
    assert sorted(item.candidate.paths) == ["fts", "timeline"]
    assert item.candidate.valid_from == datetime(2000, 1, 1, tzinfo=timezone.utc)
    assert item.candidate.time_label == "2000年立冬"
    assert item.rrf_score == pytest.approx(2.0 / (RRF_K + 1))
    assert item.ranks == {"fts": 1, "timeline": 1}


def test_rrf_fuse_dedup_key_keeps_distinct_candidates_apart():
    a = make_candidate("a", dedup_key="timeline:1")
    b = make_candidate("b", dedup_key="timeline:2")
    assert len(rrf_fuse([("fts", [a, b])])) == 2


# ---------------------------------------------------------------------------
# 深化①/②：互证计数（compute_corroboration）
# ---------------------------------------------------------------------------


def test_compute_corroboration_counts_independent_sources():
    text_title = "爷爷的村子"
    text_body = "爷爷住在嘎公嘎婆的村子，每年春节回去"
    a = make_candidate("a", title=text_title, body=text_body)
    b = make_candidate("b", title=text_title, body=text_body)  # 同文不同源
    fused = rrf_fuse([("fts", [a, b])])
    corr = compute_corroboration(fused)
    assert corr["a"] == 1
    assert corr["b"] == 1


def test_compute_corroboration_excludes_same_source_and_other_domain():
    text = "爷爷的村子在嘎公嘎婆旁边"
    a = make_candidate("a", title="爷爷的村子", body=text)
    same_source = make_candidate("dup", source_id="a", title="爷爷的村子", body=text)
    other_domain = make_candidate("c", domain="knowledge.manual", title="爷爷的村子", body=text)
    rejected = make_candidate("r", title="爷爷的村子", body=text, verification="REJECTED")
    fused = rrf_fuse([("fts", [a, same_source, other_domain, rejected])])
    corr = compute_corroboration(fused)
    # 同源不算互证；异域不算；REJECTED 不算 → a 无互证。
    assert corr["a"] == 0


# ---------------------------------------------------------------------------
# 深化③：查询词覆盖 + 多路一致性加分
# ---------------------------------------------------------------------------


def test_rerank_query_coverage_boost():
    relevant = make_candidate("rel", title="爷爷的村子", body="爷爷住在村子")
    irrelevant = make_candidate("irr", title="别的", body="完全无关的内容")
    fused = [
        FusedItem(candidate=irrelevant, rrf_score=0.0164, ranks={"fts": 1}),
        FusedItem(candidate=relevant, rrf_score=0.0164, ranks={"fts": 1}),
    ]
    result = rerank(fused, allowed_visibility=["PRIVATE"], now=NOW, query_tokens=("爷爷", "村子"))
    by_id = {item.candidate.id: item for item in result.items}
    assert by_id["rel"].query_coverage == pytest.approx(1.0)
    assert by_id["irr"].query_coverage == 0.0
    assert result.items[0].candidate.id == "rel"


def test_rerank_multipath_bonus():
    multi = make_candidate("multi", paths=["fts", "timeline"])
    single = make_candidate("single", paths=["fts"])
    result = rerank(
        _equal_rrf_fused(single, multi),
        allowed_visibility=["PRIVATE"],
        now=NOW,
    )
    by_id = {item.candidate.id: item for item in result.items}
    assert by_id["multi"].multipath == 1.0
    assert by_id["single"].multipath == 0.5
    assert result.items[0].candidate.id == "multi"


# ---------------------------------------------------------------------------
# 深化②：abstain 精准化（disputed 闸门 / 互证弱证据 / 词面相关闸门）
# ---------------------------------------------------------------------------


def test_abstain_all_disputed_refuses():
    items = [
        make_ranked("d1", score=0.9, verification="DISPUTED"),
        make_ranked("d2", score=0.8, verification="DISPUTED"),
    ]
    decision = should_abstain(items, intent="general", now=NOW)
    assert decision.abstain is True
    assert decision.reason == ABSTAIN_ALL_DISPUTED


def test_abstain_strict_corroborated_weak_evidence_passes():
    # 两条独立来源、互证、高置信的弱证据 → 严格模式可作答（不该拒别拒）。
    items = [
        make_ranked(
            "w1", score=0.3, verification="UNCONFIRMED",
            corroboration=1, confidence=0.8,
        ),
        make_ranked(
            "w2", score=0.3, verification="UNCONFIRMED",
            corroboration=1, confidence=0.8,
        ),
    ]
    decision = should_abstain(items, intent="historical_fact", strict_mode=True, now=NOW)
    assert decision.abstain is False


def test_abstain_strict_single_weak_source_still_abstains():
    # 只有一条互证弱证据（独立来源不足 2）→ 仍拒答（该拒不拒的反面：孤证不作答）。
    items = [
        make_ranked(
            "w1", score=0.3, verification="UNCONFIRMED",
            corroboration=1, confidence=0.8,
        ),
    ]
    decision = should_abstain(items, intent="historical_fact", strict_mode=True, now=NOW)
    assert decision.abstain is True
    assert decision.reason == ABSTAIN_INSUFFICIENT_TRUST


def test_abstain_strict_corroborated_low_confidence_abstains():
    items = [
        make_ranked(
            "w1", score=0.3, verification="UNCONFIRMED",
            corroboration=1, confidence=0.2,
        ),
        make_ranked(
            "w2", score=0.3, verification="UNCONFIRMED",
            corroboration=1, confidence=0.2,
        ),
    ]
    decision = should_abstain(items, intent="historical_fact", strict_mode=True, now=NOW)
    assert decision.abstain is True


def test_abstain_relaxed_relevance_gate():
    # 时间/实体路弱命中但词面无关 → 拒答（不该作答时别装相关）。
    weak = make_ranked(
        "weak", score=0.5, ranks={"time": 1},
        title="记录", body="完全无关的正文",
    )
    decision = should_abstain([weak], query_tokens=("爷爷", "学校"), now=NOW)
    assert decision.abstain is True
    assert decision.reason == ABSTAIN_INSUFFICIENT_RELEVANCE

    # FTS 路命中 → 词面闸门豁免。
    fts_hit = make_ranked("weak", score=0.5, ranks={"fts": 2}, title="记录", body="完全无关")
    assert should_abstain([fts_hit], query_tokens=("爷爷", "学校"), now=NOW).abstain is False

    # 词面重叠达阈值 → 通过。
    overlap = make_ranked(
        "weak", score=0.5, ranks={"time": 1},
        title="爷爷的学校", body="爷爷的学校在乡下",
    )
    assert should_abstain([overlap], query_tokens=("爷爷", "学校"), now=NOW).abstain is False


# ---------------------------------------------------------------------------
# 深化③：证据包冲突标注 / 互证计数 / 域覆盖
# ---------------------------------------------------------------------------


def test_evidence_pack_conflict_with_and_quality_fields():
    a = make_ranked("a", corroboration=2)
    b = make_ranked("b")
    pack = build_evidence_pack(
        [a, b],
        token_budget=1000,
        request_id="req-q",
        conflicts=[ConflictReport(item_ids=["a", "b"], reason="conflict_group")],
        routed_prefixes=("life_history",),
    )
    by_id = {record.id: record for record in pack.items}
    assert by_id["a"].conflict_with == ["b"]
    assert by_id["b"].conflict_with == ["a"]
    assert pack.corroborated_items == 1
    assert pack.domain_coverage == {"life_history": 2}
    payload = pack.to_dict()
    assert payload["items"][0]["conflict_with"] == ["b"]
    assert payload["corroborated_items"] == 1


# ---------------------------------------------------------------------------
# 深化②补充：FTS 查询词去功能词（防记忆意图词稀释主题召回 → 误 abstain）
# ---------------------------------------------------------------------------


def test_parse_content_tokens_strips_function_words():
    parsed = parse_query("你还记得酸菜鱼的做法吗，以前做过", now=NOW)
    assert "记得" in parsed.tokens
    assert "以前" in parsed.tokens
    # FTS/覆盖率/相关闸门用内容词：功能词被剥离
    assert "记得" not in parsed.content_tokens
    assert "以前" not in parsed.content_tokens
    assert "酸菜鱼" in parsed.content_tokens
    assert "做法" in parsed.content_tokens
    # 意图/严格模式判定不受影响
    assert parsed.intent == "historical_fact"
    assert parsed.strict_mode is True


def test_parse_content_tokens_fallback_when_all_stripped():
    # 「的」被停用词过滤后全为功能词 → 回退原 tokens，避免空查询
    parsed = parse_query("以前的以前", now=NOW)
    assert parsed.content_tokens == parsed.tokens
    assert parsed.content_tokens


# ---------------------------------------------------------------------------
# 并发安全：注入单连接（路由复用）时多路召回必须串行，不得触发 asyncpg
# InterfaceError（another operation is in progress）。
# ---------------------------------------------------------------------------


class _SingleConnMock:
    """模拟 asyncpg 单连接：并发查询即抛 InterfaceError。"""

    def __init__(self):
        self._inflight = 0
        self.max_inflight = 0

    async def _enter(self):
        self._inflight += 1
        self.max_inflight = max(self.max_inflight, self._inflight)
        if self._inflight > 1:
            raise RuntimeError("InterfaceError: another operation is in progress")

    async def _exit(self):
        self._inflight -= 1

    async def fetch(self, sql, *args):
        await self._enter()
        try:
            import asyncio as _aio
            await _aio.sleep(0)  # 让出控制权，暴露并发
            return []
        finally:
            await self._exit()

    async def fetchval(self, sql, *args):
        await self._enter()
        try:
            import asyncio as _aio
            await _aio.sleep(0)
            return False  # 无 embedding 列 → 向量路降级
        finally:
            await self._exit()

    async def execute(self, sql, *args):
        await self._enter()
        try:
            import asyncio as _aio
            await _aio.sleep(0)
            return None
        finally:
            await self._exit()


async def test_hybrid_retrieve_serializes_injected_connection():
    principal = Principal(
        id=uuid4(), code="t", principal_type="PLUGIN",
        scopes=frozenset({"data:read", "data:read:private", "data:read:domain:life_history"}),
    )
    conn = _SingleConnMock()
    parsed = parse_query("爷爷昨天说的那个事", now=NOW)
    result = await hybrid_retrieve(parsed, principal, conn=conn)
    # 单连接上任意时刻最多 1 个在途查询（串行化生效）
    assert conn.max_inflight == 1
    # 没有任何一路因并发 InterfaceError 降级为 error
    errors = [r for r in result.routes if r.status == "error"]
    assert not errors, [r.reason for r in errors]
    # 五路都执行了（fts/vector/entity/time/timeline）
    assert {r.path for r in result.routes} == {"fts", "vector", "entity", "time", "timeline"}


async def test_hybrid_retrieve_parallel_without_injected_conn_uses_pool():
    # conn=None 时每路独立取池连接（不共享单连接锁）——此处用假池验证并发度>1。
    import asyncio as _aio

    principal = Principal(
        id=uuid4(), code="t", principal_type="PLUGIN",
        scopes=frozenset({"data:read", "data:read:private", "data:read:domain:life_history"}),
    )
    inflight = {"now": 0, "max": 0}

    class _PoolConn:
        async def fetch(self, sql, *args):
            inflight["now"] += 1
            inflight["max"] = max(inflight["max"], inflight["now"])
            await _aio.sleep(0.01)
            inflight["now"] -= 1
            return []

        async def fetchval(self, sql, *args):
            return False

    from contextlib import asynccontextmanager

    from amo_data import memory_retrieval as mr

    @asynccontextmanager
    async def _fake_conn():
        yield _PoolConn()

    original = mr.database.connection
    mr.database.connection = _fake_conn
    try:
        parsed = parse_query("爷爷昨天说的那个事", now=NOW)
        result = await mr.hybrid_retrieve(parsed, principal)
    finally:
        mr.database.connection = original
    assert inflight["max"] > 1, "池连接路应真并行"
    assert not [r for r in result.routes if r.status == "error"]


# ---------------------------------------------------------------------------
# P1 修复验证：write_retrieval_trace 列契约 = 054 基础表 ∪ 058 扩展列；
# 文档与迁移状态一致（P2）。
# ---------------------------------------------------------------------------


def test_write_retrieval_trace_column_contract():
    import inspect
    import re as _re
    from pathlib import Path

    from amo_data.memory_retrieval import RETRIEVAL_TRACES_DDL, write_retrieval_trace

    src = inspect.getsource(write_retrieval_trace)
    m = _re.search(r"INSERT INTO retrieval_traces \(([^)]+)\)", src, _re.S)
    assert m, "未找到 INSERT 列清单"
    columns = {c.strip() for c in m.group(1).split(",")}
    expected = {
        # 054 基础表字段
        "request_id", "query", "mode", "recalled_ids", "evidence_pack",
        "abstained", "latency_ms",
        # 058 扩展列
        "principal_id", "intent", "domains", "path_stats",
        "fused_count", "evidence_count", "abstain_reason",
    }
    assert columns == expected, f"列契约漂移: {columns ^ expected}"

    # 058 迁移文件存在且用幂等 ALTER 补齐扩展列
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "migrations" / "058_retrieval_traces_schema_convergence.sql"
    )
    assert mig_path.is_file()
    mig = mig_path.read_text(encoding="utf-8")
    for col in ("principal_id", "intent", "domains", "path_stats",
                "fused_count", "evidence_count", "abstain_reason"):
        assert f"ADD COLUMN IF NOT EXISTS {col}" in mig, f"058 缺列 {col}"

    # DDL 常量与实际 schema（054 ∪ 058）一致
    for col in expected:
        assert col in RETRIEVAL_TRACES_DDL, f"DDL 常量缺列 {col}"


def test_docs_consistency_with_migrations():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    events_src = (root / "src" / "amo_data" / "memory_events.py").read_text(encoding="utf-8")
    # 057 扩到十一类、065 再扩上下文引擎三类＝十四类：头部说明须与迁移一致
    assert "十四类" in events_src
    assert "七类" not in events_src
    assert "十一类" not in events_src
    # README 生产部署基线指向 058
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "058" in readme
