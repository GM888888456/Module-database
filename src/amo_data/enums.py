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

class KnowledgeDomain(StrEnum):
    IDENTITY = "identity"
    PERSONALITY = "personality"
    LIFE = "life"
    MEMORY = "memory"
    RELATIONSHIP = "relationship"
    CORPORATE = "corporate"
    HEALTHCARE = "healthcare"
    FINANCE = "finance"
    PRODUCT = "product"
    PUBLIC_PRODUCT_KNOWLEDGE = "public_product_knowledge"
    SCHEDULE = "schedule"
    OPERATIONS = "operations"
    WORLD = "world"


class EntityType(StrEnum):
    PERSON = "PERSON"
    HOUSEHOLD = "HOUSEHOLD"
    GROUP = "GROUP"
    ORGANIZATION = "ORGANIZATION"
    DEPARTMENT = "DEPARTMENT"
    POSITION = "POSITION"
    SCHOOL = "SCHOOL"
    CLASS = "CLASS"
    HOSPITAL = "HOSPITAL"
    FACILITY = "FACILITY"
    CLINICAL_DEPARTMENT = "CLINICAL_DEPARTMENT"
    CLINICIAN = "CLINICIAN"
    BANK = "BANK"
    BRANCH = "BRANCH"
    FINANCIAL_PRODUCT = "FINANCIAL_PRODUCT"
    PRODUCT = "PRODUCT"
    PRODUCT_VERSION = "PRODUCT_VERSION"
    PROJECT = "PROJECT"
    RESEARCH_PROJECT = "RESEARCH_PROJECT"
    EVENT = "EVENT"
    LOCATION = "LOCATION"
    DOCUMENT = "DOCUMENT"
    FAQ = "FAQ"
    ACCOUNT_REFERENCE = "ACCOUNT_REFERENCE"


class RelationshipType(StrEnum):
    PARENT_OF = "PARENT_OF"
    CHILD_OF = "CHILD_OF"
    SPOUSE_OF = "SPOUSE_OF"
    SIBLING_OF = "SIBLING_OF"
    GRANDPARENT_OF = "GRANDPARENT_OF"
    GRANDCHILD_OF = "GRANDCHILD_OF"
    AUNT_UNCLE_OF = "AUNT_UNCLE_OF"
    NIECE_NEPHEW_OF = "NIECE_NEPHEW_OF"
    COUSIN_OF = "COUSIN_OF"
    FRIEND_OF = "FRIEND_OF"
    CLASSMATE_OF = "CLASSMATE_OF"
    TEACHER_OF = "TEACHER_OF"
    STUDENT_OF = "STUDENT_OF"
    COLLEAGUE_OF = "COLLEAGUE_OF"
    REPORTS_TO = "REPORTS_TO"
    MANAGES = "MANAGES"
    FOUNDED = "FOUNDED"
    OWNS = "OWNS"
    SUBSIDIARY_OF = "SUBSIDIARY_OF"
    MEMBER_OF = "MEMBER_OF"
    EMPLOYED_BY = "EMPLOYED_BY"
    BELONGS_TO = "BELONGS_TO"
    LEADS = "LEADS"
    RESPONSIBLE_FOR = "RESPONSIBLE_FOR"
    PARTNERS_WITH = "PARTNERS_WITH"
    DEVELOPS = "DEVELOPS"
    MAINTAINS = "MAINTAINS"
    DISTRIBUTES = "DISTRIBUTES"
    FUNDED_BY = "FUNDED_BY"
    OPERATES = "OPERATES"
    LOCATED_AT = "LOCATED_AT"
    AFFILIATED_WITH = "AFFILIATED_WITH"
    RESEARCHES = "RESEARCHES"
    HAS_FACILITY = "HAS_FACILITY"
    HAS_CLINICAL_DEPARTMENT = "HAS_CLINICAL_DEPARTMENT"
    WORKS_AT = "WORKS_AT"
    TREATS = "TREATS"
    PARTICIPATES_IN_RESEARCH = "PARTICIPATES_IN_RESEARCH"
    CLINICALLY_VALIDATES = "CLINICALLY_VALIDATES"
    REFERS_TO = "REFERS_TO"
    HAS_BRANCH = "HAS_BRANCH"
    OFFERS_PRODUCT = "OFFERS_PRODUCT"
    BANKING_PARTNER_OF = "BANKING_PARTNER_OF"
    HAS_CREDIT_RELATIONSHIP = "HAS_CREDIT_RELATIONSHIP"
    OWNS_EQUITY_IN = "OWNS_EQUITY_IN"


class MemoryType(StrEnum):
    EPISODIC = "EPISODIC"
    SEMANTIC = "SEMANTIC"
    PROCEDURAL = "PROCEDURAL"
    COMMITMENT = "COMMITMENT"
    CONVERSATION = "CONVERSATION"
    OBSERVATION = "OBSERVATION"
    LEARNED = "LEARNED"


class RealityMode(StrEnum):
    REAL_WORLD_SOURCE = "REAL_WORLD_SOURCE"
    FICTIONAL_CANON = "FICTIONAL_CANON"
    FICTIONAL_PROPOSAL = "FICTIONAL_PROPOSAL"
    USER_ASSERTED = "USER_ASSERTED"
    TOOL_OBSERVED = "TOOL_OBSERVED"


class FreshnessStatus(StrEnum):
    CURRENT = "CURRENT"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    NEEDS_VERIFICATION = "NEEDS_VERIFICATION"
    STALE = "STALE"
    RETIRED = "RETIRED"


class SourceAuthority(StrEnum):
    USER = "USER"
    ADMIN = "ADMIN"
    OFFICIAL = "OFFICIAL"
    FIRST_PARTY = "FIRST_PARTY"
    TOOL = "TOOL"
    THIRD_PARTY = "THIRD_PARTY"
    MODEL_INFERENCE = "MODEL_INFERENCE"


_DOMAIN_ALIASES = {
    "medical": KnowledgeDomain.HEALTHCARE.value,
    "clinical": KnowledgeDomain.HEALTHCARE.value,
    "patient": KnowledgeDomain.HEALTHCARE.value,
    "financial": KnowledgeDomain.FINANCE.value,
    "banking": KnowledgeDomain.FINANCE.value,
    "bank": KnowledgeDomain.FINANCE.value,
}


def canonical_domain(value: str) -> str:
    """Normalize a domain alias without silently inventing unknown domains."""
    key = str(value or "").strip().lower()
    return _DOMAIN_ALIASES.get(key, key)


def is_registered_domain(value: str) -> bool:
    """Known core domains plus namespaced plugin domains are accepted."""
    import re

    key = canonical_domain(value)
    return key in {item.value for item in KnowledgeDomain} or bool(
        re.fullmatch(r"(module|custom)_[a-z0-9][a-z0-9_-]{0,58}", key)
    )

