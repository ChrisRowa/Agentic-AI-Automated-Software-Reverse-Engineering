"""
Import Analyzer and Classification Engine for Reverse Engineering AI Platform.
Performs:
1. Extraction normalization across Python, Java, JavaScript/TypeScript, C/C++, Ada, and VHDL.
2. 4-way classification: INTERNAL, EXTERNAL, STANDARD_LIBRARY, UNRESOLVED.
3. Language-specific file resolution (relative imports, package hierarchy, extensions).
4. Import Relationship Graph construction (IMPORTS, DEPENDS_ON).
5. Comprehensive summaries (totals, unique modules, categories, files with imports).
"""
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from collections import defaultdict, Counter
import structlog

logger = structlog.get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Standard Library Definitions Across Supported Languages
# ─────────────────────────────────────────────────────────────────────────────

# Python Standard Library
PY_STDLIB = getattr(sys, "stdlib_module_names", frozenset({
    "abc", "argparse", "array", "ast", "asyncio", "base64", "collections",
    "concurrent", "contextlib", "copy", "csv", "ctypes", "dataclasses",
    "datetime", "decimal", "difflib", "dis", "doctest", "email", "enum",
    "errno", "faulthandler", "filecmp", "fileinput", "fnmatch", "fractions",
    "functools", "gc", "getopt", "getpass", "gettext", "glob", "gzip",
    "hashlib", "heapq", "hmac", "html", "http", "idlelib", "imaplib",
    "imghdr", "importlib", "inspect", "io", "ipaddress", "itertools",
    "json", "keyword", "linecache", "locale", "logging", "lzma", "mailbox",
    "mailcap", "marshal", "math", "mimetypes", "mmap", "modulefinder",
    "multiprocessing", "netrc", "nntplib", "numbers", "operator", "optparse",
    "os", "pathlib", "pdb", "pickle", "pickletools", "pkgutil", "platform",
    "plistlib", "poplib", "posixpath", "pprint", "profile", "pstats", "pty",
    "pwd", "py_compile", "pyclbr", "pydoc", "queue", "quopri", "random",
    "re", "readline", "reprlib", "resource", "rlcompleter", "runpy", "sched",
    "secrets", "select", "selectors", "shelve", "shlex", "shutil", "signal",
    "site", "smtpd", "smtplib", "sndhdr", "socket", "socketserver", "sqlite3",
    "ssl", "stat", "statistics", "string", "stringprep", "struct", "subprocess",
    "sunau", "symtable", "sys", "sysconfig", "tabnanny", "tarfile", "telnetlib",
    "tempfile", "termios", "test", "textwrap", "threading", "time", "timeit",
    "tkinter", "token", "tokenize", "trace", "traceback", "tracemalloc", "tty",
    "turtle", "turtledemo", "types", "typing", "unicodedata", "unittest",
    "urllib", "uu", "uuid", "venv", "warnings", "wave", "weakref", "webbrowser",
    "wsgiref", "xdrlib", "xml", "xmlrpc", "zipapp", "zipfile", "zipimport", "zlib",
    "zoneinfo"
}))

# Node.js built-in modules
NODE_STDLIB = frozenset({
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console",
    "constants", "crypto", "dgram", "diagnostics_channel", "dns", "domain",
    "events", "fs", "http", "http2", "https", "inspector", "module", "net",
    "os", "path", "perf_hooks", "process", "punycode", "querystring", "readline",
    "repl", "stream", "string_decoder", "timers", "tls", "trace_events", "tty",
    "url", "util", "v8", "vm", "wasi", "worker_threads", "zlib"
})

# Java standard library prefixes
JAVA_STDLIB_PREFIXES = (
    "java.", "javax.", "org.w3c.dom.", "org.xml.sax.", "sun.", "com.sun."
)

# C and C++ Standard Library Headers
C_STDLIB_HEADERS = frozenset({
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h",
    "inttypes.h", "iso646.h", "limits.h", "locale.h", "math.h", "setjmp.h",
    "signal.h", "stdalign.h", "stdarg.h", "stdatomic.h", "stdbool.h",
    "stddef.h", "stdint.h", "stdio.h", "stdlib.h", "stdnoreturn.h",
    "string.h", "tgmath.h", "threads.h", "time.h", "uchar.h", "wchar.h", "wctype.h"
})

CPP_STDLIB_HEADERS = frozenset({
    "iostream", "vector", "string", "map", "set", "unordered_map", "unordered_set",
    "algorithm", "memory", "utility", "functional", "chrono", "thread", "mutex",
    "future", "condition_variable", "queue", "deque", "stack", "list", "array",
    "tuple", "optional", "variant", "any", "span", "ranges", "concepts",
    "fstream", "sstream", "iomanip", "cmath", "cstdlib", "cstring", "cassert",
    "cstdint", "stdexcept", "exception", "typeinfo", "type_traits", "numeric"
})

# Recognized common 3rd-party ecosystems for accurate classification
COMMON_PYTHON_3RD_PARTY = frozenset({
    "numpy", "pandas", "scipy", "matplotlib", "seaborn", "sklearn", "torch",
    "tensorflow", "keras", "cv2", "flask", "fastapi", "django", "pydantic",
    "sqlalchemy", "requests", "httpx", "aiohttp", "uvicorn", "pytest", "celery",
    "redis", "psycopg2", "pil", "pillow", "bs4", "yaml", "networkx", "jinja2",
    "click", "typer", "rich", "boto3", "dotenv", "structlog"
})

COMMON_JS_3RD_PARTY = frozenset({
    "react", "react-dom", "react-router-dom", "vue", "angular", "axios",
    "lodash", "express", "next", "vite", "tailwindcss", "@tanstack/react-query",
    "lucide-react", "recharts", "redux", "zustand", "zod", "clsx"
})


# ─────────────────────────────────────────────────────────────────────────────
# Import Resolution Logic
# ─────────────────────────────────────────────────────────────────────────────

def resolve_internal_target(
    source_file: str,
    module: str,
    symbol: Optional[str],
    is_relative: bool,
    level: int,
    internal_files: List[str],
    language: Optional[str] = None,
) -> Optional[str]:
    """
    Deterministically resolves an import statement to a target file in the project.
    Returns the relative path of the target file, or None if not found in project.
    """
    if not module and not symbol:
        return None

    src_norm = source_file.replace("\\", "/").strip("/")
    src_dir = "/".join(src_norm.split("/")[:-1]) if "/" in src_norm else ""
    files_set = set(internal_files)
    files_lower_map = {f.lower(): f for f in internal_files}

    # Helper to check candidates
    def _find_match(cand: str) -> Optional[str]:
        cand_norm = cand.replace("\\", "/").strip("/")
        if cand_norm in files_set:
            return cand_norm
        if cand_norm.lower() in files_lower_map:
            return files_lower_map[cand_norm.lower()]
        return None

    # 1. Python Relative Imports (level > 0 or module starts with .)
    if is_relative and level > 0:
        parts = src_norm.split("/")
        # level=1: current package directory; level=2: parent directory
        base_parts = parts[:-level]
        mod_parts = module.split(".") if module else []
        combined_parts = base_parts + [p for p in mod_parts if p]

        # Candidate A: module as file
        cand_base = "/".join(combined_parts)
        for ext in [".py", "/__init__.py"]:
            m = _find_match(cand_base + ext)
            if m:
                return m

        # Candidate B: if symbol is a submodule (e.g. from . import utils)
        if symbol:
            sym_cand = (cand_base + "/" + symbol) if cand_base else symbol
            for ext in [".py", "/__init__.py"]:
                m = _find_match(sym_cand + ext)
                if m:
                    return m

    # 2. JavaScript / TypeScript Relative Imports (starts with ./)
    if module.startswith("."):
        clean_mod = module
        cur_dir = src_dir
        while clean_mod.startswith("../"):
            cur_dir = "/".join(cur_dir.split("/")[:-1]) if "/" in cur_dir else ""
            clean_mod = clean_mod[3:]
        if clean_mod.startswith("./"):
            clean_mod = clean_mod[2:]

        cand_prefix = f"{cur_dir}/{clean_mod}" if cur_dir else clean_mod
        for ext in ["", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js", "/index.jsx"]:
            m = _find_match(cand_prefix + ext)
            if m:
                return m

    # 3. Python Absolute / Dotted Module Resolution
    if module:
        mod_as_path = module.replace(".", "/")

        # Direct in root or same directory
        candidates = [
            mod_as_path + ".py",
            mod_as_path + "/__init__.py",
        ]
        if src_dir:
            candidates.extend([
                f"{src_dir}/{mod_as_path}.py",
                f"{src_dir}/{mod_as_path}/__init__.py",
            ])

        # Also check with "src/" prefix if repo uses src layout
        candidates.extend([
            f"src/{mod_as_path}.py",
            f"src/{mod_as_path}/__init__.py",
        ])

        # If symbol is a module file in that package (e.g. from models import user)
        if symbol:
            candidates.extend([
                f"{mod_as_path}/{symbol}.py",
                f"{src_dir}/{mod_as_path}/{symbol}.py" if src_dir else f"{symbol}.py",
                f"src/{mod_as_path}/{symbol}.py",
            ])

        for cand in candidates:
            m = _find_match(cand)
            if m:
                return m

    # 4. Java Package / Class Resolution
    # e.g. import com.example.student.Student; -> com/example/student/Student.java
    if module or symbol:
        java_candidates = []
        if module and symbol and symbol != "*":
            java_path = f"{module.replace('.', '/')}/{symbol}.java"
            java_candidates.append(java_path)
            java_candidates.append(f"src/main/java/{java_path}")
            java_candidates.append(f"src/{java_path}")
        elif module:
            java_path = f"{module.replace('.', '/')}.java"
            java_candidates.append(java_path)
            java_candidates.append(f"src/main/java/{java_path}")

        for cand in java_candidates:
            m = _find_match(cand)
            if m:
                return m

        # Fallback: check if symbol exists uniquely as Class.java in repository
        if symbol and symbol != "*":
            matches = [f for f in internal_files if f.endswith(f"/{symbol}.java") or f == f"{symbol}.java"]
            if len(matches) == 1:
                return matches[0]

    # 5. C/C++ Header Resolution
    if module and (module.endswith(".h") or module.endswith(".hpp")):
        cand_list = [
            f"{src_dir}/{module}" if src_dir else module,
            module,
            f"include/{module}",
            f"src/{module}",
        ]
        for cand in cand_list:
            m = _find_match(cand)
            if m:
                return m

    return None


# ─────────────────────────────────────────────────────────────────────────────
# 4-Way Import Classifier
# ─────────────────────────────────────────────────────────────────────────────

def classify_import(
    source_file: str,
    module: str,
    symbol: Optional[str],
    import_type: str,
    is_relative: bool,
    level: int,
    internal_files: List[str],
    manifest_names: Set[str],
    language: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """
    Classifies an import into one of 4 strict categories:
    - INTERNAL
    - EXTERNAL
    - STANDARD_LIBRARY
    - UNRESOLVED
    Returns: (category, resolved_target_or_None)
    """
    clean_mod = (module or "").strip()
    top_mod = clean_mod.split(".")[0].strip()
    top_lower = top_mod.lower()

    # 1. Check STANDARD_LIBRARY first
    if not is_relative and level == 0 and not clean_mod.startswith("."):
        # Python
        if top_lower in PY_STDLIB:
            return "STANDARD_LIBRARY", None
        # Node.js
        if top_lower in NODE_STDLIB or clean_mod.startswith("node:"):
            return "STANDARD_LIBRARY", None
        # Java
        if clean_mod.startswith(JAVA_STDLIB_PREFIXES):
            return "STANDARD_LIBRARY", None
        # C/C++
        if clean_mod in C_STDLIB_HEADERS or clean_mod in CPP_STDLIB_HEADERS:
            return "STANDARD_LIBRARY", None
        # Ada
        if clean_mod.startswith(("Ada.", "System.", "Interfaces.")):
            return "STANDARD_LIBRARY", None
        # VHDL
        if clean_mod.startswith(("IEEE.", "std.")):
            return "STANDARD_LIBRARY", None

    # 2. Check INTERNAL resolution
    resolved = resolve_internal_target(
        source_file=source_file,
        module=clean_mod,
        symbol=symbol,
        is_relative=is_relative,
        level=level,
        internal_files=internal_files,
        language=language,
    )
    if resolved:
        return "INTERNAL", resolved

    # If it was an explicit relative import but failed to resolve -> UNRESOLVED (not external!)
    if is_relative or level > 0 or clean_mod.startswith("."):
        return "UNRESOLVED", None

    # 3. Check EXTERNAL (Declared in manifests or recognized common ecosystem packages)
    norm_top = top_lower.replace("-", "_")
    if norm_top in manifest_names or top_lower in manifest_names:
        return "EXTERNAL", None

    if top_lower in COMMON_PYTHON_3RD_PARTY or top_lower in COMMON_JS_3RD_PARTY:
        return "EXTERNAL", None

    # 4. Otherwise UNRESOLVED
    return "UNRESOLVED", None


# ─────────────────────────────────────────────────────────────────────────────
# Unified Import Analyzer Orchestrator
# ─────────────────────────────────────────────────────────────────────────────

def analyze_project_imports(
    extraction_path: str,
    all_imports: List[Dict[str, Any]],
    manifest: Dict[str, Any],
    manifest_dependencies: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Main entry point for project-wide import extraction, classification, and graph generation.
    Returns complete import records, category statistics, and import relationship graph.
    """
    internal_files = [
        f["relative_path"].replace("\\", "/")
        for f in manifest.get("files", [])
        if not f.get("is_ignored")
    ]
    internal_files_set = set(internal_files)

    # Manifest dependency names for external matching
    manifest_names = set()
    if manifest_dependencies:
        for dep in manifest_dependencies:
            name = dep.get("name", "").lower().strip()
            if name:
                manifest_names.add(name)
                manifest_names.add(name.replace("-", "_"))
                manifest_names.add(name.replace("_", "-"))

    records: List[Dict[str, Any]] = []
    seen_records: Set[Tuple[str, str, Optional[str], Optional[int]]] = set()

    unique_modules: Set[str] = set()
    files_with_imports: Set[str] = set()
    category_counts = {
        "INTERNAL": 0,
        "EXTERNAL": 0,
        "STANDARD_LIBRARY": 0,
        "UNRESOLVED": 0,
    }
    module_counts: Counter = Counter()
    language_counts: Counter = Counter()

    # Graph elements
    graph_nodes: Dict[str, Dict[str, Any]] = {}
    graph_edges: List[Dict[str, Any]] = []
    seen_edges: Set[Tuple[str, str, str]] = set()

    for imp in all_imports:
        source_file = imp.get("file", "").replace("\\", "/")
        if not source_file:
            continue

        raw_mod = imp.get("module") or ""
        sym = imp.get("name")
        imp_type = (imp.get("type") or "DIRECT").upper()
        alias = imp.get("alias")
        line = imp.get("line") or 1
        is_rel = bool(imp.get("is_relative", False))
        lvl = int(imp.get("level", 0) or 0)
        lang = imp.get("language")

        # Deduplicate identical import records in the same file
        dedup_key = (source_file, raw_mod, sym, line)
        if dedup_key in seen_records:
            continue
        seen_records.add(dedup_key)

        category, resolved_target = classify_import(
            source_file=source_file,
            module=raw_mod,
            symbol=sym,
            import_type=imp_type,
            is_relative=is_rel,
            level=lvl,
            internal_files=internal_files,
            manifest_names=manifest_names,
            language=lang,
        )

        effective_mod = raw_mod or (sym or "unknown")
        record = {
            "id": f"{source_file}:{line}:{effective_mod}:{sym or ''}",
            "source_file": source_file,
            "imported_module": effective_mod,
            "module_name": effective_mod,
            "imported_symbol": sym if sym != raw_mod else None,
            "symbol_name": sym if sym != raw_mod else None,
            "import_type": imp_type,
            "alias": alias,
            "line_number": line,
            "resolved_target": resolved_target,
            "target_file": resolved_target,
            "dependency_category": category,
            "category": category,
        }
        records.append(record)

        if raw_mod:
            unique_modules.add(raw_mod)
            module_counts[raw_mod] += 1
        elif sym:
            unique_modules.add(sym)
            module_counts[sym] += 1

        if lang:
            language_counts[lang] += 1

        files_with_imports.add(source_file)
        category_counts[category] += 1

        # ── Graph Node & Edge Assembly ────────────────────────────────────────
        # 1. Source File Node
        src_node_id = f"FILE:{source_file}"
        if src_node_id not in graph_nodes:
            graph_nodes[src_node_id] = {
                "id": src_node_id,
                "label": source_file.split("/")[-1],
                "node_type": "FILE",
                "file_path": source_file,
                "category": "INTERNAL",
            }

        # 2. Target Node & Edge
        if category == "INTERNAL" and resolved_target:
            tgt_node_id = f"FILE:{resolved_target}"
            if tgt_node_id not in graph_nodes:
                graph_nodes[tgt_node_id] = {
                    "id": tgt_node_id,
                    "label": resolved_target.split("/")[-1],
                    "node_type": "FILE",
                    "file_path": resolved_target,
                    "category": "INTERNAL",
                }

            edge_key = (src_node_id, tgt_node_id, "IMPORTS")
            if edge_key not in seen_edges and src_node_id != tgt_node_id:
                seen_edges.add(edge_key)
                graph_edges.append({
                    "id": f"IMPORT:{source_file}->{resolved_target}",
                    "source_id": src_node_id,
                    "target_id": tgt_node_id,
                    "source": src_node_id,
                    "target": tgt_node_id,
                    "relationship_type": "IMPORTS",
                    "edge_type": "IMPORTS",
                    "evidence_file": source_file,
                    "evidence_line_start": line,
                    "evidence_type": "IMPORT",
                    "evidence_source": "import_analyzer",
                    "module": raw_mod,
                    "symbol": sym,
                    "category": category,
                })

        elif category == "EXTERNAL":
            ext_name = raw_mod.split(".")[0].strip() or "external_pkg"
            tgt_node_id = f"DEPENDENCY:{ext_name}"
            if tgt_node_id not in graph_nodes:
                graph_nodes[tgt_node_id] = {
                    "id": tgt_node_id,
                    "label": ext_name,
                    "node_type": "DEPENDENCY",
                    "file_path": None,
                    "category": "EXTERNAL",
                }

            edge_key = (src_node_id, tgt_node_id, "DEPENDS_ON")
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                graph_edges.append({
                    "id": f"DEP:{source_file}->{ext_name}",
                    "source_id": src_node_id,
                    "target_id": tgt_node_id,
                    "source": src_node_id,
                    "target": tgt_node_id,
                    "relationship_type": "DEPENDS_ON",
                    "edge_type": "DEPENDS_ON",
                    "evidence_file": source_file,
                    "evidence_line_start": line,
                    "evidence_type": "IMPORT",
                    "evidence_source": "import_analyzer",
                    "module": raw_mod,
                    "category": category,
                })

        elif category == "STANDARD_LIBRARY":
            std_name = raw_mod.split(".")[0].strip() or "stdlib"
            tgt_node_id = f"STDLIB:{std_name}"
            if tgt_node_id not in graph_nodes:
                graph_nodes[tgt_node_id] = {
                    "id": tgt_node_id,
                    "label": std_name,
                    "node_type": "PACKAGE",
                    "file_path": None,
                    "category": "STANDARD_LIBRARY",
                }

            edge_key = (src_node_id, tgt_node_id, "IMPORTS")
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                graph_edges.append({
                    "id": f"STDLIB:{source_file}->{std_name}",
                    "source_id": src_node_id,
                    "target_id": tgt_node_id,
                    "source": src_node_id,
                    "target": tgt_node_id,
                    "relationship_type": "IMPORTS",
                    "edge_type": "IMPORTS",
                    "evidence_file": source_file,
                    "evidence_line_start": line,
                    "evidence_type": "IMPORT",
                    "evidence_source": "import_analyzer",
                    "module": raw_mod,
                    "category": category,
                })

    summary = {
        "total_imports": len(records),
        "unique_modules": len(unique_modules),
        "internal_imports": category_counts["INTERNAL"],
        "external_imports": category_counts["EXTERNAL"],
        "stdlib_imports": category_counts["STANDARD_LIBRARY"],
        "unresolved_imports": category_counts["UNRESOLVED"],
        "files_with_imports": len(files_with_imports),
        "top_imported_modules": [
            {"module": mod, "count": cnt}
            for mod, cnt in module_counts.most_common(20)
        ],
        "language_breakdown": dict(language_counts),
    }

    logger.info(
        "Import analysis complete",
        total_imports=summary["total_imports"],
        internal=summary["internal_imports"],
        external=summary["external_imports"],
        stdlib=summary["stdlib_imports"],
        unresolved=summary["unresolved_imports"],
        files_with_imports=summary["files_with_imports"],
    )

    return {
        "summary": summary,
        "imports": records,
        "graph": {
            "nodes": list(graph_nodes.values()),
            "edges": graph_edges,
            "total_nodes": len(graph_nodes),
            "total_edges": len(graph_edges),
        },
    }

