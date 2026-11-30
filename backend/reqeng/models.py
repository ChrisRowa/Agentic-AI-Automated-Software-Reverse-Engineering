"""
Pydantic models for Phase 7 Document Generation API request/response schemas.
"""
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


class DocumentTypeEnum(str, Enum):
    SRS = "SRS"
    FRD = "FRD"
    SRD = "SRD"
    ADD = "ADD"
    VMODEL = "VMODEL"


class DocumentFormatEnum(str, Enum):
    MARKDOWN = "markdown"
    JSON = "json"
    DOCX = "docx"
    PDF = "pdf"


class TargetAudienceEnum(str, Enum):
    TECHNICAL = "technical"
    MANAGEMENT = "management"
    STAKEHOLDER = "stakeholder"
    DEVELOPER = "developer"
    EXECUTIVE = "executive"


class DetailLevelEnum(str, Enum):
    SUMMARY = "summary"
    STANDARD = "standard"
    DETAILED = "detailed"
    COMPREHENSIVE = "comprehensive"
    BRIEF = "brief"


class RequirementOriginEnum(str, Enum):
    DOCUMENT_EXTRACTED = "DOCUMENT_EXTRACTED"
    SOURCE_INFERRED = "SOURCE_INFERRED"
    AI_PROPOSED = "AI_PROPOSED"


# ─── Requirement ──────────────────────────────────────────────────────────────

class SourceEvidenceRef(BaseModel):
    file: str
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    snippet: Optional[str] = None


class RequirementItem(BaseModel):
    req_id: str
    title: str
    description: str
    category: Optional[str] = None
    origin: RequirementOriginEnum
    source_files: List[SourceEvidenceRef] = Field(default_factory=list)
    related_symbols: List[str] = Field(default_factory=list)
    related_nodes: List[str] = Field(default_factory=list)
    evidence_summary: Optional[str] = None
    verification_criteria: Optional[str] = None
    verification_status: str = "UNVERIFIED"
    review_status: str = "DRAFT"


# ─── Generation Request / Response ────────────────────────────────────────────

class DocumentGenerationConfig(BaseModel):
    audience: TargetAudienceEnum = TargetAudienceEnum.TECHNICAL
    detail_level: DetailLevelEnum = DetailLevelEnum.STANDARD
    sections: Optional[List[str]] = None   # None = all sections
    format: DocumentFormatEnum = DocumentFormatEnum.MARKDOWN
    include_evidence: bool = True


class GenerateDocumentRequest(BaseModel):
    document_type: DocumentTypeEnum
    config: DocumentGenerationConfig = Field(default_factory=DocumentGenerationConfig)


class GenerateMultipleDocumentsRequest(BaseModel):
    document_types: List[DocumentTypeEnum]
    config: DocumentGenerationConfig = Field(default_factory=DocumentGenerationConfig)


class DocumentSummaryResponse(BaseModel):
    id: str
    project_id: str
    document_type: str
    version: int
    title: Optional[str] = None
    status: str
    format: str
    requirement_count: int = 0
    generation_status: Optional[str] = None
    validation_warnings: Optional[List[str]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class DocumentDetailResponse(BaseModel):
    id: str
    project_id: str
    document_type: str
    version: int
    title: Optional[str] = None
    status: str
    format: str
    content: Optional[str] = None
    file_path: Optional[str] = None
    error_log: Optional[str] = None
    evidence_refs: Optional[List[Dict[str, Any]]] = None
    requirement_count: int = 0
    generation_status: Optional[str] = None
    validation_warnings: Optional[List[str]] = None
    generation_config: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class DocumentTypeInfo(BaseModel):
    type_id: str
    label: str
    description: str
    sections: List[str]
    supported_formats: List[str]


class DocumentTypesResponse(BaseModel):
    document_types: List[DocumentTypeInfo]


class DocumentListResponse(BaseModel):
    documents: List[DocumentSummaryResponse]
    total: int


class ValidationResult(BaseModel):
    is_valid: bool
    warnings: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    unique_req_ids: int = 0
    broken_evidence_links: List[str] = Field(default_factory=list)
    duplicate_req_ids: List[str] = Field(default_factory=list)
