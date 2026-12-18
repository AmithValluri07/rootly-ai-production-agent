
import hashlib

import pytest

from app.tools.patch_generator import (
    generate_patch_proposal,
    _validate_unified_diff,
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
    source_directory = repository / "app"

    source_directory.mkdir(parents=True)

    source_file = source_directory / "service.py"

    source_file.write_text(
        "def total(items):\n"
        "    return sum(item.price for item in items)\n",
        encoding="utf-8",
    )

    return repository, source_file


def create_evidence():
    return {
        "category": "application_runtime",
        "summary": "Application runtime exception",
        "error_line": "AttributeError: object has no attribute price",
        "source_analysis": {
            "status": "completed",
            "frames_analyzed": 1,
            "source_analysis": [
                {
                    "file": "app/service.py",
                    "line": 2,
                    "reported_function": "total",
                    "enclosing_scope": {
                        "name": "total",
                        "type": "function",
                    },
                    "code_context": {
                        "lines": [
                            {
                                "line": 1,
                                "code": "def total(items):",
                                "is_error_line": False,
                            },
                            {
                                "line": 2,
                                "code": "    return sum(item.price for item in items)",
                                "is_error_line": True,
                            },
                        ]
                    },
                }
            ],
        },
    }


def create_assessment():
    return {
        "likely_root_cause": (
            "An item in the collection may be None."
        ),
        "confidence": 0.85,
        "reasoning": "The failing expression accesses item.price.",
        "recommended_actions": [
            "Check collection values before accessing item attributes."
        ],
    }


def create_proposal():
    return {
        "summary": "Guard against None collection items.",
        "root_cause": "A collection item may be None.",
        "confidence": 0.85,
        "patches": [
            {
                "file_path": "app/service.py",
                "diff": VALID_DIFF,
                "explanation": "Skip None values before accessing price.",
            }
        ],
        "tests_to_run": [
            "python -m pytest tests -v"
        ],
        "limitations": [
            "The proposal has not been executed or tested."
        ],
    }


def test_generate_valid_patch_without_modifying_source(
    tmp_path,
    monkeypatch,
):
    repository, source_file = create_repository(tmp_path)

    original_content = source_file.read_bytes()
    original_hash = hashlib.sha256(original_content).hexdigest()

    def fake_provider(evidence, assessment):
        return create_proposal(), {
            "provider": "test",
            "mode": "mock",
        }

    monkeypatch.setattr(
        "app.tools.patch_generator.generate_patch_with_fallback",
        fake_provider,
    )

    result = generate_patch_proposal(
        evidence=create_evidence(),
        assessment=create_assessment(),
        repository_root=repository,
    )

    assert result["status"] == "proposal_generated"
    assert result["provider"]["provider"] == "test"
    assert len(result["patches"]) == 1

    patch = result["patches"][0]

    assert patch["file_path"] == "app/service.py"
    assert patch["status"] == "proposed"
    assert patch["source_sha256"] == original_hash

    assert result["safety"]["source_files_modified"] is False
    assert result["safety"]["patch_applied"] is False

    assert source_file.read_bytes() == original_content


def test_reject_patch_for_uninspected_file(
    tmp_path,
    monkeypatch,
):
    repository, _ = create_repository(tmp_path)

    proposal = create_proposal()
    proposal["patches"][0]["file_path"] = "app/other.py"
    proposal["patches"][0]["diff"] = proposal["patches"][0][
        "diff"
    ].replace(
        "app/service.py",
        "app/other.py",
    )

    monkeypatch.setattr(
        "app.tools.patch_generator.generate_patch_with_fallback",
        lambda evidence, assessment: (
            proposal,
            {"provider": "test", "mode": "mock"},
        ),
    )

    with pytest.raises(ValueError, match="not inspected"):
        generate_patch_proposal(
            create_evidence(),
            create_assessment(),
            repository,
        )


def test_reject_path_traversal(
    tmp_path,
    monkeypatch,
):
    repository, _ = create_repository(tmp_path)

    proposal = create_proposal()
    proposal["patches"][0]["file_path"] = "../outside.py"

    monkeypatch.setattr(
        "app.tools.patch_generator.generate_patch_with_fallback",
        lambda evidence, assessment: (
            proposal,
            {"provider": "test", "mode": "mock"},
        ),
    )

    with pytest.raises(ValueError, match="Unsafe patch file path"):
        generate_patch_proposal(
            create_evidence(),
            create_assessment(),
            repository,
        )


def test_reject_invalid_diff():
    invalid_diff = """--- a/app/service.py
+++ b/app/service.py
@@ -1,3 +1,2 @@
 def total(items):
-    return sum(item.price for item in items)
+    return 0
"""

    with pytest.raises(ValueError, match="hunk counts"):
        _validate_unified_diff(
            invalid_diff,
            "app/service.py",
        )


def test_reject_wrong_diff_header():
    invalid_diff = """--- a/app/other.py
+++ b/app/other.py
@@ -1 +1 @@
-old
+new
"""

    with pytest.raises(ValueError, match="original file header"):
        _validate_unified_diff(
            invalid_diff,
            "app/service.py",
        )


def test_reject_empty_source_analysis(tmp_path):
    repository, _ = create_repository(tmp_path)

    evidence = create_evidence()
    evidence["source_analysis"]["source_analysis"] = []

    with pytest.raises(ValueError, match="No inspected source files"):
        generate_patch_proposal(
            evidence,
            create_assessment(),
            repository,
        )


def test_redact_secrets_before_provider_call(
    tmp_path,
    monkeypatch,
):
    repository, _ = create_repository(tmp_path)

    captured = {}

    def fake_provider(evidence, assessment):
        captured["evidence"] = evidence
        captured["assessment"] = assessment

        return create_proposal(), {
            "provider": "test",
            "mode": "mock",
        }

    monkeypatch.setattr(
        "app.tools.patch_generator.generate_patch_with_fallback",
        fake_provider,
    )

    evidence = create_evidence()
    evidence["error_line"] = "password=SuperSecret123"

    generate_patch_proposal(
        evidence,
        create_assessment(),
        repository,
    )

    assert "SuperSecret123" not in str(captured["evidence"])
    assert "[REDACTED]" in str(captured["evidence"])

