from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(slots=True)
class Diagnostic:
    code: str
    severity: Severity
    message: str
    source: str | None = None
    context: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["severity"] = self.severity.value
        return payload


def diagnostic(code: str, severity: Severity, message: str, **context: object) -> Diagnostic:
    return Diagnostic(code=code, severity=severity, message=message, context=context)
