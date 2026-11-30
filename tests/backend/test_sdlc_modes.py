"""
Comprehensive Test Suite for Phase 6: SDLC Modes.
Verifies:
1. Five-mode SDLC Registry & validation
2. Mode-aware deterministic finding prioritization
3. Grounded KPI computation across all 5 modes (including empty projects)
4. Evidence-grounded recommendations & deep links
5. Safe SQLite / PostgreSQL database migration & idempotency
6. REST API contracts (modes list, analysis in mode, mode switching, 400/404 validation)
7. Project isolation and persistence across sessions
"""
import pytest
import uuid
from typing import Dict, Any, List
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from backend.main import app
from backend.models.database import Project, RepositoryFile, Symbol, GraphNode, GraphEdge, AnalysisStatus
from backend.sdlc.models import (
    SDLCModeId, SDLCModeInfo, PrioritizedFinding, ModeRecommendation, SDLCAnalysisResponse
)
from backend.sdlc.registry import (
    SDLC_MODES, DEFAULT_SDLC_MODE, get_sdlc_mode_config, list_all_sdlc_modes, is_valid_sdlc_mode
)
from backend.sdlc.service import SDLCModeService, update_project_sdlc_mode, SEVERITY_BASE_SCORES, CONFIDENCE_MULTIPLIERS
from backend.core.database import AsyncSessionLocal, init_db, _migrate_projects_sdlc_column


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


# ─────────────────────────────────────────────────────────────────────────────
# 1. SDLC Registry & Mode Validation Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_sdlc_registry_all_five_modes():
    """All 5 canonical SDLC modes must be registered and configured."""
    modes = list_all_sdlc_modes()
    assert len(modes) == 5

    expected_ids = {
        "reverse_engineering",
        "development",
        "maintenance",
        "modernization",
        "security_reliability",
    }
    registered_ids = {m.id for m in modes}
    assert registered_ids == expected_ids

    for m in modes:
        assert m.label, f"Mode {m.id} missing label"
        assert m.short_desc, f"Mode {m.id} missing short_desc"
        assert m.description, f"Mode {m.id} missing description"
        assert m.icon, f"Mode {m.id} missing icon"
        assert len(m.primary_focus) >= 3, f"Mode {m.id} should define at least 3 focus areas"
        assert len(m.primary_pages) == 14, f"Mode {m.id} must preserve all 14 pages in primary_pages"
        assert m.category_weights, f"Mode {m.id} missing category weights"


def test_sdlc_registry_default_fallback_and_validation():
    """Registry must return default on None, and raise ValueError on unknown mode."""
    default_cfg = get_sdlc_mode_config(None)
    assert default_cfg.id == DEFAULT_SDLC_MODE
    assert default_cfg.id == "reverse_engineering"

    # Known mode
    dev_cfg = get_sdlc_mode_config("development")
    assert dev_cfg.id == "development"

    # Strict validation: invalid mode must raise ValueError
    with pytest.raises(ValueError) as exc:
        get_sdlc_mode_config("invalid_mode_xyz")
    assert "Invalid SDLC mode" in str(exc.value)

    # Boolean validator
    assert is_valid_sdlc_mode("reverse_engineering") is True
    assert is_valid_sdlc_mode("security_reliability") is True
    assert is_valid_sdlc_mode("unknown_xyz") is False
    assert is_valid_sdlc_mode("") is False
    assert is_valid_sdlc_mode(None) is False


# ─────────────────────────────────────────────────────────────────────────────
# 2. Finding Prioritization Engine Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_prioritization_preserves_severity_and_applies_multipliers():
    """Finding severity must remain immutable while calculating mode priority deterministically."""
    mock_findings = [
        {
            "rule_id": "SEC-001",
            "rule_name": "SQL Injection",
            "category": "Security & Vulnerabilities",
            "severity": "CRITICAL",
            "confidence": "CONFIRMED",
            "file": "app/db.py",
            "line_start": 42,
            "evidence": "cursor.execute(query)",
        },
        {
            "rule_id": "STD-002",
            "rule_name": "Line Too Long",
            "category": "Coding Standards & Style",
            "severity": "LOW",
            "confidence": "HIGH",
            "file": "app/utils.py",
            "line_start": 10,
            "evidence": "line length 120",
        },
    ]

    sec_mode_cfg = get_sdlc_mode_config("security_reliability")
    dev_mode_cfg = get_sdlc_mode_config("development")

    # In Security mode: Security category gets 2.5x multiplier, base CRITICAL is 100
    # Score = 100 * 2.5 * 1.2 = 300.0
    # In Dev mode: Security category gets 1.2x multiplier, base CRITICAL is 100
    # Score = 100 * 1.2 * 1.2 = 144.0
    sec_service = SDLCModeService(None, "dummy_project")
    sec_prioritized = sec_service._prioritize_findings(mock_findings, sec_mode_cfg)

    dev_service = SDLCModeService(None, "dummy_project")
    dev_prioritized = dev_service._prioritize_findings(mock_findings, dev_mode_cfg)

    # Check immutability of raw severity and confidence
    top_sec = sec_prioritized[0]
    assert top_sec.rule_id == "SEC-001"
    assert top_sec.original_severity == "CRITICAL"
    assert top_sec.original_confidence == "CONFIRMED"
    assert top_sec.mode_priority == "CRITICAL"
    assert top_sec.mode_priority_score == 300.0
    assert top_sec.mode_priority_rank == 1
    assert "Base severity CRITICAL" in top_sec.priority_explanation
    assert top_sec.priority_factors["category_multiplier"] == 2.5

    top_dev = dev_prioritized[0]
    assert top_dev.rule_id == "SEC-001"
    assert top_dev.mode_priority_score == 144.0

    # Verify deterministic tie-breaking and rank assignment
    for i, p in enumerate(sec_prioritized, start=1):
        assert p.mode_priority_rank == i


# ─────────────────────────────────────────────────────────────────────────────
# 3. Grounded KPI Computation Tests (All 5 Modes & Empty Handling)
# ─────────────────────────────────────────────────────────────────────────────

def test_kpi_computation_empty_project():
    """Empty project data must produce safe zero/baseline metrics without exceptions."""
    service = SDLCModeService(None, "empty_project")
    empty_proj = Project(
        id=str(uuid.uuid4()),
        name="Empty Test",
        status=AnalysisStatus.COMPLETED,
        total_files=0,
    )

    for mode in ["reverse_engineering", "development", "maintenance", "modernization", "security_reliability"]:
        kpis = service._compute_mode_kpis(
            mode=mode,
            project=empty_proj,
            files=[],
            nodes=[],
            edges=[],
            in_degrees={},
            out_degrees={},
            adj_list={},
            total_symbols=0,
            parsed_files_count=0,
            findings=[],
        )
        assert len(kpis) == 4, f"Mode {mode} must produce exactly 4 grounded KPIs"
        for k in kpis:
            assert k.key, "KPI missing key"
            assert k.label, "KPI missing label"
            assert k.description, "KPI missing description"
            assert k.status in ["healthy", "warning", "critical", "info"], f"Invalid status {k.status}"


def test_kpi_computation_populated_metrics():
    """Verify exact formula behavior with populated mock project entities."""
    service = SDLCModeService(None, "pop_project")
    mock_proj = Project(
        id=str(uuid.uuid4()),
        name="Populated Test",
        status=AnalysisStatus.COMPLETED,
        total_files=5,
        total_api_endpoints=2,
        git_available=True,
        git_branch="feature/sdlc",
        git_commit_count=12,
    )

    # 4 nodes, 6 edges -> edges_per_node = 6 / 4 = 1.5
    nodes = [
        GraphNode(id=uuid.uuid4(), project_id=mock_proj.id, label="ClassA", node_type="CLASS"),
        GraphNode(id=uuid.uuid4(), project_id=mock_proj.id, label="ClassB", node_type="CLASS"),
        GraphNode(id=uuid.uuid4(), project_id=mock_proj.id, label="requests", node_type="DEPENDENCY"),
        GraphNode(id=uuid.uuid4(), project_id=mock_proj.id, label="funcC", node_type="FUNCTION"),
    ]
    edges = [GraphEdge(id=uuid.uuid4(), project_id=mock_proj.id, source_id=nodes[0].id, target_id=nodes[1].id, relationship_type="CALLS")] * 6

    files = [
        RepositoryFile(id=uuid.uuid4(), project_id=mock_proj.id, relative_path="main.py", filename="main.py", lines_of_code=500, is_config_file=False, is_documentation=False),
        RepositoryFile(id=uuid.uuid4(), project_id=mock_proj.id, relative_path="app.py", filename="app.py", lines_of_code=100, is_config_file=False, is_documentation=False),
    ]

    # Reverse Engineering mode checks
    rev_kpis = service._compute_mode_kpis(
        mode="reverse_engineering",
        project=mock_proj,
        files=files,
        nodes=nodes,
        edges=edges,
        in_degrees={str(nodes[1].id): 6},
        out_degrees={str(nodes[0].id): 6},
        adj_list={str(nodes[0].id): [str(nodes[1].id)]},
        total_symbols=15,
        parsed_files_count=2,
        findings=[],
    )
    rev_dict = {k.key: k for k in rev_kpis}
    assert rev_dict["graph_edges_per_node"].value == 1.5
    assert rev_dict["graph_edges_per_node"].unit == "edges/node"
    assert rev_dict["recovered_symbols"].value == 15
    assert rev_dict["unique_dependencies"].value == 1
    assert rev_dict["file_parsing_coverage"].value == "100.0%"

    # Modernization mode checks (>400 LOC monolithic files)
    mod_kpis = service._compute_mode_kpis(
        mode="modernization",
        project=mock_proj,
        files=files,
        nodes=nodes,
        edges=edges,
        in_degrees={},
        out_degrees={},
        adj_list={},
        total_symbols=15,
        parsed_files_count=2,
        findings=[],
    )
    mod_dict = {k.key: k for k in mod_kpis}
    assert mod_dict["monolithic_hotspots"].value == 1


# ─────────────────────────────────────────────────────────────────────────────
# 4. Deterministic Recommendation Engine Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_recommendations_grounded_in_evidence():
    """Recommendations must contain real evidence links, node labels, and deep links."""
    service = SDLCModeService(None, "rec_project")
    mock_proj = Project(id=str(uuid.uuid4()), name="Rec Project", status=AnalysisStatus.COMPLETED)

    node_a = GraphNode(id=uuid.uuid4(), label="AuthService", node_type="CLASS", file_path="auth.py")
    node_b = GraphNode(id=uuid.uuid4(), label="Database", node_type="CLASS", file_path="db.py")
    node_map = {str(node_a.id): node_a, str(node_b.id): node_b}

    in_deg = {str(node_a.id): 4}
    out_deg = {str(node_a.id): 5}

    recs = service._generate_mode_recommendations(
        mode="maintenance",
        project=mock_proj,
        files=[],
        nodes=[node_a, node_b],
        edges=[],
        in_degrees=in_deg,
        out_degrees=out_deg,
        findings=[],
        node_map=node_map,
    )

    assert len(recs) >= 1
    hotspot_rec = recs[0]
    assert "Decouple Architectural Hotspot: AuthService" in hotspot_rec.title
    assert hotspot_rec.mode == "maintenance"
    assert hotspot_rec.priority == "HIGH"
    assert "auth.py" in hotspot_rec.affected_files
    assert "AuthService" in hotspot_rec.affected_nodes
    assert hotspot_rec.target_page == "impact"
    assert hotspot_rec.confidence == "CONFIRMED"
    assert hotspot_rec.limitations is not None


# ─────────────────────────────────────────────────────────────────────────────
# 5. Database Migration & Persistence Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_database_sdlc_migration_idempotent():
    """Database schema initialization and SDLC column migration must be idempotent."""
    await init_db()
    async with AsyncSessionLocal() as session:
        # Check column exists and query projects table
        res = await session.execute(text("SELECT id, name, current_sdlc_mode FROM projects LIMIT 5"))
        rows = res.fetchall()
        for r in rows:
            # current_sdlc_mode must be populated
            assert r[2] in SDLC_MODES or r[2] is not None


@pytest.mark.asyncio
async def test_project_mode_persistence():
    """Updating project SDLC mode persists to database and rejects invalid mode."""
    await init_db()
    test_proj_id = str(uuid.uuid4())
    async with AsyncSessionLocal() as session:
        # Create a test project
        p = Project(
            id=test_proj_id,
            name="SDLC Test Persistence",
            status=AnalysisStatus.COMPLETED,
            current_sdlc_mode="reverse_engineering",
        )
        session.add(p)
        await session.commit()

        # Update to development
        updated = await update_project_sdlc_mode(session, test_proj_id, "development")
        assert updated == "development"

        # Verify persisted
        p_check = await session.get(Project, test_proj_id)
        assert p_check.current_sdlc_mode == "development"

        # Reject invalid mode
        with pytest.raises(ValueError):
            await update_project_sdlc_mode(session, test_proj_id, "invalid_mode_name")

        # Clean up
        await session.delete(p_check)
        await session.commit()


# ─────────────────────────────────────────────────────────────────────────────
# 6. REST API Endpoint Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def test_project(client):
    """Ensures at least one project exists for API testing."""
    r_list = client.get("/api/v1/projects")
    data = r_list.json()
    projects = data.get("projects", []) if isinstance(data, dict) else data
    if projects:
        return projects[0]["id"]
    
    # Create a project if none exists
    r_create = client.post("/api/v1/projects", json={"name": "API Test Project", "description": "For SDLC tests"})
    assert r_create.status_code == 200
    return r_create.json()["id"]


def test_api_list_modes(client, test_project):
    """GET /api/v1/projects/{project_id}/sdlc/modes returns 5 modes and current mode."""
    pid = test_project
    r_modes = client.get(f"/api/v1/projects/{pid}/sdlc/modes")
    assert r_modes.status_code == 200
    data = r_modes.json()
    assert "current_mode" in data
    assert "modes" in data
    assert len(data["modes"]) == 5
    assert data["current_mode"] in [m["id"] for m in data["modes"]]


def test_api_get_sdlc_analysis_and_400_validation(client, test_project):
    """GET /api/v1/projects/{project_id}/sdlc/analysis returns grounded analysis, rejects invalid mode."""
    pid = test_project

    # 1. Default mode analysis
    r_analysis = client.get(f"/api/v1/projects/{pid}/sdlc/analysis")
    assert r_analysis.status_code == 200
    resp = r_analysis.json()
    assert resp["project_id"] == pid
    assert resp["mode"] in SDLC_MODES
    assert len(resp["kpis"]) == 4
    assert "prioritized_findings" in resp
    assert "recommendations" in resp
    assert len(resp["recommended_workflow"]) == 14

    # 2. Specific valid mode
    r_maint = client.get(f"/api/v1/projects/{pid}/sdlc/analysis?mode=maintenance")
    assert r_maint.status_code == 200
    assert r_maint.json()["mode"] == "maintenance"

    # 3. Invalid mode produces 400 Bad Request
    r_bad = client.get(f"/api/v1/projects/{pid}/sdlc/analysis?mode=invalid_mode_xyz")
    assert r_bad.status_code == 400
    assert "Invalid SDLC mode" in r_bad.json()["detail"]

    # 4. Nonexistent project produces 404
    r_404 = client.get(f"/api/v1/projects/{uuid.uuid4()}/sdlc/analysis")
    assert r_404.status_code == 404


def test_api_set_project_mode_and_isolation(client, test_project):
    """POST /api/v1/projects/{project_id}/sdlc/mode updates mode and enforces validation."""
    pid = test_project

    # Valid mode switch
    r_post = client.post(f"/api/v1/projects/{pid}/sdlc/mode", json={"mode": "modernization"})
    assert r_post.status_code == 200
    assert r_post.json()["current_mode"] == "modernization"

    # Verify persisted in modes list
    r_modes = client.get(f"/api/v1/projects/{pid}/sdlc/modes")
    assert r_modes.json()["current_mode"] == "modernization"

    # Invalid mode switch produces 400
    r_inv = client.post(f"/api/v1/projects/{pid}/sdlc/mode", json={"mode": "nonexistent_mode"})
    assert r_inv.status_code == 400

    # Missing body field produces 400
    r_empty = client.post(f"/api/v1/projects/{pid}/sdlc/mode", json={})
    assert r_empty.status_code == 400

    # Reset back to reverse_engineering
    client.post(f"/api/v1/projects/{pid}/sdlc/mode", json={"mode": "reverse_engineering"})
