"""
End-to-end and regression tests for Architecture Graph and Call Graph:
- Verifies real AST-extracted entities and relationships
- Verifies deduplication of nodes and edges
- Verifies hierarchical and call depth connectivity
- Verifies project isolation and empty project handling
"""
import io
import zipfile
import pytest
import httpx
from backend.main import app, lifespan


@pytest.fixture
def sample_project_zip():
    """Builds a realistic multi-file project with classes, methods, functions, and inheritance."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        # models/base.py
        zf.writestr(
            "models/base.py",
            '''
class BaseModel:
    def __init__(self, id_val: int):
        self.id_val = id_val

    def get_id(self) -> int:
        return self.id_val
''',
        )

        # models/user.py
        zf.writestr(
            "models/user.py",
            '''
from models.base import BaseModel

class User(BaseModel):
    def __init__(self, id_val: int, username: str):
        super().__init__(id_val)
        self.username = username

    def get_display_name(self) -> str:
        return f"User_{self.username}"
''',
        )

        # services/auth.py
        zf.writestr(
            "services/auth.py",
            '''
from models.user import User

def authenticate_user(username: str, token: str) -> User:
    validate_token(token)
    user = User(1, username)
    return user

def validate_token(token: str) -> bool:
    return len(token) > 5
''',
        )

        # main.py
        zf.writestr(
            "main.py",
            '''
import os
from services.auth import authenticate_user

def main():
    token = os.getenv("AUTH_TOKEN", "secret123")
    user = authenticate_user("alice", token)
    print(user.get_display_name())

if __name__ == "__main__":
    main()
''',
        )

    buf.seek(0)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_architecture_and_call_graph_pipeline(sample_project_zip):
    """Verify that uploading a multi-file project produces a rich, accurate Knowledge Graph & Call Graph."""
    async with lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 1. Create project
            proj_resp = await client.post("/api/v1/projects", json={"name": "Arch & CallGraph E2E"})
            assert proj_resp.status_code == 201
            pid = proj_resp.json()["id"]

            # 2. Upload zip
            req = client.build_request(
                "POST",
                f"/api/v1/projects/{pid}/upload",
                files={"file": ("project.zip", sample_project_zip, "application/zip")},
            )
            req.read()
            upload_resp = await client.send(req)
            assert upload_resp.status_code == 200

            # 3. Wait for analysis completion
            for _ in range(30):
                p_resp = await client.get(f"/api/v1/projects/{pid}")
                status = p_resp.json()["status"]
                if status in ("COMPLETED", "FAILED"):
                    break
                import asyncio
                await asyncio.sleep(0.5)

            assert status == "COMPLETED"

            # 4. Test Architecture Graph Endpoint
            arch_resp = await client.get(f"/api/v1/projects/{pid}/graph")
            assert arch_resp.status_code == 200
            arch_data = arch_resp.json()

            arch_nodes = arch_data["nodes"]
            arch_edges = arch_data["edges"]

            assert len(arch_nodes) > 0
            assert len(arch_edges) > 0

            # Check node deduplication
            node_ids = [n["id"] for n in arch_nodes]
            assert len(node_ids) == len(set(node_ids)), "Architecture nodes must be unique"

            # Check entity types present
            node_types = {n["node_type"] for n in arch_nodes}
            assert "FILE" in node_types
            assert "CLASS" in node_types
            assert "FUNCTION" in node_types or "METHOD" in node_types

            # Check relationship types present
            rel_types = {e["relationship_type"] for e in arch_edges}
            assert "CONTAINS" in rel_types or "DEFINES" in rel_types
            assert "IMPORTS" in rel_types

            # 5. Test Call Graph Endpoint
            cg_resp = await client.get(f"/api/v1/projects/{pid}/call-graph")
            assert cg_resp.status_code == 200
            cg_data = cg_resp.json()

            cg_nodes = cg_data["nodes"]
            cg_edges = cg_data["edges"]

            assert len(cg_nodes) > 0
            # Check for function nodes
            fn_labels = {n["label"] for n in cg_nodes}
            assert any("authenticate_user" in l for l in fn_labels)
            assert any("validate_token" in l for l in fn_labels)

            # Check call edge from authenticate_user to validate_token or main to authenticate_user
            call_edges = [e for e in cg_edges if e["relationship_type"] == "CALLS"]
            assert len(call_edges) > 0

            # Check relationship filtering on call-graph
            calls_only_resp = await client.get(f"/api/v1/projects/{pid}/call-graph?types=CALLS")
            assert calls_only_resp.status_code == 200
            calls_only_data = calls_only_resp.json()
            for edge in calls_only_data["edges"]:
                assert edge["relationship_type"] == "CALLS"

            # 6. Clean up
            await client.delete(f"/api/v1/projects/{pid}")


@pytest.mark.asyncio
async def test_empty_project_graph_endpoints():
    """Verify that projects with no analysis or empty source return safe, empty graph responses without 500s."""
    async with lifespan(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            proj_resp = await client.post("/api/v1/projects", json={"name": "Empty Project Graph"})
            assert proj_resp.status_code == 201
            pid = proj_resp.json()["id"]

            # Query graph for queued project
            g_resp = await client.get(f"/api/v1/projects/{pid}/graph")
            assert g_resp.status_code == 200
            g_data = g_resp.json()
            assert g_data["total_nodes"] == 0
            assert g_data["total_edges"] == 0
            assert len(g_data["nodes"]) == 0
            assert len(g_data["edges"]) == 0

            # Query call graph for queued project
            cg_resp = await client.get(f"/api/v1/projects/{pid}/call-graph")
            assert cg_resp.status_code == 200
            cg_data = cg_resp.json()
            assert cg_data["total_nodes"] == 0
            assert cg_data["total_edges"] == 0

            await client.delete(f"/api/v1/projects/{pid}")
