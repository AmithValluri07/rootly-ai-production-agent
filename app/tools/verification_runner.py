
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path, PurePosixPath


DEFAULT_IMAGE = "rootly-verification:latest"
DEFAULT_TIMEOUT_SECONDS = 300
BUILD_TIMEOUT_SECONDS = 1200

EXCLUDED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    "node_modules",
    "data",
    "logs",
}

EXCLUDED_FILES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
}

FIXED_TEST_COMMAND = (
    "python",
    "-m",
    "pytest",
    "-q",
    "tests",
    "demo_order_service/regression_checks.py",
)

def _validate_timeout(timeout_seconds):
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not 30 <= timeout_seconds <= 1800
    ):
        raise ValueError(
            "Verification timeout must be between 30 and 1800 seconds"
        )

    return int(timeout_seconds)


def _safe_relative_python_path(file_path):
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError("Invalid staged file path")

    if "\\" in file_path:
        raise ValueError("Backslashes are not allowed in staged paths")

    relative = PurePosixPath(file_path)

    if (
        relative.is_absolute()
        or not relative.parts
        or ".." in relative.parts
        or "." in relative.parts
        or relative.suffix != ".py"
        or relative.as_posix() != file_path
    ):
        raise ValueError("Unsafe staged Python file path")

    return relative


def _validate_workspace(proposal):
    if proposal.get("review_status") != "approved":
        raise ValueError("Only approved proposals can be verified")

    if proposal.get("staging_status") != "staged":
        raise ValueError("Proposal must be staged before verification")

    workspace_value = proposal.get("workspace_path")

    if not isinstance(workspace_value, str) or not workspace_value:
        raise ValueError("Staged workspace path is missing")

    workspace = Path(workspace_value)

    if workspace.is_symlink():
        raise ValueError("Staged workspace cannot be a symbolic link")

    workspace = workspace.resolve(strict=True)

    if not workspace.is_dir():
        raise ValueError("Staged workspace is not a directory")

    staged_files = proposal.get("staged_files")

    if not isinstance(staged_files, list) or not staged_files:
        raise ValueError("Staged file list is missing")

    validated_files = []
    seen = set()

    for file_path in staged_files:
        relative = _safe_relative_python_path(file_path)

        if relative.as_posix() in seen:
            raise ValueError("Duplicate staged file path")

        seen.add(relative.as_posix())

        current = workspace

        for part in relative.parts:
            current = current / part

            if current.is_symlink():
                raise ValueError("Symbolic links are not allowed")

        resolved = current.resolve(strict=True)

        if not resolved.is_relative_to(workspace):
            raise ValueError("Staged file escapes its workspace")

        if not resolved.is_file():
            raise ValueError("Staged path is not a regular file")

        validated_files.append((relative, resolved))

    return workspace, validated_files


def _copy_repository(repository_root, destination):
    def ignore_entries(directory, names):
        ignored = set()

        for name in names:
            path = Path(directory) / name

            if name in EXCLUDED_DIRECTORIES:
                ignored.add(name)
                continue

            if name in EXCLUDED_FILES or name.startswith(".env."):
                ignored.add(name)
                continue

            if path.is_symlink():
                ignored.add(name)

        return ignored

    shutil.copytree(
        repository_root,
        destination,
        dirs_exist_ok=True,
        ignore=ignore_entries,
    )


def _overlay_staged_files(destination, validated_files):
    destination = Path(destination).resolve(strict=True)

    for relative, staged_source in validated_files:
        target = destination.joinpath(*relative.parts)

        current = destination

        for part in relative.parts[:-1]:
            current = current / part

            if current.is_symlink():
                raise ValueError(
                    "Repository contains a symlink in a staged path"
                )

        target.parent.mkdir(parents=True, exist_ok=True)

        if target.is_symlink():
            raise ValueError(
                "Cannot overwrite a symbolic link in the repository copy"
            )

        resolved_parent = target.parent.resolve(strict=True)

        if not resolved_parent.is_relative_to(destination):
            raise ValueError("Staged destination escapes repository copy")

        shutil.copy2(staged_source, target)


def _ensure_docker_image(repository_root, image_name):
    dockerfile = repository_root / "Dockerfile.verification"
    requirements = repository_root / "requirements-verification.txt"

    if not dockerfile.is_file():
        raise RuntimeError(
            "Dockerfile.verification is missing from the repository"
        )

    if not requirements.is_file():
        raise RuntimeError(
            "requirements-verification.txt is missing from the repository"
        )

    inspect_result = subprocess.run(
        ["docker", "image", "inspect", image_name],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )

    if inspect_result.returncode == 0:
        return

    build_command = [
        "docker",
        "build",
        "--pull=false",
        "-f",
        str(dockerfile),
        "-t",
        image_name,
        str(repository_root),
    ]

    try:
        build_result = subprocess.run(
            build_command,
            capture_output=True,
            text=True,
            check=False,
            timeout=BUILD_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "Docker verification image build timed out"
        ) from exc

    if build_result.returncode != 0:
        details = (
            build_result.stderr or build_result.stdout or ""
        )[-4000:]

        raise RuntimeError(
            "Docker verification image build failed: " + details
        )


def run_patch_verification(
    proposal,
    repository_root,
    timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
    image_name=DEFAULT_IMAGE,
):
    """
    Verify an approved, staged patch in a disposable Docker container.

    The original repository and staged workspace are never modified.
    Only the fixed pytest command is executed.
    """
    timeout_seconds = _validate_timeout(timeout_seconds)

    if not isinstance(proposal, dict):
        raise ValueError("Proposal must be a dictionary")

    workspace, validated_files = _validate_workspace(proposal)

    repository_root = Path(repository_root).resolve(strict=True)

    if not repository_root.is_dir():
        raise ValueError("Repository root is not a directory")

    _ensure_docker_image(repository_root, image_name)

    container_name = f"rootly-verify-{uuid.uuid4().hex[:12]}"
    start_time = time.monotonic()

    with tempfile.TemporaryDirectory(
        prefix="rootly-verification-"
    ) as temporary_directory:

        verification_copy = Path(temporary_directory) / "repository"

        _copy_repository(repository_root, verification_copy)

        _overlay_staged_files(
            verification_copy,
            validated_files,
        )

        docker_command = [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--network",
            "none",
            "--memory",
            "2g",
            "--memory-swap",
            "2g",
            "--cpus",
            "2",
            "--pids-limit",
            "128",
            "--read-only",
            "--user",
            "65532:65532",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=512m,mode=1777",
            "--mount",
            (
                "type=bind,"
                f"source={verification_copy},"
                "target=/workspace,"
                "readonly"
            ),
            "--workdir",
            "/workspace",
            "--env",
            "HOME=/tmp",
            "--env",
            "TMPDIR=/tmp",
            "--env",
            "PYTHONDONTWRITEBYTECODE=1",
            "--env",
            "PYTEST_ADDOPTS=-p no:cacheprovider",
            image_name,
            *FIXED_TEST_COMMAND,
        ]

        try:
            result = subprocess.run(
                docker_command,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_seconds,
            )

            duration = time.monotonic() - start_time

            output = (
                (result.stdout or "")
                + "\n"
                + (result.stderr or "")
            )[-12000:]

            if result.returncode == 0:
                status = "passed"
                summary = "All verification tests passed."
            else:
                status = "failed"
                summary = (
                    "Verification tests failed with exit code "
                    f"{result.returncode}."
                )

            return {
                "status": status,
                "summary": summary,
                "output": output,
                "duration_seconds": round(duration, 3),
                "return_code": result.returncode,
                "command": list(FIXED_TEST_COMMAND),
                "container_isolated": True,
                "network_disabled": True,
            }

        except subprocess.TimeoutExpired as exc:
            duration = time.monotonic() - start_time

            stdout = exc.stdout or ""
            stderr = exc.stderr or ""

            if isinstance(stdout, bytes):
                stdout = stdout.decode("utf-8", errors="replace")

            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", errors="replace")

            partial_output = stdout + "\n" + stderr

            return {
                "status": "timed_out",
                "summary": (
                    "Verification exceeded the configured timeout "
                    f"of {timeout_seconds} seconds."
                ),
                "output": partial_output[-12000:],
                "duration_seconds": round(duration, 3),
                "return_code": None,
                "command": list(FIXED_TEST_COMMAND),
                "container_isolated": True,
                "network_disabled": True,
            }

        except FileNotFoundError as exc:
            raise RuntimeError(
                "Docker executable was not found"
            ) from exc

        finally:
            try:
                subprocess.run(
                    [
                        "docker",
                        "rm",
                        "-f",
                        container_name,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
            except (subprocess.TimeoutExpired, FileNotFoundError):
                # Cleanup is best-effort. Do not hide the verification result.
                pass
