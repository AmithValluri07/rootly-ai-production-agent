import hashlib
from pathlib import Path

import pytest

from app.tools.patch_workspace import (
    stage_approved_patch_proposal,
    cleanup_patch_workspace,
)


VALID_DIFF = """--- a/app/service.py
+++ b/app/service.py
@@ -1,2 +1,2 @@
 def total(items):
-    return sum(item.price for item in items)
+    return sum(item.price for item in items if item is not None)
"""


def create_repository(tmp_path):
    repository = tmp_path / "repository"
    source_dir = repository / "app"
    source_dir.mkdir(parents=True)

    source = source_dir / "service.py"
    source.write_text(
        "def total(items):\n"
        "    return sum(item.price for item in items)\n",
        encoding="utf-8",
    )

    return repository, source


def create_approved_proposal(source):
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()

    return {
        "review_status": "approved",
        "patches": [
            {
                "file_path": "app/service.py",
                "source_sha256": source_hash,
                "diff": VALID_DIFF,
            }
        ],
    }


def test_stage_approved_patch_without_modifying_original(tmp_path):
    repository, source = create_repository(tmp_path)
    original = source.read_bytes()

    result = stage_approved_patch_proposal(
        create_approved_proposal(source),
        repository,
    )

    workspace = Path(result["workspace_path"])
    staged_file = workspace / "app" / "service.py"

    assert result["status"] == "staged"
    assert result["staged_files"] == ["app/service.py"]

    assert "if item is not None" in staged_file.read_text(
        encoding="utf-8"
    )

    assert source.read_bytes() == original
    assert result["safety"]["original_repository_modified"] is False
    assert result["safety"]["commands_executed"] is False

    cleanup_patch_workspace(workspace)
    assert not workspace.exists()


def test_reject_unapproved_proposal(tmp_path):
    repository, source = create_repository(tmp_path)
    proposal = create_approved_proposal(source)
    proposal["review_status"] = "pending"

    with pytest.raises(ValueError, match="Only approved"):
        stage_approved_patch_proposal(proposal, repository)


def test_reject_stale_source(tmp_path):
    repository, source = create_repository(tmp_path)
    proposal = create_approved_proposal(source)

    source.write_text(
        "def total(items):\n"
        "    return 0\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Stale patch"):
        stage_approved_patch_proposal(proposal, repository)


def test_reject_invalid_hash(tmp_path):
    repository, source = create_repository(tmp_path)
    proposal = create_approved_proposal(source)
    proposal["patches"][0]["source_sha256"] = "invalid"

    with pytest.raises(ValueError, match="Invalid source SHA-256"):
        stage_approved_patch_proposal(proposal, repository)


def test_reject_path_traversal(tmp_path):
    repository, source = create_repository(tmp_path)
    proposal = create_approved_proposal(source)

    proposal["patches"][0]["file_path"] = "../outside.py"

    with pytest.raises(ValueError, match="Unsafe patch file path"):
        stage_approved_patch_proposal(proposal, repository)


def test_reject_duplicate_patch_paths(tmp_path):
    repository, source = create_repository(tmp_path)
    proposal = create_approved_proposal(source)
    proposal["patches"].append(proposal["patches"][0].copy())

    with pytest.raises(ValueError, match="Duplicate file patches"):
        stage_approved_patch_proposal(proposal, repository)


def test_reject_patch_when_context_does_not_match(tmp_path):
    repository, source = create_repository(tmp_path)
    proposal = create_approved_proposal(source)

    proposal["patches"][0]["diff"] = VALID_DIFF.replace(
        "def total(items):",
        "def different_function(items):",
    )

    with pytest.raises(ValueError, match="context does not match"):
        stage_approved_patch_proposal(proposal, repository)


def test_reject_malformed_diff(tmp_path):
    repository, source = create_repository(tmp_path)
    proposal = create_approved_proposal(source)
    proposal["patches"][0]["diff"] = "not a diff"

    with pytest.raises(ValueError):
        stage_approved_patch_proposal(proposal, repository)


def test_cleanup_rejects_unrecognized_directory(tmp_path):
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()

    with pytest.raises(ValueError, match="unrecognized workspace"):
        cleanup_patch_workspace(unrelated)


def test_empty_proposal_is_rejected(tmp_path):
    repository, _ = create_repository(tmp_path)

    with pytest.raises(ValueError, match="contains no patches"):
        stage_approved_patch_proposal(
            {"review_status": "approved", "patches": []},
            repository,
        )