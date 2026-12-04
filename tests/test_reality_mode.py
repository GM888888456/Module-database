from uuid import uuid4

from amo_data.enums import RealityMode
from amo_data.schemas import (
    EntityCreateRequest,
    FactCreateRequest,
    MemoryCreateRequest,
    RelationshipCreateRequest,
    TimelineEventCreateRequest,
)


def test_entity_defaults_to_user_asserted_and_can_be_fictional_canon():
    default = EntityCreateRequest(entity_type="ORGANIZATION", canonical_name="智慧幻方科技集团")
    canon = EntityCreateRequest(
        entity_type="ORGANIZATION",
        canonical_name="智慧幻方科技集团",
        domain="corporate",
        reality_mode="FICTIONAL_CANON",
    )
    assert default.reality_mode is RealityMode.USER_ASSERTED
    assert canon.reality_mode is RealityMode.FICTIONAL_CANON


def test_fact_and_relationship_carry_reality_mode():
    fact = FactCreateRequest(
        subject_id=uuid4(),
        predicate="FOUNDED_IN",
        object_value={"year": 2024},
        domain="corporate",
        reality_mode="FICTIONAL_CANON",
    )
    edge = RelationshipCreateRequest(
        from_entity_id=uuid4(),
        to_entity_id=uuid4(),
        relation_type="FOUNDED",
        domain="corporate",
        reality_mode="FICTIONAL_CANON",
    )
    assert fact.reality_mode is RealityMode.FICTIONAL_CANON
    assert edge.reality_mode is RealityMode.FICTIONAL_CANON


def test_memory_and_timeline_carry_reality_mode():
    owner = uuid4()
    memory = MemoryCreateRequest(
        owner_entity_id=owner,
        memory_type="EPISODIC",
        domain="life",
        content="A fictional memory record for schema validation.",
        event_precision="YEAR",
        reality_mode="FICTIONAL_CANON",
    )
    event = TimelineEventCreateRequest(
        owner_entity_id=owner,
        title="Company founded",
        domain="corporate",
        precision="YEAR",
        reality_mode="FICTIONAL_CANON",
    )
    assert memory.reality_mode is RealityMode.FICTIONAL_CANON
    assert event.reality_mode is RealityMode.FICTIONAL_CANON
