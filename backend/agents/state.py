"""
Shared typed state definitions for the LangGraph Reverse Engineering Multi-Agent System.
Maintains 100% backward compatibility with ReverseEngineeringState while providing
the comprehensive CommonAgentState for Phase 8 specialized agents.
"""
from typing import TypedDict, List, Dict, Any, Optional


class ReverseEngineeringState(TypedDict, total=False):
    """
    Unified state passed across interactive Q&A agents in the LangGraph workflow:
    Planner -> Retrieval -> Code Analysis -> Graph Analysis -> Reasoning -> Verification -> Confidence -> Report
    """
    # Request & Core identifiers
    project_id: str
    question: str
    intent: str
    context_limit: int

    # Repository & Structural context
    repository_context: Dict[str, Any]
    retrieved_chunks: List[Dict[str, Any]]
    graph_entities: List[Dict[str, Any]]
    graph_relationships: List[Dict[str, Any]]
    call_paths: List[List[str]]

    # Grounded evidence & static analysis
    evidence: List[Dict[str, Any]]
    has_sufficient_evidence: bool
    static_analysis: Dict[str, Any]

    # AI Reasoning & Explanations
    reasoning: str
    draft_answer: str
    feedback: Optional[str]

    # Verification & Confidence
    verification_status: str  # VERIFIED, INFERRED, UNCERTAIN, UNSUPPORTED
    confidence: float         # 0.0 - 1.0
    verification_explanation: str
    claim_id: Optional[str]
    regeneration_needed: bool

    # Final Output
    final_answer: str
    relevant_files: List[str]
    call_path: Optional[List[str]]

    # Execution tracking & control flow
    iteration_count: int
    errors: List[str]
    status: str


class CommonAgentState(TypedDict, total=False):
    """
    Comprehensive typed state for all 17 specialized Phase 8 agents.
    Provides controlled state passing, evidence tracking, and module outputs.
    """
    # Core Identifiers & Project Metadata
    project_id: str
    repository_metadata: Dict[str, Any]
    supported_languages: List[str]

    # Deterministic Code & Graph Artifacts
    extracted_entities: List[Dict[str, Any]]
    source_locations: List[Dict[str, Any]]
    dependency_graph: Dict[str, Any]
    call_graph: Dict[str, Any]
    data_flow: Dict[str, Any]
    control_flow: Dict[str, Any]
    program_slices: List[Dict[str, Any]]
    knowledge_graph: Dict[str, Any]

    # Retrieval & Search Context
    retrieved_evidence: List[Dict[str, Any]]

    # Architecture & Requirements Modeling
    architecture_model: Dict[str, Any]
    requirements: List[Dict[str, Any]]
    traceability_links: List[Dict[str, Any]]

    # Verification, Security & Compliance
    coding_standard_findings: List[Dict[str, Any]]
    security_findings: List[Dict[str, Any]]
    verification_results: List[Dict[str, Any]]
    counterfactual_analyses: List[Dict[str, Any]]

    # Document Generation & Reporting
    generated_documents: List[Dict[str, Any]]
    confidence_information: Dict[str, Any]
    final_report: Dict[str, Any]

    # Execution Tracking & Provenance
    agent_status: Dict[str, str]           # agent_id -> status (PENDING, RUNNING, COMPLETED, etc.)
    agent_outputs: Dict[str, Any]          # agent_id -> structured output dict
    errors: List[str]
    warnings: List[str]
    execution_metadata: Dict[str, Any]

    # Backward-compatible fields for interactive Q&A
    question: Optional[str]
    intent: Optional[str]
    context_limit: Optional[int]
    evidence: Optional[List[Dict[str, Any]]]
    has_sufficient_evidence: Optional[bool]
    draft_answer: Optional[str]
    final_answer: Optional[str]
