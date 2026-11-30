import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import time
import json
import asyncio
import io
import zipfile
from pathlib import Path
import httpx

from backend.main import app

def generate_python_code(i: int, total: int) -> str:
    dep = (i + 1) % total
    return f'''"""Module service_{i} documentation."""
import os
import sys
from service_{dep} import Service{dep}

GLOBAL_CONST_{i} = {i} * 42

class Service{i}:
    """Service {i} handles operation {i}."""
    def __init__(self, multiplier: int = 1):
        self.multiplier = multiplier
        self.delegate = Service{dep}(multiplier) if {i} != {dep} else None

    def execute(self, val: int) -> int:
        base = val * self.multiplier + GLOBAL_CONST_{i}
        if self.delegate:
            return base + self.delegate.execute(val)
        return base

    def validate(self) -> bool:
        return self.multiplier > 0

def run_service_{i}(val: int) -> int:
    svc = Service{i}(multiplier=2)
    return svc.execute(val)
'''

def generate_js_code(i: int) -> str:
    return f'''// JavaScript module {i}
export class Component{i} {{
    constructor(id) {{
        this.id = id;
    }}

    render() {{
        return `<div>Component ${{this.id}}</div>`;
    }}
}}

export function initComponent{i}(id) {{
    const c = new Component{i}(id);
    return c.render();
}}
'''

async def post_upload(client: httpx.AsyncClient, url: str, files=None, data=None):
    req = client.build_request("POST", url, files=files, data=data)
    req.read()
    return await client.send(req)

async def run_benchmark():
    print("=" * 70)
    print("PERFORMANCE PROFILING & BENCHMARK SUITE")
    print("=" * 70)

    results = []

    scenarios = [
        ("1_py_file", 1, "py"),
        ("10_py_files", 10, "py"),
        ("50_py_files", 50, "py"),
        ("100_py_files", 100, "py"),
        ("mixed_40_py_js", 40, "mixed"),
        ("interconnected_25", 25, "interconnected"),
        ("50_files_zip", 50, "zip"),
    ]

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=120.0) as client:
        for name, count, kind in scenarios:
            t_start = time.time()

            # 1. Create project
            resp = await client.post("/api/v1/projects", json={"name": f"Bench {name}"})
            if resp.status_code not in (200, 201):
                print(f"Failed to create project for {name}: {resp.status_code} {resp.text}")
                continue
            pid = resp.json()["id"]

            # 2. Prepare payload
            if kind == "zip":
                zip_buf = io.BytesIO()
                with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                    for i in range(count):
                        zf.writestr(f"service_{i}.py", generate_python_code(i, count))
                zip_buf.seek(0)
                files = {"file": ("project.zip", zip_buf.getvalue(), "application/zip")}
                data = None
            elif kind == "mixed":
                files_list = []
                paths_list = []
                for i in range(count // 2):
                    files_list.append(("files", (f"service_{i}.py", generate_python_code(i, count // 2).encode("utf-8"), "text/x-python")))
                    paths_list.append(f"src/service_{i}.py")
                for i in range(count // 2):
                    files_list.append(("files", (f"comp_{i}.js", generate_js_code(i).encode("utf-8"), "application/javascript")))
                    paths_list.append(f"frontend/comp_{i}.js")
                files = files_list
                data = {"paths": paths_list}
            elif kind == "interconnected":
                files_list = []
                paths_list = []
                for i in range(count):
                    files_list.append(("files", (f"node_{i}.py", generate_python_code(i, count).encode("utf-8"), "text/x-python")))
                    paths_list.append(f"nodes/node_{i}.py")
                files = files_list
                data = {"paths": paths_list}
            else: # "py"
                files_list = []
                paths_list = []
                for i in range(count):
                    files_list.append(("files", (f"service_{i}.py", generate_python_code(i, count).encode("utf-8"), "text/x-python")))
                    paths_list.append(f"src/service_{i}.py")
                files = files_list
                data = {"paths": paths_list}

            # 3. Measure upload time
            t_up_start = time.time()
            if kind == "zip":
                up_resp = await post_upload(client, f"/api/v1/projects/{pid}/upload", files=files)
            else:
                up_resp = await post_upload(client, f"/api/v1/projects/{pid}/upload", files=files, data=data)
            t_up_end = time.time()
            upload_duration = round(t_up_end - t_up_start, 4)

            if up_resp.status_code != 200:
                print(f"Upload failed for {name}: {up_resp.status_code} {up_resp.text}")
                continue

            # 4. Measure analysis time
            poll_count = 0
            final_status = None
            while True:
                poll_count += 1
                st = (await client.get(f"/api/v1/projects/{pid}")).json()
                if st["status"] in ("COMPLETED", "FAILED"):
                    final_status = st
                    break
                await asyncio.sleep(0.05)

            t_end = time.time()
            analysis_duration = round(t_end - t_up_end, 4)
            total_duration = round(t_end - t_start, 4)

            # 5. Get graph stats
            g_resp = (await client.get(f"/api/v1/projects/{pid}/graph")).json()
            nodes_cnt = len(g_resp.get("nodes", []))
            edges_cnt = len(g_resp.get("edges", []))

            result_row = {
                "scenario": name,
                "kind": kind,
                "file_count": final_status.get("total_files", 0),
                "classes": final_status.get("total_classes", 0),
                "functions": final_status.get("total_functions", 0),
                "loc": final_status.get("total_lines_of_code", 0),
                "nodes": nodes_cnt,
                "edges": edges_cnt,
                "upload_sec": upload_duration,
                "analysis_sec": analysis_duration,
                "total_sec": total_duration,
                "polls": poll_count,
                "status": final_status.get("status"),
            }
            results.append(result_row)
            print(f"[{name:18}] Files: {result_row['file_count']:3} | Upload: {upload_duration:6.3f}s | Analysis: {analysis_duration:6.3f}s | Total: {total_duration:6.3f}s | Nodes: {nodes_cnt:4} | Edges: {edges_cnt:4}")

            # 6. Cleanup project
            await client.delete(f"/api/v1/projects/{pid}")

    print("=" * 70)
    with open("tests/backend/benchmark_results.json", "w") as f:
        json.dump(results, f, indent=2)
    print("Benchmark results saved to tests/backend/benchmark_results.json")

if __name__ == "__main__":
    asyncio.run(run_benchmark())
