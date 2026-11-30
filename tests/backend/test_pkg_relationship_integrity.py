"""
Comprehensive Program Knowledge Graph Relationship Integrity Test Suite.
Validates:
  Category A: Class containment (multiple methods, constructors, no methods, multiple classes, nested classes)
  Category B: Internal class resolution (instantiation, cross-file, aliases, qualified, disambiguation)
  Category C: Function & method calls (same-file, cross-file, recursive, ambiguous, unresolved)
  Category D: Dependency deduplication (no orphan nodes, internal entities never become dependencies)
  Category E: Graph integrity, traversal & project isolation
"""
import pytest
from backend.graphs.knowledge_graph import ProgramKnowledgeGraph


# ==============================================================================
# Category A: Class Containment Tests
# ==============================================================================

def test_class_multiple_methods_containment():
    """Verify class contains all its methods via both CONTAINS and DEFINES edges."""
    pkg = ProgramKnowledgeGraph(project_id="p-containment-1")
    manifest = {"files": [{"relative_path": "service.py", "language": "python"}]}
    parse_results = {
        "all_classes": [{
            "name": "OrderService",
            "file": "service.py",
            "line_start": 1,
            "line_end": 50,
            "methods": [
                {"name": "create_order", "line_start": 5, "line_end": 15, "parameters": [{"name": "item"}]},
                {"name": "cancel_order", "line_start": 16, "line_end": 25, "is_async": True},
                {"name": "_validate", "line_start": 26, "line_end": 35, "is_static": True},
            ],
            "class_variables": ["TAX_RATE", "currency"],
        }],
        "all_functions": [],
        "all_imports": [],
        "all_calls": [],
    }

    res = pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    cls_id = "CLASS:service.py::OrderService"
    assert g.has_node(cls_id)

    # Check each method has CONTAINS and DEFINES from OrderService
    for mname in ["create_order", "cancel_order", "_validate"]:
        mid = f"METHOD:service.py::OrderService.{mname}"
        assert g.has_node(mid)
        assert g.has_edge(cls_id, mid, key="CONTAINS")
        assert g.has_edge(cls_id, mid, key="DEFINES")

    # Check class variables have CONTAINS and DEFINES
    for var in ["TAX_RATE", "currency"]:
        vid = f"VARIABLE:service.py::OrderService::{var}"
        assert g.has_node(vid)
        assert g.has_edge(cls_id, vid, key="CONTAINS")
        assert g.has_edge(cls_id, vid, key="DEFINES")

    # Verify integrity report
    integrity = res["integrity"]
    assert integrity["is_valid"] is True
    assert integrity["methods_without_class_count"] == 0


def test_class_constructor_containment():
    """Verify constructors in Python, JS, and Java are detected and contained."""
    pkg = ProgramKnowledgeGraph(project_id="p-ctor-1")
    manifest = {"files": [
        {"relative_path": "user.py", "language": "python"},
        {"relative_path": "User.java", "language": "java"},
    ]}
    parse_results = {
        "all_classes": [
            {
                "name": "User",
                "file": "user.py",
                "line_start": 1,
                "line_end": 20,
                "methods": [{"name": "__init__", "line_start": 2, "line_end": 10}],
            },
            {
                "name": "JavaUser",
                "file": "User.java",
                "line_start": 1,
                "line_end": 25,
                "methods": [{"name": "JavaUser", "line_start": 3, "line_end": 12}],
            },
        ],
        "all_functions": [],
        "all_imports": [],
        "all_calls": [],
    }

    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    py_mid = "METHOD:user.py::User.__init__"
    assert g.nodes[py_mid]["properties"]["is_constructor"] is True
    assert g.has_edge("CLASS:user.py::User", py_mid, key="CONTAINS")

    java_mid = "METHOD:User.java::JavaUser.JavaUser"
    assert g.nodes[java_mid]["properties"]["is_constructor"] is True
    assert g.has_edge("CLASS:User.java::JavaUser", java_mid, key="CONTAINS")


def test_class_with_no_methods():
    """Verify class with no methods remains valid and clean without dangling edges."""
    pkg = ProgramKnowledgeGraph(project_id="p-empty-cls")
    manifest = {"files": [{"relative_path": "types.py", "language": "python"}]}
    parse_results = {
        "all_classes": [{"name": "EmptyMarker", "file": "types.py", "line_start": 1, "line_end": 5, "methods": []}],
        "all_functions": [],
        "all_imports": [],
        "all_calls": [],
    }
    res = pkg.build_from_parse_results(manifest, parse_results)
    assert pkg.graph.has_node("CLASS:types.py::EmptyMarker")
    assert res["integrity"]["is_valid"] is True
    assert res["integrity"]["dangling_edges_count"] == 0


def test_multiple_classes_one_file_no_cross_leakage():
    """Verify multiple classes in one file keep their methods strictly separate."""
    pkg = ProgramKnowledgeGraph(project_id="p-multi-cls")
    manifest = {"files": [{"relative_path": "models.py", "language": "python"}]}
    parse_results = {
        "all_classes": [
            {
                "name": "Alpha",
                "file": "models.py",
                "line_start": 1,
                "line_end": 15,
                "methods": [{"name": "alpha_method", "line_start": 3, "line_end": 10}],
            },
            {
                "name": "Beta",
                "file": "models.py",
                "line_start": 16,
                "line_end": 30,
                "methods": [{"name": "beta_method", "line_start": 18, "line_end": 25}],
            },
        ],
        "all_functions": [],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    alpha_id = "CLASS:models.py::Alpha"
    beta_id = "CLASS:models.py::Beta"
    alpha_mid = "METHOD:models.py::Alpha.alpha_method"
    beta_mid = "METHOD:models.py::Beta.beta_method"

    assert g.has_edge(alpha_id, alpha_mid, key="CONTAINS")
    assert not g.has_edge(alpha_id, beta_mid)
    assert g.has_edge(beta_id, beta_mid, key="CONTAINS")
    assert not g.has_edge(beta_id, alpha_mid)


def test_classes_separate_files_identical_method_names():
    """Verify methods with identical names in separate classes/files do not collide."""
    pkg = ProgramKnowledgeGraph(project_id="p-ident-methods")
    manifest = {"files": [
        {"relative_path": "worker_a.py", "language": "python"},
        {"relative_path": "worker_b.py", "language": "python"},
    ]}
    parse_results = {
        "all_classes": [
            {"name": "Worker", "file": "worker_a.py", "methods": [{"name": "run", "line_start": 5, "line_end": 10}]},
            {"name": "Worker", "file": "worker_b.py", "methods": [{"name": "run", "line_start": 5, "line_end": 10}]},
        ],
        "all_functions": [],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    w_a = "CLASS:worker_a.py::Worker"
    w_b = "CLASS:worker_b.py::Worker"
    m_a = "METHOD:worker_a.py::Worker.run"
    m_b = "METHOD:worker_b.py::Worker.run"

    assert g.has_edge(w_a, m_a, key="CONTAINS")
    assert not g.has_edge(w_a, m_b)
    assert g.has_edge(w_b, m_b, key="CONTAINS")
    assert not g.has_edge(w_b, m_a)


def test_nested_classes_containment():
    """Verify nested classes are linked to outer class via CONTAINS and DEFINES."""
    pkg = ProgramKnowledgeGraph(project_id="p-nested")
    manifest = {"files": [{"relative_path": "outer.py", "language": "python"}]}
    parse_results = {
        "all_classes": [
            {
                "name": "Outer",
                "file": "outer.py",
                "line_start": 1,
                "line_end": 40,
                "methods": [{"name": "outer_act", "line_start": 2, "line_end": 10}],
            },
            {
                "name": "Inner",
                "file": "outer.py",
                "line_start": 12,
                "line_end": 35,
                "methods": [{"name": "inner_act", "line_start": 15, "line_end": 25}],
            },
        ],
        "all_functions": [],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    outer_id = "CLASS:outer.py::Outer"
    inner_id = "CLASS:outer.py::Inner"

    assert g.has_edge(outer_id, inner_id, key="CONTAINS")
    assert g.has_edge(outer_id, inner_id, key="DEFINES")
    assert g.has_edge(inner_id, "METHOD:outer.py::Inner.inner_act", key="CONTAINS")


# ==============================================================================
# Category B: Internal Class Resolution & Instantiation Tests
# ==============================================================================

def test_same_file_class_instantiation():
    """Verify instantiating a class in the same file creates INSTANTIATES and CALLS edges, never DEPENDENCY."""
    pkg = ProgramKnowledgeGraph(project_id="p-inst-same")
    manifest = {"files": [{"relative_path": "app.py", "language": "python"}]}
    parse_results = {
        "all_classes": [
            {
                "name": "Config",
                "file": "app.py",
                "line_start": 1,
                "line_end": 10,
                "methods": [{"name": "__init__", "line_start": 2, "line_end": 6}],
            }
        ],
        "all_functions": [
            {
                "name": "load_settings",
                "file": "app.py",
                "line_start": 12,
                "line_end": 18,
                "local_calls": [{"name": "Config", "line": 14}],
            }
        ],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:app.py::load_settings"
    cls_target = "CLASS:app.py::Config"
    ctor_target = "METHOD:app.py::Config.__init__"

    # INSTANTIATES edge directly to CLASS
    assert g.has_edge(caller, cls_target, key="INSTANTIATES")

    # CALLS edge to constructor method
    assert g.has_edge(caller, ctor_target, key="CALLS")
    edge_data = g[caller][ctor_target]["CALLS"]
    assert edge_data["properties"]["is_instantiation"] is True
    assert edge_data["properties"]["target_class_id"] == cls_target

    # Zero dependency nodes created for Config
    dep_nodes = [n for n, d in g.nodes(data=True) if d.get("node_type") == "DEPENDENCY"]
    assert len(dep_nodes) == 0


def test_cross_file_class_instantiation_with_import():
    """Verify instantiating an imported class resolves to target CLASS without creating DEPENDENCY."""
    pkg = ProgramKnowledgeGraph(project_id="p-inst-cross")
    manifest = {"files": [
        {"relative_path": "models/user.py", "language": "python"},
        {"relative_path": "services/auth.py", "language": "python"},
    ]}
    parse_results = {
        "all_classes": [
            {
                "name": "User",
                "file": "models/user.py",
                "line_start": 1,
                "line_end": 15,
                "methods": [{"name": "__init__", "line_start": 2, "line_end": 8}],
            }
        ],
        "all_functions": [
            {
                "name": "login",
                "file": "services/auth.py",
                "line_start": 5,
                "line_end": 12,
                "local_calls": [{"name": "User", "line": 8}],
            }
        ],
        "import_analysis": {
            "imports": [
                {
                    "source_file": "services/auth.py",
                    "imported_module": "models.user",
                    "imported_symbol": "User",
                    "resolved_target": "models/user.py",
                    "dependency_category": "INTERNAL",
                    "line_number": 1,
                }
            ]
        },
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:services/auth.py::login"
    cls_target = "CLASS:models/user.py::User"
    ctor_target = "METHOD:models/user.py::User.__init__"

    assert g.has_edge(caller, cls_target, key="INSTANTIATES")
    assert g.has_edge(caller, ctor_target, key="CALLS")

    # Verify no DEPENDENCY node was created for User
    assert not g.has_node("DEPENDENCY:User")
    assert not g.has_node("DEPENDENCY:external::User")


def test_aliased_class_import_instantiation():
    """Verify imported class with alias resolves to canonical class entity."""
    pkg = ProgramKnowledgeGraph(project_id="p-alias-cls")
    manifest = {"files": [
        {"relative_path": "db/client.py", "language": "python"},
        {"relative_path": "main.py", "language": "python"},
    ]}
    parse_results = {
        "all_classes": [
            {"name": "PostgresClient", "file": "db/client.py", "methods": [{"name": "__init__", "line_start": 2, "line_end": 5}]},
        ],
        "all_functions": [
            {"name": "init_db", "file": "main.py", "local_calls": [{"name": "DBClient", "line": 4}]},
        ],
        "import_analysis": {
            "imports": [
                {
                    "source_file": "main.py",
                    "imported_module": "db.client",
                    "imported_symbol": "PostgresClient",
                    "alias": "DBClient",
                    "resolved_target": "db/client.py",
                    "dependency_category": "INTERNAL",
                    "line_number": 1,
                }
            ]
        },
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:main.py::init_db"
    cls_target = "CLASS:db/client.py::PostgresClient"
    assert g.has_edge(caller, cls_target, key="INSTANTIATES")


def test_qualified_class_method_call():
    """Verify ClassName.method invocation resolves directly to that class's method."""
    pkg = ProgramKnowledgeGraph(project_id="p-qual-method")
    manifest = {"files": [
        {"relative_path": "math_utils.py", "language": "python"},
        {"relative_path": "solver.py", "language": "python"},
    ]}
    parse_results = {
        "all_classes": [
            {"name": "MathUtils", "file": "math_utils.py", "methods": [{"name": "square", "line_start": 3, "line_end": 6}]},
        ],
        "all_functions": [
            {"name": "solve", "file": "solver.py", "local_calls": [{"name": "MathUtils.square", "line": 4}]},
        ],
        "import_analysis": {
            "imports": [
                {
                    "source_file": "solver.py",
                    "imported_module": "math_utils",
                    "imported_symbol": "MathUtils",
                    "resolved_target": "math_utils.py",
                    "dependency_category": "INTERNAL",
                    "line_number": 1,
                }
            ]
        },
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:solver.py::solve"
    target_mid = "METHOD:math_utils.py::MathUtils.square"
    assert g.has_edge(caller, target_mid, key="CALLS")
    assert g[caller][target_mid]["CALLS"]["properties"]["resolution_reason"] == "QUALIFIED_CLASS_METHOD_MATCH"


def test_same_class_name_different_modules_disambiguation():
    """Verify classes with same name in different modules resolve to the imported one."""
    pkg = ProgramKnowledgeGraph(project_id="p-disambig")
    manifest = {"files": [
        {"relative_path": "api/v1/user.py", "language": "python"},
        {"relative_path": "api/v2/user.py", "language": "python"},
        {"relative_path": "consumer.py", "language": "python"},
    ]}
    parse_results = {
        "all_classes": [
            {"name": "User", "file": "api/v1/user.py", "methods": [{"name": "__init__", "line_start": 2, "line_end": 5}]},
            {"name": "User", "file": "api/v2/user.py", "methods": [{"name": "__init__", "line_start": 2, "line_end": 5}]},
        ],
        "all_functions": [
            {"name": "get_v2_user", "file": "consumer.py", "local_calls": [{"name": "User", "line": 5}]},
        ],
        "import_analysis": {
            "imports": [
                {
                    "source_file": "consumer.py",
                    "imported_module": "api.v2.user",
                    "imported_symbol": "User",
                    "resolved_target": "api/v2/user.py",
                    "dependency_category": "INTERNAL",
                    "line_number": 1,
                }
            ]
        },
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:consumer.py::get_v2_user"
    v2_target = "CLASS:api/v2/user.py::User"
    v1_target = "CLASS:api/v1/user.py::User"

    assert g.has_edge(caller, v2_target, key="INSTANTIATES")
    assert not g.has_edge(caller, v1_target)


# ==============================================================================
# Category C: Function and Method Calls Tests
# ==============================================================================

def test_same_file_function_call():
    """Verify local function calls resolve with SAME_FILE_MATCH and confidence 1.0."""
    pkg = ProgramKnowledgeGraph(project_id="p-local-calls")
    manifest = {"files": [{"relative_path": "helpers.py", "language": "python"}]}
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "caller_fn", "file": "helpers.py", "line_start": 1, "line_end": 5, "local_calls": [{"name": "callee_fn", "line": 3}]},
            {"name": "callee_fn", "file": "helpers.py", "line_start": 6, "line_end": 10, "local_calls": []},
        ],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:helpers.py::caller_fn"
    callee = "FUNCTION:helpers.py::callee_fn"

    assert g.has_edge(caller, callee, key="CALLS")
    edge = g[caller][callee]["CALLS"]
    assert edge["confidence"] == 1.0
    assert edge["properties"]["resolution_reason"] == "SAME_FILE_MATCH"


def test_recursive_function_call():
    """Verify recursive function call creates a self-loop with is_recursive=True."""
    pkg = ProgramKnowledgeGraph(project_id="p-recursive")
    manifest = {"files": [{"relative_path": "factorial.py", "language": "python"}]}
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "fact", "file": "factorial.py", "line_start": 1, "line_end": 6, "local_calls": [{"name": "fact", "line": 4}]},
        ],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    fn_id = "FUNCTION:factorial.py::fact"
    assert g.has_edge(fn_id, fn_id, key="CALLS")
    assert g[fn_id][fn_id]["CALLS"]["properties"]["is_recursive"] is True


def test_ambiguous_calls_preserved():
    """Verify calls matching multiple candidates project-wide are marked AMBIGUOUS with confidence 0.5."""
    pkg = ProgramKnowledgeGraph(project_id="p-ambig")
    manifest = {"files": [
        {"relative_path": "mod1.py", "language": "python"},
        {"relative_path": "mod2.py", "language": "python"},
        {"relative_path": "caller.py", "language": "python"},
    ]}
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "process_data", "file": "mod1.py"},
            {"name": "process_data", "file": "mod2.py"},
            {"name": "invoke", "file": "caller.py", "local_calls": [{"name": "process_data", "line": 4}]},
        ],
        "all_imports": [],
        "all_calls": [],
    }
    res = pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:caller.py::invoke"
    cand1 = "FUNCTION:mod1.py::process_data"
    cand2 = "FUNCTION:mod2.py::process_data"

    assert g.has_edge(caller, cand1, key="CALLS")
    assert g.has_edge(caller, cand2, key="CALLS")
    assert g[caller][cand1]["CALLS"]["properties"]["resolution_status"] == "AMBIGUOUS"
    assert g[caller][cand2]["CALLS"]["properties"]["resolution_status"] == "AMBIGUOUS"
    assert len(pkg.unresolved_calls) == 1


def test_unresolved_call_tracking():
    """Verify call to unknown symbol creates single DEPENDENCY:external node and is tracked in unresolved_calls."""
    pkg = ProgramKnowledgeGraph(project_id="p-unres")
    manifest = {"files": [{"relative_path": "caller.py", "language": "python"}]}
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "test_call", "file": "caller.py", "local_calls": [{"name": "some_ghost_service", "line": 3}]},
        ],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:caller.py::test_call"
    ext_id = "DEPENDENCY:external::some_ghost_service"

    assert g.has_node(ext_id)
    assert g.has_edge(caller, ext_id, key="CALLS")
    assert g.degree(ext_id) >= 1  # Not orphan!
    assert len(pkg.unresolved_calls) == 1


# ==============================================================================
# Category D: Dependency Node Deduplication & No Orphans Tests
# ==============================================================================

def test_no_orphan_duplicate_dependency_nodes():
    """Verify no degree-0 compat_ext_id shadow dependency nodes exist."""
    pkg = ProgramKnowledgeGraph(project_id="p-no-orphans")
    manifest = {"files": [{"relative_path": "logger_call.py", "language": "python"}]}
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "do_log", "file": "logger_call.py", "local_calls": [{"name": "logger.info", "line": 5}]},
        ],
        "all_imports": [],
        "all_calls": [],
    }
    res = pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    # Verify no orphan nodes with degree 0 among dependencies
    for n, d in g.nodes(data=True):
        if d.get("node_type") == "DEPENDENCY":
            assert g.degree(n) > 0, f"Found orphan dependency node {n}"

    assert not g.has_node("DEPENDENCY:external::info")  # Old bug produced this orphan
    assert res["integrity"]["is_valid"] is True


def test_duplicate_edges_prevented_and_evidence_appended():
    """Verify repeated calls between the same pair append evidence rather than duplicating edge."""
    pkg = ProgramKnowledgeGraph(project_id="p-dedup-edges")
    manifest = {"files": [{"relative_path": "repeat.py", "language": "python"}]}
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {
                "name": "master",
                "file": "repeat.py",
                "line_start": 1,
                "line_end": 10,
                "local_calls": [
                    {"name": "worker", "line": 3},
                    {"name": "worker", "line": 5},
                ],
            },
            {"name": "worker", "file": "repeat.py", "line_start": 12, "line_end": 20, "local_calls": []},
        ],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)
    g = pkg.graph

    caller = "FUNCTION:repeat.py::master"
    callee = "FUNCTION:repeat.py::worker"

    # Only 1 CALLS edge exists between caller and callee
    calls_edges = [k for k in g[caller][callee] if k == "CALLS"]
    assert len(calls_edges) == 1

    # But evidence contains both call occurrences
    evidence = g[caller][callee]["CALLS"]["evidence"]
    assert len(evidence) == 2


# ==============================================================================
# Category E: Graph Integrity, Traversal & Project Isolation Tests
# ==============================================================================

def test_graph_integrity_diagnostics():
    """Verify validate_graph_integrity reports zero dangling edges and accurate statistics."""
    pkg = ProgramKnowledgeGraph(project_id="p-integ")
    manifest = {"files": [{"relative_path": "sample.py", "language": "python"}]}
    parse_results = {
        "all_classes": [{"name": "Greeter", "file": "sample.py", "methods": [{"name": "greet", "line_start": 2, "line_end": 5}]}],
        "all_functions": [{"name": "main", "file": "sample.py", "local_calls": [{"name": "Greeter", "line": 8}]}],
        "all_imports": [],
        "all_calls": [],
    }
    res = pkg.build_from_parse_results(manifest, parse_results)
    integ = res["integrity"]

    assert integ["is_valid"] is True
    assert integ["dangling_edges_count"] == 0
    assert integ["foreign_nodes_count"] == 0
    assert integ["methods_without_class_count"] == 0
    assert integ["total_nodes"] == pkg.graph.number_of_nodes()
    assert integ["total_edges"] == pkg.graph.number_of_edges()


def test_project_isolation():
    """Verify graphs for two different projects remain strictly isolated."""
    pkg1 = ProgramKnowledgeGraph(project_id="proj-alpha")
    pkg2 = ProgramKnowledgeGraph(project_id="proj-beta")

    manifest = {"files": [{"relative_path": "main.py", "language": "python"}]}
    parse_results = {
        "all_classes": [{"name": "CommonClass", "file": "main.py", "methods": []}],
        "all_functions": [{"name": "common_fn", "file": "main.py", "local_calls": []}],
        "all_imports": [],
        "all_calls": [],
    }

    pkg1.build_from_parse_results(manifest, parse_results)
    pkg2.build_from_parse_results(manifest, parse_results)

    # Node project attribution
    for _, d in pkg1.graph.nodes(data=True):
        assert d.get("project_id") == "proj-alpha"

    for _, d in pkg2.graph.nodes(data=True):
        assert d.get("project_id") == "proj-beta"

    # Integrity check detects no foreign nodes
    assert pkg1.validate_graph_integrity()["foreign_nodes_count"] == 0
    assert pkg2.validate_graph_integrity()["foreign_nodes_count"] == 0


def test_graph_traversal_and_neighborhood():
    """Verify find_paths, get_neighborhood, and compute_pagerank work correctly on MultiDiGraph."""
    pkg = ProgramKnowledgeGraph(project_id="p-traversal")
    manifest = {"files": [{"relative_path": "flow.py", "language": "python"}]}
    parse_results = {
        "all_classes": [],
        "all_functions": [
            {"name": "step1", "file": "flow.py", "local_calls": [{"name": "step2", "line": 2}]},
            {"name": "step2", "file": "flow.py", "local_calls": [{"name": "step3", "line": 5}]},
            {"name": "step3", "file": "flow.py", "local_calls": []},
        ],
        "all_imports": [],
        "all_calls": [],
    }
    pkg.build_from_parse_results(manifest, parse_results)

    s1 = "FUNCTION:flow.py::step1"
    s3 = "FUNCTION:flow.py::step3"

    paths = pkg.find_paths(s1, s3)
    assert len(paths) == 1
    assert paths[0] == [s1, "FUNCTION:flow.py::step2", s3]

    hood = pkg.get_neighborhood(s1, depth=2)
    assert hood["root_node"] == s1
    assert len(hood["nodes"]) >= 3

    pr = pkg.compute_pagerank()
    assert s3 in pr
    assert pr[s3] > pr[s1]  # s3 receives incoming flow
