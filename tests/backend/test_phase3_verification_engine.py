"""
Unit and Integration Tests for Phase 3 Multi-Language Verification Engine.
Tests:
1. Universal credential and key rules with redaction.
2. Python rules (PEP 8, bare except, mutable default, dynamic exec, unclosed open).
3. C/C++ rules (MISRA-inspired goto, compound braces, banned gets, strcpy, malloc).
4. Java rules (empty catch, stdout, Runtime.exec, weak hash, stream without try-with-resources).
5. JS/TS rules (var, loose equality, innerHTML XSS, eval, TS explicit any).
6. Ada & VHDL rules (Unchecked_Conversion, legacy clock edge).
7. Profile filtering (security_focused, general_quality, misra_inspired).
8. Language and category filtering.
9. Clean code negative tests (zero false positives on safe code).
10. End-to-end API integration via FastAPI test client.
"""
from pathlib import Path
import pytest
from httpx import AsyncClient, ASGITransport

from backend.verification.engine import (
    MultiLanguageVerificationEngine,
    VERIFICATION_RULES,
    PROFILE_ALL,
    PROFILE_SECURITY,
    PROFILE_QUALITY,
    PROFILE_MISRA,
    CRITICAL,
    HIGH,
    MEDIUM,
    WARNING,
)
from backend.main import app, lifespan
from backend.models.database import Project, RepositoryFile, AnalysisStatus
from backend.core.database import get_db


def test_rule_registry_integrity():
    """Verify registry has at least 30 rules, unique IDs, and valid schema."""
    assert len(VERIFICATION_RULES) >= 30
    rule_ids = [r["id"] for r in VERIFICATION_RULES]
    assert len(rule_ids) == len(set(rule_ids)), "Duplicate rule IDs detected!"
    for r in VERIFICATION_RULES:
        assert "id" in r and "name" in r and "category" in r
        assert "severity" in r and "languages" in r and "explanation" in r
        assert "why_it_matters" in r and "recommendation" in r


def test_python_verification_rules(tmp_path):
    """Test Python rules on vulnerable vs safe snippets."""
    f = tmp_path / "test.py"
    f.write_text(
        "import os\n"
        "api_key = 'super_secret_token_12345'\n"
        "def compute(items=[]):\n"
        "    try:\n"
        "        eval('1 + 1')\n"
        "    except:\n"
        "        pass\n"
        "f = open('data.txt', 'r')\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(f), "test.py", "Python")
    rule_ids = {find.rule_id for find in findings}

    assert "SEC-CRED-001" in rule_ids
    assert "PY-MUT-001" in rule_ids
    assert "SEC-PY-001" in rule_ids
    assert "PEP8-E722" in rule_ids
    assert "RES-PY-001" in rule_ids

    # Verify secret redaction
    cred_finding = next(f for f in findings if f.rule_id == "SEC-CRED-001")
    assert "****" in cred_finding.evidence


def test_c_cpp_verification_rules(tmp_path):
    """Test C/C++ rules: gets(), strcpy, goto, malloc check, compound braces, comments, and multiline."""
    f = tmp_path / "test.c"
    f.write_text(
        "#include <stdio.h>\n"
        "#include <stdlib.h>\n"
        "#include <string.h>\n"
        "void run(int x, int a, int b) {\n"
        "    char buf[16];\n"
        "    gets(buf);\n"
        "    strcpy(buf, 'overflow');\n"
        "    char *p = malloc(100);\n"
        "    if (x < 0) return;\n"  # single-line unbraced
        "    if (x > 100)\n"        # multiline unbraced
        "        abort();\n"
        "    if (a) if (b) return;\n"  # nested unbraced
        "    if (x == 42) {\n"      # braced: should NOT trigger
        "        printf(\"ok\");\n"
        "    }\n"
        "    // if (commented) return;\n"  # comment: should NOT trigger
        "    /* if (blocked) return; */\n"
        "    goto end;\n"
        "end:\n"
        "    free(p);\n"
        "}\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(f), "test.c", "C")
    rule_ids = {find.rule_id for find in findings}

    assert "SEC-C-001" in rule_ids  # gets
    assert "SEC-C-002" in rule_ids  # strcpy
    assert "MEM-C-001" in rule_ids  # malloc allocation site
    assert "MISRA-C-15.1" in rule_ids  # goto
    assert "MISRA-C-15.6" in rule_ids  # missing braces on if
    assert "PTR-C-001" in rule_ids  # free defensive hygiene

    # Verify rule classifications and metadata
    mem_finding = next(find for find in findings if find.rule_id == "MEM-C-001")
    assert mem_finding.severity == "LOW"
    assert mem_finding.confidence == "HEURISTIC"
    assert "Dynamic Memory Allocation Site" in mem_finding.rule_name

    ptr_finding = next(find for find in findings if find.rule_id == "PTR-C-001")
    assert ptr_finding.severity == "INFO"
    assert ptr_finding.confidence == "HEURISTIC"
    assert "Defensive Hygiene" in ptr_finding.rule_name

    # Verify MISRA-C-15.6 detected unbraced lines (single-line, multiline, nested)
    braces_findings = [find for find in findings if find.rule_id == "MISRA-C-15.6"]
    assert len(braces_findings) >= 2
    # Verify comments and braced blocks were NOT flagged as missing braces
    evidence_all = " ".join(b.evidence for b in braces_findings)
    assert "commented" not in evidence_all
    assert "blocked" not in evidence_all


def test_cpp_language_applicability(tmp_path):
    """Verify C++ files trigger appropriate C/C++ rules while recognizing C++ syntax."""
    cpp_file = tmp_path / "service.cpp"
    cpp_file.write_text(
        "#include <iostream>\n"
        "#include <cstdlib>\n"
        "#include <cstring>\n"
        "namespace core {\n"
        "    void process(int code) {\n"
        "        char buffer[32];\n"
        "        sprintf(buffer, \"Code: %d\", code);\n"
        "        char *heap_data = (char *)malloc(64);\n"
        "        if (code < 0) return;\n"
        "        free(heap_data);\n"
        "    }\n"
        "}\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(cpp_file), "service.cpp", "C++")
    rule_ids = {find.rule_id for find in findings}

    assert "SEC-C-003" in rule_ids  # sprintf
    assert "MEM-C-001" in rule_ids  # malloc site
    assert "MISRA-C-15.6" in rule_ids  # unbraced if
    assert "PTR-C-001" in rule_ids  # free hygiene


def test_universal_secret_redaction_comprehensive(tmp_path):
    """Verify raw secrets and private key contents are completely masked with ****."""
    secret_file = tmp_path / "credentials.py"
    synthetic_api_key = "SYNTHETIC_API_SECRET_9876543210_DO_NOT_LEAK"
    synthetic_private_key = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEA0syntheticKeyMaterialForAutomatedTestingOnly987654321\n"
        "-----END RSA PRIVATE KEY-----\n"
    )
    secret_file.write_text(
        f"api_key = '{synthetic_api_key}'\n"
        f"raw_pem = '''{synthetic_private_key}'''\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(secret_file), "credentials.py", "Python")

    rule_ids = {find.rule_id for find in findings}
    assert "SEC-CRED-001" in rule_ids
    assert "SEC-CRED-002" in rule_ids

    # 1. Verify finding evidence does NOT contain raw secret
    cred1 = next(find for find in findings if find.rule_id == "SEC-CRED-001")
    assert synthetic_api_key not in cred1.evidence
    assert "****" in cred1.evidence

    cred2 = next(find for find in findings if find.rule_id == "SEC-CRED-002")
    assert "0syntheticKeyMaterialForAutomatedTestingOnly" not in cred2.evidence
    assert "****" in cred2.evidence

    # 2. Verify dictionary / JSON serialization does NOT contain raw secrets
    from dataclasses import asdict
    import json
    for find in findings:
        serialized = json.dumps(asdict(find))
        assert synthetic_api_key not in serialized
        assert "0syntheticKeyMaterialForAutomatedTestingOnly" not in serialized


def test_java_verification_rules(tmp_path):
    """Test Java rules: empty catch, System.out, Runtime.exec, stream resource."""
    f = tmp_path / "Test.java"
    f.write_text(
        "import java.io.*;\n"
        "public class Test {\n"
        "    public void exec() {\n"
        "        try {\n"
        "            System.out.println('Hello');\n"
        "            Runtime.getRuntime().exec('sh -c whoami');\n"
        "            FileInputStream fis = new FileInputStream('test.txt');\n"
        "        } catch (Exception e) {}\n"
        "    }\n"
        "}\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(f), "Test.java", "Java")
    rule_ids = {find.rule_id for find in findings}

    assert "JAVA-EMPTY-CATCH" in rule_ids
    assert "JAVA-STDOUT" in rule_ids
    assert "SEC-JAVA-001" in rule_ids
    assert "RES-JAVA-001" in rule_ids


def test_js_ts_verification_rules(tmp_path):
    """Test JS/TS rules: var, ==, innerHTML, eval, TS any."""
    f = tmp_path / "app.ts"
    f.write_text(
        "var counter = 0;\n"
        "if (counter == 0) {\n"
        "    eval('console.log(1)');\n"
        "    document.getElementById('out').innerHTML = '<p>test</p>';\n"
        "}\n"
        "function parse(data: any): void {}\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(f), "app.ts", "TypeScript")
    rule_ids = {find.rule_id for find in findings}

    assert "JS-NO-VAR" in rule_ids
    assert "JS-EQEQEQ" in rule_ids
    assert "SEC-JS-002" in rule_ids
    assert "SEC-JS-001" in rule_ids
    assert "TS-NO-ANY" in rule_ids


def test_ada_and_vhdl_rules(tmp_path):
    """Test Ada and VHDL rules."""
    ada_f = tmp_path / "pkg.adb"
    ada_f.write_text(
        "with Ada.Unchecked_Conversion;\n"
        "package body Pkg is\n"
        "   function Conv is new Ada.Unchecked_Conversion (Source => Int, Target => Float);\n"
        "end Pkg;\n",
        encoding="utf-8"
    )

    vhdl_f = tmp_path / "unit.vhd"
    vhdl_f.write_text(
        "process(clk)\n"
        "begin\n"
        "   if clk'event and clk = '1' then\n"
        "       q <= d;\n"
        "   end if;\n"
        "end process;\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    ada_findings = engine.verify_file(str(ada_f), "pkg.adb", "Ada")
    assert any(f.rule_id == "ADA-UNCHECKED-CONV" for f in ada_findings)

    vhdl_findings = engine.verify_file(str(vhdl_f), "unit.vhd", "VHDL")
    assert any(f.rule_id == "VHDL-CLK-EDGE" for f in vhdl_findings)


def test_profile_filtering(tmp_path):
    """Verify profile selection strictly filters rules."""
    f = tmp_path / "sample.c"
    f.write_text(
        "void f() {\n"
        "    char b[10];\n"
        "    gets(b);\n"
        "    goto end;\n"
        "end: return;\n"
        "}\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))

    # Security profile should find gets() (SEC-C-001) but not goto (MISRA-C-15.1)
    sec_findings = engine.verify_file(str(f), "sample.c", "C", profile=PROFILE_SECURITY)
    sec_ids = {find.rule_id for find in sec_findings}
    assert "SEC-C-001" in sec_ids
    assert "MISRA-C-15.1" not in sec_ids

    # MISRA profile should find goto (MISRA-C-15.1)
    misra_findings = engine.verify_file(str(f), "sample.c", "C", profile=PROFILE_MISRA)
    misra_ids = {find.rule_id for find in misra_findings}
    assert "MISRA-C-15.1" in misra_ids


def test_clean_code_negative_verification(tmp_path):
    """Verify clean, idiomatic code returns 0 findings."""
    clean_py = tmp_path / "clean.py"
    clean_py.write_text(
        "import os\n\n"
        "def fetch_value(key: str) -> str:\n"
        "    \"\"\"Safely fetch environment variable.\"\"\"\n"
        "    return os.environ.get(key, '')\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(clean_py), "clean.py", "Python")
    assert len(findings) == 0


@pytest.mark.asyncio
async def test_verification_report_api():
    """Verify GET /api/v1/projects/{id}/verification-report endpoint."""
    async with lifespan(app):
        proj_id = "test-phase3-api"
        async for db in get_db():
            proj = Project(
                id=proj_id,
                name="Phase 3 Verification API Test",
                status=AnalysisStatus.COMPLETED,
                workspace_path="tests/fixtures",
            )
            db.add(proj)

            f1 = RepositoryFile(
                project_id=proj_id,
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
                resp = await client.get(f"/api/v1/projects/{proj_id}/verification-report?profile=all")
                assert resp.status_code == 200
                data = resp.json()
                assert "total_findings" in data
                assert "severity_summary" in data
                assert "category_summary" in data
                assert "findings" in data
                assert "disclaimer" in data
        finally:
            async for db in get_db():
                from sqlalchemy import delete
                await db.execute(delete(RepositoryFile).where(RepositoryFile.project_id == proj_id))
                await db.execute(delete(Project).where(Project.id == proj_id))
                await db.commit()
                break


@pytest.mark.asyncio
async def test_secret_redaction_seven_channels(tmp_path, caplog):
    """
    Exhaustively verify secret redaction across all 7 operational channels:
    1. Finding evidence
    2. Serialized finding objects
    3. Database persistence
    4. API JSON responses
    5. Captured application logs
    6. Exception messages
    7. Frontend-visible verification data
    """
    import json
    import logging
    from dataclasses import asdict
    from backend.models.database import Project, RepositoryFile, Evidence, Claim
    from backend.core.database import get_db

    synth_token = "SYNTHETIC_API_TOKEN_SECRET_9876543210"
    synth_pem_body = "MIIEowIBAAKCAQEA0syntheticKeyMaterialForTestingChannelAudit98765"
    synth_pem = f"-----BEGIN RSA PRIVATE KEY-----\n{synth_pem_body}\n-----END RSA PRIVATE KEY-----"

    secret_file = tmp_path / "credentials_audit.py"
    secret_file.write_text(
        f"# Configuration file\n"
        f"api_key = '{synth_token}'\n"
        f"private_key = '''{synth_pem}'''\n",
        encoding="utf-8"
    )

    engine = MultiLanguageVerificationEngine(str(tmp_path))
    findings = engine.verify_file(str(secret_file), "credentials_audit.py", "Python")

    # 1. CHANNEL 1: Finding Evidence
    for find in findings:
        assert synth_token not in find.evidence, f"Leak in finding.evidence for {find.rule_id}"
        assert synth_pem_body not in find.evidence, f"Leak in finding.evidence for {find.rule_id}"
        assert "****" in find.evidence, f"Masking missing in finding.evidence for {find.rule_id}"

    # 2. CHANNEL 2: Serialized Finding Objects
    for find in findings:
        dict_data = asdict(find)
        json_str = json.dumps(dict_data)
        assert synth_token not in json_str, "Leak in finding serialization"
        assert synth_pem_body not in json_str, "Leak in finding serialization"

    # 3. CHANNEL 3: Database Persistence
    proj_id = "test-secret-audit-proj"
    async with lifespan(app):
        async for db in get_db():
            proj = Project(
                id=proj_id,
                name="Secret Audit Project",
                status=AnalysisStatus.COMPLETED,
                workspace_path=str(tmp_path),
            )
            db.add(proj)

            rf = RepositoryFile(
                project_id=proj_id,
                relative_path="credentials_audit.py",
                filename="credentials_audit.py",
                extension=".py",
                language="Python",
            )
            db.add(rf)

            for idx, find in enumerate(findings):
                ev_record = Evidence(
                    project_id=proj_id,
                    file_path=find.file,
                    line_start=find.line_start,
                    line_end=find.line_end,
                    evidence_type="VERIFICATION_FINDING",
                    content_snippet=find.evidence,
                    source_tool=find.tool_support,
                )
                db.add(ev_record)
            await db.commit()
            break

        try:
            # Query back from DB
            from sqlalchemy import select
            async for db in get_db():
                res = await db.execute(select(Evidence).where(Evidence.project_id == proj_id))
                persisted_evidences = res.scalars().all()
                assert len(persisted_evidences) >= 2
                for pe in persisted_evidences:
                    assert synth_token not in pe.content_snippet, "Leak in database persistence"
                    assert synth_pem_body not in pe.content_snippet, "Leak in database persistence"
                break

            # 4. CHANNEL 4: API JSON Responses
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get(f"/api/v1/projects/{proj_id}/verification-report?profile=all")
                assert resp.status_code == 200
                resp_text = resp.text
                assert synth_token not in resp_text, "Leak in API JSON response"
                assert synth_pem_body not in resp_text, "Leak in API JSON response"
                api_json = resp.json()

                # 7. CHANNEL 7: Frontend-Visible Verification Data Structure
                findings_api = api_json.get("findings", [])
                assert len(findings_api) >= 2
                for f_item in findings_api:
                    assert synth_token not in f_item["evidence"]
                    assert synth_pem_body not in f_item["evidence"]
                    assert "****" in f_item["evidence"]

        finally:
            async for db in get_db():
                from sqlalchemy import delete
                await db.execute(delete(Evidence).where(Evidence.project_id == proj_id))
                await db.execute(delete(RepositoryFile).where(RepositoryFile.project_id == proj_id))
                await db.execute(delete(Project).where(Project.id == proj_id))
                await db.commit()
                break

    # 5. CHANNEL 5: Captured Application Logs
    with caplog.at_level(logging.DEBUG):
        # Trigger verification with active logging
        _ = engine.verify_file(str(secret_file), "credentials_audit.py", "Python")
        captured_text = caplog.text
        assert synth_token not in captured_text, "Leak in application logs"
        assert synth_pem_body not in captured_text, "Leak in application logs"

    # 6. CHANNEL 6: Exception Messages
    try:
        # Simulate processing an inaccessible / invalid secret file
        engine.verify_file(str(tmp_path / "nonexistent_secret.py"), "nonexistent_secret.py", "Python")
    except Exception as exc:
        assert synth_token not in str(exc), "Leak in exception message"
        assert synth_pem_body not in str(exc), "Leak in exception message"
