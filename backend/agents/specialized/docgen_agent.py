"""
Agent 14: Document Generation Agent
Coordinates the Phase 7 document generation pipeline for SRS, FRD, SRD, ADD, and V-Model.
Supports configurable audiences, detail levels, and multi-format exports (MD, JSON, DOCX, PDF).
Reuses backend/reqeng/service.py and backend/reqeng/export.py.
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
from backend.reqeng.service import DocumentGenerationService
from backend.reqeng.models import (
    GenerateDocumentRequest, DocumentTypeEnum, DocumentFormatEnum,
    DocumentGenerationConfig, TargetAudienceEnum, DetailLevelEnum,
)


class DocumentGenerationAgent(BaseSpecializedAgent):
    """
    AGENT 14 – Document Generation Agent
    Defined Responsibility:
    - Integrate with Phase 7 requirements document generation
    - Support IEEE-830 SRS, FRD, SRD, ADD, and V-Model documents
    - Configurable audience (executive vs technical) and detail levels
    - Produce publication-ready outputs in Markdown, JSON, DOCX, and PDF
    - Preserve version history, database persistence, and safe cleanup
    """

    @property
    def agent_id(self) -> str:
        return "docgen-agent"

    @property
    def agent_name(self) -> str:
        return "Document Generation Agent"

    @property
    def description(self) -> str:
        return "Generates evidence-backed requirements documentation (SRS, FRD, SRD, ADD, V-Model) with DOCX/PDF export."

    @property
    def required_tools(self) -> List[str]:
        return ["reqeng.service.DocumentGenerationService", "reqeng.export.export_document"]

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
        doc_type_raw = str(params.get("doc_type") or params.get("document_type") or "SRS").upper()
        audience = str(params.get("audience") or params.get("target_audience") or "technical").lower()
        detail_level = str(params.get("detail_level") or "standard").lower()
        export_fmt = str(params.get("format") or params.get("export_format") or "markdown").lower()

        try:
            doc_type_enum = DocumentTypeEnum(doc_type_raw)
        except ValueError:
            doc_type_enum = DocumentTypeEnum.SRS

        gen_config = DocumentGenerationConfig(
            audience=audience if audience in ("technical", "executive", "developer") else "technical",
            detail_level=detail_level if detail_level in ("summary", "standard", "detailed") else "standard",
            format=export_fmt,
            include_evidence=True,
        )

        svc = DocumentGenerationService()
        req_obj = GenerateDocumentRequest(document_type=doc_type_enum, config=gen_config)

        doc_record = await svc.generate_document(db, project_id, project, req_obj)

        evidence: List[EvidenceItemSchema] = []
        if doc_record.evidence_refs:
            for er in doc_record.evidence_refs[:10]:
                evidence.append(EvidenceItemSchema(
                    file=er.get("file", "unknown"),
                    line_start=er.get("line"),
                    evidence_type="DOC_EVIDENCE_REF",
                    content_snippet=f"{er.get('req_id', '')} -> {er.get('file', '')}",
                    source_tool="reqeng.document_generator",
                    grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                ))

        summary = (
            f"Document Generation: Generated {doc_record.document_type} v{doc_record.version} "
            f"('{doc_record.title}'). Requirements: {doc_record.requirement_count}. "
            f"Audience: {audience}, Format: {export_fmt}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED if doc_record.status == "COMPLETED" else AgentStatusEnum.FAILED,
            summary=summary,
            data={
                "document_id": str(doc_record.id),
                "document_type": doc_record.document_type,
                "version": doc_record.version,
                "title": doc_record.title,
                "format": doc_record.format,
                "file_path": doc_record.file_path,
                "status": doc_record.status,
                "requirement_count": doc_record.requirement_count,
                "warnings": doc_record.validation_warnings or [],
            },
            evidence=evidence,
            warnings=doc_record.validation_warnings or [],
            metadata=metadata,
        )
