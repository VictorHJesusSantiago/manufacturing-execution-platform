"""Command line entry point for the local-first manufacturing platform."""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from typing import Any

from .api import create_application
from .database import Database
from .seed import seed_database


LOG = logging.getLogger("manufacturing_execution_platform")
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class LocalThreadingServer(ThreadingMixIn, WSGIServer):
    """Handle browser refreshes and API requests without blocking one another."""

    daemon_threads = True
    allow_reuse_address = True


class QuietWsgiHandler(WSGIRequestHandler):
    """Use standard access logs while omitting response bodies and auth headers."""

    def log_message(self, format: str, *args: Any) -> None:
        LOG.info("http client=%s %s", self.client_address[0], format % args)


def database_path(argument: str | None) -> Path:
    """Resolve a database argument using an explicit environment fallback."""
    raw = argument or os.environ.get("MES_DATABASE", "data/manufacturing-execution.sqlite3")
    return Path(raw).expanduser().resolve()


def command_serve(arguments: argparse.Namespace) -> int:
    """Start an HTTP server bound only to the host's loopback interface."""
    host = arguments.host
    if host not in LOOPBACK_HOSTS:
        LOG.error("Refusing non-loopback bind %s; this simulator has no remote access mode", host)
        return 2
    try:
        socket.inet_pton(socket.AF_INET6 if host == "::1" else socket.AF_INET,
                         "127.0.0.1" if host == "localhost" else host)
    except OSError:
        LOG.error("Host must be localhost, 127.0.0.1 or ::1")
        return 2
    app = create_application(database_path(arguments.database), seed=not arguments.no_seed)
    server = make_server(host, arguments.port, app, server_class=LocalThreadingServer,
                         handler_class=QuietWsgiHandler)
    LOG.info("ForgeLine is ready at http://%s:%s", host, server.server_port)
    LOG.info("Database: %s", app.database.path)
    LOG.info("Equipment commands are disabled; all machine activity is simulated.")
    LOG.info("Press Ctrl+C to stop the local server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        LOG.info("Stopping local server")
    finally:
        server.server_close()
    return 0


def command_seed(arguments: argparse.Namespace) -> int:
    """Initialize schema and add the synthetic catalog exactly once."""
    database = Database(database_path(arguments.database))
    database.initialize()
    result = seed_database(database)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def command_doctor(arguments: argparse.Namespace) -> int:
    """Check filesystem, schema, seeded sample data and loopback connector policy."""
    path = database_path(arguments.database)
    database = Database(path)
    try:
        database.initialize()
        counts = database.counts()
        with database.read() as connection:
            product = connection.execute("SELECT code,current_revision FROM products ORDER BY code LIMIT 1").fetchone()
            users = int(connection.execute("SELECT COUNT(*) FROM users WHERE active=1").fetchone()[0])
            station_count = int(connection.execute("SELECT COUNT(*) FROM stations").fetchone()[0])
        report = {
            "ready": bool(product and station_count),
            "database": str(path),
            "database_exists": path.exists(),
            "demo_product": dict(product) if product else None,
            "active_users": users,
            "stations": station_count,
            "records": counts,
            "machine_mode": "SIMULATION_ONLY",
            "plc_access": False,
        }
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["ready"] else 1
    except Exception as error:
        LOG.error("Doctor check failed: %s", error)
        return 1


def command_audit(arguments: argparse.Namespace) -> int:
    """Run the reproducible first-party scale auditor and preserve its exit code."""
    script = Path(__file__).resolve().parents[1] / "tools" / "audit_scale.py"
    if not script.is_file():
        LOG.error("Scale auditor is missing: %s", script)
        return 2
    import runpy

    original_argv = sys.argv[:]
    try:
        sys.argv = [str(script), "--root", str(script.parents[1])]
        if arguments.json:
            sys.argv.append("--json")
        namespace = runpy.run_path(str(script), run_name="__main__")
        return int(namespace.get("EXIT_CODE", 0))
    except SystemExit as error:
        return int(error.code or 0)
    finally:
        sys.argv = original_argv


def build_parser() -> argparse.ArgumentParser:
    """Define the supported local workflows and their non-secret options."""
    parser = argparse.ArgumentParser(
        prog="forgeline",
        description="Local MES/QMS/PLM workbench with simulated machine telemetry.",
    )
    parser.add_argument("--version", action="version", version="ForgeLine MES 0.1.0")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve = subparsers.add_parser("serve", help="run the local web interface and JSON API")
    serve.add_argument("--host", default="127.0.0.1", help="loopback only (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8080, help="HTTP port (default 8080)")
    serve.add_argument("--database", help="SQLite file path (or MES_DATABASE)")
    serve.add_argument("--no-seed", action="store_true", help="do not insert demo data")
    serve.set_defaults(handler=command_serve)
    seed = subparsers.add_parser("seed", help="create schema and synthetic starter data")
    seed.add_argument("--database", help="SQLite file path (or MES_DATABASE)")
    seed.set_defaults(handler=command_seed)
    doctor = subparsers.add_parser("doctor", help="check local database and starter data")
    doctor.add_argument("--database", help="SQLite file path (or MES_DATABASE)")
    doctor.set_defaults(handler=command_doctor)
    audit = subparsers.add_parser("audit-scale", help="list first-party files and verify scale thresholds")
    audit.add_argument("--json", action="store_true", help="write machine-readable report")
    audit.set_defaults(handler=command_audit)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Configure plain-text operational logging and dispatch one command."""
    logging.basicConfig(
        level=os.environ.get("MES_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    parser = build_parser()
    arguments = parser.parse_args(argv)
    try:
        return int(arguments.handler(arguments))
    except OSError as error:
        LOG.error("Operating system error: %s", error)
        return 1
    except Exception:
        LOG.exception("Command failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
