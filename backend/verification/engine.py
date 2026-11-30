"""
Unified Multi-Language Verification Subsystem for Reverse Engineering.
Implements modular rule registries, severity models, configurable profiles,
and evidence-linked static code analysis across Python, C, C++, Java, JS, TS, Ada, VHDL.
All checks are strictly static — never executes user repository code.
"""
import re
from pathlib import Path
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass, asdict
import structlog

logger = structlog.get_logger(__name__)

# Severity Levels
CRITICAL = "CRITICAL"
HIGH = "HIGH"
MEDIUM = "MEDIUM"
LOW = "LOW"
INFO = "INFO"
WARNING = "WARNING"

# Rule Categories
CAT_SECURITY = "Security & Vulnerabilities"
CAT_MEMORY = "Memory & Safety"
CAT_STANDARDS = "Coding Standards & Style"
CAT_MAINTAINABILITY = "Maintainability & Clean Code"
CAT_RESOURCES = "Resource Management"
CAT_ERROR_HANDLING = "Error & Exception Handling"

# Profiles
PROFILE_ALL = "all"
PROFILE_SECURITY = "security_focused"
PROFILE_QUALITY = "general_quality"
PROFILE_MISRA = "misra_inspired"


@dataclass
class VerificationFinding:
    """Standardized finding model across all verification rules."""
    rule_id: str
    rule_name: str
    category: str
    profile: str
    language: str
    severity: str
    file: str
    line_start: int
    line_end: Optional[int]
    evidence: str
    explanation: str
    why_it_matters: str
    recommendation: str
    confidence: str  # CONFIRMED | HIGH | MEDIUM | HEURISTIC
    is_misra_inspired: bool
    tool_support: str  # AST_VERIFIED | PATTERN_HEURISTIC | REGEX_STATIC

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ─────────────────────────────────────────────────────────────────────────────
# Master Verification Rule Registry
# ─────────────────────────────────────────────────────────────────────────────

VERIFICATION_RULES: List[Dict[str, Any]] = [
    # ── Universal Credential & Secret Rules ───────────────────────────────────
    {
        "id": "SEC-CRED-001",
        "name": "Hardcoded Password / Secret",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["*"],
        "severity": HIGH,
        "confidence": "HIGH",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'(?i)(?:password|passwd|pwd|secret|api[_-]?key|auth[_-]?token)\s*=\s*["\']([^"\'\s]{8,})["\']',
        "explanation": "Potential hardcoded credential or secret detected in source file.",
        "why_it_matters": "Hardcoded credentials in repositories can be extracted by attackers and lead to unauthorized access.",
        "recommendation": "Move secrets to external environment variables or a key vault service.",
    },
    {
        "id": "SEC-CRED-002",
        "name": "Hardcoded Private Key / Certificate",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["*"],
        "severity": CRITICAL,
        "confidence": "CONFIRMED",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'-----BEGIN\s+(?:RSA|OPENSSH|DSA|EC|PGP)?\s*PRIVATE\s+KEY-----',
        "explanation": "Embedded cryptographic private key detected directly in source code.",
        "why_it_matters": "Exposing private keys compromises identity verification, TLS encryption, and secure communications.",
        "recommendation": "Immediately revoke and rotate the private key and manage it using a Hardware Security Module (HSM) or Secret Manager.",
    },

    # ── Python Rules ──────────────────────────────────────────────────────────
    {
        "id": "PEP8-E501",
        "name": "Line Too Long (>120 chars)",
        "category": CAT_STANDARDS,
        "profile": PROFILE_QUALITY,
        "languages": ["Python"],
        "severity": INFO,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": None,  # Checked via line length
        "explanation": "Line width exceeds maximum recommended width of 120 characters.",
        "why_it_matters": "Excessively long lines reduce code readability and cause horizontal scrolling on diff viewers.",
        "recommendation": "Break long expressions or strings across multiple lines using parentheses or implicit line continuation.",
    },
    {
        "id": "PEP8-E722",
        "name": "Bare Exception Handler",
        "category": CAT_ERROR_HANDLING,
        "profile": PROFILE_QUALITY,
        "languages": ["Python"],
        "severity": WARNING,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'^\s*except\s*:',
        "explanation": "Catching bare 'except:' catches SystemExit, KeyboardInterrupt, and all exceptions indiscriminately.",
        "why_it_matters": "Prevents normal process interruption (Ctrl+C) and hides critical bugs by swallowing all failures.",
        "recommendation": "Catch explicit exception types, e.g. 'except Exception:' or domain-specific exceptions.",
    },
    {
        "id": "PY-MUT-001",
        "name": "Mutable Default Argument",
        "category": CAT_MAINTAINABILITY,
        "profile": PROFILE_QUALITY,
        "languages": ["Python"],
        "severity": WARNING,
        "confidence": "HIGH",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'def\s+[a-zA-Z0-9_]+\s*\([^)]*=\s*(\[\]|\{\})',
        "explanation": "Function defined with mutable default argument (list or dictionary literal).",
        "why_it_matters": "Default arguments in Python are instantiated once at module load time; all calls share the same mutable instance.",
        "recommendation": "Default to None and instantiate a fresh container inside the function body.",
    },
    {
        "id": "PEP8-F403",
        "name": "Wildcard Import",
        "category": CAT_STANDARDS,
        "profile": PROFILE_QUALITY,
        "languages": ["Python"],
        "severity": WARNING,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'from\s+[a-zA-Z0-9_.]+\s+import\s+\*',
        "explanation": "'from module import *' imports all public symbols into the local namespace.",
        "why_it_matters": "Pollutes the module namespace, obscures where names originate, and defeats static analysis tools.",
        "recommendation": "Import specific symbols or import the module itself.",
    },
    {
        "id": "SEC-PY-001",
        "name": "Dynamic Code Execution (eval/exec)",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["Python"],
        "severity": CRITICAL,
        "confidence": "HIGH",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'\b(?:eval|exec)\s*\(',
        "explanation": "Direct invocation of Python's dynamic code execution builtins eval() or exec().",
        "why_it_matters": "If untrusted input reaches eval/exec, arbitrary system commands and Python code will be executed.",
        "recommendation": "Avoid dynamic code execution. Use ast.literal_eval() for safe literal parsing or dictionary dispatch.",
    },
    {
        "id": "SEC-PY-002",
        "name": "Unsafe Deserialization (pickle)",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["Python"],
        "severity": HIGH,
        "confidence": "HIGH",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'\bpickle\.(?:loads?|Unpickler)\s*\(',
        "explanation": "Use of Python's standard pickle module for deserialization.",
        "why_it_matters": "Pickle streams can contain serialized bytecode instructions that execute arbitrary shell commands upon unpickling.",
        "recommendation": "Use secure interchange formats such as JSON, Protocol Buffers, or cryptographically signed payloads.",
    },
    {
        "id": "SEC-PY-003",
        "name": "Command Injection via Shell",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["Python"],
        "severity": HIGH,
        "confidence": "HIGH",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'(?:\bos\.system\s*\(|\bsubprocess\.(?:call|Popen|run)\s*\([^)]*shell\s*=\s*True)',
        "explanation": "Subprocess executed with shell=True or direct os.system() invocation.",
        "why_it_matters": "Passing unvalidated arguments to a shell allows command chaining via separators like ';', '&&', or '`'.",
        "recommendation": "Pass command arguments as an array/list with shell=False.",
    },
    {
        "id": "SEC-PY-004",
        "name": "Weak Cryptographic Hash (MD5/SHA1)",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["Python"],
        "severity": MEDIUM,
        "confidence": "HIGH",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'\bhashlib\.(?:md5|sha1)\s*\(',
        "explanation": "Invocation of MD5 or SHA-1 cryptographic hash functions.",
        "why_it_matters": "Collision attacks exist against MD5 and SHA-1; they must not be used for cryptographic integrity or signatures.",
        "recommendation": "Upgrade to SHA-256 (hashlib.sha256) or password hashing libraries (bcrypt, Argon2).",
    },
    {
        "id": "SEC-PY-005",
        "name": "Potential SQL Injection in Query Construction",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["Python"],
        "severity": HIGH,
        "confidence": "MEDIUM",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'(?i)(?:select|insert|update|delete)\s+.*(?:%s|\.format\s*\(|f["\'].*\{)',
        "explanation": "SQL statement constructed using Python string formatting rather than parameterized parameters.",
        "why_it_matters": "Allows SQL injection where untrusted data alters the semantics of database queries.",
        "recommendation": "Use parameterized queries or ORM query abstractions.",
    },
    {
        "id": "RES-PY-001",
        "name": "Unmanaged File Resource (open without with)",
        "category": CAT_RESOURCES,
        "profile": PROFILE_QUALITY,
        "languages": ["Python"],
        "severity": LOW,
        "confidence": "MEDIUM",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'^\s*[a-zA-Z0-9_]+\s*=\s*open\s*\(',
        "explanation": "File opened via open() without a context manager ('with' statement).",
        "why_it_matters": "If an exception occurs before close() is called, the file descriptor remains leaked until garbage collection.",
        "recommendation": "Use 'with open(...) as f:' to ensure deterministic resource cleanup.",
    },

    # ── C / C++ Rules (MISRA-Inspired & Memory Safety) ────────────────────────
    {
        "id": "MISRA-C-15.1",
        "name": "Prohibited goto Statement",
        "category": CAT_STANDARDS,
        "profile": PROFILE_MISRA,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "severity": WARNING,
        "confidence": "CONFIRMED",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": True,
        "pattern": r'\bgoto\s+[A-Za-z0-9_]+\s*;',
        "explanation": "MISRA-inspired heuristic: Use of unconditional jump statement 'goto'.",
        "why_it_matters": "Unrestricted jumps violate structured programming principles and complicate static control-flow analysis.",
        "recommendation": "Refactor control flow using structured loops, break/continue, or helper functions.",
    },
    {
        "id": "MISRA-C-15.6",
        "name": "Compound Statement Missing Braces (MISRA-Inspired Heuristic)",
        "category": CAT_STANDARDS,
        "profile": PROFILE_MISRA,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "severity": INFO,
        "confidence": "HIGH",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": True,
        "pattern": r'^\s*(?:if|for|while)\s*\(',
        "explanation": "MISRA-inspired heuristic: The body of an iteration or selection statement (if, for, while) is not enclosed in braces { }.",
        "why_it_matters": "Omitting explicit braces on control bodies creates severe maintenance vulnerabilities (such as accidental logic changes or dangling-else ambiguities when statements are subsequently added). Note: This is a static heuristic inspecting single-line and multiline control bodies.",
        "recommendation": "Enclose the body of all if, else, for, while, and do-while statements in explicit compound braces { }.",
    },
    {
        "id": "SEC-C-001",
        "name": "Banned Unsafe Function: gets()",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "severity": CRITICAL,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'\bgets\s*\(',
        "explanation": "gets() is intrinsically unsafe and was deprecated in C99 and removed from C11.",
        "why_it_matters": "gets() provides no mechanism to prevent reading past the buffer boundary, guaranteeing stack buffer overflows.",
        "recommendation": "Replace gets() with fgets() specifying a maximum buffer length.",
    },
    {
        "id": "SEC-C-002",
        "name": "Unbounded Buffer Copy: strcpy / strcat",
        "category": CAT_MEMORY,
        "profile": PROFILE_SECURITY,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "severity": HIGH,
        "confidence": "HIGH",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'\b(?:strcpy|strcat)\s*\(',
        "explanation": "Standard string copying without explicit buffer bounds checking.",
        "why_it_matters": "Source strings larger than destination buffers trigger memory corruption and code execution vulnerabilities.",
        "recommendation": "Use bounded alternatives: strncpy, strncat, snprintf, or C++ std::string.",
    },
    {
        "id": "SEC-C-003",
        "name": "Unbounded String Formatting: sprintf",
        "category": CAT_MEMORY,
        "profile": PROFILE_SECURITY,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "severity": HIGH,
        "confidence": "HIGH",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'\bsprintf\s*\(',
        "explanation": "sprintf() formats data into a buffer without taking a destination size parameter.",
        "why_it_matters": "Exceeding the buffer capacity overwrites adjacent stack or heap memory.",
        "recommendation": "Use snprintf() specifying the destination buffer maximum capacity.",
    },
    {
        "id": "MEM-C-001",
        "name": "Dynamic Memory Allocation Site (Requires NULL Check & Deterministic Free)",
        "category": CAT_MEMORY,
        "profile": PROFILE_MISRA,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "severity": LOW,
        "confidence": "HEURISTIC",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": True,
        "pattern": r'\b[a-zA-Z0-9_]+\s*=\s*(?:\([a-zA-Z0-9_ *]+\)\s*)?malloc\s*\(',
        "explanation": "Heuristic detection: Dynamic heap memory allocated via malloc(). Static pattern analysis flags dynamic allocation sites to ensure developers verify the return pointer is checked against NULL and deterministically deallocated.",
        "why_it_matters": "Raw dynamic allocation does not verify whether the return value is validated against NULL. Unchecked allocations cause null pointer dereferences on memory exhaustion, and missing deallocation causes heap memory leaks. Note: This heuristic flags the allocation site for review; it does not claim to prove whether a subsequent NULL check is present or absent in all control paths.",
        "recommendation": "Verify that the returned pointer is immediately validated against NULL before dereferencing, and ensure free() is called along all exit paths. In C++, prefer RAII abstractions (e.g. std::unique_ptr, std::vector) over raw malloc().",
    },
    {
        "id": "PTR-C-001",
        "name": "Pointer Freed Without Immediate Nullification (Defensive Hygiene)",
        "category": CAT_MEMORY,
        "profile": PROFILE_MISRA,
        "languages": ["C", "C++", "C/C++ Header", "C++ Header"],
        "severity": INFO,
        "confidence": "HEURISTIC",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": True,
        "pattern": r'\bfree\s*\(\s*([a-zA-Z0-9_]+)\s*\)\s*;',
        "explanation": "Defensive programming heuristic: A pointer is deallocated via free() without resetting the variable to NULL on the same line or in immediate proximity.",
        "why_it_matters": "Immediately setting a pointer to NULL after freeing (ptr = NULL) is a recognized defensive programming practice that prevents accidental dangling pointer reuse. Note: Absence of immediate nullification does NOT constitute proof of an active use-after-free defect, but rather highlights a lack of defensive nullification hygiene.",
        "recommendation": "Defensively assign the pointer to NULL immediately after calling free(ptr), or utilize RAII smart pointers in C++.",
    },

    # ── Java Rules ────────────────────────────────────────────────────────────
    {
        "id": "JAVA-EMPTY-CATCH",
        "name": "Swallowed Exception in Empty Catch Block",
        "category": CAT_ERROR_HANDLING,
        "profile": PROFILE_QUALITY,
        "languages": ["Java"],
        "severity": WARNING,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'catch\s*\([^)]+\)\s*\{\s*\}',
        "explanation": "Empty catch block silently ignores thrown exceptions.",
        "why_it_matters": "Masks operational failures and prevents diagnosis of system defects.",
        "recommendation": "Log the exception using a logger framework or rethrow wrapped in a runtime exception.",
    },
    {
        "id": "JAVA-STDOUT",
        "name": "Direct System.out Printing",
        "category": CAT_MAINTAINABILITY,
        "profile": PROFILE_QUALITY,
        "languages": ["Java"],
        "severity": INFO,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'System\.out\.print',
        "explanation": "System.out.println() used directly instead of a structured logging framework.",
        "why_it_matters": "Direct console printing cannot be configured by log level, redirected, or filtered in production environments.",
        "recommendation": "Use a structured logger such as SLF4J (logger.info / logger.error).",
    },
    {
        "id": "SEC-JAVA-001",
        "name": "Java Command Execution",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["Java"],
        "severity": HIGH,
        "confidence": "MEDIUM",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'Runtime\.getRuntime\(\)\.exec\s*\(|ProcessBuilder\s*\(',
        "explanation": "Process execution initiated via Runtime.exec() or ProcessBuilder.",
        "why_it_matters": "Command string concatenation risks command injection if user parameters are unescaped.",
        "recommendation": "Avoid system execution; if necessary, use ProcessBuilder with discrete token arrays.",
    },
    {
        "id": "SEC-JAVA-002",
        "name": "Weak Hash Algorithm in Java (MD5/SHA-1)",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["Java"],
        "severity": MEDIUM,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'MessageDigest\.getInstance\s*\(\s*["\'](MD5|SHA-1)["\']\s*\)',
        "explanation": "MessageDigest instantiated with MD5 or SHA-1 algorithm.",
        "why_it_matters": "Weak hashing algorithms allow preimage and collision attacks.",
        "recommendation": "Use MessageDigest.getInstance(\"SHA-256\") or higher.",
    },
    {
        "id": "RES-JAVA-001",
        "name": "Stream Opened Without Try-With-Resources",
        "category": CAT_RESOURCES,
        "profile": PROFILE_QUALITY,
        "languages": ["Java"],
        "severity": LOW,
        "confidence": "HEURISTIC",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'^\s*(?:FileInputStream|FileOutputStream|FileReader|FileWriter)\s+[a-zA-Z0-9_]+\s*=\s*new',
        "explanation": "File stream instantiated outside a try-with-resources statement.",
        "why_it_matters": "May cause unclosed file descriptor leaks if exceptions interrupt the block.",
        "recommendation": "Enclose AutoCloseable streams within try (FileInputStream fis = new ...) { ... }.",
    },

    # ── JavaScript / TypeScript Rules ─────────────────────────────────────────
    {
        "id": "JS-NO-VAR",
        "name": "Use of 'var' Keyword",
        "category": CAT_STANDARDS,
        "profile": PROFILE_QUALITY,
        "languages": ["JavaScript", "TypeScript"],
        "severity": WARNING,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'^\s*var\s+[a-zA-Z_$]',
        "explanation": "Variable declared using 'var' keyword instead of 'let' or 'const'.",
        "why_it_matters": "'var' declarations are function-scoped and hoisted, frequently causing variable shadowing and closure bugs.",
        "recommendation": "Use 'const' for immutable bindings and 'let' for reassignable variables.",
    },
    {
        "id": "JS-EQEQEQ",
        "name": "Loose Equality Operator (==)",
        "category": CAT_STANDARDS,
        "profile": PROFILE_QUALITY,
        "languages": ["JavaScript", "TypeScript"],
        "severity": INFO,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'[^=!]==[^=]',
        "explanation": "Equality comparison using '==' instead of strict '===' operator.",
        "why_it_matters": "Loose equality performs complex implicit type coercion (e.g. '' == 0 is true, null == undefined is true).",
        "recommendation": "Use strict equality '===' and inequality '!=='.",
    },
    {
        "id": "SEC-JS-001",
        "name": "DOM-Based Cross-Site Scripting (XSS)",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["JavaScript", "TypeScript"],
        "severity": HIGH,
        "confidence": "HIGH",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r'\b(?:innerHTML|outerHTML)\s*=|document\.write\s*\(|dangerouslySetInnerHTML',
        "explanation": "Direct assignment of HTML markup to DOM elements or use of document.write().",
        "why_it_matters": "Untrusted strings assigned to innerHTML will execute embedded script tags or event handlers.",
        "recommendation": "Use textContent/innerText, or sanitize input using DOMPurify.",
    },
    {
        "id": "SEC-JS-002",
        "name": "JavaScript eval() Usage",
        "category": CAT_SECURITY,
        "profile": PROFILE_SECURITY,
        "languages": ["JavaScript", "TypeScript"],
        "severity": CRITICAL,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'\beval\s*\(',
        "explanation": "Invocation of JavaScript built-in eval() function.",
        "why_it_matters": "eval() evaluates strings in the local execution context, enabling client-side injection and remote code execution.",
        "recommendation": "Refactor to use JSON.parse() or structured dispatcher objects.",
    },
    {
        "id": "TS-NO-ANY",
        "name": "Explicit 'any' Type Usage",
        "category": CAT_MAINTAINABILITY,
        "profile": PROFILE_QUALITY,
        "languages": ["TypeScript"],
        "severity": INFO,
        "confidence": "HIGH",
        "tool_support": "PATTERN_HEURISTIC",
        "is_misra_inspired": False,
        "pattern": r':\s*any\b',
        "explanation": "Explicit use of the 'any' type escape hatch in TypeScript.",
        "why_it_matters": "Using 'any' disables type checking and intellisense, defeating the benefits of TypeScript.",
        "recommendation": "Use specific interface/type definitions, generics, or 'unknown' with type narrowing.",
    },

    # ── Ada Rules ─────────────────────────────────────────────────────────────
    {
        "id": "ADA-UNCHECKED-CONV",
        "name": "Use of Unchecked Conversion",
        "category": CAT_MEMORY,
        "profile": PROFILE_QUALITY,
        "languages": ["Ada"],
        "severity": WARNING,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r'\bAda\.Unchecked_Conversion\b|\bUnchecked_Conversion\b',
        "explanation": "Use of Ada's Unchecked_Conversion generic to bypass strong typing.",
        "why_it_matters": "Bypasses Ada's safety guarantees and can cause memory corruption if source and target representations mismatch.",
        "recommendation": "Validate size and representation compatibility or use standard representation clauses.",
    },

    # ── VHDL Rules ────────────────────────────────────────────────────────────
    {
        "id": "VHDL-CLK-EDGE",
        "name": "Legacy Clock Edge Expression",
        "category": CAT_STANDARDS,
        "profile": PROFILE_QUALITY,
        "languages": ["VHDL"],
        "severity": INFO,
        "confidence": "CONFIRMED",
        "tool_support": "REGEX_STATIC",
        "is_misra_inspired": False,
        "pattern": r"\b\w+'event\s+and\s+\w+\s*=\s*'1'",
        "explanation": "Use of legacy clock edge condition instead of standard IEEE rising_edge().",
        "why_it_matters": "clk'event and clk='1' does not check for transitions from '0' to '1' exclusively in multi-value logic.",
        "recommendation": "Replace with 'rising_edge(clk)' from IEEE.std_logic_1164.",
    },
]


class MultiLanguageVerificationEngine:
    """Unified verification engine executing modular rules across repositories."""

    def __init__(self, workspace_path: str):
        self.workspace_path = Path(workspace_path)

    def verify_file(
        self,
        file_path: str,
        relative_path: str,
        language: str,
        profile: str = PROFILE_ALL,
    ) -> List[VerificationFinding]:
        """Run all applicable verification rules against a single file."""
        findings: List[VerificationFinding] = []
        p = Path(file_path)
        if not p.exists() or not p.is_file():
            return findings

        try:
            content = p.read_text(encoding="utf-8", errors="ignore")
        except Exception as e:
            logger.warning("File read failure in verification", file=relative_path, error=str(e))
            return findings

        lines = content.splitlines()

        for rule in VERIFICATION_RULES:
            # Language match check
            langs = rule["languages"]
            if "*" not in langs and language not in langs:
                continue

            # Profile filter check
            if profile != PROFILE_ALL:
                rule_profile = rule.get("profile")
                if rule_profile != profile:
                    # In misra profile, include misra_inspired rules regardless of primary profile
                    if profile == PROFILE_MISRA and not rule.get("is_misra_inspired"):
                        continue
                    elif profile != PROFILE_MISRA:
                        continue

            rule_id = rule["id"]
            regex = re.compile(rule["pattern"]) if rule.get("pattern") else None

            # Special case: line width rule
            if rule_id == "PEP8-E501":
                for idx, line in enumerate(lines, start=1):
                    raw = line.rstrip()
                    if len(raw) > 120:
                        findings.append(self._create_finding(rule, relative_path, idx, idx, raw[:100] + "..."))
                continue

            # Special case: MISRA-C-15.6 compound statement braces (multiline & comment aware)
            if rule_id == "MISRA-C-15.6":
                findings.extend(self._check_misra_c_15_6(lines, relative_path, rule))
                continue

            if not regex:
                continue

            for idx, line in enumerate(lines, start=1):
                stripped = line.strip()

                # Comment filters for heuristic rules
                if rule_id in ("SEC-CRED-001", "SEC-CRED-002", "MISRA-C-15.1", "JS-NO-VAR", "MEM-C-001", "PTR-C-001"):
                    if stripped.startswith(("#", "//", "*", "--", "/*")):
                        continue

                m = regex.search(line)
                if m:
                    evidence_text = stripped
                    # Obfuscate credentials thoroughly
                    if rule_id == "SEC-CRED-001":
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
                    elif rule_id == "SEC-CRED-002":
                        evidence_text = re.sub(
                            r'-----BEGIN\s+[A-Z0-9_-]+\s+PRIVATE\s+KEY-----.*',
                            '-----BEGIN PRIVATE KEY----- [MASKED PRIVATE KEY: ****]',
                            evidence_text,
                            flags=re.IGNORECASE
                        )
                        if "PRIVATE KEY" in evidence_text.upper():
                            evidence_text = "-----BEGIN PRIVATE KEY----- [MASKED PRIVATE KEY: ****]"

                    findings.append(self._create_finding(rule, relative_path, idx, idx, evidence_text[:200]))

        return findings

    def _check_misra_c_15_6(
        self, lines: List[str], relative_path: str, rule: Dict[str, Any]
    ) -> List[VerificationFinding]:
        """
        Check for unbraced compound statements in C/C++:
        Handles single-line unbraced (if (c) stmt;), multiline unbraced (if (c)\\n stmt;),
        nested control structures, and ignores comments and braced blocks.
        """
        findings: List[VerificationFinding] = []
        in_block_comment = False

        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()

            # Handle block comments
            if "/*" in stripped and "*/" in stripped:
                stripped = re.sub(r'/\*.*?\*/', '', stripped).strip()
            elif "/*" in stripped:
                in_block_comment = True
                continue
            elif "*/" in stripped:
                in_block_comment = False
                continue

            if in_block_comment or stripped.startswith("//") or stripped.startswith("*"):
                continue

            # Strip trailing line comments
            stripped = re.sub(r'//.*$', '', stripped).strip()
            if not stripped:
                continue

            # Check if line begins with a control statement: if, for, while
            m = re.match(r'^(?:if|for|while)\s*\((.+)\)(.*)$', stripped)
            if m:
                after_cond = m.group(2).strip()

                # If this is the trailing while of a do-while loop: e.g. "while (cond);"
                if stripped.startswith("while") and after_cond == ";":
                    continue

                # If the body is braced on the same line: e.g. "if (c) { ... }" or "if (c) {"
                if after_cond.startswith("{"):
                    continue

                # If body is on the same line without braces and ends with ';'
                if after_cond.endswith(";") and not after_cond.startswith("{"):
                    findings.append(self._create_finding(rule, relative_path, idx, idx, stripped[:200]))
                    continue

                # If after_cond is empty (e.g. "if (c)" header alone), look ahead to next non-empty, non-comment line
                if not after_cond:
                    has_brace_next = False
                    for next_idx in range(idx, len(lines)):
                        next_line = lines[next_idx].strip()
                        if not next_line or next_line.startswith("//") or next_line.startswith("/*") or next_line.startswith("*"):
                            continue
                        if next_line.startswith("{"):
                            has_brace_next = True
                        break

                    if not has_brace_next:
                        findings.append(self._create_finding(rule, relative_path, idx, idx, stripped[:200]))

        return findings

    def _create_finding(
        self,
        rule: Dict[str, Any],
        relative_path: str,
        line_start: int,
        line_end: int,
        evidence: str,
    ) -> VerificationFinding:
        """Construct a standardized VerificationFinding."""
        return VerificationFinding(
            rule_id=rule["id"],
            rule_name=rule["name"],
            category=rule["category"],
            profile=rule.get("profile", PROFILE_ALL),
            language=rule["languages"][0] if len(rule["languages"]) == 1 else "Universal",
            severity=rule["severity"],
            file=relative_path.replace("\\", "/"),
            line_start=line_start,
            line_end=line_end,
            evidence=evidence,
            explanation=rule["explanation"],
            why_it_matters=rule["why_it_matters"],
            recommendation=rule["recommendation"],
            confidence=rule["confidence"],
            is_misra_inspired=rule["is_misra_inspired"],
            tool_support=rule["tool_support"],
        )

    def verify_project(
        self,
        file_records: List[Dict[str, Any]],
        profile: str = PROFILE_ALL,
        target_language: Optional[str] = None,
        target_category: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify an entire project repository with configurable filters."""
        all_findings: List[VerificationFinding] = []
        severity_summary = {CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0, INFO: 0}
        category_summary: Dict[str, int] = {}
        language_summary: Dict[str, int] = {}
        rule_summary: Dict[str, int] = {}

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
            findings = self.verify_file(str(abs_path), rel_path, lang, profile=profile)

            for f in findings:
                if target_category and f.category != target_category:
                    continue

                all_findings.append(f)
                severity_summary[f.severity] = severity_summary.get(f.severity, 0) + 1
                category_summary[f.category] = category_summary.get(f.category, 0) + 1
                language_summary[lang] = language_summary.get(lang, 0) + 1
                rule_summary[f.rule_id] = rule_summary.get(f.rule_id, 0) + 1

        return {
            "total_findings": len(all_findings),
            "profile_used": profile,
            "target_language": target_language,
            "target_category": target_category,
            "severity_summary": severity_summary,
            "category_summary": category_summary,
            "language_summary": language_summary,
            "rule_summary": rule_summary,
            "findings": [f.to_dict() for f in all_findings],
            "disclaimer": (
                "Verification findings are produced via static pattern heuristics and AST extractions. "
                "C/C++ checks are MISRA-inspired heuristics; this is not a certified MISRA tool. "
                "Absence of findings does not certify complete safety or vulnerability-free status."
            ),
        }
