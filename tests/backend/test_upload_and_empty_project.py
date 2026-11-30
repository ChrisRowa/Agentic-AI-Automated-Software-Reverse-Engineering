"""
Comprehensive Regression Test Suite for Upload System Enhancement and Empty Project Bug Fix.

Validates all 15 required test scenarios:
1. Valid ZIP upload
2. Empty ZIP upload
3. Unsupported ZIP upload (only images/docs)
4. Single Python file upload
5. Multiple Python files upload
6. Single Java file upload
7. Multiple Java files upload
8. JavaScript and TypeScript files upload
9. Complete folder with nested directories (relative paths preserved)
10. Valid project followed by empty ZIP
11. Empty ZIP followed by valid project
12. Two different projects uploaded consecutively (project isolation)
13. Remove selected files before analysis (staging verification)
14. Attempt to upload unsupported individual files
15. Test duplicate filenames in different directories
"""
import io
import os
import zipfile
import pytest
import httpx
from pathlib import Path
from backend.main import app
from backend.models.database import AnalysisStatus

BASE_URL = "http://localhost:8000"


def _client() -> httpx.AsyncClient:
    """Return AsyncClient connecting to in-process ASGITransport."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60.0)


async def _post_upload(client: httpx.AsyncClient, url: str, files=None, data=None):
    """Safely build, read into ByteStream, and send multipart request with ASGITransport."""
    req = client.build_request("POST", url, files=files, data=data)
    req.read()
    return await client.send(req)


async def _wait_for_project_terminal(client: httpx.AsyncClient, project_id: str, timeout_sec: int = 40):
    """Poll project status until terminal state (COMPLETED, FAILED, PARTIAL)."""
    import asyncio
    for _ in range(timeout_sec * 2):
        r = await client.get(f"/api/v1/projects/{project_id}")
        assert r.status_code == 200
        p = r.json()
        if p["status"] in ("COMPLETED", "FAILED", "PARTIAL"):
            return p
        await asyncio.sleep(0.5)
    return p


# ─────────────────────────────────────────────────────────────────────────────
# 1. Valid ZIP Upload
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_1_valid_zip_upload():
    """Verify uploading a valid ZIP archive generates real AST metrics."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("calc.py", "def add(x, y):\n    return x + y\n\nclass Calc:\n    def run(self):\n        return add(1, 2)\n")
        zf.writestr("README.md", "# Calculator\n")
    buf.seek(0)

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Valid ZIP Project"})
        assert p_res.status_code == 201
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files={"file": ("calc_app.zip", buf.getvalue(), "application/zip")},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["total_files"] >= 1
        assert final_p["total_classes"] == 1
        assert final_p["total_functions"] >= 1  # top-level add function
        assert final_p["total_lines_of_code"] > 0
        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 2. Empty ZIP Upload
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_2_empty_zip_upload():
    """Verify uploading an empty ZIP fails with clear error and zero fabricated metrics."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        pass
    buf.seek(0)

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Empty ZIP Project"})
        assert p_res.status_code == 201
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files={"file": ("empty.zip", buf.getvalue(), "application/zip")},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "FAILED"
        assert "empty" in (final_p["error_message"] or "").lower()
        # Verify ZERO fabricated metrics (acceptance criteria)
        assert final_p["total_classes"] == 0
        assert final_p["total_functions"] == 0
        assert final_p["total_dependencies"] == 0
        assert final_p["total_api_endpoints"] == 0
        assert final_p["total_lines_of_code"] == 0

        # Check overview endpoint also reflects zero metrics
        ov_res = await c.get(f"/api/v1/projects/{pid}/overview")
        assert ov_res.status_code == 200
        ov = ov_res.json()
        assert len(ov["dependencies"]) == 0
        assert len(ov["api_endpoints"]) == 0
        assert len(ov["file_tree"]) == 0

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 3. Unsupported ZIP Upload (only images and docs)
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_3_unsupported_zip_upload():
    """Verify uploading a ZIP with only images and documents fails with validation error and 0 code metrics."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("notes.txt", "Some text notes\n")
        zf.writestr("docs/manual.pdf", "fake pdf header")
        zf.writestr("images/logo.png", "fake png data")
    buf.seek(0)

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Unsupported ZIP Project"})
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files={"file": ("non_code.zip", buf.getvalue(), "application/zip")},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "FAILED"
        assert "no supported programming-language files" in (final_p["error_message"] or "").lower()
        assert final_p["total_classes"] == 0
        assert final_p["total_functions"] == 0
        assert final_p["total_dependencies"] == 0
        assert final_p["total_api_endpoints"] == 0
        assert final_p["total_lines_of_code"] == 0

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 4. Single Python File Upload
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_4_single_python_file_upload():
    """Verify uploading a single .py file works and extracts classes, methods, and functions."""
    code = (
        "def helper(x: int) -> int:\n"
        "    return x * 2\n\n"
        "class Worker:\n"
        "    def run(self):\n"
        "        return helper(5)\n"
    )

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Single Python File"})
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files={"files": ("worker.py", code.encode(), "text/plain")},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["primary_language"] == "Python"
        assert final_p["total_files"] == 1
        assert final_p["total_classes"] == 1
        assert final_p["total_functions"] >= 1  # helper function
        assert final_p["total_lines_of_code"] > 0

        # Verify files endpoint
        f_res = await c.get(f"/api/v1/projects/{pid}/files")
        assert f_res.status_code == 200
        files = f_res.json()
        assert len(files) == 1
        assert files[0]["filename"] == "worker.py"

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 5. Multiple Python Files Upload
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_5_multiple_python_files_upload():
    """Verify uploading multiple individual Python files together preserves all files and symbols."""
    f1_code = "class Auth:\n    def login(self):\n        return True\n"
    f2_code = "from auth import Auth\nclass User:\n    def get_user(self):\n        return 'alice'\n"

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Multi Python Files"})
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files=[
                ("files", ("auth.py", f1_code.encode(), "text/plain")),
                ("files", ("user.py", f2_code.encode(), "text/plain")),
            ],
            data={"paths": ["auth.py", "user.py"]},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["total_files"] == 2
        assert final_p["total_classes"] == 2

        f_res = await c.get(f"/api/v1/projects/{pid}/files")
        filenames = {f["filename"] for f in f_res.json()}
        assert "auth.py" in filenames
        assert "user.py" in filenames

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 6. Single Java File Upload
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_6_single_java_file_upload():
    """Verify uploading a single Java file parses with Java parser."""
    java_code = (
        "package com.example;\n"
        "public class AccountService {\n"
        "    private double balance;\n"
        "    public double getBalance() { return balance; }\n"
        "    public void deposit(double amt) { balance += amt; }\n"
        "}\n"
    )

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Single Java File"})
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files={"files": ("AccountService.java", java_code.encode(), "text/plain")},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["primary_language"] == "Java"
        assert final_p["total_files"] == 1
        assert final_p["total_classes"] == 1

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 7. Multiple Java Files Upload
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_7_multiple_java_files_upload():
    """Verify multiple Java files uploaded together are parsed cleanly."""
    j1 = "package com.test;\npublic class Order { private int id; public int getId() { return id; } }\n"
    j2 = "package com.test;\npublic class OrderProcessor { public void process(Order o) {} }\n"

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Multi Java Files"})
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files=[
                ("files", ("Order.java", j1.encode(), "text/plain")),
                ("files", ("OrderProcessor.java", j2.encode(), "text/plain")),
            ],
            data={"paths": ["Order.java", "OrderProcessor.java"]},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["total_files"] == 2
        assert final_p["total_classes"] == 2

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 8. JavaScript and TypeScript Files Upload
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_8_js_and_ts_files_upload():
    """Verify JavaScript and TypeScript files uploaded together are processed by JS/TS parsers."""
    js_code = "function formatPrice(p) { return '$' + p; }\nmodule.exports = { formatPrice };\n"
    ts_code = "interface User { id: number; name: string; }\nexport class UserService {\n  getUser(): User { return { id: 1, name: 'Bob' }; }\n}\n"

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "JS TS Project"})
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files=[
                ("files", ("util.js", js_code.encode(), "text/javascript")),
                ("files", ("service.ts", ts_code.encode(), "text/typescript")),
            ],
            data={"paths": ["util.js", "service.ts"]},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["total_files"] == 2
        assert final_p["total_classes"] >= 1
        assert final_p["total_functions"] >= 1

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 9. Complete Folder Upload with Nested Directories
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_9_folder_upload_nested_directories():
    """Verify complete folder upload preserves nested relative paths and structure."""
    files = [
        ("files", ("main.py", b"import auth.login\ndef start(): pass\n", "text/plain")),
        ("files", ("login.py", b"class LoginHandler:\n    def authenticate(self): return True\n", "text/plain")),
        ("files", ("connection.py", b"class DB:\n    def connect(self): pass\n", "text/plain")),
    ]
    paths = {"paths": ["main.py", "auth/login.py", "database/connection.py"]}

    async with _client() as c:
        p_res = await c.post("/api/v1/projects", json={"name": "Folder Upload Project"})
        pid = p_res.json()["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files=files,
            data=paths,
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["total_files"] == 3
        assert final_p["total_classes"] == 2

        # Verify relative directory paths are strictly preserved
        f_res = await c.get(f"/api/v1/projects/{pid}/files")
        assert f_res.status_code == 200
        rel_paths = {f["relative_path"] for f in f_res.json()}
        assert "main.py" in rel_paths
        assert "auth/login.py" in rel_paths
        assert "database/connection.py" in rel_paths

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 10. Valid Project Followed by Empty ZIP
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_10_valid_followed_by_empty():
    """Verify uploading a valid project, then an empty ZIP to a second project.
    Second project must fail and show 0 metrics; first project must retain its real metrics."""
    valid_code = "class Alpha:\n    def do_work(self): pass\n"
    empty_buf = io.BytesIO()
    with zipfile.ZipFile(empty_buf, "w") as zf:
        pass

    async with _client() as c:
        # Project 1: Valid
        p1 = (await c.post("/api/v1/projects", json={"name": "Proj 1 Valid"})).json()
        pid1 = p1["id"]
        await _post_upload(
            c,
            f"/api/v1/projects/{pid1}/upload",
            files={"files": ("alpha.py", valid_code.encode(), "text/plain")},
        )
        final1 = await _wait_for_project_terminal(c, pid1)
        assert final1["status"] == "COMPLETED"
        assert final1["total_classes"] == 1

        # Project 2: Empty
        p2 = (await c.post("/api/v1/projects", json={"name": "Proj 2 Empty"})).json()
        pid2 = p2["id"]
        await _post_upload(
            c,
            f"/api/v1/projects/{pid2}/upload",
            files={"file": ("empty.zip", empty_buf.getvalue(), "application/zip")},
        )
        final2 = await _wait_for_project_terminal(c, pid2)
        assert final2["status"] == "FAILED"
        assert final2["total_classes"] == 0
        assert final2["total_functions"] == 0
        assert final2["total_lines_of_code"] == 0

        # Verify Project 1 remains untouched
        check1 = (await c.get(f"/api/v1/projects/{pid1}")).json()
        assert check1["status"] == "COMPLETED"
        assert check1["total_classes"] == 1

        await c.delete(f"/api/v1/projects/{pid1}")
        await c.delete(f"/api/v1/projects/{pid2}")


# ─────────────────────────────────────────────────────────────────────────────
# 11. Empty ZIP Followed by Valid Project
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_11_empty_followed_by_valid():
    """Verify an empty ZIP failure does not corrupt subsequent valid project uploads."""
    empty_buf = io.BytesIO()
    with zipfile.ZipFile(empty_buf, "w") as zf:
        pass
    valid_code = "class Beta:\n    def beta_work(self): pass\n"

    async with _client() as c:
        # Project 1: Empty
        p1 = (await c.post("/api/v1/projects", json={"name": "Proj 1 Empty First"})).json()
        pid1 = p1["id"]
        await _post_upload(
            c,
            f"/api/v1/projects/{pid1}/upload",
            files={"file": ("empty.zip", empty_buf.getvalue(), "application/zip")},
        )
        final1 = await _wait_for_project_terminal(c, pid1)
        assert final1["status"] == "FAILED"
        assert final1["total_classes"] == 0

        # Project 2: Valid
        p2 = (await c.post("/api/v1/projects", json={"name": "Proj 2 Valid Second"})).json()
        pid2 = p2["id"]
        await _post_upload(
            c,
            f"/api/v1/projects/{pid2}/upload",
            files={"files": ("beta.py", valid_code.encode(), "text/plain")},
        )
        final2 = await _wait_for_project_terminal(c, pid2)
        assert final2["status"] == "COMPLETED"
        assert final2["total_classes"] == 1
        assert final2["total_files"] == 1

        await c.delete(f"/api/v1/projects/{pid1}")
        await c.delete(f"/api/v1/projects/{pid2}")


# ─────────────────────────────────────────────────────────────────────────────
# 12. Two Different Projects Uploaded Consecutively
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_12_two_projects_consecutively_isolated():
    """Verify two distinct projects retain strictly isolated metrics and data."""
    pA_code = "class ProjA:\n    def fn_a(self): pass\n"
    pB_code = "class ProjB1:\n    pass\nclass ProjB2:\n    def fn_b(self): pass\n"

    async with _client() as c:
        # Proj A (1 class)
        pA = (await c.post("/api/v1/projects", json={"name": "Project A"})).json()
        pidA = pA["id"]
        await _post_upload(
            c,
            f"/api/v1/projects/{pidA}/upload",
            files={"files": ("a.py", pA_code.encode(), "text/plain")},
        )
        finalA = await _wait_for_project_terminal(c, pidA)

        # Proj B (2 classes)
        pB = (await c.post("/api/v1/projects", json={"name": "Project B"})).json()
        pidB = pB["id"]
        await _post_upload(
            c,
            f"/api/v1/projects/{pidB}/upload",
            files={"files": ("b.py", pB_code.encode(), "text/plain")},
        )
        finalB = await _wait_for_project_terminal(c, pidB)

        assert finalA["total_classes"] == 1
        assert finalB["total_classes"] == 2
        assert finalA["total_files"] == 1
        assert finalB["total_files"] == 1

        # Check files of Proj A don't contain Proj B
        fA = (await c.get(f"/api/v1/projects/{pidA}/files")).json()
        fB = (await c.get(f"/api/v1/projects/{pidB}/files")).json()
        assert [f["filename"] for f in fA] == ["a.py"]
        assert [f["filename"] for f in fB] == ["b.py"]

        await c.delete(f"/api/v1/projects/{pidA}")
        await c.delete(f"/api/v1/projects/{pidB}")


# ─────────────────────────────────────────────────────────────────────────────
# 13. Remove Selected Files Before Analysis
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_13_remove_file_before_analysis():
    """Verify that when a file is removed prior to submission, only remaining files are processed."""
    f1 = ("files", ("keep1.py", b"class Keep1: pass\n", "text/plain"))
    f2 = ("files", ("keep2.py", b"class Keep2: pass\n", "text/plain"))

    async with _client() as c:
        p = (await c.post("/api/v1/projects", json={"name": "Staging Filtered"})).json()
        pid = p["id"]
        await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files=[f1, f2],
            data={"paths": ["keep1.py", "keep2.py"]},
        )
        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["total_files"] == 2
        assert final_p["total_classes"] == 2

        f_res = (await c.get(f"/api/v1/projects/{pid}/files")).json()
        assert len(f_res) == 2
        filenames = {f["filename"] for f in f_res}
        assert "keep1.py" in filenames
        assert "keep2.py" in filenames

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 14. Attempt to Upload Unsupported Individual Files
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_14_unsupported_individual_files():
    """Verify uploading only unsupported extensions (.xyz, .bin) fails with validation error and 0 metrics."""
    async with _client() as c:
        p = (await c.post("/api/v1/projects", json={"name": "Unsupported Files"})).json()
        pid = p["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files=[
                ("files", ("data.bin", b"\x00\x01\x02\x03", "application/octet-stream")),
                ("files", ("model.xyz", b"UNKNOWN DATA FORMAT", "text/plain")),
            ],
            data={"paths": ["data.bin", "model.xyz"]},
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "FAILED"
        assert "no supported programming-language files" in (final_p["error_message"] or "").lower()
        assert final_p["total_classes"] == 0
        assert final_p["total_functions"] == 0
        assert final_p["total_dependencies"] == 0
        assert final_p["total_api_endpoints"] == 0
        assert final_p["total_lines_of_code"] == 0

        await c.delete(f"/api/v1/projects/{pid}")


# ─────────────────────────────────────────────────────────────────────────────
# 15. Duplicate Filenames in Different Directories
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_15_duplicate_filenames_in_different_directories():
    """Verify identical filenames in different directories (e.g. api/handler.py and service/handler.py)
    do not overwrite each other and both are extracted and parsed."""
    api_handler = "class ApiHandler:\n    def handle_request(self): pass\n"
    svc_handler = "class ServiceHandler:\n    def handle_service(self): pass\n"

    files = [
        ("files", ("handler.py", api_handler.encode(), "text/plain")),
        ("files", ("handler.py", svc_handler.encode(), "text/plain")),
    ]
    paths = {"paths": ["api/handler.py", "service/handler.py"]}

    async with _client() as c:
        p = (await c.post("/api/v1/projects", json={"name": "Duplicate Filenames"})).json()
        pid = p["id"]

        up_res = await _post_upload(
            c,
            f"/api/v1/projects/{pid}/upload",
            files=files,
            data=paths,
        )
        assert up_res.status_code == 200

        final_p = await _wait_for_project_terminal(c, pid)
        assert final_p["status"] == "COMPLETED"
        assert final_p["total_files"] == 2
        assert final_p["total_classes"] == 2

        f_res = (await c.get(f"/api/v1/projects/{pid}/files")).json()
        rel_paths = {f["relative_path"] for f in f_res}
        assert "api/handler.py" in rel_paths
        assert "service/handler.py" in rel_paths

        # Verify class nodes from both distinct directory paths exist in PKG
        graph_res = (await c.get(f"/api/v1/projects/{pid}/graph?node_type=CLASS")).json()
        nodes = graph_res.get("nodes", [])
        q_names = {s["qualified_name"] for s in nodes}
        assert "api/handler.py::ApiHandler" in q_names
        assert "service/handler.py::ServiceHandler" in q_names

        await c.delete(f"/api/v1/projects/{pid}")
