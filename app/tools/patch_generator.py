
import hashlib
import logging
import re
from pathlib import Path, PurePosixPath

from app.llm.patch_provider import generate_patch_with_fallback
from app.security.redaction import redact_secrets


logger = logging.getLogger(__name__)

HUNK_PATTERN = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?:.*)$"
)


def _resolve_allowed_files(
    source_analysis: dict,
    repository_root: Path,
) -> dict[str, Path]:
    """Build the allowlist from files actually inspected by the analyzer."""

    allowed = {}

    for frame in source_analysis.get("source_analysis", []):
        relative_path = frame.get("file")

        if not isinstance(relative_path, str):
            continue

        path = PurePosixPath(relative_path)

        if (
            path.is_absolute()
            or ".." in path.parts
            or path.suffix.lower() != ".py"
        ):
            continue

        try:
            resolved = (repository_root / Path(*path.parts)).resolve(
                strict=True
            )
            resolved.relative_to(repository_root)

        except (OSError, ValueError, RuntimeError):
            continue

        if resolved.is_file():
            allowed[path.as_posix()] = resolved

    return allowed


def _validate_unified_diff(
    diff: str,
    expected_path: str,
) -> None:
    """Validate file headers and unified-diff hunk line counts."""

    if not isinstance(diff, str) or not diff.strip():
        raise ValueError("Patch diff cannot be empty")

    if "\x00" in diff:
        raise ValueError("Patch contains a null byte")

    lines = diff.splitlines()

    if len(lines) < 3:
        raise ValueError("Patch is not a complete unified diff")

    if lines[0] != f"--- a/{expected_path}":
        raise ValueError("Invalid original file header")

    if lines[1] != f"+++ b/{expected_path}":
        raise ValueError("Invalid modified file header")

    if len(diff) > 200_000:
        raise ValueError("Patch exceeds the maximum size")

    hunk_count = 0
    old_count = 0
    new_count = 0
    has_change = False

    for line in lines[2:]:
        if line.startswith("--- ") or line.startswith("+++ "):
            raise ValueError("Multiple file patches are not allowed")

        if line.startswith("@@ "):
            if hunk_count and (
                old_count != expected_old_count
                or new_count != expected_new_count
            ):
                raise ValueError("Unified diff hunk counts do not match")

            match = HUNK_PATTERN.match(line)

            if not match:
                raise ValueError("Invalid unified diff hunk header")

            expected_old_count = (
                int(match.group(2))
                if match.group(2) is not None
                else 1
            )
            expected_new_count = (
                int(match.group(4))
                if match.group(4) is not None
                else 1
            )

            old_count = 0
            new_count = 0
            hunk_count += 1
            continue

        if not hunk_count:
            raise ValueError("Patch is missing a hunk header")

        if line.startswith("\\"):
            continue

        if line.startswith(" "):
            old_count += 1
            new_count += 1

        elif line.startswith("-"):
            old_count += 1
            has_change = True

        elif line.startswith("+"):
            new_count += 1
            has_change = True

        else:
            raise ValueError("Invalid unified diff line")

        if (
            old_count > expected_old_count
            or new_count > expected_new_count
        ):
            raise ValueError("Unified diff contains excess hunk lines")

    if not hunk_count:
        raise ValueError("Patch does not contain any hunks")

    if (
        old_count != expected_old_count
        or new_count != expected_new_count
    ):
        raise ValueError("Unified diff hunk counts do not match")

    if not has_change:
        raise ValueError("Patch does not contain any changes")


def _validate_proposal(
    proposal: dict,
    allowed_files: dict[str, Path],
) -> dict:
    """Validate all proposed changes against the inspected-file allowlist."""

    if not isinstance(proposal, dict):
        raise ValueError("Patch proposal must be an object")

    for field in ("summary", "root_cause"):
        if not isinstance(proposal.get(field), str) or not proposal[field].strip():
            raise ValueError(f"Invalid proposal field: {field}")

    confidence = proposal.get("confidence")

    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not 0 <= confidence <= 1
    ):
        raise ValueError("Invalid patch confidence")

    patches = proposal.get("patches")

    if not isinstance(patches, list):
        raise ValueError("Patches must be a list")

    if len(patches) > 10:
        raise ValueError("Too many files in a single patch proposal")

    seen_paths = set()
    validated_patches = []

    for patch in patches:
        if not isinstance(patch, dict):
            raise ValueError("Each patch must be an object")

        file_path = patch.get("file_path")

        if not isinstance(file_path, str):
            raise ValueError("Patch file path must be a string")

        path = PurePosixPath(file_path)

        if (
            path.is_absolute()
            or ".." in path.parts
            or "\\" in file_path
            or path.suffix.lower() != ".py"
            or path.as_posix() != file_path
        ):
            raise ValueError("Unsafe patch file path")

        if file_path not in allowed_files:
            raise ValueError(
                f"Patch targets a file not inspected by Rootly: {file_path}"
            )

        if file_path in seen_paths:
            raise ValueError("Duplicate file patches are not allowed")

        seen_paths.add(file_path)

        diff = patch.get("diff")
        explanation = patch.get("explanation")

        if not isinstance(explanation, str) or not explanation.strip():
            raise ValueError("Patch explanation cannot be empty")

        _validate_unified_diff(diff, file_path)

        source_path = allowed_files[file_path]

        source_bytes = source_path.read_bytes()

        validated_patches.append(
            {
                "file_path": file_path,
                "diff": diff,
                "explanation": explanation,
                "source_sha256": hashlib.sha256(
                    source_bytes
                ).hexdigest(),
                "status": "proposed",
            }
        )

    tests_to_run = proposal.get("tests_to_run")
    limitations = proposal.get("limitations")

    if not isinstance(tests_to_run, list) or not all(
        isinstance(item, str) for item in tests_to_run
    ):
        raise ValueError("Invalid suggested test commands")

    if not isinstance(limitations, list) or not all(
        isinstance(item, str) for item in limitations
    ):
        raise ValueError("Invalid limitations")

    return {
        "summary": proposal["summary"],
        "root_cause": proposal["root_cause"],
        "confidence": float(confidence),
        "patches": validated_patches,
        "tests_to_run": tests_to_run,
        "limitations": limitations,
    }


def generate_patch_proposal(
    evidence: dict,
    assessment: dict,
    repository_root: str | Path,
) -> dict:
    """
    Generate and validate a patch proposal.

    This function never writes to, overwrites or executes source files.
    """

    if not isinstance(evidence, dict):
        raise TypeError("Evidence must be a dictionary")

    if not isinstance(assessment, dict):
        raise TypeError("Assessment must be a dictionary")

    root = Path(repository_root).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("Repository root must be a directory")

    source_analysis = evidence.get("source_analysis")

    if not isinstance(source_analysis, dict):
        raise ValueError("Source analysis is required")

    if source_analysis.get("status") == "unavailable":
        raise ValueError("Source analysis is unavailable")

    if not source_analysis.get("source_analysis"):
        raise ValueError("No inspected source files are available for patching")

    allowed_files = _resolve_allowed_files(
        source_analysis,
        root,
    )

    if not allowed_files:
        raise ValueError("No eligible Python source files were inspected")

    safe_evidence = redact_secrets(evidence)
    safe_assessment = redact_secrets(assessment)

    proposal, provider_info = generate_patch_with_fallback(
        safe_evidence,
        safe_assessment,
    )

    validated = _validate_proposal(
        proposal,
        allowed_files,
    )

    return {
        "status": "proposal_generated",
        "provider": provider_info,
        "summary": validated["summary"],
        "root_cause": validated["root_cause"],
        "confidence": validated["confidence"],
        "patches": validated["patches"],
        "tests_to_run": validated["tests_to_run"],
        "limitations": validated["limitations"],
        "safety": {
            "source_files_modified": False,
            "commands_executed": False,
            "patch_applied": False,
            "human_approval_required": True,
        },
    }
