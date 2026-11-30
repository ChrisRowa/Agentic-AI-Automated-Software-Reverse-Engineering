import pytest
import uuid
import httpx
from sqlalchemy import select, func, delete

from backend.core.database import init_db
from backend.models.database import Project, GraphNode, GraphEdge, NodeType, RelationshipType, AnalysisStatus
from backend.analysis.pipeline import _persist_graph
from backend.graphs.knowledge_graph import ProgramKnowledgeGraph


def _get_client() -> httpx.AsyncClient:
    """Return an AsyncClient connecting to live server or in-process ASGITransport."""
    try:
        r = httpx.get("http://127.0.0.1:8000/health", timeout=0.5)
        if r.status_code == 200:
            return httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=30.0)
    except Exception:
        pass
    from backend.main import app
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000", timeout=30.0)


@pytest.fixture(autouse=True, scope="module")
async def _ensure_db_ready():
    """Initialize database tables with automatic SQLite fallback."""
    await init_db()


@pytest.fixture
async def remediation_project():
    """Create a persistent test project in DB for remediation tests."""
    from backend.core import database as db_mod
    proj_id = str(uuid.uuid4())
    async with db_mod.AsyncSessionLocal() as db:
        proj = Project(
            id=proj_id,
            name=f"test-pkg-remediation-{proj_id[:8]}",
            status=AnalysisStatus.COMPLETED,
            total_classes=2,
            total_functions=4,
        )
        db.add(proj)
        await db.commit()

    yield proj_id

    # Cleanup
    async with db_mod.AsyncSessionLocal() as db:
        await db.execute(delete(GraphEdge).where(GraphEdge.project_id == proj_id))
        await db.execute(delete(GraphNode).where(GraphNode.project_id == proj_id))
        await db.execute(delete(Project).where(Project.id == proj_id))
        await db.commit()


@pytest.mark.asyncio
async def test_atomic_rollback_on_persist_failure(remediation_project):
    """
    Test 1: Atomic Rollback on Failure.
    Persist initial valid graph, record counts.
    Simulate a failure midway through _persist_graph.
    Confirm that previous graph nodes and edges remain 100% intact with zero partial records.
    """
    from backend.core import database as db_mod
    proj_id = remediation_project

    # Step 1: Initial valid graph
    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    manifest = {
        "files": [
            {"relative_path": "service.py", "filename": "service.py", "language": "Python"},
            {"relative_path": "util.py", "filename": "util.py", "language": "Python"},
        ]
    }
    parse_results = {
        "all_functions": [
            {"name": "serve", "file": "service.py", "line_start": 1, "line_end": 10, "local_calls": [{"name": "compute", "line": 5}]},
            {"name": "compute", "file": "util.py", "line_start": 1, "line_end": 10, "local_calls": []},
        ],
        "all_classes": [],
        "all_calls": [],
        "all_imports": [
            {"file": "service.py", "module": "util", "name": "compute", "is_relative": False}
        ],
        "all_dependencies": [],
        "all_variables": [],
    }

    built = pkg.build_from_parse_results(manifest, parse_results)
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, built["graph_data"])

    # Verify initial count
    async with db_mod.AsyncSessionLocal() as db:
        initial_node_count = (await db.execute(
            select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id)
        )).scalar()
        initial_edge_count = (await db.execute(
            select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_id)
        )).scalar()

    assert initial_node_count > 0
    assert initial_edge_count > 0

    # Step 2: Corrupted graph data that will trigger an exception during edge persistence
    corrupted_graph_data = {
        "nodes": [
            {"id": "VALID_NODE", "node_type": "FILE", "label": "test.py", "qualified_name": "test.py"}
        ],
        # An edge with an invalid relationship type that cannot be handled or a deliberate error
        "edges": [
            {"source_id": "VALID_NODE", "target_id": "VALID_NODE", "relationship_type": "INVALID_REL"}
        ]
    }

    # Simulate failure by injecting an unhandled error inside _persist_graph
    async with db_mod.AsyncSessionLocal() as db:
        # We test with a graph payload containing nodes but an edge that triggers an error
        # Let's mock or cause an exception during _persist_graph
        try:
            # We can cause an error by passing a non-dict or an object that causes an exception
            bad_data = {
                "nodes": [{"id": "N1", "node_type": "FILE", "label": "n1"}],
                "edges": None  # Will cause TypeError: 'NoneType' object is not iterable
            }
            await _persist_graph(db, proj_id, bad_data)
        except Exception:
            pass  # Expected exception

    # Step 3: Verify the initial graph is 100% intact and was not partially wiped
    async with db_mod.AsyncSessionLocal() as db:
        surviving_node_count = (await db.execute(
            select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id)
        )).scalar()
        surviving_edge_count = (await db.execute(
            select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_id)
        )).scalar()

    assert surviving_node_count == initial_node_count, "Rollback failed: nodes were wiped or altered on error!"
    assert surviving_edge_count == initial_edge_count, "Rollback failed: edges were wiped or altered on error!"


@pytest.mark.asyncio
async def test_multiproject_isolation_and_cross_access_rejection():
    """
    Test 2: Multi-Project Isolation.
    Create Project A and Project B with independent nodes.
    Verify:
      - Project A returns only A's nodes and edges
      - Project B returns only B's nodes and edges
      - Querying Project B's node ID under Project A's URL returns 404
      - Rebuilding/clearing Project A leaves Project B completely intact
    """
    from backend.core import database as db_mod
    proj_a_id = str(uuid.uuid4())
    proj_b_id = str(uuid.uuid4())

    async with db_mod.AsyncSessionLocal() as db:
        proj_a = Project(id=proj_a_id, name="Project Alpha", status=AnalysisStatus.COMPLETED)
        proj_b = Project(id=proj_b_id, name="Project Beta", status=AnalysisStatus.COMPLETED)
        db.add_all([proj_a, proj_b])
        await db.commit()

        # Nodes for Project A
        node_a1 = GraphNode(project_id=proj_a_id, node_type=NodeType.CLASS, label="AlphaAuth", qualified_name="alpha.auth")
        node_a2 = GraphNode(project_id=proj_a_id, node_type=NodeType.FUNCTION, label="validate_alpha", qualified_name="alpha.validate")
        db.add_all([node_a1, node_a2])

        # Nodes for Project B
        node_b1 = GraphNode(project_id=proj_b_id, node_type=NodeType.CLASS, label="BetaBilling", qualified_name="beta.billing")
        node_b2 = GraphNode(project_id=proj_b_id, node_type=NodeType.FUNCTION, label="process_payment", qualified_name="beta.payment")
        db.add_all([node_b1, node_b2])
        await db.commit()

        await db.refresh(node_a1)
        await db.refresh(node_a2)
        await db.refresh(node_b1)
        await db.refresh(node_b2)

        # Edges
        edge_a = GraphEdge(project_id=proj_a_id, source_id=node_a1.id, target_id=node_a2.id, relationship_type=RelationshipType.CALLS)
        edge_b = GraphEdge(project_id=proj_b_id, source_id=node_b1.id, target_id=node_b2.id, relationship_type=RelationshipType.CALLS)
        db.add_all([edge_a, edge_b])
        await db.commit()

        b1_db_id = str(node_b1.id)

    try:
        async with _get_client() as client:
            # Query Project A's graph
            res_a = await client.get(f"/api/v1/projects/{proj_a_id}/graph")
            assert res_a.status_code == 200
            nodes_a = res_a.json().get("nodes", [])
            a_labels = [n["label"] for n in nodes_a]
            assert "AlphaAuth" in a_labels
            assert "BetaBilling" not in a_labels

            # Query Project B's graph
            res_b = await client.get(f"/api/v1/projects/{proj_b_id}/graph")
            assert res_b.status_code == 200
            nodes_b = res_b.json().get("nodes", [])
            b_labels = [n["label"] for n in nodes_b]
            assert "BetaBilling" in b_labels
            assert "AlphaAuth" not in b_labels

            # Security/Isolation: Query Project B's node ID under Project A's URL -> must return 404
            res_cross = await client.get(f"/api/v1/projects/{proj_a_id}/graph/nodes/{b1_db_id}")
            assert res_cross.status_code == 404, f"Cross-project information leak! Expected 404, got {res_cross.status_code}"

            # Query dependency graph for Project A
            res_dep_a = await client.get(f"/api/v1/projects/{proj_a_id}/dependencies")
            assert res_dep_a.status_code == 200
            dep_nodes_a = res_dep_a.json().get("nodes", [])
            for n in dep_nodes_a:
                assert "beta" not in n.get("label", "").lower()

        # Now clear Project A's graph via _persist_graph with empty nodes
        async with db_mod.AsyncSessionLocal() as db:
            await _persist_graph(db, proj_a_id, {"nodes": [], "edges": []})

            # Check Project B's count: must be completely untouched
            b_nodes = (await db.execute(select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_b_id))).scalar()
            b_edges = (await db.execute(select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_b_id))).scalar()
            assert b_nodes == 2
            assert b_edges == 1

    finally:
        # Cleanup
        async with db_mod.AsyncSessionLocal() as db:
            await db.execute(delete(GraphEdge).where(GraphEdge.project_id.in_([proj_a_id, proj_b_id])))
            await db.execute(delete(GraphNode).where(GraphNode.project_id.in_([proj_a_id, proj_b_id])))
            await db.execute(delete(Project).where(Project.id.in_([proj_a_id, proj_b_id])))
            await db.commit()


@pytest.mark.asyncio
async def test_call_resolution_ambiguous_multiple_candidates(remediation_project):
    """
    Test 3: Multi-Candidate Ambiguity Call Resolution.
    When a function calls a name defined in multiple separate files:
      - Edges must be created to ALL matching candidate targets.
      - Each edge must have confidence 0.5.
      - Properties must include resolution_status="AMBIGUOUS" and candidate list.
    """
    proj_id = remediation_project
    pkg = ProgramKnowledgeGraph(project_id=proj_id)

    manifest = {
        "files": [
            {"relative_path": "runner.py", "filename": "runner.py", "language": "Python"},
            {"relative_path": "handler_a.py", "filename": "handler_a.py", "language": "Python"},
            {"relative_path": "handler_b.py", "filename": "handler_b.py", "language": "Python"},
        ]
    }
    parse_results = {
        "all_functions": [
            {
                "name": "run_job",
                "file": "runner.py",
                "line_start": 1,
                "line_end": 10,
                "local_calls": [{"name": "execute", "line": 5}],
            },
            {
                "name": "execute",
                "file": "handler_a.py",
                "line_start": 1,
                "line_end": 10,
                "local_calls": [],
            },
            {
                "name": "execute",
                "file": "handler_b.py",
                "line_start": 1,
                "line_end": 10,
                "local_calls": [],
            },
        ],
        "all_classes": [],
        "all_calls": [],
        "all_imports": [],  # No explicit import, so it must fall back to project-wide candidates
        "all_dependencies": [],
        "all_variables": [],
    }

    result = pkg.build_from_parse_results(manifest, parse_results)
    stats = result["stats"]
    assert stats["ambiguous_call_edges"] >= 1

    # Check edges in serialized graph
    graph_data = result["graph_data"]
    edges = graph_data["edges"]

    calls_edges = [e for e in edges if e.get("relationship_type") == "CALLS"]
    assert len(calls_edges) == 2, f"Expected 2 ambiguous call edges, found {len(calls_edges)}"

    for edge in calls_edges:
        assert edge.get("confidence") == 0.5
        props = edge.get("properties") or {}
        assert props.get("resolution_status") == "AMBIGUOUS"
        assert len(props.get("candidates", [])) == 2
        assert props.get("candidate_count") == 2


@pytest.mark.asyncio
async def test_call_resolution_unresolved_and_builtin_and_external(remediation_project):
    """
    Test 4: Distinguished Call Resolution:
      - BUILTIN: printf, Math.sin -> confidence 0.2, resolution_status="BUILTIN"
      - CONFIRMED_EXTERNAL: third-party package dependency -> confidence 0.85, resolution_status="CONFIRMED_EXTERNAL"
      - UNRESOLVED: arbitrary unmapped identifier -> confidence 0.0, resolution_status="UNRESOLVED"
      - Compatibility with GET /api/v1/projects/{id}/graph/unresolved
    """
    from backend.core import database as db_mod
    proj_id = remediation_project
    pkg = ProgramKnowledgeGraph(project_id=proj_id)

    manifest = {
        "files": [
            {"relative_path": "main.c", "filename": "main.c", "language": "C"},
            {"relative_path": "app.js", "filename": "app.js", "language": "JavaScript"},
        ]
    }
    parse_results = {
        "all_functions": [
            {
                "name": "c_main",
                "file": "main.c",
                "line_start": 1,
                "line_end": 20,
                "local_calls": [
                    {"name": "printf", "line": 5},
                    {"name": "custom_unresolved_routine", "line": 10},
                ],
            },
            {
                "name": "js_main",
                "file": "app.js",
                "line_start": 1,
                "line_end": 20,
                "local_calls": [
                    {"name": "Math.sin", "line": 6},
                    {"name": "axios.get", "line": 12},
                ],
            },
        ],
        "all_classes": [],
        "all_calls": [],
        "all_imports": [
            {"file": "app.js", "module": "axios", "name": "axios", "is_relative": False}
        ],
        "all_dependencies": [
            {"name": "axios", "version": "1.7.0", "ecosystem": "npm"}
        ],
        "all_variables": [],
    }

    result = pkg.build_from_parse_results(manifest, parse_results)
    graph_data = result["graph_data"]

    # 1. BUILTIN verification
    printf_edge = next((e for e in graph_data["edges"] if "printf" in e.get("target_id", "")), None)
    assert printf_edge is not None
    assert printf_edge["properties"]["resolution_status"] == "BUILTIN"
    assert printf_edge["confidence"] == 0.2

    math_edge = next((e for e in graph_data["edges"] if "Math.sin" in e.get("target_id", "")), None)
    assert math_edge is not None
    assert math_edge["properties"]["resolution_status"] == "BUILTIN"

    # 2. CONFIRMED_EXTERNAL verification
    axios_edge = next(
        (e for e in graph_data["edges"] if e.get("relationship_type") == "CALLS" and "axios" in e.get("target_id", "")),
        None,
    )
    assert axios_edge is not None
    assert axios_edge["properties"]["resolution_status"] == "CONFIRMED_EXTERNAL"
    assert axios_edge["confidence"] == 0.85

    # 3. UNRESOLVED verification
    unres_edge = next((e for e in graph_data["edges"] if "custom_unresolved_routine" in e.get("target_id", "")), None)
    assert unres_edge is not None
    assert unres_edge["properties"]["resolution_status"] == "UNRESOLVED"
    assert unres_edge["confidence"] == 0.0

    # Persist graph to DB
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_data)

    # Verify query via API
    async with _get_client() as client:
        res = await client.get(f"/api/v1/projects/{proj_id}/graph/unresolved")
        assert res.status_code == 200
        unresolved_edges = res.json()
        assert len(unresolved_edges) >= 2  # BUILTIN (conf 0.2) and UNRESOLVED (conf 0.0) are < 0.8
        statuses = [e.get("properties", {}).get("resolution_status") for e in unresolved_edges]
        assert "BUILTIN" in statuses
        assert "UNRESOLVED" in statuses


@pytest.mark.asyncio
async def test_vhdl_domain_appropriate_node_types(remediation_project):
    """
    Test 5: VHDL Entity and Architecture domain-appropriate node types.
    VHDL entities and architectures must be typed as MODULE (not generic software CLASS)
    with hardware properties (ports, generics).
    """
    proj_id = remediation_project
    pkg = ProgramKnowledgeGraph(project_id=proj_id)

    manifest = {
        "files": [
            {"relative_path": "alu.vhd", "filename": "alu.vhd", "language": "VHDL"}
        ]
    }
    parse_results = {
        "all_functions": [],
        "all_classes": [
            {
                "name": "ALU",
                "kind": "entity",
                "file": "alu.vhd",
                "language": "VHDL",
                "line_start": 1,
                "line_end": 15,
                "ports": [{"name": "A", "direction": "in", "type": "std_logic_vector"}],
                "generics": [{"name": "WIDTH", "type": "integer"}],
                "decorators": ["vhdl_entity"],
            },
            {
                "name": "Behavioral_of_ALU",
                "kind": "architecture",
                "file": "alu.vhd",
                "language": "VHDL",
                "line_start": 16,
                "line_end": 40,
                "signals": [{"name": "temp_result", "type": "std_logic_vector"}],
                "decorators": ["vhdl_architecture"],
            }
        ],
        "all_calls": [],
        "all_imports": [],
        "all_dependencies": [],
        "all_variables": [],
    }

    result = pkg.build_from_parse_results(manifest, parse_results)
    graph_data = result["graph_data"]

    alu_node = next((n for n in graph_data["nodes"] if n["label"] == "ALU"), None)
    assert alu_node is not None
    assert alu_node["node_type"] == "MODULE", f"Expected MODULE for VHDL entity, got {alu_node['node_type']}"
    assert alu_node["properties"]["hardware_type"] == "vhdl_entity"
    assert len(alu_node["properties"]["ports"]) == 1

    arch_node = next((n for n in graph_data["nodes"] if "Behavioral" in n["label"]), None)
    assert arch_node is not None
    assert arch_node["node_type"] == "MODULE", f"Expected MODULE for VHDL architecture, got {arch_node['node_type']}"
    assert arch_node["properties"]["hardware_type"] == "vhdl_architecture"


@pytest.mark.asyncio
async def test_agent_orchestrator_iteration_capping():
    """
    Test 6: Verify Agent Reasoning Iteration Capping and Clean Termination.
    Ensure that repeated verification failures do not loop infinitely and terminate
    after at most 1 corrective regeneration cycle without recursion errors.
    """
    from backend.agents.orchestrator import verification_agent, check_regeneration
    from backend.agents.state import ReverseEngineeringState

    state: ReverseEngineeringState = {
        "project_id": "test-p1",
        "question": "Which file handles logins?",
        "intent": "code_search",
        "has_sufficient_evidence": True,
        "evidence": [{"file": "auth.py", "line_start": 10, "evidence_type": "CALL", "content_snippet": "def login():"}],
        "draft_answer": "The user logs in via nonexistent_controller.py and auth.py",
        "iteration_count": 0,
    }

    # Turn 0: First verification failure (hallucinated nonexistent_controller.py)
    verif_res = await verification_agent(state)
    assert verif_res.get("regeneration_needed") is True
    assert verif_res.get("verification_status") == "UNCERTAIN"

    # Edge routing on Turn 0: should route to reasoning
    next_node = check_regeneration({**state, **verif_res, "iteration_count": 0})
    assert next_node == "reasoning"

    # Turn 1: Second verification attempt with iteration_count == 1
    state_turn1: ReverseEngineeringState = {
        **state,
        "iteration_count": 1,
        "draft_answer": "Still mentioning nonexistent_controller.py",
    }
    verif_res2 = await verification_agent(state_turn1)
    # Verification detects unsupported claims but iteration count >= 1 -> regeneration_needed must be False or capped
    state_turn1_updated = {**state_turn1, **verif_res2, "iteration_count": 2}

    # Edge routing on Turn 1: MUST route to report (clean termination, NO infinite loop)
    next_node_turn1 = check_regeneration(state_turn1_updated)
    assert next_node_turn1 == "report", f"Failed to terminate: routed to {next_node_turn1} instead of report"

