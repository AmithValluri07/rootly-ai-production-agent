
import re


def analyze_logs(raw_logs: str) -> dict:
    """Extract structured evidence from application error logs."""

    logs = raw_logs.strip()
    lines = [line.strip() for line in logs.splitlines() if line.strip()]

    patterns = [
        (
            "database_connectivity",
            r"connection refused|connection timed out|database.*timeout|could not connect",
            "Database connectivity failure",
            "Check database availability, connection settings and network access.",
        ),
        (
            "missing_dependency",
            r"ModuleNotFoundError|ImportError|No module named",
            "Missing Python dependency or import",
            "Check installed packages, dependency versions and import paths.",
        ),
        (
            "authentication",
            r"Unauthorized|Authentication failed|Invalid credentials|HTTP.?401|HTTP.?403",
            "Authentication or authorization failure",
            "Check authentication configuration, token validity and permissions.",
        ),
        (
            "resource_exhaustion",
            r"MemoryError|out of memory|Too many open files|resource exhausted",
            "Resource exhaustion",
            "Inspect memory usage, file handles and resource limits.",
        ),
        (
            "application_runtime",
            r"KeyError|TypeError|AttributeError|ValueError|IndexError",
            "Application runtime exception",
            "Inspect the failing function, input data and variable types.",
        ),
        (
            "upstream_service",
            r"HTTP.?500|HTTP.?502|HTTP.?503|HTTP.?504|Internal Server Error|Bad Gateway",
            "HTTP service or upstream failure",
            "Inspect service health, upstream dependencies and response logs.",
        ),
    ]

    category = "unknown"
    summary = "Unclassified application error"
    next_check = "Inspect the complete logs and reproduce the failure."

    for key, pattern, description, recommendation in patterns:
        if re.search(pattern, logs, re.IGNORECASE):
            category = key
            summary = description
            next_check = recommendation
            break

    frames = []

    for line in lines:
        if re.search(r'File ".*", line \d+', line):
            frames.append(line)

    error_line = next(
        (
            line for line in reversed(lines)
            if re.search(
                r"Error|Exception|Failed|Timeout|Refused",
                line,
                re.IGNORECASE,
            )
        ),
        lines[-1] if lines else "No error details supplied",
    )

    return {
        "category": category,
        "summary": summary,
        "error_line": error_line,
        "stack_frames": frames[-10:],
        "evidence_count": len(frames) + 1,
        "next_check": next_check,
    }
