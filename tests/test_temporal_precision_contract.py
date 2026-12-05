from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from amo_data.schemas import MemoryCreateRequest, TimelineEventCreateRequest


def test_age_25_marriage_can_remain_unknown_without_fabricated_day():
    payload = MemoryCreateRequest(
        owner_entity_id=uuid4(),
        memory_type="LIFE_EVENT",
        domain="life_history.relationships",
        content="沈心沫25岁回国后与墨辞烟结婚。",
        event_precision="UNKNOWN",
        life_stage="EARLY_ADULT",
        life_track="RELATIONSHIPS",
        age_start_month=300,
        age_end_month=311,
    )
    assert payload.event_start is None
    assert payload.event_precision == "UNKNOWN"


def test_day_precision_requires_an_exact_timestamp_for_memory_and_timeline():
    with pytest.raises(ValidationError, match="exact event_start"):
        MemoryCreateRequest(
            owner_entity_id=uuid4(),
            memory_type="LIFE_EVENT",
            domain="life_history",
            content="A day-precision event without a date must be rejected.",
            event_precision="DAY",
            life_stage="POST_25",
        )

    with pytest.raises(ValidationError, match="exact start_at"):
        TimelineEventCreateRequest(
            owner_entity_id=uuid4(),
            title="Undated event",
            domain="life_history",
            precision="DAY",
            life_stage="POST_25",
        )


def test_post25_day_precision_is_accepted_when_the_date_is_grounded():
    stamp = datetime(2026, 12, 5, tzinfo=timezone.utc)
    memory = MemoryCreateRequest(
        owner_entity_id=uuid4(),
        memory_type="LIFE_EVENT",
        domain="life_history",
        content="A dated post-25 event.",
        event_precision="DAY",
        event_start=stamp,
        life_stage="POST_25",
    )
    event = TimelineEventCreateRequest(
        owner_entity_id=uuid4(),
        title="A dated post-25 event",
        domain="life_history",
        precision="DAY",
        start_at=stamp,
        life_stage="POST_25",
    )
    assert memory.event_start == stamp
    assert event.start_at == stamp
