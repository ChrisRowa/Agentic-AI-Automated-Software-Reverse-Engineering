"""
SRS (Software Requirements Specification) Generator — Phase 7.
Generates structured SRS from evidence-grounded extracted requirements.
Adapts content dynamically based on Target Audience, Detail Level, and Version.
"""
from typing import List, Dict, Any, Optional
from datetime import datetime
from backend.reqeng import safe_attr
from backend.reqeng.models import RequirementItem, DocumentGenerationConfig


def generate_srs(
    project_name: str,
    project: Any,
    requirements: List[RequirementItem],
    extraction_summary: Dict[str, Any],
    config: DocumentGenerationConfig,
    sections: Optional[List[str]] = None,
    version: int = 1,
) -> str:
    """Generate a structured SRS document as Markdown with audience & detail adaptation."""

    # Audience & Detail Level Normalization
    aud = getattr(config.audience, "value", str(config.audience)).lower()
    is_exec = aud in ("management", "stakeholder", "executive")
    
    dl = getattr(config.detail_level, "value", str(config.detail_level)).lower()
    is_summary = dl in ("summary", "brief")
    is_detailed = dl in ("detailed", "comprehensive")

    # Requirement Classifications
    func_reqs = [r for r in requirements if r.category and "Functional" in r.category and "Non" not in r.category]
    nfr_reqs = [r for r in requirements if r.category and "Non-Functional" in r.category]
    sec_reqs = [r for r in requirements if r.category and "Security" in r.category]
    perf_reqs = [r for r in requirements if r.category and "Performance" in r.category]
    rel_reqs = [r for r in requirements if r.category and "Reliability" in r.category]
    iface_reqs = [r for r in requirements if r.category and "Interface" in r.category]
    data_reqs = [r for r in requirements if r.category and "Data" in r.category]
    arch_reqs = [r for r in requirements if r.category and ("Structural" in r.category or "Architectural" in r.category)]

    lang_dist = safe_attr(project, "detected_languages") or {}
    langs_str = ", ".join([f"{k} ({v}%)" for k, v in list(lang_dist.items())[:5]]) if isinstance(lang_dist, dict) else ""
    frameworks = ", ".join(safe_attr(project, "detected_frameworks") or []) or "None detected"
    total_loc = safe_attr(project, "total_lines_of_code") or safe_attr(project, "total_lines", 0)
    proj_id_str = str(safe_attr(project, "id", "PROJ"))[:8].upper()

    lines = []

    def h(level: int, text: str):
        lines.append(f"\n{'#' * level} {text}\n")

    def p(text: str):
        lines.append(f"{text}\n")

    def req_block(req: RequirementItem):
        lines.append(f"\n#### {req.req_id}: {req.title}\n")
        lines.append(f"- **Origin:** {req.origin.value}")
        lines.append(f"- **Category:** {req.category or 'Unclassified'}")
        lines.append(f"- **Review Status:** {req.review_status}")
        lines.append(f"- **Verification Status:** {req.verification_status}")
        lines.append(f"\n**Description:**  \n{req.description}\n")
        if req.verification_criteria:
            lines.append(f"**Verification Criteria:**  \n{req.verification_criteria}\n")
        
        # Evidence depth tailored to detail level
        if req.source_files and config.include_evidence:
            lines.append("**Source Evidence:**")
            max_ev = 8 if is_detailed else 3
            for ev in req.source_files[:max_ev]:
                loc = f":{ev.line_start}-{ev.line_end}" if ev.line_start else ""
                snip = f" — `{ev.snippet[:120]}`" if (is_detailed and ev.snippet) else (f" — {ev.snippet[:60]}" if ev.snippet else "")
                lines.append(f"  - `{ev.file}{loc}`{snip}")
            lines.append("")
        
        if req.related_symbols:
            max_syms = 15 if is_detailed else 5
            lines.append(f"**Related Symbols:** {', '.join(req.related_symbols[:max_syms])}\n")

    # ─── COMMON DOCUMENT HEADER ────────────────────────────────────────────────
    lines.append(f"# Software Requirements Specification (SRS)\n")
    lines.append(f"**Document ID:** SRS-{proj_id_str}  \n"
                 f"**Project:** {project_name}  \n"
                 f"**Version:** v{version}  \n"
                 f"**Target Audience:** {'Executive / Stakeholder' if is_exec else 'Technical / Engineering'}  \n"
                 f"**Detail Level:** {'Summary / High-Level' if is_summary else ('Detailed / Comprehensive' if is_detailed else 'Standard')}  \n"
                 f"**Date:** {datetime.utcnow().strftime('%Y-%m-%d')}  \n"
                 f"**Status:** DRAFT — Requires Stakeholder Review  \n")
    lines.append(f"\n> **IMPORTANT DISCLAIMER**  \n"
                 f"> {extraction_summary.get('disclaimer', '')}\n")

    # ─── EXECUTIVE / STAKEHOLDER ADAPTATION ────────────────────────────────────
    if is_exec:
        h(2, "1. Executive Summary & Business Scope")
        p(f"This document provides a high-level requirements overview for **{project_name}**, "
          f"derived from automated static analysis of the codebase. It communicates core system capabilities, "
          f"operational requirements, and governance risks to support technical investment and modernization decisions.")
        
        p("**Key System Metric Rollup:**")
        lines.append("| Dimension | Observed Metric | Governance Assessment |")
        lines.append("|:---|:---|:---|")
        lines.append(f"| Primary Technology | {safe_attr(project, 'primary_language') or 'Unknown'} ({frameworks}) | Core ecosystem baseline |")
        lines.append(f"| Codebase Scale | {safe_attr(project, 'total_files', 0)} files / {total_loc:,} LOC | Operational maintenance surface |")
        lines.append(f"| Extracted Capabilities | {len(requirements)} candidate requirements | {len(func_reqs)} functional / {len(nfr_reqs)+len(sec_reqs)} quality attributes |")
        lines.append(f"| Inferred Evidence Ratio | {sum(1 for r in requirements if r.origin.value == 'SOURCE_INFERRED')}/{len(requirements)} | Requires stakeholder confirmation |")
        lines.append("")

        h(2, "2. Business & Operational Risk Analysis")
        p("The following risk register highlights architectural and verification gaps identified during reverse engineering:")
        lines.append("| Risk Area | Identified Gap | Operational Impact | Recommended Action |")
        lines.append("|:---|:---|:---|:---|")
        lines.append("| Specification Certainty | Requirements derived from AST | Risk of misinterpreting legacy code intent | Schedule formal stakeholder review |")
        lines.append("| Verification Coverage | Dynamic test suite unconfirmed | Unverified runtime edge cases | Commission acceptance testing (UAT) |")
        if sec_reqs:
            lines.append(f"| Security & Governance | {len(sec_reqs)} security constraints detected | Access control and data flow compliance | Audit security controls |")
        else:
            lines.append("| Security & Governance | No explicit security rules in AST | Unclear threat mitigation baseline | Conduct formal threat model |")
        lines.append("| Dependency Risk | External third-party packages | Long-term maintenance and vulnerability risk | Review dependency manifest |")
        lines.append("")

        h(2, "3. Core System Capabilities")
        p(f"The system provides **{len(func_reqs)} functional capabilities** categorized by business operational areas:")
        if func_reqs:
            lines.append("| Capability ID | Feature Description | Review Status | Business Significance |")
            lines.append("|:---|:---|:---|:---|")
            for req in func_reqs[: (10 if is_summary else 30)]:
                lines.append(f"| {req.req_id} | {req.title[:50]} | {req.review_status} | Core operational workflow |")
            lines.append("")
        else:
            p("> *No functional capabilities could be derived from available code structure.*")

        h(2, "4. Verification & Governance Summary")
        p("A summary of verification status across all extracted requirements:")
        lines.append("| Category | Total Count | Inferred (Unconfirmed) | Confirmed | Verification Status |")
        lines.append("|:---|:---|:---|:---|:---|")
        lines.append(f"| Functional Requirements | {len(func_reqs)} | {len(func_reqs)} | 0 | DRAFT |")
        lines.append(f"| Security Requirements | {len(sec_reqs)} | {len(sec_reqs)} | 0 | UNVERIFIED |")
        lines.append(f"| Performance & Scalability | {len(perf_reqs)} | {len(perf_reqs)} | 0 | UNVERIFIED |")
        lines.append(f"| Interface Specifications | {len(iface_reqs)} | {len(iface_reqs)} | 0 | DRAFT |")
        lines.append("")

        h(2, "5. Executive Recommendations & Next Steps")
        p("1. **Stakeholder Alignment:** Review and approve the candidate capabilities listed in Section 3.")
        p("2. **UAT Test Plan:** Formulate formal user acceptance testing criteria for all critical workflows.")
        p("3. **Security Audit:** Validate that authentication and encryption policies comply with enterprise standards.")

        return "\n".join(lines)

    # ─── TECHNICAL / ENGINEERING ADAPTATION ────────────────────────────────────
    h(2, "1. Technical Introduction & Scope")
    p(f"This Software Requirements Specification (SRS) establishes the technical baseline for the "
      f"**{project_name}** software repository. All specifications are deterministically reverse-engineered "
      f"from the Abstract Syntax Tree (AST), Program Knowledge Graph (PKG), and static symbol tables.")
    p(f"The repository encompasses **{safe_attr(project, 'total_files', 0)} files**, **{safe_attr(project, 'total_classes', 0)} classes**, "
      f"**{safe_attr(project, 'total_functions', 0)} functions**, and **{total_loc:,} lines of code**.")

    h(2, "2. System Architecture & Technical Environment")
    p(f"- **Primary Language:** {safe_attr(project, 'primary_language') or 'Unknown'}")
    p(f"- **Language Distribution:** {langs_str or 'Not detected'}")
    p(f"- **Detected Frameworks:** {frameworks}")
    p(f"- **External Package Dependencies:** {safe_attr(project, 'total_dependencies', 0)}")
    p(f"- **Detected API Endpoints:** {safe_attr(project, 'total_api_endpoints', 0) or 0}")

    h(2, "3. Definitions, Acronyms and Abbreviations")
    lines.append("| Acronym | Expansion | Context in Project |")
    lines.append("|:---|:---|:---|")
    lines.append("| PKG | Program Knowledge Graph | Graph database capturing classes, functions, and cross-references |")
    lines.append("| AST | Abstract Syntax Tree | Deterministic syntax tree representation generated by tree-sitter |")
    lines.append("| RTM | Requirement Traceability Matrix | Bidirectional mapping between requirements and code symbols |")
    lines.append("| SOURCE_INFERRED | Static Analysis Artifact | Inferred code behavior requiring developer/stakeholder validation |")
    lines.append("| UNVERIFIED | Verification State | Requirement not yet verified by automated unit or integration tests |")
    lines.append("")

    # If Summary Mode for Technical: Present high-level requirements table
    if is_summary:
        h(2, "4. Functional Requirements Summary")
        p("Top-level summary of functional requirements extracted from system interfaces and classes:")
        lines.append("| Req ID | Title | Category | Origin | Verification Status |")
        lines.append("|:---|:---|:---|:---|:---|")
        for req in func_reqs[:15]:
            lines.append(f"| {req.req_id} | {req.title[:45]} | {req.category or 'FR'} | {req.origin.value} | {req.verification_status} |")
        lines.append("")

        h(2, "5. Non-Functional & Security Requirements Summary")
        lines.append("| Req ID | Title | Category | Status |")
        lines.append("|:---|:---|:---|:---|")
        for req in (sec_reqs + perf_reqs + rel_reqs + arch_reqs)[:15]:
            lines.append(f"| {req.req_id} | {req.title[:50]} | {req.category} | {req.verification_status} |")
        lines.append("")

    else:
        # Standard or Detailed Mode: Full Requirements Decomposition
        h(2, "4. User Classes & System Roles")
        p("Inferred user roles interacting with the system components:")
        lines.append("| Role / Actor | System Interface | Description |")
        lines.append("|:---|:---|:---|")
        lines.append(f"| API Consumer | External HTTP/RPC | Interfaces with {safe_attr(project, 'total_api_endpoints', 0) or 'detected'} API endpoints |")
        lines.append("| System Administrator | Configuration & CLI | Manages runtime configuration, environment variables, and persistence |")
        lines.append("| Internal Subsystem | Method & Module Calls | Internal inter-service components communicating via local imports |")
        lines.append("")

        h(2, "5. Functional Requirements")
        if func_reqs:
            for req in func_reqs:
                req_block(req)
        else:
            p("> **No functional requirements identified from static source code evidence.**")

        h(2, "6. Non-Functional Requirements")
        all_nfr = nfr_reqs + arch_reqs + perf_reqs + rel_reqs
        if all_nfr:
            for req in all_nfr:
                req_block(req)
        else:
            p("> No non-functional requirements could be derived from static code evidence.")

        h(2, "7. Security Requirements")
        if sec_reqs:
            for req in sec_reqs:
                req_block(req)
        else:
            p("> No explicit security rules or cryptographic requirements were identified in static analysis.")

        h(2, "8. External Interface Requirements")
        if iface_reqs:
            for req in iface_reqs:
                req_block(req)
        else:
            p("> No external interface requirements identified.")

    # ─── TRACEABILITY MATRIX ──────────────────────────────────────────────────
    h(2, f"{'6' if is_summary else '9'}. Requirement Traceability Matrix (RTM)")
    p("The following matrix maps extracted requirements to exact code evidence in the repository:")
    lines.append("| Req ID | Requirement Title | Primary Source File | Origin | Verification Status |")
    lines.append("|:---|:---|:---|:---|:---|")
    rtm_limit = 20 if is_summary else (100 if is_detailed else 50)
    for req in requirements[:rtm_limit]:
        src = req.source_files[0].file if req.source_files else "PKG General Node"
        lines.append(f"| {req.req_id} | {req.title[:45]} | `{src[:40]}` | {req.origin.value} | {req.verification_status} |")
    lines.append("")

    # ─── LIMITATIONS & ASSUMPTIONS ────────────────────────────────────────────
    h(2, f"{'7' if is_summary else '10'}. Evidence Limitations & Unresolved Assumptions")
    p(f"- **Static Analysis Boundary:** Runtime performance, latency thresholds, and memory consumption cannot be guaranteed solely from source AST.")
    p(f"- **Inferred Behavior Disclaimer:** All {len(requirements)} requirements are reverse-engineered and must undergo human stakeholder verification before being treated as formal contractual specifications.")
    p(f"- **Analyzed Inventory:** {extraction_summary.get('total_symbols', 0)} symbols, {extraction_summary.get('total_files', 0)} files.")

    return "\n".join(lines)
