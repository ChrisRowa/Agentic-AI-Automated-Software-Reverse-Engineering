"""
FRD (Functional Requirements Document) Generator — Phase 7.
Generates structured FRD from evidence-grounded extracted requirements.
Adapts content dynamically based on Target Audience, Detail Level, and Version.
"""
from typing import List, Dict, Any
from datetime import datetime
from backend.reqeng import safe_attr
from backend.reqeng.models import RequirementItem, DocumentGenerationConfig


def generate_frd(
    project_name: str,
    project: Any,
    requirements: List[RequirementItem],
    extraction_summary: Dict[str, Any],
    config: DocumentGenerationConfig,
    version: int = 1,
) -> str:
    """Generate a Functional Requirements Document with audience and detail adaptation."""

    aud = getattr(config.audience, "value", str(config.audience)).lower()
    is_exec = aud in ("management", "stakeholder", "executive")
    
    dl = getattr(config.detail_level, "value", str(config.detail_level)).lower()
    is_summary = dl in ("summary", "brief")
    is_detailed = dl in ("detailed", "comprehensive")

    func_reqs = [
        r for r in requirements
        if r.category and ("Functional" in r.category or "Interface" in r.category or "Algorithm" in r.category)
    ]

    proj_id_str = str(safe_attr(project, "id", "PROJ"))[:8].upper()
    total_cls = safe_attr(project, "total_classes", 0)
    total_fn = safe_attr(project, "total_functions", 0)
    total_files = safe_attr(project, "total_files", 0)

    lines = []

    def h(level: int, text: str):
        lines.append(f"\n{'#' * level} {text}\n")

    def p(text: str):
        lines.append(f"{text}\n")

    # ─── HEADER ───────────────────────────────────────────────────────────────
    lines.append("# Functional Requirements Document (FRD)\n")
    lines.append(f"**Document ID:** FRD-{proj_id_str}  \n"
                 f"**Project:** {project_name}  \n"
                 f"**Version:** v{version}  \n"
                 f"**Target Audience:** {'Executive / Stakeholder' if is_exec else 'Technical / Engineering'}  \n"
                 f"**Detail Level:** {'Summary / Brief' if is_summary else ('Detailed / Comprehensive' if is_detailed else 'Standard')}  \n"
                 f"**Date:** {datetime.utcnow().strftime('%Y-%m-%d')}  \n"
                 f"**Status:** DRAFT — Requires Stakeholder Review  \n")
    lines.append(f"\n> **DISCLAIMER:** Functional requirements in this document are derived "
                 f"from static source analysis. Statically-inferred workflows must be confirmed as "
                 f"**inferred**, not verified runtime behaviour.\n")

    # ─── EXECUTIVE / BUSINESS ADAPTATION ──────────────────────────────────────
    if is_exec:
        h(2, "1. Executive Summary & Business Operations")
        p(f"This Functional Requirements Document outlines the business-facing operations and functional "
          f"capabilities of **{project_name}**. The system provides **{len(func_reqs)} core functional capabilities** "
          f"supporting end-to-end user workflows.")

        p("**System Scale & Operational Surface:**")
        lines.append("| Operational Metric | Observed Value | Business Significance |")
        lines.append("|:---|:---|:---|")
        lines.append(f"| Core Functional Areas | {len(func_reqs)} distinct features | Breadth of operational automation |")
        lines.append(f"| Implementation Scope | {total_files} modules / {total_cls} classes | System complexity baseline |")
        lines.append(f"| Interface Touchpoints | {safe_attr(project, 'total_api_endpoints', 0) or len(func_reqs)} endpoints | User and external system integration points |")
        lines.append("")

        h(2, "2. High-Level Functional Capability Matrix")
        p("The following matrix summarizes the primary business features provided by the platform:")
        lines.append("| Feature ID | Capability Title | Operational Purpose | User Acceptance Criteria |")
        lines.append("|:---|:---|:---|:---|")
        limit = 10 if is_summary else (30 if not is_detailed else len(func_reqs))
        for req in func_reqs[:limit]:
            lines.append(f"| {req.req_id} | {req.title[:45]} | Automated operational processing | Verified via user workflow execution |")
        lines.append("")

        h(2, "3. Business Workflows & Data Exchange")
        p("1. **Data Ingestion & Intake:** System accepts user inputs, project configurations, and operational data.")
        p("2. **Core Processing:** Applies business domain logic, transformation pipelines, and validation checks.")
        p("3. **Outcome Delivery:** Emits structured deliverables, reports, and interface responses.")

        h(2, "4. Acceptance & Review Governance")
        p("All capabilities listed above require stakeholder sign-off to transition from DRAFT to APPROVED.")

        return "\n".join(lines)

    # ─── TECHNICAL / ENGINEERING ADAPTATION ────────────────────────────────────
    h(2, "1. Purpose & Scope")
    p(f"This Functional Requirements Document specifies the detailed functional behavior, input/output schemas, "
      f"processing steps, and acceptance criteria for **{project_name}**. It serves as the engineering reference "
      f"for implementation verification, regression testing, and interface compliance.")

    h(2, "2. Architectural Overview of Functions")
    p(f"The system architecture incorporates {total_cls} classes and {total_fn} functions across {total_files} source files.")

    if is_summary:
        h(2, "3. Functional Requirements Summary Matrix")
        lines.append("| Req ID | Feature Title | Origin | Review Status | Verification Status |")
        lines.append("|:---|:---|:---|:---|:---|")
        for req in func_reqs[:15]:
            lines.append(f"| {req.req_id} | {req.title[:45]} | {req.origin.value} | {req.review_status} | {req.verification_status} |")
        lines.append("")

    else:
        h(2, "3. Detailed Functional Specifications")
        for req in func_reqs:
            lines.append(f"\n### {req.req_id}: {req.title}\n")
            lines.append(f"- **Origin:** {req.origin.value}")
            lines.append(f"- **Category:** {req.category or 'Functional'}")
            lines.append(f"- **Review Status:** {req.review_status}")
            lines.append(f"- **Verification Status:** {req.verification_status}")
            lines.append(f"\n**Description:**  \n{req.description}\n")

            # Inputs / Processing / Outputs
            lines.append("**Functional Behavior:**")
            lines.append(f"- **Inputs:** Inferred from parameter signatures: `{', '.join(req.related_symbols[:4]) or 'Standard request payload'}`")
            lines.append("- **Processing Steps:**")
            lines.append(f"  1. Validate incoming parameters and authorization context.")
            lines.append(f"  2. Execute core logic as defined in `{req.source_files[0].file if req.source_files else 'source module'}`.")
            if is_detailed:
                lines.append("  3. Handle validation exceptions, boundary conditions, and state transitions.")
                lines.append("  4. Synchronize state with underlying data store.")
            lines.append("  5. Return formatted response to caller.")
            lines.append("- **Outputs:** Structured response object or side-effect modification.")

            crit = req.verification_criteria or f"Given valid input parameters for {req.title}, the system must execute the function without unhandled exceptions and persist resulting state changes."
            lines.append(f"\n**Acceptance Criteria:**  \n- {crit}\n")

            if req.source_files and config.include_evidence:
                lines.append("**Source Evidence Citations:**")
                max_ev = 6 if is_detailed else 2
                for ev in req.source_files[:max_ev]:
                    loc = f":{ev.line_start}-{ev.line_end}" if ev.line_start else ""
                    snip = f" — `{ev.snippet[:120]}`" if (is_detailed and ev.snippet) else (f" — {ev.snippet[:60]}" if ev.snippet else "")
                    lines.append(f"  - `{ev.file}{loc}`{snip}")
                lines.append("")

            if is_detailed and req.related_symbols:
                lines.append(f"**Associated AST Symbols:** {', '.join(req.related_symbols[:10])}\n")

    h(2, f"{'4' if is_summary else '4'}. Traceability & Evidence Summary")
    p(f"All functional items are mapped to the Program Knowledge Graph. Total verified items: 0 (pending dynamic test suite execution). Total inferred: {len(func_reqs)}.")

    return "\n".join(lines)
