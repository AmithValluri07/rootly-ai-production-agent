
import ast
import re
from pathlib import Path


MAX_SOURCE_FILE_SIZE = 1_000_000
DEFAULT_CONTEXT_LINES = 8

TRACEBACK_PATTERN = re.compile(
    r'File "(?P<file>.+?)",\s+line\s+(?P<line>\d+)'
    r'(?:,\s+in\s+(?P<function>.+))?'
)


def parse_stack_trace(raw_logs: str) -> list[dict]:
    """Extract Python traceback frames from raw application logs."""

    frames = []

    for match in TRACEBACK_PATTERN.finditer(raw_logs):
        frames.append(
            {
                "file": match.group("file"),
                "line": int(match.group("line")),
                "function": match.group("function") or "<module>",
            }
        )

    return frames


def _resolve_source_path(
    file_path: str,
    repository_root: Path,
) -> Path | None:
    """Resolve a traceback path and reject paths outside the repository."""

    candidate = Path(file_path)

    if not candidate.is_absolute():
        candidate = repository_root / candidate

    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(repository_root)
    except (OSError, ValueError, RuntimeError):
        return None

    if not resolved.is_file() or resolved.suffix.lower() != ".py":
        return None

    return resolved


def _find_enclosing_scope(
    source: str,
    target_line: int,
) -> dict | None:
    """Find the smallest function or class containing a source line."""

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    matches = []

    for node in ast.walk(tree):
        if not isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
            ),
        ):
            continue

        start = node.lineno
        end = getattr(node, "end_lineno", start)

        if start <= target_line <= end:
            matches.append(
                {
                    "name": node.name,
                    "type": (
                        "class"
                        if isinstance(node, ast.ClassDef)
                        else "function"
                    ),
                    "start_line": start,
                    "end_line": end,
                    "span": end - start,
                }
            )

    if not matches:
        return None

    return min(matches, key=lambda item: item["span"])


def _extract_context(
    source_lines: list[str],
    target_line: int,
    context_lines: int,
) -> dict:
    """Return numbered source lines around the failing line."""

    total_lines = len(source_lines)

    start = max(1, target_line - context_lines)
    end = min(total_lines, target_line + context_lines)

    excerpt = []

    for line_number in range(start, end + 1):
        excerpt.append(
            {
                "line": line_number,
                "code": source_lines[line_number - 1],
                "is_error_line": line_number == target_line,
            }
        )

    return {
        "start_line": start,
        "end_line": end,
        "lines": excerpt,
    }


def analyze_source_code(
    raw_logs: str,
    repository_root: str | Path,
    context_lines: int = DEFAULT_CONTEXT_LINES,
) -> dict:
    """
    Inspect source files referenced by Python stack traces.

    Only Python files located inside repository_root are inspected.
    This function reads source code but never modifies or executes it.
    """

    if not isinstance(raw_logs, str):
        raise TypeError("raw_logs must be a string")

    if not isinstance(context_lines, int) or isinstance(context_lines, bool):
        raise TypeError("context_lines must be an integer")

    if not 0 <= context_lines <= 50:
        raise ValueError("context_lines must be between 0 and 50")

    root = Path(repository_root).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("Repository root must be a directory")

    frames = parse_stack_trace(raw_logs)

    analyzed_frames = []
    skipped_frames = []

    for frame in frames:
        source_path = _resolve_source_path(
            frame["file"],
            root,
        )

        if source_path is None:
            skipped_frames.append(
                {
                    **frame,
                    "reason": "Path is outside the repository or not a Python file",
                }
            )
            continue

        try:
            if source_path.stat().st_size > MAX_SOURCE_FILE_SIZE:
                skipped_frames.append(
                    {
                        **frame,
                        "reason": "Source file exceeds the size limit",
                    }
                )
                continue

            source = source_path.read_text(encoding="utf-8")
            source_lines = source.splitlines()

        except (OSError, UnicodeError):
            skipped_frames.append(
                {
                    **frame,
                    "reason": "Source file could not be read",
                }
            )
            continue

        if not 1 <= frame["line"] <= len(source_lines):
            skipped_frames.append(
                {
                    **frame,
                    "reason": "Traceback line number is outside the source file",
                }
            )
            continue

        relative_path = source_path.relative_to(root).as_posix()

        analyzed_frames.append(
            {
                "file": relative_path,
                "line": frame["line"],
                "reported_function": frame["function"],
                "enclosing_scope": _find_enclosing_scope(
                    source,
                    frame["line"],
                ),
                "code_context": _extract_context(
                    source_lines,
                    frame["line"],
                    context_lines,
                ),
            }
        )

    return {
        "repository": root.name,
        "frames_found": len(frames),
        "frames_analyzed": len(analyzed_frames),
        "frames_skipped": len(skipped_frames),
        "source_analysis": analyzed_frames,
        "skipped_frames": skipped_frames,
    }
