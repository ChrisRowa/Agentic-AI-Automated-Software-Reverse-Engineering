"""
Phase 7 — Dedicated Requirements Engineering & Document Generation API Router.
Mounts under /api/v1/projects/{project_id}/documents/...
"""
from typing import Dict, Any, Optional, List
import io
from pathlib import Path
import aiofiles
from fastapi import APIRouter, Depends, HTTPException, Query, Body, Path as FastPath
from fastapi.responses import StreamingResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.core.database import get_db
from backend.models.database import Project
from backend.reqeng.service import DocumentGenerationService, SUPPORTED_TYPES, SUPPORTED_FORMATS
from backend.reqeng.models import (
    GenerateDocumentRequest,
    GenerateMultipleDocumentsRequest,
    DocumentTypeEnum,
    DocumentFormatEnum,
    DocumentGenerationConfig,
    TargetAudienceEnum,
    DetailLevelEnum,
)

router = APIRouter(tags=["Document Generation"])


async def _get_project_or_404(project_id: str, db: AsyncSession) -> Project:
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project


@router.get("/projects/{project_id}/documents/types")
async def list_document_types(
    project_id: str = FastPath(..., description="Project ID"),
    db: AsyncSession = Depends(get_db),
):
    """Return the list of supported document types and metadata."""
    await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()
    return svc.get_document_types().model_dump()


@router.get("/projects/{project_id}/documents")
async def list_documents(
    project_id: str = FastPath(..., description="Project ID"),
    doc_type: Optional[str] = Query(None, description="Filter by document type (SRS, FRD, SRD, ADD, VMODEL)"),
    db: AsyncSession = Depends(get_db),
):
    """List all generated documents for a project, optionally filtered by type."""
    await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()
    result = await svc.list_documents(db, project_id, doc_type)
    return result.model_dump()


@router.post("/projects/{project_id}/documents/generate")
async def generate_document(
    project_id: str = FastPath(..., description="Project ID"),
    request: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
):
    """
    Generate a single evidence-grounded document for a project.

    Supports:
    - doc_types / document_type: SRS | FRD | SRD | ADD | VMODEL
    - target_audience / audience: technical | management | stakeholder | developer
    - detail_level: summary | standard | detailed
    - export_format / format: markdown | json | docx | pdf
    - include_citations / include_evidence: bool
    """
    project = await _get_project_or_404(project_id, db)

    # Resolve document type with backward compatibility
    doc_type_raw = (
        request.get("document_type")
        or request.get("doc_type")
        or request.get("doc_types")
        or ""
    )
    if isinstance(doc_type_raw, list) and doc_type_raw:
        doc_type_raw = doc_type_raw[0]

    try:
        doc_type_enum = DocumentTypeEnum(str(doc_type_raw).upper())
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid document_type: {doc_type_raw!r}. Must be one of: SRS, FRD, SRD, ADD, VMODEL",
        )

    # Resolve config options from either top-level or nested config dict
    cfg_raw = request.get("config") if isinstance(request.get("config"), dict) else {}
    audience_raw = str(
        request.get("target_audience")
        or request.get("audience")
        or cfg_raw.get("target_audience")
        or cfg_raw.get("audience")
        or "technical"
    ).lower()
    if audience_raw in ("executive", "mgmt"):
        audience = "executive"
    else:
        audience = audience_raw

    dl_raw = str(
        request.get("detail_level")
        or cfg_raw.get("detail_level")
        or "standard"
    ).lower()
    if dl_raw in ("comprehensive", "detailed", "deep"):
        detail_level = "detailed"
    elif dl_raw in ("summary", "brief", "high"):
        detail_level = "summary"
    else:
        detail_level = "standard"
    fmt = (
        request.get("export_format")
        or request.get("format")
        or cfg_raw.get("export_format")
        or cfg_raw.get("format")
        or "markdown"
    )
    if str(fmt).lower() == "md":
        fmt = "markdown"

    include_citations = (
        request.get("include_citations")
        if "include_citations" in request
        else request.get("include_evidence")
        if "include_evidence" in request
        else cfg_raw.get("include_citations")
        if "include_citations" in cfg_raw
        else cfg_raw.get("include_evidence", True)
    )

    try:
        gen_config = DocumentGenerationConfig(
            audience=audience,
            detail_level=detail_level,
            format=fmt,
            include_evidence=bool(include_citations),
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid config: {e}")

    gen_request = GenerateDocumentRequest(document_type=doc_type_enum, config=gen_config)
    svc = DocumentGenerationService()
    doc = await svc.generate_document(db, project_id, project, gen_request)

    return {
        "id": str(doc.id),
        "project_id": str(doc.project_id),
        "document_type": doc.document_type,
        "doc_type": doc.document_type,
        "version": doc.version,
        "title": doc.title,
        "status": doc.status,
        "format": doc.format,
        "requirement_count": doc.requirement_count or 0,
        "generation_status": doc.generation_status,
        "validation_warnings": doc.validation_warnings or [],
        "error_log": doc.error_log,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


@router.post("/projects/{project_id}/documents/generate-multiple")
async def generate_multiple_documents(
    project_id: str = FastPath(..., description="Project ID"),
    request: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
):
    """Generate multiple document types in a single request."""
    project = await _get_project_or_404(project_id, db)

    types_raw = request.get("document_types") or request.get("doc_types") or []
    if not types_raw:
        raise HTTPException(status_code=400, detail="document_types list is required")

    doc_type_enums = []
    for t in types_raw:
        try:
            doc_type_enums.append(DocumentTypeEnum(str(t).upper()))
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid document_type: {t!r}. Must be one of: SRS, FRD, SRD, ADD, VMODEL",
            )

    cfg_raw = request.get("config") if isinstance(request.get("config"), dict) else {}
    audience_raw = str(
        request.get("target_audience")
        or request.get("audience")
        or cfg_raw.get("target_audience")
        or cfg_raw.get("audience")
        or "technical"
    ).lower()
    if audience_raw in ("executive", "mgmt"):
        audience = "executive"
    else:
        audience = audience_raw

    dl_raw = str(
        request.get("detail_level")
        or cfg_raw.get("detail_level")
        or "standard"
    ).lower()
    if dl_raw in ("comprehensive", "detailed", "deep"):
        detail_level = "detailed"
    elif dl_raw in ("summary", "brief", "high"):
        detail_level = "summary"
    else:
        detail_level = "standard"
    fmt = (
        request.get("export_format")
        or request.get("format")
        or cfg_raw.get("export_format")
        or cfg_raw.get("format")
        or "markdown"
    )
    if str(fmt).lower() == "md":
        fmt = "markdown"

    include_citations = (
        request.get("include_citations")
        if "include_citations" in request
        else request.get("include_evidence")
        if "include_evidence" in request
        else cfg_raw.get("include_citations")
        if "include_citations" in cfg_raw
        else cfg_raw.get("include_evidence", True)
    )

    try:
        gen_config = DocumentGenerationConfig(
            audience=audience,
            detail_level=detail_level,
            format=fmt,
            include_evidence=bool(include_citations),
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid config: {e}")

    gen_request = GenerateMultipleDocumentsRequest(
        document_types=doc_type_enums, config=gen_config
    )
    svc = DocumentGenerationService()
    docs = await svc.generate_multiple(db, project_id, project, gen_request)

    return {
        "generated": [
            {
                "id": str(d.id),
                "document_type": d.document_type,
                "doc_type": d.document_type,
                "version": d.version,
                "status": d.status,
                "requirement_count": d.requirement_count or 0,
                "generation_status": d.generation_status,
            }
            for d in docs
        ],
        "total": len(docs),
    }


@router.get("/projects/{project_id}/documents/{doc_id}")
async def get_document(
    project_id: str = FastPath(..., description="Project ID"),
    doc_id: str = FastPath(..., description="Document ID"),
    db: AsyncSession = Depends(get_db),
):
    """Get metadata for a specific generated document with strict project isolation."""
    await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()
    doc = await svc.get_document(db, project_id, doc_id)
    return {
        "id": str(doc.id),
        "project_id": str(doc.project_id),
        "document_type": doc.document_type,
        "doc_type": doc.document_type,
        "version": doc.version,
        "title": doc.title,
        "status": doc.status,
        "format": doc.format,
        "requirement_count": doc.requirement_count or 0,
        "generation_status": doc.generation_status,
        "validation_warnings": doc.validation_warnings or [],
        "generation_config": doc.generation_config,
        "config_json": doc.generation_config,
        "evidence_refs": doc.evidence_refs or [],
        "error_log": doc.error_log,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


@router.get("/projects/{project_id}/documents/{doc_id}/preview")
async def get_document_preview(
    project_id: str = FastPath(..., description="Project ID"),
    doc_id: str = FastPath(..., description="Document ID"),
    db: AsyncSession = Depends(get_db),
):
    """Get the markdown content of a generated document for preview."""
    await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()
    doc = await svc.get_document(db, project_id, doc_id)
    if not doc.content:
        raise HTTPException(
            status_code=422,
            detail=f"Document {doc_id} has no preview content (status: {doc.status})",
        )
    return {
        "content": doc.content,
        "content_markdown": doc.content,
        "document_type": doc.document_type,
        "doc_type": doc.document_type,
        "version": doc.version,
    }


@router.post("/projects/{project_id}/documents/{doc_id}/regenerate")
async def regenerate_document(
    project_id: str = FastPath(..., description="Project ID"),
    doc_id: str = FastPath(..., description="Document ID"),
    db: AsyncSession = Depends(get_db),
):
    """Regenerate an existing document, inserting a new version without modifying previous versions."""
    project = await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()
    doc = await svc.regenerate_document(db, project_id, doc_id, project)
    return {
        "id": str(doc.id),
        "document_type": doc.document_type,
        "doc_type": doc.document_type,
        "version": doc.version,
        "status": doc.status,
        "requirement_count": doc.requirement_count or 0,
        "generation_status": doc.generation_status,
        "validation_warnings": doc.validation_warnings or [],
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }


@router.get("/projects/{project_id}/documents/{doc_id}/export")
async def export_document_endpoint(
    project_id: str = FastPath(..., description="Project ID"),
    doc_id: str = FastPath(..., description="Document ID"),
    format: str = Query("markdown", description="Export format: md | markdown | json | docx | pdf"),
    db: AsyncSession = Depends(get_db),
):
    """
    Export a document in the specified format with project isolation and content validation.
    Returns content string or streaming file download.
    """
    await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()

    # Normalize format alias
    fmt_norm = "markdown" if format.lower() == "md" else format.lower()

    if fmt_norm not in SUPPORTED_FORMATS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format: {format!r}. Supported formats: {', '.join(sorted(SUPPORTED_FORMATS))}, md",
        )

    # Project-isolated document lookup
    doc = await svc.get_document(db, project_id, doc_id)
    if not doc.content or doc.status == "FAILED":
        raise HTTPException(
            status_code=422,
            detail=f"Document {doc_id} has no meaningful content to export (status: {doc.status})",
        )

    result, mime_type = await svc.export_document_by_id(db, project_id, doc_id, fmt_norm)

    if fmt_norm in ("docx", "pdf"):
        file_path = Path(result)
        if not file_path.exists():
            raise HTTPException(
                status_code=500,
                detail=f"Export file not found at {result}",
            )
        async with aiofiles.open(str(file_path), "rb") as f:
            file_bytes = await f.read()
        return StreamingResponse(
            io.BytesIO(file_bytes),
            media_type=mime_type,
            headers={
                "Content-Disposition": f'attachment; filename="{file_path.name}"'
            },
        )
    elif fmt_norm == "json":
        return JSONResponse(content={"data": result})
    else:
        # Markdown
        return StreamingResponse(
            io.BytesIO(result.encode("utf-8")),
            media_type="text/markdown",
            headers={
                "Content-Disposition": f'attachment; filename="{doc.document_type.lower()}_v{doc.version}.md"'
            },
        )


@router.delete("/projects/{project_id}/documents/{doc_id}")
async def delete_document_endpoint(
    project_id: str = FastPath(..., description="Project ID"),
    doc_id: str = FastPath(..., description="Document ID"),
    db: AsyncSession = Depends(get_db),
):
    """
    Permanently delete a single document version belonging to the specified project.
    Removes database record and associated export file if exclusively attached.
    """
    await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()
    return await svc.delete_document(db, project_id, doc_id)


@router.delete("/projects/{project_id}/documents")
async def clear_documents_endpoint(
    project_id: str = FastPath(..., description="Project ID"),
    db: AsyncSession = Depends(get_db),
):
    """
    Permanently clear all generated document records and export files for the specified project.
    Preserves all source code, project analysis data, PKG, and extracted requirements.
    """
    await _get_project_or_404(project_id, db)
    svc = DocumentGenerationService()
    return await svc.clear_documents(db, project_id)
