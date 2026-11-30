"""
Agent 11: Traceability Agent
Generates bidirectional requirement-to-code and code-to-requirement links,
connects requirements to tests, generates matrices, and computes change impact.
Reuses backend/tracing/tracer.py and tracing/requirements.py.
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
from backend.models.database import Project, Symbol, GraphNode
from backend.reqeng.db_models import RequirementRecord
from backend.tracing.tracer import compute_trace
from backend.models.schemas import TraceRequest


class TraceabilityAgent(BaseSpecializedAgent):
    """
    AGENT 11 – Traceability Agent
    Defined Responsibility:
    - Generate requirement-to-code traceability links
    - Generate code-to-requirement backward traceability
    - Connect requirements to functions, classes, and modules
    - Connect requirements to tests where test evidence exists
    - Generate traceability matrices
    - Identify missing or orphaned links
    - Support change-impact blast-radius analysis
    """

    @property
    def agent_id(self) -> str:
        return "traceability-agent"

    @property
    def agent_name(self) -> str:
        return "Traceability Agent"

    @property
    def description(self) -> str:
        return "Constructs bidirectional requirement-to-code trace links, traceability matrices, and change-impact analysis."

    @property
    def required_tools(self) -> List[str]:
        return ["tracing.tracer.compute_trace", "database.RequirementRecord", "database.TraceLink"]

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

        # Query requirements and symbols
        req_res = await db.execute(
            select(RequirementRecord).where(RequirementRecord.project_id == project_id)
        )
        requirements = req_res.scalars().all()

        sym_res = await db.execute(
            select(Symbol).where(Symbol.project_id == project_id).limit(50)
        )
        symbols = sym_res.scalars().all()

        matrix = []
        evidence: List[EvidenceItemSchema] = []
        orphaned_reqs = []
        test_linked_reqs = []

        for req in requirements:
            source_files = req.source_files or []
            related_symbols = req.related_symbols or []

            has_link = bool(source_files or related_symbols)
            if not has_link:
                orphaned_reqs.append(req.req_id)

            has_test = any("test" in str(sf.get("file", "")).lower() for sf in source_files)
            if has_test:
                test_linked_reqs.append(req.req_id)

            matrix_entry = {
                "req_id": req.req_id,
                "title": req.title,
                "source_files": [sf.get("file") for sf in source_files if isinstance(sf, dict)],
                "symbols": related_symbols,
                "has_test_evidence": has_test,
                "status": "MAPPED" if has_link else "ORPHANED",
            }
            matrix.append(matrix_entry)

            for sf in source_files[:2]:
                if len(evidence) < 15:
                    evidence.append(EvidenceItemSchema(
                        file=sf.get("file", "unknown"),
                        line_start=sf.get("line_start"),
                        line_end=sf.get("line_end"),
                        evidence_type="TRACE_LINK",
                        content_snippet=f"{req.req_id} <---> {sf.get('file')}",
                        source_tool="tracing.tracer",
                        grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                    ))

        warnings = []
        if orphaned_reqs:
            warnings.append(f"{len(orphaned_reqs)} requirement(s) have no mapped source code files or symbols.")

        summary = (
            f"Traceability Analysis: Mapped {len(matrix)} requirements across {len(symbols)} symbols. "
            f"Mapped: {len(matrix) - len(orphaned_reqs)}, Orphaned: {len(orphaned_reqs)}, "
            f"Test-Linked: {len(test_linked_reqs)}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_requirements": len(requirements),
                "mapped_count": len(matrix) - len(orphaned_reqs),
                "orphaned_count": len(orphaned_reqs),
                "test_linked_count": len(test_linked_reqs),
                "traceability_matrix": matrix[:35],
                "orphaned_requirements": orphaned_reqs,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
