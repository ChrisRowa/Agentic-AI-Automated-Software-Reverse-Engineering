"""
SRD (Software Requirements Document) Generator — Phase 7.
Distinct from SRS and FRD: focuses on software-level technical requirements,
interfaces, data schemas, quality attributes, and verifiable technical constraints.
Adapts content dynamically based on Target Audience, Detail Level, and Version.
"""
from typing import List, Dict, Any
from datetime import datetime
from backend.reqeng import safe_attr
from backend.reqeng.models import RequirementItem, DocumentGenerationConfig


def generate_srd(
    project_name: str,
    project: Any,
    requirements: List[RequirementItem],
    extraction_summary: Dict[str, Any],
    config: DocumentGenerationConfig,
    version: int = 1,
) -> str:
    """Generate a Software Requirements Document with audience and detail adaptation."""

    aud = getattr(config.audience, "value", str(config.audience)).lower()
    is_exec = aud in ("management", "stakeholder", "executive")
    
    dl = getattr(config.detail_level, "value", str(config.detail_level)).lower()
    is_summary = dl in ("summary", "brief")
    is_detailed = dl in ("detailed", "comprehensive")

    sec_reqs = [r for r in requirements if r.category and "Security" in r.category]
    perf_reqs = [r for r in requirements if r.category and "Performance" in r.category]
    data_reqs = [r for r in requirements if r.category and "Data" in r.category]
    iface_reqs = [r for r in requirements if r.category and "Interface" in r.category]
    arch_reqs = [r for r in requirements if r.category and ("Structural" in r.category or "Architectural" in r.category)]

    proj_id_str = str(safe_attr(project, "id", "PROJ"))[:8].upper()
    lang_dist = safe_attr(project, "detected_languages") or {}
    langs = ", ".join(f"{k} ({v}%)" for k, v in list(lang_dist.items())[:5]) if isinstance(lang_dist, dict) else "Not detected"
    frameworks = ", ".join(safe_attr(project, "detected_frameworks") or []) or "None detected"

    lines = []

    def h(level: int, text: str):
        lines.append(f"\n{'#' * level} {text}\n")

    def p(text: str):
        lines.append(f"{text}\n")

    # ─── HEADER ───────────────────────────────────────────────────────────────
    lines.append("# Software Requirements Document (SRD)\n")
    lines.append(f"**Document ID:** SRD-{proj_id_str}  \n"
                 f"**Project:** {project_name}  \n"
                 f"**Version:** v{version}  \n"
                 f"**Target Audience:** {'Executive / Stakeholder' if is_exec else 'Technical / Engineering'}  \n"
                 f"**Detail Level:** {'Summary / Brief' if is_summary else ('Detailed / Comprehensive' if is_detailed else 'Standard')}  \n"
                 f"**Date:** {datetime.utcnow().strftime('%Y-%m-%d')}  \n"
                 f"**Status:** DRAFT  \n")
    lines.append(f"\n> **Purpose Distinction:** This SRD focuses on software-level technical specifications: "
                 f"interfaces, data structures, quality attributes, and platform constraints. "
                 f"Functional behavior is detailed in the FRD; complete specifications are in the SRS.\n")

    # ─── EXECUTIVE / GOVERNANCE ADAPTATION ────────────────────────────────────
    if is_exec:
        h(2, "1. Executive Summary & Platform Governance")
        p(f"This Software Requirements Document establishes the technical governance and operational quality "
          f"baseline for **{project_name}**. It evaluates platform stability, architecture constraints, and "
          f"security requirements from an operational lifecycle perspective.")

        p("**Platform Architecture & Tech Stack:**")
        lines.append("| Technology Component | Technology In Use | Operational Implication |")
        lines.append("|:---|:---|:---|")
        lines.append(f"| Programming Languages | {langs} | Core skillset requirements |")
        lines.append(f"| Frameworks | {frameworks} | Application runtime ecosystem |")
        lines.append(f"| External Dependencies | {safe_attr(project, 'total_dependencies', 0)} packages | Supply chain & upgrade vulnerability surface |")
        lines.append("")

        h(2, "2. Operational Quality Attributes Scorecard")
        p("A summary assessment of the non-functional quality attributes governing system reliability:")
        lines.append("| Quality Dimension | Evaluated Requirement | Operational Governance Target | Status |")
        lines.append("|:---|:---|:---|:---|")
        lines.append(f"| Security Posture | {len(sec_reqs)} security controls identified | Cryptographic data isolation | {'Identified' if sec_reqs else 'Audit Required'} |")
        lines.append(f"| Performance & Scalability | {len(perf_reqs)} performance criteria | Sub-second response SLA | {'Identified' if perf_reqs else 'Benchmark Required'} |")
        lines.append(f"| Interface Reliability | {len(iface_reqs)} interface specifications | High availability API uptime | Operational baseline |")
        lines.append(f"| Architectural Soundness | {len(arch_reqs)} structural constraints | Maintainable modular design | SOURCE_INFERRED |")
        lines.append("")

        h(2, "3. Enterprise Integration & Compliance")
        p("1. **Data Security & Privacy:** Data stores must enforce access controls and encryption at rest.")
        p("2. **Platform Continuity:** External interfaces must maintain backward compatibility across deployments.")
        p("3. **Audit Trail:** Inferred constraints require formal approval prior to migration or refactoring.")

        return "\n".join(lines)

    # ─── TECHNICAL / ENGINEERING ADAPTATION ────────────────────────────────────
    h(2, "1. Software Architecture Environment")
    p(f"Technical runtime environment and stack characteristics for **{project_name}**:")
    p(f"- **Language Environment:** {langs}")
    p(f"- **Frameworks:** {frameworks}")
    p(f"- **Identified Classes:** {safe_attr(project, 'total_classes', 0)}")
    p(f"- **Identified Functions:** {safe_attr(project, 'total_functions', 0)}")
    p(f"- **API Endpoints:** {safe_attr(project, 'total_api_endpoints', 0) or 0}")
    p(f"- **External Dependencies:** {safe_attr(project, 'total_dependencies', 0)}")

    if is_summary:
        h(2, "2. Software Quality Attributes Matrix")
        lines.append("| Req ID | Attribute Category | Title | Verification Criteria | Status |")
        lines.append("|:---|:---|:---|:---|:---|")
        for req in (sec_reqs + perf_reqs + iface_reqs + data_reqs)[:15]:
            lines.append(f"| {req.req_id} | {req.category or 'Quality'} | {req.title[:40]} | {req.verification_status} | DRAFT |")
        lines.append("")

    else:
        h(2, "2. Software Interfaces & API Specifications")
        if iface_reqs:
            for req in iface_reqs:
                lines.append(f"\n### {req.req_id}: {req.title}\n")
                lines.append(f"- **Category:** {req.category}")
                lines.append(f"- **Origin:** {req.origin.value}")
                lines.append(f"- **Description:** {req.description}")
                if req.verification_criteria:
                    lines.append(f"- **Interface Verification Criteria:** {req.verification_criteria}")
                if req.source_files and config.include_evidence:
                    lines.append(f"- **Source Reference:** `{req.source_files[0].file}`")
        else:
            p("> No dedicated interface requirements identified in static analysis.")

        h(2, "3. Data Entities & Persistence Schemas")
        if data_reqs:
            for req in data_reqs:
                lines.append(f"\n### {req.req_id}: {req.title}\n")
                lines.append(f"- **Data Entity Description:** {req.description}")
                if is_detailed and req.related_symbols:
                    lines.append(f"- **Associated Schema Entities:** `{', '.join(req.related_symbols[:6])}`")
        else:
            p("> Data schemas derived from database models and entity definitions.")

        h(2, "4. Quality Attributes: Security, Performance & Reliability")
        for req in (sec_reqs + perf_reqs + arch_reqs):
            lines.append(f"\n### {req.req_id}: {req.title}\n")
            lines.append(f"- **Attribute:** {req.category}")
            lines.append(f"- **Requirement Statement:** {req.description}")
            if req.verification_criteria:
                lines.append(f"- **Verifiable Metric:** {req.verification_criteria}")
            if is_detailed and req.source_files and config.include_evidence:
                lines.append(f"- **Evidence Location:** `{req.source_files[0].file}`")

    h(2, f"{'3' if is_summary else '5'}. Verification & Compliance Criteria")
    p("All software requirements must be validated against unit tests and static code verification rules.")

    return "\n".join(lines)
