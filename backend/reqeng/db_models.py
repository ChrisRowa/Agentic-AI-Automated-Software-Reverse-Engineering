"""
SQLAlchemy database models for Phase 7: Requirements Engineering and Document Generation.
Introduces GeneratedDocument (versioned) and RequirementRecord tables.
"""
from datetime import datetime
from typing import Any, Optional
import uuid
import enum
from sqlalchemy import Column, String, Integer, Text, DateTime, Boolean, Float, Index, ForeignKey
from sqlalchemy.orm import relationship
from backend.models.database import Base, GUID, JSON_TYPE, new_uuid


class DocumentType(str, enum.Enum):
    SRS = "SRS"
    FRD = "FRD"
    SRD = "SRD"
    ADD = "ADD"
    VMODEL = "VMODEL"


class DocumentFormat(str, enum.Enum):
    MARKDOWN = "markdown"
    JSON = "json"
    DOCX = "docx"
    PDF = "pdf"


class DocumentStatus(str, enum.Enum):
    PENDING = "PENDING"
    GENERATING = "GENERATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class RequirementOrigin(str, enum.Enum):
    DOCUMENT_EXTRACTED = "DOCUMENT_EXTRACTED"
    SOURCE_INFERRED = "SOURCE_INFERRED"
    AI_PROPOSED = "AI_PROPOSED"


class RequirementRecord(Base):
    """Persisted evidence-grounded requirement extracted from project source analysis."""
    __tablename__ = "requirement_records"

    id = Column(GUID, primary_key=True, default=new_uuid)
    project_id = Column(GUID, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)

    req_id = Column(String(64), nullable=False)           # e.g. SRS-FR-001
    title = Column(String(512), nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(128), nullable=True)          # Functional, Non-Functional, Interface
    origin = Column(String(64), nullable=False)            # DOCUMENT_EXTRACTED | SOURCE_INFERRED | AI_PROPOSED

    # Source evidence
    source_files = Column(JSON_TYPE, nullable=True)        # [{file, line_start, line_end}]
    related_symbols = Column(JSON_TYPE, nullable=True)     # [symbol name strings]
    related_nodes = Column(JSON_TYPE, nullable=True)       # [graph node labels]
    evidence_summary = Column(Text, nullable=True)

    # Verification
    verification_criteria = Column(Text, nullable=True)
    verification_status = Column(String(64), default="UNVERIFIED")  # UNVERIFIED | INFERRED | VERIFIED
    review_status = Column(String(64), default="DRAFT")             # DRAFT | UNDER_REVIEW | APPROVED

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_req_records_project_id", "project_id"),
        Index("ix_req_records_req_id", "project_id", "req_id"),
    )


class GeneratedDocument(Base):
    """Versioned generated document record for Phase 7 document types."""
    __tablename__ = "generated_documents"

    id = Column(GUID, primary_key=True, default=new_uuid)
    project_id = Column(GUID, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)

    document_type = Column(String(32), nullable=False)     # SRS | FRD | SRD | ADD | VMODEL
    version = Column(Integer, default=1)
    title = Column(String(512), nullable=True)

    # Generation configuration
    generation_config = Column(JSON_TYPE, nullable=True)   # audience, detail_level, sections
    format = Column(String(32), default="markdown")        # markdown | json | docx | pdf

    # Status and content
    status = Column(String(32), default="PENDING")         # PENDING | GENERATING | COMPLETED | FAILED
    content = Column(Text, nullable=True)                   # Markdown content
    structured_content = Column(JSON_TYPE, nullable=True)   # JSON structured content
    file_path = Column(String(1024), nullable=True)         # For DOCX/PDF file exports
    error_log = Column(Text, nullable=True)

    # Evidence and traceability
    evidence_refs = Column(JSON_TYPE, nullable=True)        # [{req_id, file, line}]
    requirement_count = Column(Integer, default=0)
    validation_warnings = Column(JSON_TYPE, nullable=True)  # list of validation issues

    # Traceability
    generation_status = Column(String(32), nullable=True)   # FULLY_GROUNDED | PARTIAL | NO_EVIDENCE

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def doc_type(self) -> str:
        return self.document_type

    @doc_type.setter
    def doc_type(self, value: str):
        self.document_type = value

    @property
    def config_json(self) -> Any:
        return self.generation_config

    @config_json.setter
    def config_json(self, value: Any):
        self.generation_config = value

    @property
    def content_markdown(self) -> Optional[str]:
        return self.content

    @content_markdown.setter
    def content_markdown(self, value: Optional[str]):
        self.content = value

    @property
    def content_json(self) -> Any:
        return self.structured_content

    @content_json.setter
    def content_json(self, value: Any):
        self.structured_content = value

    __table_args__ = (
        Index("ix_gen_docs_project_type", "project_id", "document_type"),
        Index("ix_gen_docs_project_version", "project_id", "document_type", "version"),
    )
