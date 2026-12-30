"""Input normalization and domain validation shared by the HTTP API."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any


class DomainError(Exception):
    """Expected, user-correctable domain error with a stable HTTP status."""

    def __init__(self, message: str, status: int = 400, code: str = "validation_error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


class NotFound(DomainError):
    """Raised when a requested entity does not exist."""

    def __init__(self, message: str):
        super().__init__(message, 404, "not_found")


class Conflict(DomainError):
    """Raised when a state or unique key conflicts with domain rules."""

    def __init__(self, message: str):
        super().__init__(message, 409, "conflict")


class Forbidden(DomainError):
    """Raised when an authenticated role lacks the requested capability."""

    def __init__(self, message: str = "Your role cannot perform this action"):
        super().__init__(message, 403, "forbidden")


class Unauthorized(DomainError):
    """Raised when no valid session is attached to a protected request."""

    def __init__(self, message: str = "Sign in to continue"):
        super().__init__(message, 401, "unauthorized")


def text(value: Any, field: str, maximum: int = 240, minimum: int = 1) -> str:
    """Require normalized text and reject controls that corrupt audit records."""
    if not isinstance(value, str):
        raise DomainError(f"{field} must be text")
    if any(ord(character) < 32 for character in value):
        raise DomainError(f"{field} contains an unsupported control character")
    normalized = " ".join(value.split())
    if len(normalized) < minimum or len(normalized) > maximum:
        raise DomainError(f"{field} must contain {minimum} to {maximum} characters")
    return normalized


def code(value: Any, field: str, maximum: int = 40) -> str:
    """Validate a human-visible identifier with a conservative alphabet."""
    normalized = text(value, field, maximum).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]*", normalized):
        raise DomainError(f"{field} may contain letters, digits, dot, slash, dash and underscore")
    return normalized


def number(value: Any, field: str, minimum: float = 0.0, maximum: float = 1_000_000_000.0) -> float:
    """Parse a finite numeric value and enforce an inclusive business range."""
    if isinstance(value, bool):
        raise DomainError(f"{field} must be numeric")
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise DomainError(f"{field} must be numeric") from None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        raise DomainError(f"{field} must be finite")
    if parsed < minimum or parsed > maximum:
        raise DomainError(f"{field} must be between {minimum:g} and {maximum:g}")
    return parsed


def integer(value: Any, field: str, minimum: int = 1, maximum: int = 1_000_000) -> int:
    """Parse integer quantities without silently rounding fractional values."""
    parsed = number(value, field, minimum, maximum)
    if not parsed.is_integer():
        raise DomainError(f"{field} must be a whole number")
    return int(parsed)


def choice(value: Any, field: str, allowed: set[str]) -> str:
    """Normalize and check enum-like request values."""
    normalized = text(value, field, 60).upper()
    if normalized not in allowed:
        options = ", ".join(sorted(allowed))
        raise DomainError(f"{field} must be one of: {options}")
    return normalized


def utc_now() -> str:
    """Return sortable RFC 3339 timestamps in UTC with millisecond precision."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_date(value: Any, field: str) -> str:
    """Accept an ISO date or timestamp and return a normalized UTC date string."""
    raw = text(value, field, 40)
    try:
        if "T" in raw:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return parsed.date().isoformat()
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        raise DomainError(f"{field} must use ISO date format YYYY-MM-DD") from None


def optional_text(value: Any, field: str, maximum: int = 500) -> str:
    """Convert absent optional notes into empty text and validate present text."""
    if value is None or value == "":
        return ""
    return text(value, field, maximum, 0)


def require_keys(payload: dict[str, Any], required: set[str]) -> None:
    """Report missing fields together to make API form errors actionable."""
    absent = sorted(required - payload.keys())
    if absent:
        raise DomainError("Missing required fields: " + ", ".join(absent))


def validate_measurement(
    value: Any, lower: Any, upper: Any, characteristic: Any
) -> tuple[float, float, float, str]:
    """Validate an inspection result and preserve the measurement specification."""
    name = text(characteristic, "characteristic", 120)
    low = number(lower, "lower_limit", -1_000_000, 1_000_000)
    high = number(upper, "upper_limit", -1_000_000, 1_000_000)
    measured = number(value, "measured_value", -1_000_000, 1_000_000)
    if low >= high:
        raise DomainError("lower_limit must be less than upper_limit")
    return measured, low, high, name


def validate_password(value: Any) -> str:
    """Enforce a useful minimum without imposing unsafe composition folklore."""
    password = text(value, "password", 128, 10)
    if len(password.encode("utf-8")) > 256:
        raise DomainError("password exceeds the supported byte length")
    return password


def validate_bearer(value: str | None) -> str:
    """Extract a bearer token after rejecting malformed authorization headers."""
    if not value:
        raise Unauthorized()
    scheme, separator, token = value.partition(" ")
    if scheme.lower() != "bearer" or not separator or not re.fullmatch(r"[A-Za-z0-9_-]{32,96}", token):
        raise Unauthorized("A valid bearer session is required")
    return token


def validate_work_order_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize fields used to create an order while avoiding unknown columns."""
    require_keys(payload, {"product_code", "quantity", "station_code", "operator_code", "shift_code"})
    return {
        "product_code": code(payload["product_code"], "product_code"),
        "quantity": integer(payload["quantity"], "quantity", 1, 100_000),
        "station_code": code(payload["station_code"], "station_code"),
        "operator_code": code(payload["operator_code"], "operator_code"),
        "shift_code": code(payload["shift_code"], "shift_code"),
        "priority": choice(payload.get("priority", "NORMAL"), "priority", {"LOW", "NORMAL", "HIGH", "URGENT"}),
    }
