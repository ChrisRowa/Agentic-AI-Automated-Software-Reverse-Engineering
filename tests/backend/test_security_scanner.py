"""
Tests for Evidence-Based Security Scanner.
Verifies pattern detection of credentials, dangerous functions, injection risks,
and proper evidence extraction without false alarms on safe code.
"""
from pathlib import Path
import pytest

from backend.verification.security_scanner import SecurityScanner, CRITICAL, HIGH, MEDIUM


def test_hardcoded_secret_detection(tmp_path):
    """Verify detection and obfuscation of hardcoded secrets."""
    f = tmp_path / "config.py"
    f.write_text('api_key = "super_secret_production_key_12345"\n', encoding="utf-8")

    scanner = SecurityScanner(str(tmp_path))
    findings = scanner.scan_file(str(f), "config.py", "Python")

    assert len(findings) == 1
    assert findings[0]["rule_id"] == "SEC-CRED-001"
    assert findings[0]["severity"] == HIGH
    assert "****" in findings[0]["evidence"]  # Secret must be masked in evidence


def test_python_eval_and_exec_detection(tmp_path):
    """Verify detection of dynamic code execution."""
    f = tmp_path / "calculator.py"
    f.write_text('def run_user_input(code):\n    return eval(code)\n', encoding="utf-8")

    scanner = SecurityScanner(str(tmp_path))
    findings = scanner.scan_file(str(f), "calculator.py", "Python")

    assert any(f["rule_id"] == "SEC-PY-001" and f["severity"] == CRITICAL for f in findings)


def test_banned_c_function_gets(tmp_path):
    """Verify detection of gets() in C/C++ code."""
    f = tmp_path / "vuln.c"
    f.write_text('#include <stdio.h>\nint main() {\n    char buf[10];\n    gets(buf);\n}\n', encoding="utf-8")

    scanner = SecurityScanner(str(tmp_path))
    findings = scanner.scan_file(str(f), "vuln.c", "C")

    assert any(f["rule_id"] == "SEC-C-001" and f["severity"] == CRITICAL for f in findings)


def test_js_xss_innerhtml_detection(tmp_path):
    """Verify detection of innerHTML XSS risk in JS."""
    f = tmp_path / "render.js"
    f.write_text('function render(payload) {\n    document.getElementById("out").innerHTML = payload;\n}\n', encoding="utf-8")

    scanner = SecurityScanner(str(tmp_path))
    findings = scanner.scan_file(str(f), "render.js", "JavaScript")

    assert any(f["rule_id"] == "SEC-JS-001" for f in findings)


def test_clean_code_produces_no_false_positives(tmp_path):
    """Verify that secure, idiomatic code yields 0 findings."""
    f = tmp_path / "safe.py"
    f.write_text(
        'import os\n\n'
        'def get_env_var(name: str) -> str:\n'
        '    # Reads environment safely\n'
        '    return os.environ.get(name, "")\n',
        encoding="utf-8"
    )

    scanner = SecurityScanner(str(tmp_path))
    findings = scanner.scan_file(str(f), "safe.py", "Python")

    assert len(findings) == 0
