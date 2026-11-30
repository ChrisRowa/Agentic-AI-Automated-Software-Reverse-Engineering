"""
Evidence-Based Static Security Scanner for Software Reverse Engineering.
Performs pattern-based security analysis across multi-language source repositories.
All findings are evidence-linked with file path, line number, matched snippet,
rule ID, severity, and remediation guidance.
Never executes source code.
"""
import re
from pathlib import Path
from typing import Dict, Any, List, Optional
import structlog

logger = structlog.get_logger(__name__)

# Severity levels
CRITICAL = "CRITICAL"
HIGH = "HIGH"
MEDIUM = "MEDIUM"
LOW = "LOW"
INFO = "INFO"

# Rule Definitions
SECURITY_RULES = [
    # ── Universal / Credential Rules ──────────────────────────────────────────
    {
        "id": "SEC-CRED-001",
        "name": "Hardcoded Password / Secret",
        "category": "Hardcoded Secrets",
        "severity": HIGH,
        "languages": ["*"],
        "pattern": r'(?i)(?:password|passwd|pwd|secret|api[_-]?key|auth[_-]?token)\s*=\s*["\']([^"\'\s]{8,})["\']',
        "description": "Potential hardcoded credential or secret detected in source file.",
        "recommendation": "Move sensitive credentials to external environment variables or a secure secret manager.",
        "confidence": "HIGH",
    },
    {
        "id": "SEC-CRED-002",
        "name": "Hardcoded Private Key / Certificate",
        "category": "Cryptographic Secrets",
        "severity": CRITICAL,
        "languages": ["*"],
        "pattern": r'-----BEGIN\s+(?:RSA|OPENSSH|DSA|EC|PGP)?\s*PRIVATE\s+KEY-----',
        "description": "Embedded private encryption key detected directly in source code.",
        "recommendation": "Remove embedded private keys immediately. Revoke the exposed key and store via key management services.",
        "confidence": "CONFIRMED",
    },

    # ── Python Specific Rules ────────────────────────────────────────────────
    {
        "id": "SEC-PY-001",
        "name": "Dynamic Code Execution (eval/exec)",
        "category": "Code Injection",
        "severity": CRITICAL,
        "languages": ["Python"],
        "pattern": r'\b(?:eval|exec)\s*\(',
        "description": "Use of eval() or exec() allows execution of arbitrary code if passed user-controllable input.",
        "recommendation": "Avoid dynamic code execution. Use ast.literal_eval() for safe literal evaluation or structured dispatchers.",
        "confidence": "HIGH",
    },
    {
        "id": "SEC-PY-002",
        "name": "Unsafe Deserialization (pickle)",
        "category": "Deserialization",
        "severity": HIGH,
        "languages": ["Python"],
        "pattern": r'\bpickle\.(?:loads?|Unpickler)\s*\(',
        "description": "Python pickle deserialization can execute arbitrary code embedded in pickled objects.",
        "recommendation": "Use safer data interchange formats like JSON, protocol buffers, or cryptography-verified signing.",
        "confidence": "HIGH",
    },
    {
        "id": "SEC-PY-003",
        "name": "Command Injection via Shell",
        "category": "Command Injection",
        "severity": HIGH,
        "languages": ["Python"],
        "pattern": r'(?:\bos\.system\s*\(|\bsubprocess\.(?:call|Popen|run)\s*\([^)]*shell\s*=\s*True)',
        "description": "Executing system commands through a shell enables command injection if arguments are unescaped.",
        "recommendation": "Pass command arguments as an array/list with shell=False, avoiding string concatenation.",
        "confidence": "HIGH",
    },
    {
        "id": "SEC-PY-004",
        "name": "Weak Cryptographic Hash (MD5/SHA1)",
        "category": "Weak Cryptography",
        "severity": MEDIUM,
        "languages": ["Python"],
        "pattern": r'\bhashlib\.(?:md5|sha1)\s*\(',
        "description": "MD5 and SHA-1 have known collision vulnerabilities and must not be used for security purposes.",
        "recommendation": "Upgrade to SHA-256, SHA-3, or password-hashing algorithms like bcrypt / Argon2.",
        "confidence": "HIGH",
    },
    {
        "id": "SEC-PY-005",
        "name": "Potential SQL Injection in Query Construction",
        "category": "SQL Injection",
        "severity": HIGH,
        "languages": ["Python"],
        "pattern": r'(?i)(?:select|insert|update|delete)\s+.*(?:%s|\.format\s*\(|f["\'].*\{)',
        "description": "SQL query formed using string formatting or interpolation rather than parameterized queries.",
        "recommendation": "Use parameterized queries or ORM query builders to prevent SQL injection.",
        "confidence": "MEDIUM",
    },

    # ── JavaScript / TypeScript Specific Rules ───────────────────────────────
    {
        "id": "SEC-JS-001",
        "name": "DOM-Based Cross-Site Scripting (XSS)",
        "category": "Cross-Site Scripting",
        "severity": HIGH,
        "languages": ["JavaScript", "TypeScript"],
        "pattern": r'\b(?:innerHTML|outerHTML)\s*=|document\.write\s*\(|dangerouslySetInnerHTML',
        "description": "Assigning unescaped content to innerHTML/outerHTML or using document.write can lead to DOM XSS.",
        "recommendation": "Use textContent, innerText, or a sanitization library like DOMPurify.",
        "confidence": "HIGH",
    },
    {
        "id": "SEC-JS-002",
        "name": "JavaScript eval() Usage",
        "category": "Code Injection",
        "severity": CRITICAL,
        "languages": ["JavaScript", "TypeScript"],
        "pattern": r'\beval\s*\(',
        "description": "JavaScript eval() executes arbitrary strings as code in the current scope.",
        "recommendation": "Refactor code to use JSON.parse() or structured object lookups instead of eval().",
        "confidence": "HIGH",
    },

    # ── Java Specific Rules ──────────────────────────────────────────────────
    {
        "id": "SEC-JAVA-001",
        "name": "Java Command Execution",
        "category": "Command Injection",
        "severity": HIGH,
        "languages": ["Java"],
        "pattern": r'Runtime\.getRuntime\(\)\.exec\s*\(|ProcessBuilder\s*\(',
        "description": "Executing system commands directly may expose the application to command injection.",
        "recommendation": "Sanitize and validate all command arguments, and restrict execution privileges.",
        "confidence": "MEDIUM",
    },
    {
        "id": "SEC-JAVA-002",
        "name": "Weak Hash Algorithm in Java",
        "category": "Weak Cryptography",
        "severity": MEDIUM,
        "languages": ["Java"],
        "pattern": r'MessageDigest\.getInstance\s*\(\s*["\'](MD5|SHA-1)["\']\s*\)',
        "description": "MD5 and SHA-1 instances are insecure for cryptographic signatures and password storage.",
        "recommendation": "Use SHA-256 or stronger digest algorithms.",
        "confidence": "CONFIRMED",
    },

    # ── C / C++ Specific Rules ───────────────────────────────────────────────
    {
        "id": "SEC-C-001",
        "name": "Banned Unsafe Function: gets()",
        "category": "Buffer Overflow",
        "severity": CRITICAL,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "pattern": r'\bgets\s*\(',
        "description": "gets() does not check buffer boundaries and was removed from the C standard due to guaranteed buffer overflows.",
        "recommendation": "Replace gets() with fgets() specifying a buffer length limit.",
        "confidence": "CONFIRMED",
    },
    {
        "id": "SEC-C-002",
        "name": "Potential Unbounded Buffer Copy: strcpy / strcat",
        "category": "Buffer Overflow",
        "severity": HIGH,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "pattern": r'\b(?:strcpy|strcat)\s*\(',
        "description": "strcpy/strcat do not check destination buffer bounds, risking memory corruption.",
        "recommendation": "Use strncpy, strncat, snprintf, or safer string container classes (e.g., std::string).",
        "confidence": "HIGH",
    },
    {
        "id": "SEC-C-003",
        "name": "Unbounded String Formatting: sprintf",
        "category": "Buffer Overflow",
        "severity": HIGH,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "pattern": r'\bsprintf\s*\(',
        "description": "sprintf lacks destination length checks, risking buffer overflow.",
        "recommendation": "Use snprintf() specifying the destination buffer maximum capacity.",
        "confidence": "HIGH",
    },
]


class SecurityScanner:
    """Static security scanner for analyzed repositories."""

    def __init__(self, workspace_path: str):
        self.workspace_path = Path(workspace_path)

    def scan_file(self, file_path: str, relative_path: str, language: str) -> List[Dict[str, Any]]:
        """Scan a single file against security rules."""
        findings = []
        p = Path(file_path)
        if not p.exists() or not p.is_file():
            return findings

        try:
            content = p.read_text(encoding="utf-8", errors="ignore")
        except Exception as e:
            logger.warning("Failed to read file for security scan", file=relative_path, error=str(e))
            return findings

        lines = content.splitlines()

        for rule in SECURITY_RULES:
            # Check language applicability
            langs = rule["languages"]
            if "*" not in langs and language not in langs:
                continue

            regex = re.compile(rule["pattern"])
            for line_no, line in enumerate(lines, start=1):
                # Ignore comment lines for credentials heuristic to prevent false positives in docstrings
                stripped = line.strip()
                if rule["id"] == "SEC-CRED-001" and (stripped.startswith("#") or stripped.startswith("//") or stripped.startswith("*")):
                    continue

                m = regex.search(line)
                if m:
                    # Obfuscate matched credentials thoroughly in evidence
                    evidence_text = line.strip()
                    if rule["id"] == "SEC-CRED-001":
                        evidence_text = re.sub(
                            r'((?:api[_-]?key|secret|password|token|auth[_-]?token|access[_-]?token)\s*[:=]\s*["\'])([^"\']+)(["\'])',
                            r'\1****\3',
                            evidence_text,
                            flags=re.IGNORECASE
                        )
                        evidence_text = re.sub(
                            r'(=[\s]*["\'])([^"\']+)(["\'])',
                            r'\1****\3',
                            evidence_text
                        )
                    elif rule["id"] == "SEC-CRED-002":
                        evidence_text = re.sub(
                            r'-----BEGIN\s+[A-Z0-9_-]+\s+PRIVATE\s+KEY-----.*',
                            '-----BEGIN PRIVATE KEY----- [MASKED PRIVATE KEY: ****]',
                            evidence_text,
                            flags=re.IGNORECASE
                        )
                        if "PRIVATE KEY" in evidence_text.upper():
                            evidence_text = "-----BEGIN PRIVATE KEY----- [MASKED PRIVATE KEY: ****]"

                    findings.append({
                        "rule_id": rule["id"],
                        "rule_name": rule["name"],
                        "category": rule["category"],
                        "severity": rule["severity"],
                        "confidence": rule["confidence"],
                        "file": relative_path.replace("\\", "/"),
                        "line": line_no,
                        "evidence": evidence_text[:200],
                        "description": rule["description"],
                        "recommendation": rule["recommendation"],
                    })

        return findings

    def scan_project(self, file_records: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Scan all repository files and aggregate findings."""
        all_findings = []
        severity_counts = {CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0, INFO: 0}
        category_counts: Dict[str, int] = {}

        for rec in file_records:
            if rec.get("is_config_file") or rec.get("is_documentation"):
                continue
            rel_path = rec.get("relative_path")
            lang = rec.get("language", "Unknown")
            if not rel_path:
                continue

            abs_path = self.workspace_path / rel_path
            findings = self.scan_file(str(abs_path), rel_path, lang)
            for f in findings:
                all_findings.append(f)
                sev = f.get("severity", LOW)
                severity_counts[sev] = severity_counts.get(sev, 0) + 1
                cat = f.get("category", "General")
                category_counts[cat] = category_counts.get(cat, 0) + 1

        return {
            "total_findings": len(all_findings),
            "severity_summary": severity_counts,
            "category_summary": category_counts,
            "findings": all_findings,
            "scanner_version": "1.0.0-evidence-based",
        }
