import pytest
import uuid
import httpx
from sqlalchemy import select, func, delete

from backend.core.database import init_db
from backend.models.database import Project, GraphNode, GraphEdge, AnalysisStatus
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
async def sample_project():
    """Create a persistent test project in DB for graph tests."""
    from backend.core import database as db_mod
    async with db_mod.AsyncSessionLocal() as db:
        proj_id = str(uuid.uuid4())
        proj = Project(
            id=proj_id,
            name=f"test-pkg-idempotency-{proj_id[:8]}",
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
async def test_persist_graph_idempotency(sample_project):
    """Verify persisting graph multiple times leaves exactly the target counts without duplicates."""
    from backend.core import database as db_mod
    proj_id = sample_project

    # Generate test graph
    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    manifest = {
        "files": [
            {"relative_path": "auth.py", "filename": "auth.py", "language": "Python"},
            {"relative_path": "db.py", "filename": "db.py", "language": "Python"},
        ]
    }
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "login", "file": "auth.py", "language": "Python", "line_start": 1, "line_end": 10, "local_calls": [{"name": "get_user", "line": 5}]},
            {"name": "get_user", "file": "db.py", "language": "Python", "line_start": 1, "line_end": 15, "local_calls": []},
        ],
        "all_imports": [
            {"file": "auth.py", "module": "db", "name": "get_user", "line": 1}
        ],
        "all_calls": [],
    }
    graph_res = pkg.build_from_parse_results(manifest, parse_results)
    graph_data = graph_res["graph_data"]

    # 1. First persistence
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_data)

        # Count nodes and edges
        node_count_1 = (await db.execute(
            select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id)
        )).scalar()
        edge_count_1 = (await db.execute(
            select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_id)
        )).scalar()

    assert node_count_1 > 0
    assert edge_count_1 > 0

    # 2. Second persistence (exact same data)
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_data)

        node_count_2 = (await db.execute(
            select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id)
        )).scalar()
        edge_count_2 = (await db.execute(
            select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_id)
        )).scalar()

    # Counts must be completely identical (100% idempotent, zero duplicates)
    assert node_count_2 == node_count_1
    assert edge_count_2 == edge_count_1

    # 3. Third persistence with pruned data (simulating file deletion)
    pruned_nodes = [n for n in graph_data["nodes"] if n["id"] != "FUNCTION:db.py::get_user"]
    pruned_edges = [e for e in graph_data["edges"] if e["target_id"] != "FUNCTION:db.py::get_user"]
    pruned_data = {"nodes": pruned_nodes, "edges": pruned_edges}

    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, pruned_data)

        node_count_3 = (await db.execute(
            select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id)
        )).scalar()

    assert node_count_3 == node_count_1 - 1, "Obsolete node must be pruned cleanly"


@pytest.mark.asyncio
async def test_graph_api_endpoints(sample_project):
    """Test all PKG REST API endpoints: /graph, /graph/nodes/{id}, /neighborhood, /search, /unresolved, /validate."""
    from backend.core import database as db_mod
    proj_id = sample_project

    # Populate graph in DB
    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    manifest = {
        "files": [{"relative_path": "core/api.py", "filename": "api.py", "language": "Python"}]
    }
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "handle_request", "file": "core/api.py", "language": "Python", "line_start": 1, "line_end": 10, "local_calls": []}
        ],
        "all_imports": [],
        "all_calls": [],
    }
    graph_res = pkg.build_from_parse_results(manifest, parse_results)

    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_res["graph_data"])

    # Test via dual client
    async with _get_client() as client:
        # 1. GET /graph
        r1 = await client.get(f"/api/v1/projects/{proj_id}/graph")
        assert r1.status_code == 200
        d1 = r1.json()
        assert "nodes" in d1
        assert "edges" in d1
        assert d1["total_nodes"] > 0
        nodes = d1["nodes"]
        fn_node = next(n for n in nodes if n["node_type"] == "FUNCTION")

        # 2. GET /graph/nodes/{node_id}
        r2 = await client.get(f"/api/v1/projects/{proj_id}/graph/nodes/{fn_node['id']}")
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["node"]["label"] == "handle_request"
        assert "incoming_edges" in d2
        assert "outgoing_edges" in d2

        # 3. GET /graph/neighborhood
        r3 = await client.get(f"/api/v1/projects/{proj_id}/graph/neighborhood", params={"node_id": fn_node["id"], "depth": 1})
        assert r3.status_code == 200
        d3 = r3.json()
        assert d3["root_node"] == fn_node["id"]
        assert len(d3["nodes"]) >= 1

        # 4. GET /graph/search
        r4 = await client.get(f"/api/v1/projects/{proj_id}/graph/search", params={"q": "handle"})
        assert r4.status_code == 200
        d4 = r4.json()
        assert len(d4) >= 1
        assert any(n["label"] == "handle_request" for n in d4)

        # 5. GET /graph/unresolved
        r5 = await client.get(f"/api/v1/projects/{proj_id}/graph/unresolved")
        assert r5.status_code == 200
        assert isinstance(r5.json(), list)

        # 6. GET /graph/validate
        r6 = await client.get(f"/api/v1/projects/{proj_id}/graph/validate")
        assert r6.status_code == 200
        d6 = r6.json()
        assert d6["is_valid"] is True
        assert d6["dangling_edges_count"] == 0
        assert "node_type_distribution" in d6
        assert "edge_type_distribution" in d6
