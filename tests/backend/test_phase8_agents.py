"""
Comprehensive Test Suite for Phase 8: Specialized LangGraph Agents.
Verifies:
1. Agent Registry integrity (17 unique agents, valid metadata, schemas, tools)
2. Agent Registry lookup (exact IDs and aliases)
3. Independent execution of all 17 specialized agents on populated project
4. Graceful handling of empty projects and non-existent projects
5. LangGraph node adapter (to_langgraph_node) and CommonAgentState evolution
6. Epistemological grounding and Evidence provenance verification
7. REST API contracts (/agents, /agents/{id}, /agents/{id}/execute, 404/500 validation)
"""
import pytest
import uuid
from datetime import datetime
from typing import Dict, Any, List
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.main import app
from backend.core.database import AsyncSessionLocal, init_db
from backend.models.database import (
    Project, RepositoryFile, Symbol, GraphNode, GraphEdge,
    AnalysisStatus, SymbolType, NodeType, RelationshipType,
)
from backend.agents.base import (
    BaseSpecializedAgent, BaseAgentInput, BaseAgentOutput,
    AgentStatusEnum, GroundingTypeEnum, EvidenceItemSchema,
)
from backend.agents.state import CommonAgentState
from backend.agents.registry import AgentRegistry, agent_registry, _ALL_AGENTS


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
    """Fixture providing a realistic populated project with files, symbols, and graph nodes."""
    proj_id = str(uuid.uuid4())
    proj = Project(
        id=proj_id,
        name="Phase 8 Test Banking System",
        description="A payment processing and audit microservice for agent testing.",
        total_classes=2,
        total_functions=4,
        total_files=2,
        total_api_endpoints=2,
        status=AnalysisStatus.COMPLETED,
        created_at=datetime.utcnow(),
    )
    db_session.add(proj)

    rf1 = RepositoryFile(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        relative_path="backend/services/payment.py",
        filename="payment.py",
        language="Python",
        size_bytes=2048,
        lines_of_code=120,
    )
    db_session.add(rf1)

    rf2 = RepositoryFile(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        relative_path="backend/services/auth.py",
        filename="auth.py",
        language="Python",
        size_bytes=1024,
        lines_of_code=60,
    )
    db_session.add(rf2)

    sym1 = Symbol(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        file_id=rf1.id,
        name="process_transaction",
        symbol_type=SymbolType.FUNCTION,
        line_start=15,
        line_end=45,
        docstring="Process payment transactions through gateway.",
    )
    db_session.add(sym1)

    sym2 = Symbol(
        id=str(uuid.uuid4()),
        project_id=proj_id,
        file_id=rf1.id,
        name="PaymentService",
        symbol_type=SymbolType.CLASS,
        line_start=10,
        line_end=110,
        docstring="Core payment domain manager.",
    )
    db_session.add(sym2)

    # Graph nodes
    n1 = GraphNode(
        id=uuid.uuid4(),
        project_id=proj_id,
        label="PaymentService",
        node_type="CLASS",
        properties={"file": "backend/services/payment.py", "lines": 100},
    )
    n2 = GraphNode(
        id=uuid.uuid4(),
        project_id=proj_id,
        label="process_transaction",
        node_type="FUNCTION",
        properties={"file": "backend/services/payment.py", "lines": 30},
    )
    n3 = GraphNode(
        id=uuid.uuid4(),
        project_id=proj_id,
        label="verify_token",
        node_type="FUNCTION",
        properties={"file": "backend/services/auth.py", "lines": 20},
    )
    db_session.add_all([n1, n2, n3])

    # Graph edges
    e1 = GraphEdge(
        id=uuid.uuid4(),
        project_id=proj_id,
        source_id=n1.id,
        target_id=n2.id,
        relationship_type="DEFINES",
        properties={"confidence": 1.0},
    )
    e2 = GraphEdge(
        id=uuid.uuid4(),
        project_id=proj_id,
        source_id=n2.id,
        target_id=n3.id,
        relationship_type="CALLS",
        properties={"confidence": 0.95},
    )
    db_session.add_all([e1, e2])

    await db_session.commit()
    return proj


@pytest.fixture
async def empty_project(db_session):
    """Fixture providing an empty project with 0 files and 0 graph nodes."""
    proj_id = str(uuid.uuid4())
    proj = Project(
        id=proj_id,
        name="Empty Project Test",
        total_classes=0,
        total_functions=0,
        total_files=0,
        total_api_endpoints=0,
        status=AnalysisStatus.COMPLETED,
        created_at=datetime.utcnow(),
    )
    db_session.add(proj)
    await db_session.commit()
    return proj


# ─────────────────────────────────────────────────────────────────────────────
# 1. Agent Registry Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_registry_lists_all_17_agents():
    """AgentRegistry must enumerate exactly 17 specialized agents with distinct IDs and schemas."""
    agents = agent_registry.list_agents()
    assert len(agents) == 17, f"Expected exactly 17 agents, got {len(agents)}"

    agent_ids = [a["agent_id"] for a in agents]
    assert len(set(agent_ids)) == 17, "All agent IDs must be strictly unique"

    for a in agents:
        assert a["agent_id"], "Agent must have non-empty agent_id"
        assert a["agent_name"], "Agent must have non-empty agent_name"
        assert a["description"], "Agent must have description"
        assert isinstance(a["required_tools"], list)
        assert len(a["required_tools"]) > 0, f"Agent {a['agent_id']} must declare required tools"
        assert isinstance(a["input_schema"], dict)
        assert isinstance(a["output_schema"], dict)


def test_registry_lookup_exact_and_aliases():
    """Registry must support exact ID lookups and alias fallbacks."""
    # Exact lookup
    recon = agent_registry.get_agent("repo-recon-agent")
    assert recon is not None
    assert recon.agent_name == "Repository Reconnaissance Agent"

    # Alias lookup
    recon_alias = agent_registry.get_agent("recon")
    assert recon_alias is not None
    assert recon_alias.agent_id == "repo-recon-agent"

    slicing_alias = agent_registry.get_agent("slicing")
    assert slicing_alias is not None
    assert slicing_alias.agent_id == "program-slicing-agent"

    pkg_alias = agent_registry.get_agent("pkg")
    assert pkg_alias is not None
    assert pkg_alias.agent_id == "pkg-agent"

    # Unknown lookup
    unknown = agent_registry.get_agent("totally-unknown-agent")
    assert unknown is None


# ─────────────────────────────────────────────────────────────────────────────
# 2. Independent Execution of All 17 Agents
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_all_17_agents_execute_independently(db_session, populated_project):
    """Every one of the 17 specialized agents must execute successfully on a populated project."""
    agents = _ALL_AGENTS
    assert len(agents) == 17

    for agent in agents:
        output = await agent_registry.execute_agent(
            agent_id=agent.agent_id,
            db=db_session,
            project_id=populated_project.id,
            parameters={},
        )

        assert isinstance(output, BaseAgentOutput), f"Agent {agent.agent_id} must return BaseAgentOutput"
        assert output.agent_id == agent.agent_id
        assert output.agent_name == agent.agent_name
        assert output.status in [AgentStatusEnum.COMPLETED, AgentStatusEnum.PARTIALLY_COMPLETED], (
            f"Agent {agent.agent_id} returned status {output.status}: {output.errors}"
        )
        assert output.summary, f"Agent {agent.agent_id} returned empty summary"
        assert isinstance(output.data, dict), f"Agent {agent.agent_id} data must be a dict"
        assert isinstance(output.evidence, list), f"Agent {agent.agent_id} evidence must be a list"
        assert output.metadata.duration_ms >= 0.0
        assert output.metadata.completed_at is not None


# ─────────────────────────────────────────────────────────────────────────────
# 3. Epistemological Grounding & Evidence Provenance Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_evidence_provenance_and_grounding_types(db_session, populated_project):
    """Evidence items must carry valid GroundingTypeEnum, non-empty file, and confidence in [0, 1]."""
    # Recon Agent evidence
    recon_out = await agent_registry.execute_agent("repo-recon-agent", db_session, populated_project.id)
    if recon_out.evidence:
        for ev in recon_out.evidence:
            assert isinstance(ev, EvidenceItemSchema)
            assert ev.file, "Evidence must reference a source file"
            assert ev.grounding_type in GroundingTypeEnum
            assert 0.0 <= ev.confidence <= 1.0
            assert ev.source_tool, "Evidence must record source tool"

    # PKG Agent evidence
    pkg_out = await agent_registry.execute_agent("pkg-agent", db_session, populated_project.id)
    assert pkg_out.status == AgentStatusEnum.COMPLETED
    assert pkg_out.data.get("node_count", 0) >= 3

    # Verification Agent evidence
    verif_out = await agent_registry.execute_agent("verification-agent", db_session, populated_project.id)
    assert verif_out.status == AgentStatusEnum.COMPLETED
    assert "verification_pass" in verif_out.data


# ─────────────────────────────────────────────────────────────────────────────
# 4. Error Handling and Edge Cases
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_agent_execution_on_empty_project(db_session, empty_project):
    """Agents must execute gracefully on an empty repository without uncaught crashes."""
    # Recon on empty project
    recon_out = await agent_registry.execute_agent("repo-recon-agent", db_session, empty_project.id)
    assert recon_out.status == AgentStatusEnum.COMPLETED
    assert recon_out.data.get("total_files") == 0

    # PKG on empty project
    pkg_out = await agent_registry.execute_agent("pkg-agent", db_session, empty_project.id)
    assert pkg_out.status == AgentStatusEnum.COMPLETED
    assert pkg_out.data.get("node_count") == 0

    # Slicing on empty project
    slicing_out = await agent_registry.execute_agent("program-slicing-agent", db_session, empty_project.id)
    assert slicing_out.status == AgentStatusEnum.COMPLETED

    # Reporting on empty project
    rep_out = await agent_registry.execute_agent("reporting-agent", db_session, empty_project.id)
    assert rep_out.status == AgentStatusEnum.COMPLETED
    assert rep_out.data.get("overall_confidence", 0) >= 0.0


@pytest.mark.asyncio
async def test_agent_execution_on_nonexistent_project(db_session):
    """Executing an agent on a non-existent project must return FAILED status or handled error."""
    fake_id = str(uuid.uuid4())
    recon_out = await agent_registry.execute_agent("repo-recon-agent", db_session, fake_id)
    assert recon_out.status == AgentStatusEnum.FAILED
    assert len(recon_out.errors) > 0


@pytest.mark.asyncio
async def test_agent_registry_unknown_agent_error(db_session, populated_project):
    """Executing an un-registered agent ID must raise KeyError."""
    with pytest.raises(KeyError) as exc:
        await agent_registry.execute_agent("non-existent-agent-id", db_session, populated_project.id)
    assert "Unknown agent" in str(exc.value)


# ─────────────────────────────────────────────────────────────────────────────
# 5. LangGraph Node Adapter Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_langgraph_node_adapter(db_session, populated_project):
    """Specialized agents must export a LangGraph node adapter function operating on CommonAgentState."""
    recon_agent = agent_registry.get_agent("repo-recon-agent")
    assert recon_agent is not None

    node_fn = recon_agent.to_langgraph_node(db_session)
    assert callable(node_fn)

    initial_state: CommonAgentState = {
        "project_id": populated_project.id,
        "parameters": {},
        "current_agent": None,
        "completed_agents": [],
        "agent_outputs": {},
        "shared_evidence": [],
        "errors": [],
        "warnings": [],
        "agent_executions": {},
    }

    updated_state = await node_fn(initial_state)
    assert "agent_outputs" in updated_state
    assert "repo-recon-agent" in updated_state["agent_outputs"]
    assert "repo-recon-agent" in updated_state["completed_agents"]
    assert "repo-recon-agent" in updated_state["agent_executions"]

    exec_record = updated_state["agent_executions"]["repo-recon-agent"]
    assert exec_record["status"] in ["COMPLETED", "PARTIALLY_COMPLETED"]
    assert exec_record["duration_ms"] >= 0.0


# ─────────────────────────────────────────────────────────────────────────────
# 6. REST API Endpoints Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_api_list_agents(client, populated_project):
    """GET /api/v1/projects/{project_id}/agents must return list of 17 agents."""
    resp = client.get(f"/api/v1/projects/{populated_project.id}/agents")
    assert resp.status_code == 200
    data = resp.json()
    assert data["project_id"] == populated_project.id
    assert data["total"] == 17
    assert len(data["agents"]) == 17
    assert any(a["agent_id"] == "repo-recon-agent" for a in data["agents"])
    assert any(a["agent_id"] == "reporting-agent" for a in data["agents"])


def test_api_list_agents_404_nonexistent_project(client):
    """GET /api/v1/projects/{fake_id}/agents must return 404."""
    resp = client.get(f"/api/v1/projects/{uuid.uuid4()}/agents")
    assert resp.status_code == 404


def test_api_get_single_agent(client, populated_project):
    """GET /api/v1/projects/{project_id}/agents/{agent_id} returns agent details and schemas."""
    resp = client.get(f"/api/v1/projects/{populated_project.id}/agents/repo-recon-agent")
    assert resp.status_code == 200
    data = resp.json()
    assert data["agent_id"] == "repo-recon-agent"
    assert data["agent_name"] == "Repository Reconnaissance Agent"
    assert "input_schema" in data
    assert "output_schema" in data


def test_api_get_single_agent_by_alias(client, populated_project):
    """GET /api/v1/projects/{project_id}/agents/{alias} resolves aliases."""
    resp = client.get(f"/api/v1/projects/{populated_project.id}/agents/slicing")
    assert resp.status_code == 200
    data = resp.json()
    assert data["agent_id"] == "program-slicing-agent"


def test_api_get_single_agent_404(client, populated_project):
    """GET /api/v1/projects/{project_id}/agents/{unknown} returns 404."""
    resp = client.get(f"/api/v1/projects/{populated_project.id}/agents/totally-invalid-agent")
    assert resp.status_code == 404


def test_api_execute_agent(client, populated_project):
    """POST /api/v1/projects/{project_id}/agents/{agent_id}/execute runs agent and returns output."""
    resp = client.post(
        f"/api/v1/projects/{populated_project.id}/agents/repo-recon-agent/execute",
        json={"parameters": {}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["agent_id"] == "repo-recon-agent"
    assert data["status"] in ["COMPLETED", "PARTIALLY_COMPLETED"]
    assert data["summary"]
    assert "metadata" in data
    assert data["metadata"]["duration_ms"] >= 0


def test_api_execute_agent_404_nonexistent_project(client):
    """POST /api/v1/projects/{fake_id}/agents/{agent_id}/execute returns 404."""
    resp = client.post(
        f"/api/v1/projects/{uuid.uuid4()}/agents/repo-recon-agent/execute",
        json={"parameters": {}},
    )
    assert resp.status_code == 404


def test_api_execute_agent_404_nonexistent_agent(client, populated_project):
    """POST /api/v1/projects/{project_id}/agents/{unknown}/execute returns 404."""
    resp = client.post(
        f"/api/v1/projects/{populated_project.id}/agents/unknown-agent/execute",
        json={"parameters": {}},
    )
    assert resp.status_code == 404
