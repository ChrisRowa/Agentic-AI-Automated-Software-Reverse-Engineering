"""
FastAPI route definitions for the Reverse Engineering AI Platform.
All API endpoints follow RESTful conventions with structured error handling.
"""
import asyncio
import json
import os
import uuid
import aiofiles
import zipfile
import shutil
import structlog
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, BackgroundTasks, Query, Body
from fastapi.responses import StreamingResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, or_

from backend.core.config import settings
from backend.core.database import get_db
from backend.models.database import (
    Project, RepositoryFile, Symbol, GraphNode, GraphEdge,
    Claim, Evidence, GeneratedArtifact, ProgramSlice, TraceLink,
    AnalysisStatus, VerificationStatus, NodeType, AnalysisError as DBAnalysisError,
)
from backend.models.schemas import (
    ProjectCreate, ProjectResponse, ProjectList, ProjectOverview,
    FileResponse, FileTreeNode, GraphResponse, GraphNodeResponse, GraphEdgeResponse,
    GraphNeighborhoodResponse, GraphNodeDetailResponse, GraphIntegrityResponse,
    AskRequest, AskResponse, SliceRequest, SliceResponse,
    TraceRequest, TraceResponse, ImpactRequest, ImpactResponse,
    UMLRequest, UMLResponse, DocumentationRequest, DocumentationResponse,
    ClaimResponse, EvidenceItem, APIResponse,
    ImportAnalysisResponse, ImportSummarySchema, ImportRecordSchema,
)
from backend.analysis.pipeline import run_analysis_pipeline

logger = structlog.get_logger(__name__)

router = APIRouter()


# ─────────────────────────────────────────────────────────────────────────────
# Helper: get project or 404
# ─────────────────────────────────────────────────────────────────────────────

async def get_project_or_404(project_id: str, db: AsyncSession) -> Project:
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project


# ─────────────────────────────────────────────────────────────────────────────
# Projects
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects", response_model=ProjectResponse, status_code=201, tags=["Projects"])
async def create_project(
    body: ProjectCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a new project (before uploading repository)."""
    project = Project(
        id=str(uuid.uuid4()),
        name=body.name,
        description=body.description,
        status=AnalysisStatus.QUEUED,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    logger.info("Project created", project_id=project.id)
    return project


@router.get("/projects", response_model=ProjectList, tags=["Projects"])
async def list_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """List all projects."""
    count_result = await db.execute(select(func.count(Project.id)))
    total = count_result.scalar()

    result = await db.execute(
        select(Project).order_by(desc(Project.created_at)).offset(skip).limit(limit)
    )
    projects = result.scalars().all()
    return ProjectList(projects=list(projects), total=total)


@router.get("/projects/{project_id}", response_model=ProjectResponse, tags=["Projects"])
async def get_project(project_id: str, db: AsyncSession = Depends(get_db)):
    """Get project details and current status."""
    return await get_project_or_404(project_id, db)


@router.delete("/projects/{project_id}", status_code=204, tags=["Projects"])
async def delete_project(project_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a project and all its analysis data."""
    project = await get_project_or_404(project_id, db)
    from backend.analysis.extractor import cleanup_workspace
    cleanup_workspace(settings.workspace_dir, project_id)
    await db.delete(project)
    await db.commit()
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Upload
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/upload", response_model=APIResponse, tags=["Upload"])
async def upload_repository(
    project_id: str,
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    files: Optional[List[UploadFile]] = File(None),
    paths: Optional[List[str]] = Form(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a repository, folder, or file(s) for analysis.
    Supports:
    1. ZIP archive upload
    2. Single source code file upload
    3. Multiple source code files upload
    4. Complete project folder upload (preserving directory hierarchy)
    """
    project = await get_project_or_404(project_id, db)

    # Consolidate uploaded files
    uploaded_files: List[UploadFile] = []
    if files:
        uploaded_files.extend(files)
    elif file:
        uploaded_files.append(file)

    if not uploaded_files:
        raise HTTPException(status_code=400, detail="No files provided for upload.")

    upload_dir = Path(settings.workspace_dir) / project_id
    upload_dir.mkdir(parents=True, exist_ok=True)

    # Check if single ZIP file
    is_zip = (
        len(uploaded_files) == 1
        and uploaded_files[0].filename
        and uploaded_files[0].filename.lower().endswith(".zip")
    )

    if is_zip:
        single_file = uploaded_files[0]
        archive_path = upload_dir / f"upload_{project_id}.zip"

        total_bytes = 0
        try:
            content = await single_file.read()
            total_bytes = len(content)
            if total_bytes > settings.max_upload_size_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"File exceeds maximum size of {settings.max_upload_size_mb}MB"
                )
            async with aiofiles.open(archive_path, "wb") as out_file:
                await out_file.write(content)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Upload failed: {e}")

        if total_bytes == 0:
            archive_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=400,
                detail="Uploaded file is empty (0 bytes). Please upload a valid ZIP archive containing source code."
            )

        project.original_filename = single_file.filename
        project.archive_path = str(archive_path)
        project.status = AnalysisStatus.EXTRACTING
        project.analysis_progress = 5.0
        project.error_message = None
        await db.commit()

        background_tasks.add_task(
            _run_pipeline_task,
            project_id=project_id,
            archive_path=str(archive_path),
            source_path=None,
        )

        logger.info("ZIP upload complete, analysis queued", project_id=project_id, size=total_bytes)
        return APIResponse(
            success=True,
            message="Upload successful. Analysis started.",
            data={"project_id": project_id, "file_size": total_bytes, "mode": "zip"},
        )

    else:
        # Source file(s) or folder upload
        source_dir = upload_dir / "source"
        if source_dir.exists():
            shutil.rmtree(source_dir)
        source_dir.mkdir(parents=True, exist_ok=True)

        total_bytes = 0
        saved_files = []

        # Collect normalized paths
        normalized_paths: List[str] = []
        for idx, up_file in enumerate(uploaded_files):
            raw_path = None
            if paths and idx < len(paths) and paths[idx]:
                raw_path = paths[idx]
            else:
                raw_path = up_file.filename or f"file_{idx}.txt"

            norm_path = raw_path.replace("\\", "/").strip().lstrip("/")
            if not norm_path:
                norm_path = up_file.filename or f"file_{idx}.txt"
            normalized_paths.append(norm_path)

        # Detect if all files share a common root directory (e.g. from webkitdirectory or folder upload)
        folder_name = None
        if len(normalized_paths) > 0 and "/" in normalized_paths[0]:
            candidate_root = normalized_paths[0].split("/")[0]
            if all(p.startswith(candidate_root + "/") for p in normalized_paths):
                folder_name = candidate_root
                # Strip the common root folder so source_dir represents the repository root directly
                normalized_paths = [p[len(candidate_root) + 1:] for p in normalized_paths]

        async def _save_single_file(idx: int, up_file: UploadFile, norm_path: str):
            path_obj = Path(norm_path)
            if any(part in ("..", "~") or ":" in part for part in path_obj.parts) or path_obj.is_absolute():
                raise HTTPException(
                    status_code=400,
                    detail=f"Path traversal detected in file path: {norm_path}"
                )

            dest_file = (source_dir / norm_path).resolve()
            if not dest_file.is_relative_to(source_dir.resolve()):
                raise HTTPException(
                    status_code=400,
                    detail=f"Path traversal detected outside source directory: {norm_path}"
                )

            dest_file.parent.mkdir(parents=True, exist_ok=True)
            content = await up_file.read()
            # Fast synchronous atomic write on local disk
            with open(dest_file, "wb") as out_file:
                out_file.write(content)
            return len(content), str(dest_file)

        save_tasks = [
            _save_single_file(idx, up_file, normalized_paths[idx])
            for idx, up_file in enumerate(uploaded_files)
        ]
        saved_results = await asyncio.gather(*save_tasks)
        total_bytes = sum(r[0] for r in saved_results)
        saved_files = [r[1] for r in saved_results]

        if total_bytes > settings.max_upload_size_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Total upload exceeds maximum size of {settings.max_upload_size_mb}MB"
            )

        archive_path = upload_dir / f"upload_{project_id}.zip"

        if folder_name:
            orig_name = folder_name
        elif len(uploaded_files) == 1:
            orig_name = uploaded_files[0].filename or "single_file"
        else:
            orig_name = f"{len(uploaded_files)}_files_upload"

        project.original_filename = orig_name
        project.archive_path = str(archive_path)
        project.status = AnalysisStatus.EXTRACTING
        project.analysis_progress = 5.0
        project.error_message = None
        await db.commit()

        background_tasks.add_task(
            _run_pipeline_task,
            project_id=project_id,
            archive_path=str(archive_path),
            source_path=str(source_dir),
        )

        logger.info(
            "Source files upload complete, analysis queued",
            project_id=project_id,
            count=len(saved_files),
            size=total_bytes,
        )
        return APIResponse(
            success=True,
            message=f"Uploaded {len(saved_files)} file(s) successfully. Analysis started.",
            data={"project_id": project_id, "file_count": len(saved_files), "file_size": total_bytes, "mode": "files"},
        )


async def _run_pipeline_task(
    project_id: str,
    archive_path: Optional[str] = None,
    source_path: Optional[str] = None,
):
    """Run the analysis pipeline in background with its own DB session."""
    # Asynchronously bundle archive in background if source_path was provided
    if source_path and archive_path and not Path(archive_path).exists():
        import asyncio, zipfile, os
        def _bundle():
            try:
                with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for root, _, fnames in os.walk(source_path):
                        for fname in fnames:
                            fp = Path(root) / fname
                            arcname = fp.relative_to(source_path)
                            zf.write(fp, arcname)
            except Exception:
                pass
        try:
            await asyncio.to_thread(_bundle)
        except Exception:
            pass

    from backend.core.database import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        await run_analysis_pipeline(
            db=db,
            project_id=project_id,
            archive_path=archive_path,
            source_path=source_path,
        )


# ─────────────────────────────────────────────────────────────────────────────
# Project Overview & Status
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/status", response_model=ProjectResponse, tags=["Analysis"])
async def get_analysis_status(project_id: str, db: AsyncSession = Depends(get_db)):
    """Poll the current analysis status and progress."""
    return await get_project_or_404(project_id, db)


@router.get("/projects/{project_id}/overview", response_model=ProjectOverview, tags=["Analysis"])
async def get_project_overview(project_id: str, db: AsyncSession = Depends(get_db)):
    """Get project overview including file tree and summary stats."""
    project = await get_project_or_404(project_id, db)

    # Get file tree
    result = await db.execute(
        select(RepositoryFile).where(
            RepositoryFile.project_id == project_id,
            RepositoryFile.is_ignored == False,
        ).limit(2000)
    )
    files = result.scalars().all()

    # Build simple file tree
    file_tree = _build_api_file_tree(files)

    # Language distribution
    lang_dist = project.detected_languages or {}

    # API endpoints
    api_nodes_res = await db.execute(
        select(GraphNode).where(
            GraphNode.project_id == project_id,
            GraphNode.node_type == NodeType.API,
        )
    )
    api_nodes = api_nodes_res.scalars().all()
    api_list = [
        {
            "id": str(n.id),
            "method": (n.properties or {}).get("method") or (n.label.split()[0] if " " in n.label else "GET"),
            "path": (n.properties or {}).get("path") or (n.label.split()[1] if " " in n.label else n.label),
            "handler": (n.properties or {}).get("handler") or "",
            "file_path": n.file_path,
            "line_start": n.line_start,
            "line_end": n.line_end,
            "framework": (n.properties or {}).get("framework") or "",
            "docstring": (n.properties or {}).get("docstring"),
        }
        for n in api_nodes
    ]

    # Dependencies
    dep_nodes_res = await db.execute(
        select(GraphNode).where(
            GraphNode.project_id == project_id,
            GraphNode.node_type == NodeType.DEPENDENCY,
        )
    )
    dep_nodes = dep_nodes_res.scalars().all()
    dep_list = [
        {
            "id": str(n.id),
            "name": n.label,
            "version": (n.properties or {}).get("version") or "any",
            "ecosystem": (n.properties or {}).get("ecosystem") or "PyPI",
            "source_file": n.file_path,
            "type": (n.properties or {}).get("type") or "manifest",
        }
        for n in dep_nodes
    ]

    # Import analysis summary
    import_summary = None
    try:
        art_res = await db.execute(
            select(GeneratedArtifact).where(
                GeneratedArtifact.project_id == project_id,
                GeneratedArtifact.artifact_type == "import_analysis",
            ).limit(1)
        )
        art = art_res.scalar_one_or_none()
        if art and art.content:
            data = json.loads(art.content)
            import_summary = data.get("summary")
        else:
            workspace = Path(settings.workspace_dir) / project_id
            for p in [workspace / "source" / "imports_analysis.json", workspace / "imports_analysis.json"]:
                if p.exists():
                    with open(p, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        import_summary = data.get("summary")
                        break
    except Exception:
        pass

    if import_summary is None:
        import_summary = {
            "total_imports": 0,
            "unique_modules": 0,
            "internal_imports": 0,
            "external_imports": 0,
            "stdlib_imports": 0,
            "unresolved_imports": 0,
            "files_with_imports": 0,
        }

    return ProjectOverview(
        project=project,
        file_tree=file_tree,
        language_distribution=lang_dist,
        detected_patterns=project.detected_frameworks or [],
        tech_stack=_build_tech_stack(project),
        api_endpoints=api_list,
        dependencies=dep_list,
        import_summary=import_summary,
    )


def _build_api_file_tree(files) -> List[FileTreeNode]:
    """Build FileTreeNode list from DB file records."""
    tree_dict = {}
    for f in files:
        parts = f.relative_path.replace("\\", "/").split("/")
        node = tree_dict
        for i, part in enumerate(parts):
            if i == len(parts) - 1:
                node[part] = FileTreeNode(
                    name=part,
                    path=f.relative_path,
                    type="file",
                    language=f.language,
                    is_test=f.is_test_file,
                    is_config=f.is_config_file,
                    file_id=str(f.id),
                )
            else:
                if part not in node:
                    node[part] = {"_dir": FileTreeNode(name=part, path=part, type="directory", children=[]), "_children": {}}
                node = node[part].get("_children", node[part]) if isinstance(node[part], dict) else node

    def flatten(d) -> List[FileTreeNode]:
        result = []
        for k, v in sorted(d.items()):
            if isinstance(v, FileTreeNode):
                result.append(v)
            elif isinstance(v, dict):
                dir_node = v.get("_dir")
                if dir_node:
                    dir_node.children = flatten(v.get("_children", {}))
                    result.append(dir_node)
        return result

    return flatten(tree_dict)


def _build_tech_stack(project: Project) -> List[str]:
    stack = []
    if project.detected_languages:
        for lang in list(project.detected_languages.keys())[:5]:
            stack.append(lang)
    if project.detected_frameworks:
        stack.extend(project.detected_frameworks[:5])
    return list(dict.fromkeys(stack))  # Deduplicate preserving order


# ─────────────────────────────────────────────────────────────────────────────
# Files
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/files", response_model=List[FileResponse], tags=["Files"])
async def get_files(
    project_id: str,
    language: Optional[str] = None,
    is_test: Optional[bool] = None,
    limit: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    """Get files in the project, optionally filtered."""
    await get_project_or_404(project_id, db)

    query = select(RepositoryFile).where(RepositoryFile.project_id == project_id)
    if language:
        query = query.where(RepositoryFile.language == language)
    if is_test is not None:
        query = query.where(RepositoryFile.is_test_file == is_test)

    result = await db.execute(query.limit(limit))
    return result.scalars().all()


@router.get("/projects/{project_id}/files/{file_id}/content", tags=["Files"])
async def get_file_content(
    project_id: str,
    file_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get the raw content of a specific file by UUID or relative path."""
    project = await get_project_or_404(project_id, db)
    result = await db.execute(
        select(RepositoryFile).where(
            (RepositoryFile.id == file_id) | (RepositoryFile.relative_path == file_id),
            RepositoryFile.project_id == project_id,
        )
    )
    file_rec = result.scalar_one_or_none()
    if not file_rec:
        clean_fid = file_id.replace("\\", "/").lstrip("/")
        result = await db.execute(
            select(RepositoryFile).where(
                RepositoryFile.relative_path == clean_fid,
                RepositoryFile.project_id == project_id,
            )
        )
        file_rec = result.scalar_one_or_none()

    if not file_rec:
        raise HTTPException(status_code=404, detail="File not found")

    candidates = [
        Path(settings.workspace_dir) / project_id / "source" / file_rec.relative_path,
        Path(settings.workspace_dir) / project_id / file_rec.relative_path,
    ]
    if project.workspace_path:
        wp = Path(project.workspace_path)
        candidates.append(wp / "source" / file_rec.relative_path)
        candidates.append(wp / file_rec.relative_path)

    source_path = None
    for cand in candidates:
        if cand.exists() and cand.is_file():
            source_path = cand
            break

    if not source_path:
        raise HTTPException(status_code=404, detail="File content not available on disk")

    try:
        content = source_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not read file: {e}")

    return {
        "file_id": str(file_rec.id),
        "path": file_rec.relative_path,
        "relative_path": file_rec.relative_path,
        "language": file_rec.language,
        "content": content,
        "lines": len(content.splitlines()),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Program Knowledge Graph (PKG) Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/graph", response_model=GraphResponse, tags=["Graph"])
async def get_program_knowledge_graph(
    project_id: str,
    node_type: Optional[str] = Query(None, description="Filter by node type: CLASS, FUNCTION, FILE, DIRECTORY, INTERFACE, etc."),
    relationship_type: Optional[str] = Query(None, description="Filter by relationship type: CALLS, CONTAINS, IMPORTS, INHERITS, IMPLEMENTS, DEFINES, etc."),
    language: Optional[str] = Query(None, description="Filter by language"),
    limit: int = Query(1000, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Query the Program Knowledge Graph with multi-faceted filtering."""
    project = await get_project_or_404(project_id, db)

    edge_query = select(GraphEdge).where(GraphEdge.project_id == project_id)
    if relationship_type:
        rel_upper = relationship_type.strip().upper()
        edge_query = edge_query.where(GraphEdge.relationship_type == rel_upper)

    edge_query = edge_query.offset(offset).limit(limit)
    edge_res = await db.execute(edge_query)
    edges = edge_res.scalars().all()

    edge_node_ids = set()
    for e in edges:
        edge_node_ids.add(e.source_id)
        edge_node_ids.add(e.target_id)

    node_query = select(GraphNode).where(GraphNode.project_id == project_id)
    if node_type:
        nt_upper = node_type.strip().upper()
        node_query = node_query.where(GraphNode.node_type == nt_upper)
    if language:
        node_query = node_query.where(GraphNode.language == language)

    if relationship_type and edge_node_ids:
        node_query = node_query.where(GraphNode.id.in_(list(edge_node_ids)))

    node_query = node_query.limit(limit)
    node_res = await db.execute(node_query)
    nodes = list(node_res.scalars().all())

    # Ensure all endpoints referenced by the loaded edges are also present in the node list
    node_id_map = {n.id: n for n in nodes}
    missing_ids = [nid for nid in edge_node_ids if nid not in node_id_map]
    if missing_ids:
        missing_res = await db.execute(
            select(GraphNode).where(GraphNode.project_id == project_id, GraphNode.id.in_(missing_ids[:500]))
        )
        for mn in missing_res.scalars().all():
            nodes.append(mn)
            node_id_map[mn.id] = mn

    # Filter edges so only edges with both endpoints present are returned
    valid_edges = [e for e in edges if e.source_id in node_id_map and e.target_id in node_id_map]

    count_query = await db.execute(
        select(GraphEdge.relationship_type, func.count(GraphEdge.id))
        .where(GraphEdge.project_id == project_id)
        .group_by(GraphEdge.relationship_type)
    )
    edge_counts = {str(r[0]): r[1] for r in count_query.fetchall()}

    return GraphResponse(
        nodes=[GraphNodeResponse.model_validate(n) for n in nodes],
        edges=[GraphEdgeResponse.model_validate(e) for e in valid_edges],
        total_nodes=len(nodes),
        total_edges=len(valid_edges),
        total_functions=project.total_functions,
        total_classes=project.total_classes,
        call_relationships=edge_counts.get("CALLS", 0),
        import_relationships=edge_counts.get("IMPORTS", 0) + edge_counts.get("DEPENDS_ON", 0),
        inheritance_relationships=edge_counts.get("INHERITS", 0),
        instantiation_relationships=edge_counts.get("INSTANTIATES", 0),
    )


@router.get("/projects/{project_id}/graph/nodes/{node_id}", response_model=GraphNodeDetailResponse, tags=["Graph"])
async def get_graph_node_detail(
    project_id: str,
    node_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve detailed node information, incoming/outgoing edges, and call hierarchy."""
    await get_project_or_404(project_id, db)

    try:
        parsed_uuid = uuid.UUID(node_id)
        filter_cond = (GraphNode.id == parsed_uuid)
    except ValueError:
        filter_cond = or_(GraphNode.qualified_name == node_id, GraphNode.label == node_id)

    node_res = await db.execute(
        select(GraphNode).where(GraphNode.project_id == project_id, filter_cond)
    )
    node = node_res.scalars().first()
    if not node:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found in project {project_id}")

    in_res = await db.execute(
        select(GraphEdge).where(GraphEdge.project_id == project_id, GraphEdge.target_id == node.id)
    )
    incoming = in_res.scalars().all()

    out_res = await db.execute(
        select(GraphEdge).where(GraphEdge.project_id == project_id, GraphEdge.source_id == node.id)
    )
    outgoing = out_res.scalars().all()

    callers = [
        {"caller_id": str(e.source_id), "confidence": e.confidence, "properties": e.properties or {}}
        for e in incoming if str(e.relationship_type) == "CALLS"
    ]
    callees = [
        {"callee_id": str(e.target_id), "confidence": e.confidence, "properties": e.properties or {}}
        for e in outgoing if str(e.relationship_type) == "CALLS"
    ]

    return GraphNodeDetailResponse(
        node=GraphNodeResponse.model_validate(node),
        incoming_edges=[GraphEdgeResponse.model_validate(e) for e in incoming],
        outgoing_edges=[GraphEdgeResponse.model_validate(e) for e in outgoing],
        call_hierarchy={"callers": callers, "callees": callees},
    )


@router.get("/projects/{project_id}/graph/neighborhood", response_model=GraphNeighborhoodResponse, tags=["Graph"])
async def get_graph_neighborhood(
    project_id: str,
    node_id: str = Query(..., description="Root node ID or qualified name"),
    depth: int = Query(1, ge=1, le=3, description="Neighborhood traversal depth"),
    types: Optional[str] = Query(None, description="Comma-separated relationship types"),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve ego-neighborhood graph around a node up to depth hops."""
    await get_project_or_404(project_id, db)

    try:
        parsed_uuid = uuid.UUID(node_id)
        filter_cond = (GraphNode.id == parsed_uuid)
    except ValueError:
        filter_cond = or_(GraphNode.qualified_name == node_id, GraphNode.label == node_id)

    root_res = await db.execute(
        select(GraphNode).where(GraphNode.project_id == project_id, filter_cond)
    )
    root = root_res.scalars().first()
    if not root:
        raise HTTPException(status_code=404, detail=f"Root node '{node_id}' not found")

    rel_filter = [t.strip().upper() for t in types.split(",")] if types else None

    visited_node_ids = {root.id}
    frontier = {root.id}
    collected_edges = []

    for _ in range(depth):
        if not frontier:
            break
        edge_query = select(GraphEdge).where(
            GraphEdge.project_id == project_id,
            or_(GraphEdge.source_id.in_(list(frontier)), GraphEdge.target_id.in_(list(frontier)))
        )
        if rel_filter:
            edge_query = edge_query.where(GraphEdge.relationship_type.in_(rel_filter))

        edges_step = (await db.execute(edge_query)).scalars().all()
        next_frontier = set()
        for e in edges_step:
            collected_edges.append(e)
            for nid in (e.source_id, e.target_id):
                if nid not in visited_node_ids:
                    visited_node_ids.add(nid)
                    next_frontier.add(nid)
        frontier = next_frontier

    all_nodes = (await db.execute(
        select(GraphNode).where(GraphNode.project_id == project_id, GraphNode.id.in_(list(visited_node_ids)))
    )).scalars().all()

    seen_edge_ids = set()
    dedup_edges = []
    for e in collected_edges:
        if e.id not in seen_edge_ids:
            seen_edge_ids.add(e.id)
            dedup_edges.append(e)

    return GraphNeighborhoodResponse(
        root_node=str(root.id),
        depth=depth,
        nodes=[GraphNodeResponse.model_validate(n) for n in all_nodes],
        edges=[GraphEdgeResponse.model_validate(e) for e in dedup_edges],
    )


@router.get("/projects/{project_id}/graph/search", response_model=List[GraphNodeResponse], tags=["Graph"])
async def search_graph_nodes(
    project_id: str,
    q: str = Query(..., min_length=1, description="Search query string"),
    node_type: Optional[str] = Query(None, description="Optional node type filter"),
    language: Optional[str] = Query(None, description="Optional language filter"),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Search graph nodes by label or qualified name."""
    await get_project_or_404(project_id, db)

    pattern = f"%{q}%"
    query = select(GraphNode).where(
        GraphNode.project_id == project_id,
        or_(GraphNode.label.ilike(pattern), GraphNode.qualified_name.ilike(pattern))
    )
    if node_type:
        query = query.where(GraphNode.node_type == node_type.strip().upper())
    if language:
        query = query.where(GraphNode.language == language.strip())

    query = query.limit(limit)
    res = await db.execute(query)
    nodes = res.scalars().all()
    return [GraphNodeResponse.model_validate(n) for n in nodes]


@router.get("/projects/{project_id}/graph/unresolved", response_model=List[GraphEdgeResponse], tags=["Graph"])
async def get_unresolved_graph_calls(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve all ambiguous and unresolved relationship edges with resolution metadata."""
    await get_project_or_404(project_id, db)

    res = await db.execute(
        select(GraphEdge).where(
            GraphEdge.project_id == project_id,
            GraphEdge.confidence < 0.8,
        ).limit(500)
    )
    edges = res.scalars().all()
    return [GraphEdgeResponse.model_validate(e) for e in edges]


@router.get("/projects/{project_id}/graph/validate", response_model=GraphIntegrityResponse, tags=["Graph"])
async def validate_project_graph(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Validate Program Knowledge Graph integrity, orphan nodes, cycles, and diagnostics."""
    await get_project_or_404(project_id, db)

    nodes = (await db.execute(select(GraphNode).where(GraphNode.project_id == project_id))).scalars().all()
    edges = (await db.execute(select(GraphEdge).where(GraphEdge.project_id == project_id))).scalars().all()

    node_ids = {n.id for n in nodes}
    dangling_count = 0
    connected_node_ids = set()

    edge_dist = defaultdict(int)
    for e in edges:
        edge_dist[str(e.relationship_type)] += 1
        if e.source_id not in node_ids or e.target_id not in node_ids:
            dangling_count += 1
        connected_node_ids.add(e.source_id)
        connected_node_ids.add(e.target_id)

    node_dist = defaultdict(int)
    for n in nodes:
        node_dist[str(n.node_type)] += 1

    orphan_count = len(node_ids - connected_node_ids)
    unresolved_count = sum(1 for e in edges if (e.confidence or 1.0) < 0.8)

    import networkx as nx
    G = nx.DiGraph()
    for n in nodes:
        G.add_node(str(n.id))
    for e in edges:
        if e.source_id in node_ids and e.target_id in node_ids:
            G.add_edge(str(e.source_id), str(e.target_id))

    cycles = []
    try:
        sccs = list(nx.strongly_connected_components(G))
        cycles = [list(c) for c in sccs if len(c) > 1]
    except Exception:
        pass

    diagnostics = []
    if dangling_count > 0:
        diagnostics.append(f"ERROR: {dangling_count} dangling edge(s) found referencing deleted or missing nodes.")
    if cycles:
        diagnostics.append(f"INFO: {len(cycles)} cyclical component(s) found in graph structure.")
    if orphan_count > 0:
        diagnostics.append(f"INFO: {orphan_count} orphan node(s) with degree 0 found.")

    return GraphIntegrityResponse(
        is_valid=(dangling_count == 0),
        project_id=project_id,
        total_nodes=len(nodes),
        total_edges=len(edges),
        dangling_edges_count=dangling_count,
        orphan_nodes_count=orphan_count,
        cyclical_components_count=len(cycles),
        unresolved_calls_count=unresolved_count,
        node_type_distribution=dict(node_dist),
        edge_type_distribution=dict(edge_dist),
        diagnostics=diagnostics,
    )


@router.get("/projects/{project_id}/apis", tags=["Analysis"])
async def get_project_apis(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get all detected web API endpoints for the project."""
    await get_project_or_404(project_id, db)
    result = await db.execute(
        select(GraphNode).where(
            GraphNode.project_id == project_id,
            GraphNode.node_type == NodeType.API,
        )
    )
    nodes = result.scalars().all()
    return [
        {
            "id": str(n.id),
            "method": (n.properties or {}).get("method") or (n.label.split()[0] if " " in n.label else "GET"),
            "path": (n.properties or {}).get("path") or (n.label.split()[1] if " " in n.label else n.label),
            "handler": (n.properties or {}).get("handler") or "",
            "file_path": n.file_path,
            "line_start": n.line_start,
            "line_end": n.line_end,
            "framework": (n.properties or {}).get("framework") or "",
            "docstring": (n.properties or {}).get("docstring"),
        }
        for n in nodes
    ]


@router.get("/projects/{project_id}/dependencies-list", tags=["Analysis"])
async def get_project_dependencies(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get all detected package and import dependencies for the project."""
    await get_project_or_404(project_id, db)
    result = await db.execute(
        select(GraphNode).where(
            GraphNode.project_id == project_id,
            GraphNode.node_type == NodeType.DEPENDENCY,
        )
    )
    nodes = result.scalars().all()
    return [
        {
            "id": str(n.id),
            "name": n.label,
            "version": (n.properties or {}).get("version") or "any",
            "ecosystem": (n.properties or {}).get("ecosystem") or "PyPI",
            "source_file": n.file_path,
            "type": (n.properties or {}).get("type") or "manifest",
        }
        for n in nodes
    ]


@router.get("/projects/{project_id}/call-graph", response_model=GraphResponse, tags=["Graph"])
async def get_call_graph(
    project_id: str,
    types: Optional[str] = Query(None, description="Comma-separated relationship types to include: CALLS, IMPORTS, INHERITS. Defaults to CALLS, IMPORTS, INHERITS."),
    limit: int = Query(1000, ge=1, le=3000),
    db: AsyncSession = Depends(get_db),
):
    """Get call and dependency relationships for the call graph."""
    project = await get_project_or_404(project_id, db)

    valid_types = ["CALLS", "IMPORTS", "INHERITS", "DEPENDS_ON", "INSTANTIATES"]
    if types:
        requested = [t.strip().upper() for t in types.split(",") if t.strip()]
        filter_types = [t for t in requested if t in valid_types] or ["CALLS"]
    else:
        filter_types = ["CALLS", "IMPORTS", "INHERITS", "INSTANTIATES"]

    edge_result = await db.execute(
        select(GraphEdge).where(
            GraphEdge.project_id == project_id,
            GraphEdge.relationship_type.in_(filter_types),
        ).limit(limit)
    )
    edges = edge_result.scalars().all()

    # Collect unique node IDs
    node_ids = set()
    for e in edges:
        node_ids.add(str(e.source_id))
        node_ids.add(str(e.target_id))

    nodes = []
    if node_ids:
        node_result = await db.execute(
            select(GraphNode).where(
                GraphNode.project_id == project_id,
                GraphNode.id.in_(list(node_ids)),
            )
        )
        nodes = list(node_result.scalars().all())

    # Also fetch function, method, and class nodes so all entities can be selected as exploration roots
    node_id_map = {str(n.id): n for n in nodes}
    fn_result = await db.execute(
        select(GraphNode).where(
            GraphNode.project_id == project_id,
            GraphNode.node_type.in_(["FUNCTION", "METHOD", "CLASS"]),
        ).limit(limit)
    )
    for fn in fn_result.scalars().all():
        if str(fn.id) not in node_id_map:
            node_id_map[str(fn.id)] = fn
            nodes.append(fn)

    # Valid edges where both source and target are known
    valid_edges = [e for e in edges if str(e.source_id) in node_id_map and str(e.target_id) in node_id_map]

    # Query counts for statistics
    count_query = await db.execute(
        select(GraphEdge.relationship_type, func.count(GraphEdge.id))
        .where(GraphEdge.project_id == project_id)
        .group_by(GraphEdge.relationship_type)
    )
    edge_counts = {r[0]: r[1] for r in count_query.fetchall()}

    return GraphResponse(
        nodes=[GraphNodeResponse.model_validate(n) for n in nodes],
        edges=[GraphEdgeResponse.model_validate(e) for e in valid_edges],
        total_nodes=len(nodes),
        total_edges=len(valid_edges),
        total_functions=project.total_functions,
        total_classes=project.total_classes,
        call_relationships=edge_counts.get("CALLS", 0),
        import_relationships=edge_counts.get("IMPORTS", 0) + edge_counts.get("DEPENDS_ON", 0),
        inheritance_relationships=edge_counts.get("INHERITS", 0),
        instantiation_relationships=edge_counts.get("INSTANTIATES", 0),
    )


@router.get("/projects/{project_id}/dependencies", response_model=GraphResponse, tags=["Graph"])
async def get_dependency_graph(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get the file dependency / import graph."""
    await get_project_or_404(project_id, db)

    edge_result = await db.execute(
        select(GraphEdge).where(
            GraphEdge.project_id == project_id,
            GraphEdge.relationship_type.in_(["IMPORTS", "DEPENDS_ON"]),
        ).limit(1000)
    )
    edges = edge_result.scalars().all()
    node_ids = set()
    for e in edges:
        node_ids.add(str(e.source_id))
        node_ids.add(str(e.target_id))

    nodes = []
    if node_ids:
        node_result = await db.execute(
            select(GraphNode).where(
                GraphNode.project_id == project_id,
                GraphNode.id.in_(list(node_ids)),
            )
        )
        nodes = node_result.scalars().all()

    return GraphResponse(
        nodes=[GraphNodeResponse.model_validate(n) for n in nodes],
        edges=[GraphEdgeResponse.model_validate(e) for e in edges],
        total_nodes=len(nodes),
        total_edges=len(edges),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Import Detection & Import Relationship Analysis Endpoint
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/imports", response_model=ImportAnalysisResponse, tags=["Imports"])
async def get_project_imports(
    project_id: str,
    category: Optional[str] = Query(None, description="Filter by category: INTERNAL, EXTERNAL, STANDARD_LIBRARY, UNRESOLVED"),
    import_type: Optional[str] = Query(None, description="Filter by import type"),
    file: Optional[str] = Query(None, description="Filter by source file substring"),
    module: Optional[str] = Query(None, description="Filter by module substring"),
    limit: int = Query(1000, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve comprehensive import analysis results:
    - Summary counts (total imports, unique modules, internal, external, stdlib, unresolved, files with imports)
    - Detailed import records with source evidence and resolution target
    - Import dependency graph for interactive visualization
    """
    project = await get_project_or_404(project_id, db)

    # 0. Check if analysis is still in progress
    running_statuses = {
        AnalysisStatus.QUEUED,
        AnalysisStatus.EXTRACTING,
        AnalysisStatus.DISCOVERING,
        AnalysisStatus.PARSING,
        AnalysisStatus.BUILDING_GRAPHS,
        AnalysisStatus.INDEXING,
        AnalysisStatus.AGENT_ANALYSIS,
        AnalysisStatus.VERIFYING,
    }
    status_str = project.status.value if hasattr(project.status, "value") else str(project.status)
    if project.status in running_statuses:
        return ImportAnalysisResponse(
            project_id=project_id,
            status=status_str,
            summary=ImportSummarySchema(),
            imports=[],
            graph=GraphResponse(nodes=[], edges=[], total_nodes=0, total_edges=0),
        )

    if project.status == AnalysisStatus.FAILED:
        return ImportAnalysisResponse(
            project_id=project_id,
            status="FAILED",
            summary=ImportSummarySchema(),
            imports=[],
            graph=GraphResponse(nodes=[], edges=[], total_nodes=0, total_edges=0),
        )

    import_data = None

    # 1. Try DB GeneratedArtifact
    art_res = await db.execute(
        select(GeneratedArtifact).where(
            GeneratedArtifact.project_id == project_id,
            GeneratedArtifact.artifact_type == "import_analysis",
        ).limit(1)
    )
    art = art_res.scalar_one_or_none()
    if art and art.content:
        try:
            import_data = json.loads(art.content)
        except Exception:
            import_data = None

    # 2. Try Workspace disk
    if not import_data:
        workspace = Path(settings.workspace_dir) / project_id
        candidates = [
            workspace / "source" / "imports_analysis.json",
            workspace / "imports_analysis.json",
        ]
        for c in candidates:
            if c.exists():
                try:
                    with open(c, "r", encoding="utf-8") as f:
                        import_data = json.load(f)
                    break
                except Exception:
                    pass

    # 3. If still not found (e.g. project analyzed before feature was deployed), run on-the-fly
    if not import_data:
        source_dir = Path(settings.workspace_dir) / project_id / "source"
        if not source_dir.exists():
            source_dir = Path(settings.workspace_dir) / project_id

        if source_dir.exists():
            try:
                from backend.analysis.discovery import RepositoryDiscovery
                from backend.parsers.dispatcher import parse_repository
                from backend.analysis.import_analyzer import analyze_project_imports

                discovery = RepositoryDiscovery(str(source_dir))
                manifest = discovery.discover()
                parse_results = parse_repository(str(source_dir), manifest.get("files", []))
                import_data = analyze_project_imports(
                    extraction_path=str(source_dir),
                    all_imports=parse_results.get("all_imports", []),
                    manifest=manifest,
                )

                # Cache it on disk & DB
                try:
                    with open(source_dir / "imports_analysis.json", "w", encoding="utf-8") as f:
                        json.dump(import_data, f)
                    db.add(GeneratedArtifact(
                        project_id=project_id,
                        artifact_type="import_analysis",
                        title="Import Analysis & Dependency Relationships",
                        content=json.dumps(import_data),
                        format="json",
                        is_verified=True,
                    ))
                    await db.commit()
                except Exception:
                    pass
            except Exception as e:
                logger.warning(f"On-the-fly import analysis failed: {e}")

    if not import_data or not isinstance(import_data, dict):
        import_data = {"summary": {}, "imports": [], "graph": {"nodes": [], "edges": []}}

    raw_imports = import_data.get("imports", [])
    summary = import_data.get("summary", {})

    # Normalize fields so both frontend and backend models are 100% satisfied
    normalized_imports = []
    for idx, r in enumerate(raw_imports):
        src = r.get("source_file", "")
        ln = r.get("line_number")
        mod = r.get("imported_module") or r.get("module_name", "")
        sym = r.get("imported_symbol") or r.get("symbol_name")
        tgt = r.get("resolved_target") or r.get("target_file")
        cat = r.get("dependency_category") or r.get("category", "UNRESOLVED")
        imp_id = r.get("id") or f"{src}:{ln or idx}:{mod}:{sym or ''}"

        normalized_imports.append({
            "id": imp_id,
            "source_file": src,
            "imported_module": mod,
            "module_name": mod,
            "imported_symbol": sym,
            "symbol_name": sym,
            "import_type": r.get("import_type", "DIRECT"),
            "alias": r.get("alias"),
            "line_number": ln,
            "resolved_target": tgt,
            "target_file": tgt,
            "dependency_category": cat,
            "category": cat,
        })

    # Apply filters
    filtered_imports = normalized_imports
    if category:
        cat_upper = category.strip().upper()
        filtered_imports = [r for r in filtered_imports if r["category"].upper() == cat_upper]

    if import_type:
        type_upper = import_type.strip().upper()
        filtered_imports = [r for r in filtered_imports if r["import_type"].upper() == type_upper]

    if file:
        file_lower = file.strip().lower()
        filtered_imports = [r for r in filtered_imports if file_lower in r["source_file"].lower()]

    if module:
        mod_lower = module.strip().lower()
        filtered_imports = [r for r in filtered_imports if mod_lower in r["module_name"].lower()]

    # Limit results
    filtered_imports = filtered_imports[:limit]

    # Build or format graph response
    raw_graph = import_data.get("graph", {})
    graph_res = GraphResponse(nodes=[], edges=[], total_nodes=0, total_edges=0)
    if raw_graph:
        graph_nodes = [
            GraphNodeResponse(
                id=n["id"],
                label=n["label"],
                node_type=n.get("node_type", "FILE"),
                file_path=n.get("file_path"),
                category=n.get("category") or (
                    "INTERNAL" if n.get("node_type") == "FILE"
                    else "EXTERNAL" if n.get("node_type") == "DEPENDENCY"
                    else "STANDARD_LIBRARY" if n.get("node_type") == "PACKAGE"
                    else "UNRESOLVED"
                ),
            )
            for n in raw_graph.get("nodes", [])
        ]
        graph_edges = [
            GraphEdgeResponse(
                id=e.get("id", str(uuid.uuid4())),
                source_id=e.get("source_id", e.get("source", "")),
                target_id=e.get("target_id", e.get("target", "")),
                source=e.get("source", e.get("source_id", "")),
                target=e.get("target", e.get("target_id", "")),
                relationship_type=e.get("relationship_type", e.get("edge_type", "IMPORTS")),
                edge_type=e.get("edge_type", e.get("relationship_type", "IMPORTS")),
                evidence_file=e.get("evidence_file"),
                evidence_line_start=e.get("evidence_line_start"),
                evidence_type=e.get("evidence_type", "IMPORT"),
                evidence_source=e.get("evidence_source", "import_analyzer"),
            )
            for e in raw_graph.get("edges", [])
        ]
        graph_res = GraphResponse(
            nodes=graph_nodes,
            edges=graph_edges,
            total_nodes=len(graph_nodes),
            total_edges=len(graph_edges),
        )

    return ImportAnalysisResponse(
        project_id=project_id,
        status="COMPLETED",
        summary=ImportSummarySchema(**summary) if summary else ImportSummarySchema(),
        imports=[ImportRecordSchema(**r) for r in filtered_imports],
        graph=graph_res,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Ask AI (Interactive Q&A)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/ask", response_model=AskResponse, tags=["AI"])
async def ask_question(
    project_id: str,
    body: AskRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Answer a question about the repository using hybrid RAG + LangGraph agents.
    Returns evidence-backed answers with source citations.
    """
    project = await get_project_or_404(project_id, db)

    if project.status not in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        raise HTTPException(
            status_code=409,
            detail=f"Analysis not complete. Current status: {project.status}"
        )

    # Run LangGraph multi-agent reverse engineering workflow
    from backend.agents.orchestrator import run_agentic_qa
    response = await run_agentic_qa(
        db=db,
        project_id=project_id,
        question=body.question,
        context_limit=body.context_limit,
    )
    return response


# ─────────────────────────────────────────────────────────────────────────────
# Program Slicing
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/slice", response_model=SliceResponse, tags=["Analysis"])
async def create_slice(
    project_id: str,
    body: SliceRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate a program slice for a given criterion."""
    project = await get_project_or_404(project_id, db)
    if project.status not in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        raise HTTPException(status_code=409, detail="Analysis not complete")

    from backend.slicing.slicer import compute_slice
    return await compute_slice(db=db, project_id=project_id, request=body)


# ─────────────────────────────────────────────────────────────────────────────
# Traceability
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/trace", response_model=TraceResponse, tags=["Analysis"])
async def trace_links(
    project_id: str,
    body: TraceRequest,
    db: AsyncSession = Depends(get_db),
):
    """Find traceability links between requirements and code."""
    project = await get_project_or_404(project_id, db)
    if project.status not in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        raise HTTPException(status_code=409, detail="Analysis not complete")

    from backend.tracing.tracer import compute_trace
    return await compute_trace(db=db, project_id=project_id, request=body)


# ─────────────────────────────────────────────────────────────────────────────
# Change Impact Analysis
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/impact-analysis", response_model=ImpactResponse, tags=["Analysis"])
async def impact_analysis(
    project_id: str,
    body: ImpactRequest,
    db: AsyncSession = Depends(get_db),
):
    """Analyze which components are affected by a change to an entity."""
    project = await get_project_or_404(project_id, db)
    if project.status not in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        raise HTTPException(status_code=409, detail="Analysis not complete")

    from backend.analysis.impact import compute_impact
    return await compute_impact(db=db, project_id=project_id, request=body)


# ─────────────────────────────────────────────────────────────────────────────
# UML Generation
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/uml", response_model=UMLResponse, tags=["Generation"])
async def generate_uml(
    project_id: str,
    body: UMLRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate UML diagrams from program structure (not LLM hallucination)."""
    project = await get_project_or_404(project_id, db)
    if project.status not in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        raise HTTPException(status_code=409, detail="Analysis not complete")

    from backend.uml.generator import generate_uml_diagram
    return await generate_uml_diagram(db=db, project_id=project_id, request=body)


# ─────────────────────────────────────────────────────────────────────────────
# Documentation Generation
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/documentation", response_model=DocumentationResponse, tags=["Generation"])
async def generate_documentation(
    project_id: str,
    body: DocumentationRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate documentation for the repository."""
    project = await get_project_or_404(project_id, db)
    if project.status not in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        raise HTTPException(status_code=409, detail="Analysis not complete")

    from backend.documentation.generator import generate_docs
    return await generate_docs(db=db, project_id=project_id, request=body)


# ─────────────────────────────────────────────────────────────────────────────
# Evidence & Verification
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/evidence", tags=["Verification"])
async def get_evidence(
    project_id: str,
    claim_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """Get evidence items for verification."""
    await get_project_or_404(project_id, db)
    query = select(Claim).where(Claim.project_id == project_id)
    if claim_id:
        query = query.where(Claim.id == claim_id)
    result = await db.execute(query.limit(200))
    claims = result.scalars().all()
    return {"claims": [ClaimResponse.model_validate(c) for c in claims]}


@router.get("/projects/{project_id}/verification", tags=["Verification"])
async def get_verification_summary(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get verification summary — counts of verified/inferred/uncertain/unsupported claims."""
    await get_project_or_404(project_id, db)

    result = await db.execute(
        select(
            Claim.verification_status,
            func.count(Claim.id).label("count"),
        ).where(Claim.project_id == project_id)
        .group_by(Claim.verification_status)
    )
    rows = result.fetchall()
    summary = {row[0]: row[1] for row in rows}

    return {
        "project_id": project_id,
        "summary": summary,
        "total": sum(summary.values()),
        "verified": summary.get("VERIFIED", 0),
        "inferred": summary.get("INFERRED", 0),
        "uncertain": summary.get("UNCERTAIN", 0),
        "unsupported": summary.get("UNSUPPORTED", 0),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Final Report
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/report", tags=["Generation"])
async def get_report(
    project_id: str,
    format: str = Query("json", enum=["json", "markdown"]),
    db: AsyncSession = Depends(get_db),
):
    """Generate / retrieve the final System Reconstruction Report."""
    project = await get_project_or_404(project_id, db)
    if project.status not in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        raise HTTPException(status_code=409, detail="Analysis not complete")

    from backend.documentation.report import generate_report
    return await generate_report(db=db, project=project, format=format)


# ─────────────────────────────────────────────────────────────────────────────
# Health check
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/health", tags=["System"])
async def health_check():
    """System health check verifying database, LLM config, retrieval, and graph services."""
    from backend.core.database import check_db_health
    from backend.retrieval.service import retrieval_service
    db_res = await check_db_health()
    llm_configured = bool(settings.openai_api_key or settings.google_api_key or settings.anthropic_api_key)

    is_healthy = db_res.get("status") == "healthy"
    return {
        "status": "healthy" if is_healthy else "degraded",
        "backend": "healthy",
        "database": db_res.get("status", "unavailable"),
        "database_dialect": db_res.get("dialect", "unknown"),
        "fallback_active": db_res.get("fallback_active", False),
        "llm": "configured" if llm_configured else "not_configured",
        "retrieval": "ready" if retrieval_service else "unavailable",
        "graph": "ready",
        "version": settings.app_version,
        "time": datetime.utcnow().isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Security & Coding Standards
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/security", tags=["Security"])
async def get_project_security(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Run evidence-based static security scanner on the project's source files."""
    project = await get_project_or_404(project_id, db)

    files_result = await db.execute(
        select(RepositoryFile).where(RepositoryFile.project_id == project_id)
    )
    db_files = files_result.scalars().all()
    file_records = [
        {
            "relative_path": f.relative_path,
            "language": f.language,
            "is_config_file": f.is_config_file,
            "is_documentation": f.is_documentation,
        }
        for f in db_files
    ]

    workspace_path = project.workspace_path or (settings.workspace_dir + "/" + project_id)
    wp = Path(workspace_path)
    if (wp / "source").exists():
        wp = wp / "source"

    from backend.verification.security_scanner import SecurityScanner
    scanner = SecurityScanner(str(wp))
    return scanner.scan_project(file_records)


@router.get("/projects/{project_id}/coding-standards", tags=["Verification"])
async def get_project_coding_standards(
    project_id: str,
    language: Optional[str] = Query(None, description="Filter checks to a specific language"),
    db: AsyncSession = Depends(get_db),
):
    """Run multi-language coding standards verification."""
    project = await get_project_or_404(project_id, db)

    files_result = await db.execute(
        select(RepositoryFile).where(RepositoryFile.project_id == project_id)
    )
    db_files = files_result.scalars().all()
    file_records = [
        {
            "relative_path": f.relative_path,
            "language": f.language,
            "is_config_file": f.is_config_file,
            "is_documentation": f.is_documentation,
        }
        for f in db_files
    ]

    workspace_path = project.workspace_path or (settings.workspace_dir + "/" + project_id)
    wp = Path(workspace_path)
    if (wp / "source").exists():
        wp = wp / "source"

    from backend.verification.coding_standards import CodingStandardsChecker
    checker = CodingStandardsChecker(str(wp))
    return checker.check_project(file_records, target_language=language)


@router.get("/projects/{project_id}/verification-report", tags=["Verification"])
async def get_project_verification_report(
    project_id: str,
    profile: str = Query("all", description="Verification profile: all, security_focused, general_quality, misra_inspired"),
    language: Optional[str] = Query(None, description="Filter checks to a specific language"),
    category: Optional[str] = Query(None, description="Filter checks to a specific category"),
    db: AsyncSession = Depends(get_db),
):
    """Run Phase 3 unified multi-language verification audit across all supported languages."""
    project = await get_project_or_404(project_id, db)

    files_result = await db.execute(
        select(RepositoryFile).where(RepositoryFile.project_id == project_id)
    )
    db_files = files_result.scalars().all()
    file_records = [
        {
            "relative_path": f.relative_path,
            "language": f.language,
            "is_config_file": f.is_config_file,
            "is_documentation": f.is_documentation,
        }
        for f in db_files
    ]

    workspace_path = project.workspace_path or (settings.workspace_dir + "/" + project_id)
    wp = Path(workspace_path)
    if (wp / "source").exists():
        wp = wp / "source"

    from backend.verification.engine import MultiLanguageVerificationEngine
    engine = MultiLanguageVerificationEngine(str(wp))
    return engine.verify_project(
        file_records,
        profile=profile,
        target_language=language,
        target_category=category,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Phase 5: Code Explorer & SysML Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/file-tree", tags=["Code Explorer"])
async def get_file_tree_endpoint(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve hierarchical repository tree with directory grouping and metadata."""
    await get_project_or_404(project_id, db)
    from backend.analysis.code_explorer import get_project_file_tree
    return await get_project_file_tree(db, project_id)


@router.get("/projects/{project_id}/files/{file_id}/symbols", tags=["Code Explorer"])
async def get_file_symbols_endpoint(
    project_id: str,
    file_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve structured symbol outline (classes, functions, methods) for a specific file."""
    await get_project_or_404(project_id, db)
    from backend.analysis.code_explorer import get_file_symbol_outline
    return await get_file_symbol_outline(db, project_id, file_id)


@router.get("/projects/{project_id}/symbols/{symbol_id}/context", tags=["Code Explorer"])
async def get_symbol_context_endpoint(
    project_id: str,
    symbol_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve immediate architectural context (callers, callees, inheritance, dependencies) for a symbol."""
    await get_project_or_404(project_id, db)
    from backend.analysis.code_explorer import get_symbol_context
    return await get_symbol_context(db, project_id, symbol_id)


@router.get("/projects/{project_id}/sysml/model", tags=["SysML"])
async def get_sysml_model_endpoint(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve complete evidence-grounded SysML Intermediate Representation (SysMLModel)."""
    await get_project_or_404(project_id, db)
    from backend.sysml.extractor import extract_sysml_model
    model = await extract_sysml_model(db, project_id)
    return model.model_dump()


@router.get("/projects/{project_id}/sysml/diagram/{category}", tags=["SysML"])
async def get_sysml_diagram_endpoint(
    project_id: str,
    category: str,
    scope: Optional[str] = Query(None, description="Optional package/module/file filter"),
    db: AsyncSession = Depends(get_db),
):
    """Generate a specific SysML diagram (bdd, ibd, requirements, activity, sequence, statemachine)."""
    await get_project_or_404(project_id, db)
    from backend.sysml.generator import generate_sysml_diagram
    return await generate_sysml_diagram(db, project_id, category, scope)


@router.get("/projects/{project_id}/sysml/validate", tags=["SysML"])
async def validate_sysml_endpoint(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Validate SysML model provenance and semantic constraints against the PKG."""
    await get_project_or_404(project_id, db)
    from backend.sysml.extractor import extract_sysml_model
    from backend.sysml.validator import validate_sysml_model
    model = await extract_sysml_model(db, project_id)
    return await validate_sysml_model(db, project_id, model)


@router.get("/projects/{project_id}/traceability/matrix", tags=["Traceability"])
async def get_traceability_matrix_endpoint(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve 3-tier Requirements-to-Architecture-to-Code Traceability Matrix and defect analytics."""
    await get_project_or_404(project_id, db)
    from backend.tracing.requirements import get_traceability_matrix
    return await get_traceability_matrix(db, project_id)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 6: SDLC Modes Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/sdlc/modes", tags=["SDLC Modes"])
async def get_sdlc_modes_endpoint(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve list of all supported SDLC modes and project's current active mode."""
    project = await get_project_or_404(project_id, db)
    from backend.sdlc import list_all_sdlc_modes, DEFAULT_SDLC_MODE
    modes = list_all_sdlc_modes()
    current_mode = getattr(project, "current_sdlc_mode", None) or DEFAULT_SDLC_MODE
    return {
        "current_mode": current_mode,
        "modes": [m.model_dump() for m in modes],
    }


@router.get("/projects/{project_id}/sdlc/analysis", tags=["SDLC Modes"])
async def get_sdlc_analysis_endpoint(
    project_id: str,
    mode: Optional[str] = Query(None, description="Optional SDLC mode filter (e.g. development, maintenance, modernization, security_reliability, reverse_engineering)"),
    db: AsyncSession = Depends(get_db),
):
    """Evaluate repository under an SDLC mode and return grounded KPIs, prioritized findings, and recommendations."""
    await get_project_or_404(project_id, db)
    from backend.sdlc import SDLCModeService
    try:
        service = SDLCModeService(db, project_id)
        analysis = await service.analyze_in_mode(mode)
        return analysis.model_dump()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/projects/{project_id}/sdlc/mode", tags=["SDLC Modes"])
async def set_project_sdlc_mode_endpoint(
    project_id: str,
    request: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
):
    """Persist active SDLC mode selection for a project."""
    await get_project_or_404(project_id, db)
    mode = request.get("mode")
    if not mode:
        raise HTTPException(status_code=400, detail="Field 'mode' is required")
    from backend.sdlc import update_project_sdlc_mode
    try:
        updated = await update_project_sdlc_mode(db, project_id, mode)
        return {"status": "success", "current_mode": updated}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ─── Phase 7: Document Generation Router ────────────────────────────────────
from backend.reqeng.router import router as reqeng_router
router.include_router(reqeng_router)


# ─── Phase 8: Specialized LangGraph Agents Router ───────────────────────────
from backend.agents.router import router as agents_router
router.include_router(agents_router)




