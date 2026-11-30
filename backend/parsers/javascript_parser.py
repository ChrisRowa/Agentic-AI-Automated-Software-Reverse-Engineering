"""
JavaScript / TypeScript AST & structural parser.
Extracts: classes, methods, functions, parameters, imports, exports, calls, interfaces.
Accurately tracks line ranges (line_start and line_end) and distinguishes definitions from calls.
No code execution — purely static analysis.
"""
import re
import structlog
from pathlib import Path
from typing import Dict, List, Optional, Any, Set, Tuple

logger = structlog.get_logger(__name__)

NON_METHOD_NAMES = {
    "if", "for", "while", "switch", "catch", "super", "return",
    "throw", "new", "import", "export", "default", "case", "try",
    "finally", "typeof", "instanceof", "void", "delete", "in", "of",
    "with", "yield", "await", "break", "continue", "debugger",
}


def _strip_comments_and_strings(code: str) -> str:
    """Replace content of comments and strings with whitespace to preserve positions."""
    chars = list(code)
    n = len(chars)
    i = 0
    in_single = False
    in_double = False
    in_template = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = chars[i]
        next_ch = chars[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            else:
                chars[i] = " "
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and next_ch == "/":
                chars[i] = " "
                chars[i + 1] = " "
                in_block_comment = False
                i += 2
                continue
            if ch != "\n":
                chars[i] = " "
            i += 1
            continue

        if in_single:
            if ch == "\\" and i + 1 < n:
                chars[i] = " "
                chars[i + 1] = " "
                i += 2
                continue
            if ch == "'":
                in_single = False
            chars[i] = " "
            i += 1
            continue

        if in_double:
            if ch == "\\" and i + 1 < n:
                chars[i] = " "
                chars[i + 1] = " "
                i += 2
                continue
            if ch == '"':
                in_double = False
            chars[i] = " "
            i += 1
            continue

        if in_template:
            if ch == "\\" and i + 1 < n:
                chars[i] = " "
                chars[i + 1] = " "
                i += 2
                continue
            if ch == "`":
                in_template = False
            if ch != "\n":
                chars[i] = " "
            i += 1
            continue

        # Check comment / string starts
        if ch == "/" and next_ch == "/":
            chars[i] = " "
            chars[i + 1] = " "
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and next_ch == "*":
            chars[i] = " "
            chars[i + 1] = " "
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            in_single = True
            chars[i] = " "
            i += 1
            continue
        if ch == '"':
            in_double = True
            chars[i] = " "
            i += 1
            continue
        if ch == "`":
            in_template = True
            chars[i] = " "
            i += 1
            continue

        i += 1

    return "".join(chars)


def _find_matching_brace(source: str, start_index: int) -> int:
    """Find the closing brace corresponding to an opening brace at start_index."""
    n = len(source)
    depth = 0
    in_single = False
    in_double = False
    in_template = False
    in_line_comment = False
    in_block_comment = False
    i = start_index

    while i < n:
        ch = source[i]
        next_ch = source[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and next_ch == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_single:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if in_template:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "`":
                in_template = False
            i += 1
            continue

        if ch == "/" and next_ch == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and next_ch == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            in_single = True
            i += 1
            continue
        if ch == '"':
            in_double = True
            i += 1
            continue
        if ch == "`":
            in_template = True
            i += 1
            continue

        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i

        i += 1

    return n - 1


class JavaScriptParser:
    """
    Parses JavaScript and TypeScript source files and extracts structural information.
    Extracts classes, methods, functions, imports, exports, calls, and interfaces.
    """

    def __init__(self, file_path: str, relative_path: str, language: str = "JavaScript"):
        self.file_path = Path(file_path)
        self.relative_path = relative_path
        self.language = language
        self.source: Optional[str] = None
        self.errors: List[Dict[str, Any]] = []

    def parse(self) -> Dict[str, Any]:
        try:
            self.source = self.file_path.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            return self._error_result(f"File read error: {e}")

        try:
            classes = self._extract_classes()
            functions = self._extract_functions()
            imports = self._extract_imports()
            exports = self._extract_exports()
            calls = self._extract_calls()
            interfaces = self._extract_interfaces() if self.language == "TypeScript" else []

            return {
                "file": self.relative_path,
                "language": self.language,
                "classes": classes,
                "functions": functions,
                "imports": imports,
                "exports": exports,
                "calls": calls,
                "interfaces": interfaces,
                "errors": self.errors,
                "success": True,
            }
        except Exception as e:
            logger.warning("JavaScript parse error", file=self.relative_path, error=str(e))
            return self._error_result(f"JavaScript parse error: {e}")

    def _extract_classes(self) -> List[Dict[str, Any]]:
        classes = []
        if not self.source:
            return classes

        pattern = re.compile(
            r"class\s+([a-zA-Z_$][\w$]*)(?:\s+extends\s+([a-zA-Z_$][\w$.]*))?(?:\s+implements\s+([^\{]+))?\s*\{",
            re.MULTILINE,
        )

        for m in pattern.finditer(self.source):
            class_name = m.group(1)
            base_class = m.group(2)
            implements_raw = m.group(3)
            implements = [i.strip() for i in implements_raw.split(",")] if implements_raw else []

            open_brace_idx = m.end() - 1
            close_brace_idx = _find_matching_brace(self.source, open_brace_idx)

            line_start = self.source[:m.start()].count("\n") + 1
            line_end = self.source[:close_brace_idx].count("\n") + 1

            methods = self._extract_class_methods(open_brace_idx, close_brace_idx, class_name)

            classes.append({
                "name": class_name,
                "line_start": line_start,
                "line_end": line_end,
                "extends": base_class,
                "bases": [base_class] if base_class else [],
                "implements": implements,
                "methods": methods,
                "decorators": [],
                "docstring": self._extract_preceding_docstring(m.start()),
                "is_abstract": "abstract" in self.source[max(0, m.start() - 15):m.start()],
            })

        return classes

    def _extract_class_methods(self, open_brace: int, close_brace: int, class_name: str) -> List[Dict[str, Any]]:
        """Extract methods strictly within class member scope (depth == 1 inside class)."""
        methods = []
        source = self.source
        n = close_brace
        i = open_brace + 1
        brace_depth = 1

        in_single = False
        in_double = False
        in_template = False
        in_line_comment = False
        in_block_comment = False

        while i < n:
            ch = source[i]
            next_ch = source[i + 1] if i + 1 < n else ""

            if in_line_comment:
                if ch == "\n":
                    in_line_comment = False
                i += 1
                continue
            if in_block_comment:
                if ch == "*" and next_ch == "/":
                    in_block_comment = False
                    i += 2
                    continue
                i += 1
                continue
            if in_single:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == "'":
                    in_single = False
                i += 1
                continue
            if in_double:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == '"':
                    in_double = False
                i += 1
                continue
            if in_template:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == "`":
                    in_template = False
                i += 1
                continue

            if ch == "/" and next_ch == "/":
                in_line_comment = True
                i += 2
                continue
            if ch == "/" and next_ch == "*":
                in_block_comment = True
                i += 2
                continue
            if ch == "'":
                in_single = True
                i += 1
                continue
            if ch == '"':
                in_double = True
                i += 1
                continue
            if ch == "`":
                in_template = True
                i += 1
                continue

            if brace_depth == 1:
                remainder = source[i:]
                method_pattern = (
                    r'^[\s\r\n]*(?:(?:public|private|protected|readonly|static|async)\s+)*'
                    r'(?:(?:get|set)\s+)?([a-zA-Z_$][\w$]*)\s*\(([^)]*)\)\s*(?::\s*[^{;]+)?\s*\{'
                )
                arrow_pattern = (
                    r'^[\s\r\n]*(?:(?:public|private|protected|readonly|static)\s+)*'
                    r'([a-zA-Z_$][\w$]*)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*(?::\s*[^=>]+)?\s*=>\s*\{'
                )
                m = re.match(method_pattern, remainder) or re.match(arrow_pattern, remainder)
                if m:
                    mname = m.group(1)
                    if mname not in NON_METHOD_NAMES:
                        method_start_idx = i + m.start(1)
                        line_num = source[:method_start_idx].count("\n") + 1
                        raw_params = m.group(2) if m.group(2) else ""
                        params = self._parse_param_list(raw_params)

                        m_brace_idx = remainder.rfind("{", 0, m.end())
                        abs_open_brace = i + m_brace_idx
                        abs_close_brace = _find_matching_brace(source, abs_open_brace)
                        method_end_line = source[:abs_close_brace].count("\n") + 1

                        method_body = source[abs_open_brace:abs_close_brace + 1]
                        local_calls = self._extract_calls_from_snippet(method_body, abs_open_brace)

                        methods.append({
                            "name": mname,
                            "class_name": class_name,
                            "qualified_name": f"{class_name}.{mname}",
                            "line_start": line_num,
                            "line_end": method_end_line,
                            "parameters": params,
                            "return_type": None,
                            "is_async": "async" in m.group(0),
                            "is_static": "static" in m.group(0),
                            "local_calls": local_calls,
                            "complexity_indicator": "low" if len(local_calls) <= 4 else "medium",
                        })

                        i = abs_close_brace + 1
                        continue

            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1

            i += 1

        return methods

    def _extract_functions(self) -> List[Dict[str, Any]]:
        """Extract top-level functions (outside of classes)."""
        functions = []
        if not self.source:
            return functions

        source = self.source
        patterns = [
            # export [async] function name(params) {
            re.compile(r"(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([a-zA-Z_$][\w$]*)\s*\(([^)]*)\)\s*(?::\s*[^{;]+)?\s*\{"),
            # export const name = [async] (params) => {
            re.compile(r"(?:export\s+)?(?:const|let|var)\s+([a-zA-Z_$][\w$]*)\s*=\s*(?:async\s+)?\(([^)]*)\)\s*(?::\s*[^=>]+)?\s*=>\s*\{"),
        ]

        seen_names = set()
        for pattern in patterns:
            for m in pattern.finditer(source):
                name = m.group(1)
                if name in NON_METHOD_NAMES or name in seen_names:
                    continue
                seen_names.add(name)

                line_start = source[:m.start()].count("\n") + 1
                open_brace_idx = m.end() - 1
                close_brace_idx = _find_matching_brace(source, open_brace_idx)
                line_end = source[:close_brace_idx].count("\n") + 1

                raw_params = m.group(2) if m.group(2) else ""
                params = self._parse_param_list(raw_params)

                fn_body = source[open_brace_idx:close_brace_idx + 1]
                local_calls = self._extract_calls_from_snippet(fn_body, open_brace_idx)

                prefix = source[max(0, m.start() - 20):m.start()]
                is_exported = "export" in prefix
                is_async = "async" in source[max(0, m.start() - 15):m.start() + 20]

                functions.append({
                    "name": name,
                    "qualified_name": name,
                    "line_start": line_start,
                    "line_end": line_end,
                    "parameters": params,
                    "return_type": None,
                    "is_async": is_async,
                    "is_exported": is_exported,
                    "local_calls": local_calls,
                    "complexity_indicator": "low" if len(local_calls) <= 4 else "medium",
                })

        return functions

    def _parse_param_list(self, raw_params: str) -> List[Dict[str, Any]]:
        params = []
        if not raw_params.strip():
            return params
        for p in raw_params.split(","):
            p = p.strip()
            if not p:
                continue
            if ":" in p:
                parts = p.split(":", 1)
                pname = parts[0].strip()
                ptype = parts[1].strip()
            else:
                pname = p.split("=")[0].strip()
                ptype = None
            if pname:
                params.append({"name": pname, "type": ptype})
        return params

    def _extract_calls_from_snippet(self, snippet: str, offset_in_source: int) -> List[Dict[str, Any]]:
        calls = []
        stripped = _strip_comments_and_strings(snippet)
        for m in re.finditer(r"([a-zA-Z_$][\w$]*(?:\.[a-zA-Z_$][\w$]*)*)\s*\(", stripped):
            name = m.group(1)
            first_ident = name.split(".")[0]
            if first_ident not in NON_METHOD_NAMES and name not in NON_METHOD_NAMES:
                call_line = self.source[:offset_in_source + m.start()].count("\n") + 1
                calls.append({
                    "name": name,
                    "line": call_line,
                })
        return calls

    def _extract_imports(self) -> List[Dict[str, Any]]:
        imports = []
        if not self.source:
            return imports

        # 1. Side-effect imports: import './styles.css'; or import 'bootstrap';
        side_effect_pattern = re.compile(
            r"^\s*import\s+['\"]([^'\"]+)['\"]\s*;?",
            re.MULTILINE,
        )
        for m in side_effect_pattern.finditer(self.source):
            line_num = self.source[:m.start()].count("\n") + 1
            mod = m.group(1).strip()
            imports.append({
                "type": "SIDE_EFFECT",
                "module": mod,
                "name": None,
                "alias": None,
                "line": line_num,
                "is_relative": mod.startswith("."),
            })

        # 2. ES6 imports with clauses:
        # e.g. import React from 'react';
        # e.g. import { useState, useEffect as useEff } from 'react';
        # e.g. import React, { useState } from 'react';
        # e.g. import * as Path from 'path';
        es6_clause_pattern = re.compile(
            r"^\s*import\s+(.*?)\s+from\s+['\"]([^'\"]+)['\"]\s*;?",
            re.MULTILINE,
        )
        for m in es6_clause_pattern.finditer(self.source):
            line_num = self.source[:m.start()].count("\n") + 1
            clause = m.group(1).strip()
            mod = m.group(2).strip()
            is_rel = mod.startswith(".")

            # Check for namespace: * as foo
            ns_match = re.search(r"\*\s+as\s+([a-zA-Z_$][\w$]*)", clause)
            if ns_match:
                imports.append({
                    "type": "NAMESPACE",
                    "module": mod,
                    "name": "*",
                    "alias": ns_match.group(1),
                    "line": line_num,
                    "is_relative": is_rel,
                })

            # Check for named imports: { a, b as c }
            named_match = re.search(r"\{([^}]+)\}", clause)
            if named_match:
                for part in named_match.group(1).split(","):
                    part = part.strip()
                    if not part:
                        continue
                    if " as " in part:
                        orig, alias = part.split(" as ", 1)
                        imports.append({
                            "type": "ALIASED",
                            "module": mod,
                            "name": orig.strip(),
                            "alias": alias.strip(),
                            "line": line_num,
                            "is_relative": is_rel,
                        })
                    else:
                        imports.append({
                            "type": "NAMED",
                            "module": mod,
                            "name": part,
                            "alias": None,
                            "line": line_num,
                            "is_relative": is_rel,
                        })

            # Check for default import: e.g. "React" or "React, { useState }"
            default_part = clause
            if "{" in default_part:
                default_part = default_part.split("{")[0].strip().rstrip(",")
            if "*" in default_part:
                default_part = default_part.split("*")[0].strip().rstrip(",")
            default_sym = default_part.strip()
            if default_sym and re.match(r"^[a-zA-Z_$][\w$]*$", default_sym):
                imports.append({
                    "type": "DEFAULT",
                    "module": mod,
                    "name": default_sym,
                    "alias": None,
                    "line": line_num,
                    "is_relative": is_rel,
                })

        # 3. CommonJS require: const ... = require('...')
        cjs_pattern = re.compile(
            r"(?:const|let|var)\s+(?:\{([^}]+)\}|([a-zA-Z_$][\w$]*))\s*=\s*require\s*\(\s*['\"]([^'\"]+)['\"]\s*\)",
            re.MULTILINE,
        )
        for m in cjs_pattern.finditer(self.source):
            line_num = self.source[:m.start()].count("\n") + 1
            named_str = m.group(1)
            default_sym = m.group(2)
            mod = m.group(3).strip()
            is_rel = mod.startswith(".")

            if named_str:
                for part in named_str.split(","):
                    part = part.strip()
                    if not part:
                        continue
                    if ":" in part:
                        orig, alias = part.split(":", 1)
                        imports.append({
                            "type": "REQUIRE",
                            "module": mod,
                            "name": orig.strip(),
                            "alias": alias.strip(),
                            "line": line_num,
                            "is_relative": is_rel,
                        })
                    else:
                        imports.append({
                            "type": "REQUIRE",
                            "module": mod,
                            "name": part,
                            "alias": None,
                            "line": line_num,
                            "is_relative": is_rel,
                        })
            elif default_sym:
                imports.append({
                    "type": "REQUIRE",
                    "module": mod,
                    "name": default_sym,
                    "alias": None,
                    "line": line_num,
                    "is_relative": is_rel,
                })

        return imports

    def _extract_exports(self) -> List[Dict[str, Any]]:
        exports = []
        if not self.source:
            return exports

        pattern = re.compile(
            r"export\s+(?:default\s+)?(?:class|function|const|let|var)\s+([a-zA-Z_$][\w$]*)",
            re.MULTILINE,
        )
        for m in pattern.finditer(self.source):
            name = m.group(1)
            line_num = self.source[:m.start()].count("\n") + 1
            is_default = "default" in self.source[m.start():m.start() + 20]
            exports.append({
                "name": name,
                "line": line_num,
                "is_default": is_default,
            })
        return exports

    def _extract_calls(self) -> List[Dict[str, Any]]:
        if not self.source:
            return []
        stripped = _strip_comments_and_strings(self.source)
        calls = []
        for m in re.finditer(r"([a-zA-Z_$][\w$]*(?:\.[a-zA-Z_$][\w$]*)*)\s*\(", stripped):
            name = m.group(1)
            first_ident = name.split(".")[0]
            if first_ident not in NON_METHOD_NAMES and name not in NON_METHOD_NAMES:
                line_num = self.source[:m.start()].count("\n") + 1
                calls.append({
                    "name": name,
                    "line": line_num,
                })
        return calls[:1000]

    def _extract_interfaces(self) -> List[Dict[str, Any]]:
        interfaces = []
        if not self.source:
            return interfaces

        pattern = re.compile(
            r"interface\s+([a-zA-Z_$][\w$]*)(?:\s+extends\s+([^\{]+))?\s*\{",
            re.MULTILINE,
        )
        for m in pattern.finditer(self.source):
            name = m.group(1)
            extends_raw = m.group(2)
            extends = [e.strip() for e in extends_raw.split(",")] if extends_raw else []

            open_brace = m.end() - 1
            close_brace = _find_matching_brace(self.source, open_brace)

            line_start = self.source[:m.start()].count("\n") + 1
            line_end = self.source[:close_brace].count("\n") + 1

            interfaces.append({
                "name": name,
                "extends": extends,
                "line_start": line_start,
                "line_end": line_end,
            })
        return interfaces

    def _extract_preceding_docstring(self, position: int) -> Optional[str]:
        prefix = self.source[:position].rstrip()
        if prefix.endswith("*/"):
            idx = prefix.rfind("/**")
            if idx != -1:
                return prefix[idx + 3:-2].strip()
        return None

    def _error_result(self, message: str) -> Dict[str, Any]:
        return {
            "file": self.relative_path,
            "language": self.language,
            "classes": [],
            "functions": [],
            "imports": [],
            "exports": [],
            "calls": [],
            "interfaces": [],
            "errors": [{"message": message}],
            "success": False,
        }


class TypeScriptParser(JavaScriptParser):
    """TypeScript parser — inherits full JS parsing with TypeScript-specific rules."""

    def __init__(self, file_path: str, relative_path: str):
        super().__init__(file_path, relative_path, language="TypeScript")
