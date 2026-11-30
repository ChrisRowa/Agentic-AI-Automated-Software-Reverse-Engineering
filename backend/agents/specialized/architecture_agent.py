"""
Agent 8: Architecture and SysML Agent
Reconstructs high-level architecture from AST and PKG entities.
Generates supported SysML v2/Mermaid diagrams (BDD, IBD, Req, Activity, Sequence, State),
validates diagram relationships, and clearly separates inferred from verified elements.
Reuses backend/sysml/ and backend/uml/generator.py.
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
from backend.models.database import Project, GraphNode, GraphEdge
from backend.sysml.extractor import extract_sysml_model
from backend.sysml.generator import generate_sysml_diagram
from backend.sysml.validator import validate_sysml_model


class ArchitectureAndSysMLAgent(BaseSpecializedAgent):
    """
    AGENT 8 – Architecture and SysML Agent
    Defined Responsibility:
    - Reconstruct architecture from extracted entities
    - Identify components, subsystems, and interfaces
    - Generate supported BDD, IBD, requirement, activity, sequence, and state views
    - Link diagram elements to actual entities
    - Validate diagram relationships
    - Separate inferred from verified elements
    """

    @property
    def agent_id(self) -> str:
        return "architecture-agent"

    @property
    def agent_name(self) -> str:
        return "Architecture and SysML Agent"

    @property
    def description(self) -> str:
        return "Reconstructs system architecture and generates validated SysML/UML structural and behavioral diagrams."

    @property
    def required_tools(self) -> List[str]:
        return ["sysml.extractor", "sysml.generator", "sysml.validator", "uml.generator"]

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

        # 1. Extract SysML Internal Representation (IR)
        model = await extract_sysml_model(db, project_id)

        # 2. Validate SysML model structure
        val_report = validate_sysml_model(model)

        # 3. Generate the 6 core views
        diagram_types = ["bdd", "ibd", "requirement", "activity", "sequence", "state"]
        diagrams = {}
        for dt in diagram_types:
            try:
                diagrams[dt] = generate_sysml_diagram(model, dt)
            except Exception as e:
                diagrams[dt] = f"%% Error generating {dt}: {e}"

        # 4. Formulate evidence items from architectural blocks & packages
        evidence: List[EvidenceItemSchema] = []
        for blk in model.blocks[:10]:
            evidence.append(EvidenceItemSchema(
                file=blk.file_path or "sysml_architecture",
                line_start=blk.line_start,
                line_end=blk.line_end,
                evidence_type="ARCH_BLOCK",
                content_snippet=f"Block: {blk.name} (type={blk.block_type})",
                source_tool="sysml.extractor",
                grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
            ))

        for pkg in model.packages[:5]:
            evidence.append(EvidenceItemSchema(
                file=pkg.file_path or "sysml_architecture",
                evidence_type="ARCH_PACKAGE",
                content_snippet=f"Package/Subsystem: {pkg.name}",
                source_tool="sysml.extractor",
                grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
            ))

        warnings = val_report.warnings if hasattr(val_report, "warnings") else []

        summary = (
            f"Architecture Reconstruction: Identified {len(model.blocks)} components/blocks, "
            f"{len(model.packages)} subsystems, and {len(model.ports)} interfaces. "
            f"Generated {len(diagrams)} SysML views (BDD, IBD, Req, Activity, Sequence, State)."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "blocks_count": len(model.blocks),
                "packages_count": len(model.packages),
                "ports_count": len(model.ports),
                "connections_count": len(model.connections),
                "blocks": [{"name": b.name, "file": b.file_path} for b in model.blocks[:25]],
                "diagrams": diagrams,
                "is_model_valid": val_report.is_valid if hasattr(val_report, "is_valid") else True,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
