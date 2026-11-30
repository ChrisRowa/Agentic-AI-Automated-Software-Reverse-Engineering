"""
Java AST & Structure Parser for Reverse Engineering AI Platform.
Extracts: classes, interfaces, records, enums, methods, constructors, imports,
annotations, calls, and inheritance relationships.
"""
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import structlog

logger = structlog.get_logger(__name__)


class JavaParser:
    """Parser for Java source files (.java)."""

    def __init__(self, file_path: str, relative_path: str):
        self.file_path = file_path
        self.relative_path = relative_path
        self.content = ""
        self.lines: List[str] = []

    def parse(self) -> Dict[str, Any]:
        """Parse Java source code into structured symbol records."""
        try:
            p = Path(self.file_path)
            if not p.exists():
                return self._error_result(f"File not found: {self.file_path}")
            self.content = p.read_text(encoding="utf-8", errors="ignore")
            self.lines = self.content.splitlines()
        except Exception as e:
            return self._error_result(f"Error reading file: {e}")

        clean_code = self._strip_comments(self.content)

        package_name = self._extract_package(clean_code)
        imports = self._extract_imports(clean_code)
        classes = self._extract_classes(clean_code, package_name)
        calls = self._extract_calls(clean_code)

        # Collect all class methods as top-level function nodes for graph compatibility
        flat_functions = []
        for cls in classes:
            for m in cls.get("methods", []):
                flat_functions.append(m)

        return {
            "file": self.relative_path,
            "language": "Java",
            "package": package_name,
            "classes": classes,
            "functions": flat_functions,
            "imports": imports,
            "calls": calls,
            "success": True,
            "errors": [],
        }

    def _strip_comments(self, code: str) -> str:
        """Strip comments while preserving newline line count."""
        def replacer(match):
            s = match.group(0)
            return "\n" * s.count("\n") if s.startswith("/*") else ""

        pattern = r"//.*?$|/\*[\s\S]*?\*/"
        return re.sub(pattern, replacer, code, flags=re.MULTILINE)

    def _extract_package(self, clean_code: str) -> Optional[str]:
        """Extract Java package statement."""
        m = re.search(r'^\s*package\s+([a-zA-Z0-9_\.]+)\s*;', clean_code, re.MULTILINE)
        return m.group(1) if m else None

    def _extract_imports(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract Java import statements."""
        imports = []
        pattern = r'^\s*import\s+(static\s+)?([a-zA-Z0-9_\.\*]+)\s*;'
        for idx, line in enumerate(self.lines, start=1):
            m = re.match(pattern, line.strip())
            if m:
                is_static = bool(m.group(1))
                full_import = m.group(2)
                is_wildcard = full_import.endswith(".*")
                
                if is_wildcard:
                    module_name = full_import[:-2]
                    symbol_name = "*"
                    imp_type = "WILDCARD"
                elif is_static:
                    parts = full_import.split(".")
                    symbol_name = parts[-1]
                    module_name = ".".join(parts[:-1])
                    imp_type = "STATIC"
                else:
                    parts = full_import.split(".")
                    symbol_name = parts[-1]
                    module_name = ".".join(parts[:-1]) if len(parts) > 1 else full_import
                    imp_type = "DIRECT"

                is_stdlib = full_import.startswith(("java.", "javax.", "org.w3c.dom.", "org.xml.sax.", "sun."))
                imports.append({
                    "type": imp_type,
                    "module": module_name,
                    "name": symbol_name,
                    "alias": None,
                    "line": idx,
                    "is_relative": False,
                    "level": 0,
                    "is_stdlib": is_stdlib,
                    "is_wildcard": is_wildcard,
                })
        return imports

    def _extract_classes(self, clean_code: str, package_name: Optional[str]) -> List[Dict[str, Any]]:
        """Extract classes, interfaces, enums, and records."""
        classes = []
        # Pattern: [annotations] [modifiers] (class|interface|enum|record) Name [extends B] [implements I1, I2] {
        pattern = r'(?:@[\w\(\)=\",\s\.]+\s+)*\b(public|protected|private|abstract|final|static\s+)*(class|interface|enum|record)\s+([A-Za-z_][A-Za-z0-9_]*)(?:<[^>]+>)?(?:\s+extends\s+([A-Za-z0-9_,\s<>]+))?(?:\s+implements\s+([A-Za-z0-9_,\s<>]+))?\s*\{'
        for match in re.finditer(pattern, clean_code):
            kind = match.group(2)
            name = match.group(3)
            extends_raw = match.group(4)
            implements_raw = match.group(5)

            bases = []
            if extends_raw:
                bases.extend([b.strip().split("<")[0] for b in extends_raw.split(",") if b.strip()])
            if implements_raw:
                bases.extend([b.strip().split("<")[0] for b in implements_raw.split(",") if b.strip()])

            start_pos = match.start()
            line_start = clean_code[:start_pos].count("\n") + 1

            end_pos = self._find_matching_brace(clean_code, match.end() - 1)
            line_end = clean_code[:end_pos].count("\n") + 1 if end_pos != -1 else line_start + 20
            body = clean_code[match.end():end_pos] if end_pos != -1 else ""

            methods = self._extract_methods(body, name, line_start)
            variables = self._extract_fields(body)

            # Extract leading annotations
            prefix = clean_code[max(0, start_pos - 150):start_pos]
            annotations = re.findall(r'@([A-Za-z0-9_]+)', prefix)

            qualified = f"{package_name}.{name}" if package_name else name

            classes.append({
                "name": name,
                "kind": kind,
                "package": package_name,
                "qualified_name": qualified,
                "line_start": line_start,
                "line_end": line_end,
                "bases": bases,
                "methods": methods,
                "class_variables": variables,
                "decorators": annotations,
                "docstring": self._find_leading_docstring(line_start),
                "is_abstract": "abstract" in (match.group(1) or "") or kind == "interface",
            })
        return classes

    def _extract_methods(self, body: str, class_name: str, class_start_line: int) -> List[Dict[str, Any]]:
        """Extract Java methods and constructors."""
        methods = []
        # Pattern: [annotations] [modifiers] [Type] name(params) [throws Ex] {
        pattern = r'(?:@[\w\(\)=\",\s\.]+\s+)*(?:(?:public|protected|private|static|final|abstract|synchronized|native)\s+)*([A-Za-z0-9_<>,\[\]\?]+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*(?:throws\s+[A-Za-z0-9_,\s]+)?\s*\{'
        for m in re.finditer(pattern, body):
            ret_type = m.group(1).strip()
            name = m.group(2).strip()
            params_raw = m.group(3).strip()

            if name in {"if", "while", "for", "switch", "catch", "synchronized"}:
                continue

            method_start = class_start_line + body[:m.start()].count("\n")
            end_pos = self._find_matching_brace(body, m.end() - 1)
            method_end = class_start_line + body[:end_pos].count("\n") if end_pos != -1 else method_start + 10
            method_body = body[m.end():end_pos] if end_pos != -1 else ""

            params = self._parse_param_list(params_raw)
            local_calls = self._extract_local_calls(method_body, method_start)

            # Check annotations in method signature
            annotations = re.findall(r'@([A-Za-z0-9_]+)', m.group(0))

            methods.append({
                "name": name,
                "class_name": class_name,
                "qualified_name": f"{class_name}.{name}",
                "line_start": method_start,
                "line_end": method_end,
                "parameters": params,
                "return_type": ret_type,
                "decorators": annotations,
                "docstring": None,
                "is_async": False,
                "is_static": "static" in m.group(0),
                "is_property": False,
                "is_classmethod": False,
                "local_calls": local_calls,
                "complexity_indicator": self._estimate_complexity(method_body),
            })
        return methods

    def _extract_fields(self, body: str) -> List[str]:
        """Extract field variable names."""
        fields = []
        for line in body.splitlines():
            line = line.strip()
            if line.endswith(";") and not line.startswith(("return", "import", "package", "throw", "break", "continue")):
                m = re.match(r'^(?:(?:public|protected|private|static|final|transient|volatile)\s+)+[\w<>\[\],\s]+\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*=.*)?;\s*$', line)
                if m:
                    fields.append(m.group(1))
        return fields[:25]

    def _parse_param_list(self, raw: str) -> List[Dict[str, Optional[str]]]:
        """Parse parameter string into param dicts."""
        params = []
        if not raw:
            return params
        for item in raw.split(","):
            item = item.strip()
            parts = item.split()
            if len(parts) >= 2:
                name = parts[-1]
                ptype = " ".join(parts[:-1])
                params.append({"name": name, "type": ptype})
            elif len(parts) == 1:
                params.append({"name": parts[0], "type": None})
        return params

    def _extract_local_calls(self, body: str, method_start_line: int) -> List[Dict[str, Any]]:
        """Extract method calls within method body."""
        calls = []
        seen = set()
        pattern = r'(?:([A-Za-z_][A-Za-z0-9_]*)\.)?([A-Za-z_][A-Za-z0-9_]*)\s*\('
        for m in re.finditer(pattern, body):
            name = m.group(2)
            if name in {"if", "while", "for", "switch", "catch", "synchronized", "super", "this"}:
                continue
            line = method_start_line + body[:m.start()].count("\n")
            key = f"{name}:{line}"
            if key not in seen:
                seen.add(key)
                calls.append({"name": name, "line": line})
        return calls

    def _extract_calls(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract call tokens across the file."""
        calls = []
        pattern = r'\b([A-Za-z_][A-Za-z0-9_]*)\s*\('
        for m in re.finditer(pattern, clean_code):
            name = m.group(1)
            if name in {"if", "while", "for", "switch", "catch", "synchronized", "super", "this"}:
                continue
            line = clean_code[:m.start()].count("\n") + 1
            calls.append({"name": name, "line": line})
        return calls

    def _find_matching_brace(self, code: str, open_pos: int) -> int:
        depth = 0
        for i in range(open_pos, len(code)):
            if code[i] == '{':
                depth += 1
            elif code[i] == '}':
                depth -= 1
                if depth == 0:
                    return i
        return -1

    def _find_leading_docstring(self, line_num: int) -> Optional[str]:
        if line_num <= 1:
            return None
        comments = []
        idx = line_num - 2
        while idx >= 0:
            line = self.lines[idx].strip()
            if line.startswith("//") or line.startswith("/*") or line.startswith("*") or line.endswith("*/"):
                comments.insert(0, line.lstrip("/*").rstrip("*/").strip())
                idx -= 1
            else:
                break
        return "\n".join(comments) if comments else None

    def _estimate_complexity(self, body: str) -> str:
        branches = len(re.findall(r'\b(if|else if|for|while|case|catch|\&\&|\|\||\?)\b', body))
        if branches > 10:
            return "HIGH"
        elif branches > 4:
            return "MEDIUM"
        return "LOW"

    def _error_result(self, message: str) -> Dict[str, Any]:
        return {
            "file": self.relative_path,
            "language": "Java",
            "package": None,
            "classes": [],
            "functions": [],
            "imports": [],
            "calls": [],
            "success": False,
            "errors": [{"message": message}],
        }
