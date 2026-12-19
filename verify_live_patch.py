import hashlib
from pathlib import Path
import tempfile

from dotenv import load_dotenv

load_dotenv()

from app.tools.patch_generator import generate_patch_proposal


def main():
    with tempfile.TemporaryDirectory(prefix="rootly_patch_test_") as temp_dir:
        repository = Path(temp_dir)
        app_dir = repository / "app"
        app_dir.mkdir()

        source_file = app_dir / "sample_service.py"
        original_source = (
            "def calculate_total(items):\n"
            "    return sum(item.price for item in items)\n"
        )
        source_file.write_text(original_source, encoding="utf-8")

        original_bytes = source_file.read_bytes()
        original_hash = hashlib.sha256(original_bytes).hexdigest()

        evidence = {
            "category": "application_runtime",
            "summary": "Application crashes when processing an item.",
            "error_line": "AttributeError: 'NoneType' object has no attribute 'price'",
            "source_analysis": {
                "status": "completed",
                "frames_analyzed": 1,
                "source_analysis": [
                    {
                        "file": "app/sample_service.py",
                        "line": 2,
                        "reported_function": "calculate_total",
                        "enclosing_scope": {
                            "name": "calculate_total",
                            "type": "function",
                        },
                        "code_context": {
                            "lines": [
                                {
                                    "line": 1,
                                    "code": "def calculate_total(items):",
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

        assessment = {
            "likely_root_cause": (
                "The collection contains None values and the function "
                "accesses item.price without checking."
            ),
            "confidence": 0.95,
            "reasoning": (
                "The exception identifies NoneType and the source "
                "accesses item.price."
            ),
            "recommended_actions": [
                "Validate collection items before accessing price.",
                "Add a regression test for None collection items.",
            ],
        }

        print("Requesting live AI patch proposal...", flush=True)

        result = generate_patch_proposal(
            evidence=evidence,
            assessment=assessment,
            repository_root=repository,
        )

        print("\nSTATUS:", result["status"])
        print("PROVIDER:", result["provider"])
        print("SUMMARY:", result["summary"])
        print("ROOT CAUSE:", result["root_cause"])
        print("CONFIDENCE:", result["confidence"])

        print("\nPROPOSED PATCHES")
        for patch in result["patches"]:
            print("\nFILE:", patch["file_path"])
            print("EXPLANATION:", patch["explanation"])
            print(patch["diff"])

        print("\nSUGGESTED TESTS:", result["tests_to_run"])
        print("LIMITATIONS:", result["limitations"])

        current_bytes = source_file.read_bytes()
        unchanged = current_bytes == original_bytes

        print("\nSAFETY VERIFICATION")
        print("Original SHA-256:", original_hash)
        print(
            "Current SHA-256:",
            hashlib.sha256(current_bytes).hexdigest(),
        )
        print("Source unchanged:", unchanged)
        print("Patch applied:", result["safety"]["patch_applied"])
        print("Commands executed:", result["safety"]["commands_executed"])

        if not unchanged:
            raise RuntimeError("Source file was unexpectedly modified!")

        print("\nLIVE VERIFICATION FINISHED")


if __name__ == "__main__":
    main()
