"""
Comprehensive Test Suite for Import Detection and Import Relationship Analysis.

Validates all 12 required test scenarios:
1. Python standard-library imports:
   - `import os`, `import sys`, `import json`, `from pathlib import Path`
2. Python third-party imports:
   - `import numpy as np`, `import pandas as pd`, `import requests`
3. Python internal project imports:
   - `from models import User`, `from utils.helpers import format_date`, `from . import local_mod`
4. Python from-import statements:
   - `from math import sqrt, ceil`
5. Python aliased imports:
   - `import matplotlib.pyplot as plt`, `from datetime import datetime as dt`
6. Java imports:
   - `import java.util.List;`, `import java.util.ArrayList;`, `import com.example.model.User;`
   - `import com.example.util.*;`, `import static org.junit.Assert.assertEquals;`
7. JavaScript/TypeScript imports:
   - `import React from 'react';`, `import { useState, useEffect } from 'react';`
   - `import * as api from './api';`, `import { Button as CustomButton } from './components';`
   - `const fs = require('fs');`
8. Files without import statements (ensure 0 imports, no crash).
9. Invalid or unsupported source files (graceful handling, no crash).
10. Unresolved imports (classified as UNRESOLVED, not external).
11. Duplicate imports in same or across files (correct edge counts, unique symbols).
12. Multiple uploaded projects & Empty ZIP:
    - Verify project isolation: Project B cannot see Project A's imports.
    - Verify empty ZIP produces exactly 0 import records and empty graph.
"""

import io
import zipfile
import pytest
import httpx
from pathlib import Path

from backend.main import app
from backend.parsers.python_parser import PythonASTParser
from backend.parsers.java_parser import JavaParser
from backend.parsers.javascript_parser import JavaScriptParser
from backend.analysis.import_analyzer import (
    analyze_project_imports,
    classify_import,
)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60.0)


async def _post_upload(client: httpx.AsyncClient, url: str, files=None, data=None):
    req = client.build_request("POST", url, files=files, data=data)
    req.read()
    return await client.send(req)


async def _wait_for_project_terminal(client: httpx.AsyncClient, project_id: str, timeout_sec: int = 40):
    import asyncio
    for _ in range(timeout_sec * 2):
        r = await client.get(f"/api/v1/projects/{project_id}")
        assert r.status_code == 200
        p = r.json()
        if p["status"] in ("COMPLETED", "FAILED", "PARTIAL"):
            return p
        await asyncio.sleep(0.5)
    return p


# ─────────────────────────────────────────────────────────────────────────────
# UNIT TESTS: Language Parsers & AST Import Extraction
# ─────────────────────────────────────────────────────────────────────────────

def test_1_python_stdlib_imports(tmp_path):
    """Verify standard-library import extraction from Python AST."""
    code = """
import os
import sys
import json
from pathlib import Path
"""
    f = tmp_path / "main.py"
    f.write_text(code, encoding="utf-8")
    parser = PythonASTParser(file_path=str(f), relative_path="main.py")
    result = parser.parse()
    imports = result["imports"]

    assert len(imports) >= 4
    modules = {i["module"] for i in imports}
    assert "os" in modules
    assert "sys" in modules
    assert "json" in modules
    assert "pathlib" in modules

    path_imp = next(i for i in imports if i["module"] == "pathlib")
    assert path_imp["name"] == "Path"
    assert path_imp["type"] == "FROM"
    assert path_imp["is_stdlib"] is True


def test_2_python_third_party_imports(tmp_path):
    """Verify third-party import detection with aliases."""
    code = """
import numpy as np
import pandas as pd
import requests
"""
    f = tmp_path / "data.py"
    f.write_text(code, encoding="utf-8")
    parser = PythonASTParser(file_path=str(f), relative_path="data.py")
    result = parser.parse()
    imports = result["imports"]

    assert len(imports) == 3
    np_imp = next(i for i in imports if i["module"] == "numpy")
    assert np_imp["alias"] == "np"
    assert np_imp["type"] == "ALIASED"
    assert np_imp["is_stdlib"] is False

    pd_imp = next(i for i in imports if i["module"] == "pandas")
    assert pd_imp["alias"] == "pd"

    req_imp = next(i for i in imports if i["module"] == "requests")
    assert req_imp["alias"] is None
    assert req_imp["is_stdlib"] is False


def test_3_python_internal_imports(tmp_path):
    """Verify internal relative and absolute project imports."""
    code = """
from models import User
from utils.helpers import format_date
from . import local_mod
from ..parent import config
"""
    f = tmp_path / "user_service.py"
    f.write_text(code, encoding="utf-8")
    parser = PythonASTParser(file_path=str(f), relative_path="services/user_service.py")
    result = parser.parse()
    imports = result["imports"]

    assert len(imports) >= 4
    user_imp = next(i for i in imports if i["name"] == "User")
    assert user_imp["module"] == "models"
    assert user_imp["type"] == "FROM"

    helper_imp = next(i for i in imports if i["name"] == "format_date")
    assert helper_imp["module"] == "utils.helpers"

    rel_imp = next(i for i in imports if i.get("name") == "local_mod" or i.get("module") == "local_mod")
    assert rel_imp["is_relative"] is True
    assert rel_imp["level"] == 1

    parent_imp = next(i for i in imports if i["name"] == "config")
    assert parent_imp["is_relative"] is True
    assert parent_imp["level"] == 2


def test_4_python_from_import_multiple_symbols(tmp_path):
    """Verify extraction of multiple symbols from one import statement."""
    code = """
from math import sqrt, ceil
"""
    f = tmp_path / "calc.py"
    f.write_text(code, encoding="utf-8")
    parser = PythonASTParser(file_path=str(f), relative_path="calc.py")
    result = parser.parse()
    imports = result["imports"]

    assert len(imports) == 2
    symbols = {i["name"] for i in imports}
    assert symbols == {"sqrt", "ceil"}
    for imp in imports:
        assert imp["module"] == "math"
        assert imp["is_stdlib"] is True


def test_5_python_aliased_from_imports(tmp_path):
    """Verify aliased module and symbol imports."""
    code = """
import matplotlib.pyplot as plt
from datetime import datetime as dt
"""
    f = tmp_path / "plot.py"
    f.write_text(code, encoding="utf-8")
    parser = PythonASTParser(file_path=str(f), relative_path="plot.py")
    result = parser.parse()
    imports = result["imports"]

    assert len(imports) == 2
    plt_imp = next(i for i in imports if i["alias"] == "plt")
    assert plt_imp["module"] == "matplotlib.pyplot"

    dt_imp = next(i for i in imports if i["alias"] == "dt")
    assert dt_imp["module"] == "datetime"
    assert dt_imp["name"] == "datetime"
    assert dt_imp["is_stdlib"] is True


def test_6_java_imports(tmp_path):
    """Verify Java imports including wildcards, static, and package splitting."""
    code = """
package com.example.service;

import java.util.List;
import java.util.ArrayList;
import com.example.model.User;
import com.example.util.*;
import static org.junit.Assert.assertEquals;

public class UserService {}
"""
    f = tmp_path / "UserService.java"
    f.write_text(code, encoding="utf-8")
    parser = JavaParser(file_path=str(f), relative_path="UserService.java")
    result = parser.parse()
    imports = result["imports"]

    assert len(imports) >= 5
    list_imp = next(i for i in imports if i["name"] == "List")
    assert list_imp["module"] == "java.util"
    assert list_imp["is_stdlib"] is True

    user_imp = next(i for i in imports if i["name"] == "User")
    assert user_imp["module"] == "com.example.model"

    wild_imp = next(i for i in imports if i["type"] == "WILDCARD")
    assert wild_imp["module"] == "com.example.util"
    assert wild_imp["name"] == "*"

    static_imp = next(i for i in imports if i["type"] == "STATIC")
    assert static_imp["name"] == "assertEquals"
    assert "org.junit.Assert" in static_imp["module"]


def test_7_javascript_typescript_imports(tmp_path):
    """Verify JS/TS import extraction (ES6 default, named, aliased, namespace, require)."""
    code = """
import React from 'react';
import { useState, useEffect } from 'react';
import * as api from './api';
import { Button as CustomButton } from './components';
const fs = require('fs');
"""
    f = tmp_path / "App.tsx"
    f.write_text(code, encoding="utf-8")
    parser = JavaScriptParser(file_path=str(f), relative_path="App.tsx")
    result = parser.parse()
    imports = result["imports"]

    assert len(imports) >= 5
    react_imp = next(i for i in imports if i["name"] == "React")
    assert react_imp["module"] == "react"

    symbols = {i["name"] for i in imports if i["module"] == "react"}
    assert "useState" in symbols
    assert "useEffect" in symbols

    ns_imp = next(i for i in imports if i["type"] == "NAMESPACE")
    assert ns_imp["module"] == "./api"
    assert ns_imp["alias"] == "api"

    alias_imp = next(i for i in imports if i["alias"] == "CustomButton")
    assert alias_imp["name"] == "Button"
    assert alias_imp["module"] == "./components"

    req_imp = next(i for i in imports if i["type"] == "REQUIRE")
    assert req_imp["module"] == "fs"


def test_8_files_without_imports(tmp_path):
    """Verify files without imports return empty list without crashing."""
    code = """
def add(a, b):
    # Just a simple function with no imports
    return a + b
"""
    f = tmp_path / "math_helper.py"
    f.write_text(code, encoding="utf-8")
    parser = PythonASTParser(file_path=str(f), relative_path="math_helper.py")
    result = parser.parse()
    assert len(result["imports"]) == 0


def test_9_invalid_or_unsupported_files(tmp_path):
    """Verify invalid code or unsupported files do not crash parsers."""
    syntax_error_py = "def invalid_syntax(:::"
    f1 = tmp_path / "broken.py"
    f1.write_text(syntax_error_py, encoding="utf-8")
    parser = PythonASTParser(file_path=str(f1), relative_path="broken.py")
    result = parser.parse()
    assert len(result.get("imports", [])) == 0

    js_junk = "const x = ;;;;;"
    f2 = tmp_path / "broken.js"
    f2.write_text(js_junk, encoding="utf-8")
    jsparser = JavaScriptParser(file_path=str(f2), relative_path="broken.js")
    result_js = jsparser.parse()
    assert len(result_js.get("imports", [])) == 0


def test_10_unresolved_imports_classification():
    """Verify imports not found locally and not in declared manifest are classified as UNRESOLVED."""
    repo_files = ["src/main.py", "src/core.py"]
    manifest_deps = set()  # No external packages declared

    category, target = classify_import(
        source_file="src/main.py",
        module="custom_internal_ghost",
        symbol="GhostClass",
        import_type="FROM",
        is_relative=False,
        level=0,
        internal_files=repo_files,
        manifest_names=manifest_deps,
        language="Python",
    )

    assert category == "UNRESOLVED"
    assert target is None


def test_11_duplicate_imports_handling(tmp_path):
    """Verify duplicate import statements across or within files are counted cleanly."""
    file1_code = """
import os
from math import sqrt
from math import ceil
"""
    file2_code = """
import os
from math import sqrt
"""
    f1 = tmp_path / "f1.py"
    f1.write_text(file1_code, encoding="utf-8")
    f2 = tmp_path / "f2.py"
    f2.write_text(file2_code, encoding="utf-8")

    res1 = PythonASTParser(file_path=str(f1), relative_path="f1.py").parse()
    res2 = PythonASTParser(file_path=str(f2), relative_path="f2.py").parse()

    all_imports = []
    for imp in res1["imports"]:
        all_imports.append({**imp, "file": "f1.py"})
    for imp in res2["imports"]:
        all_imports.append({**imp, "file": "f2.py"})

    manifest = {
        "files": [
            {"relative_path": "f1.py", "language": "Python"},
            {"relative_path": "f2.py", "language": "Python"},
        ]
    }

    analysis = analyze_project_imports(
        extraction_path=str(tmp_path),
        all_imports=all_imports,
        manifest=manifest,
    )
    summary = analysis["summary"]

    assert summary["total_imports"] == 5
    assert summary["unique_modules"] == 2  # 'os', 'math'
    assert summary["stdlib_imports"] == 5

    # Check graph edges: multiple symbols from 'math' in f1 are deduplicated into 1 edge per file
    math_edges = [e for e in analysis["graph"]["edges"] if e["target_id"] == "STDLIB:math"]
    assert len(math_edges) == 2  # one from f1.py, one from f2.py


# ─────────────────────────────────────────────────────────────────────────────
# INTEGRATION TESTS: End-to-End API and Multi-Project Isolation
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_12_empty_zip_produces_zero_imports():
    """Verify uploading an empty ZIP produces exactly 0 import records and 0 graph nodes."""
    async with _client() as client:
        # Create project
        resp = await client.post("/api/v1/projects", json={"name": "Empty Zip Imports Test"})
        assert resp.status_code == 201
        pid = resp.json()["id"]

        # Upload empty zip
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            pass
        buf.seek(0)

        upload_resp = await _post_upload(
            client,
            f"/api/v1/projects/{pid}/upload",
            files={"file": ("empty.zip", buf.getvalue(), "application/zip")},
        )
        assert upload_resp.status_code == 200

        await _wait_for_project_terminal(client, pid)

        # Query /imports endpoint
        imp_resp = await client.get(f"/api/v1/projects/{pid}/imports")
        assert imp_resp.status_code == 200
        data = imp_resp.json()

        assert data["summary"]["total_imports"] == 0
        assert data["summary"]["internal_imports"] == 0
        assert data["summary"]["external_imports"] == 0
        assert data["summary"]["stdlib_imports"] == 0
        assert len(data["imports"]) == 0
        assert len(data["graph"]["nodes"]) == 0
        assert len(data["graph"]["edges"]) == 0

        # Query /overview endpoint
        ov_resp = await client.get(f"/api/v1/projects/{pid}/overview")
        assert ov_resp.status_code == 200
        ov_data = ov_resp.json()
        assert ov_data.get("import_summary") is not None
        assert ov_data["import_summary"]["total_imports"] == 0

        await client.delete(f"/api/v1/projects/{pid}")


@pytest.mark.asyncio
async def test_13_multi_project_isolation():
    """Verify that Project A's imports cannot leak into Project B, and vice versa."""
    async with _client() as client:
        # Project A: Python with requests & os
        pA = (await client.post("/api/v1/projects", json={"name": "Project A Python"})).json()
        pidA = pA["id"]

        py_content = b"""
import os
import requests

def fetch():
    return requests.get("https://example.com")
"""
        req_content = b"requests==2.31.0\n"

        files_A = [
            ("files", ("main.py", py_content, "text/x-python")),
            ("files", ("requirements.txt", req_content, "text/plain")),
        ]
        paths_A = {"paths": ["src/main.py", "requirements.txt"]}
        await _post_upload(client, f"/api/v1/projects/{pidA}/upload", files=files_A, data=paths_A)
        await _wait_for_project_terminal(client, pidA)

        # Project B: Java with java.util.List & local User
        pB = (await client.post("/api/v1/projects", json={"name": "Project B Java"})).json()
        pidB = pB["id"]

        java_user = b"""
package com.demo.model;
public class User { public String name; }
"""
        java_service = b"""
package com.demo.service;
import java.util.List;
import com.demo.model.User;

public class UserService {
    private List<User> users;
}
"""
        files_B = [
            ("files", ("User.java", java_user, "text/x-java-source")),
            ("files", ("UserService.java", java_service, "text/x-java-source")),
        ]
        paths_B = {"paths": ["src/com/demo/model/User.java", "src/com/demo/service/UserService.java"]}
        await _post_upload(client, f"/api/v1/projects/{pidB}/upload", files=files_B, data=paths_B)
        await _wait_for_project_terminal(client, pidB)

        # Query Project A imports
        respA = await client.get(f"/api/v1/projects/{pidA}/imports")
        assert respA.status_code == 200
        dataA = respA.json()

        # Query Project B imports
        respB = await client.get(f"/api/v1/projects/{pidB}/imports")
        assert respB.status_code == 200
        dataB = respB.json()

        # Assert Project A has 'requests' and 'os', NO 'java.util' or 'com.demo'
        modsA = {i["module_name"] for i in dataA["imports"]}
        assert "os" in modsA
        assert "requests" in modsA
        assert "java.util" not in modsA
        assert "com.demo.model" not in modsA

        # Assert Project B has 'java.util' and 'com.demo.model', NO 'requests' or 'os'
        modsB = {i["module_name"] for i in dataB["imports"]}
        assert "java.util" in modsB
        assert "com.demo.model" in modsB
        assert "requests" not in modsB
        assert "os" not in modsB

        # Verify internal resolution in Project B: com.demo.model resolved to User.java
        user_imp = next(i for i in dataB["imports"] if i["module_name"] == "com.demo.model")
        assert user_imp["category"] == "INTERNAL"
        assert "User.java" in (user_imp["target_file"] or "")

        # Verify filtering on Project A: category=EXTERNAL
        filter_resp = await client.get(f"/api/v1/projects/{pidA}/imports?category=EXTERNAL")
        assert filter_resp.status_code == 200
        ext_imports = filter_resp.json()["imports"]
        assert all(i["category"] == "EXTERNAL" for i in ext_imports)
        assert any(i["module_name"] == "requests" for i in ext_imports)

        # Cleanup
        await client.delete(f"/api/v1/projects/{pidA}")
        await client.delete(f"/api/v1/projects/{pidB}")
