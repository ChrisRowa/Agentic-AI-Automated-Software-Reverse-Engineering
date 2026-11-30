"""
Agent 5: Program Slicing Agent
Performs backward, forward, function-level, class-level, and module-level slicing
from criterion entities. Explains why each entity belongs to the slice.
Reuses backend/slicing/slicer.py.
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
from backend.models.database import Project, GraphNode, GraphEdge, Symbol
from backend.models.schemas import SliceRequest
from backend.slicing.slicer import compute_slice


class ProgramSlicingAgent(BaseSpecializedAgent):
    """
    AGENT 5 – Program Slicing Agent
    Defined Responsibility:
    - Backward slicing (what influences this entity)
    - Forward slicing (what does this entity affect)
    - Function-level, class-level, and module-level slicing
    - Behavioural-path slicing where supported
    - Explain why each entity belongs to the slice
    - Clearly identify language-specific limitations
    """

    @property
    def agent_id(self) -> str:
        return "program-slicing-agent"

    @property
    def agent_name(self) -> str:
        return "Program Slicing Agent"

    @property
    def description(self) -> str:
        return "Computes forward and backward program slices with causal explanations for each included entity."

    @property
    def required_tools(self) -> List[str]:
        return ["slicing.slicer.compute_slice", "graphs.knowledge_graph"]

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

        params = input_data.parameters or {}
        criterion = params.get("criterion") or params.get("seed") or ""
        slice_type = params.get("slice_type", "backward").lower()
        level = params.get("level", "function").lower()

        # If no criterion provided, select the highest-degree symbol or first class
        if not criterion:
            top_sym = (await db.execute(
                select(Symbol).where(Symbol.project_id == project_id, Symbol.kind.in_(["function", "class"])).limit(1)
            )).scalar_one_or_none()
            if top_sym:
                criterion = top_sym.name
            else:
                criterion = project.name

        slice_req = SliceRequest(
            criterion=criterion,
            slice_type=slice_type,
            level=level,
        )

        slice_res = await compute_slice(db, project_id, slice_req)

        evidence: List[EvidenceItemSchema] = []
        for n in slice_res.nodes[:15]:
            evidence.append(EvidenceItemSchema(
                file=n.get("file_path", "") or "unknown",
                line_start=n.get("line_start"),
                line_end=n.get("line_end"),
                evidence_type="SLICE_NODE",
                content_snippet=f"Slice entity: {n.get('label')} ({n.get('type')})",
                source_tool="slicing.slicer",
                grounding_type=GroundingTypeEnum.STATICALLY_INFERRED,
            ))

        # Build entity explanation dictionary
        explanations = []
        for n in slice_res.nodes[:20]:
            label = n.get("label", "unknown")
            ntype = n.get("type", "node")
            if slice_type == "backward":
                reason = f"{label} directly or transitively calls or defines dependencies consumed by {criterion}."
            else:
                reason = f"{label} is directly or transitively invoked or impacted when {criterion} executes."
            explanations.append({
                "entity": label,
                "type": ntype,
                "file": n.get("file_path"),
                "reason_in_slice": reason,
            })

        summary = (
            f"Program Slicing ({slice_type}, level={level}) on '{criterion}': "
            f"Extracted {len(slice_res.nodes)} entities across {len(slice_res.edges)} dependency edges. "
            f"Max traversal depth: {slice_res.depth}."
        )

        warnings = []
        if len(slice_res.nodes) <= 1:
            warnings.append(f"Slice for '{criterion}' yielded only 1 or 0 entities. Graph connectivity for this entity may be limited.")

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "criterion": criterion,
                "slice_type": slice_type,
                "level": level,
                "total_nodes": len(slice_res.nodes),
                "total_edges": len(slice_res.edges),
                "depth": slice_res.depth,
                "nodes": slice_res.nodes,
                "edges": slice_res.edges,
                "explanations": explanations,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
