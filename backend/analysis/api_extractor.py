"""
API Endpoint Extractor for Reverse Engineering AI Platform.
Extracts web API endpoints, HTTP methods, paths, and handlers from
Flask, FastAPI, Django, and Express.js applications using static AST & regex analysis.
"""
import ast
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import structlog

logger = structlog.get_logger(__name__)


def extract_flask_endpoints(
    functions: List[Dict[str, Any]],
    file_path: str,
) -> List[Dict[str, Any]]:
    """Extract Flask / Blueprint route decorators from function metadata."""
    endpoints = []

    for fn in functions:
        decorators = fn.get("decorators", [])
        for dec in decorators:
            # Matches @app.route('/path', methods=['GET', 'POST']) or @bp.route(...)
            m = re.search(
                r"\b(?:app|bp|blueprint|router|api|main_bp|auth_bp)\.route\s*\(\s*['\"]([^'\"]+)['\"](?:,\s*methods\s*=\s*\[([^\]]+)\])?",
                dec,
            )
            if m:
                path = m.group(1)
                methods_raw = m.group(2)
                if methods_raw:
                    methods = [
                        m_str.strip().strip("'\"").upper()
                        for m_str in methods_raw.split(",")
                        if m_str.strip()
                    ]
                else:
                    methods = ["GET"]

                for method in methods:
                    endpoints.append({
                        "id": f"API:{file_path}::{method}:{path}",
                        "method": method,
                        "path": path,
                        "handler": fn["name"],
                        "file_path": file_path,
                        "line_start": fn.get("line_start"),
                        "line_end": fn.get("line_end"),
                        "framework": "Flask",
                        "docstring": fn.get("docstring"),
                    })

    return endpoints


def extract_fastapi_endpoints(
    functions: List[Dict[str, Any]],
    file_path: str,
) -> List[Dict[str, Any]]:
    """Extract FastAPI / Starlette route decorators from function metadata."""
    endpoints = []
    methods_pattern = r"(?:get|post|put|delete|patch|options|head)"

    for fn in functions:
        decorators = fn.get("decorators", [])
        for dec in decorators:
            m = re.search(
                rf"\b(?:app|router|api_router|api)\.({methods_pattern})\s*\(\s*['\"]([^'\"]+)['\"]",
                dec,
                re.IGNORECASE,
            )
            if m:
                method = m.group(1).upper()
                path = m.group(2)
                endpoints.append({
                    "id": f"API:{file_path}::{method}:{path}",
                    "method": method,
                    "path": path,
                    "handler": fn["name"],
                    "file_path": file_path,
                    "line_start": fn.get("line_start"),
                    "line_end": fn.get("line_end"),
                    "framework": "FastAPI",
                    "docstring": fn.get("docstring"),
                })

    return endpoints


def extract_django_endpoints_from_file(abs_path: Path, rel_path: str) -> List[Dict[str, Any]]:
    """Extract Django urlpatterns paths from urls.py."""
    endpoints = []
    try:
        content = abs_path.read_text(encoding="utf-8", errors="ignore")
        matches = re.finditer(
            r"(?:path|re_path)\s*\(\s*['\"]([^'\"]*)['\"]\s*,\s*([a-zA-Z0-9_\.]+)",
            content,
        )
        for m in matches:
            path = "/" + m.group(1).lstrip("^").rstrip("$")
            handler = m.group(2)
            endpoints.append({
                "id": f"API:{rel_path}::GET:{path}",
                "method": "ANY",
                "path": path,
                "handler": handler,
                "file_path": rel_path,
                "line_start": content[:m.start()].count("\n") + 1,
                "line_end": content[:m.end()].count("\n") + 1,
                "framework": "Django",
                "docstring": None,
            })
    except Exception as e:
        logger.warning("Failed parsing Django urls", file=rel_path, error=str(e))
    return endpoints


def extract_express_endpoints_from_file(abs_path: Path, rel_path: str) -> List[Dict[str, Any]]:
    """Extract Express.js app.get/post/put/delete route definitions."""
    endpoints = []
    try:
        content = abs_path.read_text(encoding="utf-8", errors="ignore")
        pattern = r"\b(?:app|router)\.(get|post|put|delete|patch)\s*\(\s*['\"]([^'\"]+)['\"]"
        for m in re.finditer(pattern, content, re.IGNORECASE):
            method = m.group(1).upper()
            path = m.group(2)
            endpoints.append({
                "id": f"API:{rel_path}::{method}:{path}",
                "method": method,
                "path": path,
                "handler": "anonymous",
                "file_path": rel_path,
                "line_start": content[:m.start()].count("\n") + 1,
                "line_end": content[:m.end()].count("\n") + 1,
                "framework": "Express",
                "docstring": None,
            })
    except Exception as e:
        logger.warning("Failed parsing Express routes", file=rel_path, error=str(e))
    return endpoints


def extract_all_api_endpoints(
    extraction_path: str,
    parse_results: Dict[str, Any],
    manifest: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Main entry point: detects and extracts all HTTP API endpoints across the codebase.
    """
    root = Path(extraction_path)
    all_endpoints: List[Dict[str, Any]] = []
    seen_endpoints: Set[str] = set()

    # 1. Process parsed Python functions and methods for Flask & FastAPI routes
    all_functions = parse_results.get("all_functions", [])
    all_classes = parse_results.get("all_classes", [])

    functions_by_file: Dict[str, List[Dict[str, Any]]] = {}
    for fn in all_functions:
        f = fn.get("file", "")
        functions_by_file.setdefault(f, []).append(fn)

    for cls in all_classes:
        f = cls.get("file", "")
        for m in cls.get("methods", []):
            functions_by_file.setdefault(f, []).append(m)

    for f, fns in functions_by_file.items():
        flask_eps = extract_flask_endpoints(fns, f)
        for ep in flask_eps:
            key = f"{ep['method']}:{ep['path']}"
            if key not in seen_endpoints:
                seen_endpoints.add(key)
                all_endpoints.append(ep)

        fastapi_eps = extract_fastapi_endpoints(fns, f)
        for ep in fastapi_eps:
            key = f"{ep['method']}:{ep['path']}"
            if key not in seen_endpoints:
                seen_endpoints.add(key)
                all_endpoints.append(ep)

    # 2. Check for Django urls.py files
    for file_rec in manifest.get("files", []):
        rel = file_rec.get("relative_path", "")
        if "urls.py" in rel.lower():
            abs_p = root / rel
            if abs_p.exists():
                dj_eps = extract_django_endpoints_from_file(abs_p, rel)
                for ep in dj_eps:
                    key = f"{ep['method']}:{ep['path']}"
                    if key not in seen_endpoints:
                        seen_endpoints.add(key)
                        all_endpoints.append(ep)

    # 3. Check for Express JS/TS files
    for file_rec in manifest.get("files", []):
        rel = file_rec.get("relative_path", "")
        lang = (file_rec.get("language") or "").lower()
        if lang in {"javascript", "typescript"} and any(
            k in rel.lower() for k in ["route", "router", "app.", "server.", "api."]
        ):
            abs_p = root / rel
            if abs_p.exists():
                exp_eps = extract_express_endpoints_from_file(abs_p, rel)
                for ep in exp_eps:
                    key = f"{ep['method']}:{ep['path']}"
                    if key not in seen_endpoints:
                        seen_endpoints.add(key)
                        all_endpoints.append(ep)

    logger.info("Extracted API endpoints", total_endpoints=len(all_endpoints))

    return {
        "total_endpoints": len(all_endpoints),
        "endpoints": all_endpoints,
    }
