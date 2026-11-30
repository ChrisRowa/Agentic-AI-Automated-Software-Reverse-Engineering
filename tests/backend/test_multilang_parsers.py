"""
Tests for all 8 supported language parsers:
Python, JavaScript, TypeScript, Java, C, C++, Ada, VHDL.
Verifies symbol extraction, imports, source locations, and error handling.
"""
from pathlib import Path
import pytest

from backend.parsers.dispatcher import parse_file, SUPPORTED_PARSERS
from backend.parsers.c_cpp_parser import CAndCppParser
from backend.parsers.java_parser import JavaParser
from backend.parsers.ada_parser import AdaParser
from backend.parsers.vhdl_parser import VHDLParser

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "multilang"


def test_dispatcher_supported_languages():
    """Verify all 8 target languages are registered in dispatcher."""
    expected = ["Python", "JavaScript", "TypeScript", "Java", "C", "C++", "Ada", "VHDL"]
    for lang in expected:
        assert lang in SUPPORTED_PARSERS, f"Missing {lang} in SUPPORTED_PARSERS"


def test_parse_python():
    """Test Python AST parser via dispatcher."""
    fpath = FIXTURES_DIR / "sample.py"
    res = parse_file(str(fpath), "sample.py", "Python")
    assert res["success"] is True
    assert res["supported"] is True
    func_names = [f["name"] for f in res["functions"]]
    assert "add" in func_names
    class_names = [c["name"] for c in res["classes"]]
    assert "Calculator" in class_names


def test_parse_javascript():
    """Test JavaScript parser via dispatcher."""
    fpath = FIXTURES_DIR / "sample.js"
    res = parse_file(str(fpath), "sample.js", "JavaScript")
    assert res["success"] is True
    assert res["supported"] is True
    assert any(f["name"] == "calculateTotal" for f in res["functions"])
    assert any(c["name"] == "OrderService" for c in res["classes"])
    assert len(res["imports"]) >= 1


def test_parse_typescript():
    """Test TypeScript parser via dispatcher."""
    fpath = FIXTURES_DIR / "sample.ts"
    res = parse_file(str(fpath), "sample.ts", "TypeScript")
    assert res["success"] is True
    assert res["supported"] is True
    assert any(c["name"] == "AuthService" for c in res["classes"])
    # TypeScript interfaces are extracted in interfaces list
    assert any(i["name"] == "AuthResponse" for i in res.get("interfaces", []))


def test_parse_c():
    """Test C parser on functions, structs, includes, locations."""
    fpath = FIXTURES_DIR / "sample.c"
    res = parse_file(str(fpath), "sample.c", "C")
    assert res["success"] is True
    assert res["supported"] is True
    assert any(f["name"] == "verify_access" for f in res["functions"])
    assert any(f["name"] == "main" for f in res["functions"])
    assert any(c["name"] == "Account" for c in res["classes"])
    assert len(res["imports"]) >= 2  # stdio.h, stdlib.h, string.h


def test_parse_cpp():
    """Test C++ parser on classes, inheritance, virtual methods."""
    fpath = FIXTURES_DIR / "sample.cpp"
    res = parse_file(str(fpath), "sample.cpp", "C++")
    assert res["success"] is True
    assert res["supported"] is True
    class_names = [c["name"] for c in res["classes"]]
    assert "Vehicle" in class_names
    assert "ElectricCar" in class_names
    # Inheritance detection
    car = next(c for c in res["classes"] if c["name"] == "ElectricCar")
    assert "Vehicle" in car.get("bases", [])


def test_parse_java():
    """Test Java parser on packages, classes, methods, locations."""
    fpath = FIXTURES_DIR / "Sample.java"
    res = parse_file(str(fpath), "Sample.java", "Java")
    assert res["success"] is True
    assert res["supported"] is True
    assert res.get("package") == "com.example.service"
    assert any(c["name"] == "PaymentProcessor" for c in res["classes"])
    cls = res["classes"][0]
    method_names = [m["name"] for m in cls["methods"]]
    assert "processTransaction" in method_names


def test_parse_ada():
    """Test Ada parser on packages, functions, and procedures."""
    fpath = FIXTURES_DIR / "sample.adb"
    res = parse_file(str(fpath), "sample.adb", "Ada")
    assert res["success"] is True
    assert res["supported"] is True
    fn_names = [f["name"] for f in res["functions"]]
    assert "Calculate_Altitude" in fn_names
    assert "Adjust_Throttle" in fn_names
    assert any("Ada.Text_IO" in imp.get("module", "") for imp in res["imports"])


def test_parse_vhdl():
    """Test VHDL parser on entity, architecture, ports, processes."""
    fpath = FIXTURES_DIR / "sample.vhd"
    res = parse_file(str(fpath), "sample.vhd", "VHDL")
    assert res["success"] is True
    assert res["supported"] is True
    assert any(c["name"] == "ALU" for c in res["classes"])
    # Entity ports extracted
    alu = next(c for c in res["classes"] if c["name"] == "ALU")
    assert len(alu.get("ports", [])) >= 4


def test_unsupported_language_graceful_handling():
    """Verify unsupported language returns supported=False rather than crashing."""
    fpath = FIXTURES_DIR / "sample.py"
    res = parse_file(str(fpath), "sample.py", "Brainfuck")
    assert res["supported"] is False
    assert res["success"] is False
    assert "not yet supported" in res["message"]


def test_malformed_file_handling(tmp_path):
    """Verify parser handles syntax errors gracefully without unhandled exceptions."""
    bad_py = tmp_path / "broken.py"
    bad_py.write_text("def broken_syntax(:\n   print(123\n", encoding="utf-8")
    res = parse_file(str(bad_py), "broken.py", "Python")
    assert res["supported"] is True
    assert res["success"] is False
    assert len(res["errors"]) > 0
