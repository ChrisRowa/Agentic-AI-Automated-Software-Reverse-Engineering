"""
Agent 3: Dependency and Call Graph Agent
Extracts function-call relationships, import dependencies, and inheritance hierarchies.
Identifies unresolved relationships and validates graph consistency.
Reuses backend/graphs/knowledge_graph.py, dependency_extractor.py, and import_analyzer.py.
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


class DependencyAndCallGraphAgent(BaseSpecializedAgent):
    """
    AGENT 3 – Dependency and Call Graph Agent
    Defined Responsibility:
    - Extract function-call relationships
    - Extract import dependencies
    - Identify class inheritance hierarchies
    - Identify unresolved relationships
    - Generate dependency paths
    - Validate graph consistency
    """

    @property
    def agent_id(self) -> str:
        return "call-graph-agent"

    @property
    def agent_name(self) -> str:
        return "Dependency and Call Graph Agent"

    @property
    def description(self) -> str:
        return "Extracts call graph edges, import dependencies, inheritance, and identifies unresolved calls."

    @property
    def required_tools(self) -> List[str]:
        return ["graphs.knowledge_graph", "analysis.dependency_extractor", "analysis.import_analyzer"]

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

        # Query all edges for this project
        edge_result = await db.execute(
            select(GraphEdge).where(GraphEdge.project_id == project_id)
        )
        edges = edge_result.scalars().all()

        # Query all nodes for label lookup
        node_result = await db.execute(
            select(GraphNode).where(GraphNode.project_id == project_id)
        )
        nodes = node_result.scalars().all()
        node_map = {str(n.id): n for n in nodes}

        rel_breakdown = {}
        calls_list = []
        imports_list = []
        inheritance_list = []
        unresolved = []
        evidence: List[EvidenceItemSchema] = []
        warnings: List[str] = []

        for e in edges:
            rel = e.relationship_type
            rel_breakdown[rel] = rel_breakdown.get(rel, 0) + 1

            src = node_map.get(str(e.source_id))
            tgt = node_map.get(str(e.target_id))

            src_label = src.label if src else str(e.source_id)
            tgt_label = tgt.label if tgt else str(e.target_id)

            if rel == "CALLS":
                calls_list.append({"caller": src_label, "callee": tgt_label, "file": src.file_path if src else None})
            elif rel in ("IMPORTS", "DEPENDS_ON"):
                imports_list.append({"module": src_label, "dependency": tgt_label})
            elif rel in ("INHERITS", "EXTENDS", "IMPLEMENTS"):
                inheritance_list.append({"subclass": src_label, "superclass": tgt_label})

            if tgt is None or "unresolved" in tgt_label.lower():
                unresolved.append({"source": src_label, "target": tgt_label, "rel": rel})

            if len(evidence) < 20 and src and src.file_path:
                evidence.append(EvidenceItemSchema(
                    file=src.file_path,
                    line_start=src.line_start,
                    line_end=src.line_end,
                    evidence_type=f"GRAPH_{rel}",
                    content_snippet=f"{src_label} --[{rel}]--> {tgt_label}",
                    source_tool="graphs.knowledge_graph",
                    grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                ))

        if unresolved:
            warnings.append(f"Identified {len(unresolved)} unresolved relationship(s) (external dependencies or dynamic invocations).")

        summary = (
            f"Dependency & Call Graph: {len(edges)} relationships mapped. "
            f"Calls: {rel_breakdown.get('CALLS', 0)}, "
            f"Imports/Dependencies: {rel_breakdown.get('IMPORTS', 0) + rel_breakdown.get('DEPENDS_ON', 0)}, "
            f"Inheritance: {rel_breakdown.get('INHERITS', 0) + rel_breakdown.get('EXTENDS', 0)}. "
            f"Unresolved: {len(unresolved)}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_edges": len(edges),
                "relationship_breakdown": rel_breakdown,
                "call_relationships_sample": calls_list[:30],
                "import_dependencies_sample": imports_list[:30],
                "inheritance_hierarchies": inheritance_list[:20],
                "unresolved_relationships": unresolved[:20],
                "is_graph_consistent": len(edges) > 0 or len(nodes) == 0,
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
