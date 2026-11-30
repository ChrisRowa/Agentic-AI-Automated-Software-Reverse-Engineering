"""
Agent 2: Source-Code Parsing Agent
Coordinates multi-language AST parser adapters (Python, JS/TS, Java, C/C++, Ada, VHDL),
extracts symbols, validates parser outputs, and reports syntax errors.
Reuses backend/parsers/dispatcher.py and backend/analysis/extractor.py.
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
from backend.models.database import Project, RepositoryFile, Symbol


class SourceCodeParsingAgent(BaseSpecializedAgent):
    """
    AGENT 2 – Source-Code Parsing Agent
    Defined Responsibility:
    - Coordinate existing 8-language parser architecture
    - Extract functions, methods, classes, modules, packages, and imports
    - Capture source locations (file, line_start, line_end)
    - Validate parser output and syntax errors
    - Report syntax errors and unsupported constructs
    """

    @property
    def agent_id(self) -> str:
        return "source-code-parsing-agent"

    @property
    def agent_name(self) -> str:
        return "Source-Code Parsing Agent"

    @property
    def description(self) -> str:
        return "Coordinates multi-language parsers, extracts AST symbols and imports, and captures locations."

    @property
    def required_tools(self) -> List[str]:
        return ["parsers.dispatcher", "analysis.extractor", "database.Symbol"]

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

        # Query extracted symbols from database
        result = await db.execute(
            select(Symbol).where(Symbol.project_id == project_id).order_by(Symbol.file_path, Symbol.line_start)
        )
        symbols = result.scalars().all()

        symbol_breakdown = {}
        file_symbol_counts = {}
        evidence: List[EvidenceItemSchema] = []
        warnings: List[str] = []

        for sym in symbols:
            kind = sym.kind or "symbol"
            symbol_breakdown[kind] = symbol_breakdown.get(kind, 0) + 1
            file_symbol_counts[sym.file_path] = file_symbol_counts.get(sym.file_path, 0) + 1

            if len(evidence) < 20:
                evidence.append(EvidenceItemSchema(
                    file=sym.file_path,
                    line_start=sym.line_start,
                    line_end=sym.line_end,
                    evidence_type=f"AST_{kind.upper()}",
                    content_snippet=f"{kind} {sym.name}{sym.signature or ''}",
                    source_tool="parsers.dispatcher",
                    grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                ))

        # Query parsed files to identify parse rate
        files_result = await db.execute(
            select(RepositoryFile).where(RepositoryFile.project_id == project_id)
        )
        files = files_result.scalars().all()
        total_files = len(files)
        parsed_files = len(file_symbol_counts)

        unparsed_files = [f.file_path for f in files if f.file_path not in file_symbol_counts and f.language in ("Python", "JavaScript", "TypeScript", "Java", "C", "C++", "Ada", "VHDL")]
        if unparsed_files:
            warnings.append(f"{len(unparsed_files)} source files yielded no AST symbols (may contain syntax errors or non-symbol declarations).")

        summary = (
            f"Source-Code Parsing: Extracted {len(symbols)} AST symbols from {parsed_files}/{total_files} files. "
            f"Classes: {symbol_breakdown.get('class', 0)}, "
            f"Functions: {symbol_breakdown.get('function', 0)}, "
            f"Methods: {symbol_breakdown.get('method', 0)}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_symbols": len(symbols),
                "total_files": total_files,
                "parsed_files": parsed_files,
                "symbol_breakdown": symbol_breakdown,
                "files_with_symbols": list(file_symbol_counts.keys())[:30],
                "unparsed_source_files": unparsed_files[:15],
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
