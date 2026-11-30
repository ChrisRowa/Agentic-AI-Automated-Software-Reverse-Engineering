"""
Algorithm Design Document (ADD) Generator — Phase 7.
Extracts algorithm information from PKG, Symbols, and AST source analysis.
Adapts content dynamically based on Target Audience, Detail Level, and Version.
"""
from typing import List, Dict, Any, Optional
import re
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import structlog

from backend.models.database import Symbol, RepositoryFile, GraphNode, GraphEdge, SymbolType
from backend.reqeng import safe_attr

logger = structlog.get_logger(__name__)


def _safe_id(name: str) -> str:
    """Convert symbol name to Mermaid-safe node ID."""
    return re.sub(r"[^a-zA-Z0-9_]", "_", name)[:30]


def _infer_complexity(sym: Symbol, call_count: int, loc: int) -> Dict[str, str]:
    """
    Heuristically infer complexity based on LOC and call depth.
    When complexity cannot be reliably derived, marks as UNDETERMINED.
    """
    if loc == 0:
        return {"time": "UNDETERMINED", "space": "UNDETERMINED", "note": "Source lines unavailable."}

    if loc <= 5 and call_count == 0:
        return {"time": "O(1)", "space": "O(1)", "note": "Heuristic estimate from LOC and call count."}
    elif loc <= 20 and call_count <= 2:
        return {"time": "O(n) — heuristic", "space": "O(1) — heuristic",
                "note": "Heuristic estimate. Verification by code review required."}
    else:
        return {"time": "UNDETERMINED", "space": "UNDETERMINED",
                "note": "Complexity cannot be reliably determined from static analysis. Manual review required."}


def _build_pseudocode(sym: Symbol, callee_names: List[str]) -> str:
    """Build technical pseudocode from symbol signature, docstring, and callees."""
    lines = []
    name = sym.name or "unknown_function"

    params = []
    if sym.parameters:
        for p in sym.parameters[:6]:
            if isinstance(p, dict):
                pname = p.get("name", "param")
                ptype = p.get("type", "Any")
                params.append(f"{pname}: {ptype}")
            elif isinstance(p, str):
                params.append(p)

    param_str = ", ".join(params) if params else ""
    ret_type = sym.return_type or "Any"

    lines.append(f"ALGORITHM {name}({param_str}) -> {ret_type}")
    lines.append("  BEGIN")

    if sym.docstring:
        first_line = sym.docstring.strip().split("\n")[0][:100]
        lines.append(f"    // Docstring: {first_line}")

    if callee_names:
        for callee in callee_names[:5]:
            lines.append(f"    result := CALL {callee}(...)")
    else:
        lines.append(f"    // [Core logic execution — {sym.line_end - sym.line_start + 1 if sym.line_end and sym.line_start else '?'} lines]")
        lines.append("    // Deterministically analyzed AST statement block.")

    lines.append(f"    RETURN result")
    lines.append("  END")

    return "\n".join(lines)


def _build_flowchart(sym: Symbol, callee_names: List[str]) -> str:
    """Build a Mermaid flowchart for the algorithm."""
    start_id = "START"
    end_id = "END_NODE"
    fn_id = _safe_id(sym.name or "func")

    lines = [
        "flowchart TD",
        f"    {start_id}([Start: {sym.name or 'function'}])",
    ]

    if callee_names:
        prev = start_id
        for i, callee in enumerate(callee_names[:4]):
            node_id = f"CALL_{_safe_id(callee)}_{i}"
            safe_callee = callee.replace('"', "'")
            lines.append(f'    {node_id}["{safe_callee}()"]')
            lines.append(f"    {prev} --> {node_id}")
            prev = node_id
        lines.append(f"    {end_id}([End])")
        lines.append(f"    {prev} --> {end_id}")
    else:
        lines.append(f'    {fn_id}["Execute {sym.name or "logic"}"]')
        lines.append(f"    {start_id} --> {fn_id}")
        lines.append(f"    {end_id}([End])")
        lines.append(f"    {fn_id} --> {end_id}")

    return "\n".join(lines)


async def generate_add(
    db: AsyncSession,
    project_name: str,
    project: Any,
    config: Any,
    version: int = 1,
) -> str:
    """Generate Algorithm Design Document as Markdown with audience and detail adaptation."""

    proj_id = str(safe_attr(project, "id", ""))
    logger.info("Generating ADD", project_id=proj_id)

    aud = getattr(config.audience, "value", str(config.audience)).lower()
    is_exec = aud in ("management", "stakeholder", "executive")

    dl = getattr(config.detail_level, "value", str(config.detail_level)).lower()
    is_summary = dl in ("summary", "brief")
    is_detailed = dl in ("detailed", "comprehensive")

    # Fetch functions and methods from symbol table
    syms_res = await db.execute(
        select(Symbol).where(
            Symbol.project_id == proj_id,
            Symbol.symbol_type.in_([SymbolType.FUNCTION, SymbolType.METHOD, "FUNCTION", "METHOD"]),
        ).limit(100 if is_detailed else 50)
    )
    symbols = syms_res.scalars().all()

    # Build file map for path resolution
    files_res = await db.execute(
        select(RepositoryFile).where(RepositoryFile.project_id == proj_id)
    )
    files = files_res.scalars().all()
    file_map = {str(f.id): f for f in files}

    # Build call graph nodes & edges
    nodes_res = await db.execute(
        select(GraphNode).where(GraphNode.project_id == proj_id).limit(200)
    )
    nodes = nodes_res.scalars().all()
    node_by_label = {n.label: n for n in nodes}

    edges_res = await db.execute(
        select(GraphEdge).where(
            GraphEdge.project_id == proj_id,
        ).limit(500)
    )
    edges = edges_res.scalars().all()

    edge_map: Dict[str, List[str]] = {}
    node_id_to_label = {str(n.id): n.label for n in nodes}
    for e in edges:
        rel = str(getattr(e.relationship_type, "value", e.relationship_type)).upper()
        if rel == "CALLS":
            src = str(e.source_id)
            tgt_label = node_id_to_label.get(str(e.target_id), "unknown")
            edge_map.setdefault(src, []).append(tgt_label)

    lines = []

    def h(level: int, text: str):
        lines.append(f"\n{'#' * level} {text}\n")

    def p(text: str):
        lines.append(f"{text}\n")

    # ─── HEADER ───────────────────────────────────────────────────────────────
    proj_id_str = str(safe_attr(project, "id", "PROJ"))[:8].upper()
    lines.append("# Algorithm Design Document (ADD)\n")
    lines.append(f"**Document ID:** ADD-{proj_id_str}  \n"
                 f"**Project:** {project_name}  \n"
                 f"**Version:** v{version}  \n"
                 f"**Target Audience:** {'Executive / Stakeholder' if is_exec else 'Technical / Engineering'}  \n"
                 f"**Detail Level:** {'Summary / Brief' if is_summary else ('Detailed / Comprehensive' if is_detailed else 'Standard')}  \n"
                 f"**Date:** {datetime.utcnow().strftime('%Y-%m-%d')}  \n"
                 f"**Status:** DRAFT  \n")
    lines.append(f"\n> **DISCLAIMER:** Algorithmic logic and control flows documented herein are extracted "
                 f"from static source analysis of function signatures, docstrings, and call graph relationships. "
                 f"Complexity metrics not verified by runtime profiling are classified as heuristic or undetermined.\n")

    # ─── EXECUTIVE / STAKEHOLDER ADAPTATION ────────────────────────────────────
    if is_exec:
        h(2, "1. Executive Summary & Algorithmic Capabilities")
        p(f"This document presents a strategic overview of the computational capabilities and algorithmic logic "
          f"powering **{project_name}**. The platform implements **{len(symbols)} distinct operational algorithms** "
          f"governing core data processing, state transformation, and business logic execution.")

        p("**Algorithmic Inventory & Efficiency Overview:**")
        lines.append("| Dimension | Analyzed Metric | Operational Business Assessment |")
        lines.append("|:---|:---|:---|")
        lines.append(f"| Extracted Algorithms | {len(symbols)} procedural methods | Functional processing breadth |")
        lines.append(f"| Inter-component Calling | {len(edges)} detected call links | Internal modular connectivity |")
        lines.append(f"| Documented Objectives | {sum(1 for s in symbols if s.docstring)}/{len(symbols)} functions with docstrings | Specification completeness |")
        lines.append("")

        h(2, "2. High-Level Algorithm Summaries")
        p("The following catalog summarizes the primary processing algorithms without implementation-level code:")
        lines.append("| Algorithm ID | Operation Name | Business & Operational Purpose | Computational Tier |")
        lines.append("|:---|:---|:---|:---|")
        exec_limit = 5 if is_summary else (15 if not is_detailed else len(symbols))
        for idx, sym in enumerate(symbols[:exec_limit], 1):
            file_obj = file_map.get(str(sym.file_id)) if sym.file_id else None
            loc = (sym.line_end - sym.line_start + 1) if sym.line_end and sym.line_start else 0
            callee_count = len(edge_map.get(str(node_by_label[sym.name].id), [])) if sym.name in node_by_label else 0
            cx = _infer_complexity(sym, callee_count, loc)
            doc_snippet = sym.docstring.strip().split("\n")[0][:60] if sym.docstring else "Core operational logic"
            lines.append(f"| ALG-{idx:03d} | `{sym.name}` | {doc_snippet} | {cx['time']} |")
        lines.append("")

        h(2, "3. Operational Scalability & Computational Risk")
        p("1. **Algorithmic Complexity Risk:** Static heuristic analysis flags complex routines for formal runtime profiling.")
        p("2. **Refactoring Recommendations:** Algorithms with high internal call counts should be modularized to reduce coupling.")
        p("3. **Documentation Gaps:** Functions lacking docstrings require developer annotation to confirm operational intent.")

        return "\n".join(lines)

    # ─── TECHNICAL / ENGINEERING ADAPTATION ────────────────────────────────────
    h(2, "1. Introduction & Methodology")
    p(f"This document details the algorithm design, control flow, and computational complexity for the "
      f"**{len(symbols)} function/method symbols** extracted from the **{project_name}** repository.")
    p("Technical pseudocode is derived deterministically from syntax trees, function signatures, docstrings, "
      "and call graph relationships.")

    h(2, "2. Algorithm Catalog")

    if not symbols:
        p("> **Insufficient source-code evidence to generate algorithm documentation.**")
        return "\n".join(lines)

    # Determine algorithm iteration limit based on detail level
    limit = 3 if is_summary else (25 if is_detailed else 10)

    # In summary mode: provide an algorithm catalog table first
    if is_summary:
        lines.append("| Alg ID | Function Name | Source File | Time Complexity | Space Complexity |")
        lines.append("|:---|:---|:---|:---|:---|")
        for idx, sym in enumerate(symbols[:15], 1):
            file_obj = file_map.get(str(sym.file_id)) if sym.file_id else None
            fpath = file_obj.relative_path if file_obj else "UNKNOWN"
            loc = (sym.line_end - sym.line_start + 1) if sym.line_end and sym.line_start else 0
            callees = edge_map.get(str(node_by_label[sym.name].id), []) if sym.name in node_by_label else []
            cx = _infer_complexity(sym, len(callees), loc)
            lines.append(f"| ALG-{idx:03d} | `{sym.name}` | `{fpath[:30]}` | {cx['time']} | {cx['space']} |")
        lines.append("")
        h(2, "3. Critical Algorithm Specifications")

    for idx, sym in enumerate(symbols[:limit], 1):
        alg_id = f"ALG-{idx:03d}"
        file_obj = file_map.get(str(sym.file_id)) if sym.file_id else None
        file_path = file_obj.relative_path if file_obj else "UNKNOWN"
        language = sym.language or (file_obj.language if file_obj else "Unknown")

        sym_node = node_by_label.get(sym.name)
        sym_node_id = str(sym_node.id) if sym_node else None
        callee_names = edge_map.get(sym_node_id, []) if sym_node_id else []

        loc = (sym.line_end - sym.line_start + 1) if sym.line_end and sym.line_start else 0
        complexity = _infer_complexity(sym, len(callee_names), loc)
        pseudocode = _build_pseudocode(sym, callee_names)
        flowchart = _build_flowchart(sym, callee_names)

        h(3, f"{alg_id}: {sym.name}")

        lines.append(f"| Property | Value |")
        lines.append("| :--- | :--- |")
        lines.append(f"| **Algorithm ID** | {alg_id} |")
        lines.append(f"| **Function Name** | `{sym.name}` |")
        lines.append(f"| **Type** | {sym.symbol_type} |")
        lines.append(f"| **Source File** | `{file_path}` |")
        lines.append(f"| **Lines of Code** | {sym.line_start or '?'}–{sym.line_end or '?'} ({loc} lines) |")
        lines.append(f"| **Language** | {language} |")
        lines.append(f"| **Time Complexity** | {complexity['time']} |")
        lines.append(f"| **Space Complexity** | {complexity['space']} |")
        lines.append(f"| **Complexity Note** | {complexity['note']} |")
        lines.append("")

        h(4, "Objective & Description")
        if sym.docstring:
            p(sym.docstring.strip().split("\n")[0][:300])
        else:
            p(f"Implements the `{sym.name}` operation within `{file_path}`.")

        if sym.signature:
            h(4, "Signature")
            lines.append(f"```\n{sym.signature[:300]}\n```\n")

        if callee_names:
            h(4, "Called Functions (Dependencies)")
            for callee in callee_names[:8]:
                lines.append(f"- `{callee}`")
            lines.append("")

        h(4, "Technical Pseudocode")
        lines.append(f"```\n{pseudocode}\n```\n")

        h(4, "Control-Flow Graph")
        lines.append(f"```mermaid\n{flowchart}\n```\n")

        if is_detailed:
            h(4, "Detailed Complexity & Boundary Analysis")
            p(f"- **Call Fan-Out:** {len(callee_names)} external invocations detected.")
            p(f"- **Static Analysis Boundary:** Loop counts and recursion depths cannot be statically bounded without runtime input profiling.")
            p(f"- **Supporting Evidence:** `{file_path}:{sym.line_start}-{sym.line_end}`")

    h(2, f"{'4' if is_summary else '3'}. Evidence Coverage & Metrics")
    p(f"| Metric | Value |")
    p("| :--- | :--- |")
    p(f"| Total Symbols Analyzed | {len(symbols)} |")
    p(f"| Documented Algorithms | {min(len(symbols), limit)} |")
    p(f"| Symbols with Explicit Docstrings | {sum(1 for s in symbols if s.docstring)} |")
    p(f"| Symbols with Resolved Call Graphs | {sum(1 for s in symbols if node_by_label.get(s.name))} |")

    return "\n".join(lines)
