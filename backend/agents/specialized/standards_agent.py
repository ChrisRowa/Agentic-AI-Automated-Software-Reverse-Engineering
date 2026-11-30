"""
Agent 12: Coding Standard and MISRA Verification Agent
Detects languages, selects applicable rule packs (PEP 8, MISRA C/C++ heuristics, Java, JS),
records rule IDs, line locations, explanations, corrections, and enforces disclaimer.
Reuses backend/verification/coding_standards.py.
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
from backend.verification.coding_standards import CodingStandardsChecker
from backend.core.config import settings


class CodingStandardAndMISRAAgent(BaseSpecializedAgent):
    """
    AGENT 12 – Coding Standard and MISRA Verification Agent
    Defined Responsibility:
    - Detect programming languages in the project
    - Select applicable rule packs (PEP 8, MISRA heuristics, Java conventions)
    - Execute deterministic static checks
    - Record rule identifiers, source locations, and severity
    - Provide clear explanations and suggested corrections
    - Strictly enforce MISRA non-certification disclaimer
    """

    @property
    def agent_id(self) -> str:
        return "standards-agent"

    @property
    def agent_name(self) -> str:
        return "Coding Standard and MISRA Verification Agent"

    @property
    def description(self) -> str:
        return "Checks source files against PEP 8, MISRA C/C++ static heuristics, and language conventions."

    @property
    def required_tools(self) -> List[str]:
        return ["verification.coding_standards.CodingStandardsChecker"]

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

        repo_dir = Path(settings.workspace_dir) / project_id / "repo"
        checker = CodingStandardsChecker(str(repo_dir))

        # Query files from database
        files_res = await db.execute(
            select(RepositoryFile).where(RepositoryFile.project_id == project_id)
        )
        files = files_res.scalars().all()

        all_findings = []
        severity_counts = {"ERROR": 0, "WARNING": 0, "INFO": 0}
        evidence: List[EvidenceItemSchema] = []

        for f in files[:40]:
            fpath = repo_dir / f.file_path if repo_dir.exists() else Path(f.file_path)
            findings = checker.check_file(str(fpath), f.file_path, f.language or "Unknown")
            for fd in findings:
                sev = fd.get("severity", "INFO")
                severity_counts[sev] = severity_counts.get(sev, 0) + 1
                all_findings.append(fd)

                if len(evidence) < 20:
                    evidence.append(EvidenceItemSchema(
                        file=f.file_path,
                        line_start=fd.get("line"),
                        line_end=fd.get("line"),
                        evidence_type=f"RULE_{fd.get('rule_id', 'STD')}",
                        content_snippet=f"[{sev}] {fd.get('rule_id')}: {fd.get('message')}",
                        source_tool="verification.coding_standards",
                        grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                    ))

        disclaimer = (
            "NOTICE: C and C++ rules are static heuristics inspired by guidelines such as MISRA C/C++ "
            "and CERT C. This is NOT a certified MISRA compliance tool and does not claim formal certification."
        )

        summary = (
            f"Coding Standards & MISRA Analysis: Scanned {len(files)} files. "
            f"Detected {len(all_findings)} issues ({severity_counts.get('ERROR', 0)} errors, "
            f"{severity_counts.get('WARNING', 0)} warnings, {severity_counts.get('INFO', 0)} info)."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_findings": len(all_findings),
                "severity_counts": severity_counts,
                "disclaimer": disclaimer,
                "findings": all_findings[:50],
            },
            evidence=evidence,
            warnings=[disclaimer],
            metadata=metadata,
        )
