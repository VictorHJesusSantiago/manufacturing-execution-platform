"""Password verification, server-side sessions and capability-based RBAC."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from .database import Database, row_dict
from .validation import DomainError, Unauthorized, utc_now, validate_password


SALT_BYTES = 16
HASH_BYTES = 32
SCRYPT_N = 2**14
SESSION_HOURS = 12

ROLE_CAPABILITIES: dict[str, set[str]] = {
    "ADMIN": {"*"},
    "PLANNER": {
        "catalog.read", "order.read", "order.manage", "schedule.read", "schedule.manage", "inventory.receive", "traceability.read",
        "engineering.read", "engineering.manage", "oee.read", "audit.read", "maintenance.read",
        "supplier.read", "supplier.manage", "inventory.read", "inventory.manage",
    },
    "OPERATOR": {
        "catalog.read", "order.read", "production.execute", "machine.simulate",
        "traceability.read", "schedule.read", "downtime.record",
    },
    "QUALITY": {
        "catalog.read", "order.read", "quality.read", "quality.inspect", "quality.nc", "quality.release",
        "capa.manage", "calibration.manage", "material.inspect", "traceability.read", "oee.read",
        "supplier.read", "supplier.qualify",
        "inventory.read",
    },
    "ENGINEER": {"catalog.read", "engineering.read", "engineering.manage", "traceability.read"},
    "MAINTENANCE": {
        "catalog.read", "station.read", "maintenance.manage", "maintenance.read",
        "machine.simulate", "downtime.record", "calibration.manage", "audit.read",
    },
    "AUDITOR": {
        "catalog.read", "order.read", "quality.read", "engineering.read", "traceability.read",
        "oee.read", "audit.read", "maintenance.read", "schedule.read", "supplier.read", "inventory.read",
    },
}


def hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    """Derive a password verifier with scrypt and a unique random salt."""
    normalized = validate_password(password)
    actual_salt = salt or secrets.token_bytes(SALT_BYTES)
    derived = hashlib.scrypt(normalized.encode("utf-8"), salt=actual_salt, n=SCRYPT_N, r=8, p=1, dklen=HASH_BYTES)
    return actual_salt, derived


def verify_password(password: str, salt: bytes, expected: bytes) -> bool:
    """Compare derived key material in constant time; invalid input fails closed."""
    try:
        _, candidate = hash_password(password, salt)
    except DomainError:
        return False
    return hmac.compare_digest(candidate, expected)


def require_capability(role: str, capability: str) -> None:
    """Enforce explicit operation permissions, including exact read permissions."""
    capabilities = ROLE_CAPABILITIES.get(role, set())
    if "*" not in capabilities and capability not in capabilities:
        from .validation import Forbidden

        raise Forbidden(f"Role {role} does not have {capability}")


class SessionManager:
    """Issue opaque, revocable sessions while storing only a token digest."""

    def __init__(self, database: Database):
        self.database = database

    @staticmethod
    def _token_digest(token: str) -> str:
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def sign_in(self, username: str, password: str) -> dict[str, Any]:
        """Authenticate an active operator and create a 12-hour session."""
        normalized_name = username.strip().lower()
        if not normalized_name or len(normalized_name) > 80:
            raise Unauthorized("Username or password is incorrect")
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ? AND active = 1", (normalized_name,)
            ).fetchone()
            if row is None or not verify_password(password, row["password_salt"], row["password_hash"]):
                raise Unauthorized("Username or password is incorrect")
            token = secrets.token_urlsafe(36)
            expires = (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).isoformat(timespec="seconds").replace("+00:00", "Z")
            connection.execute(
                "INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
                (self._token_digest(token), row["id"], expires, utc_now()),
            )
            connection.execute(
                "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) VALUES(?,?,?,?,?,?,?)",
                (secrets.token_hex(16), row["username"], "auth.sign_in", "user", row["id"], "{}", utc_now()),
            )
            user = row_dict(row) or {}
            return {"token": token, "expires_at": expires, "user": self.public_user(user)}

    @staticmethod
    def public_user(user: dict[str, Any]) -> dict[str, Any]:
        """Return safe identity fields and computed role capabilities."""
        role = str(user["role"])
        capabilities = sorted(ROLE_CAPABILITIES.get(role, set()))
        if "*" in capabilities:
            capabilities = ["all operations"]
        return {
            "id": user["id"], "username": user["username"],
            "display_name": user["display_name"], "role": role,
            "capabilities": capabilities,
        }

    def resolve(self, token: str) -> dict[str, Any]:
        """Resolve an unexpired session and return its public user profile."""
        digest = self._token_digest(token)
        now = utc_now()
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
                "WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND u.active=1",
                (digest, now),
            ).fetchone()
        if row is None:
            raise Unauthorized("The session expired or was revoked")
        return self.public_user(row_dict(row) or {})

    def sign_out(self, token: str, username: str) -> None:
        """Revoke the current opaque session and append a security audit event."""
        digest = self._token_digest(token)
        with self.database.transaction() as connection:
            session = connection.execute(
                "SELECT user_id FROM sessions WHERE token_hash=? AND revoked_at IS NULL", (digest,)
            ).fetchone()
            if session is None:
                return
            stamp = utc_now()
            connection.execute("UPDATE sessions SET revoked_at=? WHERE token_hash=?", (stamp, digest))
            connection.execute(
                "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) VALUES(?,?,?,?,?,?,?)",
                (secrets.token_hex(16), username, "auth.sign_out", "user", session["user_id"], "{}", stamp),
            )

    def cleanup_expired(self) -> int:
        """Remove only expired or revoked sessions to keep the local store small."""
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE expires_at < ? OR revoked_at IS NOT NULL", (utc_now(),)
            )
            return int(cursor.rowcount)

    def role_for(self, username: str) -> str:
        """Load a user's role for service audit attribution and policy checks."""
        with self.database.read() as connection:
            row = connection.execute("SELECT role FROM users WHERE username=?", (username,)).fetchone()
        if row is None:
            raise Unauthorized()
        return str(row["role"])


def capability_for_action(action: str) -> str:
    """Map stable API action names to fine-grained permissions."""
    mapping = {
        "orders.list": "order.read", "orders.create": "order.manage", "orders.release": "order.manage",
        "orders.consume": "production.execute", "operations.record": "production.execute",
        "downtime.record": "downtime.record", "inspections.create": "quality.inspect",
        "nc.create": "quality.nc", "capa.create": "capa.manage", "capa.verify": "capa.manage",
        "lots.release": "quality.release", "engineering.create": "engineering.manage",
        "engineering.approve": "engineering.manage", "engineering.release": "engineering.manage",
        "calibrations.complete": "calibration.manage", "maintenance.sync": "maintenance.manage",
        "demo.run": "demo.run", "traceability.read": "traceability.read", "oee.read": "oee.read",
        "audit.read": "audit.read", "catalog.read": "catalog.read",
    }
    if action == "demo.run":
        return action
    return mapping.get(action, action)


def require_role(user: dict[str, Any], action: str) -> None:
    """Reject unknown role names and verify one operation capability."""
    require_capability(str(user.get("role", "")), capability_for_action(action))

