"""
Agent 9: Requirements Engineering Agent
Extracts reverse-engineered functional and non-functional requirements from AST and PKG,
generates unique requirement IDs, attaches source evidence, and distinguishes origins.
Reuses backend/reqeng/extractor.py and database.RequirementRecord.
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
from backend.models.database import Project
from backend.reqeng.extractor import extract_requirements
from backend.reqeng.db_models import RequirementRecord


class RequirementsEngineeringAgent(BaseSpecializedAgent):
    """
    AGENT 9 – Requirements Engineering Agent
    Defined Responsibility:
    - Extract functional requirements from AST and graph artifacts
    - Identify supported non-functional requirements (performance, reliability, security)
    - Generate unique requirement identifiers (SRS-FR-001, SRS-NFR-001)
    - Identify assumptions and constraints
    - Link requirements to source evidence
    - Distinguish extracted, inferred, and proposed requirements
    - Identify requirements requiring stakeholder confirmation
    """

    @property
    def agent_id(self) -> str:
        return "requirements-agent"

    @property
    def agent_name(self) -> str:
        return "Requirements Engineering Agent"

    @property
    def description(self) -> str:
        return "Reverse-engineers evidence-backed functional and non-functional requirements with IEEE-830 identifiers."

    @property
    def required_tools(self) -> List[str]:
        return ["reqeng.extractor", "database.RequirementRecord"]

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

        # Extract requirements using Phase 7 extractor
        req_items, summary_dict = await extract_requirements(db, project_id, project)

        evidence: List[EvidenceItemSchema] = []
        req_list = []
        needs_confirmation = 0

        for r in req_items:
            req_dict = {
                "req_id": r.req_id,
                "title": r.title,
                "category": r.category or "Functional",
                "origin": r.origin.value if hasattr(r.origin, "value") else str(r.origin),
                "source_files": r.source_files or [],
                "related_symbols": r.related_symbols or [],
                "verification_criteria": r.verification_criteria,
            }
            req_list.append(req_dict)

            if "INFERRED" in req_dict["origin"] or "PROPOSED" in req_dict["origin"]:
                needs_confirmation += 1

            for sf in (r.source_files or [])[:3]:
                if len(evidence) < 20:
                    evidence.append(EvidenceItemSchema(
                        file=sf.get("file", "unknown"),
                        line_start=sf.get("line_start"),
                        line_end=sf.get("line_end"),
                        evidence_type="REQUIREMENT_EVIDENCE",
                        content_snippet=f"{r.req_id}: {r.title}",
                        source_tool="reqeng.extractor",
                        grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                    ))

        warnings = []
        if needs_confirmation > 0:
            warnings.append(f"{needs_confirmation} requirements are SOURCE_INFERRED or AI_PROPOSED and require stakeholder confirmation.")

        summary = (
            f"Requirements Engineering: Extracted {len(req_list)} structured requirements "
            f"({summary_dict.get('functional_count', 0)} functional, {summary_dict.get('non_functional_count', 0)} non-functional). "
            f"Stakeholder confirmation needed: {needs_confirmation}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_requirements": len(req_list),
                "summary": summary_dict,
                "requirements": req_list[:50],
                "needs_stakeholder_confirmation_count": needs_confirmation,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
