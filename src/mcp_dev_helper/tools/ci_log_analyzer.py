from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


Status = Literal["failed", "passed", "unknown"]


@dataclass
class MainError:
    message: str
    first_seen_line: int
    context_snippet: str


@dataclass
class FailedTest:
    name: str
    file: str | None
    line: int | None


def _detect_status(lines: list[str]) -> Status:
    lower_lines = [l.lower() for l in lines]
    has_error = any(
        ("traceback (most recent call last)" in l)
        or ("error" in l and "0 error" not in l)
        or "fail" in l
        or "failed" in l
        or "exit code" in l
        or "exit status" in l
        for l in lower_lines
    )

    has_success = any(
        ("build success" in l)
        or ("finished: success" in l)
        or ("all tests passed" in l)
        or ("tests passed" in l)
        for l in lower_lines
    )

    if has_error:
        return "failed"
    if has_success and not has_error:
        return "passed"
    return "unknown"


def _extract_stack_traces(lines: list[str]) -> list[MainError]:
    errors: list[MainError] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        if "Traceback (most recent call last)" in line:
            start = i
            j = i + 1
            while j < n and lines[j].strip():
                j += 1
            block = lines[start:j]
            message_line = block[-1].strip() if block else line.strip()
            context_start = max(0, start - 3)
            context_end = min(n, j + 3)
            context = "\n".join(lines[context_start:context_end]).strip()
            errors.append(
                MainError(
                    message=message_line,
                    first_seen_line=start + 1,
                    context_snippet=context,
                )
            )
            i = j
        else:
            i += 1

    return errors


def _extract_generic_errors(lines: list[str], limit: int = 5) -> list[MainError]:
    errors: list[MainError] = []
    seen_messages: set[str] = set()

    for idx, line in enumerate(lines):
        lower = line.lower()
        if (
            "error" in lower
            or "failed" in lower
            or lower.startswith("e   ")
            or "assertionerror" in lower
        ):
            message = line.strip()
            if not message or message in seen_messages:
                continue
            seen_messages.add(message)
            start = max(0, idx - 3)
            end = min(len(lines), idx + 4)
            context = "\n".join(lines[start:end]).strip()
            errors.append(
                MainError(
                    message=message,
                    first_seen_line=idx + 1,
                    context_snippet=context,
                )
            )
            if len(errors) >= limit:
                break

    return errors


def _extract_failed_tests(lines: list[str]) -> list[FailedTest]:
    """
    Extract failed tests from common test runner formats (pytest, jest-like).
    """
    import re

    failed_tests: list[FailedTest] = []

    # pytest: FAILED tests/test_foo.py::test_bar - AssertionError: ...
    pytest_re = re.compile(
        r"^FAILED\s+([^\s:]+)::([^\s]+)(?:\s+-\s+(.*))?", re.IGNORECASE
    )

    # Generic: Test xyz FAILED
    generic_re = re.compile(r"^(test[^\s]*)\s+FAILED", re.IGNORECASE)

    for idx, line in enumerate(lines):
        m = pytest_re.search(line)
        if m:
            file_path, test_name, _msg = m.groups()
            failed_tests.append(
                FailedTest(
                    name=test_name,
                    file=file_path,
                    line=None,
                )
            )
            continue

        m2 = generic_re.search(line)
        if m2:
            failed_tests.append(
                FailedTest(
                    name=m2.group(1),
                    file=None,
                    line=idx + 1,
                )
            )

    return failed_tests


def analyze_ci_log(log_text: str, ci_flavor: str | None = None) -> dict:
    """
    Analyze CI log text and extract likely failure reasons and basic metrics.
    """
    if not log_text:
        return {
            "status": "unknown",
            "main_errors": [],
            "failed_tests": [],
            "metrics": {"total_lines": 0},
            "summary": "Empty log provided.",
        }

    lines = log_text.splitlines()
    status = _detect_status(lines)

    stack_errors = _extract_stack_traces(lines)
    generic_errors = _extract_generic_errors(lines)

    main_errors = stack_errors or generic_errors

    failed_tests = _extract_failed_tests(lines)

    total_lines = len(lines)
    error_lines = sum(1 for l in lines if "ERROR" in l or "Error" in l)
    warning_lines = sum(1 for l in lines if "WARN" in l or "warning" in l.lower())
    failed_markers = sum(1 for l in lines if "FAIL" in l or "FAILED" in l)

    result = {
        "status": status,
        "ci_flavor": ci_flavor or "auto",
        "main_errors": [
            {
                "message": e.message,
                "first_seen_line": e.first_seen_line,
                "context_snippet": e.context_snippet,
            }
            for e in main_errors
        ],
        "failed_tests": [
            {
                "name": t.name,
                "file": t.file,
                "line": t.line,
            }
            for t in failed_tests
        ],
        "metrics": {
            "total_lines": total_lines,
            "error_lines": error_lines,
            "warning_lines": warning_lines,
            "failed_markers": failed_markers,
        },
    }

    if status == "failed":
        if main_errors:
            headline = f"Detected {len(main_errors)} main error(s); first: {main_errors[0].message}"
        elif failed_tests:
            headline = f"Detected {len(failed_tests)} failed test(s); first: {failed_tests[0].name}"
        else:
            headline = "CI log indicates failure, but no specific error lines were confidently extracted."
    elif status == "passed":
        headline = "CI log appears successful; no blocking errors detected."
    else:
        headline = "CI log status is unclear; no strong success or failure markers found."

    result["summary"] = headline
    return result

