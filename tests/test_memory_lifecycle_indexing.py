from datetime import datetime, timedelta, timezone

from amo_data.memory_lifecycle import check_memory_embedding_health


def test_memory_embedding_health_reports_failed_and_stalled_records():
    now = datetime.now(timezone.utc)
    findings = check_memory_embedding_health(
        [
            {
                "__table__": "memory_items",
                "id": "failed-1",
                "embedding_status": "FAILED",
                "updated_at": now - timedelta(minutes=2),
            },
            {
                "__table__": "retrieval_documents",
                "id": "pending-1",
                "embedding_status": "PENDING",
                "updated_at": now - timedelta(hours=2),
            },
            {
                "__table__": "memory_items",
                "id": "processing-1",
                "embedding_status": "PROCESSING",
                "updated_at": now - timedelta(minutes=20),
            },
        ],
        now=now,
    )
    assert [finding.category for finding in findings] == [
        "EMBEDDING_FAILURE",
        "INDEX_LAG",
        "INDEX_LAG",
    ]
    assert findings[0].severity == "WARN"
    assert findings[1].severity == "INFO"
    assert findings[2].severity == "WARN"


def test_completed_embedding_requires_fresh_index_timestamp():
    now = datetime.now(timezone.utc)
    findings = check_memory_embedding_health(
        [
            {
                "__table__": "memory_items",
                "id": "missing-index",
                "embedding_status": "COMPLETED",
                "indexed_at": None,
                "updated_at": now,
            },
            {
                "__table__": "retrieval_documents",
                "id": "lagging-index",
                "embedding_status": "COMPLETED",
                "indexed_at": now - timedelta(minutes=10),
                "updated_at": now,
            },
        ],
        now=now,
    )
    assert [finding.category for finding in findings] == ["UNINDEXED", "INDEX_LAG"]


def test_fresh_pending_vector_does_not_block_fts_or_raise_finding():
    now = datetime.now(timezone.utc)
    findings = check_memory_embedding_health(
        [{
            "__table__": "memory_items",
            "id": "fresh-pending",
            "embedding_status": "PENDING",
            "updated_at": now - timedelta(minutes=2),
        }],
        now=now,
    )
    assert findings == []
