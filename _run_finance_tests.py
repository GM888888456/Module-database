import enum, sys
if not hasattr(enum, "StrEnum"):
    class StrEnum(str, enum.Enum):
        def __str__(self): return str(self.value)
    enum.StrEnum = StrEnum
import pytest
sys.exit(pytest.main(sys.argv[1:]))
