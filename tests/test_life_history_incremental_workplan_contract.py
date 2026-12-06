import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_workplan_covers_every_life_stage_without_claiming_new_biographical_facts():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    ids = [batch["id"] for batch in plan["batches"]]
    assert len(ids) == len(set(ids)) == 14
    assert {"B01_PRE_PRIMARY", "B02_PRIMARY", "B03_MIDDLE", "B04_HIGH",
            "B05_UNIVERSITY", "B06_AGE_23_24", "B07_AGE_25",
            "B08_FAMILY_VILLAGE", "B09_LIFE_TEXTURE", "B10_INTEGRATION",
            "B11_AUTHORIZED_BIOGRAPHY", "B12_BIOGRAPHY_DEEPENING",
            "B13_LIVED_EXPERIENCE"} <= set(ids)
    assert plan["coverage"]["birth_date"] == "2001-05-20"
    assert plan["coverage"]["cutoff_date"] == "2026-12-01"
    assert "不增加个人事实" in plan["purpose"]


def test_workplan_limits_context_and_requires_safe_incremental_writes():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    policy = plan["execution_policy"]
    assert policy["one_batch_per_run"] is False
    assert policy["continue_until_blocked"] is True
    assert policy["reassess_remaining_after_each_subtask"] is True
    assert policy["record_phase_results_and_next_steps"] is True
    assert policy["max_primary_seed_files_per_batch"] <= 3
    assert policy["always_fetch_latest_branch_blob_sha"] is True
    assert policy["never_rewrite_large_timeline_for_small_changes"] is True
    assert policy["each_batch_must_add_contract_test"] is True
    assert policy["preserve_unknown_and_conflicts"] is True
    assert policy["branch"] == "mainline/db-2026-12-05"


def test_workplan_distinguishes_capture_slots_from_confirmed_events():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    state = plan["current_verified_state"]
    assert state["macro_stage_slots"] == 81
    assert state["monthly_slots"] == 307
    assert state["monthly_retrieval_points"] == 5526
    assert state["daily_calendar_days"] == 9357
    assert state["age_25_daily_capture_days"] == 196
    assert state["confirmed_experience_ledger_records"] == 23
    assert state["canonical_fact_registry_records"] == 26
    assert "不等于26件独立事件" in state["note"]
    assert "23条经历账本记录" in state["note"]
    assert "不以填满所有槽位" in plan["completion_definition"]

def test_workplan_records_latest_continuous_execution_and_blockers():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    snapshot = plan["current_execution_snapshot"]
    assert snapshot["stage_progress"]["B00"] == "COMPLETED"
    assert snapshot["stage_progress"]["B01"] == "IN_PROGRESS"
    assert snapshot["stage_progress"]["B01_13"].endswith("REAL_SCENE_ACQUISITION_PENDING")
    assert snapshot["stage_progress"]["B01_15"] == "NOT_STARTED"
    assert snapshot["validation"]["passed"] == 537
    assert snapshot["validation"]["failed"] == 0
    assert snapshot["validation"]["migrations_applied_in_ephemeral_ci"] == "001–053"
    assert snapshot["verified_inventory"]["age_0_5_personal_scene_memories"] == 0
    assert snapshot["verified_inventory"]["age_0_5_unknown_track_cells"] == 54
    assert plan["database_validation"]["production_migration_status"] == "EXECUTED_ON_MAINLINE_AND_DEPLOYED_053"
    assert any("真实来源资料" in item for item in snapshot["unresolved"])

def test_workplan_records_canonical_fact_mapping_and_evidence_intake_completion():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    snapshot = plan["current_execution_snapshot"]
    assert snapshot["stage_progress"]["B01_13"].endswith("REAL_SCENE_ACQUISITION_PENDING")
    inventory = snapshot["verified_inventory"]
    assert inventory["canonical_facts"] == 26
    assert inventory["canonical_fact_database_mappings"] == 26
    assert inventory["canonical_event_targets"] == 23
    assert inventory["canonical_context_fact_targets"] == 3
    assert inventory["canonical_context_source_links"] == 3
    assert inventory["canonical_context_acquisitions"] == 3
    assert inventory["total_bootstrapped_memory_acquisitions"] == 33
    assert plan["database_validation"]["migration_count"] == 53
    assert plan["database_validation"]["validated"]["permissioned_evidence_intake_api"] is True
    assert plan["database_validation"]["validated"]["fresh_database_001_051_idempotent"] is True
    assert plan["database_validation"]["validated"]["full_suite_with_postgres_integration"] is True


def test_workplan_records_b08_b09_b10_contract_delivery():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    batches = {b["id"]: b for b in plan["batches"]}
    assert batches["B08_FAMILY_VILLAGE"]["status"] == "STRUCTURE_CREATED_FACTS_PENDING"
    assert batches["B09_LIFE_TEXTURE"]["status"] == "STRUCTURE_CREATED_FACTS_PENDING"
    assert batches["B10_INTEGRATION"]["status"] == "CONTRACTS_AND_AUDIT_CREATED_RUNTIME_PENDING"
    for batch_id in ("B08_FAMILY_VILLAGE", "B09_LIFE_TEXTURE", "B10_INTEGRATION"):
        deliverables = batches[batch_id]["deliverables"]
        assert deliverables, batch_id
        for item in deliverables:
            candidate = LIFE / item
            assert candidate.exists() or (ROOT / item).exists(), item
    snapshot = plan["current_execution_snapshot"]
    assert snapshot["stage_progress"]["B08"] == "STRUCTURE_CREATED_FACTS_PENDING"
    assert snapshot["stage_progress"]["B10"] == "CONTRACTS_AND_AUDIT_CREATED_RUNTIME_PENDING"
    assert len(plan["execution_journal"]) >= 4


def test_workplan_separates_synthetic_family_scaffold_from_verified_inventory():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    inventory = plan["current_execution_snapshot"]["verified_inventory"]
    # 54 节点/98 边是明确标记的合成亲属设定，不得作为已核实事实计入库存。
    assert "family_person_nodes" not in inventory
    assert "family_relationship_edges" not in inventory
    assert inventory["synthetic_family_capture_nodes"] == 54
    assert inventory["synthetic_family_capture_edges"] == 98
    assert "不是现实家谱核实结果" in inventory["synthetic_family_note"]
    family_seed = json.loads((LIFE / "family_kinship_and_burial_memory_model.json").read_text(encoding="utf-8"))
    assert family_seed["completeness"]["real_world_verified_names"] == 0
    assert family_seed["synthetic_family_expansion"]["status"] == "SYNTHETIC_WORLD_BUILDING_LAYER_ONLY"
