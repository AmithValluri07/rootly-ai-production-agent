
from pathlib import Path

import pytest

from app.tools.code_analyzer import (
    analyze_source_code,
    parse_stack_trace,
)


def test_parse_python_stack_trace():
    logs = '''
Traceback (most recent call last):
  File "src/service.py", line 12, in process_payment
    connect()
ConnectionError: connection refused
'''

    frames = parse_stack_trace(logs)

    assert len(frames) == 1
    assert frames[0]["file"] == "src/service.py"
    assert frames[0]["line"] == 12
    assert frames[0]["function"] == "process_payment"


def test_analyze_source_code_and_find_function(tmp_path):
    source = '''
class PaymentService:
    def process_payment(self):
        amount = 100
        result = amount / 0
        return result
'''

    source_file = tmp_path / "service.py"
    source_file.write_text(source, encoding="utf-8")

    logs = (
        f'File "{source_file}", line 5, in process_payment\n'
        'ZeroDivisionError: division by zero'
    )

    result = analyze_source_code(
        logs,
        repository_root=tmp_path,
        context_lines=2,
    )

    assert result["frames_found"] == 1
    assert result["frames_analyzed"] == 1
    assert result["frames_skipped"] == 0

    frame = result["source_analysis"][0]

    assert frame["file"] == "service.py"
    assert frame["line"] == 5
    assert frame["enclosing_scope"]["name"] == "process_payment"
    assert frame["enclosing_scope"]["type"] == "function"

    assert any(
        line["is_error_line"] and "amount / 0" in line["code"]
        for line in frame["code_context"]["lines"]
    )


def test_analyze_class_scope(tmp_path):
    source = '''
class PaymentService:
    pass
'''

    source_file = tmp_path / "service.py"
    source_file.write_text(source, encoding="utf-8")

    logs = f'File "{source_file}", line 2, in <module>'

    result = analyze_source_code(logs, tmp_path)

    scope = result["source_analysis"][0]["enclosing_scope"]

    assert scope["name"] == "PaymentService"
    assert scope["type"] == "class"


def test_reject_path_outside_repository(tmp_path):
    repository = tmp_path / "repository"
    repository.mkdir()

    outside_file = tmp_path / "outside.py"
    outside_file.write_text("print('private')", encoding="utf-8")

    logs = f'File "{outside_file}", line 1, in <module>'

    result = analyze_source_code(logs, repository)

    assert result["frames_analyzed"] == 0
    assert result["frames_skipped"] == 1


def test_skip_missing_source_file(tmp_path):
    logs = 'File "missing.py", line 1, in test_function'

    result = analyze_source_code(logs, tmp_path)

    assert result["frames_analyzed"] == 0
    assert result["frames_skipped"] == 1


def test_reject_line_number_outside_source(tmp_path):
    source_file = tmp_path / "service.py"
    source_file.write_text("print('hello')\n", encoding="utf-8")

    logs = f'File "{source_file}", line 100, in test_function'

    result = analyze_source_code(logs, tmp_path)

    assert result["frames_analyzed"] == 0
    assert result["frames_skipped"] == 1


def test_reject_invalid_context_lines(tmp_path):
    with pytest.raises(ValueError):
        analyze_source_code(
            "",
            tmp_path,
            context_lines=100,
        )


def test_reject_invalid_repository(tmp_path):
    missing = tmp_path / "missing"

    with pytest.raises(FileNotFoundError):
        analyze_source_code("", missing)


def test_no_stack_trace_returns_empty_results(tmp_path):
    result = analyze_source_code(
        "Application started successfully",
        tmp_path,
    )

    assert result["frames_found"] == 0
    assert result["frames_analyzed"] == 0
    assert result["source_analysis"] == []
