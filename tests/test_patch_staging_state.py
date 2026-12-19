
import pytest

from app.agent import state_machine as sm


@pytest.fixture
def approved_proposal_store(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sm, "STORE_PATH", tmp_path / "incidents.json")

    incident_id = "incident-test-001"
    proposal_id = "proposal-test-001"

    sm.create_incident(
        incident_id=incident_id,
        title="API request failures",
        severity="high",
    )

    sm.transition_incident(
        incident_id,
        "analyzing",
    )

    sm.transition_incident(
        incident_id,
        "completed",
        details={
            "evidence": {},
            "assessment": {},
        },
    )

    proposal = {
        "proposal_id": proposal_id,
        "incident_id": incident_id,
        "review_status": "pending",
        "review_history": [],
        "safety": {
            "patch_applied": False,
            "human_approval_required": True,
        },
    }

    sm.create_patch_proposal(
        incident_id,
        proposal,
    )

    return incident_id, proposal_id


def test_unapproved_proposal_cannot_be_staged(
    approved_proposal_store,
):
    incident_id, proposal_id = approved_proposal_store

    with pytest.raises(ValueError, match="Only approved"):
        sm.reserve_patch_staging(
            incident_id,
            proposal_id,
        )


def test_approved_proposal_can_be_reserved_for_staging(
    approved_proposal_store,
):
    incident_id, proposal_id = approved_proposal_store

    sm.review_patch_proposal(
        incident_id=incident_id,
        proposal_id=proposal_id,
        decision="approved",
        reviewer="test-reviewer",
    )

    proposal = sm.reserve_patch_staging(
        incident_id,
        proposal_id,
    )

    assert proposal["review_status"] == "approved"
    assert proposal["staging_status"] == "staging"
    assert proposal["staging_history"][-1]["status"] == "staging"


def test_concurrent_or_duplicate_staging_is_blocked(
    approved_proposal_store,
):
    incident_id, proposal_id = approved_proposal_store

    sm.review_patch_proposal(
        incident_id=incident_id,
        proposal_id=proposal_id,
        decision="approved",
        reviewer="test-reviewer",
    )

    sm.reserve_patch_staging(
        incident_id,
        proposal_id,
    )

    with pytest.raises(ValueError, match="already in progress"):
        sm.reserve_patch_staging(
            incident_id,
            proposal_id,
        )


def test_successful_staging_is_persisted(
    approved_proposal_store,
):
    incident_id, proposal_id = approved_proposal_store

    sm.review_patch_proposal(
        incident_id=incident_id,
        proposal_id=proposal_id,
        decision="approved",
        reviewer="test-reviewer",
    )

    sm.reserve_patch_staging(
        incident_id,
        proposal_id,
    )

    result = {
        "status": "staged",
        "workspace_path": "C:/temp/rootly-patch-test",
        "staged_files": ["app/service.py"],
        "safety": {
            "original_repository_modified": False,
            "workspace_files_modified": True,
            "commands_executed": False,
            "tests_executed": False,
        },
    }

    proposal = sm.complete_patch_staging(
        incident_id,
        proposal_id,
        result,
    )

    assert proposal["review_status"] == "approved"
    assert proposal["staging_status"] == "staged"
    assert proposal["workspace_path"] == result["workspace_path"]
    assert proposal["staged_files"] == result["staged_files"]
    assert proposal["safety"]["patch_applied"] is False
    assert proposal["safety"]["original_repository_modified"] is False
    assert proposal["safety"]["commands_executed"] is False
    assert proposal["safety"]["tests_executed"] is False

    with pytest.raises(ValueError, match="already been staged"):
        sm.reserve_patch_staging(
            incident_id,
            proposal_id,
        )


def test_failed_staging_can_be_retried(
    approved_proposal_store,
):
    incident_id, proposal_id = approved_proposal_store

    sm.review_patch_proposal(
        incident_id=incident_id,
        proposal_id=proposal_id,
        decision="approved",
        reviewer="test-reviewer",
    )

    sm.reserve_patch_staging(
        incident_id,
        proposal_id,
    )

    failed = sm.fail_patch_staging(
        incident_id,
        proposal_id,
        "Source file changed after proposal generation",
    )

    assert failed["staging_status"] == "staging_failed"
    assert "Source file changed" in failed["staging_failure"]

    retried = sm.reserve_patch_staging(
        incident_id,
        proposal_id,
    )

    assert retried["staging_status"] == "staging"
    assert retried["review_status"] == "approved"
    assert retried["staging_history"][-1]["status"] == "staging"
