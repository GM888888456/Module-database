from uuid import uuid4

from amo_data.schemas import RelationshipCreateRequest


def test_relationship_domain_defaults_to_general_relationship():
    request = RelationshipCreateRequest(
        from_entity_id=uuid4(),
        to_entity_id=uuid4(),
        relation_type="FRIEND_OF",
    )
    assert request.domain == "relationship"


def test_relationship_can_be_assigned_to_restricted_domain():
    request = RelationshipCreateRequest(
        from_entity_id=uuid4(),
        to_entity_id=uuid4(),
        relation_type="WORKS_AT",
        domain="healthcare",
    )
    assert request.domain == "healthcare"
