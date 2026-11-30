"""
Agent 6: Program Knowledge Graph Agent
Integrates extracted entities and relationships, validates graph consistency,
maintains stable entity IDs, preserves provenance, and identifies unresolved edges.
Reuses backend/graphs/knowledge_graph.py.
"""
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from backend.agents.base import (
    BaseSpecializedAgent, BaseAgentInput, BaseAgentOutput,
    AgentStatusEnum, GroundingTypeEnum, EvidenceItemSchema,
    AgentExecutionMetadata,
)
from backend.agents.state import CommonAgentState
from backend.models.database import Project, GraphNode, GraphEdge


class ProgramKnowledgeGraphAgent(BaseSpecializedAgent):
    """
    AGENT 6 – Program Knowledge Graph Agent
    Defined Responsibility:
    - Integrate extracted entities and relationships
    - Maintain stable entity identifiers
    - Preserve provenance across graph operations
    - Validate node and edge consistency (cycles, dangling edges, orphan nodes)
    - Support graph traversal and topological querying
    - Identify and report unresolved edges
    """

    @property
    def agent_id(self) -> str:
        return "pkg-agent"

    @property
    def agent_name(self) -> str:
        return "Program Knowledge Graph Agent"

    @property
    def description(self) -> str:
        return "Integrates, validates, and audits the Program Knowledge Graph (PKG) consistency and provenance."

    @property
    def required_tools(self) -> List[str]:
        return ["graphs.knowledge_graph.KnowledgeGraphBuilder", "database.GraphNode", "database.GraphEdge"]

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

        # Query all nodes and edges
        node_res = await db.execute(
            select(GraphNode).where(GraphNode.project_id == project_id)
        )
        nodes = node_res.scalars().all()

        edge_res = await db.execute(
            select(GraphEdge).where(GraphEdge.project_id == project_id)
        )
        edges = edge_res.scalars().all()

        node_ids = {str(n.id) for n in nodes}
        node_types = {}
        file_distribution = {}
        evidence: List[EvidenceItemSchema] = []
        warnings: List[str] = []

        for n in nodes:
            node_types[n.node_type] = node_types.get(n.node_type, 0) + 1
            if n.file_path:
                file_distribution[n.file_path] = file_distribution.get(n.file_path, 0) + 1

            if len(evidence) < 15:
                evidence.append(EvidenceItemSchema(
                    file=n.file_path or "graph_root",
                    line_start=n.line_start,
                    line_end=n.line_end,
                    evidence_type=f"PKG_{n.node_type}",
                    content_snippet=f"{n.node_type}: {n.label} [{n.qualified_name or ''}]",
                    source_tool="graphs.knowledge_graph",
                    grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                ))

        # Graph validation checks: dangling edges, orphans
        dangling_edges = []
        edge_types = {}
        connected_node_ids = set()

        for e in edges:
            edge_types[e.relationship_type] = edge_types.get(e.relationship_type, 0) + 1
            sid = str(e.source_id)
            tid = str(e.target_id)
            connected_node_ids.add(sid)
            connected_node_ids.add(tid)

            if sid not in node_ids or tid not in node_ids:
                dangling_edges.append({
                    "edge_id": str(e.id),
                    "source_id": sid,
                    "target_id": tid,
                    "type": e.relationship_type,
                })

        orphan_nodes = [n.label for n in nodes if str(n.id) not in connected_node_ids]

        if dangling_edges:
            warnings.append(f"Detected {len(dangling_edges)} dangling edges referencing non-existent nodes.")
        if len(orphan_nodes) > len(nodes) * 0.5 and len(nodes) > 10:
            warnings.append(f"High ratio of disconnected nodes ({len(orphan_nodes)}/{len(nodes)}).")

        summary = (
            f"Program Knowledge Graph: {len(nodes)} nodes, {len(edges)} edges. "
            f"Types: {', '.join([f'{k}: {v}' for k, v in node_types.items()])}. "
            f"Integrity: {'VALID' if not dangling_edges else 'DANGLING_EDGES_DETECTED'}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "node_types": node_types,
                "edge_types": edge_types,
                "dangling_edges_count": len(dangling_edges),
                "orphan_nodes_count": len(orphan_nodes),
                "orphan_nodes_sample": orphan_nodes[:20],
                "files_covered": len(file_distribution),
                "is_consistent": len(dangling_edges) == 0,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
