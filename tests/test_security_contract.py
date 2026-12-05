from amo_data.schemas import ContextRetrieveRequest, MemoryCreateRequest


def test_proposed_records_are_opt_in():
    request = ContextRetrieveRequest(query="friendship")
    assert request.include_proposed is False


def test_entity_filters_are_uuid_typed():
    request = ContextRetrieveRequest(
        query="family",
        entity_ids=["00000000-0000-0000-0000-000000000001"],
    )
    assert len(request.entity_ids) == 1


def test_invalid_entity_identifier_is_rejected():
    try:
        ContextRetrieveRequest(query="family", entity_ids=["not-a-uuid"])
    except ValueError:
        return
    raise AssertionError("invalid entity identifier was accepted")


def test_memory_idempotency_key_is_optional_and_bounded():
    from uuid import uuid4

    base = {
        "owner_entity_id": uuid4(),
        "memory_type": "episodic",
        "domain": "life",
        "content": "A confirmed source statement",
        "event_precision": "UNKNOWN",
    }
    assert MemoryCreateRequest(**base).idempotency_key is None
    assert MemoryCreateRequest(**base, idempotency_key="chat:123:memory:1").idempotency_key == "chat:123:memory:1"


def test_memory_idempotency_key_rejects_oversized_values():
    from uuid import uuid4

    base = {
        "owner_entity_id": uuid4(),
        "memory_type": "episodic",
        "domain": "life",
        "content": "A confirmed source statement",
        "event_precision": "DAY",
    }
    try:
        MemoryCreateRequest(**base, idempotency_key="x" * 201)
    except ValueError:
        return
    raise AssertionError("oversized idempotency key was accepted")
