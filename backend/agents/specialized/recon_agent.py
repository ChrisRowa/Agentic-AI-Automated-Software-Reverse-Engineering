"""
Agent 1: Repository Reconnaissance Agent
Inspects repository structure, identifies programming languages, frameworks,
configuration files, entry points, complexity metrics, and unsupported files.
Reuses backend/analysis/discovery.py.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.agents.base import (
    BaseSpecializedAgent, BaseAgentInput, BaseAgentOutput,
    AgentStatusEnum, GroundingTypeEnum, EvidenceItemSchema,
    AgentExecutionMetadata,
)
from backend.agents.state import CommonAgentState
from backend.models.database import Project, RepositoryFile
from backend.analysis.discovery import scan_repository, DEEPLY_SUPPORTED
from backend.core.config import settings


class RepositoryReconnaissanceAgent(BaseSpecializedAgent):
    """
    AGENT 1 – Repository Reconnaissance Agent
    Defined Responsibility:
    - Inspect repository structure
    - Identify programming languages and distribution
    - Identify frameworks and package configurations
    - Detect application entry points
    - Estimate repository complexity and size
    - Identify unsupported or excluded files
    """

    @property
    def agent_id(self) -> str:
        return "repo-recon-agent"

    @property
    def agent_name(self) -> str:
        return "Repository Reconnaissance Agent"

    @property
    def description(self) -> str:
        return "Inspects repository structure, languages, frameworks, entry points, and complexity."

    @property
    def required_tools(self) -> List[str]:
        return ["discovery.scan_repository", "database.RepositoryFile"]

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

        repo_path = Path(settings.workspace_dir) / project_id / "repo"
        evidence: List[EvidenceItemSchema] = []
        warnings: List[str] = []

        if not repo_path.exists():
            # Fallback to database files if extracted workspace is missing
            db_files = (await db.execute(
                select(RepositoryFile).where(RepositoryFile.project_id == project_id)
            )).scalars().all()

            if not db_files:
                return BaseAgentOutput(
                    agent_id=self.agent_id,
                    agent_name=self.agent_name,
                    status=AgentStatusEnum.COMPLETED,
                    summary="Repository is empty: 0 files discovered.",
                    data={
                        "total_files": 0,
                        "languages": {},
                        "frameworks": [],
                        "entry_points": [],
                        "complexity_estimate": "NONE",
                        "unsupported_files": [],
                    },
                    evidence=[],
                    warnings=["No files found on disk or database for project"],
                    metadata=metadata,
                )

            # Synthesize from database records
            languages = {}
            for f in db_files:
                lang = f.language or "Unknown"
                languages[lang] = languages.get(lang, 0) + 1
                if len(evidence) < 15:
                    evidence.append(EvidenceItemSchema(
                        file=f.file_path,
                        evidence_type="FILE_INVENTORY",
                        content_snippet=f"File: {f.file_path} ({lang}, {f.total_lines} lines)",
                        source_tool="database.RepositoryFile",
                        grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                    ))

            total_files = len(db_files)
            total_lines = sum(f.total_lines or 0 for f in db_files)
            complexity = "LOW" if total_lines < 2000 else "MEDIUM" if total_lines < 20000 else "HIGH"

            return BaseAgentOutput(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                status=AgentStatusEnum.COMPLETED,
                summary=f"Discovered {total_files} files across {len(languages)} languages ({total_lines:,} lines of code).",
                data={
                    "total_files": total_files,
                    "total_lines": total_lines,
                    "languages": languages,
                    "frameworks": project.detected_frameworks or [],
                    "entry_points": [],
                    "complexity_estimate": complexity,
                    "deeply_supported_languages": [l for l in languages if l in DEEPLY_SUPPORTED],
                    "unsupported_files": [],
                },
                evidence=evidence,
                warnings=warnings,
                metadata=metadata,
            )

        # Run full deterministic discovery scanner on disk repository
        scan_res = scan_repository(str(repo_path))

        # Build evidence items
        for cf in scan_res.get("configs", [])[:5]:
            evidence.append(EvidenceItemSchema(
                file=cf.get("path", ""),
                evidence_type="CONFIGURATION_FILE",
                content_snippet=f"Config: {cf.get('name')} for {cf.get('type')}",
                source_tool="discovery.scan_repository",
                grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
            ))

        for ep in scan_res.get("entry_points", [])[:5]:
            evidence.append(EvidenceItemSchema(
                file=ep.get("path", ""),
                evidence_type="ENTRY_POINT",
                content_snippet=f"Entry point ({ep.get('type')}): {ep.get('path')}",
                source_tool="discovery.scan_repository",
                grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
            ))

        total_files = scan_res.get("total_files", 0)
        total_lines = scan_res.get("total_lines", 0)
        complexity = "LOW" if total_lines < 2000 else "MEDIUM" if total_lines < 20000 else "HIGH"

        unsupported = scan_res.get("unsupported_files", [])
        if unsupported:
            warnings.append(f"{len(unsupported)} files have unsupported extensions for deep AST analysis.")

        summary = (
            f"Repository Reconnaissance: {total_files} files scanned, {total_lines:,} total lines. "
            f"Primary languages: {', '.join(list(scan_res.get('languages', {}).keys())[:3]) or 'None'}. "
            f"Complexity estimated as {complexity}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_files": total_files,
                "total_lines": total_lines,
                "languages": scan_res.get("languages", {}),
                "frameworks": scan_res.get("frameworks", []),
                "configs": [c.get("name") for c in scan_res.get("configs", [])],
                "entry_points": scan_res.get("entry_points", []),
                "complexity_estimate": complexity,
                "deeply_supported_languages": scan_res.get("deeply_supported_languages", []),
                "unsupported_files": unsupported[:20],
            },
            evidence=evidence,
            warnings=warnings,
            metadata=metadata,
        )
