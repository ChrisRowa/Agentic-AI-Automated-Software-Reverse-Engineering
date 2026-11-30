"""
SysML Intermediate Representation (IR).
Defines formal SysML meta-model constructs with strict provenance to
underlying Program Knowledge Graph (PKG) entities and source locations.
"""

from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field


class Provenance(BaseModel):
    """Evidence traceability back to PKG nodes and source code."""
    pkg_node_id: Optional[str] = None
    file_path: Optional[str] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    confidence: float = 1.0
    resolution_status: str = "RESOLVED"  # RESOLVED, CONFIRMED_EXTERNAL, INFERRED, UNRESOLVED
    evidence_type: str = "STATIC_AST"


class SysMLPort(BaseModel):
    """SysML Port representing an interaction point or interface."""
    id: str
    name: str
    direction: str = "inout"  # in, out, inout
    interface_type: Optional[str] = None
    protocol: Optional[str] = None  # HTTP, function_call, event
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLPart(BaseModel):
    """SysML Part representing block composition."""
    id: str
    name: str
    type_name: str
    multiplicity: str = "1"
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLConstraint(BaseModel):
    """SysML Constraint representing an invariant or pre/post condition."""
    id: str
    name: str
    expression: str
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLBlock(BaseModel):
    """
    SysML Block: primary modular unit of structure in SysML.
    Derived from classes, modules, or services in the repository.
    """
    id: str
    name: str
    qualified_name: str
    stereotype: str = "block"  # block, subsystem, component, external
    parts: List[SysMLPart] = Field(default_factory=list)
    ports: List[SysMLPort] = Field(default_factory=list)
    operations: List[str] = Field(default_factory=list)
    values: List[str] = Field(default_factory=list)
    constraints: List[SysMLConstraint] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLConnector(BaseModel):
    """SysML Connector linking ports or parts."""
    id: str
    source_block_id: str
    source_port_id: Optional[str] = None
    target_block_id: str
    target_port_id: Optional[str] = None
    name: Optional[str] = None
    connector_type: str = "assembly"  # assembly, delegation, flow
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLRequirement(BaseModel):
    """
    SysML Requirement: specification construct capturing capabilities,
    constraints, and performance criteria.
    """
    id: str
    req_id: str  # e.g., REQ-01
    title: str
    text: str
    category: str = "functional"  # functional, security, performance, interface
    status: str = "SATISFIED"  # SATISFIED, VERIFIED, UNTESTED, ORPHAN
    derived_from: Optional[str] = None
    satisfied_by_blocks: List[str] = Field(default_factory=list)
    verified_by_tests: List[str] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLAction(BaseModel):
    """SysML Action: atomic step in an activity."""
    id: str
    name: str
    action_type: str = "call"  # call, decision, initial, final, fork, join
    function_name: Optional[str] = None
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLControlFlow(BaseModel):
    """SysML Control Flow: directed link between actions."""
    id: str
    source_id: str
    target_id: str
    guard: Optional[str] = None
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLActivity(BaseModel):
    """
    SysML Activity: behavioral specification representing workflows
    or algorithm control flow.
    """
    id: str
    name: str
    description: Optional[str] = None
    actions: List[SysMLAction] = Field(default_factory=list)
    flows: List[SysMLControlFlow] = Field(default_factory=list)
    swimlanes: List[str] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLState(BaseModel):
    """SysML State: condition during an object's lifecycle."""
    id: str
    name: str
    state_type: str = "normal"  # initial, normal, final, composite
    entry_action: Optional[str] = None
    exit_action: Optional[str] = None
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLTransition(BaseModel):
    """SysML Transition: shift from one state to another."""
    id: str
    source_state_id: str
    target_state_id: str
    trigger: Optional[str] = None
    guard: Optional[str] = None
    effect: Optional[str] = None
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLStateMachine(BaseModel):
    """
    SysML State Machine: behavioral lifecycle model representing
    state transitions, guards, and effects.
    """
    id: str
    name: str
    target_block_id: Optional[str] = None
    states: List[SysMLState] = Field(default_factory=list)
    transitions: List[SysMLTransition] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=Provenance)


class SysMLModel(BaseModel):
    """Root SysML Intermediate Representation container for a project."""
    project_id: str
    blocks: List[SysMLBlock] = Field(default_factory=list)
    connectors: List[SysMLConnector] = Field(default_factory=list)
    requirements: List[SysMLRequirement] = Field(default_factory=list)
    activities: List[SysMLActivity] = Field(default_factory=list)
    state_machines: List[SysMLStateMachine] = Field(default_factory=list)
    unsupported_constructs: List[str] = Field(default_factory=lambda: [
        "SysML v2 textual syntax (SysML v1.6 semantic mapping supported)",
        "Hardware Parametric Analysis (requires physics solver)",
        "Timing Diagrams (requires real-time telemetry)",
    ])
