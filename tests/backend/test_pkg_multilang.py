"""
Multi-Language Integration Tests for Program Knowledge Graph (PKG).
Verifies parsing and graph representation across all 8 supported languages:
Python, JavaScript, TypeScript, C, C++, Java, Ada, and VHDL.
Uses real fixtures from tests/fixtures/multilang/.
"""
import pytest
from pathlib import Path
from backend.parsers.dispatcher import parse_repository
from backend.graphs.knowledge_graph import ProgramKnowledgeGraph


@pytest.fixture
def multilang_fixtures_path():
    path = Path("tests/fixtures/multilang")
    assert path.exists(), "tests/fixtures/multilang directory must exist"
    return path


def test_pkg_all_eight_languages(multilang_fixtures_path):
    """
    Parse all 8 language fixtures and verify that ProgramKnowledgeGraph
    constructs genuine nodes and edges with language attribution for each.
    """
    # 1. Prepare file records
    file_records = [
        {"relative_path": "sample.py", "filename": "sample.py", "language": "Python"},
        {"relative_path": "sample.js", "filename": "sample.js", "language": "JavaScript"},
        {"relative_path": "sample.ts", "filename": "sample.ts", "language": "TypeScript"},
        {"relative_path": "sample.c", "filename": "sample.c", "language": "C"},
        {"relative_path": "sample.cpp", "filename": "sample.cpp", "language": "C++"},
        {"relative_path": "Sample.java", "filename": "Sample.java", "language": "Java"},
        {"relative_path": "sample.adb", "filename": "sample.adb", "language": "Ada"},
        {"relative_path": "sample.vhd", "filename": "sample.vhd", "language": "VHDL"},
    ]

    manifest = {
        "files": file_records,
        "total_files": len(file_records),
    }

    # 2. Parse repository
    parse_results = parse_repository(
        extraction_path=str(multilang_fixtures_path),
        file_records=file_records,
    )

    stats = parse_results.get("stats", {})
    assert stats.get("parsed_files") == 8, f"Expected 8 parsed files, got {stats.get('parsed_files')}"
    assert stats.get("total_classes") >= 5
    assert stats.get("total_functions") >= 8
    assert stats.get("total_imports") >= 6

    # 3. Build PKG
    pkg = ProgramKnowledgeGraph(project_id="multilang-pkg-test")
    graph_res = pkg.build_from_parse_results(manifest, parse_results)

    graph = pkg.graph
    g_stats = graph_res["stats"]

    # 4. Verify entities across all 8 languages exist in graph
    languages_in_graph = set()
    for _, data in graph.nodes(data=True):
        lang = data.get("language")
        if lang:
            languages_in_graph.add(lang)

    # Core language checks
    assert "Python" in languages_in_graph
    assert "JavaScript" in languages_in_graph
    assert "TypeScript" in languages_in_graph
    assert "C" in languages_in_graph
    assert "C++" in languages_in_graph
    assert "Java" in languages_in_graph
    assert "Ada" in languages_in_graph
    assert "VHDL" in languages_in_graph

    # 5. Language-specific node & relationship verification
    # Python
    py_fn = graph.nodes.get("FUNCTION:sample.py::calculate_stats") or \
            graph.nodes.get("FUNCTION:sample.py::main") or \
            [n for n, d in graph.nodes(data=True) if d.get("file_path") == "sample.py"]
    assert py_fn, "Python function nodes must exist in PKG"

    # TypeScript - Interface
    ts_ifaces = [n for n, d in graph.nodes(data=True) if d.get("node_type") == "INTERFACE" and d.get("language") == "TypeScript"]
    assert len(ts_ifaces) >= 1, "TypeScript interface node must exist in PKG"

    # Java - Package and Class
    java_classes = [n for n, d in graph.nodes(data=True) if d.get("node_type") == "CLASS" and d.get("language") == "Java"]
    assert len(java_classes) >= 1, "Java class node must exist in PKG"

    # C / C++ - Struct / Functions
    c_fns = [n for n, d in graph.nodes(data=True) if d.get("node_type") in ("FUNCTION", "METHOD") and d.get("language") in ("C", "C++")]
    assert len(c_fns) >= 2, "C and C++ functions must exist in PKG"

    # Ada - Packages / Subprograms
    ada_nodes = [n for n, d in graph.nodes(data=True) if d.get("language") == "Ada"]
    assert len(ada_nodes) >= 2, "Ada packages/subprograms must exist in PKG"

    # VHDL - Entity & Process
    vhdl_nodes = [n for n, d in graph.nodes(data=True) if d.get("language") == "VHDL"]
    assert len(vhdl_nodes) >= 2, "VHDL entity/architecture/process must exist in PKG"

    # 6. Verify Graph Integrity
    integrity = graph_res["integrity"]
    assert integrity["is_valid"] is True
    assert integrity["dangling_edges_count"] == 0
    assert integrity["foreign_nodes_count"] == 0
    assert integrity["total_nodes"] >= 20
    assert integrity["total_edges"] >= 15
