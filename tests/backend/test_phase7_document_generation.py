"""
Comprehensive Test Suite for Phase 7: Requirements Engineering and Document Generation.

Tests verify:
1. Supported Document Types endpoint & registry metadata (SRS, FRD, SRD, ADD, VMODEL).
2. Requirement extraction on empty and populated projects (evidence grounded, SOURCE_INFERRED).
3. Unique requirement ID generation and category assignment.
4. Deterministic generators for SRS, FRD, SRD, ADD, and V-Model.
5. V-Model documentation policies (TEST_NOT_FOUND, UNRESOLVED, no fake test passes).
6. Heuristic validation engine (structure, broken links, duplicate IDs, advisory markers).
7. Multi-format export engine (Markdown, JSON, DOCX, PDF).
8. REST API endpoints:
   - GET /projects/{id}/documents/types
   - GET /projects/{id}/documents
   - POST /projects/{id}/documents/generate
   - POST /projects/{id}/documents/generate-multiple
   - GET /projects/{id}/documents/{doc_id}
   - GET /projects/{id}/documents/{doc_id}/preview
   - POST /projects/{id}/documents/{doc_id}/regenerate
   - GET /projects/{id}/documents/{doc_id}/export
   - 400 validation on invalid document type or format
   - 404 validation on non-existent project
9. Project data isolation across database records.
10. Incremental versioning on regeneration.
"""
import pytest
import uuid
import json
import os
from datetime import datetime
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from backend.main import app
from backend.core.database import AsyncSessionLocal, init_db
from backend.models.database import (
    Project, RepositoryFile, Symbol, GraphNode, GraphEdge,
    AnalysisStatus, SymbolType
)
from backend.reqeng.db_models import GeneratedDocument, RequirementRecord
from backend.reqeng.models import (
    DocumentTypeEnum, DocumentFormatEnum, TargetAudienceEnum, DetailLevelEnum,
    DocumentGenerationConfig, GenerateDocumentRequest, GenerateMultipleDocumentsRequest,
    RequirementItem, RequirementOriginEnum, SourceEvidenceRef
)
from backend.reqeng.extractor import extract_requirements
from backend.reqeng.validator import validate_document
from backend.reqeng.export import export_document
from backend.reqeng.service import DocumentGenerationService, DOCUMENT_TYPE_REGISTRY
from backend.reqeng.srs import generate_srs
from backend.reqeng.frd import generate_frd
from backend.reqeng.srd import generate_srd
from backend.reqeng.add import generate_add
from backend.reqeng.vmodel import generate_vmodel


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
async def db_session():
    await init_db()
    async with AsyncSessionLocal() as session:
        yield session


@pytest.fixture
async def populated_project(db_session):
    proj_id = str(uuid.uuid4())
    proj = Project(
        id=proj_id,
        name="Populated Project Test",
        total_classes=2,
        total_functions=5,
        total_files=2,
        total_api_endpoints=3,
        status=AnalysisStatus.COMPLETED,
        created_at=datetime.utcnow(),
    )
    db_session.add(proj)

    rf1 = RepositoryFile(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        relative_path="backend/services/payment.py",
        filename="payment.py",
        language="python",
        size_bytes=1024,
        lines_of_code=80,
    )
    db_session.add(rf1)

    sym1 = Symbol(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        file_id=rf1.id,
        name="process_transaction",
        symbol_type=SymbolType.FUNCTION,
        line_start=15,
        line_end=45,
        docstring="Process payment transactions through stripe gateway.",
    )
    db_session.add(sym1)

    sym2 = Symbol(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        file_id=rf1.id,
        name="PaymentManager",
        symbol_type=SymbolType.CLASS,
        line_start=10,
        line_end=60,
        docstring="Manage customer payments and dispute handling.",
    )
    db_session.add(sym2)

    await db_session.commit()
    await db_session.refresh(proj)
    return proj



# ─── 1. Registry & Supported Types ───────────────────────────────────────────

def test_document_types_registry():
    """Verify all 5 document types are registered with required sections and formats."""
    types = DOCUMENT_TYPE_REGISTRY
    assert len(types) == 5
    ids = {t.type_id for t in types}
    assert ids == {"SRS", "FRD", "SRD", "ADD", "VMODEL"}

    for t in types:
        assert len(t.sections) >= 5
        assert "markdown" in t.supported_formats
        assert "json" in t.supported_formats
        assert "docx" in t.supported_formats
        assert "pdf" in t.supported_formats


def test_api_list_document_types(client):
    """GET /projects/{id}/documents/types returns the 5 document types."""
    create_resp = client.post("/api/v1/projects", json={"name": "P7 Types Test", "description": "Test"})
    assert create_resp.status_code == 201
    created_id = create_resp.json()["id"]

    resp = client.get(f"/api/v1/projects/{created_id}/documents/types")
    assert resp.status_code == 200
    data = resp.json()
    assert "document_types" in data
    assert len(data["document_types"]) == 5
    type_ids = [d["type_id"] for d in data["document_types"]]
    assert "SRS" in type_ids
    assert "FRD" in type_ids
    assert "SRD" in type_ids
    assert "ADD" in type_ids
    assert "VMODEL" in type_ids


# ─── 2. Requirement Extraction Unit Tests ────────────────────────────────────

@pytest.mark.asyncio
async def test_requirement_extraction_empty_project():
    """Extracting requirements from an empty project should succeed gracefully."""
    await init_db()
    async with AsyncSessionLocal() as db:
        empty_proj = Project(
            id=str(uuid.uuid4()),
            name="Empty Project Test",
            status=AnalysisStatus.COMPLETED,
            created_at=datetime.utcnow(),
        )
        db.add(empty_proj)
        await db.commit()
        await db.refresh(empty_proj)

        reqs, summary = await extract_requirements(db, str(empty_proj.id), empty_proj)
        assert isinstance(reqs, list)
        assert isinstance(summary, dict)
        assert summary.get("evidence_available") is False or len(reqs) == 0


@pytest.mark.asyncio
async def test_requirement_extraction_populated_project():
    """Extracting from a project with symbols and files yields SOURCE_INFERRED requirements."""
    await init_db()
    async with AsyncSessionLocal() as db:
        proj_id = str(uuid.uuid4())
        proj = Project(
            id=proj_id,
            name="Populated Project Test",
            total_classes=1,
            total_functions=1,
            total_files=1,
            total_api_endpoints=1,
            status=AnalysisStatus.COMPLETED,
            created_at=datetime.utcnow(),
        )
        db.add(proj)

        rf1 = RepositoryFile(
            id=str(uuid.uuid4()),
            project_id=proj_id,
            relative_path="backend/auth.py",
            filename="auth.py",
            language="python",
            size_bytes=500,
            lines_of_code=30,
        )
        db.add(rf1)

        sym1 = Symbol(
            id=str(uuid.uuid4()),
            project_id=proj_id,
            file_id=rf1.id,
            name="AuthService",
            symbol_type=SymbolType.CLASS,
            line_start=10,
            line_end=25,
            docstring="Authenticate user credentials against database.",
        )
        db.add(sym1)
        await db.commit()
        await db.refresh(proj)

        reqs, summary = await extract_requirements(db, proj_id, proj)
        assert len(reqs) > 0

        # Verify all extracted items have unique IDs
        ids = [r.req_id for r in reqs]
        assert len(ids) == len(set(ids)), "Requirement IDs must be unique"

        # Verify origins are explicit (SOURCE_INFERRED or DOCUMENT_EXTRACTED)
        for r in reqs:
            assert r.origin.value in ("SOURCE_INFERRED", "DOCUMENT_EXTRACTED", "AI_PROPOSED")
            if r.origin.value == "SOURCE_INFERRED":
                assert "SOURCE_INFERRED" in r.description or "stakeholder" in r.description.lower() or "PKG" in r.description


# ─── 3. Generators Unit Tests ────────────────────────────────────────────────

def test_srs_generation_empty_and_populated():
    """SRS generator produces all standard sections and disclaimers."""
    class MockProject:
        id = "mock-1"
        name = "Mock E-Commerce"
        total_files = 10
        total_classes = 2
        total_functions = 5
        total_lines_of_code = 1200
        primary_language = "Python"
        total_modules = 3
        total_api_endpoints = 4
        framework = "FastAPI"

    config = DocumentGenerationConfig(
        audience=TargetAudienceEnum.TECHNICAL,
        detail_level=DetailLevelEnum.STANDARD,
        format=DocumentFormatEnum.MARKDOWN,
    )

    reqs = [
        RequirementItem(
            req_id="SRS-FR-001",
            title="User Authentication",
            description="The system shall authenticate users via JWT tokens. [SOURCE_INFERRED]",
            category="Functional Requirement",
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=[SourceEvidenceRef(file="backend/auth.py", line_start=10, line_end=25)],
            evidence_summary="Extracted from login_user function",
        ),
        RequirementItem(
            req_id="SRS-NFR-001",
            title="Fast Response Times",
            description="System should handle requests in <200ms. [SOURCE_INFERRED]",
            category="Performance Requirement",
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=[],
        ),
    ]

    content = generate_srs("Mock E-Commerce", MockProject(), reqs, {"evidence_available": True}, config)
    assert "# Software Requirements Specification (SRS)" in content
    assert "Functional Requirements" in content
    assert "Non-Functional Requirements" in content
    assert "Traceability Matrix" in content
    assert "Evidence Limitations" in content
    assert "SOURCE_INFERRED" in content
    assert "SRS-FR-001" in content


def test_frd_generation():
    """FRD generator formats input/processing/output specifications and acceptance criteria."""
    class MockProject:
        id = "mock-frd"
        name = "FRD App"

    config = DocumentGenerationConfig()
    reqs = [
        RequirementItem(
            req_id="FRD-001",
            title="Process Payment",
            description="Process credit card transactions. [SOURCE_INFERRED]",
            category="Functional Requirement",
            origin=RequirementOriginEnum.SOURCE_INFERRED,
            source_files=[SourceEvidenceRef(file="payments.py", line_start=1, line_end=20)],
            evidence_summary="Payment handler",
        )
    ]
    content = generate_frd("FRD App", MockProject(), reqs, {"evidence_available": True}, config)
    assert "# Functional Requirements Document (FRD)" in content
    assert "Inputs" in content or "Input" in content
    assert "Processing" in content
    assert "Outputs" in content or "Output" in content
    assert "Acceptance Criteria" in content
    assert "FRD-001" in content


def test_srd_generation():
    """SRD generator focuses on external interfaces and quality attributes."""
    class MockProject:
        id = "mock-srd"
        name = "SRD System"
        total_api_endpoints = 5
        primary_language = "Python"

    config = DocumentGenerationConfig()
    reqs = [
        RequirementItem(
            req_id="SRD-INT-001",
            title="REST API Interface",
            description="Expose REST API for clients. [SOURCE_INFERRED]",
            category="Interface Requirement",
            origin=RequirementOriginEnum.SOURCE_INFERRED,
        )
    ]
    content = generate_srd("SRD System", MockProject(), reqs, {"evidence_available": True}, config)
    assert "# Software Requirements Document (SRD)" in content
    assert "Software Interfaces" in content
    assert "Quality Attributes" in content
    assert "SRD-INT-001" in content


@pytest.mark.asyncio
async def test_add_generation():
    """ADD generator extracts algorithms, creates Mermaid flowcharts and pseudocode."""
    await init_db()
    async with AsyncSessionLocal() as db:
        proj_id = str(uuid.uuid4())
        proj = Project(id=proj_id, name="ADD Proj", created_at=datetime.utcnow())
        db.add(proj)

        sym = Symbol(
            id=str(uuid.uuid4()),
            project_id=proj_id,
            name="dijkstra_shortest_path",
            symbol_type=SymbolType.FUNCTION,
            line_start=5,
            line_end=40,
            docstring="Compute single-source shortest path using a priority queue.",
        )
        db.add(sym)
        await db.commit()

        config = DocumentGenerationConfig()
        content = await generate_add(db, "ADD Proj", proj, config)
        assert "# Algorithm Design Document (ADD)" in content
        assert "Algorithm Catalog" in content
        assert "flowchart TD" in content or "flowchart LR" in content
        assert "Pseudocode" in content
        assert "Complexity" in content


@pytest.mark.asyncio
async def test_vmodel_generation_policies():
    """V-Model strictly marks unverified items as TEST_NOT_FOUND or UNRESOLVED."""
    await init_db()
    async with AsyncSessionLocal() as db:
        proj_id = str(uuid.uuid4())
        proj = Project(id=proj_id, name="VModel Proj", created_at=datetime.utcnow())
        db.add(proj)
        await db.commit()

        reqs = [
            RequirementItem(
                req_id="REQ-VM-001",
                title="Secure Session Storage",
                description="Sessions must be stored encrypted in Redis.",
                origin=RequirementOriginEnum.SOURCE_INFERRED,
            )
        ]
        config = DocumentGenerationConfig()
        content = await generate_vmodel(db, "VModel Proj", proj, reqs, config)
        assert "# V-Model Documentation and Verification Traceability" in content
        assert "TEST_NOT_FOUND" in content
        assert "UNRESOLVED" in content
        assert "User Requirements" in content
        assert "Stage-by-Stage Traceability" in content
        assert "Missing Verification Activities" in content


# ─── 4. Document Validator Engine ────────────────────────────────────────────

def test_document_validator_checks():
    """Validator detects duplicates, missing sections, and heuristic warnings."""
    reqs = [
        RequirementItem(
            req_id="SRS-DUP-001",
            title="Req 1",
            description="Desc 1",
            origin=RequirementOriginEnum.SOURCE_INFERRED,
        ),
        RequirementItem(
            req_id="SRS-DUP-001",
            title="Req 1 Duplicate",
            description="Desc 2",
            origin=RequirementOriginEnum.SOURCE_INFERRED,
        ),
    ]
    res = validate_document("## 1. Introduction\n## 2. Scope\nFunctional Requirements\nNon-Functional", "SRS", reqs)
    assert not res.is_valid
    assert len(res.duplicate_req_ids) > 0
    assert "Duplicate requirement IDs detected" in res.errors[0]

    reqs_valid = [
        RequirementItem(
            req_id="SRS-001",
            title="Req 1",
            description="Desc 1",
            origin=RequirementOriginEnum.SOURCE_INFERRED,
        )
    ]
    res_valid = validate_document(
        "## 1. Intro\n## 2. Desc\n## 3. Specs\nFunctional Requirements\nNon-Functional\nSRS-001\n[Source: backend/auth.py]\nSOURCE_INFERRED - needs stakeholder confirmation",
        "SRS",
        reqs_valid,
        project_source_files=["backend/auth.py"],
    )
    assert res_valid.is_valid


# ─── 5. Export Engine Tests ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_export_engine_markdown_and_json():
    """Exporting to markdown and JSON returns expected strings and mime types."""
    proj_id = f"test-export-{uuid.uuid4().hex[:6]}"
    sample_content = "# SRS Document\n\n## 1. Introduction\nTest content."

    # Markdown
    md_content, md_mime = await export_document(sample_content, "SRS", "markdown", proj_id)
    assert md_mime == "text/markdown"
    assert md_content == sample_content

    # JSON
    json_str, json_mime = await export_document(sample_content, "SRS", "json", proj_id)
    assert json_mime == "application/json"
    parsed = json.loads(json_str)
    assert parsed["document_type"] == "SRS"
    assert parsed["content"] == sample_content


@pytest.mark.asyncio
async def test_export_engine_docx_and_pdf():
    """Exporting to DOCX and PDF generates valid files on disk."""
    proj_id = f"test-export-files-{uuid.uuid4().hex[:6]}"
    sample_content = (
        "# Software Requirements Specification\n\n"
        "## 1. Purpose\nThis document was generated for testing.\n\n"
        "- Bullet point 1\n"
        "- Bullet point 2\n"
    )

    docx_path, docx_mime = await export_document(sample_content, "SRS", "docx", proj_id, version=1)
    assert "wordprocessingml" in docx_mime
    assert docx_path.endswith(".docx")

    pdf_path, pdf_mime = await export_document(sample_content, "SRS", "pdf", proj_id, version=1)
    assert pdf_mime == "application/pdf"
    assert pdf_path.endswith(".pdf")


# ─── 6. End-to-End REST API Tests ────────────────────────────────────────────

def test_api_generate_preview_regenerate_flow(client):
    """E2E flow: Generate document, preview content, regenerate (v2), and export."""
    p_resp = client.post("/api/v1/projects", json={"name": "P7 Flow Project", "description": "Flow test"})
    assert p_resp.status_code == 201
    proj_id = p_resp.json()["id"]

    gen_payload = {
        "document_type": "SRS",
        "config": {
            "audience": "technical",
            "detail_level": "standard",
            "format": "markdown",
            "include_evidence": True,
        },
    }
    gen_resp = client.post(f"/api/v1/projects/{proj_id}/documents/generate", json=gen_payload)
    assert gen_resp.status_code == 200
    doc_data = gen_resp.json()
    assert doc_data["document_type"] == "SRS"
    assert doc_data["version"] == 1
    assert doc_data["status"] == "COMPLETED"
    doc_id = doc_data["id"]

    list_resp = client.get(f"/api/v1/projects/{proj_id}/documents")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 1

    prev_resp = client.get(f"/api/v1/projects/{proj_id}/documents/{doc_id}/preview")
    assert prev_resp.status_code == 200
    prev_data = prev_resp.json()
    assert "content" in prev_data
    assert "# Software Requirements Specification (SRS)" in prev_data["content"]

    regen_resp = client.post(f"/api/v1/projects/{proj_id}/documents/{doc_id}/regenerate")
    assert regen_resp.status_code == 200
    regen_data = regen_resp.json()
    assert regen_data["version"] == 2
    assert regen_data["status"] == "COMPLETED"

    export_resp = client.get(f"/api/v1/projects/{proj_id}/documents/{doc_id}/export?format=markdown")
    assert export_resp.status_code == 200
    assert export_resp.headers["content-type"].startswith("text/markdown")


def test_api_generate_multiple(client):
    """POST /projects/{id}/documents/generate-multiple generates multiple docs in batch."""
    p_resp = client.post("/api/v1/projects", json={"name": "P7 Batch Project"})
    assert p_resp.status_code == 201
    proj_id = p_resp.json()["id"]

    batch_payload = {
        "document_types": ["FRD", "SRD"],
        "config": {
            "audience": "developer",
            "detail_level": "standard",
            "format": "markdown",
        },
    }
    resp = client.post(f"/api/v1/projects/{proj_id}/documents/generate-multiple", json=batch_payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    types_gen = {d["document_type"] for d in data["generated"]}
    assert types_gen == {"FRD", "SRD"}


def test_api_invalid_document_type(client):
    """POST with an invalid document type returns 400."""
    p_resp = client.post("/api/v1/projects", json={"name": "P7 Invalid Test"})
    proj_id = p_resp.json()["id"]

    resp = client.post(
        f"/api/v1/projects/{proj_id}/documents/generate",
        json={"document_type": "NON_EXISTENT_TYPE"},
    )
    assert resp.status_code == 400
    assert "Invalid document_type" in resp.json()["detail"]


def test_api_missing_project_returns_404(client):
    """Endpoints return 404 for non-existent projects."""
    fake_id = str(uuid.uuid4())
    resp = client.get(f"/api/v1/projects/{fake_id}/documents")
    assert resp.status_code == 404


def test_project_isolation(client):
    """Documents from project A are never listed under project B."""
    p1 = client.post("/api/v1/projects", json={"name": "Project Alpha"}).json()["id"]
    p2 = client.post("/api/v1/projects", json={"name": "Project Beta"}).json()["id"]

    client.post(
        f"/api/v1/projects/{p1}/documents/generate",
        json={"document_type": "SRS"},
    )

    b_resp = client.get(f"/api/v1/projects/{p2}/documents")
    assert b_resp.status_code == 200
    assert b_resp.json()["total"] == 0


# ─── Configuration & Version Regression Tests ───────────────────────────────

@pytest.mark.asyncio
async def test_audience_and_detail_level_srs_adaptation(db_session, populated_project):
    """Test 1: Technical + Standard SRS differs meaningfully from Executive + Summary SRS."""
    reqs, summary = await extract_requirements(db_session, populated_project.id, populated_project)
    assert len(reqs) > 0

    tech_cfg = DocumentGenerationConfig(
        audience=TargetAudienceEnum.TECHNICAL,
        detail_level=DetailLevelEnum.STANDARD,
        format=DocumentFormatEnum.MARKDOWN,
    )
    srs_tech = generate_srs(populated_project.name, populated_project, reqs, summary, tech_cfg, version=1)

    exec_cfg = DocumentGenerationConfig(
        audience=TargetAudienceEnum.EXECUTIVE,
        detail_level=DetailLevelEnum.SUMMARY,
        format=DocumentFormatEnum.MARKDOWN,
    )
    srs_exec = generate_srs(populated_project.name, populated_project, reqs, summary, exec_cfg, version=1)

    # Meaningful structural & content divergence
    assert srs_tech != srs_exec
    assert "Executive Summary & Business Scope" in srs_exec
    assert "Business & Operational Risk Analysis" in srs_exec
    assert "Executive Recommendations & Next Steps" in srs_exec

    assert "Technical Introduction & Scope" in srs_tech
    assert "Requirement Traceability Matrix" in srs_tech
    assert "Definitions, Acronyms and Abbreviations" in srs_tech


@pytest.mark.asyncio
async def test_frd_detail_level_depth(db_session, populated_project):
    """Test 2: Standard and Comprehensive FRD have visibly different evidence depth."""
    reqs, summary = await extract_requirements(db_session, populated_project.id, populated_project)
    
    std_cfg = DocumentGenerationConfig(
        audience=TargetAudienceEnum.TECHNICAL,
        detail_level=DetailLevelEnum.STANDARD,
    )
    frd_std = generate_frd(populated_project.name, populated_project, reqs, summary, std_cfg, version=1)

    comp_cfg = DocumentGenerationConfig(
        audience=TargetAudienceEnum.TECHNICAL,
        detail_level=DetailLevelEnum.COMPREHENSIVE,
    )
    frd_comp = generate_frd(populated_project.name, populated_project, reqs, summary, comp_cfg, version=1)

    assert frd_std != frd_comp
    assert len(frd_comp) > len(frd_std)
    assert "Associated AST Symbols" in frd_comp


@pytest.mark.asyncio
async def test_add_audience_pseudocode_vs_summary(db_session, populated_project):
    """Test 3: Technical ADD contains pseudocode while Executive ADD presents algorithm summaries."""
    tech_cfg = DocumentGenerationConfig(
        audience=TargetAudienceEnum.TECHNICAL,
        detail_level=DetailLevelEnum.STANDARD,
    )
    add_tech = await generate_add(db_session, populated_project.name, populated_project, tech_cfg, version=1)

    exec_cfg = DocumentGenerationConfig(
        audience=TargetAudienceEnum.EXECUTIVE,
        detail_level=DetailLevelEnum.SUMMARY,
    )
    add_exec = await generate_add(db_session, populated_project.name, populated_project, exec_cfg, version=1)

    assert "ALGORITHM" in add_tech
    assert "BEGIN" in add_tech
    assert "ALGORITHM" not in add_exec
    assert "Executive Summary & Algorithmic Capabilities" in add_exec
    assert "High-Level Algorithm Summaries" in add_exec


@pytest.mark.asyncio
async def test_vmodel_audience_adaptation_preserves_five_mappings(db_session, populated_project):
    """Test 4: V-Model audience settings alter explanatory content without changing the underlying five mappings."""
    reqs, summary = await extract_requirements(db_session, populated_project.id, populated_project)

    tech_cfg = DocumentGenerationConfig(audience=TargetAudienceEnum.TECHNICAL, detail_level=DetailLevelEnum.STANDARD)
    vm_tech = await generate_vmodel(db_session, populated_project.name, populated_project, reqs, tech_cfg, version=1)

    exec_cfg = DocumentGenerationConfig(audience=TargetAudienceEnum.EXECUTIVE, detail_level=DetailLevelEnum.SUMMARY)
    vm_exec = await generate_vmodel(db_session, populated_project.name, populated_project, reqs, exec_cfg, version=1)

    # Both must preserve the 5 core lifecycle mappings
    for stage_id in ["VM-UR", "VM-SR", "VM-SWR", "VM-HLD", "VM-LLD"]:
        assert stage_id in vm_tech
        assert stage_id in vm_exec

    # But content differs in explanatory governance focus
    assert vm_tech != vm_exec
    assert "Executive Verification Governance" in vm_exec
    assert "Stage-by-Stage Traceability" in vm_tech


def test_dynamic_version_persistence_and_regeneration(client):
    """Test 5 & 6: Different versions are persisted in sequence and previous versions remain accessible."""
    p_resp = client.post("/api/v1/projects", json={"name": "P7 Versioning Project"})
    proj_id = p_resp.json()["id"]

    # Generate v1
    gen1_resp = client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "SRS"})
    assert gen1_resp.status_code == 200
    doc1_id = gen1_resp.json()["id"]
    assert gen1_resp.json()["version"] == 1

    # Check v1 preview content contains v1
    prev1 = client.get(f"/api/v1/projects/{proj_id}/documents/{doc1_id}/preview").json()["content"]
    assert "Version:** v1" in prev1

    # Regenerate -> v2
    regen_resp = client.post(f"/api/v1/projects/{proj_id}/documents/{doc1_id}/regenerate")
    assert regen_resp.status_code == 200
    doc2_id = regen_resp.json()["id"]
    assert regen_resp.json()["version"] == 2

    # Check v2 preview content contains v2
    prev2 = client.get(f"/api/v1/projects/{proj_id}/documents/{doc2_id}/preview").json()["content"]
    assert "Version:** v2" in prev2

    # Check v1 remains unchanged and accessible
    prev1_after = client.get(f"/api/v1/projects/{proj_id}/documents/{doc1_id}/preview").json()["content"]
    assert "Version:** v1" in prev1_after


def test_primary_export_format_persistence(client):
    """Test 7: Primary export format is correctly persisted in configuration."""
    p_resp = client.post("/api/v1/projects", json={"name": "P7 Format Persist"})
    proj_id = p_resp.json()["id"]

    resp = client.post(
        f"/api/v1/projects/{proj_id}/documents/generate",
        json={
            "document_type": "FRD",
            "config": {
                "format": "pdf",
                "audience": "technical",
                "detail_level": "standard",
            },
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["format"] == "pdf"


# ─── Export Regression Tests (All 20 Combinations) ──────────────────────────

@pytest.mark.asyncio
async def test_all_twenty_export_combinations(db_session, populated_project):
    """Test 8: Test all 5 document types across all 4 export formats (20 combinations)."""
    import docx

    reqs, summary = await extract_requirements(db_session, populated_project.id, populated_project)
    cfg = DocumentGenerationConfig(
        audience=TargetAudienceEnum.TECHNICAL,
        detail_level=DetailLevelEnum.STANDARD,
    )

    doc_types = ["SRS", "FRD", "SRD", "ADD", "VMODEL"]
    formats = ["markdown", "json", "docx", "pdf"]

    results = {}

    for dt in doc_types:
        if dt == "SRS":
            content = generate_srs(populated_project.name, populated_project, reqs, summary, cfg, version=1)
        elif dt == "FRD":
            content = generate_frd(populated_project.name, populated_project, reqs, summary, cfg, version=1)
        elif dt == "SRD":
            content = generate_srd(populated_project.name, populated_project, reqs, summary, cfg, version=1)
        elif dt == "ADD":
            content = await generate_add(db_session, populated_project.name, populated_project, cfg, version=1)
        elif dt == "VMODEL":
            content = await generate_vmodel(db_session, populated_project.name, populated_project, reqs, cfg, version=1)

        for fmt in formats:
            combo_key = f"{dt}_{fmt}"
            out, mime = await export_document(
                content=content,
                doc_type=dt,
                format=fmt,
                project_id=populated_project.id,
                version=1,
                title=f"{dt} Document",
                metadata={"audience": "technical", "detail_level": "standard"},
            )

            if fmt == "markdown":
                assert isinstance(out, str)
                assert len(out) > 500
                assert mime == "text/markdown"
            elif fmt == "json":
                assert isinstance(out, str)
                parsed = json.loads(out)
                assert parsed["document_type"] == dt
                assert parsed["version"] == 1
                assert mime == "application/json"
            elif fmt == "docx":
                assert os.path.exists(out), f"DOCX file missing: {out}"
                assert os.path.getsize(out) > 2000, f"DOCX file too small: {out}"
                # Verify valid docx and table structures
                d = docx.Document(out)
                assert len(d.tables) > 0, f"DOCX for {dt} missing tables!"
                # Verify no raw Markdown table delimiter lines in paragraphs
                for p in d.paragraphs:
                    assert not (p.text.startswith("|") and p.text.endswith("|")), f"Raw table in DOCX: {p.text}"
                    assert "[Diagram — see Markdown export]" not in p.text
            elif fmt == "pdf":
                assert os.path.exists(out), f"PDF file missing: {out}"
                file_size = os.path.getsize(out)
                assert file_size > 2000, f"PDF file too small: {out}"
                # Verify PDF magic bytes
                with open(out, "rb") as f:
                    header = f.read(5)
                    assert header.startswith(b"%PDF-"), f"Invalid PDF header: {header}"

            results[combo_key] = True

    assert len(results) == 20, f"Expected 20 combinations, got {len(results)}"


# ─── Document Deletion & Clear Repository Tests ──────────────────────────────

def test_delete_single_document_version(client):
    """1. Delete one document version successfully."""
    p_resp = client.post("/api/v1/projects", json={"name": "Del Single Test"})
    proj_id = p_resp.json()["id"]

    gen_resp = client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "SRS"})
    assert gen_resp.status_code == 200
    doc_id = gen_resp.json()["id"]

    del_resp = client.delete(f"/api/v1/projects/{proj_id}/documents/{doc_id}")
    assert del_resp.status_code == 200
    data = del_resp.json()
    assert data["deleted"] is True
    assert data["id"] == doc_id

    # Confirm it is no longer returned in list
    list_resp = client.get(f"/api/v1/projects/{proj_id}/documents")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 0

    # Confirm get_document returns 404
    get_resp = client.get(f"/api/v1/projects/{proj_id}/documents/{doc_id}")
    assert get_resp.status_code == 404


def test_delete_one_version_preserves_other_versions(client):
    """2. Deleting one version leaves other versions of the same document intact."""
    p_resp = client.post("/api/v1/projects", json={"name": "Del Version Test"})
    proj_id = p_resp.json()["id"]

    gen1 = client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "SRS"}).json()
    doc1_id = gen1["id"]

    regen = client.post(f"/api/v1/projects/{proj_id}/documents/{doc1_id}/regenerate").json()
    doc2_id = regen["id"]

    # Delete v1
    del_resp = client.delete(f"/api/v1/projects/{proj_id}/documents/{doc1_id}")
    assert del_resp.status_code == 200

    # v1 is gone
    assert client.get(f"/api/v1/projects/{proj_id}/documents/{doc1_id}").status_code == 404

    # v2 remains intact
    v2_resp = client.get(f"/api/v1/projects/{proj_id}/documents/{doc2_id}")
    assert v2_resp.status_code == 200
    assert v2_resp.json()["version"] == 2


def test_clear_all_documents_in_project(client):
    """3. Clear all documents in a project removes all records for that project."""
    p_resp = client.post("/api/v1/projects", json={"name": "Clear All Test"})
    proj_id = p_resp.json()["id"]

    client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "SRS"})
    client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "FRD"})
    client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "ADD"})

    assert client.get(f"/api/v1/projects/{proj_id}/documents").json()["total"] == 3

    clear_resp = client.delete(f"/api/v1/projects/{proj_id}/documents")
    assert clear_resp.status_code == 200
    assert clear_resp.json()["deleted"] is True
    assert clear_resp.json()["deleted_count"] == 3

    # Total is now 0
    assert client.get(f"/api/v1/projects/{proj_id}/documents").json()["total"] == 0


def test_clear_documents_preserves_other_project(client):
    """4. Clearing project A's documents does not affect project B's documents."""
    p1 = client.post("/api/v1/projects", json={"name": "Project A"}).json()["id"]
    p2 = client.post("/api/v1/projects", json={"name": "Project B"}).json()["id"]

    client.post(f"/api/v1/projects/{p1}/documents/generate", json={"document_type": "SRS"})
    doc_b = client.post(f"/api/v1/projects/{p2}/documents/generate", json={"document_type": "SRS"}).json()["id"]

    # Clear Project A
    client.delete(f"/api/v1/projects/{p1}/documents")
    assert client.get(f"/api/v1/projects/{p1}/documents").json()["total"] == 0

    # Project B remains intact
    b_docs = client.get(f"/api/v1/projects/{p2}/documents").json()
    assert b_docs["total"] == 1
    assert b_docs["documents"][0]["id"] == doc_b


@pytest.mark.asyncio
async def test_clear_preserves_source_files_and_pkg_and_reqs(db_session, populated_project, client):
    """5, 6, 7 & 12. Deletion preserves RepositoryFile, Symbol, Graph data, and Requirements."""
    proj_id = populated_project.id

    # Add a requirement record
    req = RequirementRecord(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        req_id="REQ-TEST-001",
        title="Sample Requirement",
        description="Preserved description",
        category="Functional",
        origin="SOURCE_INFERRED",
    )
    db_session.add(req)
    await db_session.commit()

    # Generate documents
    client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "SRS"})
    client.post(f"/api/v1/projects/{proj_id}/documents/generate", json={"document_type": "FRD"})

    # Clear documents
    del_res = client.delete(f"/api/v1/projects/{proj_id}/documents")
    assert del_res.status_code == 200

    # Verify source files intact
    rf_count = (await db_session.execute(select(func.count(RepositoryFile.id)).where(RepositoryFile.project_id == proj_id))).scalar()
    assert rf_count > 0, "Source files must not be deleted!"

    # Verify symbols intact
    sym_count = (await db_session.execute(select(func.count(Symbol.id)).where(Symbol.project_id == proj_id))).scalar()
    assert sym_count > 0, "AST symbols must not be deleted!"

    # Verify requirement record intact
    req_count = (await db_session.execute(select(func.count(RequirementRecord.id)).where(RequirementRecord.project_id == proj_id))).scalar()
    assert req_count > 0, "Requirement records must not be deleted!"

    # Verify project record itself intact
    proj_check = await db_session.get(Project, proj_id)
    assert proj_check is not None, "Project record must remain intact!"


def test_reject_deletion_cross_project(client):
    """8. Cannot delete project B's document using project A's endpoint."""
    p1 = client.post("/api/v1/projects", json={"name": "Cross A"}).json()["id"]
    p2 = client.post("/api/v1/projects", json={"name": "Cross B"}).json()["id"]

    doc_b = client.post(f"/api/v1/projects/{p2}/documents/generate", json={"document_type": "SRS"}).json()["id"]

    # Try to delete doc_b via project A
    del_resp = client.delete(f"/api/v1/projects/{p1}/documents/{doc_b}")
    assert del_resp.status_code == 404
    assert "not found" in del_resp.json()["detail"].lower()

    # doc_b is still present in project B
    assert client.get(f"/api/v1/projects/{p2}/documents/{doc_b}").status_code == 200


def test_delete_nonexistent_document_returns_404(client):
    """9. Nonexistent document ID returns 404."""
    p_resp = client.post("/api/v1/projects", json={"name": "P7 404 Doc"})
    proj_id = p_resp.json()["id"]
    fake_doc_id = str(uuid.uuid4())

    resp = client.delete(f"/api/v1/projects/{proj_id}/documents/{fake_doc_id}")
    assert resp.status_code == 404


def test_delete_nonexistent_project_returns_404(client):
    """10. Nonexistent project ID returns 404."""
    fake_proj_id = str(uuid.uuid4())
    fake_doc_id = str(uuid.uuid4())

    assert client.delete(f"/api/v1/projects/{fake_proj_id}/documents/{fake_doc_id}").status_code == 404
    assert client.delete(f"/api/v1/projects/{fake_proj_id}/documents").status_code == 404


def test_clear_empty_repository_handled_safely(client):
    """11. Clearing an already-empty document repository returns 200 with deleted_count = 0."""
    p_resp = client.post("/api/v1/projects", json={"name": "P7 Empty Clear"})
    proj_id = p_resp.json()["id"]

    resp = client.delete(f"/api/v1/projects/{proj_id}/documents")
    assert resp.status_code == 200
    data = resp.json()
    assert data["deleted"] is True
    assert data["deleted_count"] == 0


@pytest.mark.asyncio
async def test_bulk_deletion_of_37_records(client, db_session):
    """Step 6.1: Verify bulk deletion handles 37 records safely without failure."""
    p_resp = client.post("/api/v1/projects", json={"name": "37 Records Project"})
    assert p_resp.status_code == 201
    proj_id = p_resp.json()["id"]

    # Insert 37 documents directly into db for this project
    for i in range(1, 38):
        doc = GeneratedDocument(
            id=str(uuid.uuid4()),
            project_id=proj_id,
            document_type="SRS",
            version=i,
            title=f"SRS v{i}",
            status="COMPLETED",
            content=f"# Document Version {i}\nContent for document version {i}",
            format="markdown",
            created_at=datetime.utcnow(),
        )
        db_session.add(doc)
    await db_session.commit()

    # Confirm all 37 records exist
    res = await db_session.execute(
        select(func.count(GeneratedDocument.id)).where(GeneratedDocument.project_id == proj_id)
    )
    assert res.scalar() == 37

    # Verify GET returns 37
    list_res = client.get(f"/api/v1/projects/{proj_id}/documents")
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 37

    # Execute bulk clear
    del_res = client.delete(f"/api/v1/projects/{proj_id}/documents")
    assert del_res.status_code == 200
    del_data = del_res.json()
    assert del_data["deleted"] is True
    assert del_data["deleted_count"] == 37

    # Confirm all 37 records are removed from db
    res_after = await db_session.execute(
        select(func.count(GeneratedDocument.id)).where(GeneratedDocument.project_id == proj_id)
    )
    assert res_after.scalar() == 0

    # Confirm GET now returns 0
    list_after = client.get(f"/api/v1/projects/{proj_id}/documents")
    assert list_after.status_code == 200
    assert list_after.json()["total"] == 0


@pytest.mark.asyncio
async def test_database_rollback_on_deletion_failure(db_session):
    """Step 6.8: Verify database rollback on deletion failure leaves records intact."""
    from unittest.mock import patch
    from backend.reqeng.service import DocumentGenerationService

    svc = DocumentGenerationService()
    test_pid = str(uuid.uuid4())

    doc = GeneratedDocument(
        id=str(uuid.uuid4()),
        project_id=test_pid,
        document_type="SRS",
        version=1,
        title="Rollback Test",
        status="COMPLETED",
        content="Test content",
        format="markdown",
        created_at=datetime.utcnow(),
    )
    db_session.add(doc)
    await db_session.commit()

    # Simulate database commit failure
    with patch.object(db_session, "commit", side_effect=RuntimeError("Simulated DB commit error")):
        try:
            await svc.clear_documents(db_session, test_pid)
        except Exception:
            pass

    # Verify the document is still present in the database due to rollback
    check = (await db_session.execute(
        select(func.count(GeneratedDocument.id)).where(GeneratedDocument.project_id == test_pid)
    )).scalar()
    assert check == 1


def test_repeated_clearing_already_empty(client):
    """Step 6.10: Repeated clearing of an already-empty repository succeeds idempotently."""
    p_resp = client.post("/api/v1/projects", json={"name": "Repeat Clear Project"})
    proj_id = p_resp.json()["id"]

    # First clear on empty
    r1 = client.delete(f"/api/v1/projects/{proj_id}/documents")
    assert r1.status_code == 200
    assert r1.json()["deleted_count"] == 0

    # Second clear on empty
    r2 = client.delete(f"/api/v1/projects/{proj_id}/documents")
    assert r2.status_code == 200
    assert r2.json()["deleted_count"] == 0


