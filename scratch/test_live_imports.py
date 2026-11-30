import asyncio
import io
import sys
import zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from backend.main import app

async def verify_sample():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=30.0) as client:
        # 1. Create project
        resp = await client.post("/api/v1/projects", json={"name": "Phase 3 Verification Project"})
        assert resp.status_code == 201 or resp.status_code == 200, f"Create failed: {resp.status_code}"
        pid = resp.json()["id"]
        print(f"Created project: {pid}")

        # 2. Build ZIP with exact user files
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("main.py", """import os
import json
from student import Student
from utils import calculate_marks

def run():
    s = Student('Alice', 101)
    avg = calculate_marks([90, 85, 95])
    print(s.name, avg)
""")
            zf.writestr("student.py", """class Student:
    def __init__(self, name: str, roll_number: int):
        self.name = name
        self.roll_number = roll_number
""")
            zf.writestr("utils.py", """def calculate_marks(scores: list) -> float:
    return sum(scores) / len(scores) if scores else 0.0
""")
        buf.seek(0)

        # 3. Upload ZIP
        req = client.build_request(
            "POST",
            f"/api/v1/projects/{pid}/upload",
            files={"file": ("sample.zip", buf.getvalue(), "application/zip")}
        )
        req.read()
        upload_resp = await client.send(req)
        print(f"Upload response: {upload_resp.status_code}")

        # 4. Wait for analysis to complete
        for _ in range(30):
            p = (await client.get(f"/api/v1/projects/{pid}")).json()
            status = p["status"]
            if status in ("COMPLETED", "FAILED"):
                print(f"Analysis completed with status: {status}")
                if status == "FAILED":
                    print(f"Error: {p.get('error_message')}")
                break
            await asyncio.sleep(0.5)

        # 5. Query Imports endpoint
        imp_resp = await client.get(f"/api/v1/projects/{pid}/imports")
        print(f"GET /projects/{pid}/imports status: {imp_resp.status_code}")
        data = imp_resp.json()

        summary = data.get("summary", {})
        print("\n--- IMPORT SUMMARY METRICS ---")
        print(f"Total Imports:      {summary.get('total_imports')}")
        print(f"Internal Imports:   {summary.get('internal_imports')}")
        print(f"External Packages:  {summary.get('external_imports')}")
        print(f"Standard Library:   {summary.get('stdlib_imports')}")
        print(f"Unresolved:         {summary.get('unresolved_imports')}")
        print(f"Unique Modules:     {summary.get('unique_modules')}")
        print(f"Files With Imports: {summary.get('files_with_imports')}")
        print(f"Top Modules:        {summary.get('top_imported_modules')}")

        imports = data.get("imports", [])
        print(f"\n--- IMPORT RECORDS ({len(imports)}) ---")
        for imp in imports:
            print(f"  [{imp.get('category')}] {imp.get('source_file')} -> module={imp.get('module_name')}, symbol={imp.get('symbol_name')}, target={imp.get('target_file')}, type={imp.get('import_type')}")

        graph = data.get("graph") or {}
        nodes = graph.get("nodes", [])
        edges = graph.get("edges", [])
        print(f"\n--- GRAPH: {len(nodes)} nodes, {len(edges)} edges ---")
        for n in nodes:
            print(f"  Node: id={n['id']}, label={n['label']}, type={n['node_type']}, category={n.get('category')}")
        for e in edges:
            print(f"  Edge: {e['source_id']} -> {e['target_id']} (rel={e['relationship_type']}, edge_type={e.get('edge_type')})")

        # Assertions
        assert summary["total_imports"] == 4, f"Expected 4 total imports, got {summary['total_imports']}"
        assert summary["internal_imports"] == 2, f"Expected 2 internal imports, got {summary['internal_imports']}"
        assert summary["stdlib_imports"] == 2, f"Expected 2 stdlib imports, got {summary['stdlib_imports']}"
        assert summary["external_imports"] == 0, f"Expected 0 external imports, got {summary['external_imports']}"
        assert summary["unresolved_imports"] == 0, f"Expected 0 unresolved imports, got {summary['unresolved_imports']}"
        assert summary["unique_modules"] == 4, f"Expected 4 unique modules, got {summary['unique_modules']}"

        # Clean up
        await client.delete(f"/api/v1/projects/{pid}")
        print("\nSUCCESS: All sample metrics and assertions verified 100%!")

if __name__ == "__main__":
    asyncio.run(verify_sample())
