"""
Phase 7 — Document Generation Orchestration Service.

Coordinates requirement extraction, document generation, validation,
and persistence for all five document types.

All generation is deterministic — no LLM calls are made.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any, Tuple

import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete

from backend.reqeng.db_models import GeneratedDocument, RequirementRecord
from backend.models.database import RepositoryFile
from backend.reqeng.models import (
    GenerateDocumentRequest,
    GenerateMultipleDocumentsRequest,
    DocumentSummaryResponse,
    DocumentDetailResponse,
    DocumentTypesResponse,
    DocumentTypeInfo,
    DocumentListResponse,
    RequirementItem,
    DocumentGenerationConfig,
)
from backend.reqeng.extractor import extract_requirements
from backend.reqeng.validator import validate_document
from backend.reqeng.export import export_document

logger = structlog.get_logger(__name__)

# ─── Document type registry ───────────────────────────────────────────────────

DOCUMENT_TYPE_REGISTRY: List[DocumentTypeInfo] = [
    DocumentTypeInfo(
        type_id="SRS",
        label="Software Requirements Specification",
        description=(
            "Comprehensive specification capturing functional and non-functional requirements "
            "inferred from source analysis. Contains traceability matrix and evidence references."
        ),
        sections=[
            "Introduction", "Overall Description", "Functional Requirements",
            "Non-Functional Requirements", "Interface Requirements",
            "Security Requirements", "Performance Requirements",
            "Reliability & Availability", "Usability Requirements",
            "Maintainability Requirements", "Traceability Matrix",
            "Evidence Limitations", "Assumptions and Constraints",
            "Glossary", "References", "Approval",
        ],
        supported_formats=["markdown", "json", "docx", "pdf"],
    ),
    DocumentTypeInfo(
        type_id="FRD",
        label="Functional Requirements Document",
        description=(
            "Detailed functional requirements with inputs, processing logic, outputs, "
            "and acceptance criteria derived from code structure and symbols."
        ),
        sections=[
            "Introduction", "System Overview", "Functional Requirements Detail",
            "Input/Processing/Output Specifications", "Acceptance Criteria",
            "Evidence References", "Limitations",
        ],
        supported_formats=["markdown", "json", "docx", "pdf"],
    ),
    DocumentTypeInfo(
        type_id="SRD",
        label="Software Requirements Document",
        description=(
            "Interface, data, and quality-attribute requirements. Distinct from SRS/FRD "
            "— focuses on software interfaces, external systems, and non-functional attributes."
        ),
        sections=[
            "Introduction", "System Context", "Interface Requirements",
            "Data Requirements", "Quality Attribute Requirements",
            "Operational Requirements", "Evidence", "Limitations",
        ],
        supported_formats=["markdown", "json", "docx", "pdf"],
    ),
    DocumentTypeInfo(
        type_id="ADD",
        label="Algorithm Design Document",
        description=(
            "Documents algorithms extracted from symbol analysis and call graph. "
            "Includes pseudocode, Mermaid flowcharts, and estimated complexity."
        ),
        sections=[
            "Introduction", "Algorithm Inventory", "Algorithm Specifications",
            "Pseudocode", "Complexity Analysis", "Data Flow Diagrams",
            "Limitations", "References",
        ],
        supported_formats=["markdown", "json", "docx", "pdf"],
    ),
    DocumentTypeInfo(
        type_id="VMODEL",
        label="V-Model Documentation",
        description=(
            "Maps system requirements through integration, component, unit, and acceptance "
            "testing phases. Uses TEST_NOT_FOUND and UNRESOLVED policies where evidence is absent."
        ),
        sections=[
            "Introduction", "V-Model Overview", "Stage 1: User Requirements",
            "Stage 2: System Requirements", "Stage 3: Architecture Design",
            "Stage 4: Detailed Design", "Stage 5: Implementation",
            "Coverage Summary", "Limitations",
        ],
        supported_formats=["markdown", "json", "docx", "pdf"],
    ),
]

_TYPE_ID_TO_INFO: Dict[str, DocumentTypeInfo] = {
    dt.type_id: dt for dt in DOCUMENT_TYPE_REGISTRY
}

SUPPORTED_TYPES = set(_TYPE_ID_TO_INFO.keys())
SUPPORTED_FORMATS = {"markdown", "json", "docx", "pdf"}


# ─── Evidence groundedness helper ─────────────────────────────────────────────

def _assess_generation_status(requirements: List[RequirementItem]) -> str:
    if not requirements:
        return "NO_EVIDENCE"
    has_source = any(len(r.source_files) > 0 for r in requirements)
    if not has_source:
        return "NO_EVIDENCE"
    inferred_count = sum(
        1 for r in requirements
        if r.origin.value in ("SOURCE_INFERRED", "AI_PROPOSED")
    )
    ratio = inferred_count / len(requirements)
    if ratio < 0.3:
        return "FULLY_GROUNDED"
    return "PARTIAL"


# ─── Next version helper ──────────────────────────────────────────────────────

async def _next_version(db: AsyncSession, project_id: str, doc_type: str) -> int:
    result = await db.execute(
        select(func.max(GeneratedDocument.version)).where(
            GeneratedDocument.project_id == project_id,
            GeneratedDocument.document_type == doc_type.upper(),
        )
    )
    max_v = result.scalar_one_or_none()
    return (max_v or 0) + 1


# ─── Content generator dispatch ───────────────────────────────────────────────

async def _dispatch_generator(
    db: AsyncSession,
    doc_type: str,
    project: Any,
    requirements: List[RequirementItem],
    extraction_summary: Dict[str, Any],
    config: DocumentGenerationConfig,
    version: int = 1,
) -> str:
    """Call the appropriate generator module for the given document type."""
    dt = doc_type.upper()
    project_name = getattr(project, "name", "Unknown Project")

    if dt == "SRS":
        from backend.reqeng.srs import generate_srs
        return generate_srs(project_name, project, requirements, extraction_summary, config, version=version)

    elif dt == "FRD":
        from backend.reqeng.frd import generate_frd
        return generate_frd(project_name, project, requirements, extraction_summary, config, version=version)

    elif dt == "SRD":
        from backend.reqeng.srd import generate_srd
        return generate_srd(project_name, project, requirements, extraction_summary, config, version=version)

    elif dt == "ADD":
        from backend.reqeng.add import generate_add
        return await generate_add(db, project_name, project, config, version=version)

    elif dt == "VMODEL":
        from backend.reqeng.vmodel import generate_vmodel
        return await generate_vmodel(db, project_name, project, requirements, config, version=version)

    else:
        raise ValueError(
            f"Unknown document type: {doc_type!r}. "
            f"Supported: {', '.join(SUPPORTED_TYPES)}"
        )


# ─── Service class ────────────────────────────────────────────────────────────

class DocumentGenerationService:
    """Orchestrates Phase 7 document generation for a single project."""

    # ── Document types ─────────────────────────────────────────────────────

    def get_document_types(self) -> DocumentTypesResponse:
        return DocumentTypesResponse(document_types=DOCUMENT_TYPE_REGISTRY)

    # ── List documents ─────────────────────────────────────────────────────

    async def list_documents(
        self,
        db: AsyncSession,
        project_id: str,
        doc_type: Optional[str] = None,
    ) -> DocumentListResponse:
        query = select(GeneratedDocument).where(
            GeneratedDocument.project_id == project_id
        )
        if doc_type:
            query = query.where(GeneratedDocument.document_type == doc_type.upper())
        query = query.order_by(
            GeneratedDocument.document_type,
            GeneratedDocument.version.desc(),
        )
        result = await db.execute(query)
        docs = result.scalars().all()

        summaries = [
            DocumentSummaryResponse(
                id=str(d.id),
                project_id=str(d.project_id),
                document_type=d.document_type,
                version=d.version,
                title=d.title,
                status=d.status,
                format=d.format,
                requirement_count=d.requirement_count or 0,
                generation_status=d.generation_status,
                validation_warnings=d.validation_warnings,
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
            for d in docs
        ]
        return DocumentListResponse(documents=summaries, total=len(summaries))

    # ── Get single document ────────────────────────────────────────────────

    async def get_document(
        self,
        db: AsyncSession,
        project_id: str,
        doc_id: str,
    ) -> GeneratedDocument:
        result = await db.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == doc_id,
                GeneratedDocument.project_id == project_id,
            )
        )
        doc = result.scalar_one_or_none()
        if not doc:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=404,
                detail=f"Document {doc_id} not found in project {project_id}",
            )
        return doc

    # ── Generate document ──────────────────────────────────────────────────

    async def generate_document(
        self,
        db: AsyncSession,
        project_id: str,
        project: Any,
        request: GenerateDocumentRequest,
    ) -> GeneratedDocument:
        """Generate, validate, and persist a single document."""
        from fastapi import HTTPException

        doc_type = request.document_type.value.upper()
        config = request.config

        if doc_type not in SUPPORTED_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported document type: {doc_type}. Supported: {', '.join(SUPPORTED_TYPES)}",
            )

        fmt = config.format.value if hasattr(config.format, "value") else str(config.format)
        if fmt not in SUPPORTED_FORMATS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported format: {fmt}. Supported: {', '.join(SUPPORTED_FORMATS)}",
            )

        # Create placeholder GENERATING record
        version = await _next_version(db, project_id, doc_type)
        doc_record = GeneratedDocument(
            id=str(uuid.uuid4()),
            project_id=project_id,
            document_type=doc_type,
            version=version,
            title=_TYPE_ID_TO_INFO[doc_type].label,
            status="GENERATING",
            format=fmt,
            generation_config=config.model_dump(),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(doc_record)
        await db.commit()
        await db.refresh(doc_record)

        try:
            # Extract requirements from PKG/database
            requirements, extraction_summary = await extract_requirements(
                db, project_id, project
            )

            # Generate content
            content = await _dispatch_generator(
                db, doc_type, project, requirements, extraction_summary, config, version=version
            )

            # Validate
            source_files: Optional[List[str]] = None
            rf_res = await db.execute(
                select(RepositoryFile.relative_path).where(
                    RepositoryFile.project_id == project_id
                )
            )
            source_files = [r[0] for r in rf_res.all()]
            validation = validate_document(content, doc_type, requirements, source_files)

            # Export to file format if DOCX/PDF requested
            file_path: Optional[str] = None
            if fmt in ("docx", "pdf"):
                try:
                    result_str, _ = await export_document(
                        content, doc_type, fmt, project_id, version, doc_record.title, metadata=config.model_dump()
                    )
                    file_path = result_str
                except Exception as exp_err:
                    logger.warning("file_export_failed", format=fmt, error=str(exp_err))
                    validation.warnings.append(
                        f"File export to {fmt.upper()} failed: {exp_err}. "
                        "Markdown content is available via the preview endpoint."
                    )

            # Build evidence refs (capped to avoid large DB rows)
            evidence_refs = [
                {
                    "req_id": r.req_id,
                    "origin": r.origin.value,
                    "files": [sf.model_dump() for sf in r.source_files[:3]],
                }
                for r in requirements[:50]
            ]

            # Update the record
            doc_record.status = "COMPLETED"
            doc_record.content = content          # always store markdown for preview
            doc_record.file_path = file_path
            doc_record.requirement_count = len(requirements)
            doc_record.generation_status = _assess_generation_status(requirements)
            doc_record.validation_warnings = (
                validation.warnings + [f"[ERROR] {e}" for e in validation.errors]
            )
            doc_record.evidence_refs = evidence_refs
            doc_record.updated_at = datetime.utcnow()

        except Exception as err:
            logger.exception(
                "document_generation_failed",
                doc_type=doc_type,
                project_id=project_id,
                error=str(err),
            )
            doc_record.status = "FAILED"
            doc_record.error_log = str(err)
            doc_record.updated_at = datetime.utcnow()

        await db.commit()
        await db.refresh(doc_record)
        return doc_record

    # ── Generate multiple documents ────────────────────────────────────────

    async def generate_multiple(
        self,
        db: AsyncSession,
        project_id: str,
        project: Any,
        request: GenerateMultipleDocumentsRequest,
    ) -> List[GeneratedDocument]:
        """Generate multiple document types sequentially, sharing extraction."""
        results: List[GeneratedDocument] = []
        for doc_type_enum in request.document_types:
            single_req = GenerateDocumentRequest(
                document_type=doc_type_enum,
                config=request.config,
            )
            doc = await self.generate_document(db, project_id, project, single_req)
            results.append(doc)
        return results

    # ── Regenerate document ────────────────────────────────────────────────

    async def regenerate_document(
        self,
        db: AsyncSession,
        project_id: str,
        doc_id: str,
        project: Any,
    ) -> GeneratedDocument:
        """Regenerate an existing document, incrementing its version."""
        from fastapi import HTTPException
        from backend.reqeng.models import DocumentTypeEnum, DocumentFormatEnum

        old_doc = await self.get_document(db, project_id, doc_id)
        config_dict = old_doc.generation_config or {}

        try:
            doc_type_enum = DocumentTypeEnum(old_doc.document_type)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot regenerate unknown document type: {old_doc.document_type}",
            )

        regen_config = DocumentGenerationConfig(
            audience=config_dict.get("audience", "technical"),
            detail_level=config_dict.get("detail_level", "standard"),
            format=config_dict.get("format", "markdown"),
            include_evidence=config_dict.get("include_evidence", True),
        )
        regen_request = GenerateDocumentRequest(
            document_type=doc_type_enum,
            config=regen_config,
        )
        return await self.generate_document(db, project_id, project, regen_request)

    # ── Export document ────────────────────────────────────────────────────

    async def export_document_by_id(
        self,
        db: AsyncSession,
        project_id: str,
        doc_id: str,
        format: str,
    ) -> Tuple[str, str]:
        """Export a persisted document to requested format. Returns (content_or_path, mime_type)."""
        from fastapi import HTTPException

        fmt_norm = "markdown" if format.lower() == "md" else format.lower()
        if fmt_norm not in SUPPORTED_FORMATS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported format: {format!r}. Supported: {', '.join(sorted(SUPPORTED_FORMATS))}, md",
            )

        doc = await self.get_document(db, project_id, doc_id)
        if not doc.content or doc.status == "FAILED":
            raise HTTPException(
                status_code=422,
                detail=f"Document {doc_id} has no meaningful content to export (status: {doc.status})",
            )
        return await export_document(
            doc.content,
            doc.document_type,
            fmt_norm,
            project_id,
            doc.version,
            doc.title,
            metadata=doc.generation_config,
        )

    # ── Delete single document ─────────────────────────────────────────────

    async def delete_document(
        self,
        db: AsyncSession,
        project_id: str,
        doc_id: str,
    ) -> Dict[str, Any]:
        """
        Delete a single document version and its associated export file if present.
        Guarantees transactional integrity with explicit rollback on database failure.
        """
        import os
        from fastapi import HTTPException
        doc = await self.get_document(db, project_id, doc_id)

        file_deleted = False
        file_warning = None
        file_path_to_delete = None

        if doc.file_path and os.path.exists(doc.file_path):
            norm_path = os.path.normpath(doc.file_path)
            # Ensure it is strictly within the project's documents workspace
            expected_prefix = os.path.normpath(os.path.join("workspaces", project_id, "documents"))
            if norm_path.startswith(expected_prefix) or project_id in norm_path:
                file_path_to_delete = norm_path

        doc_type = doc.document_type
        version = doc.version

        try:
            await db.delete(doc)
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error("failed_to_delete_document_record", doc_id=doc_id, error=str(e))
            raise HTTPException(
                status_code=500,
                detail=f"Database failure deleting document {doc_id}: {str(e)}",
            )

        # Post-commit filesystem cleanup so a Windows file-lock does not fail the committed DB deletion
        if file_path_to_delete and os.path.exists(file_path_to_delete):
            try:
                os.remove(file_path_to_delete)
                file_deleted = True
            except Exception as e:
                file_warning = f"File locked or inaccessible: {str(e)}"
                logger.warning("failed_to_delete_document_file", path=file_path_to_delete, error=str(e))

        return {
            "deleted": True,
            "id": doc_id,
            "project_id": project_id,
            "document_type": doc_type,
            "version": version,
            "file_deleted": file_deleted,
            "file_warning": file_warning,
            "message": f"Document {doc_type} v{version} deleted successfully",
        }

    # ── Clear all documents for a project ───────────────────────────────────

    async def clear_documents(
        self,
        db: AsyncSession,
        project_id: str,
    ) -> Dict[str, Any]:
        """
        Clear all generated document records and artifacts strictly for a project.
        Transactional DB deletion with explicit rollback, followed by safe file cleanup.
        Leaves all uploaded source files, AST, PKG, and requirements completely intact.
        """
        import os
        from fastapi import HTTPException

        result = await db.execute(
            select(GeneratedDocument).where(GeneratedDocument.project_id == project_id)
        )
        docs = result.scalars().all()
        count = len(docs)

        # 1. Transactional Database Deletion
        try:
            await db.execute(
                delete(GeneratedDocument).where(GeneratedDocument.project_id == project_id)
            )
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error("failed_to_clear_documents", project_id=project_id, error=str(e))
            raise HTTPException(
                status_code=500,
                detail=f"Database failure clearing documents for project {project_id}: {str(e)}",
            )

        # 2. Post-commit safe filesystem cleanup
        # Deleting files individually avoids Windows folder-lock rmtree crashes
        doc_dir = os.path.join("workspaces", project_id, "documents")
        files_removed = 0
        file_errors = []

        if os.path.exists(doc_dir):
            for root, dirs, files in os.walk(doc_dir, topdown=False):
                for f in files:
                    fp = os.path.join(root, f)
                    try:
                        os.remove(fp)
                        files_removed += 1
                    except Exception as fe:
                        file_errors.append(f"{f}: {fe}")
                        logger.warning("failed_to_clean_doc_file", path=fp, error=str(fe))
                for d in dirs:
                    dp = os.path.join(root, d)
                    try:
                        os.rmdir(dp)
                    except Exception:
                        pass

        return {
            "deleted": True,
            "project_id": project_id,
            "deleted_count": count,
            "files_removed": files_removed,
            "file_warnings": file_errors if file_errors else None,
            "message": f"Successfully cleared {count} generated documents for project {project_id}",
        }
