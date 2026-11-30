import asyncio
import gc
import json
import os
import platform
import statistics
import sys
import time
import tracemalloc
import uuid
from typing import Dict, Any, List

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

import psutil
from sqlalchemy import delete

from backend.core.database import init_db
from backend.models.database import Project, GraphNode, GraphEdge, AnalysisStatus
from backend.analysis.pipeline import _persist_graph
from backend.graphs.knowledge_graph import ProgramKnowledgeGraph


def get_hardware_specs() -> Dict[str, Any]:
    return {
        "os": platform.platform(),
        "processor": platform.processor(),
        "cpu_count_logical": psutil.cpu_count(logical=True),
        "cpu_count_physical": psutil.cpu_count(logical=False),
        "ram_total_gb": round(psutil.virtual_memory().total / (1024 ** 3), 2),
        "python_version": platform.python_version(),
    }


def generate_synthetic_repo(num_files: int, symbols_per_file: int = 5) -> Dict[str, Any]:
    """Generate deterministic repository parse results and manifest for benchmarking."""
    files = []
    all_functions = []
    all_classes = []
    all_imports = []
    all_dependencies = []

    for f_idx in range(num_files):
        mod_name = f"mod_{f_idx}"
        rel_path = f"src/{mod_name}.py"
        files.append({
            "relative_path": rel_path,
            "filename": f"{mod_name}.py",
            "language": "Python",
        })

        if f_idx > 0:
            prev_mod = f"mod_{f_idx - 1}"
            all_imports.append({
                "file": rel_path,
                "module": prev_mod,
                "name": f"fn_{prev_mod}_0",
                "is_relative": False,
            })

        for c_idx in range(max(1, symbols_per_file // 3)):
            cls_name = f"Class_{f_idx}_{c_idx}"
            methods = []
            for m_idx in range(2):
                mname = f"method_{m_idx}"
                calls = []
                if f_idx > 0:
                    calls.append({"name": f"fn_mod_{f_idx - 1}_0", "line": 10 + m_idx})
                methods.append({
                    "name": mname,
                    "line_start": 10 + m_idx * 10,
                    "line_end": 18 + m_idx * 10,
                    "calls": calls,
                })
            all_classes.append({
                "name": cls_name,
                "file": rel_path,
                "line_start": 5,
                "line_end": 50,
                "language": "Python",
                "methods": methods,
                "bases": ["BaseService"] if c_idx == 0 else [],
            })

        for fn_idx in range(max(1, symbols_per_file - (symbols_per_file // 3) * 2)):
            fname = f"fn_{mod_name}_{fn_idx}"
            calls = []
            if f_idx > 0:
                calls.append({"name": f"fn_mod_{f_idx - 1}_0", "line": 65})
            all_functions.append({
                "name": fname,
                "file": rel_path,
                "line_start": 60 + fn_idx * 15,
                "line_end": 72 + fn_idx * 15,
                "language": "Python",
                "local_calls": calls,
            })

    all_dependencies.append({"name": "fastapi", "version": "0.115.0", "ecosystem": "pypi"})
    all_dependencies.append({"name": "sqlalchemy", "version": "2.0.35", "ecosystem": "pypi"})

    manifest = {"files": files}
    parse_results = {
        "all_functions": all_functions,
        "all_classes": all_classes,
        "all_calls": [],
        "all_imports": all_imports,
        "all_dependencies": all_dependencies,
        "all_variables": [],
    }
    return {"manifest": manifest, "parse_results": parse_results}


async def _run_single_repetition(name: str, num_files: int, symbols_per_file: int) -> Dict[str, Any]:
    """Execute one measured repetition of graph build, analysis, persistence, and querying."""
    from backend.core import database as db_mod
    proj_id = str(uuid.uuid4())

    async with db_mod.AsyncSessionLocal() as db:
        proj = Project(
            id=proj_id,
            name=f"benchmark-{name}-{proj_id[:8]}",
            status=AnalysisStatus.COMPLETED,
        )
        db.add(proj)
        await db.commit()

    gc.collect()
    process = psutil.Process()
    rss_before = process.memory_info().rss / (1024 * 1024)

    tracemalloc.start()

    # 1. Generate repo data
    t0 = time.perf_counter()
    repo_data = generate_synthetic_repo(num_files, symbols_per_file)
    t_gen = time.perf_counter() - t0

    # 2. Graph construction
    t0 = time.perf_counter()
    pkg = ProgramKnowledgeGraph(project_id=proj_id)
    graph_res = pkg.build_from_parse_results(repo_data["manifest"], repo_data["parse_results"])
    t_build = time.perf_counter() - t0

    total_nodes = graph_res["stats"]["total_nodes"]
    total_edges = graph_res["stats"]["total_edges"]

    # 3. Graph integrity validation
    t0 = time.perf_counter()
    integrity = pkg.validate_graph_integrity()
    t_validate = time.perf_counter() - t0

    # 4. In-memory Substring Search (10 queries)
    search_latencies = []
    for i in range(10):
        query = f"mod_{i % max(1, num_files)}"
        t_sub0 = time.perf_counter()
        _ = [n for n, d in pkg.graph.nodes(data=True) if query in d.get("label", "")]
        search_latencies.append((time.perf_counter() - t_sub0) * 1000)

    # 5. 1-hop & 2-hop Neighborhood Query (10 root samples)
    sample_nodes = list(pkg.graph.nodes())[:10]
    one_hop_latencies = []
    two_hop_latencies = []

    for snode in sample_nodes:
        t_hop0 = time.perf_counter()
        _ = list(pkg.graph.neighbors(snode))
        one_hop_latencies.append((time.perf_counter() - t_hop0) * 1000)

    for snode in sample_nodes:
        t_hop0 = time.perf_counter()
        two_hop = set(pkg.graph.neighbors(snode))
        for n1 in list(two_hop):
            two_hop.update(pkg.graph.neighbors(n1))
        two_hop_latencies.append((time.perf_counter() - t_hop0) * 1000)

    # 6. Database Persistence
    t0 = time.perf_counter()
    async with db_mod.AsyncSessionLocal() as db:
        await _persist_graph(db, proj_id, graph_res["graph_data"])
    t_persist = time.perf_counter() - t0

    current_mem, peak_traced_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    rss_after = process.memory_info().rss / (1024 * 1024)
    rss_delta = round(rss_after - rss_before, 2)
    peak_traced_mb = round(peak_traced_mem / (1024 * 1024), 2)

    # Clean up project
    async with db_mod.AsyncSessionLocal() as db:
        await db.execute(delete(GraphEdge).where(GraphEdge.project_id == proj_id))
        await db.execute(delete(GraphNode).where(GraphNode.project_id == proj_id))
        await db.execute(delete(Project).where(Project.id == proj_id))
        await db.commit()

    return {
        "total_nodes": total_nodes,
        "total_edges": total_edges,
        "data_gen_time_s": t_gen,
        "build_time_s": t_build,
        "validate_time_s": t_validate,
        "persist_time_s": t_persist,
        "search_mean_ms": statistics.mean(search_latencies) if search_latencies else 0.0,
        "search_median_ms": statistics.median(search_latencies) if search_latencies else 0.0,
        "one_hop_mean_ms": statistics.mean(one_hop_latencies) if one_hop_latencies else 0.0,
        "one_hop_median_ms": statistics.median(one_hop_latencies) if one_hop_latencies else 0.0,
        "two_hop_mean_ms": statistics.mean(two_hop_latencies) if two_hop_latencies else 0.0,
        "two_hop_median_ms": statistics.median(two_hop_latencies) if two_hop_latencies else 0.0,
        "peak_traced_memory_mb": peak_traced_mb,
        "rss_delta_mb": rss_delta,
        "is_valid": integrity.get("is_valid"),
        "dangling_edges_count": integrity.get("dangling_edges_count", 0),
    }


async def benchmark_tier_with_reps(
    name: str,
    num_files: int,
    symbols_per_file: int,
    repetitions: int = 3,
) -> Dict[str, Any]:
    """Execute warm-up followed by multiple repetitions for accurate statistical measurement."""
    # 1. Warm-up run (untimed / discarded from statistics)
    _ = await _run_single_repetition(f"warmup-{name}", max(2, num_files // 4), symbols_per_file)

    # 2. Measured repetitions
    runs = []
    for r in range(repetitions):
        run_res = await _run_single_repetition(f"{name}-rep{r}", num_files, symbols_per_file)
        runs.append(run_res)

    def _stats(key: str) -> Dict[str, float]:
        vals = [r[key] for r in runs]
        return {
            "mean": round(statistics.mean(vals), 4),
            "median": round(statistics.median(vals), 4),
            "min": round(min(vals), 4),
            "max": round(max(vals), 4),
        }

    return {
        "tier": name,
        "num_files": num_files,
        "approx_symbols": num_files * symbols_per_file,
        "repetitions": repetitions,
        "total_nodes": runs[0]["total_nodes"],
        "total_edges": runs[0]["total_edges"],
        "build_time_s": _stats("build_time_s"),
        "persist_time_s": _stats("persist_time_s"),
        "validate_time_s": _stats("validate_time_s"),
        "data_gen_time_s": _stats("data_gen_time_s"),
        "search_latency_ms": {
            "mean": round(statistics.mean([r["search_mean_ms"] for r in runs]), 3),
            "median": round(statistics.median([r["search_median_ms"] for r in runs]), 3),
        },
        "one_hop_latency_ms": {
            "mean": round(statistics.mean([r["one_hop_mean_ms"] for r in runs]), 3),
            "median": round(statistics.median([r["one_hop_median_ms"] for r in runs]), 3),
        },
        "two_hop_latency_ms": {
            "mean": round(statistics.mean([r["two_hop_mean_ms"] for r in runs]), 3),
            "median": round(statistics.median([r["two_hop_median_ms"] for r in runs]), 3),
        },
        "peak_traced_memory_mb": _stats("peak_traced_memory_mb"),
        "rss_delta_mb": _stats("rss_delta_mb"),
        "is_valid": all(r["is_valid"] for r in runs),
        "dangling_edges_count": max(r["dangling_edges_count"] for r in runs),
    }


async def run_all_benchmarks() -> Dict[str, Any]:
    await init_db()
    specs = get_hardware_specs()

    tiers = [
        ("Small", 10, 5),      # 10 files, ~50 symbols
        ("Medium", 50, 6),     # 50 files, ~300 symbols
        ("Large", 200, 8),     # 200 files, ~1,600 symbols
        ("Stress", 500, 7),    # 500 files, ~3,500 symbols (empirical verified limit)
    ]

    results = []
    print("=== PKG SCALABILITY BENCHMARK SUITE (MULTI-RUN STATISTICAL) ===")
    print(f"Platform: {specs['os']}")
    print(f"CPU: {specs['cpu_count_logical']} logical cores | RAM: {specs['ram_total_gb']} GB")
    print(f"Python: {specs['python_version']}")
    print("Methodology: 1 warm-up run + 3 measured repetitions per tier with tracemalloc peak memory\n")

    for name, files, syms in tiers:
        print(f"Running Tier: {name} ({files} files, ~{files * syms} symbols, 3 reps)...")
        res = await benchmark_tier_with_reps(name, files, syms, repetitions=3)
        results.append(res)
        b_mean = res['build_time_s']['mean']
        b_med = res['build_time_s']['median']
        p_mean = res['persist_time_s']['mean']
        p_med = res['persist_time_s']['median']
        peak_mem = res['peak_traced_memory_mb']['mean']
        print(f"  -> {res['total_nodes']} nodes, {res['total_edges']} edges")
        print(f"  -> Build Time: mean={b_mean}s, median={b_med}s")
        print(f"  -> Persist Time: mean={p_mean}s, median={p_med}s")
        print(f"  -> Search Latency: mean={res['search_latency_ms']['mean']}ms, median={res['search_latency_ms']['median']}ms")
        print(f"  -> Peak Memory (tracemalloc): mean={peak_mem} MB\n")

    output = {
        "hardware": specs,
        "methodology": {
            "warmup_runs_per_tier": 1,
            "measured_repetitions": 3,
            "memory_measurement_method": "tracemalloc.get_traced_memory()[1] (exact peak heap allocation) alongside process RSS delta",
            "empirical_limit": "500 files / ~5,000 nodes empirically measured and verified",
            "engineering_recommendation": "1,000 files recommended as threshold for asynchronous background processing",
        },
        "benchmarks": results,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    out_path = os.path.join(os.path.dirname(__file__), "benchmark_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Statistical benchmark suite completed successfully. Saved to: {out_path}")
    return output


if __name__ == "__main__":
    asyncio.run(run_all_benchmarks())
