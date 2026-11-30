"""
Pydantic Models and Data Schemas for Phase 6 SDLC Modes.
Defines mode configurations, KPIs, prioritized findings, and evidence-grounded recommendations.
"""
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from enum import Enum


class SDLCModeId(str, Enum):
    REVERSE_ENGINEERING = "reverse_engineering"
    DEVELOPMENT = "development"
    MAINTENANCE = "maintenance"
    MODERNIZATION = "modernization"
    SECURITY_RELIABILITY = "security_reliability"


class SDLCModeInfo(BaseModel):
    """Metadata describing an SDLC Mode."""
    id: str
    label: str
    short_desc: str
    description: str
    icon: str
    primary_focus: List[str]
    primary_pages: List[str]  # Workflow page IDs in priority order (Top 5 primary + remaining)
    category_weights: Dict[str, float]  # Finding category weighting multiplier


class ModeKPI(BaseModel):
    """A computed metric for an SDLC mode grounded in actual project evidence."""
    key: str
    label: str
    value: Any
    unit: Optional[str] = None
    status: str = "healthy"  # "healthy", "warning", "critical", "info"
    description: str


class PrioritizedFinding(BaseModel):
    """
    Mode-aware finding representation.
    Preserves original finding severity and confidence while computing mode-specific prioritization.
    """
    rule_id: str
    rule_name: str
    category: str
    language: str
    original_severity: str  # CRITICAL, HIGH, MEDIUM, LOW, INFO
    original_confidence: str = "MEDIUM"
    mode: str = "reverse_engineering"
    mode_priority: str = "MEDIUM"     # CRITICAL, HIGH, MEDIUM, LOW (computed per mode)
    mode_priority_score: float = 0.0
    mode_weight_score: float = 0.0    # Backwards-compatible alias for frontend
    mode_priority_rank: int = 1
    priority_explanation: str = ""
    priority_factors: Dict[str, Any] = Field(default_factory=dict)
    file: str = ""
    line_start: int = 1
    line_end: Optional[int] = None
    evidence: str = ""
    explanation: str = ""
    why_it_matters: str = ""
    recommendation: str = ""
    confidence: str = "MEDIUM"        # Backwards-compatible alias
    is_misra_inspired: bool = False
    tool_support: str = "AST_VERIFIED"


class ModeRecommendation(BaseModel):
    """Evidence-grounded action item generated for a specific SDLC mode."""
    id: str
    recommendation_id: Optional[str] = None  # Alias for id
    title: str
    mode: str
    category: str
    priority: str  # CRITICAL, HIGH, MEDIUM, LOW
    reason: str
    supporting_evidence: List[str] = Field(default_factory=list)
    evidence: List[str] = Field(default_factory=list)  # Alias for supporting_evidence
    affected_files: List[str] = Field(default_factory=list)
    file_paths: List[str] = Field(default_factory=list)  # Alias for affected_files
    line_numbers: List[int] = Field(default_factory=list)
    affected_nodes: List[str] = Field(default_factory=list)
    graph_node_ids: List[str] = Field(default_factory=list)  # Alias for affected_nodes
    finding_ids: List[str] = Field(default_factory=list)
    actionable_next_step: str = ""
    confidence: str = "HIGH"
    target_page: Optional[str] = None
    limitations: Optional[str] = None


class SDLCAnalysisResponse(BaseModel):
    """Comprehensive mode-aware analysis report."""
    project_id: str
    mode: str
    persisted_project_mode: Optional[str] = None  # The project's stored mode in database
    is_override: bool = False                      # True if evaluated mode differs from persisted mode
    mode_info: SDLCModeInfo
    kpis: List[ModeKPI]
    summary: str
    prioritized_findings: List[PrioritizedFinding]
    recommendations: List[ModeRecommendation]
    recommended_workflow: List[str]
    total_findings: int
    critical_findings_count: int
    high_findings_count: int
    medium_findings_count: int
    low_findings_count: int
    generated_at: str


class SDLCModesListResponse(BaseModel):
    """Response containing all available SDLC modes and project's current active mode."""
    current_mode: str
    modes: List[SDLCModeInfo]


class ModeSwitchRequest(BaseModel):
    """Request payload for updating the active SDLC mode."""
    mode: str
