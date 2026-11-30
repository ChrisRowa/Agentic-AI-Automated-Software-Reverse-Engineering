"""
Phase 8 Specialized Agents Package.
Exports all 17 specialized reverse engineering agents.
"""
from backend.agents.specialized.recon_agent import RepositoryReconnaissanceAgent
from backend.agents.specialized.parser_agent import SourceCodeParsingAgent
from backend.agents.specialized.call_graph_agent import DependencyAndCallGraphAgent
from backend.agents.specialized.data_flow_agent import DataFlowAndControlFlowAgent
from backend.agents.specialized.slicing_agent import ProgramSlicingAgent
from backend.agents.specialized.pkg_agent import ProgramKnowledgeGraphAgent
from backend.agents.specialized.retrieval_agent import RAGAndContextRetrievalAgent
from backend.agents.specialized.architecture_agent import ArchitectureAndSysMLAgent
from backend.agents.specialized.requirements_agent import RequirementsEngineeringAgent
from backend.agents.specialized.algorithm_agent import AlgorithmDesignAgent
from backend.agents.specialized.traceability_agent import TraceabilityAgent
from backend.agents.specialized.standards_agent import CodingStandardAndMISRAAgent
from backend.agents.specialized.security_agent import SecurityAndSafetyAgent
from backend.agents.specialized.docgen_agent import DocumentGenerationAgent
from backend.agents.specialized.verification_agent import VerificationAndValidationAgent
from backend.agents.specialized.counterfactual_agent import CounterfactualValidationAgent
from backend.agents.specialized.reporting_agent import ReportingAndConfidenceAgent

__all__ = [
    "RepositoryReconnaissanceAgent",
    "SourceCodeParsingAgent",
    "DependencyAndCallGraphAgent",
    "DataFlowAndControlFlowAgent",
    "ProgramSlicingAgent",
    "ProgramKnowledgeGraphAgent",
    "RAGAndContextRetrievalAgent",
    "ArchitectureAndSysMLAgent",
    "RequirementsEngineeringAgent",
    "AlgorithmDesignAgent",
    "TraceabilityAgent",
    "CodingStandardAndMISRAAgent",
    "SecurityAndSafetyAgent",
    "DocumentGenerationAgent",
    "VerificationAndValidationAgent",
    "CounterfactualValidationAgent",
    "ReportingAndConfidenceAgent",
]
