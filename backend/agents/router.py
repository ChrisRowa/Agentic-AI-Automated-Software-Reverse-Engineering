"""
Phase 8: Agent Execution & Management REST API Router.
Exposes endpoints for listing, inspecting, and independently executing all 17
specialized LangGraph reverse engineering agents.
"""
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Body, Path
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import structlog

from backend.core.database import get_db
from backend.models.database import Project
from backend.agents.registry import agent_registry
from backend.agents.base import BaseAgentOutput

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Specialized Agents"])


class AgentExecutionRequest(BaseModel):
    """Execution request payload for specialized agents."""
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Agent-specific parameter overrides")


class AgentMetadataResponse(BaseModel):
    """Metadata response for a single agent."""
    agent_id: str
    agent_name: str
    description: str
    required_tools: List[str]
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]


class AgentListResponse(BaseModel):
    """Response listing all registered specialized agents."""
    project_id: str
    total: int
    agents: List[AgentMetadataResponse]


async def _get_project_or_404(project_id: str, db: AsyncSession) -> Project:
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")
    return project


@router.get(
    "/projects/{project_id}/agents",
    response_model=AgentListResponse,
    summary="List all registered specialized agents",
    description="Returns metadata, required tools, and input/output JSON schemas for all 17 specialized agents.",
)
async def list_project_agents(
    project_id: str = Path(..., description="Target project ID"),
    db: AsyncSession = Depends(get_db),
):
    await _get_project_or_404(project_id, db)
    agents_meta = agent_registry.list_agents()
    return AgentListResponse(
        project_id=project_id,
        total=len(agents_meta),
        agents=[AgentMetadataResponse(**a) for a in agents_meta],
    )


@router.get(
    "/projects/{project_id}/agents/{agent_id}",
    response_model=AgentMetadataResponse,
    summary="Get details for a specific specialized agent",
    description="Inspect metadata, description, required tools, and schemas for a specific agent.",
)
async def get_project_agent(
    project_id: str = Path(..., description="Target project ID"),
    agent_id: str = Path(..., description="Unique agent identifier or alias"),
    db: AsyncSession = Depends(get_db),
):
    await _get_project_or_404(project_id, db)
    agent = agent_registry.get_agent(agent_id)
    if not agent:
        raise HTTPException(
            status_code=404,
            detail=f"Specialized agent '{agent_id}' not found. Available agents: {[a['agent_id'] for a in agent_registry.list_agents()]}",
        )
    return AgentMetadataResponse(
        agent_id=agent.agent_id,
        agent_name=agent.agent_name,
        description=agent.description,
        required_tools=agent.required_tools,
        input_schema=agent.input_schema.model_json_schema(),
        output_schema=agent.output_schema.model_json_schema(),
    )


@router.post(
    "/projects/{project_id}/agents/{agent_id}/execute",
    response_model=BaseAgentOutput,
    summary="Execute a specialized agent independently",
    description="Runs the specified agent against the project data, returning structured findings, evidence provenance, and execution metadata.",
)
async def execute_project_agent(
    project_id: str = Path(..., description="Target project ID"),
    agent_id: str = Path(..., description="Unique agent identifier or alias"),
    body: Optional[AgentExecutionRequest] = Body(default=None),
    db: AsyncSession = Depends(get_db),
):
    await _get_project_or_404(project_id, db)
    agent = agent_registry.get_agent(agent_id)
    if not agent:
        raise HTTPException(
            status_code=404,
            detail=f"Specialized agent '{agent_id}' not found. Available agents: {[a['agent_id'] for a in agent_registry.list_agents()]}",
        )

    params = body.parameters if body else {}
    try:
        output = await agent_registry.execute_agent(
            agent_id=agent.agent_id,
            db=db,
            project_id=project_id,
            parameters=params,
        )
        return output
    except Exception as exc:
        logger.error(
            "Agent execution failed",
            agent_id=agent.agent_id,
            project_id=project_id,
            error=str(exc),
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Agent '{agent.agent_id}' execution failed: {str(exc)}",
        )
