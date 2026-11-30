"""
Parser dispatcher — selects the right parser for each language.
Handles multi-language repository parsing.
"""
import structlog
from pathlib import Path
from typing import Dict, Any, Optional

from backend.parsers.python_parser import PythonASTParser
from backend.parsers.javascript_parser import JavaScriptParser, TypeScriptParser
from backend.parsers.c_cpp_parser import CAndCppParser
from backend.parsers.java_parser import JavaParser
from backend.parsers.ada_parser import AdaParser
from backend.parsers.vhdl_parser import VHDLParser

logger = structlog.get_logger(__name__)


def _make_c_parser(file_path: str, relative_path: str):
    return CAndCppParser(file_path=file_path, relative_path=relative_path, is_cpp=False)


def _make_cpp_parser(file_path: str, relative_path: str):
    return CAndCppParser(file_path=file_path, relative_path=relative_path, is_cpp=True)


# Languages we can deeply analyze
SUPPORTED_PARSERS = {
    "Python": PythonASTParser,
    "JavaScript": JavaScriptParser,
    "TypeScript": TypeScriptParser,
    "Java": JavaParser,
    "C": _make_c_parser,
    "C++": _make_cpp_parser,
    "C/C++ Header": _make_c_parser,
    "C++ Header": _make_cpp_parser,
    "Ada": AdaParser,
    "VHDL": VHDLParser,
}


def parse_file(
    file_path: str,
    relative_path: str,
    language: str,
) -> Optional[Dict[str, Any]]:
    """
    Parse a single file and return extracted AST/structure information.
    Returns None if the language is not supported.
    """
    parser_class = SUPPORTED_PARSERS.get(language)
    if not parser_class:
        return {
            "file": relative_path,
            "language": language,
            "supported": False,
            "message": f"Language {language} not yet supported for deep analysis.",
            "classes": [],
            "functions": [],
            "imports": [],
            "calls": [],
            "success": False,
        }

    try:
        parser = parser_class(file_path=file_path, relative_path=relative_path)
        result = parser.parse()
        result["supported"] = True
        return result
    except Exception as e:
        logger.warning("Parser error", file=relative_path, language=language, error=str(e))
        return {
            "file": relative_path,
            "language": language,
            "supported": True,
            "classes": [],
            "functions": [],
            "imports": [],
            "calls": [],
            "errors": [{"message": str(e)}],
            "success": False,
        }


def parse_repository(
    extraction_path: str,
    file_records: list,
    cached_file_results: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Parse all supported files in the repository.
    Supports bounded parallel parsing via ThreadPoolExecutor and incremental cache reuse.
    Deterministic output order is strictly preserved by sorting by original record index.
    """
    import os
    import concurrent.futures
    from pathlib import Path
    root = Path(extraction_path)

    results = []
    all_classes = []
    all_functions = []
    all_imports = []
    all_calls = []
    all_interfaces = []
    all_variables = []
    parse_errors = []
    unsupported_languages = set()

    total = len(file_records)
    cache_hits = 0

    # Worker function for each file
    def _parse_item(item):
        idx, rec = item
        lang = rec.get("language")
        if not lang or rec.get("is_config_file") or rec.get("is_documentation"):
            return idx, None, lang, rec, False

        rel_p = rec["relative_path"]
        c_hash = rec.get("content_hash")

        # Check incremental cache
        if cached_file_results and rel_p in cached_file_results:
            cached_entry = cached_file_results[rel_p]
            if cached_entry.get("content_hash") == c_hash and cached_entry.get("result"):
                return idx, cached_entry["result"], lang, rec, True

        abs_p = root / rel_p
        if not abs_p.exists():
            return idx, None, lang, rec, False

        res = parse_file(
            file_path=str(abs_p),
            relative_path=rel_p,
            language=lang,
        )
        return idx, res, lang, rec, False

    # Execute parsing (parallel if > 2 files to avoid thread overhead on single-file analysis)
    if len(file_records) <= 2:
        raw_results = [_parse_item(entry) for entry in enumerate(file_records)]
    else:
        max_workers = min(8, os.cpu_count() or 4)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            raw_results = list(executor.map(_parse_item, enumerate(file_records)))

    # Sort strictly by original index to ensure 100% deterministic ordering!
    raw_results.sort(key=lambda x: x[0])

    parsed = 0
    for idx, result, language, file_record, from_cache in raw_results:
        if from_cache:
            cache_hits += 1

        if not result:
            continue

        rel_path = file_record["relative_path"]
        results.append(result)

        if not result.get("supported", True):
            unsupported_languages.add(language)
            continue

        if result.get("success"):
            parsed += 1
            for cls in result.get("classes", []):
                cls["file"] = rel_path
                cls["language"] = language
                all_classes.append(cls)

            for fn in result.get("functions", []):
                fn["file"] = rel_path
                fn["language"] = language
                all_functions.append(fn)

            for imp in result.get("imports", []):
                imp["file"] = rel_path
                all_imports.append(imp)

            for call in result.get("calls", []):
                call["file"] = rel_path
                all_calls.append(call)

            for iface in result.get("interfaces", []):
                iface["file"] = rel_path
                iface["language"] = language
                all_interfaces.append(iface)

            vars_raw = result.get("variables", []) or result.get("global_variables", [])
            for var in vars_raw:
                if isinstance(var, dict):
                    var["file"] = rel_path
                    var["language"] = language
                    all_variables.append(var)
                elif isinstance(var, str):
                    all_variables.append({"name": var, "file": rel_path, "language": language})
        else:
            parse_errors.extend(result.get("errors", []))

    logger.info(
        "Repository parsing complete",
        total_files=total,
        parsed=parsed,
        cache_hits=cache_hits,
        classes=len(all_classes),
        functions=len(all_functions),
        imports=len(all_imports),
        interfaces=len(all_interfaces),
        variables=len(all_variables),
    )

    return {
        "file_results": results,
        "all_classes": all_classes,
        "all_functions": all_functions,
        "all_imports": all_imports,
        "all_calls": all_calls,
        "all_interfaces": all_interfaces,
        "all_variables": all_variables,
        "parse_errors": parse_errors,
        "unsupported_languages": list(unsupported_languages),
        "stats": {
            "total_files": total,
            "parsed_files": parsed,
            "total_classes": len(all_classes),
            "total_functions": len(all_functions),
            "total_imports": len(all_imports),
            "total_calls": len(all_calls),
            "total_interfaces": len(all_interfaces),
            "total_variables": len(all_variables),
        },
    }
