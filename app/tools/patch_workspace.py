import hashlib
import hmac
import re
import shutil
import stat
import tempfile

from pathlib import Path, PurePosixPath

from app.tools.patch_generator import _validate_unified_diff


HUNK_PATTERN = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?:.*)$"
)

WORKSPACE_PREFIX = "rootly-patch-"


def _safe_source_path(repository_root: Path, file_path: str) -> Path:
    if not isinstance(file_path, str) or not file_path:
        raise ValueError("Invalid patch file path")

    relative = PurePosixPath(file_path)

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or "\\" in file_path
        or relative.as_posix() != file_path
        or relative.suffix.lower() != ".py"
    ):
        raise ValueError("Unsafe patch file path")

    source = repository_root.joinpath(*relative.parts)

    # Reject symlinks in any component, even if they point inside the repo.
    current = repository_root

    for part in relative.parts:
        current = current / part

        if current.is_symlink():
            raise ValueError("Symbolic links are not allowed in patch paths")

    resolved = source.resolve(strict=True)

    try:
        resolved.relative_to(repository_root)
    except ValueError as exc:
        raise ValueError("Patch path escapes repository root") from exc

    if not resolved.is_file():
        raise ValueError("Patch target is not a regular file")

    return resolved


def _apply_unified_diff(
    original_text: str,
    diff: str,
    expected_path: str,
) -> str:
    """Apply a validated unified diff to in-memory text."""

    _validate_unified_diff(diff, expected_path)

    original_lines = original_text.splitlines()
    diff_lines = diff.splitlines()

    output_lines = original_lines[:]
    offset = 0
    index = 2

    while index < len(diff_lines):
        header = diff_lines[index]
        match = HUNK_PATTERN.match(header)

        if not match:
            raise ValueError("Invalid unified diff hunk header")

        old_start = int(match.group(1))
        old_count = int(match.group(2)) if match.group(2) else 1

        position = old_start if old_count == 0 else old_start - 1
        position += offset

        if position < 0 or position > len(output_lines):
            raise ValueError("Patch hunk position is outside the source file")

        index += 1

        old_segment = []
        new_segment = []

        while index < len(diff_lines):
            line = diff_lines[index]

            if line.startswith("@@ "):
                break

            if line.startswith("\\"):
                index += 1
                continue

            if not line:
                raise ValueError("Invalid empty unified diff line")

            prefix = line[0]
            content = line[1:]

            if prefix == " ":
                old_segment.append(content)
                new_segment.append(content)
            elif prefix == "-":
                old_segment.append(content)
            elif prefix == "+":
                new_segment.append(content)
            else:
                raise ValueError("Invalid unified diff line")

            index += 1

        if output_lines[position:position + len(old_segment)] != old_segment:
            raise ValueError(
                "Patch context does not match the current source file"
            )

        output_lines[position:position + len(old_segment)] = new_segment

        offset += len(new_segment) - len(old_segment)

    had_trailing_newline = original_text.endswith(("\n", "\r"))

    result = "\n".join(output_lines)

    if had_trailing_newline:
        result += "\n"

    return result


def stage_approved_patch_proposal(
    proposal: dict,
    repository_root: str | Path,
    workspace_parent: str | Path | None = None,
) -> dict:
    """
    Verify and stage an approved patch in a new temporary workspace.

    The original repository is never modified.
    No commands or tests are executed.
    """

    if not isinstance(proposal, dict):
        raise ValueError("Proposal must be an object")

    if proposal.get("review_status") != "approved":
        raise ValueError("Only approved proposals can be staged")

    patches = proposal.get("patches")

    if not isinstance(patches, list) or not patches:
        raise ValueError("Proposal contains no patches")

    root = Path(repository_root).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("Repository root must be a directory")

    # Validate every source and hash before creating the workspace.
    validated = []
    seen_paths = set()

    for patch in patches:
        if not isinstance(patch, dict):
            raise ValueError("Invalid patch entry")

        file_path = patch.get("file_path")

        if file_path in seen_paths:
            raise ValueError("Duplicate file patches are not allowed")

        seen_paths.add(file_path)

        source = _safe_source_path(root, file_path)

        expected_hash = patch.get("source_sha256")

        if (
            not isinstance(expected_hash, str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash)
        ):
            raise ValueError("Invalid source SHA-256 hash")

        source_bytes = source.read_bytes()
        actual_hash = hashlib.sha256(source_bytes).hexdigest()

        if not hmac.compare_digest(
            actual_hash.lower(),
            expected_hash.lower(),
        ):
            raise ValueError(
                f"Stale patch: source file changed since proposal generation: "
                f"{file_path}"
            )

        try:
            original_text = source_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Patch target is not valid UTF-8: {file_path}"
            ) from exc

        updated_text = _apply_unified_diff(
            original_text,
            patch.get("diff"),
            file_path,
        )

        validated.append(
            {
                "file_path": file_path,
                "source": source,
                "updated_text": updated_text,
            }
        )

    parent = None

    if workspace_parent is not None:
        parent = Path(workspace_parent).resolve(strict=True)

        if not parent.is_dir():
            raise NotADirectoryError(
                "Workspace parent must be a directory"
            )

    workspace = Path(
        tempfile.mkdtemp(
            prefix=WORKSPACE_PREFIX,
            dir=parent,
        )
    )

    try:
        staged_files = []

        for item in validated:
            relative = PurePosixPath(item["file_path"])
            destination = workspace.joinpath(*relative.parts)

            destination.parent.mkdir(parents=True, exist_ok=True)

            destination.write_text(
                item["updated_text"],
                encoding="utf-8",
                newline="\n",
            )

            original_mode = stat.S_IMODE(
                item["source"].stat().st_mode
            )
            destination.chmod(original_mode)

            staged_files.append(item["file_path"])

        return {
            "status": "staged",
            "workspace_path": str(workspace),
            "staged_files": staged_files,
            "safety": {
                "original_repository_modified": False,
                "workspace_files_modified": True,
                "commands_executed": False,
                "tests_executed": False,
            },
        }

    except Exception:
        shutil.rmtree(workspace, ignore_errors=True)
        raise


def cleanup_patch_workspace(workspace_path: str | Path) -> None:
    """Remove only a Rootly-created temporary patch workspace."""

    workspace = Path(workspace_path).resolve(strict=True)

    if (
        not workspace.is_dir()
        or workspace.is_symlink()
        or not workspace.name.startswith(WORKSPACE_PREFIX)
    ):
        raise ValueError("Refusing to remove an unrecognized workspace")

    shutil.rmtree(workspace)