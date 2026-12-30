"""Reproducibly inventory first-party code and verify the requested scale limits."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tokenize
from pathlib import Path
from typing import Any


ROOT_DEFAULT = Path(__file__).resolve().parents[1]
SOURCE_SUFFIXES = {".py", ".js", ".css", ".html", ".ts", ".tsx", ".sql", ".sh", ".ps1"}
EXCLUDED_PARTS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "dist", "build", "target", "bin", "obj",
    "coverage", "site-packages", "vendor", "generated", "artifacts",
}
COMMENT_LINE_PREFIXES = ("#", "//", "--", "/*", "*", "<!--", "*/", "-->")
FILE_THRESHOLD = 1001
LINE_THRESHOLD = 101
EXIT_CODE = 0


def is_inside(path: Path, root: Path) -> bool:
    """Return whether a resolved candidate remains inside the selected project."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def excluded(path: Path, root: Path) -> bool:
    """Reject dependency, cache, build and generated trees by any path component."""
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return True
    return any(part.lower() in EXCLUDED_PARTS for part in parts)


def python_effective_lines(path: Path, content: str) -> int:
    """Count physical Python lines containing tokens other than comments or layout."""
    meaningful: set[int] = set()
    try:
        tokens = tokenize.generate_tokens(iter(content.splitlines(keepends=True)).__next__)
        for item in tokens:
            if item.type in {
                tokenize.ENCODING, tokenize.ENDMARKER, tokenize.NEWLINE, tokenize.NL,
                tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT,
            }:
                continue
            if item.string.strip():
                meaningful.add(item.start[0])
    except (tokenize.TokenError, IndentationError, SyntaxError):
        for line_number, line in enumerate(content.splitlines(), start=1):
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                meaningful.add(line_number)
    return len(meaningful)


def strip_block_comments(content: str, suffix: str) -> str:
    """Remove HTML and C-style block comments before counting markup and scripts."""
    output = content
    if suffix == ".html":
        output = re.sub(r"<!--.*?-->", "", output, flags=re.DOTALL)
    if suffix in {".js", ".css", ".ts", ".tsx"}:
        output = re.sub(r"/\*.*?\*/", "", output, flags=re.DOTALL)
    return output


def text_effective_lines(path: Path, content: str) -> int:
    """Count non-empty source lines after removing full-line comments and markup notes."""
    normalized = strip_block_comments(content, path.suffix.lower())
    lines = 0
    for line in normalized.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if any(stripped.startswith(prefix) for prefix in COMMENT_LINE_PREFIXES):
            continue
        lines += 1
    return lines


def effective_line_count(path: Path) -> tuple[int | None, str | None]:
    """Read one source file without following directory symlinks or hiding errors."""
    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None, "not UTF-8 text"
    except OSError as error:
        return None, f"read error: {error.__class__.__name__}"
    if path.suffix.lower() == ".py":
        return python_effective_lines(path, content), None
    return text_effective_lines(path, content), None


def discover_sources(root: Path) -> list[Path]:
    """Enumerate only first-party source, test and script files under this project."""
    roots = [root / "mes_platform", root / "tests", root / "tools", root / "web"]
    found: list[Path] = []
    for start in roots:
        if not start.exists():
            continue
        for current, directories, filenames in os.walk(start, followlinks=False):
            current_path = Path(current)
            directories[:] = sorted(
                name for name in directories
                if name.lower() not in EXCLUDED_PARTS
                and not (current_path / name).is_symlink()
            )
            for filename in filenames:
                candidate = current_path / filename
                if candidate.is_symlink() or candidate.suffix.lower() not in SOURCE_SUFFIXES:
                    continue
                if excluded(candidate, root) or not is_inside(candidate, root):
                    continue
                found.append(candidate)
    return sorted(set(found), key=lambda item: item.relative_to(root).as_posix().lower())


def audit(root: Path, file_threshold: int = FILE_THRESHOLD, line_threshold: int = LINE_THRESHOLD) -> dict[str, Any]:
    """Build an exact list, count compliant files and test both configured thresholds."""
    resolved_root = root.resolve()
    entries: list[dict[str, Any]] = []
    for path in discover_sources(resolved_root):
        count, error = effective_line_count(path)
        entries.append({
            "path": path.relative_to(resolved_root).as_posix(),
            "effective_lines": count,
            "line_threshold_met": count is not None and count >= line_threshold,
            "error": error,
        })
    below = [entry for entry in entries if not entry["line_threshold_met"]]
    qualifying = [entry for entry in entries if entry["line_threshold_met"]]
    return {
        "root": str(resolved_root),
        "file_threshold": file_threshold,
        "line_threshold": line_threshold,
        "discovered_source_files": len(entries),
        "files_meeting_line_threshold": len(qualifying),
        "files_below_line_threshold": len(below),
        "file_threshold_met": len(entries) >= file_threshold,
        "all_discovered_files_meet_line_threshold": not below,
        "scale_requirement_met": len(qualifying) >= file_threshold and not below,
        "files": entries,
        "below_threshold": below,
    }


def human_report(result: dict[str, Any]) -> str:
    """Format a complete human-readable list so every audit is reviewable."""
    lines = [
        f"First-party source root: {result['root']}",
        f"Discovered files: {result['discovered_source_files']}",
        f"Files with at least {result['line_threshold']} effective lines: {result['files_meeting_line_threshold']}",
        f"Files below the line threshold: {result['files_below_line_threshold']}",
        f"Required first-party files: {result['file_threshold']}",
        f"File threshold met: {'YES' if result['file_threshold_met'] else 'NO'}",
        f"Scale requirement met: {'YES' if result['scale_requirement_met'] else 'NO'}",
        "",
        "Inventory (path | effective lines | line threshold):",
    ]
    for entry in result["files"]:
        count = "unreadable" if entry["effective_lines"] is None else str(entry["effective_lines"])
        state = "PASS" if entry["line_threshold_met"] else "BELOW"
        extra = f" | {entry['error']}" if entry["error"] else ""
        lines.append(f"{entry['path']} | {count} | {state}{extra}")
    lines.append("")
    lines.append("Files below the minimum:")
    if result["below_threshold"]:
        lines.extend(f"{entry['path']} | {entry['effective_lines']} | {entry['error'] or 'needs more effective lines'}"
                     for entry in result["below_threshold"])
    else:
        lines.append("(none)")
    return "\n".join(lines)


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Accept project root and thresholds so the report can be reproduced elsewhere."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT_DEFAULT, help="project directory to audit")
    parser.add_argument("--file-threshold", type=int, default=FILE_THRESHOLD)
    parser.add_argument("--line-threshold", type=int, default=LINE_THRESHOLD)
    parser.add_argument("--json", action="store_true", help="print all file entries as JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the inventory and return nonzero until both scale limits are proven."""
    arguments = parse_arguments(argv)
    if arguments.file_threshold < 1 or arguments.line_threshold < 1:
        raise SystemExit("Thresholds must be positive integers")
    root = arguments.root.expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"Project root does not exist: {root}")
    result = audit(root, arguments.file_threshold, arguments.line_threshold)
    if arguments.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(human_report(result))
    return 0 if result["scale_requirement_met"] else 1


if __name__ == "__main__":
    EXIT_CODE = main()
    raise SystemExit(EXIT_CODE)
