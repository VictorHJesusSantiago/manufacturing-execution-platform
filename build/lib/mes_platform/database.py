"""SQLite persistence and schema for the local MES/QMS/PLM workbench."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
    role TEXT NOT NULL, password_salt BLOB NOT NULL, password_hash BLOB NOT NULL,
    active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL, created_at TEXT NOT NULL, revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    description TEXT NOT NULL, current_revision TEXT NOT NULL, unit TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS engineering_revisions (
    id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id),
    revision TEXT NOT NULL, status TEXT NOT NULL, effective_at TEXT,
    change_id TEXT, created_at TEXT NOT NULL, UNIQUE(product_id, revision)
);
CREATE TABLE IF NOT EXISTS bom_items (
    id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id),
    revision TEXT NOT NULL, item_code TEXT NOT NULL, item_name TEXT NOT NULL,
    quantity REAL NOT NULL CHECK(quantity > 0), unit TEXT NOT NULL,
    scrap_rate REAL NOT NULL DEFAULT 0, UNIQUE(product_id, revision, item_code)
);
CREATE TABLE IF NOT EXISTS routing_steps (
    id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id),
    revision TEXT NOT NULL, sequence INTEGER NOT NULL, code TEXT NOT NULL,
    name TEXT NOT NULL, station_code TEXT NOT NULL, ideal_cycle_seconds REAL NOT NULL,
    instruction_id TEXT, inspection_required INTEGER NOT NULL DEFAULT 0,
    UNIQUE(product_id, revision, sequence)
);
CREATE TABLE IF NOT EXISTS work_instructions (
    id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
    revision TEXT NOT NULL, content TEXT NOT NULL, safety_notes TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS work_instruction_acknowledgements (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES work_orders(id),
    route_step_id TEXT NOT NULL REFERENCES routing_steps(id),
    instruction_id TEXT NOT NULL REFERENCES work_instructions(id),
    operator_id TEXT NOT NULL REFERENCES operators(id),
    instruction_revision TEXT NOT NULL, content_digest TEXT NOT NULL,
    acknowledged_by TEXT NOT NULL, acknowledged_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shifts (
    id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, timezone TEXT NOT NULL,
    capacity_units INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS stations (
    id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    area TEXT NOT NULL, machine_type TEXT NOT NULL, state TEXT NOT NULL,
    ideal_cycle_seconds REAL NOT NULL, last_heartbeat TEXT, config_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS operators (
    id TEXT PRIMARY KEY, employee_code TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
    skills_json TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS operator_schedules (
    id TEXT PRIMARY KEY, operator_id TEXT NOT NULL REFERENCES operators(id),
    shift_id TEXT NOT NULL REFERENCES shifts(id), station_code TEXT NOT NULL,
    work_date TEXT NOT NULL, status TEXT NOT NULL,
    UNIQUE(operator_id, shift_id, station_code, work_date)
);
CREATE TABLE IF NOT EXISTS suppliers (
    id TEXT PRIMARY KEY, supplier_code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    state TEXT NOT NULL, risk_level TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS supplier_qualifications (
    id TEXT PRIMARY KEY, supplier_id TEXT NOT NULL REFERENCES suppliers(id),
    decision TEXT NOT NULL, item_codes_json TEXT NOT NULL, valid_until TEXT NOT NULL,
    evidence TEXT NOT NULL, assessed_by TEXT NOT NULL, assessed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dispatch_assignments (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES work_orders(id),
    route_sequence INTEGER NOT NULL, work_date TEXT NOT NULL,
    shift_id TEXT NOT NULL REFERENCES shifts(id),
    station_id TEXT NOT NULL REFERENCES stations(id),
    operator_id TEXT NOT NULL REFERENCES operators(id),
    planned_start TEXT NOT NULL, planned_end TEXT NOT NULL,
    state TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
    released_at TEXT, cancelled_at TEXT,
    UNIQUE(order_id, route_sequence, work_date)
);
CREATE TABLE IF NOT EXISTS material_lots (
    id TEXT PRIMARY KEY, lot_code TEXT NOT NULL UNIQUE, item_code TEXT NOT NULL,
    item_name TEXT NOT NULL, quantity_received REAL NOT NULL,
    quantity_available REAL NOT NULL CHECK(quantity_available >= 0), unit TEXT NOT NULL,
    supplier_lot TEXT NOT NULL, received_at TEXT NOT NULL, expiry_at TEXT,
    quality_status TEXT NOT NULL, location TEXT NOT NULL,
    supplier_id TEXT REFERENCES suppliers(id)
);
CREATE TABLE IF NOT EXISTS material_quality_records (
    id TEXT PRIMARY KEY, material_lot_id TEXT NOT NULL REFERENCES material_lots(id),
    inspection_number INTEGER NOT NULL, characteristic TEXT NOT NULL,
    measured_value REAL NOT NULL, lower_limit REAL NOT NULL, upper_limit REAL NOT NULL,
    outcome TEXT NOT NULL, notes TEXT NOT NULL, inspector TEXT NOT NULL,
    inspected_at TEXT NOT NULL, UNIQUE(material_lot_id, inspection_number)
);
CREATE TABLE IF NOT EXISTS inventory_movements (
    id TEXT PRIMARY KEY, material_lot_id TEXT NOT NULL REFERENCES material_lots(id),
    order_id TEXT REFERENCES work_orders(id),
    movement_type TEXT NOT NULL, quantity REAL NOT NULL,
    quantity_before REAL NOT NULL, quantity_after REAL NOT NULL,
    from_location TEXT, to_location TEXT, reason TEXT NOT NULL,
    actor TEXT NOT NULL, occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inventory_cycle_counts (
    id TEXT PRIMARY KEY, count_code TEXT NOT NULL UNIQUE,
    material_lot_id TEXT NOT NULL REFERENCES material_lots(id),
    expected_quantity REAL NOT NULL, counted_quantity REAL,
    expected_location TEXT NOT NULL, state TEXT NOT NULL,
    opened_by TEXT NOT NULL, opened_at TEXT NOT NULL,
    reconciled_by TEXT, reconciled_at TEXT, reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS work_orders (
    id TEXT PRIMARY KEY, order_code TEXT NOT NULL UNIQUE,
    product_id TEXT NOT NULL REFERENCES products(id), revision TEXT NOT NULL,
    planned_quantity INTEGER NOT NULL CHECK(planned_quantity > 0),
    produced_quantity INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL,
    shift_id TEXT NOT NULL REFERENCES shifts(id), station_id TEXT NOT NULL REFERENCES stations(id),
    operator_id TEXT NOT NULL REFERENCES operators(id), priority TEXT NOT NULL,
    released_at TEXT, completed_at TEXT, created_at TEXT NOT NULL, created_by TEXT NOT NULL,
    material_status TEXT NOT NULL DEFAULT 'PENDING'
);
CREATE TABLE IF NOT EXISTS lots (
    id TEXT PRIMARY KEY, lot_code TEXT NOT NULL UNIQUE,
    order_id TEXT NOT NULL UNIQUE REFERENCES work_orders(id), state TEXT NOT NULL,
    quantity INTEGER NOT NULL, hold_reason TEXT, released_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS serials (
    id TEXT PRIMARY KEY, serial_number TEXT NOT NULL UNIQUE,
    product_id TEXT NOT NULL REFERENCES products(id), order_id TEXT NOT NULL REFERENCES work_orders(id),
    lot_id TEXT NOT NULL REFERENCES lots(id), sequence INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS consumptions (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES work_orders(id),
    material_lot_id TEXT NOT NULL REFERENCES material_lots(id), item_code TEXT NOT NULL,
    quantity REAL NOT NULL CHECK(quantity > 0), unit TEXT NOT NULL, operator_id TEXT NOT NULL,
    consumed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS operation_records (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES work_orders(id),
    route_step_id TEXT NOT NULL REFERENCES routing_steps(id), station_id TEXT NOT NULL REFERENCES stations(id),
    operator_id TEXT NOT NULL REFERENCES operators(id), status TEXT NOT NULL,
    started_at TEXT NOT NULL, completed_at TEXT NOT NULL, cycle_seconds REAL NOT NULL,
    good_quantity INTEGER NOT NULL, reject_quantity INTEGER NOT NULL, simulator_event_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS downtime_events (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES work_orders(id),
    station_id TEXT NOT NULL REFERENCES stations(id), category TEXT NOT NULL,
    reason TEXT NOT NULL, minutes REAL NOT NULL CHECK(minutes > 0),
    maintenance_ticket_id TEXT, recorded_at TEXT NOT NULL, recorded_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS telemetry (
    id TEXT PRIMARY KEY, station_id TEXT NOT NULL REFERENCES stations(id),
    order_id TEXT REFERENCES work_orders(id), source TEXT NOT NULL, metric TEXT NOT NULL,
    value REAL NOT NULL, unit TEXT NOT NULL, quality TEXT NOT NULL,
    observed_at TEXT NOT NULL, payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inspections (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES work_orders(id),
    lot_id TEXT NOT NULL REFERENCES lots(id), phase TEXT NOT NULL, characteristic TEXT NOT NULL,
    measured_value REAL NOT NULL, lower_limit REAL NOT NULL, upper_limit REAL NOT NULL,
    outcome TEXT NOT NULL, inspector_id TEXT NOT NULL REFERENCES users(id),
    notes TEXT NOT NULL, inspected_at TEXT NOT NULL, nc_id TEXT
);
CREATE TABLE IF NOT EXISTS nonconformities (
    id TEXT PRIMARY KEY, nc_code TEXT NOT NULL UNIQUE, order_id TEXT NOT NULL REFERENCES work_orders(id),
    lot_id TEXT NOT NULL REFERENCES lots(id), inspection_id TEXT NOT NULL REFERENCES inspections(id),
    severity TEXT NOT NULL, state TEXT NOT NULL, defect TEXT NOT NULL,
    containment TEXT NOT NULL, opened_at TEXT NOT NULL, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS capa_actions (
    id TEXT PRIMARY KEY, nc_id TEXT NOT NULL REFERENCES nonconformities(id),
    owner TEXT NOT NULL, root_cause TEXT NOT NULL, corrective_action TEXT NOT NULL,
    preventive_action TEXT NOT NULL, due_at TEXT NOT NULL, state TEXT NOT NULL,
    created_at TEXT NOT NULL, verified_at TEXT, verification_evidence TEXT
);
CREATE TABLE IF NOT EXISTS calibrations (
    id TEXT PRIMARY KEY, instrument_code TEXT NOT NULL UNIQUE, instrument_name TEXT NOT NULL,
    station_code TEXT NOT NULL, calibrated_at TEXT NOT NULL, due_at TEXT NOT NULL,
    status TEXT NOT NULL, certificate_ref TEXT NOT NULL, owner TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS maintenance_tickets (
    id TEXT PRIMARY KEY, ticket_code TEXT NOT NULL UNIQUE, station_id TEXT NOT NULL REFERENCES stations(id),
    source TEXT NOT NULL, severity TEXT NOT NULL, state TEXT NOT NULL,
    summary TEXT NOT NULL, opened_at TEXT NOT NULL, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS machine_transitions (
    id TEXT PRIMARY KEY, station_id TEXT NOT NULL REFERENCES stations(id),
    order_id TEXT REFERENCES work_orders(id), from_state TEXT NOT NULL, to_state TEXT NOT NULL,
    cause TEXT NOT NULL, actor TEXT NOT NULL, transitioned_at TEXT NOT NULL, simulator_only INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS engineering_changes (
    id TEXT PRIMARY KEY, change_code TEXT NOT NULL UNIQUE, product_id TEXT NOT NULL REFERENCES products(id),
    from_revision TEXT NOT NULL, to_revision TEXT NOT NULL, title TEXT NOT NULL,
    reason TEXT NOT NULL, state TEXT NOT NULL, requested_by TEXT NOT NULL,
    approved_by TEXT, released_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
    entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, before_json TEXT,
    after_json TEXT, details_json TEXT NOT NULL, occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS state_transitions (
    id TEXT PRIMARY KEY, entity_type TEXT NOT NULL, entity_id TEXT NOT NULL,
    from_state TEXT, to_state TEXT NOT NULL, actor TEXT NOT NULL,
    reason TEXT NOT NULL, occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_state ON work_orders(state, created_at);
CREATE INDEX IF NOT EXISTS idx_telemetry_station_time ON telemetry(station_id, observed_at);
CREATE INDEX IF NOT EXISTS idx_audit_entity_time ON audit_events(entity_type, entity_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_transition_entity_time ON state_transitions(entity_type, entity_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_inspections_order ON inspections(order_id, inspected_at);
CREATE INDEX IF NOT EXISTS idx_consumptions_order ON consumptions(order_id, consumed_at);
CREATE INDEX IF NOT EXISTS idx_dispatch_window ON dispatch_assignments(work_date,shift_id,state,planned_start,planned_end);
CREATE INDEX IF NOT EXISTS idx_material_quality_history ON material_quality_records(material_lot_id,inspection_number);
CREATE INDEX IF NOT EXISTS idx_supplier_qualification_history ON supplier_qualifications(supplier_id,assessed_at);
CREATE INDEX IF NOT EXISTS idx_inventory_movement_lot ON inventory_movements(material_lot_id,occurred_at);
CREATE INDEX IF NOT EXISTS idx_inventory_count_lot ON inventory_cycle_counts(material_lot_id,opened_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_one_open_count ON inventory_cycle_counts(material_lot_id) WHERE state='OPEN';
"""


class Database:
    """Create short-lived SQLite connections with foreign keys and safe commits."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def initialize(self) -> None:
        connection = self.connect()
        try:
            connection.executescript(SCHEMA)
            columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(material_lots)").fetchall()
            }
            if "supplier_id" not in columns:
                connection.execute(
                    "ALTER TABLE material_lots ADD COLUMN supplier_id TEXT REFERENCES suppliers(id)"
                )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_material_supplier ON material_lots(supplier_id,received_at)"
            )
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            yield connection
        finally:
            connection.close()

    def counts(self) -> dict[str, int]:
        """Return table row counts for diagnostics without reading record values."""
        tables = [
            "products", "work_orders", "lots", "material_lots", "consumptions",
            "operation_records", "inspections", "nonconformities", "capa_actions",
            "telemetry", "maintenance_tickets", "engineering_changes", "audit_events",
            "suppliers", "supplier_qualifications",
            "inventory_movements", "inventory_cycle_counts",
        ]
        with self.read() as connection:
            return {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in tables
            }

    def integrity_report(self) -> dict[str, Any]:
        """Check SQLite pages and relational constraints without exposing row values."""
        with self.read() as connection:
            integrity = [row[0] for row in connection.execute("PRAGMA integrity_check").fetchall()]
            violations = [
                {"table": row[0], "rowid": row[1], "parent": row[2], "constraint": row[3]}
                for row in connection.execute("PRAGMA foreign_key_check").fetchall()
            ]
        return {
            "integrity_check": integrity,
            "foreign_key_violations": violations,
            "healthy": integrity == ["ok"] and not violations,
        }

    def table_names(self) -> list[str]:
        """List application-owned tables and exclude SQLite's internal metadata."""
        with self.read() as connection:
            rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        return [str(row["name"]) for row in rows]

    def all_table_counts(self) -> dict[str, int]:
        """Count every application table using names read from SQLite metadata."""
        counts: dict[str, int] = {}
        with self.read() as connection:
            names = [row["name"] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()]
            for name in names:
                if not name.replace("_", "").isalnum():
                    continue
                quoted = '"' + name.replace('"', '""') + '"'
                counts[name] = int(connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
        return counts

    def checkpoint(self) -> dict[str, int]:
        """Ask WAL to checkpoint committed pages without blocking readers."""
        with self.read() as connection:
            row = connection.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        return {"busy": int(row[0]), "log_pages": int(row[1]), "checkpointed_pages": int(row[2])}

    def backup_to(self, destination: str | Path) -> dict[str, Any]:
        """Create a consistent SQLite backup without replacing an existing file."""
        target_path = Path(destination).expanduser().resolve()
        if target_path == self.path:
            raise ValueError("Backup destination must differ from the active database")
        if target_path.exists():
            raise FileExistsError(f"Backup destination already exists: {target_path}")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        source = self.connect()
        target: sqlite3.Connection | None = None
        try:
            target = sqlite3.connect(target_path)
            source.backup(target)
            target.commit()
        except Exception:
            if target is not None:
                target.close()
                target = None
            if target_path.exists():
                target_path.unlink()
            raise
        finally:
            source.close()
            if target is not None:
                target.close()
        backup = Database(target_path)
        report = backup.integrity_report()
        if not report["healthy"]:
            target_path.unlink(missing_ok=True)
            raise sqlite3.DatabaseError("Created backup failed SQLite integrity validation")
        return {"path": str(target_path), "integrity": report, "table_count": len(backup.table_names())}


def row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Convert SQLite rows to JSON-safe dictionaries while preserving nulls."""
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def rows_dict(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    """Convert many SQLite rows using one explicit conversion path."""
    return [row_dict(row) or {} for row in rows]


def load_json(value: str | None, fallback: Any = None) -> Any:
    """Decode persisted JSON fields with a predictable fallback for old records."""
    if value is None:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback

