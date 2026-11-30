"""
Coding Standards Verification Engine for Software Reverse Engineering.
Implements multi-language coding standards and maintainability rules.

IMPORTANT DISCLAIMER:
C and C++ rules are static heuristics inspired by guidelines such as MISRA C/C++
and CERT C. This is NOT a certified MISRA compliance tool and does not claim
formal MISRA certification.
"""
import re
from pathlib import Path
from typing import Dict, Any, List, Optional
import structlog

logger = structlog.get_logger(__name__)

SEV_ERROR = "ERROR"
SEV_WARNING = "WARNING"
SEV_INFO = "INFO"


class CodingStandardsChecker:
    """Verifies coding standards across multi-language source files."""

    def __init__(self, workspace_path: str):
        self.workspace_path = Path(workspace_path)

    def check_file(self, file_path: str, relative_path: str, language: str) -> List[Dict[str, Any]]:
        """Run language-appropriate coding standard checks on a file."""
        findings = []
        p = Path(file_path)
        if not p.exists() or not p.is_file():
            return findings

        try:
            content = p.read_text(encoding="utf-8", errors="ignore")
        except Exception as e:
            logger.warning("Failed to read file for coding standard check", file=relative_path, error=str(e))
            return findings

        lines = content.splitlines()

        # Route by language
        if language == "Python":
            findings.extend(self._check_python(lines, relative_path))
        elif language in ("C", "C++", "C/C++ Header", "C++ Header"):
            findings.extend(self._check_c_cpp(lines, relative_path, language))
        elif language == "Java":
            findings.extend(self._check_java(lines, relative_path))
        elif language in ("JavaScript", "TypeScript"):
            findings.extend(self._check_js_ts(lines, relative_path, language))
        elif language == "VHDL":
            findings.extend(self._check_vhdl(lines, relative_path))

        return findings

    # ── Python Checks (PEP 8 & Maintainability) ──────────────────────────────
    def _check_python(self, lines: List[str], rel_path: str) -> List[Dict[str, Any]]:
        findings = []
        for i, line in enumerate(lines, start=1):
            raw = line.rstrip()

            # Line length > 120
            if len(raw) > 120:
                findings.append({
                    "rule_id": "PEP8-E501",
                    "rule_name": "Line Too Long (>120 chars)",
                    "language": "Python",
                    "severity": SEV_INFO,
                    "file": rel_path,
                    "line": i,
                    "evidence": raw[:100] + "...",
                    "explanation": f"Line exceeds maximum recommended width of 120 characters (current: {len(raw)}).",
                    "recommendation": "Wrap long expressions or strings across multiple lines.",
                    "is_misra_inspired": False,
                })

            # Bare except
            if re.match(r'^\s*except\s*:', line):
                findings.append({
                    "rule_id": "PEP8-E722",
                    "rule_name": "Bare Exception Handler",
                    "language": "Python",
                    "severity": SEV_WARNING,
                    "file": rel_path,
                    "line": i,
                    "evidence": line.strip(),
                    "explanation": "Catching bare 'except:' intercepts SystemExit and KeyboardInterrupt.",
                    "recommendation": "Specify explicit exception classes, e.g., 'except Exception:' or specific error types.",
                    "is_misra_inspired": False,
                })

            # Mutable default arguments
            if re.search(r'def\s+[a-zA-Z0-9_]+\s*\([^)]*=\s*(\[\]|\{\})', line):
                findings.append({
                    "rule_id": "PY-MUT-001",
                    "rule_name": "Mutable Default Argument",
                    "language": "Python",
                    "severity": SEV_WARNING,
                    "file": rel_path,
                    "line": i,
                    "evidence": line.strip(),
                    "explanation": "Default argument values are evaluated once at function definition time, leading to shared state.",
                    "recommendation": "Use None as the default value and instantiate mutable containers inside the function body.",
                    "is_misra_inspired": False,
                })

            # Wildcard import
            if re.search(r'from\s+[a-zA-Z0-9_.]+\s+import\s+\*', line):
                findings.append({
                    "rule_id": "PEP8-F403",
                    "rule_name": "Wildcard Import",
                    "language": "Python",
                    "severity": SEV_WARNING,
                    "file": rel_path,
                    "line": i,
                    "evidence": line.strip(),
                    "explanation": "'from module import *' pollutes namespace and obscures symbol origins.",
                    "recommendation": "Import specific symbols or import the module namespace directly.",
                    "is_misra_inspired": False,
                })

        return findings

    # ── C / C++ Checks (MISRA-Inspired Heuristics) ────────────────────────────
    def _check_c_cpp(self, lines: List[str], rel_path: str, language: str) -> List[Dict[str, Any]]:
        findings = []
        in_block_comment = False

        for i, line in enumerate(lines, start=1):
            stripped = line.strip()

            if "/*" in stripped:
                in_block_comment = True
            if "*/" in stripped:
                in_block_comment = False
                continue
            if in_block_comment or stripped.startswith("//") or stripped.startswith("*"):
                continue

            # MISRA C:2012 Rule 15.1 - goto statement should not be used
            if re.search(r'\bgoto\s+[A-Za-z0-9_]+\s*;', stripped):
                findings.append({
                    "rule_id": "MISRA-C-15.1",
                    "rule_name": "Prohibited goto Statement",
                    "language": language,
                    "severity": SEV_WARNING,
                    "file": rel_path,
                    "line": i,
                    "evidence": stripped,
                    "explanation": "MISRA-inspired check: Unconditional jump statements can break structured control flow.",
                    "recommendation": "Refactor with structured loops or error-handling helper functions.",
                    "is_misra_inspired": True,
                })

            # Single-line control statement missing braces: if (cond) stmt;
            if re.match(r'^(?:if|for|while)\s*\([^)]+\)\s*[^;{]+;', stripped) and not stripped.endswith("{"):
                findings.append({
                    "rule_id": "MISRA-C-15.6",
                    "rule_name": "Body of Iteration or Selection Statement Shall be a Compound Statement",
                    "language": language,
                    "severity": SEV_INFO,
                    "file": rel_path,
                    "line": i,
                    "evidence": stripped,
                    "explanation": "MISRA-inspired check: Single-line control statements without braces risk dangling else bugs.",
                    "recommendation": "Enclose the body of all if, for, and while statements in braces { }.",
                    "is_misra_inspired": True,
                })

        return findings

    # ── Java Checks ──────────────────────────────────────────────────────────
    def _check_java(self, lines: List[str], rel_path: str) -> List[Dict[str, Any]]:
        findings = []
        for i, line in enumerate(lines, start=1):
            stripped = line.strip()

            # Empty catch block: catch (...) {}
            if re.search(r'catch\s*\([^)]+\)\s*\{\s*\}', stripped):
                findings.append({
                    "rule_id": "JAVA-EMPTY-CATCH",
                    "rule_name": "Swallowed Exception in Empty Catch Block",
                    "language": "Java",
                    "severity": SEV_WARNING,
                    "file": rel_path,
                    "line": i,
                    "evidence": stripped,
                    "explanation": "Ignoring caught exceptions without logging or rethrowing masks failures.",
                    "recommendation": "Log the exception or rethrow it wrapped in an application exception.",
                    "is_misra_inspired": False,
                })

            # System.out.println in production code
            if "System.out.print" in stripped:
                findings.append({
                    "rule_id": "JAVA-STDOUT",
                    "rule_name": "Direct System.out Printing",
                    "language": "Java",
                    "severity": SEV_INFO,
                    "file": rel_path,
                    "line": i,
                    "evidence": stripped,
                    "explanation": "Standard out prints should be replaced by a structured logging framework (SLF4J, Log4j2).",
                    "recommendation": "Use a logger instance (e.g., logger.info(...)) instead of System.out.",
                    "is_misra_inspired": False,
                })

        return findings

    # ── JavaScript / TypeScript Checks ───────────────────────────────────────
    def _check_js_ts(self, lines: List[str], rel_path: str, language: str) -> List[Dict[str, Any]]:
        findings = []
        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue

            # 'var' declaration instead of let/const
            if re.match(r'^\s*var\s+[a-zA-Z_$]', line):
                findings.append({
                    "rule_id": "JS-NO-VAR",
                    "rule_name": "Use of 'var' Keyword",
                    "language": language,
                    "severity": SEV_WARNING,
                    "file": rel_path,
                    "line": i,
                    "evidence": stripped,
                    "explanation": "'var' has function scope and hoisting quirks; modern ECMAScript prefers block-scoped declarations.",
                    "recommendation": "Replace 'var' with 'let' for mutable variables or 'const' for constants.",
                    "is_misra_inspired": False,
                })

            # Loose equality == instead of ===
            if re.search(r'[^=!]==[^=]', stripped) and not stripped.startswith("/*"):
                findings.append({
                    "rule_id": "JS-EQEQEQ",
                    "rule_name": "Loose Equality Operator (==)",
                    "language": language,
                    "severity": SEV_INFO,
                    "file": rel_path,
                    "line": i,
                    "evidence": stripped,
                    "explanation": "'==' performs implicit type coercion, leading to unexpected truthiness bugs.",
                    "recommendation": "Use strict equality '===' and '!==' operators.",
                    "is_misra_inspired": False,
                })

        return findings

    # ── VHDL Checks ──────────────────────────────────────────────────────────
    def _check_vhdl(self, lines: List[str], rel_path: str) -> List[Dict[str, Any]]:
        findings = []
        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("--"):
                continue

            # Legacy clock edge syntax: clk'event and clk = '1'
            if re.search(r"\b\w+'event\s+and\s+\w+\s*=\s*'1'", stripped, re.IGNORECASE):
                findings.append({
                    "rule_id": "VHDL-CLK-EDGE",
                    "rule_name": "Legacy Clock Edge Expression",
                    "language": "VHDL",
                    "severity": SEV_INFO,
                    "file": rel_path,
                    "line": i,
                    "evidence": stripped,
                    "explanation": "Using clk'event and clk='1' is deprecated in favor of standard IEEE rising_edge() function.",
                    "recommendation": "Replace with 'rising_edge(clk)' from IEEE.std_logic_1164.",
                    "is_misra_inspired": False,
                })

        return findings

    def check_project(self, file_records: List[Dict[str, Any]], target_language: Optional[str] = None) -> Dict[str, Any]:
        """Check all repository files against coding standards."""
        all_findings = []
        rule_counts: Dict[str, int] = {}
        severity_counts = {SEV_ERROR: 0, SEV_WARNING: 0, SEV_INFO: 0}
        language_counts: Dict[str, int] = {}

        for rec in file_records:
            if rec.get("is_config_file") or rec.get("is_documentation"):
                continue
            rel_path = rec.get("relative_path")
            lang = rec.get("language", "Unknown")
            if not rel_path:
                continue

            if target_language and lang != target_language:
                continue

            abs_path = self.workspace_path / rel_path
            findings = self.check_file(str(abs_path), rel_path, lang)
            for f in findings:
                all_findings.append(f)
                sev = f.get("severity", SEV_INFO)
                severity_counts[sev] = severity_counts.get(sev, 0) + 1
                rid = f.get("rule_id", "GENERAL")
                rule_counts[rid] = rule_counts.get(rid, 0) + 1
                flang = f.get("language", lang)
                language_counts[flang] = language_counts.get(flang, 0) + 1

        return {
            "total_violations": len(all_findings),
            "severity_summary": severity_counts,
            "language_summary": language_counts,
            "rule_summary": rule_counts,
            "violations": all_findings,
            "disclaimer": "C/C++ rules are static heuristics inspired by MISRA guidelines; not certified MISRA compliance.",
        }
