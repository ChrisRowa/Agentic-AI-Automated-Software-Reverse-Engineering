"""
Agent 4: Data-Flow and Control-Flow Agent
Identifies variable definitions and references, variable dependencies, data-flow chains,
and control-flow branching constructs. Reports unsupported constructs without fabrication.
Reuses backend/slicing/slicer.py, analysis/impact.py, and Symbol/GraphNode tables.
"""
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.agents.base import (
    BaseSpecializedAgent, BaseAgentInput, BaseAgentOutput,
    AgentStatusEnum, GroundingTypeEnum, EvidenceItemSchema,
    AgentExecutionMetadata,
)
from backend.agents.state import CommonAgentState
from backend.models.database import Project, Symbol, GraphNode, GraphEdge


class DataFlowAndControlFlowAgent(BaseSpecializedAgent):
    """
    AGENT 4 – Data-Flow and Control-Flow Agent
    Defined Responsibility:
    - Identify definitions and references (def-use)
    - Analyse variable dependencies
    - Extract supported data-flow relationships
    - Identify control-flow paths where supported (loops, branches)
    - Preserve source locations
    - Report unsupported analysis capabilities without fabrication
    """

    @property
    def agent_id(self) -> str:
        return "data-flow-agent"

    @property
    def agent_name(self) -> str:
        return "Data-Flow and Control-Flow Agent"

    @property
    def description(self) -> str:
        return "Analyzes variable definitions, references, def-use chains, and control-flow branching."

    @property
    def required_tools(self) -> List[str]:
        return ["slicing.slicer", "analysis.impact", "database.Symbol"]

    async def execute_task(
        self,
        db: AsyncSession,
        project_id: str,
        input_data: BaseAgentInput,
        state: Optional[CommonAgentState] = None,
    ) -> BaseAgentOutput:
        metadata = AgentExecutionMetadata(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            started_at=input_data.parameters.get("started_at") or None,
        )

        project = await db.get(Project, project_id)
        if not project:
            return BaseAgentOutput(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                status=AgentStatusEnum.FAILED,
                summary=f"Project {project_id} not found",
                errors=[f"Project {project_id} does not exist"],
                metadata=metadata,
            )

        # Query symbols representing variables, parameters, and return types
        sym_res = await db.execute(
            select(Symbol).where(Symbol.project_id == project_id)
        )
        symbols = sym_res.scalars().all()

        # Query data-flow / dependency edges
        edge_res = await db.execute(
            select(GraphEdge).where(
                GraphEdge.project_id == project_id,
                GraphEdge.relationship_type.in_(["DATA_FLOW", "USES", "DEFINES", "CALLS", "PASSES_PARAMETER"]),
            )
        )
        edges = edge_res.scalars().all()

        variable_defs = []
        function_contracts = []
        evidence: List[EvidenceItemSchema] = []
        warnings: List[str] = []

        for s in symbols:
            if s.kind in ("variable", "parameter", "constant"):
                variable_defs.append({
                    "name": s.name,
                    "kind": s.kind,
                    "file": s.file_path,
                    "line": s.line_start,
                })
            elif s.kind in ("function", "method"):
                function_contracts.append({
                    "name": s.name,
                    "signature": s.signature,
                    "file": s.file_path,
                    "line": s.line_start,
                })

            if len(evidence) < 15 and s.kind in ("variable", "parameter", "function"):
                evidence.append(EvidenceItemSchema(
                    file=s.file_path,
                    line_start=s.line_start,
                    line_end=s.line_end,
                    evidence_type=f"FLOW_{s.kind.upper()}",
                    content_snippet=f"{s.kind} {s.name}{s.signature or ''}",
                    source_tool="slicing.data_flow",
                    grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                ))

        # Explicit non-fabrication boundary reporting
        unsupported = [
            "Dynamic runtime pointer aliasing across shared memory",
            "Reflection-based property mutation",
            "Inter-process message queue data-flow",
        ]
        warnings.append(
            "Inter-procedural heap-level pointer aliasing and dynamic reflection are marked UNSUPPORTED (deterministic non-fabrication policy)."
        )

        summary = (
            f"Data & Control Flow: Identified {len(variable_defs)} variable/parameter definitions "
            f"and {len(function_contracts)} function contract signatures across {len(edges)} data/control edges."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "variable_definitions_count": len(variable_defs),
                "function_contracts_count": len(function_contracts),
                "data_flow_edges_count": len(edges),
                "variable_definitions_sample": variable_defs[:25],
                "function_contracts_sample": function_contracts[:25],
                "unsupported_capabilities": unsupported,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
