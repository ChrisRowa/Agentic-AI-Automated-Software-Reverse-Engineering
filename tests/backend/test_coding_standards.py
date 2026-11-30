"""
Tests for Coding Standards Verifier.
Validates multi-language rule detection, MISRA-inspired heuristics,
and clean code handling across Python, C/C++, Java, JS/TS, and VHDL.
"""
from pathlib import Path
import pytest

from backend.verification.coding_standards import CodingStandardsChecker, SEV_WARNING, SEV_INFO


def test_python_pep8_rules(tmp_path):
    """Test Python rules: line length, bare except, mutable default args, wildcard imports."""
    f = tmp_path / "bad_pep8.py"
    f.write_text(
        "from os import *\n"
        "def compute(items=[]):\n"
        "    try:\n"
        "        pass\n"
        "    except:\n"
        "        pass\n",
        encoding="utf-8"
    )

    checker = CodingStandardsChecker(str(tmp_path))
    findings = checker.check_file(str(f), "bad_pep8.py", "Python")

    rule_ids = [find["rule_id"] for find in findings]
    assert "PEP8-F403" in rule_ids  # Wildcard import
    assert "PY-MUT-001" in rule_ids  # Mutable default
    assert "PEP8-E722" in rule_ids  # Bare except


def test_c_cpp_misra_inspired_rules(tmp_path):
    """Test C/C++ rules: goto usage and single-line control statement missing braces."""
    f = tmp_path / "legacy.c"
    f.write_text(
        "int process(int val) {\n"
        "    if (val < 0) return -1;\n"
        "    goto cleanup;\n"
        "cleanup:\n"
        "    return 0;\n"
        "}\n",
        encoding="utf-8"
    )

    checker = CodingStandardsChecker(str(tmp_path))
    findings = checker.check_file(str(f), "legacy.c", "C")

    rule_ids = [find["rule_id"] for find in findings]
    assert "MISRA-C-15.1" in rule_ids  # goto
    assert "MISRA-C-15.6" in rule_ids  # missing braces on if


def test_java_coding_rules(tmp_path):
    """Test Java empty catch block and stdout printing."""
    f = tmp_path / "Service.java"
    f.write_text(
        "public class Service {\n"
        "    public void run() {\n"
        "        try {\n"
        "            System.out.println(\"Running...\");\n"
        "        } catch (Exception e) {}\n"
        "    }\n"
        "}\n",
        encoding="utf-8"
    )

    checker = CodingStandardsChecker(str(tmp_path))
    findings = checker.check_file(str(f), "Service.java", "Java")

    rule_ids = [find["rule_id"] for find in findings]
    assert "JAVA-EMPTY-CATCH" in rule_ids
    assert "JAVA-STDOUT" in rule_ids


def test_js_var_and_equality(tmp_path):
    """Test JavaScript var declaration and loose equality."""
    f = tmp_path / "app.js"
    f.write_text(
        "var counter = 0;\n"
        "if (counter == 0) {\n"
        "    counter++;\n"
        "}\n",
        encoding="utf-8"
    )

    checker = CodingStandardsChecker(str(tmp_path))
    findings = checker.check_file(str(f), "app.js", "JavaScript")

    rule_ids = [find["rule_id"] for find in findings]
    assert "JS-NO-VAR" in rule_ids
    assert "JS-EQEQEQ" in rule_ids
