"""
Agent 15: Verification and Validation Agent
Validates agent claims against AST and graph evidence, detects contradictions,
flags missing evidence, and rejects unsupported assertions.
Reuses backend/verification/verifier.py.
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
from backend.models.database import Project, Claim, GraphNode
from backend.verification.verifier import verify_claim


class VerificationAndValidationAgent(BaseSpecializedAgent):
    """
    AGENT 15 – Verification and Validation Agent
    Defined Responsibility:
    - Verify claims against actual AST, call graph, and symbol evidence
    - Validate generated requirements, architecture, and traceability links
    - Detect logical contradictions and ungrounded statements
    - Reject unsupported claims or explicitly classify as UNRESOLVED
    """

    @property
    def agent_id(self) -> str:
        return "verification-agent"

    @property
    def agent_name(self) -> str:
        return "Verification and Validation Agent"

    @property
    def description(self) -> str:
        return "Cross-examines claims and architecture against AST/PKG evidence, detecting contradictions and unsupported assertions."

    @property
    def required_tools(self) -> List[str]:
        return ["verification.verifier.verify_claim", "database.Claim", "database.GraphNode"]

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
        claim_text = params.get("claim") or params.get("claim_text") or ""
        claim_type = params.get("claim_type", "general")

        # If no claim text passed, verify unverified claims from database or generate verification baseline
        if not claim_text:
            unverified_claim = (await db.execute(
                select(Claim).where(Claim.project_id == project_id).limit(1)
            )).scalar_one_or_none()
            if unverified_claim:
                claim_text = unverified_claim.claim_text
                claim_type = unverified_claim.claim_type or "general"
            else:
                claim_text = f"{project.name} implements structured reverse engineering workflows."

        v_res = await verify_claim(
            db=db,
            project_id=project_id,
            claim_text=claim_text,
            claim_type=claim_type,
            agent_source="verification_agent",
        )

        status_str = v_res.get("verification_status", "UNCERTAIN")
        confidence = float(v_res.get("confidence", 0.5))
        evidence_raw = v_res.get("evidence", [])
        contradictions = v_res.get("contradictions", [])

        evidence: List[EvidenceItemSchema] = []
        for ev in evidence_raw:
            evidence.append(EvidenceItemSchema(
                file=ev.get("file", "unknown") or "verification_tool",
                line_start=ev.get("line_start"),
                line_end=ev.get("line_end"),
                evidence_type=ev.get("evidence_type", "VERIFICATION_EVIDENCE"),
                content_snippet=ev.get("content_snippet", "")[:180],
                source_tool="verification.verifier",
                confidence=float(ev.get("confidence", 0.8)),
                grounding_type=GroundingTypeEnum.EXTRACTED_FACT if "EXISTS" in ev.get("evidence_type", "") else GroundingTypeEnum.STATICALLY_INFERRED,
            ))

        warnings = []
        if status_str == "UNSUPPORTED":
            warnings.append(f"Claim '{claim_text[:60]}' has zero supporting AST or graph evidence in the repository.")
        elif contradictions:
            warnings.append(f"Detected {len(contradictions)} contradictory evidence items against the claim.")

        summary = (
            f"Claim Verification: '{claim_text[:50]}...' -> Status: {status_str} "
            f"(Confidence: {confidence:.2f}). Supporting Evidence: {len(evidence)}, "
            f"Contradictions: {len(contradictions)}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED if status_str in ("VERIFIED", "INFERRED") else AgentStatusEnum.PARTIALLY_COMPLETED,
            summary=summary,
            data={
                "claim_text": claim_text,
                "verification_status": status_str,
                "confidence": confidence,
                "explanation": v_res.get("explanation"),
                "supporting_evidence_count": len(evidence),
                "contradictions_count": len(contradictions),
                "contradictions": contradictions,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
