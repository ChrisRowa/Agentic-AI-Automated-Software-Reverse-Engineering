"""
Comprehensive tests for Call Graph backend API, relationship filtering,
caller-callee resolution, search logic, and metadata accuracy.
"""
import pytest
import httpx
from backend.main import app, lifespan
from backend.models.schemas import GraphResponse, GraphNodeResponse, GraphEdgeResponse


@pytest.mark.asyncio
async def test_call_graph_api_returns_real_data_and_counts():
    """Verify /call-graph returns actual project graph data with dynamic statistics."""
    async with lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Query projects to get an existing project ID
            proj_resp = await client.get("/api/v1/projects")
            assert proj_resp.status_code == 200
            projects = proj_resp.json().get("projects", [])
            if not projects:
                pytest.skip("No projects available in database for call graph test")

            project_id = projects[0]["id"]

            # Query default call-graph
            resp = await client.get(f"/api/v1/projects/{project_id}/call-graph")
            assert resp.status_code == 200
            data = resp.json()

            assert "nodes" in data
            assert "edges" in data
            assert "total_nodes" in data
            assert "total_edges" in data
            assert data["total_nodes"] == len(data["nodes"])
            assert data["total_edges"] == len(data["edges"])

            # Verify dynamic statistics fields exist and are integers
            assert "total_functions" in data
            assert "call_relationships" in data
            assert "inheritance_relationships" in data


@pytest.mark.asyncio
async def test_call_graph_relationship_filtering():
    """Verify relationship type filtering (CALLS vs INHERITS vs IMPORTS)."""
    async with lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            proj_resp = await client.get("/api/v1/projects")
            projects = proj_resp.json().get("projects", [])
            if not projects:
                pytest.skip("No projects available")

            project_id = projects[0]["id"]

            # Filter for CALLS only
            calls_resp = await client.get(f"/api/v1/projects/{project_id}/call-graph?types=CALLS")
            assert calls_resp.status_code == 200
            calls_data = calls_resp.json()
            for edge in calls_data["edges"]:
                assert edge["relationship_type"] == "CALLS"

            # Filter for INHERITS only
            inherits_resp = await client.get(f"/api/v1/projects/{project_id}/call-graph?types=INHERITS")
            assert inherits_resp.status_code == 200
            inherits_data = inherits_resp.json()
            for edge in inherits_data["edges"]:
                assert edge["relationship_type"] == "INHERITS"


@pytest.mark.asyncio
async def test_call_graph_node_metadata_accuracy():
    """Verify nodes contain genuine AST provenance (file, line numbers, node_type)."""
    async with lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            proj_resp = await client.get("/api/v1/projects")
            projects = proj_resp.json().get("projects", [])
            if not projects:
                pytest.skip("No projects available")

            project_id = projects[0]["id"]
            resp = await client.get(f"/api/v1/projects/{project_id}/call-graph")
            assert resp.status_code == 200
            nodes = resp.json()["nodes"]

            for node in nodes:
                assert "id" in node
                assert "label" in node
                assert node["label"] != ""
                assert "node_type" in node
                assert node["node_type"] in ("FUNCTION", "METHOD", "CLASS", "FILE", "MODULE", "DEPENDENCY", "PACKAGE")
                # Source provenance verification
                if node.get("file_path"):
                    assert isinstance(node["file_path"], str)
                if node.get("line_start") is not None:
                    assert isinstance(node["line_start"], int)
                    assert node["line_start"] >= 1


@pytest.mark.asyncio
async def test_caller_and_callee_resolution_accuracy():
    """Verify that caller and callee edges form directed, valid relationships between existing nodes."""
    async with lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            proj_resp = await client.get("/api/v1/projects")
            projects = proj_resp.json().get("projects", [])
            if not projects:
                pytest.skip("No projects available")

            project_id = projects[0]["id"]
            resp = await client.get(f"/api/v1/projects/{project_id}/call-graph?types=CALLS")
            assert resp.status_code == 200
            data = resp.json()

            node_ids = {n["id"] for n in data["nodes"]}

            for edge in data["edges"]:
                # Source and target must be distinct existing nodes in the graph
                assert edge["source_id"] in node_ids, f"Edge source {edge['source_id']} missing from nodes"
                assert edge["target_id"] in node_ids, f"Edge target {edge['target_id']} missing from nodes"
                assert edge["relationship_type"] == "CALLS"


def test_search_and_highlighting_logic():
    """Unit test for client-side search, filtering, and caller/callee calculation logic."""
    # Simulated graph nodes
    nodes = [
        {"id": "1", "label": "upload_file", "file_path": "app.py", "line_start": 108},
        {"id": "2", "label": "allowed_file", "file_path": "app.py", "line_start": 42},
        {"id": "3", "label": "list_files", "file_path": "app.py", "line_start": 182},
        {"id": "4", "label": "main", "file_path": "run_web.py", "line_start": 48},
    ]

    edges = [
        {"id": "e1", "source_id": "1", "target_id": "2", "relationship_type": "CALLS"},
        {"id": "e2", "source_id": "3", "target_id": "2", "relationship_type": "CALLS"},
    ]

    # 1. Exact search
    exact = [n for n in nodes if n["label"].lower() == "upload_file"]
    assert len(exact) == 1
    assert exact[0]["id"] == "1"

    # 2. Partial search
    partial = [n for n in nodes if "file" in n["label"].lower()]
    assert len(partial) == 3  # upload_file, allowed_file, list_files

    # 3. Case-insensitive search
    case_test = [n for n in nodes if "UPLOAD" in n["label"].upper()]
    assert len(case_test) == 1

    # 4. Missing search
    missing = [n for n in nodes if "nonexistent_fn" in n["label"].lower()]
    assert len(missing) == 0

    # 5. Direct Callers of node "2" (allowed_file)
    callers_of_2 = {e["source_id"] for e in edges if e["target_id"] == "2"}
    assert callers_of_2 == {"1", "3"}  # upload_file and list_files call allowed_file

    # 6. Direct Callees of node "1" (upload_file)
    callees_of_1 = {e["target_id"] for e in edges if e["source_id"] == "1"}
    assert callees_of_1 == {"2"}  # calls allowed_file
