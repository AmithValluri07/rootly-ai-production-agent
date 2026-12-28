
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.tools import verification_runner as runner


def create_workspace(tmp_path):
    workspace = tmp_path / "staged"
    workspace.mkdir()

    staged_file = workspace / "app" / "example.py"
    staged_file.parent.mkdir()
    staged_file.write_text("def example():\n    return True\n")

    proposal = {
        "review_status": "approved",
        "staging_status": "staged",
        "workspace_path": str(workspace),
        "staged_files": ["app/example.py"],
    }

    return workspace, staged_file, proposal


def test_validate_timeout_accepts_valid_values():
    assert runner._validate_timeout(30) == 30
    assert runner._validate_timeout(300) == 300
    assert runner._validate_timeout(1800) == 1800


@pytest.mark.parametrize("value", [True, False, 29, 1801, "300", None, 1.5])
def test_validate_timeout_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        runner._validate_timeout(value)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "../secret.py",
        "/absolute.py",
        "app/../secret.py",
        "app/file.txt",
        "app\\example.py",
        "./app/example.py",
        "app//example.py",
    ],
)
def test_safe_relative_python_path_rejects_unsafe_paths(path):
    with pytest.raises(ValueError):
        runner._safe_relative_python_path(path)


def test_safe_relative_python_path_accepts_python_file():
    result = runner._safe_relative_python_path("app/example.py")
    assert result.as_posix() == "app/example.py"


def test_validate_workspace_accepts_approved_staged_proposal(tmp_path):
    workspace, staged_file, proposal = create_workspace(tmp_path)

    resolved_workspace, validated_files = runner._validate_workspace(
        proposal
    )

    assert resolved_workspace == workspace.resolve()
    assert len(validated_files) == 1
    assert validated_files[0][0].as_posix() == "app/example.py"
    assert validated_files[0][1] == staged_file.resolve()


@pytest.mark.parametrize(
    "field,value",
    [
        ("review_status", "pending"),
        ("review_status", "rejected"),
        ("staging_status", "not_staged"),
    ],
)
def test_validate_workspace_rejects_invalid_proposal_status(
    tmp_path, field, value
):
    _, _, proposal = create_workspace(tmp_path)
    proposal[field] = value

    with pytest.raises(ValueError):
        runner._validate_workspace(proposal)


def test_validate_workspace_rejects_missing_staged_files(tmp_path):
    _, _, proposal = create_workspace(tmp_path)
    proposal["staged_files"] = []

    with pytest.raises(ValueError):
        runner._validate_workspace(proposal)


def test_validate_workspace_rejects_duplicate_staged_files(tmp_path):
    _, _, proposal = create_workspace(tmp_path)
    proposal["staged_files"] = [
        "app/example.py",
        "app/example.py",
    ]

    with pytest.raises(ValueError, match="Duplicate"):
        runner._validate_workspace(proposal)


def test_validate_workspace_rejects_missing_staged_file(tmp_path):
    _, _, proposal = create_workspace(tmp_path)
    proposal["staged_files"] = ["app/missing.py"]

    with pytest.raises(FileNotFoundError):
        runner._validate_workspace(proposal)


def test_overlay_staged_files_only_changes_disposable_copy(tmp_path):
    _, staged_file, proposal = create_workspace(tmp_path)

    _, validated_files = runner._validate_workspace(proposal)

    repository_copy = tmp_path / "repository-copy"
    (repository_copy / "app").mkdir(parents=True)

    original_file = repository_copy / "app" / "example.py"
    original_file.write_text("original = True\n")

    runner._overlay_staged_files(repository_copy, validated_files)

    assert "def example" in original_file.read_text()
    assert "original = True" not in original_file.read_text()
    assert staged_file.exists()


def test_ensure_docker_image_skips_build_when_image_exists(
    tmp_path, monkeypatch
):
    (tmp_path / "Dockerfile.verification").write_text("FROM python:3.11\n")
    (tmp_path / "requirements-verification.txt").write_text("pytest\n")

    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    runner._ensure_docker_image(tmp_path, "test-image:latest")

    assert len(calls) == 1
    assert calls[0][:4] == [
        "docker",
        "image",
        "inspect",
        "test-image:latest",
    ]


def test_ensure_docker_image_builds_when_image_missing(
    tmp_path, monkeypatch
):
    (tmp_path / "Dockerfile.verification").write_text("FROM python:3.11\n")
    (tmp_path / "requirements-verification.txt").write_text("pytest\n")

    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)

        if command[:3] == ["docker", "image", "inspect"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="missing")

        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    runner._ensure_docker_image(tmp_path, "test-image:latest")

    assert len(calls) == 2
    assert calls[1][0:2] == ["docker", "build"]


def test_ensure_docker_image_rejects_missing_dockerfile(tmp_path):
    with pytest.raises(RuntimeError, match="Dockerfile.verification"):
        runner._ensure_docker_image(tmp_path, "test-image:latest")


def test_run_patch_verification_returns_passed_result(
    tmp_path, monkeypatch
):
    _, _, proposal = create_workspace(tmp_path)

    repository = tmp_path / "repository"
    repository.mkdir()

    monkeypatch.setattr(
        runner,
        "_ensure_docker_image",
        lambda *args: None,
    )

    monkeypatch.setattr(
        runner,
        "_copy_repository",
        lambda source, destination: Path(destination).mkdir(
            parents=True,
            exist_ok=True,
        ),
    )

    monkeypatch.setattr(
        runner,
        "_overlay_staged_files",
        lambda *args: None,
    )

    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)

        if command[:3] == ["docker", "rm", "-f"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        return SimpleNamespace(
            returncode=0,
            stdout="5 passed",
            stderr="",
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    result = runner.run_patch_verification(
        proposal,
        repository,
    )

    assert result["status"] == "passed"
    assert result["return_code"] == 0
    assert result["container_isolated"] is True
    assert result["network_disabled"] is True
    assert result["command"] == list(runner.FIXED_TEST_COMMAND)

    docker_run = next(
        call for call in calls if call[:2] == ["docker", "run"]
    )

    assert "--network" in docker_run
    assert docker_run[docker_run.index("--network") + 1] == "none"
    assert "--read-only" in docker_run
    assert "--cap-drop" in docker_run


def test_run_patch_verification_returns_failed_result(
    tmp_path, monkeypatch
):
    _, _, proposal = create_workspace(tmp_path)

    repository = tmp_path / "repository"
    repository.mkdir()

    monkeypatch.setattr(
        runner,
        "_ensure_docker_image",
        lambda *args: None,
    )
    monkeypatch.setattr(
        runner,
        "_copy_repository",
        lambda source, destination: Path(destination).mkdir(
            parents=True,
            exist_ok=True,
        ),
    )
    monkeypatch.setattr(
        runner,
        "_overlay_staged_files",
        lambda *args: None,
    )

    def fake_run(command, **kwargs):
        if command[:3] == ["docker", "rm", "-f"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        return SimpleNamespace(
            returncode=1,
            stdout="2 failed",
            stderr="AssertionError",
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    result = runner.run_patch_verification(proposal, repository)

    assert result["status"] == "failed"
    assert result["return_code"] == 1
    assert "AssertionError" in result["output"]


def test_run_patch_verification_returns_timeout_result(
    tmp_path, monkeypatch
):
    _, _, proposal = create_workspace(tmp_path)

    repository = tmp_path / "repository"
    repository.mkdir()

    monkeypatch.setattr(
        runner,
        "_ensure_docker_image",
        lambda *args: None,
    )
    monkeypatch.setattr(
        runner,
        "_copy_repository",
        lambda source, destination: Path(destination).mkdir(
            parents=True,
            exist_ok=True,
        ),
    )
    monkeypatch.setattr(
        runner,
        "_overlay_staged_files",
        lambda *args: None,
    )

    def fake_run(command, **kwargs):
        if command[:3] == ["docker", "rm", "-f"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        raise subprocess.TimeoutExpired(
            command,
            timeout=30,
            output=b"tests still running",
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    result = runner.run_patch_verification(
        proposal,
        repository,
        timeout_seconds=30,
    )

    assert result["status"] == "timed_out"
    assert result["return_code"] is None
    assert "tests still running" in result["output"]


def test_run_patch_verification_rejects_unapproved_proposal(
    tmp_path, monkeypatch
):
    _, _, proposal = create_workspace(tmp_path)
    proposal["review_status"] = "pending"

    repository = tmp_path / "repository"
    repository.mkdir()

    with pytest.raises(ValueError, match="approved"):
        runner.run_patch_verification(proposal, repository)

    monkeypatch.undo()


def test_run_patch_verification_rejects_invalid_timeout(tmp_path):
    _, _, proposal = create_workspace(tmp_path)

    repository = tmp_path / "repository"
    repository.mkdir()

    with pytest.raises(ValueError):
        runner.run_patch_verification(
            proposal,
            repository,
            timeout_seconds=10,
        )
def test_cleanup_timeout_does_not_hide_verification_result(
    tmp_path, monkeypatch
):
    _, _, proposal = create_workspace(tmp_path)

    repository = tmp_path / "repository"
    repository.mkdir()

    monkeypatch.setattr(
        runner,
        "_ensure_docker_image",
        lambda *args: None,
    )
    monkeypatch.setattr(
        runner,
        "_copy_repository",
        lambda source, destination: Path(destination).mkdir(
            parents=True,
            exist_ok=True,
        ),
    )
    monkeypatch.setattr(
        runner,
        "_overlay_staged_files",
        lambda *args: None,
    )

    def fake_run(command, **kwargs):
        if command[:3] == ["docker", "rm", "-f"]:
            raise subprocess.TimeoutExpired(
                command,
                timeout=30,
            )

        return SimpleNamespace(
            returncode=0,
            stdout="5 passed",
            stderr="",
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    result = runner.run_patch_verification(
        proposal,
        repository,
    )

    assert result["status"] == "passed"
    assert result["return_code"] == 0