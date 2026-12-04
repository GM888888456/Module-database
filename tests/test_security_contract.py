from amo_data.schemas import ContextRetrieveRequest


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
