"""
Agent 7: RAG and Context Retrieval Agent
Coordinates multi-modal repository-aware retrieval combining lexical search,
semantic vector search, and Program Knowledge Graph neighborhood expansion.
Deduplicates context and enforces evidence provenance.
Reuses backend/retrieval/service.py and retrieval/evidence.py.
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
from backend.models.database import Project, GraphNode
from backend.retrieval.service import retrieval_service


class RAGAndContextRetrievalAgent(BaseSpecializedAgent):
    """
    AGENT 7 – RAG and Context Retrieval Agent
    Defined Responsibility:
    - Repository-aware multi-modal retrieval (lexical, vector, graph)
    - Intent-aware retrieval query routing
    - Retrieval of source-code references, callers, callees, inheritance
    - Deduplication of candidates to prevent context pollution
    - Linking all returned context directly to source evidence
    """

    @property
    def agent_id(self) -> str:
        return "retrieval-agent"

    @property
    def agent_name(self) -> str:
        return "RAG and Context Retrieval Agent"

    @property
    def description(self) -> str:
        return "Executes hybrid retrieval combining BM25, vector embeddings, and graph traversal with evidence linking."

    @property
    def required_tools(self) -> List[str]:
        return ["retrieval.service.retrieval_service", "retrieval.evidence", "retrieval.lexical"]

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
        query = params.get("query") or params.get("question") or state.get("question") if state else ""
        if not query:
            query = f"{project.name} architecture and main functionality"

        intent = params.get("intent") or "architecture"
        top_k = int(params.get("top_k", 10))

        # Invoke underlying Hybrid Retrieval Service
        retrieval_res = await retrieval_service.retrieve(
            project_id=project_id,
            query=query,
            top_k=top_k,
            intent=intent,
            db=db,
        )

        evidence_raw = retrieval_res.get("evidence", [])
        candidates = retrieval_res.get("top_candidates", [])
        call_paths = retrieval_res.get("call_paths", [])
        has_sufficient = retrieval_res.get("has_sufficient_evidence", False)

        evidence: List[EvidenceItemSchema] = []
        for item in evidence_raw:
            evidence.append(EvidenceItemSchema(
                id=item.get("id"),
                file=item.get("file", "unknown"),
                line_start=item.get("line_start"),
                line_end=item.get("line_end"),
                evidence_type=item.get("evidence_type", "RETRIEVED_CHUNK"),
                content_snippet=item.get("content_snippet", "")[:200],
                source_tool="retrieval.service",
                confidence=item.get("confidence", 0.9),
                grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
            ))

        warnings = []
        if not has_sufficient:
            warnings.append(f"Insufficient retrieval evidence found for query: '{query}'")

        summary = (
            f"Context Retrieval for '{query[:60]}': Retrieved {len(candidates)} ranked candidates, "
            f"{len(evidence)} evidence references, and {len(call_paths)} call chains. "
            f"Sufficiency: {'SUFFICIENT' if has_sufficient else 'INSUFFICIENT'}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED if has_sufficient else AgentStatusEnum.PARTIALLY_COMPLETED,
            summary=summary,
            data={
                "query": query,
                "intent": intent,
                "has_sufficient_evidence": has_sufficient,
                "candidates_count": len(candidates),
                "candidates": candidates[:10],
                "call_paths": call_paths[:5],
                "retrieved_files": list({e.file for e in evidence}),
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
