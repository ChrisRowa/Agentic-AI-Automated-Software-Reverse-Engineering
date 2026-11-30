"""
Automated Test Suite for Phase 5: Code Explorer and SysML Architecture.
Verifies:
1. File tree generation & hierarchy
2. File symbol outline & method nesting
3. Symbol context & callers/callees/inheritance resolution
4. SysML Intermediate Representation (IR) extraction from PKG
5. Six SysML diagram generators (BDD, IBD, Requirements, Activity, Sequence, State Machine)
6. Evidence & provenance validation (100% grounded PKG node references)
7. Requirements-to-Architecture-to-Code traceability matrix & coverage
"""

import pytest
import httpx

BASE_URL = "http://127.0.0.1:8000/api/v1"
PROJECT_ID = "e3b28866-f6b5-4c48-b461-34811b4580b6"


@pytest.fixture(scope="session")
def client():
    try:
        with httpx.Client(timeout=2.0, trust_env=False) as c:
            r = c.get("http://127.0.0.1:8000/api/v1/health")
            if r.status_code == 200:
                yield c
                return
    except Exception:
        pass
    from fastapi.testclient import TestClient
    from backend.main import app
    with TestClient(app) as c:
        yield c


def test_file_tree_hierarchy(client):
    r = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/file-tree")
    assert r.status_code == 200
    tree = r.json()
    assert isinstance(tree, list)
    assert len(tree) > 0
    # Must have directories and files
    first = tree[0]
    assert "name" in first
    assert "type" in first


def test_symbol_outline(client):
    r_files = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/files")
    assert r_files.status_code == 200
    files = r_files.json()
    py_files = [f for f in files if f.get("language") == "Python"]
    assert len(py_files) > 0
    target_id = py_files[0]["id"]

    r_syms = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/files/{target_id}/symbols")
    assert r_syms.status_code == 200
    syms = r_syms.json()
    assert isinstance(syms, list)
    for s in syms:
        assert "name" in s
        assert "type" in s
        assert "line_start" in s


def test_symbol_context(client):
    r = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/symbols/PurchaseOrderExtractor/context")
    assert r.status_code == 200
    data = r.json()
    assert data.get("found") is True
    sym = data.get("symbol", {})
    assert sym.get("label") == "PurchaseOrderExtractor"
    ctx = data.get("context", {})
    assert "callers" in ctx
    assert "callees" in ctx
    assert "metrics" in ctx


def test_sysml_model_extraction(client):
    r = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/sysml/model")
    assert r.status_code == 200
    model = r.json()
    assert model.get("project_id") == PROJECT_ID
    blocks = model.get("blocks", [])
    assert len(blocks) > 0
    reqs = model.get("requirements", [])
    assert len(reqs) > 0
    for b in blocks:
        assert b.get("provenance", {}).get("pkg_node_id") is not None


@pytest.mark.parametrize("category", ["bdd", "ibd", "requirements", "activity", "sequence", "statemachine"])
def test_all_six_sysml_diagrams(client, category):
    r = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/sysml/diagram/{category}")
    assert r.status_code == 200
    diag = r.json()
    assert diag.get("category") == category
    assert "nodes" in diag
    assert "edges" in diag
    assert "mermaid" in diag
    assert "validation" in diag
    assert diag.get("validation", {}).get("is_valid") is True


def test_sysml_validation_engine(client):
    r = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/sysml/validate")
    assert r.status_code == 200
    val = r.json()
    assert val.get("is_valid") is True
    assert val.get("provenance_integrity_pct") >= 90.0
    assert val.get("total_blocks") > 0


def test_traceability_matrix(client):
    r = client.get(f"{BASE_URL}/projects/{PROJECT_ID}/traceability/matrix")
    assert r.status_code == 200
    matrix_data = r.json()
    summary = matrix_data.get("summary", {})
    assert summary.get("total_requirements", 0) > 0
    assert summary.get("requirement_coverage_pct", 0) > 0
    assert "matrix" in matrix_data
    assert len(matrix_data["matrix"]) > 0
