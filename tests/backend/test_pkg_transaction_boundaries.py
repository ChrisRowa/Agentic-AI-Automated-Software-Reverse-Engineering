import pytest
import uuid
from sqlalchemy import select, func, delete

from backend.core.database import init_db
from backend.models.database import (
    Project,
    GraphNode,
    GraphEdge,
    Symbol,
    AnalysisStatus,
    AnalysisError,
)
from backend.analysis.pipeline import (
    _persist_graph,
    _persist_symbols,
    _record_error,
    update_project_status,
)
from backend.graphs.knowledge_graph import ProgramKnowledgeGraph


@pytest.fixture(autouse=True, scope="module")
async def _ensure_db():
    await init_db()


@pytest.fixture
async def tx_project():
    from backend.core import database as db_mod
    proj_id = str(uuid.uuid4())
    async with db_mod.AsyncSessionLocal() as db:
        proj = Project(
            id=proj_id,
            name=f"test-tx-{proj_id[:8]}",
            status=AnalysisStatus.COMPLETED,
        )
        db.add(proj)
        await db.commit()

    yield proj_id

    async with db_mod.AsyncSessionLocal() as db:
        await db.execute(delete(AnalysisError).where(AnalysisError.project_id == proj_id))
        await db.execute(delete(GraphEdge).where(GraphEdge.project_id == proj_id))
        await db.execute(delete(GraphNode).where(GraphNode.project_id == proj_id))
        await db.execute(delete(Symbol).where(Symbol.project_id == proj_id))
        await db.execute(delete(Project).where(Project.id == proj_id))
        await db.commit()


@pytest.mark.asyncio
async def test_scenario_1_successful_graph_persistence(tx_project):
    """Scenario 1: Successful graph persistence commits cleanly."""
    from backend.core import database as db_mod
    proj_id = tx_project

    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    manifest = {"files": [{"relative_path": "a.py", "filename": "a.py", "language": "Python"}]}
    parse_results = {
        "all_functions": [{"name": "func_a", "file": "a.py", "line_start": 1, "line_end": 5, "local_calls": []}],
        "all_classes": [],
        "all_calls": [],
        "all_imports": [],
        "all_dependencies": [],
        "all_variables": [],
    }
    graph_res = pkg.build_from_parse_results(manifest, parse_results)

    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_res["graph_data"])

    async with db_mod.AsyncSessionLocal() as db:
        n_count = (await db.execute(select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id))).scalar()
        e_count = (await db.execute(select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_id))).scalar()

    assert n_count >= 2  # FILE + FUNCTION
    assert e_count >= 1  # DEFINES / CONTAINS


@pytest.mark.asyncio
async def test_scenario_2_failure_during_node_insertion(tx_project):
    """Scenario 2: Failure during node insertion rolls back nested savepoint without leaving partial nodes."""
    from backend.core import database as db_mod
    proj_id = tx_project

    # First, commit an initial baseline graph
    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    manifest = {"files": [{"relative_path": "a.py", "filename": "a.py", "language": "Python"}]}
    parse_results = {
        "all_functions": [{"name": "baseline_fn", "file": "a.py", "line_start": 1, "line_end": 5, "local_calls": []}],
        "all_classes": [],
        "all_calls": [],
        "all_imports": [],
        "all_dependencies": [],
        "all_variables": [],
    }
    graph_res = pkg.build_from_parse_results(manifest, parse_results)
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_res["graph_data"])

    async with db_mod.AsyncSessionLocal() as db:
        baseline_nodes = (await db.execute(select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id))).scalar()
    assert baseline_nodes > 0

    # Simulate node failure with bad node payload
    corrupted_data = {
        "nodes": [
            {"id": None, "node_type": "FILE", "label": None}  # Violates nullable=False on label
        ],
        "edges": []
    }

    with pytest.raises(Exception):
        async with db_mod.AsyncSessionLocal() as db:
            await _persist_graph(db, proj_id, corrupted_data)

    # Verify baseline nodes remain intact
    async with db_mod.AsyncSessionLocal() as db:
        surviving = (await db.execute(select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id))).scalar()
    assert surviving == baseline_nodes


@pytest.mark.asyncio
async def test_scenario_3_failure_during_edge_insertion(tx_project):
    """Scenario 3: Failure during edge insertion rolls back the entire savepoint."""
    from backend.core import database as db_mod
    proj_id = tx_project

    # Commit baseline
    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    manifest = {"files": [{"relative_path": "a.py", "filename": "a.py", "language": "Python"}]}
    parse_results = {
        "all_functions": [{"name": "baseline_fn", "file": "a.py", "line_start": 1, "line_end": 5, "local_calls": []}],
        "all_classes": [],
        "all_calls": [],
        "all_imports": [],
        "all_dependencies": [],
        "all_variables": [],
    }
    graph_res = pkg.build_from_parse_results(manifest, parse_results)
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_res["graph_data"])

    async with db_mod.AsyncSessionLocal() as db:
        baseline_edges = (await db.execute(select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_id))).scalar()
    assert baseline_edges > 0

    # Corrupt edge collection
    bad_data = {
        "nodes": [{"id": "N1", "node_type": "FILE", "label": "test.py"}],
        "edges": None  # Causes TypeError when iterating
    }

    with pytest.raises(Exception):
        async with db_mod.AsyncSessionLocal() as db:
            await _persist_graph(db, proj_id, bad_data)

    async with db_mod.AsyncSessionLocal() as db:
        surviving_edges = (await db.execute(select(func.count(GraphEdge.id)).where(GraphEdge.project_id == proj_id))).scalar()
    assert surviving_edges == baseline_edges


@pytest.mark.asyncio
async def test_scenario_4_failure_after_graph_persistence_staged_atomicity(tx_project):
    """
    Scenario 4: Staged Atomicity Verification.
    If graph persistence succeeds, but a downstream pipeline stage fails:
    - The graph remains committed (staged progress preserved).
    - Session rollback prevents dirty uncommitted state.
    - Project status transitions to FAILED and error is recorded.
    """
    from backend.core import database as db_mod
    proj_id = tx_project

    # Stage 1: Graph persistence succeeds
    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    manifest = {"files": [{"relative_path": "a.py", "filename": "a.py", "language": "Python"}]}
    parse_results = {
        "all_functions": [{"name": "calc", "file": "a.py", "line_start": 1, "line_end": 5, "local_calls": []}],
        "all_classes": [],
        "all_calls": [],
        "all_imports": [],
        "all_dependencies": [],
        "all_variables": [],
    }
    graph_res = pkg.build_from_parse_results(manifest, parse_results)
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_res["graph_data"])

    # Simulate downstream failure during indexing or agent analysis
    async with db_mod.AsyncSessionLocal() as db:
        try:
            # Dirty state that fails
            proj = await db.get(Project, proj_id)
            proj.status = AnalysisStatus.AGENT_ANALYSIS
            # Deliberate failure before commit
            raise RuntimeError("Simulated failure in downstream indexing stage")
        except Exception as exc:
            await db.rollback()
            await _record_error(db, proj_id, "indexing", str(exc), severity="ERROR")
            await update_project_status(db, proj_id, AnalysisStatus.FAILED, 0.0, error_message=str(exc))

    # Verify: Graph persisted in stage 1 is intact, project is FAILED, and error is recorded
    async with db_mod.AsyncSessionLocal() as db:
        nodes = (await db.execute(select(func.count(GraphNode.id)).where(GraphNode.project_id == proj_id))).scalar()
        errors = (await db.execute(select(func.count(AnalysisError.id)).where(AnalysisError.project_id == proj_id))).scalar()
        proj = await db.get(Project, proj_id)

    assert nodes > 0, "Staged graph was wiped by downstream stage failure!"
    assert errors == 1, "Error was not recorded following downstream failure!"
    assert proj.status == AnalysisStatus.FAILED


@pytest.mark.asyncio
async def test_scenario_5_failure_during_symbol_persistence(tx_project):
    """Scenario 5: Failure during symbol persistence rolls back cleanly."""
    from backend.core import database as db_mod
    proj_id = tx_project

    # Initial valid symbols
    async with db_mod.AsyncSessionLocal() as db:
        sym = Symbol(
            project_id=proj_id,
            name="initial_symbol",
            qualified_name="a.py::initial_symbol",
            symbol_type="FUNCTION",
        )
        db.add(sym)
        await db.commit()

    async with db_mod.AsyncSessionLocal() as db:
        sym_count_before = (await db.execute(select(func.count(Symbol.id)).where(Symbol.project_id == proj_id))).scalar()
    assert sym_count_before == 1

    # Corrupted symbol batch
    with pytest.raises(Exception):
        async with db_mod.AsyncSessionLocal() as db:
            # Passing bad parse results that trigger error during iteration
            await _persist_symbols(db, proj_id, {"all_classes": None}, {})

    async with db_mod.AsyncSessionLocal() as db:
        sym_count_after = (await db.execute(select(func.count(Symbol.id)).where(Symbol.project_id == proj_id))).scalar()
    assert sym_count_after == sym_count_before


@pytest.mark.asyncio
async def test_scenario_6_error_logging_after_rollback(tx_project):
    """Scenario 6: _record_error executes successfully even after an active rollback."""
    from backend.core import database as db_mod
    proj_id = tx_project

    async with db_mod.AsyncSessionLocal() as db:
        # Trigger explicit rollback
        await db.rollback()

        # Record error
        await _record_error(
            db, proj_id,
            component="test_component",
            message="Error logged after rollback",
            severity="WARNING"
        )

    async with db_mod.AsyncSessionLocal() as db:
        err = (await db.execute(select(AnalysisError).where(AnalysisError.project_id == proj_id))).scalar_one_or_none()

    assert err is not None
    assert err.component == "test_component"
    assert err.severity == "WARNING"
