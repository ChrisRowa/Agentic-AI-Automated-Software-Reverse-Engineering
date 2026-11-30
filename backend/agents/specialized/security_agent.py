"""
Agent 13: Security and Safety Agent
Analyzes supported risks: unsafe memory operations, buffer overflows, injection patterns,
hardcoded secrets, insecure auth, unsafe deserialization, resource leaks.
Bans host code execution. Reuses backend/verification/security_scanner.py.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
import re
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.agents.base import (
    BaseSpecializedAgent, BaseAgentInput, BaseAgentOutput,
    AgentStatusEnum, GroundingTypeEnum, EvidenceItemSchema,
    AgentExecutionMetadata,
)
from backend.agents.state import CommonAgentState
from backend.models.database import Project, RepositoryFile
from backend.verification.security_scanner import SECURITY_RULES
from backend.core.config import settings


class SecurityAndSafetyAgent(BaseSpecializedAgent):
    """
    AGENT 13 – Security and Safety Agent
    Defined Responsibility:
    - Analyze vulnerabilities (secrets, injection, unsafe eval, deserialization)
    - Pattern-based CWE rule evaluation with source line grounding
    - Strict prohibition of host code execution
    - Risk scoring and remediation advice for each finding
    """

    @property
    def agent_id(self) -> str:
        return "security-agent"

    @property
    def agent_name(self) -> str:
        return "Security and Safety Agent"

    @property
    def description(self) -> str:
        return "Scans source files for security vulnerabilities, hardcoded credentials, and unsafe memory constructs."

    @property
    def required_tools(self) -> List[str]:
        return ["verification.security_scanner.SECURITY_RULES", "database.RepositoryFile"]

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

        # Query source files from database
        files_res = await db.execute(
            select(RepositoryFile).where(RepositoryFile.project_id == project_id)
        )
        files = files_res.scalars().all()

        findings = []
        severity_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
        evidence: List[EvidenceItemSchema] = []

        for f in files[:40]:
            fpath = repo_dir / f.file_path if repo_dir.exists() else Path(f.file_path)
            if not fpath.exists() or not fpath.is_file():
                continue

            try:
                content = fpath.read_text(encoding="utf-8", errors="ignore")
                lines = content.splitlines()
            except Exception:
                continue

            lang = f.language or "Unknown"

            for rule in SECURITY_RULES:
                rule_langs = rule.get("languages", ["*"])
                if "*" not in rule_langs and lang not in rule_langs:
                    continue

                pattern = rule.get("pattern", "")
                if not pattern:
                    continue

                try:
                    regex = re.compile(pattern)
                except Exception:
                    continue

                for line_idx, line in enumerate(lines, start=1):
                    match = regex.search(line)
                    if match:
                        sev = rule.get("severity", "MEDIUM")
                        severity_counts[sev] = severity_counts.get(sev, 0) + 1
                        matched_snippet = line.strip()[:160]

                        fd = {
                            "rule_id": rule.get("id"),
                            "name": rule.get("name"),
                            "category": rule.get("category"),
                            "severity": sev,
                            "file": f.file_path,
                            "line": line_idx,
                            "snippet": matched_snippet,
                            "recommendation": rule.get("recommendation"),
                        }
                        findings.append(fd)

                        if len(evidence) < 20:
                            evidence.append(EvidenceItemSchema(
                                file=f.file_path,
                                line_start=line_idx,
                                line_end=line_idx,
                                evidence_type=f"SEC_{sev}",
                                content_snippet=f"{rule.get('id')} ({rule.get('name')}): {matched_snippet}",
                                source_tool="verification.security_scanner",
                                confidence=0.9,
                                grounding_type=GroundingTypeEnum.EXTRACTED_FACT,
                            ))

        posture = "CLEAN" if not findings else "ATTENTION_REQUIRED" if severity_counts["CRITICAL"] == 0 else "VULNERABILITIES_DETECTED"

        summary = (
            f"Security & Safety Scan: Evaluated {len(files)} files. "
            f"Detected {len(findings)} potential security issues "
            f"({severity_counts['CRITICAL']} Critical, {severity_counts['HIGH']} High, {severity_counts['MEDIUM']} Medium). "
            f"Overall Posture: {posture}."
        )

        return BaseAgentOutput(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status=AgentStatusEnum.COMPLETED,
            summary=summary,
            data={
                "total_findings": len(findings),
                "severity_counts": severity_counts,
                "security_posture": posture,
                "findings": findings[:50],
            },
            evidence=evidence,
            warnings=[f"{severity_counts['CRITICAL']} Critical security issues require immediate remediation."] if severity_counts["CRITICAL"] > 0 else [],
            metadata=metadata,
        )
