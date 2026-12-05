# -*- coding: utf-8 -*-
"""B10 全量整合契约测试：检索契约、完整性报告与seed文件实际状态一致。

测试在脚本内重新统计seed文件数字并与报告比对；不依赖数据库。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIFE = ROOT / "seed/life_history"

CONTRACT_PATH = LIFE / "memory_retrieval_contract.json"
REPORT_PATH = LIFE / "life_history_integrity_report.json"

STAGE_FILES = [
    "pre_primary.json",
    "primary.json",
    "middle.json",
    "high.json",
    "university.json",
    "age_23_24.json",
    "age_25_daily.json",
]

REQUIRED_VIEWPOINTS = {
    "SELF_RECOLLECTION",
    "DIRECT_WITNESS",
    "FAMILY_REPORTED",
    "FRIEND_REPORTED",
    "PUBLIC_WEB",
    "DOCUMENT",
    "PROJECT_RETRIEVAL",
    "MODEL_INFERENCE",
}

RECALL_ENGINE_VIEWPOINTS = {
    "SUBJECT_FIRST_PERSON_MEMORY",
    "SUBJECT_KNOWLEDGE_WITH_SOURCE",
    "PROJECT_RETRIEVED_INFORMATION",
    "NEUTRAL_EVIDENCE_SUMMARY",
}


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _recount():
    """从seed文件重新统计报告中的关键数字。"""
    registry = _load(LIFE / "canonical_fact_registry.json")
    ledger = _load(LIFE / "shen_xinmo_experience_ledger.json")
    dedup = _load(LIFE / "event_dedup_map.json")
    timeline = _load(LIFE / "shen_xinmo_timeline_0_25.json")
    a25 = _load(LIFE / "stages/age_25_daily.json")
    return {
        "canonical_fact_registry_records": len(registry["facts"]),
        "experience_ledger_events": len(ledger["events"]),
        "event_dedup_groups": len(dedup["groups"]),
        "macro_stage_slots": len(timeline["slots"]),
        "monthly_slots": len(timeline["monthly_slots"]),
        "monthly_retrieval_points": timeline["total_retrieval_points"],
        "daily_calendar_days": timeline["daily_calendar"]["day_slots"],
        "age_25_daily_capture_days": a25["daily_capture_index"]["day_count"],
        "stage_projection_files": len(STAGE_FILES),
    }


def test_contract_and_report_files_exist():
    assert CONTRACT_PATH.exists()
    assert REPORT_PATH.exists()


def test_report_counts_match_recount_from_seed_files():
    report = _load(REPORT_PATH)
    recount = _recount()
    for key, value in recount.items():
        entry = report["verified_state_counts"][key]
        assert entry["value"] == value, f"{key}: report={entry['value']} actual={value}"


def test_report_counts_agree_with_timeline_completeness_metrics():
    report = _load(REPORT_PATH)
    metrics = _load(LIFE / "shen_xinmo_timeline_0_25.json")["completeness_metrics"]
    counts = report["verified_state_counts"]
    assert counts["macro_stage_slots"]["value"] == metrics["legacy_macro_period_slots"]
    assert counts["monthly_slots"]["value"] == metrics["monthly_period_slots"]
    assert counts["monthly_retrieval_points"]["value"] == metrics["monthly_retrieval_points"]
    assert counts["daily_calendar_days"]["value"] == metrics["daily_calendar_days"]


def test_report_stage_files_match_stages_directory():
    report = _load(REPORT_PATH)
    entry = report["verified_state_counts"]["stage_projection_files"]
    assert entry["value"] == len(STAGE_FILES)
    for name in entry["files"]:
        assert (LIFE / "stages" / name).exists(), name
    on_disk = sorted(p.name for p in (LIFE / "stages").glob("*.json") if p.name != "pre_primary_capture_matrix.json")
    assert sorted(entry["files"]) == on_disk


def test_report_stage_completeness_matches_stage_files():
    report = _load(REPORT_PATH)["stage_completeness"]
    for name in STAGE_FILES:
        stage = name.removesuffix(".json")
        completeness = _load(LIFE / "stages" / name)["completeness"]
        reported = report[stage]
        assert reported["personal_scene_memories"] == completeness["personal_scene_memories"] == 0
        for key in ("confirmed_dated_events", "unknown_period_slots", "period_slots"):
            if key in completeness:
                assert reported[key] == completeness[key], f"{stage}.{key}"


def test_report_stage_slot_total_equals_macro_slots():
    report = _load(REPORT_PATH)
    stage_total = report["stage_completeness"]["totals"]["stage_period_slots"]
    assert stage_total == report["verified_state_counts"]["macro_stage_slots"]["value"]


def test_report_state_is_structure_established_with_zero_personal_scene_memories():
    report = _load(REPORT_PATH)
    assessment = report["overall_assessment"]
    assert assessment["structure"] == "STRUCTURE_ESTABLISHED"
    assert assessment["personal_scene_memories"] == 0
    assert "结构已建立" in assessment["statement"]
    assert "个人场景记忆为0" in assessment["statement"]
    assert "等待真实来源" in assessment["statement"]


def test_report_lists_all_batches_b00_to_b11():
    report = _load(REPORT_PATH)
    ids = [b["id"] for b in report["batch_status"]]
    assert len(ids) == 12
    assert ids[0] == "B00_FOUNDATION_AUDIT" and ids[-1] == "B11_AUTHORIZED_BIOGRAPHY"
    for batch in report["batch_status"]:
        assert batch["status"]
        for test_path in batch["tests"]:
            assert (ROOT / test_path).exists(), test_path


def test_contract_viewpoint_enum_is_complete():
    contract = _load(CONTRACT_PATH)
    ids = {v["viewpoint_id"] for v in contract["retrieval_viewpoints"]}
    assert REQUIRED_VIEWPOINTS <= ids


def test_contract_viewpoints_map_to_recall_engine_viewpoints_and_channels():
    contract = _load(CONTRACT_PATH)
    engine = _load(LIFE / "memory_retrieval_recall_engine.json")
    fusion = _load(LIFE / "multi_source_evidence_fusion.json")
    allowed_engine = set(engine["viewpoint_and_response_contract"]["viewpoints"])
    allowed_channels = set(fusion["evidence_record_model"]["acquisition_channels"])
    for viewpoint in contract["retrieval_viewpoints"]:
        assert viewpoint["recall_engine_viewpoint"] in allowed_engine, viewpoint["viewpoint_id"]
        assert viewpoint["acquisition_channel"] in allowed_channels, viewpoint["viewpoint_id"]
        assert viewpoint["knowledge_holder"] in {"SUBJECT", "PROJECT"}
        assert isinstance(viewpoint["first_person_allowed"], bool)


def test_contract_question_routing_covers_required_question_forms():
    contract = _load(CONTRACT_PATH)
    routing = contract["question_form_routing"]
    covered = " ".join(k for k in routing if not k.startswith("rule"))
    for form in ["我经历", "我看见", "朋友告诉我", "家里人告诉我", "我查到", "我推测"]:
        assert form in covered, form
    viewpoint_ids = {v["viewpoint_id"] for v in contract["retrieval_viewpoints"]}
    for target in routing.values():
        assert target in viewpoint_ids or "并列候选" in target


def test_first_person_only_allowed_for_subject_held_viewpoints():
    contract = _load(CONTRACT_PATH)
    for viewpoint in contract["retrieval_viewpoints"]:
        if viewpoint["first_person_allowed"]:
            assert viewpoint["knowledge_holder"] == "SUBJECT", viewpoint["viewpoint_id"]
            assert viewpoint["recall_engine_viewpoint"] in {
                "SUBJECT_FIRST_PERSON_MEMORY",
                "SUBJECT_KNOWLEDGE_WITH_SOURCE",
            }, viewpoint["viewpoint_id"]
        else:
            assert viewpoint["knowledge_holder"] in {"SUBJECT", "PROJECT"}
    inference = next(v for v in contract["retrieval_viewpoints"] if v["viewpoint_id"] == "MODEL_INFERENCE")
    assert inference["first_person_allowed"] is False
    assert any("INFERENCE" in rule for rule in inference["rules"])


def test_hearsay_viewpoints_require_source_markers():
    contract = _load(CONTRACT_PATH)
    for name in ("FAMILY_REPORTED", "FRIEND_REPORTED"):
        viewpoint = next(v for v in contract["retrieval_viewpoints"] if v["viewpoint_id"] == name)
        assert viewpoint["hearsay_marker_required"] is True
        assert any("informant" in rule or "提供者" in rule for rule in viewpoint["rules"])


def test_contract_conflict_rules_exist_and_require_traceability():
    contract = _load(CONTRACT_PATH)
    conflict = contract["conflict_coexistence_rules"]
    rules = " ".join(conflict["rules"])
    assert "并存" in rules
    assert "多数票" in rules
    assert "conflict_id" in rules and "version_a" in rules
    assert "multi_source_evidence_fusion.json" in conflict["authority"]


def test_contract_compression_protection_covers_relationships_dates_and_sources():
    contract = _load(CONTRACT_PATH)
    protection = contract["summary_compression_protection"]
    protected = set(protection["protected_fields"])
    assert {"entity_refs", "participants", "kinship_and_relationship_edges"} <= protected
    assert {"time_expression", "time_precision"} <= protected
    assert {"source_evidence_refs", "source_lineage"} <= protected
    assert {"verification_status", "conflict_refs", "unknown_markers"} <= protected
    rules = " ".join(protection["rules"])
    assert "不可丢失" in rules
    assert "多方证实" in rules


def test_contract_audit_fields_align_with_recall_engine():
    contract = _load(CONTRACT_PATH)
    engine = _load(LIFE / "memory_retrieval_recall_engine.json")
    assert set(contract["retrieval_audit_fields"]["fields"]) <= set(engine["retrieval_audit_model"]["fields"])
    assert {"trace_id", "viewpoint", "excluded_count_by_reason", "answer_claim_refs"} <= set(
        contract["retrieval_audit_fields"]["fields"]
    )
    assert set(contract["retrieval_audit_fields"]["exclusion_reasons"]) <= set(
        engine["retrieval_audit_model"]["exclusion_reasons"]
    )


def test_contract_visibility_filter_runs_before_recall():
    contract = _load(CONTRACT_PATH)
    engine = _load(LIFE / "memory_retrieval_recall_engine.json")
    fusion = _load(LIFE / "multi_source_evidence_fusion.json")
    filter_section = contract["access_and_visibility_filter"]
    assert set(filter_section["visibility_levels"]) == set(fusion["privacy_and_visibility"]["visibility_levels"])
    assert "ACCESS_AND_VISIBILITY_FILTER" in filter_section["position"]
    pipeline = [step["name"] for step in engine["retrieval_pipeline"]]
    assert pipeline.index("ACCESS_AND_VISIBILITY_FILTER") < pipeline.index("MULTI_CHANNEL_CANDIDATE_RECALL")


def test_contract_references_existing_files_only():
    contract = _load(CONTRACT_PATH)
    for key, path in contract["references"].items():
        if key == "rule":
            continue
        target = ROOT / path
        if path.endswith("/"):
            assert target.is_dir(), path
        else:
            assert target.exists(), path


def test_contract_does_not_duplicate_facts_and_declares_empty_runtime():
    contract = _load(CONTRACT_PATH)
    assert contract["empty_state"]["status"] == "CONTRACT_ONLY_NOT_CONNECTED_TO_RUNTIME"
    assert contract["empty_state"]["personal_scene_memories_indexed"] == 0
    rules = " ".join(contract["integrity_rules"])
    assert "不复制事实" in rules


def test_report_b10_acceptance_check_covers_all_workplan_criteria():
    workplan = _load(LIFE / "shen_xinmo_memory_workplan.json")
    b10 = next(b for b in workplan["batches"] if b["id"] == "B10_INTEGRATION")
    report = _load(REPORT_PATH)
    check = report["b10_acceptance_check"]
    assert set(b10["acceptance"]) <= set(check.keys())
    for criterion, entry in check.items():
        assert entry["status"]
        assert entry["evidence"]