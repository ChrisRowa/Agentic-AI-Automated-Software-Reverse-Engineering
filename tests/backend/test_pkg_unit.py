"""
Unit tests for Program Knowledge Graph (PKG).
Tests node types, relationships, stable IDs, traceable provenance,
call graph ambiguity tracking, cycle detection, and integrity validation.
"""
import pytest
from backend.graphs.knowledge_graph import ProgramKnowledgeGraph


def test_pkg_node_and_edge_types():
    """Verify all required node types and relationship types can be created with evidence."""
    pkg = ProgramKnowledgeGraph(project_id="test-proj-001")

    # Build synthetic repository
    manifest = {
        "files": [
            {
                "relative_path": "src/auth/service.py",
                "filename": "service.py",
                "language": "Python",
                "extension": ".py",
                "lines_of_code": 120,
            },
            {
                "relative_path": "src/models/user.py",
                "filename": "user.py",
                "language": "Python",
                "extension": ".py",
                "lines_of_code": 80,
            },
        ]
    }

    parse_results = {
        "file_results": [],
        "all_classes": [
            {
                "name": "User",
                "file": "src/models/user.py",
                "language": "Python",
                "line_start": 5,
                "line_end": 45,
                "bases": ["Base"],
                "decorators": ["dataclass"],
                "methods": [
                    {
                        "name": "get_id",
                        "line_start": 10,
                        "line_end": 15,
                        "parameters": [{"name": "self"}],
                    }
                ],
                "class_variables": ["id", "username"],
            },
            {
                "name": "AuthService",
                "file": "src/auth/service.py",
                "language": "Python",
                "line_start": 10,
                "line_end": 80,
                "bases": [],
                "methods": [
                    {
                        "name": "login",
                        "line_start": 15,
                        "line_end": 35,
                        "parameters": [{"name": "self"}, {"name": "username"}],
                        "local_calls": [{"name": "validate_credentials", "line": 20}],
                    },
                    {
                        "name": "validate_credentials",
                        "line_start": 40,
                        "line_end": 55,
                        "parameters": [{"name": "self"}, {"name": "username"}],
                        "local_calls": [],
                    },
                ],
            },
        ],
        "all_functions": [],
        "all_interfaces": [
            {
                "name": "IAuthenticator",
                "file": "src/auth/service.py",
                "language": "Python",
                "line_start": 1,
                "line_end": 8,
                "extends": [],
            }
        ],
        "all_variables": [
            {"name": "DEFAULT_TIMEOUT", "file": "src/auth/service.py", "language": "Python"}
        ],
        "all_imports": [
            {
                "file": "src/auth/service.py",
                "module": "src.models.user",
                "name": "User",
                "line": 3,
            }
        ],
        "all_calls": [],
        "all_dependencies": [
            {"name": "bcrypt", "version": "4.0.1", "ecosystem": "PyPI", "source_file": "requirements.txt"}
        ],
        "all_apis": [
            {"method": "POST", "path": "/api/v1/login", "file_path": "src/auth/service.py", "line_start": 12, "handler": "login"}
        ],
    }

    result = pkg.build_from_parse_results(manifest, parse_results)
    stats = result["stats"]

    # Verify nodes exist for all categories
    node_types = set(d.get("node_type") for _, d in pkg.graph.nodes(data=True))
    assert "PROJECT" in node_types
    assert "DIRECTORY" in node_types
    assert "FILE" in node_types
    assert "CLASS" in node_types
    assert "INTERFACE" in node_types
    assert "METHOD" in node_types
    assert "VARIABLE" in node_types
    assert "DEPENDENCY" in node_types
    assert "API" in node_types
    assert "DATABASE_ENTITY" in node_types  # User inherits from 'Base'

    # Verify relationships
    rel_types = set(d.get("relationship_type") for _, _, d in pkg.graph.edges(data=True))
    assert "CONTAINS" in rel_types
    assert "DEFINES" in rel_types
    assert "CALLS" in rel_types
    assert "IMPORTS" in rel_types
    assert "DEPENDS_ON" in rel_types

    # Verify zero dangling edges and valid integrity
    integrity = result["integrity"]
    assert integrity["is_valid"] is True
    assert integrity["dangling_edges_count"] == 0
    assert integrity["foreign_nodes_count"] == 0


def test_pkg_stable_ids_and_provenance():
    """Verify node IDs are deterministic and every edge has traceable provenance."""
    pkg1 = ProgramKnowledgeGraph(project_id="stable-p1")
    pkg2 = ProgramKnowledgeGraph(project_id="stable-p1")

    manifest = {
        "files": [
            {"relative_path": "pkg/calc.py", "filename": "calc.py", "language": "Python"}
        ]
    }
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "add", "file": "pkg/calc.py", "language": "Python", "line_start": 1, "line_end": 5}
        ],
        "all_imports": [],
        "all_calls": [],
    }

    r1 = pkg1.build_from_parse_results(manifest, parse_results)
    r2 = pkg2.build_from_parse_results(manifest, parse_results)

    # Identical node IDs
    nodes1 = set(pkg1.graph.nodes())
    nodes2 = set(pkg2.graph.nodes())
    assert nodes1 == nodes2
    assert "FILE:pkg/calc.py" in nodes1
    assert "FUNCTION:pkg/calc.py::add" in nodes1

    # Verify traceable provenance on edges
    for src, tgt, data in pkg1.graph.edges(data=True):
        assert "relationship_type" in data
        assert "evidence" in data
        assert len(data["evidence"]) >= 1
        ev = data["evidence"][0]
        assert "type" in ev
        assert "tool" in ev


def test_pkg_call_resolution_hierarchy():
    """
    Test call resolution:
    - Same-file local call -> confidence 1.0 (RESOLVED)
    - Imported call -> confidence 0.9 (RESOLVED)
    - Ambiguous call (multiple candidates) -> confidence 0.5 (AMBIGUOUS with candidate IDs)
    """
    pkg = ProgramKnowledgeGraph(project_id="call-res-p1")

    manifest = {
        "files": [
            {"relative_path": "a.py", "filename": "a.py", "language": "Python"},
            {"relative_path": "b1.py", "filename": "b1.py", "language": "Python"},
            {"relative_path": "b2.py", "filename": "b2.py", "language": "Python"},
        ]
    }

    parse_results = {
        "all_classes": [],
        "all_functions": [
            {
                "name": "caller_local",
                "file": "a.py",
                "line_start": 1,
                "line_end": 10,
                "local_calls": [{"name": "callee_local", "line": 5}],
            },
            {
                "name": "callee_local",
                "file": "a.py",
                "line_start": 12,
                "line_end": 20,
                "local_calls": [],
            },
            {
                "name": "caller_ambiguous",
                "file": "a.py",
                "line_start": 25,
                "line_end": 35,
                "local_calls": [{"name": "shared_utility", "line": 30}],
            },
            # Two different files defining shared_utility without import
            {
                "name": "shared_utility",
                "file": "b1.py",
                "line_start": 1,
                "line_end": 5,
                "local_calls": [],
            },
            {
                "name": "shared_utility",
                "file": "b2.py",
                "line_start": 1,
                "line_end": 5,
                "local_calls": [],
            },
        ],
        "all_imports": [],
        "all_calls": [],
    }

    res = pkg.build_from_parse_results(manifest, parse_results)

    # 1. Check local call
    local_edge = pkg.graph.get_edge_data("FUNCTION:a.py::caller_local", "FUNCTION:a.py::callee_local")
    assert local_edge is not None
    assert local_edge["confidence"] == 1.0
    assert local_edge["properties"]["resolution_status"] == "RESOLVED"

    # 2. Check ambiguous call
    unresolved = pkg.get_unresolved_calls()
    ambiguous_items = [u for u in unresolved if u["status"] == "AMBIGUOUS"]
    assert len(ambiguous_items) == 1
    assert ambiguous_items[0]["callee_name"] == "shared_utility"
    assert len(ambiguous_items[0]["candidates"]) == 2


def test_pkg_cycle_detection():
    """Verify strongly connected component / cycle detection in call/dependency graphs."""
    pkg = ProgramKnowledgeGraph(project_id="cycle-p1")

    # Manually add a cycle: A -> B -> C -> A
    pkg._add_node("FUNCTION:f1", "FUNCTION", "f1")
    pkg._add_node("FUNCTION:f2", "FUNCTION", "f2")
    pkg._add_node("FUNCTION:f3", "FUNCTION", "f3")

    pkg._add_edge("FUNCTION:f1", "FUNCTION:f2", "CALLS", {"type": "CALL", "tool": "test"})
    pkg._add_edge("FUNCTION:f2", "FUNCTION:f3", "CALLS", {"type": "CALL", "tool": "test"})
    pkg._add_edge("FUNCTION:f3", "FUNCTION:f1", "CALLS", {"type": "CALL", "tool": "test"})

    cycles = pkg.get_strongly_connected_components()
    assert len(cycles) == 1
    assert set(cycles[0]) == {"FUNCTION:f1", "FUNCTION:f2", "FUNCTION:f3"}

    integrity = pkg.validate_graph_integrity()
    assert integrity["cyclical_components_count"] == 1


def test_pkg_neighborhood_and_search():
    """Test neighborhood query and node search services."""
    pkg = ProgramKnowledgeGraph(project_id="query-p1")

    pkg._add_node("PROJECT:root", "PROJECT", "Root")
    pkg._add_node("FILE:main.py", "FILE", "main.py", language="Python", file_path="main.py")
    pkg._add_node("FUNCTION:main.py::entry", "FUNCTION", "entry", language="Python", file_path="main.py")
    pkg._add_node("FUNCTION:main.py::helper", "FUNCTION", "helper", language="Python", file_path="main.py")

    pkg._add_edge("PROJECT:root", "FILE:main.py", "CONTAINS", {"type": "TREE", "tool": "test"})
    pkg._add_edge("FILE:main.py", "FUNCTION:main.py::entry", "DEFINES", {"type": "AST", "tool": "test"})
    pkg._add_edge("FUNCTION:main.py::entry", "FUNCTION:main.py::helper", "CALLS", {"type": "CALL", "tool": "test"})

    # Test search
    results = pkg.search_nodes(query="help", node_type="FUNCTION")
    assert len(results) == 1
    assert results[0]["label"] == "helper"

    # Test neighborhood
    hood = pkg.get_neighborhood("FILE:main.py", depth=1)
    assert hood["root_node"] == "FILE:main.py"
    node_ids = {n["id"] for n in hood["nodes"]}
    assert "FILE:main.py" in node_ids
    assert "PROJECT:root" in node_ids
    assert "FUNCTION:main.py::entry" in node_ids
