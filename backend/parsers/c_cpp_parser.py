"""
C and C++ Parser for Reverse Engineering AI Platform.
Extracts: functions, structs, classes, includes, calls, macros, and memory safety markers.
Pure static analysis without requiring a platform-specific clang binary.
"""
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import structlog

logger = structlog.get_logger(__name__)

# Standard library headers for C and C++
C_STDLIB_HEADERS = {
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h",
    "inttypes.h", "iso646.h", "limits.h", "locale.h", "math.h", "setjmp.h",
    "signal.h", "stdalign.h", "stdarg.h", "stdatomic.h", "stdbool.h",
    "stddef.h", "stdint.h", "stdio.h", "stdlib.h", "stdnoreturn.h",
    "string.h", "tgmath.h", "threads.h", "time.h", "uchar.h", "wchar.h", "wctype.h"
}

CPP_STDLIB_HEADERS = {
    "iostream", "vector", "string", "map", "set", "unordered_map", "unordered_set",
    "algorithm", "memory", "utility", "functional", "chrono", "thread", "mutex",
    "future", "condition_variable", "queue", "deque", "stack", "list", "array",
    "tuple", "optional", "variant", "any", "span", "ranges", "concepts",
    "fstream", "sstream", "iomanip", "cmath", "cstdlib", "cstring", "cassert",
    "cstdint", "stdexcept", "exception", "typeinfo", "type_traits", "numeric"
}


class CAndCppParser:
    """Parser for C and C++ source files (.c, .cpp, .cc, .cxx, .h, .hpp)."""

    def __init__(self, file_path: str, relative_path: str, is_cpp: bool = False):
        self.file_path = file_path
        self.relative_path = relative_path
        self.is_cpp = is_cpp or relative_path.endswith((".cpp", ".cc", ".cxx", ".hpp"))
        self.content = ""
        self.lines: List[str] = []

    def parse(self) -> Dict[str, Any]:
        """Parse C/C++ source code into structured symbol records."""
        try:
            p = Path(self.file_path)
            if not p.exists():
                return self._error_result(f"File not found: {self.file_path}")
            self.content = p.read_text(encoding="utf-8", errors="ignore")
            self.lines = self.content.splitlines()
        except Exception as e:
            return self._error_result(f"Error reading file: {e}")

        # Clean comments to prevent false positives in strings & regex
        clean_code = self._strip_comments(self.content)

        imports = self._extract_includes()
        classes = self._extract_classes_and_structs(clean_code)
        functions = self._extract_functions(clean_code)
        calls = self._extract_calls(clean_code)
        macros = self._extract_macros()

        return {
            "file": self.relative_path,
            "language": "C++" if self.is_cpp else "C",
            "classes": classes,
            "functions": functions,
            "imports": imports,
            "calls": calls,
            "macros": macros,
            "success": True,
            "errors": [],
        }

    def _strip_comments(self, code: str) -> str:
        """Replace comments with whitespace to preserve line numbers."""
        def replacer(match):
            s = match.group(0)
            return "\n" * s.count("\n") if s.startswith("/*") else ""

        pattern = r"//.*?$|/\*[\s\S]*?\*/"
        return re.sub(pattern, replacer, code, flags=re.MULTILINE)

    def _extract_includes(self) -> List[Dict[str, Any]]:
        """Extract #include directives."""
        includes = []
        pattern = r'^\s*#\s*include\s*([<"])([^>"]+)([>"])'
        for idx, line in enumerate(self.lines, start=1):
            m = re.match(pattern, line.strip())
            if m:
                open_delim, header, _ = m.groups()
                is_system = open_delim == "<"
                is_stdlib = (header in C_STDLIB_HEADERS) or (header in CPP_STDLIB_HEADERS)
                includes.append({
                    "module": header,
                    "name": header.split("/")[-1].replace(".h", "").replace(".hpp", ""),
                    "alias": None,
                    "line": idx,
                    "is_relative": not is_system,
                    "level": 0 if is_system else 1,
                    "is_stdlib": is_stdlib,
                    "system": is_system,
                })
        return includes

    def _extract_macros(self) -> List[Dict[str, Any]]:
        """Extract #define macro directives."""
        macros = []
        pattern = r'^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)(?:\(([^\)]*)\))?'
        for idx, line in enumerate(self.lines, start=1):
            m = re.match(pattern, line.strip())
            if m:
                name = m.group(1)
                params_raw = m.group(2)
                params = [p.strip() for p in params_raw.split(",")] if params_raw else []
                macros.append({
                    "name": name,
                    "parameters": params,
                    "line": idx,
                })
        return macros

    def _extract_classes_and_structs(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract C/C++ struct, class, and union declarations (including typedef struct)."""
        entities = []
        seen_names = set()

        # 1. Standard pattern: class/struct Name [: public Base1, Base2] {
        pattern = r'\b(class|struct|union)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*([^{;]+))?\s*\{'
        for match in re.finditer(pattern, clean_code):
            kind = match.group(1)
            name = match.group(2)
            bases_raw = match.group(3)

            bases = []
            if bases_raw:
                for b in bases_raw.split(","):
                    cleaned = re.sub(r'\b(public|protected|private|virtual)\b', '', b).strip()
                    if cleaned:
                        bases.append(cleaned)

            start_pos = match.start()
            line_start = clean_code[:start_pos].count("\n") + 1

            # Match closing brace
            end_pos = self._find_matching_brace(clean_code, match.end() - 1)
            line_end = clean_code[:end_pos].count("\n") + 1 if end_pos != -1 else line_start + 10

            body = clean_code[match.end():end_pos] if end_pos != -1 else ""
            methods = self._extract_methods_from_body(body, name, line_start)

            seen_names.add(name)
            entities.append({
                "name": name,
                "kind": kind,
                "line_start": line_start,
                "line_end": line_end,
                "bases": bases,
                "methods": methods,
                "class_variables": self._extract_member_variables(body),
                "decorators": [],
                "docstring": self._find_leading_docstring(line_start),
                "is_abstract": "= 0" in body,
            })

        # 2. Typedef pattern: typedef struct [OptionalTag] { ... } Name;
        typedef_pattern = r'\btypedef\s+(struct|union)\s*(?:[A-Za-z_][A-Za-z0-9_]*)?\s*\{'
        for match in re.finditer(typedef_pattern, clean_code):
            kind = match.group(1)
            start_pos = match.start()
            line_start = clean_code[:start_pos].count("\n") + 1

            end_pos = self._find_matching_brace(clean_code, match.end() - 1)
            if end_pos != -1:
                tail = clean_code[end_pos:end_pos + 100]
                name_match = re.match(r'\}\s*([A-Za-z_][A-Za-z0-9_]*)\s*;', tail)
                if name_match:
                    name = name_match.group(1)
                    if name not in seen_names:
                        line_end = clean_code[:end_pos].count("\n") + 1
                        body = clean_code[match.end():end_pos]
                        methods = self._extract_methods_from_body(body, name, line_start)
                        seen_names.add(name)
                        entities.append({
                            "name": name,
                            "kind": f"typedef_{kind}",
                            "line_start": line_start,
                            "line_end": line_end,
                            "bases": [],
                            "methods": methods,
                            "class_variables": self._extract_member_variables(body),
                            "decorators": [],
                            "docstring": self._find_leading_docstring(line_start),
                            "is_abstract": False,
                        })

        return entities

    def _extract_methods_from_body(self, body: str, class_name: str, class_line_start: int) -> List[Dict[str, Any]]:
        """Extract member functions declared or defined inside a class body."""
        methods = []
        method_pattern = r'\b(?:virtual\s+|static\s+|inline\s+|explicit\s+)*([A-Za-z0-9_:<>&*~]+)\s+([A-Za-z0-9_~]+)\s*\(([^)]*)\)\s*(?:const)?\s*(?:override|final)?\s*(?:\{|;|= 0;)'
        for m in re.finditer(method_pattern, body):
            ret_type = m.group(1).strip()
            name = m.group(2).strip()
            params_raw = m.group(3).strip()

            if name in {"if", "while", "for", "switch", "catch"}:
                continue

            method_start = class_line_start + body[:m.start()].count("\n")
            params = self._parse_param_list(params_raw)

            methods.append({
                "name": name,
                "class_name": class_name,
                "qualified_name": f"{class_name}::{name}",
                "line_start": method_start,
                "line_end": method_start + 5,
                "parameters": params,
                "return_type": ret_type,
                "docstring": None,
                "is_async": False,
                "is_static": "static" in m.group(0),
                "local_calls": [],
                "complexity_indicator": "LOW",
            })
        return methods

    def _extract_member_variables(self, body: str) -> List[str]:
        """Extract member field names."""
        vars_list = []
        for line in body.splitlines():
            line = line.strip()
            if line.endswith(";") and not line.startswith(("#", "using", "typedef", "friend", "return")):
                m = re.match(r'^(?:[\w:<>&*]+\s+)+([A-Za-z_][A-Za-z0-9_]*)(?:\s*=.*)?;\s*$', line)
                if m and m.group(1) not in {"public", "private", "protected"}:
                    vars_list.append(m.group(1))
        return vars_list[:20]

    def _extract_functions(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract top-level C and C++ functions."""
        functions = []
        # Pattern for: return_type [Scope::]name(args) [const] {
        fn_pattern = r'\b([A-Za-z0-9_:<>&*]+)\s+([A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)?)\s*\(([^)]*)\)\s*(?:const)?\s*\{'
        for m in re.finditer(fn_pattern, clean_code):
            ret_type = m.group(1).strip()
            full_name = m.group(2).strip()
            params_raw = m.group(3).strip()

            if full_name in {"if", "while", "for", "switch", "catch", "else", "do"}:
                continue

            start_pos = m.start()
            line_start = clean_code[:start_pos].count("\n") + 1

            end_pos = self._find_matching_brace(clean_code, m.end() - 1)
            line_end = clean_code[:end_pos].count("\n") + 1 if end_pos != -1 else line_start + 15
            fn_body = clean_code[m.end():end_pos] if end_pos != -1 else ""

            local_calls = self._extract_local_calls(fn_body, line_start)
            class_name = full_name.split("::")[0] if "::" in full_name else None
            simple_name = full_name.split("::")[-1]

            functions.append({
                "name": simple_name,
                "class_name": class_name,
                "qualified_name": full_name,
                "line_start": line_start,
                "line_end": line_end,
                "parameters": self._parse_param_list(params_raw),
                "return_type": ret_type,
                "decorators": [],
                "docstring": self._find_leading_docstring(line_start),
                "is_async": False,
                "is_property": False,
                "is_static": False,
                "is_classmethod": False,
                "local_calls": local_calls,
                "complexity_indicator": self._estimate_complexity(fn_body),
            })
        return functions

    def _parse_param_list(self, raw: str) -> List[Dict[str, Optional[str]]]:
        """Parse parameter string into name and type dicts."""
        params = []
        if not raw or raw.strip() == "void":
            return params
        for item in raw.split(","):
            item = item.strip()
            parts = item.split("=")[0].strip().split()
            if len(parts) >= 2:
                name = parts[-1].lstrip("*&")
                ptype = " ".join(parts[:-1])
                params.append({"name": name, "type": ptype})
            elif len(parts) == 1:
                params.append({"name": parts[0].lstrip("*&"), "type": None})
        return params

    def _extract_local_calls(self, body: str, fn_start_line: int) -> List[Dict[str, Any]]:
        """Extract function/method call invocations within a function body."""
        calls = []
        seen = set()
        pattern = r'\b([A-Za-z_][A-Za-z0-9_]*)\s*\('
        for m in re.finditer(pattern, body):
            name = m.group(1)
            if name in {"if", "while", "for", "switch", "catch", "return", "sizeof", "typeof", "decltype"}:
                continue
            line = fn_start_line + body[:m.start()].count("\n")
            key = f"{name}:{line}"
            if key not in seen:
                seen.add(key)
                calls.append({"name": name, "line": line})
        return calls

    def _extract_calls(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract calls across the entire file."""
        calls = []
        pattern = r'\b([A-Za-z_][A-Za-z0-9_]*)\s*\('
        for m in re.finditer(pattern, clean_code):
            name = m.group(1)
            if name in {"if", "while", "for", "switch", "catch", "return", "sizeof", "alignas"}:
                continue
            line = clean_code[:m.start()].count("\n") + 1
            calls.append({"name": name, "line": line})
        return calls

    def _find_matching_brace(self, code: str, open_pos: int) -> int:
        """Find matching closing brace for block starting at open_pos."""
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
        """Find comment block immediately preceding a line."""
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
        """Estimate cyclomatic complexity from decision branch tokens."""
        branches = len(re.findall(r'\b(if|else if|for|while|case|catch|\&\&|\|\||\?)\b', body))
        if branches > 10:
            return "HIGH"
        elif branches > 4:
            return "MEDIUM"
        return "LOW"

    def _error_result(self, message: str) -> Dict[str, Any]:
        return {
            "file": self.relative_path,
            "language": "C++" if self.is_cpp else "C",
            "classes": [],
            "functions": [],
            "imports": [],
            "calls": [],
            "macros": [],
            "success": False,
            "errors": [{"message": message}],
        }
