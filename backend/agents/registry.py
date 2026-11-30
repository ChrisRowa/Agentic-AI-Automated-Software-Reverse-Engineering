"""
Phase 8: Agent Registry and Discovery Service.
Maintains the centralized catalogue of all 17 specialized reverse engineering agents,
supports agent lookup, metadata introspection, independent execution, and LangGraph assembly.
"""
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from backend.agents.base import BaseSpecializedAgent, BaseAgentInput, BaseAgentOutput, AgentStatusEnum
from backend.agents.specialized import (
    RepositoryReconnaissanceAgent,
    SourceCodeParsingAgent,
    DependencyAndCallGraphAgent,
    DataFlowAndControlFlowAgent,
    ProgramSlicingAgent,
    ProgramKnowledgeGraphAgent,
    RAGAndContextRetrievalAgent,
    ArchitectureAndSysMLAgent,
    RequirementsEngineeringAgent,
    AlgorithmDesignAgent,
    TraceabilityAgent,
    CodingStandardAndMISRAAgent,
    SecurityAndSafetyAgent,
    DocumentGenerationAgent,
    VerificationAndValidationAgent,
    CounterfactualValidationAgent,
    ReportingAndConfidenceAgent,
)

logger = structlog.get_logger(__name__)

# Instantiate singletons for all 17 specialized agents
_ALL_AGENTS: List[BaseSpecializedAgent] = [
    RepositoryReconnaissanceAgent(),       # Agent 1
    SourceCodeParsingAgent(),              # Agent 2
    DependencyAndCallGraphAgent(),         # Agent 3
    DataFlowAndControlFlowAgent(),         # Agent 4
    ProgramSlicingAgent(),                 # Agent 5
    ProgramKnowledgeGraphAgent(),          # Agent 6
    RAGAndContextRetrievalAgent(),         # Agent 7
    ArchitectureAndSysMLAgent(),           # Agent 8
    RequirementsEngineeringAgent(),        # Agent 9
    AlgorithmDesignAgent(),                # Agent 10
    TraceabilityAgent(),                   # Agent 11
    CodingStandardAndMISRAAgent(),         # Agent 12
    SecurityAndSafetyAgent(),              # Agent 13
    DocumentGenerationAgent(),             # Agent 14
    VerificationAndValidationAgent(),      # Agent 15
    CounterfactualValidationAgent(),       # Agent 16
    ReportingAndConfidenceAgent(),         # Agent 17
]

_AGENT_MAP: Dict[str, BaseSpecializedAgent] = {
    agent.agent_id: agent for agent in _ALL_AGENTS
}


class AgentRegistry:
    """Central registry and dispatch service for Phase 8 specialized agents."""

    @staticmethod
    def list_agents() -> List[Dict[str, Any]]:
        """Return structured metadata for all 17 specialized agents."""
        return [
            {
                "agent_id": agent.agent_id,
                "agent_name": agent.agent_name,
                "description": agent.description,
                "required_tools": agent.required_tools,
                "input_schema": agent.input_schema.model_json_schema(),
                "output_schema": agent.output_schema.model_json_schema(),
            }
            for agent in _ALL_AGENTS
        ]

    @staticmethod
    def get_agent(agent_id: str) -> Optional[BaseSpecializedAgent]:
        """Look up an agent by ID (case-insensitive and alias-tolerant)."""
        norm_id = agent_id.lower().strip()
        if norm_id in _AGENT_MAP:
            return _AGENT_MAP[norm_id]

        # Alias resolution (e.g. "recon" -> "repo-recon-agent", "slicing" -> "program-slicing-agent")
        for aid, agent in _AGENT_MAP.items():
            if norm_id in aid or aid.replace("-agent", "") == norm_id:
                return agent
        return None

    @staticmethod
    async def execute_agent(
        agent_id: str,
        db: AsyncSession,
        project_id: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> BaseAgentOutput:
        """Execute a single specialized agent by ID and return its structured output."""
        agent = AgentRegistry.get_agent(agent_id)
        if not agent:
            raise KeyError(f"Unknown agent: '{agent_id}'. Supported agents: {list(_AGENT_MAP.keys())}")

        input_data = agent.input_schema(
            project_id=project_id,
            parameters=parameters or {},
        )
        return await agent.run(db, project_id, input_data=input_data)


agent_registry = AgentRegistry()
