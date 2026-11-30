"""
Dependency Extractor for Reverse Engineering AI Platform.
Extracts project dependencies from manifest files (requirements.txt, package.json, etc.)
and external code imports across supported languages.
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Set
import structlog

logger = structlog.get_logger(__name__)

# Standard library modules for Python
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
    "wsgiref", "xdrlib", "xml", "xmlrpc", "zipapp", "zipfile", "zipimport", "zlib"
}))

# Node.js built-in modules
NODE_STDLIB = {
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console",
    "constants", "crypto", "dgram", "diagnostics_channel", "dns", "domain",
    "events", "fs", "http", "http2", "https", "inspector", "module", "net",
    "os", "path", "perf_hooks", "process", "punycode", "querystring", "readline",
    "repl", "stream", "string_decoder", "timers", "tls", "trace_events", "tty",
    "url", "util", "v8", "vm", "wasi", "worker_threads", "zlib"
}


def extract_manifest_dependencies(root_path: Path) -> List[Dict[str, Any]]:
    """Scan the extraction directory for standard dependency manifest files."""
    dependencies: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()

    for file_path in root_path.rglob("*"):
        if not file_path.is_file():
            continue

        filename = file_path.name.lower()
        rel_path = str(file_path.relative_to(root_path)).replace("\\", "/")

        # 1. requirements.txt / requirements-*.txt
        if filename == "requirements.txt" or (filename.startswith("requirements") and filename.endswith(".txt")):
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                for line in content.splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or line.startswith("-"):
                        continue
                    parts = re.split(r"(==|>=|<=|~=|>|<|!=|===)", line, maxsplit=1)
                    pkg_name = parts[0].strip()
                    version = "".join(parts[1:]).strip() if len(parts) > 1 else "latest"
                    if pkg_name:
                        key = f"pypi:{pkg_name.lower()}"
                        if key not in seen_keys:
                            seen_keys.add(key)
                            dependencies.append({
                                "name": pkg_name,
                                "version": version or "any",
                                "ecosystem": "PyPI",
                                "source_file": rel_path,
                                "type": "manifest",
                            })
            except Exception as e:
                logger.warning("Failed parsing requirements.txt", file=rel_path, error=str(e))

        # 2. package.json
        elif filename == "package.json" and "node_modules" not in rel_path:
            try:
                data = json.loads(file_path.read_text(encoding="utf-8", errors="ignore"))
                for dep, ver in data.get("dependencies", {}).items():
                    key = f"npm:{dep.lower()}"
                    if key not in seen_keys:
                        seen_keys.add(key)
                        dependencies.append({
                            "name": dep,
                            "version": str(ver),
                            "ecosystem": "npm",
                            "source_file": rel_path,
                            "type": "manifest",
                        })
                for dep, ver in data.get("devDependencies", {}).items():
                    key = f"npm:{dep.lower()}"
                    if key not in seen_keys:
                        seen_keys.add(key)
                        dependencies.append({
                            "name": dep,
                            "version": str(ver),
                            "ecosystem": "npm (dev)",
                            "source_file": rel_path,
                            "type": "dev_manifest",
                        })
            except Exception as e:
                logger.warning("Failed parsing package.json", file=rel_path, error=str(e))

        # 3. pyproject.toml
        elif filename == "pyproject.toml":
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                # Parse simple dependencies list: e.g. dependencies = ["flask>=2.0", ...]
                dep_matches = re.findall(r'["\']([a-zA-Z0-9_\-\.]+)(?:([=><~!^][^"\']+))?["\']', content)
                for pkg_name, ver in dep_matches:
                    pkg_lower = pkg_name.lower()
                    if pkg_lower in {"python", "setuptools", "wheel", "poetry", "flit"}:
                        continue
                    key = f"pypi:{pkg_lower}"
                    if key not in seen_keys:
                        seen_keys.add(key)
                        dependencies.append({
                            "name": pkg_name,
                            "version": ver.strip() if ver else "any",
                            "ecosystem": "PyPI",
                            "source_file": rel_path,
                            "type": "manifest",
                        })
            except Exception as e:
                logger.warning("Failed parsing pyproject.toml", file=rel_path, error=str(e))

        # 4. Pipfile
        elif filename == "pipfile":
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                in_packages = False
                for line in content.splitlines():
                    line = line.strip()
                    if line == "[packages]":
                        in_packages = True
                        continue
                    elif line.startswith("["):
                        in_packages = False
                    if in_packages and "=" in line:
                        pkg_name = line.split("=")[0].strip().strip('"\'')
                        ver = line.split("=")[1].strip().strip('"\'')
                        key = f"pypi:{pkg_name.lower()}"
                        if key not in seen_keys:
                            seen_keys.add(key)
                            dependencies.append({
                                "name": pkg_name,
                                "version": ver,
                                "ecosystem": "PyPI",
                                "source_file": rel_path,
                                "type": "manifest",
                            })
            except Exception as e:
                logger.warning("Failed parsing Pipfile", file=rel_path, error=str(e))

        # 5. pom.xml
        elif filename == "pom.xml":
            try:
                tree = ET.parse(file_path)
                root = tree.getroot()
                ns = {"m": root.tag.split("}")[0].strip("{")} if "}" in root.tag else {}
                dep_nodes = root.findall(".//m:dependency", ns) if ns else root.findall(".//dependency")
                for d in dep_nodes:
                    g = d.find("m:groupId", ns) if ns else d.find("groupId")
                    a = d.find("m:artifactId", ns) if ns else d.find("artifactId")
                    v = d.find("m:version", ns) if ns else d.find("version")
                    if a is not None and a.text:
                        name = f"{g.text}:{a.text}" if g is not None and g.text else a.text
                        version = v.text if v is not None and v.text else "any"
                        key = f"maven:{name.lower()}"
                        if key not in seen_keys:
                            seen_keys.add(key)
                            dependencies.append({
                                "name": name,
                                "version": version,
                                "ecosystem": "Maven",
                                "source_file": rel_path,
                                "type": "manifest",
                            })
            except Exception as e:
                logger.warning("Failed parsing pom.xml", file=rel_path, error=str(e))

        # 6. go.mod
        elif filename == "go.mod":
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                for m in re.finditer(r"require\s+(?:\(([\s\S]*?)\)|([^\s]+)\s+([^\s]+))", content):
                    if m.group(1):
                        for line in m.group(1).splitlines():
                            parts = line.strip().split()
                            if len(parts) >= 2 and not parts[0].startswith("//"):
                                key = f"go:{parts[0].lower()}"
                                if key not in seen_keys:
                                    seen_keys.add(key)
                                    dependencies.append({
                                        "name": parts[0],
                                        "version": parts[1],
                                        "ecosystem": "Go",
                                        "source_file": rel_path,
                                        "type": "manifest",
                                    })
                    elif m.group(2) and m.group(3):
                        key = f"go:{m.group(2).lower()}"
                        if key not in seen_keys:
                            seen_keys.add(key)
                            dependencies.append({
                                "name": m.group(2),
                                "version": m.group(3),
                                "ecosystem": "Go",
                                "source_file": rel_path,
                                "type": "manifest",
                            })
            except Exception as e:
                logger.warning("Failed parsing go.mod", file=rel_path, error=str(e))

        # 7. Cargo.toml
        elif filename == "cargo.toml":
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                in_deps = False
                for line in content.splitlines():
                    line = line.strip()
                    if line == "[dependencies]":
                        in_deps = True
                        continue
                    elif line.startswith("["):
                        in_deps = False
                    if in_deps and "=" in line:
                        parts = line.split("=", 1)
                        pkg_name = parts[0].strip()
                        ver = parts[1].strip().strip('"\'')
                        key = f"cargo:{pkg_name.lower()}"
                        if key not in seen_keys:
                            seen_keys.add(key)
                            dependencies.append({
                                "name": pkg_name,
                                "version": ver,
                                "ecosystem": "Cargo",
                                "source_file": rel_path,
                                "type": "manifest",
                            })
            except Exception as e:
                logger.warning("Failed parsing Cargo.toml", file=rel_path, error=str(e))

    return dependencies


def extract_external_code_dependencies(
    all_imports: List[Dict[str, Any]],
    internal_files: List[str],
) -> List[Dict[str, Any]]:
    """
    Extract external dependencies from source code imports.
    Filters out internal repo files, subdirectories, and system standard libraries.
    """
    internal_basenames = {
        Path(f).stem.lower() for f in internal_files
    }
    internal_paths = {
        f.replace("\\", "/").lower() for f in internal_files
    }
    # Also include directory names anywhere in internal paths
    internal_dirs = set()
    for f in internal_files:
        parts = Path(f.replace("\\", "/")).parts
        for part in parts:
            if "." not in part:
                internal_dirs.add(part.lower())

    external_deps: Dict[str, Dict[str, Any]] = {}

    for imp in all_imports:
        module = imp.get("module") or imp.get("name") or ""
        if not module:
            continue

        # Extract top-level package name (e.g. 'cv2' from 'cv2.aruco', 'flask' from 'flask.views')
        top_module = module.split(".")[0].strip()
        top_lower = top_module.lower()

        # Check if stdlib
        if top_lower in PY_STDLIB or top_lower in NODE_STDLIB:
            continue

        # Check if internal file, folder, or module
        if top_lower in internal_basenames or top_lower in internal_dirs:
            continue
        if any(top_lower == p.split("/")[0] for p in internal_paths if "/" in p):
            continue

        # Check relative imports
        if imp.get("is_relative", False) or imp.get("level", 0) > 0:
            continue

        if top_lower not in external_deps:
            external_deps[top_lower] = {
                "name": top_module,
                "version": "imported",
                "ecosystem": "Code Import",
                "source_file": imp.get("file", ""),
                "type": "code_import",
            }

    return list(external_deps.values())


def extract_all_dependencies(
    extraction_path: str,
    all_imports: List[Dict[str, Any]] = None,
    internal_files: List[str] = None,
) -> Dict[str, Any]:
    """
    Main entry point: combines manifest-declared dependencies and
    unresolved external code imports into a unified dependency list.
    """
    root = Path(extraction_path)
    manifest_deps = extract_manifest_dependencies(root)

    # Normalize manifest names
    manifest_names = {d["name"].lower().replace("-", "_") for d in manifest_deps}
    manifest_names.update({d["name"].lower().replace("_", "-") for d in manifest_deps})

    # External code imports
    code_deps = []
    if all_imports and internal_files:
        raw_code_deps = extract_external_code_dependencies(all_imports, internal_files)
        # Avoid duplicating manifest dependencies
        for cd in raw_code_deps:
            norm = cd["name"].lower().replace("-", "_")
            if norm not in manifest_names and cd["name"].lower() not in manifest_names:
                code_deps.append(cd)

    combined = manifest_deps + code_deps

    logger.info(
        "Extracted project dependencies",
        manifest_count=len(manifest_deps),
        code_import_count=len(code_deps),
        total_dependencies=len(combined),
    )

    return {
        "total_dependencies": len(combined),
        "manifest_dependencies": manifest_deps,
        "code_dependencies": code_deps,
        "all_dependencies": combined,
    }
