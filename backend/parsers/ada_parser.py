"""
Ada Parser for Reverse Engineering AI Platform.
Extracts: packages (spec and body), procedures, functions, with/use dependencies,
types, subtypes, and procedure calls from Ada source code (.ads, .adb).
"""
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import structlog

logger = structlog.get_logger(__name__)


class AdaParser:
    """Parser for Ada source files (.ads specification, .adb body)."""

    def __init__(self, file_path: str, relative_path: str):
        self.file_path = file_path
        self.relative_path = relative_path
        self.is_spec = relative_path.endswith(".ads")
        self.content = ""
        self.lines: List[str] = []

    def parse(self) -> Dict[str, Any]:
        """Parse Ada source code into structured symbol records."""
        try:
            p = Path(self.file_path)
            if not p.exists():
                return self._error_result(f"File not found: {self.file_path}")
            self.content = p.read_text(encoding="utf-8", errors="ignore")
            self.lines = self.content.splitlines()
        except Exception as e:
            return self._error_result(f"Error reading file: {e}")

        clean_code = self._strip_comments(self.content)

        imports = self._extract_dependencies(clean_code)
        packages = self._extract_packages(clean_code)
        subprograms = self._extract_subprograms(clean_code)
        calls = self._extract_calls(clean_code)

        return {
            "file": self.relative_path,
            "language": "Ada",
            "is_spec": self.is_spec,
            "classes": packages,  # Ada packages map to classes/modules in the graph
            "functions": subprograms,
            "imports": imports,
            "calls": calls,
            "success": True,
            "errors": [],
        }

    def _strip_comments(self, code: str) -> str:
        """Strip Ada comments (-- ...) preserving lines."""
        return re.sub(r'--.*?$', '', code, flags=re.MULTILINE)

    def _extract_dependencies(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract Ada 'with' and 'use' context clauses."""
        dependencies = []
        for idx, line in enumerate(self.lines, start=1):
            stripped = line.strip()
            # with Package_Name;
            with_match = re.match(r'^\s*with\s+([a-zA-Z0-9_\.]+)\s*;', stripped, re.IGNORECASE)
            if with_match:
                pkg = with_match.group(1)
                is_stdlib = pkg.lower().startswith(("ada.", "system.", "interfaces."))
                dependencies.append({
                    "module": pkg,
                    "name": pkg.split(".")[-1],
                    "alias": None,
                    "line": idx,
                    "is_relative": False,
                    "level": 0,
                    "is_stdlib": is_stdlib,
                    "type": "with",
                })
            # use Package_Name;
            use_match = re.match(r'^\s*use\s+([a-zA-Z0-9_\.]+)\s*;', stripped, re.IGNORECASE)
            if use_match:
                pkg = use_match.group(1)
                dependencies.append({
                    "module": pkg,
                    "name": pkg.split(".")[-1],
                    "alias": None,
                    "line": idx,
                    "is_relative": False,
                    "level": 0,
                    "is_stdlib": pkg.lower().startswith(("ada.", "system.", "interfaces.")),
                    "type": "use",
                })
        return dependencies

    def _extract_packages(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract Ada package declarations and bodies."""
        packages = []
        pattern = r'\bpackage\s+(?:body\s+)?([A-Za-z0-9_\.]+)\s+is\b'
        for m in re.finditer(pattern, clean_code, re.IGNORECASE):
            name = m.group(1)
            line_start = clean_code[:m.start()].count("\n") + 1

            # Match corresponding 'end Name;'
            end_pattern = rf'\bend\s+{re.escape(name)}\s*;'
            end_match = re.search(end_pattern, clean_code[m.end():], re.IGNORECASE)
            line_end = line_start + clean_code[m.end():m.end() + end_match.end()].count("\n") if end_match else line_start + 50

            packages.append({
                "name": name,
                "kind": "package",
                "qualified_name": name,
                "line_start": line_start,
                "line_end": line_end,
                "bases": [],
                "methods": [],
                "class_variables": [],
                "decorators": [],
                "docstring": self._find_leading_docstring(line_start),
                "is_abstract": False,
            })
        return packages

    def _extract_subprograms(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract Ada procedures and functions."""
        subprograms = []
        # Procedure: procedure Name [(params)] [is|;]
        proc_pattern = r'\bprocedure\s+([A-Za-z0-9_]+)(?:\s*\(([^)]*)\))?\s*(?:is|;)'
        for m in re.finditer(proc_pattern, clean_code, re.IGNORECASE):
            name = m.group(1)
            params_raw = m.group(2)
            line_start = clean_code[:m.start()].count("\n") + 1

            # Check if definition with 'is' or just forward spec with ';'
            is_body = "is" in m.group(0).lower()
            line_end = line_start + 15 if is_body else line_start

            subprograms.append({
                "name": name,
                "class_name": None,
                "qualified_name": name,
                "line_start": line_start,
                "line_end": line_end,
                "parameters": self._parse_ada_params(params_raw),
                "return_type": None,
                "decorators": ["procedure"],
                "docstring": self._find_leading_docstring(line_start),
                "is_async": False,
                "is_property": False,
                "is_static": True,
                "is_classmethod": False,
                "local_calls": [],
                "complexity_indicator": "MEDIUM" if is_body else "LOW",
            })

        # Function: function Name [(params)] return Type [is|;]
        func_pattern = r'\bfunction\s+([A-Za-z0-9_]+)(?:\s*\(([^)]*)\))?\s*return\s+([A-Za-z0-9_\.]+)\s*(?:is|;)'
        for m in re.finditer(func_pattern, clean_code, re.IGNORECASE):
            name = m.group(1)
            params_raw = m.group(2)
            ret_type = m.group(3)
            line_start = clean_code[:m.start()].count("\n") + 1
            is_body = "is" in m.group(0).lower()

            subprograms.append({
                "name": name,
                "class_name": None,
                "qualified_name": name,
                "line_start": line_start,
                "line_end": line_start + 15 if is_body else line_start,
                "parameters": self._parse_ada_params(params_raw),
                "return_type": ret_type,
                "decorators": ["function"],
                "docstring": self._find_leading_docstring(line_start),
                "is_async": False,
                "is_property": False,
                "is_static": True,
                "is_classmethod": False,
                "local_calls": [],
                "complexity_indicator": "MEDIUM" if is_body else "LOW",
            })

        return subprograms

    def _parse_ada_params(self, raw: Optional[str]) -> List[Dict[str, Optional[str]]]:
        """Parse Ada parameter list (Name : in Type; ...)."""
        params = []
        if not raw:
            return params
        for item in raw.split(";"):
            item = item.strip()
            if ":" in item:
                names_part, type_part = item.split(":", 1)
                ptype = type_part.strip().replace("in out", "").replace("in", "").replace("out", "").strip()
                for n in names_part.split(","):
                    params.append({"name": n.strip(), "type": ptype})
        return params

    def _extract_calls(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract procedure/function invocations."""
        calls = []
        pattern = r'\b([A-Za-z_][A-Za-z0-9_]*)\s*\('
        for m in re.finditer(pattern, clean_code):
            name = m.group(1)
            if name.lower() in {"if", "while", "for", "loop", "case", "return", "raise", "package", "procedure", "function"}:
                continue
            line = clean_code[:m.start()].count("\n") + 1
            calls.append({"name": name, "line": line})
        return calls

    def _find_leading_docstring(self, line_num: int) -> Optional[str]:
        if line_num <= 1:
            return None
        comments = []
        idx = line_num - 2
        while idx >= 0:
            line = self.lines[idx].strip()
            if line.startswith("--"):
                comments.insert(0, line.lstrip("-").strip())
                idx -= 1
            else:
                break
        return "\n".join(comments) if comments else None

    def _error_result(self, message: str) -> Dict[str, Any]:
        return {
            "file": self.relative_path,
            "language": "Ada",
            "classes": [],
            "functions": [],
            "imports": [],
            "calls": [],
            "success": False,
            "errors": [{"message": message}],
        }
