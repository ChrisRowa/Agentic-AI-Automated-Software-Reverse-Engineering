"""
Tests for Security and Coding Standards API endpoints.
Verifies GET /projects/{id}/security and GET /projects/{id}/coding-standards.
"""
import pytest
from httpx import AsyncClient, ASGITransport
from backend.main import app, lifespan
from backend.models.database import Project, RepositoryFile, AnalysisStatus
from backend.core.database import get_db


@pytest.mark.asyncio
async def test_security_and_coding_standards_endpoints():
    """Verify security and standards endpoints return structured responses."""
    async with lifespan(app):
        # Obtain db session using the initialized dependency
        async for db in get_db():
            proj = Project(
                id="test-sec-proj",
                name="Security Test Project",
                status=AnalysisStatus.COMPLETED,
                workspace_path="tests/fixtures",
            )
            db.add(proj)

            f1 = RepositoryFile(
                project_id="test-sec-proj",
                relative_path="multilang/sample.py",
                filename="sample.py",
                extension=".py",
                language="Python",
            )
            db.add(f1)
            await db.commit()
            break

        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Test /security
                sec_resp = await client.get("/api/v1/projects/test-sec-proj/security")
                assert sec_resp.status_code == 200
                sec_data = sec_resp.json()
                assert "total_findings" in sec_data
                assert "severity_summary" in sec_data
                assert "findings" in sec_data

                # 2. Test /coding-standards
                std_resp = await client.get("/api/v1/projects/test-sec-proj/coding-standards")
                assert std_resp.status_code == 200
                std_data = std_resp.json()
                assert "total_violations" in std_data
                assert "severity_summary" in std_data
                assert "disclaimer" in std_data
        finally:
            async for db in get_db():
                from sqlalchemy import delete
                await db.execute(delete(RepositoryFile).where(RepositoryFile.project_id == "test-sec-proj"))
                await db.execute(delete(Project).where(Project.id == "test-sec-proj"))
                await db.commit()
                break
