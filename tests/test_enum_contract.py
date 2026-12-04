from pathlib import Path

from amo_data.enums import (
    AssetType,
    AuditOutcome,
    DataPartition,
    JobStatus,
    Mutability,
    PrincipalType,
    RelationshipDirection,
    RelationshipStatus,
    TimelineClarity,
    TimelinePrecision,
    VerificationStatus,
    Visibility,
)


def test_enum_values_are_present_in_initial_schema():
    sql = (Path(__file__).parents[1] / "migrations" / "001_initial.sql").read_text()
    enums = (
        PrincipalType,
        DataPartition,
        Visibility,
        VerificationStatus,
        Mutability,
        TimelinePrecision,
        TimelineClarity,
        RelationshipStatus,
        RelationshipDirection,
        JobStatus,
        AssetType,
        AuditOutcome,
    )
    for enum_type in enums:
        for value in enum_type:
            assert f"'{value.value}'" in sql, f"{enum_type.__name__}.{value.name} missing from SQL"
