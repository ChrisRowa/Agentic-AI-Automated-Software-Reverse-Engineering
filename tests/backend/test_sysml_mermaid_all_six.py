"""
Automated Test Suite for All Six SysML-Inspired Mermaid Diagram Generators.
Mandatory Verification: Every generated diagram is validated through the official
headless Mermaid parser via scripts/validate_mermaid.mjs.
Zero hardcoding, 100% evidence-grounded.
"""

import pytest
import pytest_asyncio
import uuid
import os
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import AsyncSessionLocal
from backend.models.database import Project, GraphNode, GraphEdge, Symbol, RepositoryFile, NodeType, RelationshipType
from backend.sysml.generator import generate_sysml_diagram
from backend.sysml.validator import validate_mermaid_syntax


@pytest_asyncio.fixture
async def db_session():
    async with AsyncSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def sample_project_with_classes_and_calls(db_session: AsyncSession):
    """Fixture with multiple classes, attributes, methods, inheritance, and calls."""
    pid = str(uuid.uuid4())
    proj = Project(
        id=pid,
        name="SysML_Test_Project",
        status="COMPLETED",
        total_files=2,
        total_classes=2,
        total_functions=3,
    )
    db_session.add(proj)

    # 1. Class Nodes
    cls_student = GraphNode(
        id=str(uuid.uuid4()),
        project_id=pid,
        node_type=NodeType.CLASS,
        label="Student",
        file_path="models/student.py",
        line_start=1,
        line_end=25,
    )
    cls_db = GraphNode(
        id=str(uuid.uuid4()),
        project_id=pid,
        node_type=NodeType.CLASS,
        label="DatabaseConnector",
        file_path="database/connection.py",
        line_start=1,
        line_end=30,
    )
    # 2. Methods
    m_init = GraphNode(
        id=str(uuid.uuid4()),
        project_id=pid,
        node_type=NodeType.METHOD,
        label="__init__",
        file_path="models/student.py",
        line_start=3,
        line_end=6,
    )
    m_save = GraphNode(
        id=str(uuid.uuid4()),
        project_id=pid,
        node_type=NodeType.METHOD,
        label="save_record",
        file_path="models/student.py",
        line_start=8,
        line_end=15,
    )
    m_connect = GraphNode(
        id=str(uuid.uuid4()),
        project_id=pid,
        node_type=NodeType.METHOD,
        label="connect_db",
        file_path="database/connection.py",
        line_start=5,
        line_end=12,
    )
    # 3. File node
    f_main = GraphNode(
        id=str(uuid.uuid4()),
        project_id=pid,
        node_type=NodeType.FILE,
        label="main.py",
        file_path="main.py",
        line_start=1,
        line_end=40,
    )
    fn_main = GraphNode(
        id=str(uuid.uuid4()),
        project_id=pid,
        node_type=NodeType.FUNCTION,
        label="execute_pipeline",
        file_path="main.py",
        line_start=10,
        line_end=35,
    )

    db_session.add_all([cls_student, cls_db, m_init, m_save, m_connect, f_main, fn_main])
    await db_session.flush()

    # Edges: DEFINES
    e1 = GraphEdge(
        id=str(uuid.uuid4()), project_id=pid, source_id=cls_student.id, target_id=m_init.id,
        relationship_type=RelationshipType.DEFINES, confidence=1.0
    )
    e2 = GraphEdge(
        id=str(uuid.uuid4()), project_id=pid, source_id=cls_student.id, target_id=m_save.id,
        relationship_type=RelationshipType.DEFINES, confidence=1.0
    )
    e3 = GraphEdge(
        id=str(uuid.uuid4()), project_id=pid, source_id=cls_db.id, target_id=m_connect.id,
        relationship_type=RelationshipType.DEFINES, confidence=1.0
    )
    # Edge: save_record calls connect_db
    e4 = GraphEdge(
        id=str(uuid.uuid4()), project_id=pid, source_id=m_save.id, target_id=m_connect.id,
        relationship_type=RelationshipType.CALLS, confidence=0.95
    )
    # Edge: execute_pipeline instantiates Student
    e5 = GraphEdge(
        id=str(uuid.uuid4()), project_id=pid, source_id=fn_main.id, target_id=cls_student.id,
        relationship_type=RelationshipType.INSTANTIATES, confidence=0.95
    )
    # Edge: execute_pipeline calls save_record
    e6 = GraphEdge(
        id=str(uuid.uuid4()), project_id=pid, source_id=fn_main.id, target_id=m_save.id,
        relationship_type=RelationshipType.CALLS, confidence=0.9
    )

    db_session.add_all([e1, e2, e3, e4, e5, e6])
    await db_session.commit()

    return pid


@pytest.mark.asyncio
async def test_bdd_mermaid_validity(db_session: AsyncSession, sample_project_with_classes_and_calls: str):
    """Test 1: BDD generates valid Mermaid classDiagram with classes and connectors."""
    pid = sample_project_with_classes_and_calls
    diag = await generate_sysml_diagram(db_session, pid, "bdd")

    assert diag["category"] == "bdd"
    mermaid_code = diag["mermaid"]
    assert "classDiagram" in mermaid_code
    assert "Student" in mermaid_code
    assert "DatabaseConnector" in mermaid_code
    assert "-->" in mermaid_code

    # Real parser validation
    val = validate_mermaid_syntax(mermaid_code)
    assert val["valid"] is True, f"Mermaid BDD syntax failed: {val.get('error')}"


@pytest.mark.asyncio
async def test_ibd_mermaid_validity(db_session: AsyncSession, sample_project_with_classes_and_calls: str):
    """Test 2: IBD generates valid Mermaid flowchart TD with composite blocks."""
    pid = sample_project_with_classes_and_calls
    diag = await generate_sysml_diagram(db_session, pid, "ibd")

    assert diag["category"] == "ibd"
    mermaid_code = diag["mermaid"]
    assert "flowchart TD" in mermaid_code
    assert "subgraph" in mermaid_code

    # Real parser validation
    val = validate_mermaid_syntax(mermaid_code)
    assert val["valid"] is True, f"Mermaid IBD syntax failed: {val.get('error')}"


@pytest.mark.asyncio
async def test_requirements_mermaid_validity_insufficient_data(db_session: AsyncSession, sample_project_with_classes_and_calls: str):
    """Test 3: Requirements diagram handles absence of requirements gracefully without fabrication."""
    pid = sample_project_with_classes_and_calls
    diag = await generate_sysml_diagram(db_session, pid, "requirements")

    assert diag["category"] == "requirements"
    assert diag["validation"]["insufficient_data"] is True
    mermaid_code = diag["mermaid"]
    assert "flowchart TD" in mermaid_code
    assert "Notice" in mermaid_code

    # Real parser validation
    val = validate_mermaid_syntax(mermaid_code)
    assert val["valid"] is True, f"Mermaid Requirements syntax failed: {val.get('error')}"


@pytest.mark.asyncio
async def test_activity_mermaid_validity(db_session: AsyncSession, sample_project_with_classes_and_calls: str):
    """Test 4: Activity diagram generates valid flowchart TD with actions and start/end nodes."""
    pid = sample_project_with_classes_and_calls
    diag = await generate_sysml_diagram(db_session, pid, "activity")

    assert diag["category"] == "activity"
    mermaid_code = diag["mermaid"]
    assert "flowchart TD" in mermaid_code
    assert "Start:" in mermaid_code
    assert "-->" in mermaid_code

    # Real parser validation
    val = validate_mermaid_syntax(mermaid_code)
    assert val["valid"] is True, f"Mermaid Activity syntax failed: {val.get('error')}"


@pytest.mark.asyncio
async def test_sequence_mermaid_validity(db_session: AsyncSession, sample_project_with_classes_and_calls: str):
    """Test 5: Sequence diagram generates valid sequenceDiagram with autonumber and messages."""
    pid = sample_project_with_classes_and_calls
    diag = await generate_sysml_diagram(db_session, pid, "sequence")

    assert diag["category"] == "sequence"
    mermaid_code = diag["mermaid"]
    assert "sequenceDiagram" in mermaid_code
    assert "autonumber" in mermaid_code
    assert "participant" in mermaid_code
    assert "->>+" in mermaid_code

    # Real parser validation
    val = validate_mermaid_syntax(mermaid_code)
    assert val["valid"] is True, f"Mermaid Sequence syntax failed: {val.get('error')}"


@pytest.mark.asyncio
async def test_state_machine_mermaid_validity_insufficient_data(db_session: AsyncSession, sample_project_with_classes_and_calls: str):
    """Test 6: State machine explicitly reports insufficient evidence when no state machine exists."""
    pid = sample_project_with_classes_and_calls
    diag = await generate_sysml_diagram(db_session, pid, "statemachine")

    assert diag["category"] == "statemachine"
    assert diag["validation"]["insufficient_data"] is True
    mermaid_code = diag["mermaid"]
    assert "stateDiagram-v2" in mermaid_code
    assert "Notice:" in mermaid_code

    # Real parser validation
    val = validate_mermaid_syntax(mermaid_code)
    assert val["valid"] is True, f"Mermaid State Machine syntax failed: {val.get('error')}"


@pytest.mark.asyncio
async def test_empty_project_diagram_generation_robustness(db_session: AsyncSession):
    """Test 7: Empty project generates valid fallback diagrams without crashing."""
    empty_pid = str(uuid.uuid4())
    proj = Project(id=empty_pid, name="Empty_Project", status="COMPLETED")
    db_session.add(proj)
    await db_session.commit()

    for cat in ["bdd", "ibd", "requirements", "activity", "sequence", "statemachine"]:
        diag = await generate_sysml_diagram(db_session, empty_pid, cat)
        assert diag is not None
        mermaid_code = diag["mermaid"]
        val = validate_mermaid_syntax(mermaid_code)
        assert val["valid"] is True, f"Empty project {cat} failed Mermaid validation: {val.get('error')}"


@pytest.mark.asyncio
async def test_special_characters_and_underscores_sanitization(db_session: AsyncSession):
    """Test 8: Handles names with special characters, punctuation, and underscores safely."""
    pid = str(uuid.uuid4())
    proj = Project(id=pid, name="Special_Chars_Project", status="COMPLETED")
    db_session.add(proj)

    c1 = GraphNode(id=str(uuid.uuid4()), project_id=pid, node_type=NodeType.CLASS, label="Class-With-Hyphens.v2")
    m1 = GraphNode(id=str(uuid.uuid4()), project_id=pid, node_type=NodeType.METHOD, label="__special_init__")
    db_session.add_all([c1, m1])
    await db_session.flush()

    e1 = GraphEdge(
        id=str(uuid.uuid4()), project_id=pid, source_id=c1.id, target_id=m1.id,
        relationship_type=RelationshipType.DEFINES, confidence=1.0
    )
    db_session.add(e1)
    await db_session.commit()

    diag = await generate_sysml_diagram(db_session, pid, "bdd")
    mermaid_code = diag["mermaid"]
    val = validate_mermaid_syntax(mermaid_code)
    assert val["valid"] is True, f"Special characters BDD syntax failed: {val.get('error')}"


@pytest.mark.asyncio
async def test_project_isolation_no_contamination(db_session: AsyncSession):
    """Test 9: Project switching does not contaminate diagrams with entities from another project."""
    pid_a = str(uuid.uuid4())
    pid_b = str(uuid.uuid4())

    proj_a = Project(id=pid_a, name="Project_Alpha", status="COMPLETED")
    proj_b = Project(id=pid_b, name="Project_Beta", status="COMPLETED")

    cls_a = GraphNode(id=str(uuid.uuid4()), project_id=pid_a, node_type=NodeType.CLASS, label="AlphaUniqueEntity")
    cls_b = GraphNode(id=str(uuid.uuid4()), project_id=pid_b, node_type=NodeType.CLASS, label="BetaUniqueEntity")

    db_session.add_all([proj_a, proj_b, cls_a, cls_b])
    await db_session.commit()

    diag_a = await generate_sysml_diagram(db_session, pid_a, "bdd")
    diag_b = await generate_sysml_diagram(db_session, pid_b, "bdd")

    assert "AlphaUniqueEntity" in diag_a["mermaid"]
    assert "BetaUniqueEntity" not in diag_a["mermaid"]

    assert "BetaUniqueEntity" in diag_b["mermaid"]
    assert "AlphaUniqueEntity" not in diag_b["mermaid"]
