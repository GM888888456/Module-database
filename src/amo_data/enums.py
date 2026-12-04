from enum import StrEnum


class PrincipalType(StrEnum):
    PLUGIN = "PLUGIN"
    ADMIN = "ADMIN"
    SYSTEM = "SYSTEM"
    USER = "USER"


class DataPartition(StrEnum):
    FOUNDATION = "FOUNDATION"
    GROWTH = "GROWTH"


class Visibility(StrEnum):
    PRIVATE = "PRIVATE"
    RELATIONSHIP = "RELATIONSHIP"
    GROUP = "GROUP"
    PUBLIC = "PUBLIC"


class VerificationStatus(StrEnum):
    CONFIRMED_BY_USER = "CONFIRMED_BY_USER"
    CONFIRMED_BY_ADMIN = "CONFIRMED_BY_ADMIN"
    OBSERVED = "OBSERVED"
    PROPOSED = "PROPOSED"
    UNCONFIRMED = "UNCONFIRMED"
    INFERRED = "INFERRED"
    DISPUTED = "DISPUTED"
    SUPERSEDED = "SUPERSEDED"
    REJECTED = "REJECTED"


class Mutability(StrEnum):
    IMMUTABLE = "IMMUTABLE"
    ADMIN_ONLY = "ADMIN_ONLY"
    APPEND_ONLY = "APPEND_ONLY"
    MUTABLE = "MUTABLE"


class TimelinePrecision(StrEnum):
    YEAR = "YEAR"
    TERM = "TERM"
    MONTH = "MONTH"
    DAY = "DAY"
    DATETIME = "DATETIME"
    RANGE = "RANGE"


class TimelineClarity(StrEnum):
    VAGUE = "VAGUE"
    PARTIAL = "PARTIAL"
    CLEAR = "CLEAR"
    PRECISE = "PRECISE"
    UNKNOWN = "UNKNOWN"


class RelationshipStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    PENDING = "PENDING"
    DISPUTED = "DISPUTED"
    ENDED = "ENDED"


class RelationshipDirection(StrEnum):
    DIRECTED = "DIRECTED"
    SYMMETRIC = "SYMMETRIC"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    RETRY_WAIT = "RETRY_WAIT"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    DEAD_LETTER = "DEAD_LETTER"
    CANCELLED = "CANCELLED"


class AssetType(StrEnum):
    IMAGE = "IMAGE"
    AUDIO = "AUDIO"
    VIDEO = "VIDEO"
    DOCUMENT = "DOCUMENT"
    OTHER = "OTHER"


class AuditOutcome(StrEnum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    ERROR = "ERROR"


def sql_values(enum_type: type[StrEnum]) -> str:
    """Render enum values for migration generation; never use for user input."""
    return ", ".join("'" + item.value.replace("'", "''") + "'" for item in enum_type)
