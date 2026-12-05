from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_period_coverage_routes_are_registered_and_domain_scoped():
    main = (ROOT / "src/amo_data/main.py").read_text(encoding="utf-8")
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "app.include_router(life_history_router)" in main
    assert '@router.get("/period-coverage/{owner_entity_id}")' in routes
    assert '@router.put("/period-coverage")' in routes
    assert 'require_domain_scope(principal, "read", "life_history")' in routes
    assert 'require_domain_scope(principal, "write", "life_history")' in routes
    assert "_require_private_read(principal)" in routes


def test_period_coverage_confirmation_and_event_link_ownership_are_guarded():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert '"data:verify:domain:life_history"' in routes
    assert '"data:confirm:user"' in routes
    assert "owner_entity_id = $1" in routes
    assert "AND life_track = $3" in routes
    assert "confirmed_period_coverage_requires_admin_revision" in routes


def test_daily_calendar_route_is_private_scoped_and_bounded():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert '@router.get("/calendar/{owner_entity_id}")' in routes
    assert "start_date: date" in routes
    assert "end_date: date" in routes
    assert "_require_private_read(principal)" in routes
    assert 'require_domain_scope(principal, "read", "life_history")' in routes
    assert "calendar_range_exceeds_366_days" in routes
    assert "life_history_calendar_day_periods" in routes
    assert "life_history_day_event_links" in routes
    assert "participation_status" in routes
    assert "e.verification = 'CONFIRMED_BY_USER'" in routes
    assert "THEN 'USER_CONFIRMED'" in routes
    assert "THEN 'HAS_CANDIDATE'" in routes


def test_timeline_event_can_be_explicitly_linked_to_local_calendar_date():
    schemas = (ROOT / "src/amo_data/schemas.py").read_text(encoding="utf-8")
    writes = (ROOT / "src/amo_data/write_routes.py").read_text(encoding="utf-8")
    assert "calendar_date: date | None = None" in schemas
    assert 'self.precision not in {"DAY", "DATETIME"}' in schemas
    assert "calendar_link_role" in schemas
    assert "life_history_calendar_days" in writes
    assert "life_history_day_event_links" in writes
    assert "calendar_date_outside_index_or_not_initialized" in writes


def test_daily_calendar_exposes_interleaved_activity_segments_and_carried_threads():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "AS activities" in routes
    assert "AS open_threads" in routes
    assert "'segment_id', a.id" in routes
    assert "'thread_id', t.id" in routes
    assert "'sequence_no', s.sequence_no" in routes
    assert "'resumes_segment_id', a.resumes_segment_id" in routes
    assert '"activities": decode_json(row["activities"])' in routes
    assert '"open_threads": decode_json(row["open_threads"])' in routes
    assert "x.calendar_date <= d.calendar_date" in routes
    assert "COALESCE(u.status_after, 'UNKNOWN')" in routes


def test_daily_activity_stream_returns_all_threads_advanced_by_shared_activity():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "'affected_threads'" in routes
    assert "life_history_activity_segment_threads bridge" in routes
    assert "'relation_role', bridge.relation_role" in routes
    assert "'contribution', bridge.contribution" in routes
    assert "'resulting_status', bridge.resulting_status" in routes

def test_evidence_intake_api_is_registered_and_preserves_source_acquisition_links():
    main = (ROOT / "src/amo_data/main.py").read_text(encoding="utf-8")
    route = (ROOT / "src/amo_data/life_history_evidence_routes.py").read_text(encoding="utf-8")
    assert "app.include_router(life_history_evidence_router)" in main
    assert '@router.post("/intake")' in route
    assert 'require_scope("data:write:timeline")' in route
    assert 'require_domain_scope(principal, "write", "life_history")' in route
    assert "life_history_knowledge_sources" in route
    assert "life_history_memory_acquisitions" in route
    assert "life_history_event_source_links" in route
    assert "life_history_fact_source_links" in route
    assert "pg_advisory_xact_lock" in route
    assert "source_ref_payload_mismatch" in route
    assert "acquisition_payload_mismatch" in route
    assert "life_history_confirmation_scope_required" in route


def test_evidence_intake_schema_rejects_ambiguous_knowledge_and_link_targets():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4
    from amo_data.life_history_evidence_routes import LifeHistoryEvidenceIntakeRequest

    base = {
        "owner_entity_id": uuid4(),
        "event_id": uuid4(),
        "source_ref": "conversation:2026-12-05",
        "source_kind": "CHAT",
        "display_name": "User-provided conversation account",
        "acquisition_channel": "USER_SUPPLIED_ACCOUNT",
        "perspective": "SECOND_HAND",
        "knowledge_holder": "PROJECT",
        "acquisition_context": "PROJECT_INGESTION",
    }
    valid = LifeHistoryEvidenceIntakeRequest(**base)
    assert valid.knowledge_holder == "PROJECT"

    with pytest.raises(ValidationError, match="exactly_one_event_fact_or_canonical_fact_ref_required"):
        LifeHistoryEvidenceIntakeRequest(**{**base, "fact_id": uuid4()})

    with pytest.raises(ValidationError, match="knowledge_holder_acquisition_context_mismatch"):
        LifeHistoryEvidenceIntakeRequest(**{
            **base, "knowledge_holder": "SUBJECT", "acquisition_context": "PROJECT_INGESTION"
        })

    with pytest.raises(ValidationError, match="legacy_told_by_person_requires_informant_entity"):
        LifeHistoryEvidenceIntakeRequest(**{
            **base, "acquisition_channel": "TOLD_BY_PERSON"
        })

    family = LifeHistoryEvidenceIntakeRequest(**{
        **base, "acquisition_channel": "FAMILY_TOLD", "perspective": "THIRD_PARTY_REPORT",
        "knowledge_holder": "UNKNOWN", "acquisition_context": "UNKNOWN",
    })
    assert family.informant_entity_id is None


def test_evidence_intake_rejects_naive_timestamps_and_unresolved_subject_claims():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4
    from amo_data.life_history_evidence_routes import LifeHistoryEvidenceIntakeRequest

    base = {
        "owner_entity_id": uuid4(), "fact_id": uuid4(),
        "source_ref": "archive:item:1", "source_kind": "BOOK",
        "display_name": "Historical source", "acquisition_channel": "READING",
        "perspective": "DOCUMENTARY", "knowledge_holder": "UNKNOWN",
        "acquisition_context": "UNKNOWN",
    }
    with pytest.raises(ValidationError, match="timezone offsets"):
        LifeHistoryEvidenceIntakeRequest(**{**base, "learned_at": "2026-12-05T10:00:00"})
    with pytest.raises(ValidationError, match="subject_knowledge_requires_first_person"):
        LifeHistoryEvidenceIntakeRequest(**{
            **base, "knowledge_holder": "SUBJECT", "acquisition_context": "SUBJECT_LEARNING",
            "perspective": "THIRD_PARTY_REPORT",
        })

def test_evidence_intake_requires_actual_holder_and_protected_confirmation():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4
    from amo_data.life_history_evidence_routes import LifeHistoryEvidenceIntakeRequest

    base = {
        "owner_entity_id": uuid4(), "fact_id": uuid4(),
        "source_ref": "family-interview:2026-12-05", "source_kind": "FAMILY_ORAL_ACCOUNT",
        "display_name": "Family oral account", "acquisition_channel": "FAMILY_TOLD",
        "perspective": "THIRD_PARTY_REPORT", "knowledge_holder": "INFORMANT",
        "acquisition_context": "INFORMANT_REPORT",
    }
    with pytest.raises(ValidationError, match="informant_knowledge_requires_informant_entity"):
        LifeHistoryEvidenceIntakeRequest(**base)
    valid = LifeHistoryEvidenceIntakeRequest(**{**base, "informant_entity_id": uuid4()})
    assert valid.knowledge_holder == "INFORMANT"

    source = (ROOT / "src/amo_data/life_history_evidence_routes.py").read_text(encoding="utf-8")
    assert 'if "CONFIRMED_BY_ADMIN" in' in source
    assert 'admin_confirmation_scope_required' in source
    assert "source_entity_must_differ_from_owner" in source

def test_evidence_intake_deduplicates_acquisitions_without_collapsing_distinct_recipients():
    route = (ROOT / "src/amo_data/life_history_evidence_routes.py").read_text(encoding="utf-8")
    query = route.split("SELECT id,learned_at,learned_at_precision", 1)[1].split('"""', 1)[0]
    assert "perspective=$6" in query
    assert "knowledge_holder=$7" in query
    assert "acquisition_context=$8" in query
    assert "informant_entity_id IS NOT DISTINCT FROM $9" in query
    assert "learned_at IS NOT DISTINCT FROM $10" in query
    assert "learned_at_precision=$11" in query
    assert "source_excerpt=$12 AND source_location=$13" in query

def test_evidence_intake_retries_do_not_duplicate_audit_records():
    route = (ROOT / "src/amo_data/life_history_evidence_routes.py").read_text(encoding="utf-8")
    assert "source_created = False" in route
    assert "acquisition_created = False" in route
    assert "link_created = False" in route
    assert "if source_created or acquisition_created or link_created or lineage_created:" in route
    assert '"status": "created" if source_created or acquisition_created or link_created or lineage_created else "reused"' in route
    assert "RETURNING id" in route

def test_evidence_intake_requires_consistent_learning_time_precision():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4
    from amo_data.life_history_evidence_routes import LifeHistoryEvidenceIntakeRequest

    base = {
        "owner_entity_id": uuid4(), "event_id": uuid4(),
        "source_ref": "conversation:2026-12-05", "source_kind": "CHAT",
        "display_name": "Conversation record", "acquisition_channel": "USER_SUPPLIED_ACCOUNT",
        "perspective": "SECOND_HAND", "knowledge_holder": "PROJECT",
        "acquisition_context": "PROJECT_INGESTION",
    }
    with pytest.raises(ValidationError, match="known_learning_precision_requires_learned_at"):
        LifeHistoryEvidenceIntakeRequest(**{**base, "learned_at_precision": "DAY"})
    with pytest.raises(ValidationError, match="unknown_learning_precision_cannot_have_learned_at"):
        LifeHistoryEvidenceIntakeRequest(**{
            **base, "learned_at": "2026-12-05T00:00:00+00:00"
        })

def test_evidence_intake_accepts_canonical_fact_refs_as_single_link_target():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4
    from amo_data.life_history_evidence_routes import LifeHistoryEvidenceIntakeRequest

    base = {
        "owner_entity_id": uuid4(),
        "source_ref": "conversation:canonical-fact-test",
        "source_kind": "CHAT",
        "display_name": "Canonical fact evidence source",
        "acquisition_channel": "USER_SUPPLIED_ACCOUNT",
        "perspective": "SECOND_HAND",
        "knowledge_holder": "PROJECT",
        "acquisition_context": "PROJECT_INGESTION",
    }
    request = LifeHistoryEvidenceIntakeRequest(**{
        **base, "canonical_fact_ref": "FACT-CONTEXT-001"
    })
    assert request.canonical_fact_ref == "FACT-CONTEXT-001"
    with pytest.raises(ValidationError, match="exactly_one_event_fact_or_canonical_fact_ref_required"):
        LifeHistoryEvidenceIntakeRequest(**{
            **base, "canonical_fact_ref": "FACT-CONTEXT-001", "event_id": uuid4()
        })
