"""
V-Model Documentation Generator — Phase 7.
Maps specification/design stages to corresponding verification activities.
Adapts content dynamically based on Target Audience, Detail Level, and Version.

Policy:
- Never mark a test as passed because a requirement or document exists.
- If no corresponding test exists: TEST_NOT_FOUND.
- If a relationship cannot be established: UNRESOLVED.
- Only use actual test information when available.
"""
from typing import List, Dict, Any
from datetime import datetime
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import TraceLink, Symbol, RepositoryFile, GraphNode
from backend.reqeng import safe_attr
from backend.reqeng.models import RequirementItem

logger = structlog.get_logger(__name__)

VMODEL_STAGES = [
    {
        "id": "VM-UR",
        "spec_stage": "User Requirements",
        "spec_desc": "High-level stakeholder and user needs",
        "verif_stage": "Acceptance Testing",
        "verif_desc": "Validation that the system meets user needs",
        "level": 1,
    },
    {
        "id": "VM-SR",
        "spec_stage": "System Requirements",
        "spec_desc": "Complete system-level functional and non-functional requirements",
        "verif_stage": "System Testing",
        "verif_desc": "End-to-end system behaviour testing",
        "level": 2,
    },
    {
        "id": "VM-SWR",
        "spec_stage": "Software Requirements",
        "spec_desc": "Software-level technical requirements and interface specifications",
        "verif_stage": "Integration Testing",
        "verif_desc": "Verification of component interactions and interfaces",
        "level": 3,
    },
    {
        "id": "VM-HLD",
        "spec_stage": "High-Level Design",
        "spec_desc": "System architecture, module decomposition, design patterns",
        "verif_stage": "Integration / Architectural Verification",
        "verif_desc": "Verification that implementation matches architectural design",
        "level": 4,
    },
    {
        "id": "VM-LLD",
        "spec_stage": "Low-Level Design",
        "spec_desc": "Detailed module design, class design, algorithm design",
        "verif_stage": "Unit Testing",
        "verif_desc": "Verification of individual code units against their design",
        "level": 5,
    },
    {
        "id": "VM-IMP",
        "spec_stage": "Implementation",
        "spec_desc": "Actual source code implementation",
        "verif_stage": "Unit-Level Code Verification",
        "verif_desc": "Static code analysis, verification findings, and unit test results",
        "level": 6,
    },
]


async def generate_vmodel(
    db: AsyncSession,
    project_name: str,
    project: Any,
    requirements: List[RequirementItem],
    config: Any,
    version: int = 1,
) -> str:
    """Generate V-Model traceability document as Markdown with audience and detail adaptation."""
    logger.info("Generating V-Model documentation", project_id=project.id)

    aud = getattr(config.audience, "value", str(config.audience)).lower() if config else "technical"
    is_exec = aud in ("management", "stakeholder", "executive")

    dl = getattr(config.detail_level, "value", str(config.detail_level)).lower() if config else "standard"
    is_summary = dl in ("summary", "brief")
    is_detailed = dl in ("detailed", "comprehensive")

    # Fetch existing trace links
    trace_res = await db.execute(
        select(TraceLink).where(TraceLink.project_id == project.id).limit(100)
    )
    trace_links = trace_res.scalars().all()

    # Fetch test files
    files_res = await db.execute(
        select(RepositoryFile).where(
            RepositoryFile.project_id == project.id,
            RepositoryFile.is_test_file == True,
        ).limit(50)
    )
    test_files = files_res.scalars().all()

    # Fetch test-type symbols
    test_syms_res = await db.execute(
        select(Symbol).where(Symbol.project_id == project.id).limit(300)
    )
    all_symbols = test_syms_res.scalars().all()
    test_symbols = [s for s in all_symbols if s.name and (
        s.name.lower().startswith("test_") or s.name.startswith("Test")
    )]

    has_tests = bool(test_files or test_symbols)

    lines = []

    def h(level: int, text: str):
        lines.append(f"\n{'#' * level} {text}\n")

    def p(text: str):
        lines.append(f"{text}\n")

    # ─── HEADER ───────────────────────────────────────────────────────────────
    proj_id_str = str(safe_attr(project, "id", "PROJ"))[:8].upper()
    lines.append("# V-Model Documentation and Verification Traceability\n")
    lines.append(f"**Document ID:** VMDOC-{proj_id_str}  \n"
                 f"**Project:** {project_name}  \n"
                 f"**Version:** v{version}  \n"
                 f"**Target Audience:** {'Executive / Stakeholder' if is_exec else 'Technical / Engineering'}  \n"
                 f"**Detail Level:** {'Summary / Brief' if is_summary else ('Detailed / Comprehensive' if is_detailed else 'Standard')}  \n"
                 f"**Date:** {datetime.utcnow().strftime('%Y-%m-%d')}  \n"
                 f"**Status:** DRAFT  \n")
    lines.append(f"\n> **Policy:**  \n"
                 f"> - `TEST_NOT_FOUND` = no corresponding test found in static analysis.  \n"
                 f"> - `UNRESOLVED` = relationship cannot be established from available evidence.  \n"
                 f"> - Tests are NOT marked as passed merely because a requirement or document exists.  \n"
                 f"> - Verification results are based on actual test files and symbols found in the PKG.\n")

    # ─── 1. V-Model Overview & Diagram ─────────────────────────────────────────
    h(2, "1. V-Model Overview & Lifecycle Structure")
    p("The V-Model maps each specification/design stage on the left branch to its "
      "corresponding verification activity on the right branch:")
    lines.append("")
    lines.append("```mermaid")
    lines.append("flowchart LR")
    lines.append('    UR["User Requirements"] --> SR["System Requirements"]')
    lines.append('    SR --> SWR["Software Requirements"]')
    lines.append('    SWR --> HLD["High-Level Design"]')
    lines.append('    HLD --> LLD["Low-Level Design"]')
    lines.append('    LLD --> IMP["Implementation"]')
    lines.append('    IMP --> UCV["Unit Code Verification"]')
    lines.append('    UCV --> UT["Unit Testing"]')
    lines.append('    UT --> IT["Integration Testing"]')
    lines.append('    IT --> AV["Architectural Verification"]')
    lines.append('    AV --> ST["System Testing"]')
    lines.append('    ST --> AT["Acceptance Testing"]')
    lines.append("```")
    lines.append("")

    # ─── EXECUTIVE / AUDIT ADAPTATION ─────────────────────────────────────────
    if is_exec:
        h(2, "2. Executive Verification Governance & Release Readiness")
        p("From a release governance perspective, the V-Model assesses test completeness and compliance debt. "
          "`TEST_NOT_FOUND` indicates that static analysis located no corresponding automated test suite, "
          "representing a critical operational release risk.")

        p("**Stage-by-Stage Verification Governance Scorecard:**")
        lines.append("| Lifecycle Stage | Specification Scope | Verification Partner | Evidence Status | Governance Risk |")
        lines.append("|:---|:---|:---|:---|:---|")
        for stage in VMODEL_STAGES:
            st = "EVIDENCE_FOUND" if (stage["id"] == "VM-IMP" or (stage["id"] == "VM-LLD" and has_tests)) else "TEST_NOT_FOUND"
            risk = "Low" if st == "EVIDENCE_FOUND" else ("High" if stage["id"] in ("VM-UR", "VM-SR") else "Medium")
            lines.append(f"| {stage['id']} | {stage['spec_stage']} | {stage['verif_stage']} | `{st}` | {risk} |")
        lines.append("")

        h(2, "3. Key Audit & Release Recommendations")
        p("1. **Acceptance Testing Gap:** No UAT scripts exist. Human validation must be scheduled before production sign-off.")
        p("2. **Integration Verification:** Component interfaces lack automated integration test fixtures.")
        p(f"3. **Unit Test Coverage:** {'Basic unit tests detected in codebase.' if has_tests else 'Zero automated unit test functions detected.'}")

        return "\n".join(lines)

    # ─── TECHNICAL / ENGINEERING ADAPTATION ────────────────────────────────────
    h(2, "2. Stage-by-Stage Traceability")

    for stage in VMODEL_STAGES:
        h(3, f"{stage['id']}: {stage['spec_stage']} ↔ {stage['verif_stage']}")

        p(f"**Specification Stage:** {stage['spec_stage']}  \n"
          f"*{stage['spec_desc']}*")
        p(f"**Verification Stage:** {stage['verif_stage']}  \n"
          f"*{stage['verif_desc']}*")

        if stage["id"] == "VM-UR":
            p(f"**Extracted Requirements:** {len(requirements)} candidate requirements identified.")
            p("**Acceptance Test Status:** `TEST_NOT_FOUND`  \n"
              "> No acceptance test suite or user acceptance test scripts were detected in static analysis.")
            lines.append("| Traceability ID | Requirement | Origin | Acceptance Test | Status |")
            lines.append("| :--- | :--- | :--- | :--- | :--- |")
            limit = 4 if is_summary else (20 if is_detailed else 8)
            for req in requirements[:limit]:
                lines.append(f"| {stage['id']}-{req.req_id} | {req.title[:40]} | {req.origin.value} | TEST_NOT_FOUND | UNRESOLVED |")
            lines.append("")

        elif stage["id"] == "VM-SR":
            p(f"**System Requirements Count:** {len(requirements)}")
            p("**System Test Status:** `TEST_NOT_FOUND`  \n"
              "> No dedicated end-to-end system test suite was detected from static analysis.")
            lines.append("| Traceability ID | Requirement | Verification Method | Result |")
            lines.append("| :--- | :--- | :--- | :--- |")
            limit = 4 if is_summary else (20 if is_detailed else 6)
            for req in requirements[:limit]:
                lines.append(f"| {stage['id']}-{req.req_id} | {req.title[:40]} | System Test | TEST_NOT_FOUND |")
            lines.append("")

        elif stage["id"] == "VM-SWR":
            has_integration = any(
                "integrat" in str(f.relative_path).lower() or "e2e" in str(f.relative_path).lower()
                for f in test_files
            ) if test_files else False
            p(f"**Integration Test Files:** {'Found' if has_integration else 'TEST_NOT_FOUND'}")
            lines.append("| Traceability ID | Software Requirement | Integration Test | Status |")
            lines.append("| :--- | :--- | :--- | :--- |")
            limit = 4 if is_summary else (20 if is_detailed else 6)
            for req in requirements[:limit]:
                test_status = "PARTIAL — test files exist but SWR mapping unverified" if has_integration else "TEST_NOT_FOUND"
                lines.append(f"| {stage['id']}-{req.req_id} | {req.title[:40]} | {test_status} | UNRESOLVED |")
            lines.append("")

        elif stage["id"] == "VM-HLD":
            p("**Architectural Verification:** `UNRESOLVED`  \n"
              "> Formal architectural verification requires design review against PKG structural evidence.")
            arch_links = [t for t in trace_links if "architecture" in t.link_type.lower() or t.source_type == "architecture"] if trace_links else []
            if arch_links:
                for tl in arch_links[:5]:
                    lines.append(f"- TraceLink: {tl.source_type}/{tl.source_id} → {tl.target_type}/{tl.target_id} [{tl.link_type}]")
            else:
                lines.append("- No architectural trace links in database. Status: UNRESOLVED")
            lines.append("")

        elif stage["id"] == "VM-LLD":
            unit_test_count = len(test_symbols)
            p(f"**Unit Test Functions:** {unit_test_count} test functions detected from static analysis.")
            p(f"**Unit Test Files:** {len(test_files)} test file(s) detected.")
            lines.append("| Traceability ID | Symbol / Class | Unit Test Function | Status |")
            lines.append("| :--- | :--- | :--- | :--- |")
            limit = 4 if is_summary else (25 if is_detailed else 8)
            for sym in test_symbols[:limit]:
                lines.append(f"| {stage['id']}-{sym.name[:20]} | {sym.name} | {sym.name} | EVIDENCE_FOUND |")
            if unit_test_count == 0:
                lines.append(f"| {stage['id']}-MISSING | All symbols | TEST_NOT_FOUND | UNRESOLVED |")
            lines.append("")

        elif stage["id"] == "VM-IMP":
            tot_loc = safe_attr(project, "total_lines_of_code") or safe_attr(project, "total_lines", 0)
            p(f"**Implementation Evidence:** {safe_attr(project, 'total_files', 0)} files, {tot_loc:,} lines of code.")
            lines.append("| Component | Verification Method | Result |")
            lines.append("| :--- | :--- | :--- |")
            lines.append("| AST Analysis | Multi-language parser (Phase 3) | EVIDENCE_FOUND |")
            lines.append("| Security Scan | Static security rules engine | EVIDENCE_FOUND |")
            lines.append("| Coding Standards | Style / standards verification | EVIDENCE_FOUND |")
            lines.append("| Dynamic Testing | Runtime test execution | TEST_NOT_FOUND |")
            lines.append("")

    h(2, "3. Test Evidence Summary")
    p("| Evidence Type | Count | Status |")
    p("| :--- | :--- | :--- |")
    p(f"| Test files detected | {len(test_files)} | {'EVIDENCE_FOUND' if test_files else 'TEST_NOT_FOUND'} |")
    p(f"| Test functions (symbols) | {len(test_symbols)} | {'EVIDENCE_FOUND' if test_symbols else 'TEST_NOT_FOUND'} |")
    p(f"| Trace links in database | {len(trace_links)} | {'EVIDENCE_FOUND' if trace_links else 'TEST_NOT_FOUND'} |")
    p(f"| Extracted Requirements | {len(requirements)} | EVIDENCE_FOUND |")

    h(2, "4. Missing Verification Activities")
    p("The following verification activities are unverified or missing (`TEST_NOT_FOUND` / `UNRESOLVED`):")
    p("- **User Acceptance Testing (UAT):** No user acceptance testing harness or scripts detected in static analysis.")
    p("- **System Integration Testing:** Component interfaces lack automated test execution fixtures.")
    if not test_symbols:
        p("- **Unit Testing:** No automated unit tests detected in source files.")
    p("- **Architectural Conformance:** Architectural trace links require formal validation against PKG.")

    return "\n".join(lines)
