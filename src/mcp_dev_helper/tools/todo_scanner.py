from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Iterable, Literal


TECH_DEBT_MARKERS: tuple[str, ...] = ("TODO", "FIXME", "XXX", "BUG", "HACK")

HIGH_PRIORITY_KEYWORDS: tuple[str, ...] = (
    "security",
    "xss",
    "sql injection",
    "leak",
    "crash",
    "data loss",
    "critical",
    "prod",
    "production",
    "password",
    "secret",
    "token",
)

MEDIUM_PRIORITY_KEYWORDS: tuple[str, ...] = (
    "slow",
    "optimize",
    "optimise",
    "performance",
    "perf",
    "refactor",
    "tech debt",
    "technical debt",
    "legacy",
    "cleanup",
)

TEXT_FILE_EXTENSIONS: tuple[str, ...] = (
    ".py",
    ".pyw",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".java",
    ".go",
    ".cs",
    ".php",
    ".rb",
    ".rs",
    ".cpp",
    ".cc",
    ".c",
    ".h",
    ".hpp",
    ".kt",
    ".kts",
    ".scala",
    ".swift",
    ".m",
    ".mm",
    ".gradle",
    ".gradle.kts",
    ".md",
    ".rst",
    ".txt",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".json",
)

Priority = Literal["high", "medium", "low"]


@dataclass
class TechDebtItem:
    file: str
    line: int
    kind: str
    priority: Priority
    text: str


def _is_candidate_file(path: Path) -> bool:
    if not path.is_file():
        return False
    suffix = path.suffix.lower()
    if suffix in TEXT_FILE_EXTENSIONS:
        return True
    # Also allow extensionless files that are likely text (e.g. scripts, READMEs)
    return suffix == ""


def _iter_files(
    root: Path,
    include_glob: str | None,
    exclude_glob: str | None,
    max_files: int | None,
) -> Iterable[Path]:
    count = 0
    for path in root.rglob("*"):
        if not _is_candidate_file(path):
            continue
        rel = path.relative_to(root).as_posix()
        if include_glob and not fnmatch(rel, include_glob):
            continue
        if exclude_glob and fnmatch(rel, exclude_glob):
            continue
        yield path
        count += 1
        if max_files is not None and count >= max_files:
            break


def _detect_priority(kind: str, line_text: str) -> Priority:
    lower = line_text.lower()

    for kw in HIGH_PRIORITY_KEYWORDS:
        if kw in lower:
            return "high"

    for kw in MEDIUM_PRIORITY_KEYWORDS:
        if kw in lower:
            return "medium"

    if kind.upper() == "BUG":
        return "medium"

    return "low"


def _extract_marker(line: str) -> tuple[str | None, str]:
    for marker in TECH_DEBT_MARKERS:
        idx = line.find(marker)
        if idx != -1:
            after = line[idx + len(marker) :]
            # remove common separators after marker
            after = after.lstrip(" :;-#/\t")
            return marker, after.strip()
    return None, line.strip()


def scan_tech_debt(
    root_path: str = ".",
    include_glob: str | None = None,
    exclude_glob: str | None = None,
    max_files: int | None = 1000,
    max_items: int | None = 500,
) -> dict:
    """
    Scan repository for TODO/FIXME and similar markers and aggregate simple stats.
    """
    root = Path(root_path).resolve()

    items: list[TechDebtItem] = []
    scanned_files = 0
    skipped_files = 0
    max_files_reached = False

    for file_path in _iter_files(root, include_glob, exclude_glob, max_files):
        scanned_files += 1
        rel_display = str(file_path.relative_to(root))

        try:
            with file_path.open("r", encoding="utf-8", errors="ignore") as f:
                for idx, raw_line in enumerate(f, start=1):
                    if not any(marker in raw_line for marker in TECH_DEBT_MARKERS):
                        continue
                    kind, text = _extract_marker(raw_line)
                    if kind is None:
                        # Should not normally happen, but keep a safe default
                        kind = "TODO"
                    priority = _detect_priority(kind, raw_line)
                    items.append(
                        TechDebtItem(
                            file=rel_display,
                            line=idx,
                            kind=kind,
                            priority=priority,
                            text=text,
                        )
                    )
                    if max_items is not None and len(items) >= max_items:
                        break
        except OSError:
            skipped_files += 1
            continue

        if max_items is not None and len(items) >= max_items:
            break

    if max_files is not None and scanned_files >= max_files:
        max_files_reached = True

    by_priority = {"high": 0, "medium": 0, "low": 0}
    per_file: dict[str, int] = {}

    for item in items:
        by_priority[item.priority] += 1
        per_file[item.file] = per_file.get(item.file, 0) + 1

    top_files = sorted(
        ({"file": f, "count": c} for f, c in per_file.items()),
        key=lambda x: x["count"],
        reverse=True,
    )[:10]

    result = {
        "summary": {
            "total_items": len(items),
            "by_priority": by_priority,
            "scanned_files": scanned_files,
            "skipped_files": skipped_files,
            "max_files_reached": max_files_reached,
            "root_path": str(root),
        },
        "top_files": top_files,
        "items": [
            {
                "file": i.file,
                "line": i.line,
                "kind": i.kind,
                "priority": i.priority,
                "text": i.text,
            }
            for i in items
        ],
    }

    return result

