"""
Evidence-grounded requirement extraction from the Program Knowledge Graph, Symbols,
and Repository Files for Phase 7 document generation.

Extraction policy:
- Facts derived from PKG/AST are labelled SOURCE_INFERRED and require stakeholder confirmation.
- Facts derived from project documentation files are labelled DOCUMENT_EXTRACTED.
- No requirements are invented without evidence.
- If evidence is unavailable, the gap is explicitly reported.
"""
from typing import List, Dict, Any, Tuple
import re
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import (
    Project, RepositoryFile, Symbol, GraphNode, GraphEdge,
    SymbolType, NodeType, RelationshipType
)
from backend.reqeng.models import RequirementItem, RequirementOriginEnum, SourceEvidenceRef

logger = structlog.get_logger(__name__)

# Canonical requirement categories
CAT_FUNCTIONAL = "Functional Requirement"
CAT_INTERFACE = "Interface Requirement"
CAT_DATA = "Data Requirement"
CAT_SECURITY = "Security Requirement"
CAT_PERFORMANCE = "Performance Requirement"
CAT_RELIABILITY = "Reliability Requirement"
CAT_STRUCTURAL = "Structural / Architectural Requirement"
CAT_ALGORITHM = "Algorithm Requirement"


def _make_req_id(prefix: str, counter: int) -> str:
    return f"{prefix}-{counter:03d}"


async def extract_requirements(
    db: AsyncSession,
    project_id: str,
    project: Project,
) -> Tuple[List[RequirementItem], Dict[str, Any]]:
    """
    Extract all candidate requirements from the project's PKG, symbols, and files.
    Returns (requirements_list, extraction_summary).
    """
    logger.info("Extracting requirements from project", project_id=project_id)

    requirements: List[RequirementItem] = []
    extraction_summary: Dict[str, Any] = {
        "source": "static_program_analysis",
        "disclaimer": (
            "All requirements listed as SOURCE_INFERRED are derived from static code analysis "
            "of the PKG and AST. They represent inferred system behaviour, not confirmed stakeholder "
            "requirements. These must be reviewed and approved by stakeholders before use in "
            "formal specifications."
        ),
        "evidence_available": True,
        "total_symbols": 0,
        "total_api_nodes": 0,
        "total_files": 0,
    }

    # --- Fetch Data ---
    files_res = await db.execute(
        select(RepositoryFile).where(RepositoryFile.project_id == project_id).limit(200)
    )
    files = files_res.scalars().all()

    symbols_res = await db.execute(
        select(Symbol).where(Symbol.project_id == project_id).limit(500)
    )
    symbols = symbols_res.scalars().all()

    nodes_res = await db.execute(
        select(GraphNode).where(GraphNode.project_id == project_id).limit(300)
    )
    nodes = nodes_res.scalars().all()

    extraction_summary["total_symbols"] = len(symbols)
    extraction_summary["total_files"] = len(files)

    source_files = [f for f in files if not f.is_config_file and not f.is_documentation]
    doc_files = [f for f in files if f.is_documentation]
    api_nodes = [n for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() in ["API", "INTERFACE"]]
    extraction_summary["total_api_nodes"] = len(api_nodes)

    counter = {
        "FR": 1, "NFR": 1, "IR": 1, "DR": 1,
        "SEC": 1, "PERF": 1, "REL": 1, "ARCH": 1, "ALG": 1
    }

    if not symbols and not nodes and not source_files:
        extraction_summary["evidence_available"] = False
        return [], extraction_summary

    # ─── 1. Functional Requirements from API & Interface nodes ───────────────
    for node in api_nodes:
        req_id = _make_req_id("SRS-FR", counter["FR"])
        counter["FR"] += 1
        evidence = []
        if node.file_path:
            evidence.append(SourceEvidenceRef(
                file=node.file_path,
                line_start=node.line_start,
                line_end=node.line_end,
                snippet=f"API node: {node.label}",
            ))
        requirements.append(RequirementItem(
            req_id=req_id,
            title=f"Provide {node.label} interface",
            description=(
                f"The system shall expose a '{node.label}' interface or endpoint "
                f"as identified in the program knowledge graph. "
                f"[SOURCE_INFERRED from static analysis of PKG node: {node.label}]"
            ),
            category=CAT_INTERFACE,
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=evidence,
            related_nodes=[node.label],
            evidence_summary=f"PKG API/Interface node '{node.label}' at {node.file_path}",
            verification_criteria=f"The {node.label} interface must be accessible and return expected outputs.",
            verification_status="UNVERIFIED",
            review_status="DRAFT",
        ))

    # ─── 2. Functional Requirements from Classes / Modules ──────────────────
    class_symbols = [s for s in symbols if str(getattr(s.symbol_type, "value", s.symbol_type)).upper() == "CLASS"]
    for sym in class_symbols[:20]:
        req_id = _make_req_id("SRS-FR", counter["FR"])
        counter["FR"] += 1
        file_ref = []
        if sym.file_id:
            # Find file path
            matched = next((f for f in files if str(f.id) == str(sym.file_id)), None)
            if matched:
                file_ref.append(SourceEvidenceRef(
                    file=matched.relative_path,
                    line_start=sym.line_start,
                    line_end=sym.line_end,
                    snippet=sym.signature or sym.name,
                ))

        docstring_note = f" Docstring: {sym.docstring[:200]}" if sym.docstring else ""
        requirements.append(RequirementItem(
            req_id=req_id,
            title=f"Implement {sym.name} module functionality",
            description=(
                f"The system shall implement the functionality encapsulated by the '{sym.name}' class "
                f"as extracted from source code.{docstring_note} "
                f"[SOURCE_INFERRED — requires stakeholder confirmation]"
            ),
            category=CAT_FUNCTIONAL,
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=file_ref,
            related_symbols=[sym.name],
            evidence_summary=f"Class '{sym.name}' extracted by AST parser",
            verification_criteria=f"The {sym.name} class must instantiate and its public methods must execute without exceptions.",
            verification_status="UNVERIFIED",
            review_status="DRAFT",
        ))

    # ─── 3. Interface Requirements from project language and frameworks ──────
    if project.detected_frameworks:
        for fw in (project.detected_frameworks or [])[:5]:
            req_id = _make_req_id("SRS-IR", counter["IR"])
            counter["IR"] += 1
            requirements.append(RequirementItem(
                req_id=req_id,
                title=f"Support {fw} framework interface",
                description=(
                    f"The system relies on the {fw} framework as detected in the repository. "
                    f"Integration interfaces shall conform to {fw} conventions. "
                    f"[SOURCE_INFERRED from framework detection]"
                ),
                category=CAT_INTERFACE,
                origin=RequirementOriginEnum.SOURCE_INFERRED,
                source_files=[],
                related_symbols=[],
                evidence_summary=f"Framework '{fw}' detected in dependency and import analysis.",
                verification_criteria=f"Integration with {fw} must be verifiable by running the application entry point.",
                verification_status="UNVERIFIED",
                review_status="DRAFT",
            ))

    # ─── 4. Data Requirements from files ────────────────────────────────────
    db_nodes = [n for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() in ["DATABASE", "DATABASE_ENTITY"]]
    for dn in db_nodes[:5]:
        req_id = _make_req_id("SRS-DR", counter["DR"])
        counter["DR"] += 1
        requirements.append(RequirementItem(
            req_id=req_id,
            title=f"Persist {dn.label} data",
            description=(
                f"The system shall persist {dn.label} data entities as detected in the PKG. "
                f"[SOURCE_INFERRED from database node analysis]"
            ),
            category=CAT_DATA,
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=[SourceEvidenceRef(file=dn.file_path or "unknown")] if dn.file_path else [],
            related_nodes=[dn.label],
            evidence_summary=f"Database entity '{dn.label}' in PKG",
            verification_criteria=f"Data for {dn.label} must be retrievable after persistence.",
            verification_status="UNVERIFIED",
            review_status="DRAFT",
        ))

    # ─── 5. Requirements from Documentation files ────────────────────────────
    for doc_file in doc_files[:5]:
        req_id = _make_req_id("SRS-FR", counter["FR"])
        counter["FR"] += 1
        requirements.append(RequirementItem(
            req_id=req_id,
            title=f"Requirement from {doc_file.filename}",
            description=(
                f"Documentation file '{doc_file.relative_path}' was found in the repository. "
                f"Requirements therein should be extracted and reviewed by a stakeholder. "
                f"[DOCUMENT_EXTRACTED — requires manual review]"
            ),
            category=CAT_FUNCTIONAL,
            origin=RequirementOriginEnum.DOCUMENT_EXTRACTED,
            source_files=[SourceEvidenceRef(file=doc_file.relative_path)],
            related_symbols=[],
            evidence_summary=f"Documentation file detected: {doc_file.relative_path}",
            verification_criteria="Stakeholder must confirm requirements from documentation.",
            verification_status="UNVERIFIED",
            review_status="DRAFT",
        ))

    # ─── 6. Non-functional: Security ─────────────────────────────────────────
    sec_symbols = [
        s for s in symbols
        if any(term in s.name.lower() for term in ["auth", "token", "password", "secret", "cred", "encrypt", "hash"])
    ][:5]
    if sec_symbols:
        req_id = _make_req_id("SRS-SEC", counter["SEC"])
        counter["SEC"] += 1
        sym_names = [s.name for s in sec_symbols]
        requirements.append(RequirementItem(
            req_id=req_id,
            title="Implement authentication and credential security",
            description=(
                f"The system shall implement secure authentication and credential management "
                f"as evidenced by security-related symbols: {sym_names}. "
                f"Credentials must not be stored in plaintext. "
                f"[SOURCE_INFERRED from symbol naming analysis]"
            ),
            category=CAT_SECURITY,
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=[],
            related_symbols=sym_names,
            evidence_summary=f"Security-related symbols detected: {sym_names}",
            verification_criteria="Credential storage must use hashing or encryption. No plaintext passwords in logs.",
            verification_status="UNVERIFIED",
            review_status="DRAFT",
        ))

    # ─── 7. Performance NFR ───────────────────────────────────────────────────
    if project.total_api_endpoints and project.total_api_endpoints > 0:
        req_id = _make_req_id("SRS-PERF", counter["PERF"])
        counter["PERF"] += 1
        requirements.append(RequirementItem(
            req_id=req_id,
            title="API endpoint response time",
            description=(
                f"The system exposes {project.total_api_endpoints} API endpoints. "
                f"Each endpoint shall respond within an acceptable time bound under normal load. "
                f"[SOURCE_INFERRED — specific thresholds require stakeholder definition]"
            ),
            category=CAT_PERFORMANCE,
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=[],
            related_symbols=[],
            evidence_summary=f"{project.total_api_endpoints} API endpoints detected in PKG",
            verification_criteria="Response time must be measured under load and confirmed by stakeholders.",
            verification_status="UNVERIFIED",
            review_status="DRAFT",
        ))

    # ─── 8. Structural / Architectural Requirement ────────────────────────────
    total_modules = project.total_modules or len(
        [n for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() in ["MODULE", "PACKAGE"]]
    )
    if total_modules > 0:
        req_id = _make_req_id("SRS-ARCH", counter["ARCH"])
        counter["ARCH"] += 1
        requirements.append(RequirementItem(
            req_id=req_id,
            title="Maintain modular code structure",
            description=(
                f"The system consists of {total_modules} identified modules or packages. "
                f"Each module shall maintain clear, defined responsibilities. "
                f"[SOURCE_INFERRED from PKG module analysis]"
            ),
            category=CAT_STRUCTURAL,
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=[],
            related_symbols=[],
            evidence_summary=f"{total_modules} modules/packages detected",
            verification_criteria="Module boundaries and responsibilities must be documented and reviewed.",
            verification_status="UNVERIFIED",
            review_status="DRAFT",
        ))

    if not requirements:
        extraction_summary["evidence_available"] = False
        extraction_summary["note"] = (
            "Insufficient source-code evidence to establish concrete requirements. "
            "Analysis may be incomplete. Ensure the project has been fully parsed."
        )

    logger.info(
        "Requirement extraction complete",
        project_id=project_id,
        total_requirements=len(requirements),
    )
    return requirements, extraction_summary


# Backward-compatibility alias
extract_requirements_from_project = extract_requirements

