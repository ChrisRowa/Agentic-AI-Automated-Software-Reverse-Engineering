"""
Dedicated Unit and Integration Tests for Hierarchical Program Slicing.
Verifies:
1. Forward slicing traversal over outgoing calls and dependencies.
2. Backward slicing traversal over incoming call relationships.
3. Source file and line range evidence formatting.
4. Non-existent/missing criterion handling.
5. Ambiguous/partial criterion matching.
"""
import pytest
from backend.main import app, lifespan
from backend.models.database import Project, GraphNode, GraphEdge, AnalysisStatus, NodeType, RelationshipType
from backend.models.schemas import SliceRequest
from backend.slicing.slicer import compute_slice
from backend.core.database import get_db


@pytest.mark.asyncio
async def test_slicing_suite():
    """Run full suite of program slicing verification tests."""
    async with lifespan(app):
        proj_id = "test-slice-proj"
        async for db in get_db():
            # Setup synthetic test project
            proj = Project(
                id=proj_id,
                name="Slicing Test Project",
                status=AnalysisStatus.COMPLETED,
            )
            db.add(proj)

            # Nodes: Node A (controller) calls Node B (service) which calls Node C (db)
            node_a = GraphNode(
                id="slice-node-a",
                project_id=proj_id,
                node_type=NodeType.FUNCTION,
                label="login_controller",
                file_path="src/controllers/auth.py",
                line_start=10,
                line_end=25,
            )
            node_b = GraphNode(
                id="slice-node-b",
                project_id=proj_id,
                node_type=NodeType.METHOD,
                label="authenticate_service",
                file_path="src/services/auth.py",
                line_start=40,
                line_end=60,
            )
            node_c = GraphNode(
                id="slice-node-c",
                project_id=proj_id,
                node_type=NodeType.METHOD,
                label="query_user",
                file_path="src/db/repo.py",
                line_start=100,
                line_end=120,
            )
            db.add_all([node_a, node_b, node_c])

            # Edges: A -> B (CALLS), B -> C (CALLS)
            edge_ab = GraphEdge(
                project_id=proj_id,
                source_id="slice-node-a",
                target_id="slice-node-b",
                relationship_type=RelationshipType.CALLS,
            )
            edge_bc = GraphEdge(
                project_id=proj_id,
                source_id="slice-node-b",
                target_id="slice-node-c",
                relationship_type=RelationshipType.CALLS,
            )
            db.add_all([edge_ab, edge_bc])
            await db.commit()

            try:
                # 1. Forward Slicing from Node A
                req_fwd = SliceRequest(criterion="login_controller", slice_type="forward")
                res_fwd = await compute_slice(db, proj_id, req_fwd)
                assert res_fwd.criterion == "login_controller"
                assert "src/services/auth.py" in res_fwd.relevant_files or "src/db/repo.py" in res_fwd.relevant_files
                assert len(res_fwd.source_lines) >= 1
                assert all("line_start" in line and "file" in line for line in res_fwd.source_lines)

                # 2. Backward Slicing from Node C
                req_bwd = SliceRequest(criterion="query_user", slice_type="backward")
                res_bwd = await compute_slice(db, proj_id, req_bwd)
                assert res_bwd.criterion == "query_user"
                # Node B calls Node C, so B should be traversed
                assert any(f in res_bwd.relevant_files for f in ["src/services/auth.py", "src/controllers/auth.py"])

                # 3. Missing Criterion Handling
                req_missing = SliceRequest(criterion="non_existent_symbol_xyz", slice_type="forward")
                res_missing = await compute_slice(db, proj_id, req_missing)
                assert "No nodes found" in (res_missing.explanation or "")
                assert len(res_missing.relevant_files) == 0

                # 4. Partial / Ambiguous Criterion Handling
                req_partial = SliceRequest(criterion="authenticate", slice_type="forward")
                res_partial = await compute_slice(db, proj_id, req_partial)
                assert "authenticate_service" in str(res_partial.dependency_path)

            finally:
                from sqlalchemy import delete
                await db.execute(delete(GraphEdge).where(GraphEdge.project_id == proj_id))
                await db.execute(delete(GraphNode).where(GraphNode.project_id == proj_id))
                await db.execute(delete(Project).where(Project.id == proj_id))
                await db.commit()
            break
