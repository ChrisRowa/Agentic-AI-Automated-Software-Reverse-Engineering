"""
SDLC Mode Analysis and Prioritization Service.
Computes mode-specific KPIs, prioritizes findings deterministically, and generates evidence-grounded recommendations.
"""
from typing import Dict, Any, List, Optional, Tuple, Set
from datetime import datetime, timezone
from pathlib import Path
from collections import deque
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from backend.core.config import settings
from backend.models.database import (
    Project, RepositoryFile, Symbol, GraphNode, GraphEdge, NodeType, RelationshipType
)
from backend.sdlc.models import (
    SDLCModeInfo, ModeKPI, PrioritizedFinding, ModeRecommendation, SDLCAnalysisResponse
)
from backend.sdlc.registry import get_sdlc_mode_config, SDLC_MODES, DEFAULT_SDLC_MODE
from backend.verification.engine import MultiLanguageVerificationEngine

logger = structlog.get_logger(__name__)

# Severity base score mapping
SEVERITY_BASE_SCORES = {
    "CRITICAL": 100.0,
    "HIGH": 50.0,
    "MEDIUM": 25.0,
    "LOW": 10.0,
    "INFO": 2.0,
    "WARNING": 20.0,
}

CONFIDENCE_MULTIPLIERS = {
    "CONFIRMED": 1.2,
    "HIGH": 1.1,
    "MEDIUM": 1.0,
    "LOW": 0.8,
    "UNCERTAIN": 0.6,
}

CONFIG_LOC_THRESHOLD = 400


class SDLCModeService:
    """Orchestrates mode-aware analysis and prioritization using existing project evidence."""

    def __init__(self, db: AsyncSession, project_id: str):
        self.db = db
        self.project_id = project_id

    async def get_project(self) -> Optional[Project]:
        res = await self.db.execute(select(Project).where(Project.id == self.project_id))
        return res.scalar_one_or_none()

    async def analyze_in_mode(self, mode_id: Optional[str] = None) -> SDLCAnalysisResponse:
        """Evaluate project under the chosen SDLC mode using real database and verification evidence."""
        project = await self.get_project()
        if not project:
            raise ValueError(f"Project '{self.project_id}' not found")

        # Fallback to project's saved mode or default if not specified
        persisted_mode = getattr(project, "current_sdlc_mode", None) or DEFAULT_SDLC_MODE
        is_override = bool(mode_id and mode_id.strip().lower() != persisted_mode)

        if mode_id:
            mode_config = get_sdlc_mode_config(mode_id)
        else:
            mode_config = get_sdlc_mode_config(persisted_mode)
        
        effective_mode = mode_config.id

        # 1. Gather Repository & File Records
        files_res = await self.db.execute(
            select(RepositoryFile).where(RepositoryFile.project_id == self.project_id)
        )
        files = files_res.scalars().all()
        file_records = [
            {
                "relative_path": f.relative_path,
                "language": f.language,
                "is_config_file": f.is_config_file,
                "is_documentation": f.is_documentation,
            }
            for f in files
        ]

        # 2. Gather Knowledge Graph Statistics
        node_res = await self.db.execute(
            select(GraphNode).where(GraphNode.project_id == self.project_id)
        )
        nodes = node_res.scalars().all()

        edge_res = await self.db.execute(
            select(GraphEdge).where(GraphEdge.project_id == self.project_id)
        )
        edges = edge_res.scalars().all()

        # Compute graph degrees (fan-in, fan-out) and adjacency for blast radius
        # Excludes self-loops and parallel duplicate edges for structural integrity
        in_neighbors: Dict[str, Set[str]] = {}
        out_neighbors: Dict[str, Set[str]] = {}
        adj_set: Dict[str, Set[str]] = {}

        for edge in edges:
            src = str(edge.source_id)
            tgt = str(edge.target_id)
            # Skip self-loops
            if src == tgt:
                continue

            if src not in out_neighbors:
                out_neighbors[src] = set()
            out_neighbors[src].add(tgt)

            if tgt not in in_neighbors:
                in_neighbors[tgt] = set()
            in_neighbors[tgt].add(src)

            if src not in adj_set:
                adj_set[src] = set()
            adj_set[src].add(tgt)

        in_degrees = {nid: len(nbrs) for nid, nbrs in in_neighbors.items()}
        out_degrees = {nid: len(nbrs) for nid, nbrs in out_neighbors.items()}
        adj_list = {nid: list(nbrs) for nid, nbrs in adj_set.items()}

        node_map = {str(n.id): n for n in nodes}

        # 3. Gather Symbol Statistics (for parsed file coverage and symbol count)
        symbol_count_res = await self.db.execute(
            select(func.count(Symbol.id)).where(Symbol.project_id == self.project_id)
        )
        total_symbols = symbol_count_res.scalar() or 0

        parsed_files_res = await self.db.execute(
            select(func.count(func.distinct(Symbol.file_id)))
            .join(RepositoryFile, Symbol.file_id == RepositoryFile.id)
            .where(
                Symbol.project_id == self.project_id,
                RepositoryFile.is_config_file == False,
                RepositoryFile.is_documentation == False,
                RepositoryFile.is_ignored == False,
            )
        )
        parsed_files_count = parsed_files_res.scalar() or 0

        # 4. Run Static Verification Engine on Project Workspace
        workspace_path = project.workspace_path or f"{settings.workspace_dir}/{self.project_id}"
        wp = Path(workspace_path)
        if (wp / "source").exists():
            wp = wp / "source"

        engine = MultiLanguageVerificationEngine(str(wp))
        verification_report = engine.verify_project(file_records, profile="all")
        raw_findings = verification_report.get("findings", [])

        # 5. Mode-Specific Deterministic Prioritization of Findings
        prioritized_findings = self._prioritize_findings(raw_findings, mode_config)

        # 6. Compute Mode-Specific Grounded KPIs
        kpis = self._compute_mode_kpis(
            effective_mode,
            project,
            files,
            nodes,
            edges,
            in_degrees,
            out_degrees,
            adj_list,
            total_symbols,
            parsed_files_count,
            prioritized_findings,
        )

        # 7. Generate Mode-Specific Grounded Recommendations
        recommendations = self._generate_mode_recommendations(
            effective_mode, project, files, nodes, edges, in_degrees, out_degrees, prioritized_findings, node_map
        )

        # 8. Summary Description
        summary = self._generate_summary(effective_mode, project, kpis, prioritized_findings, recommendations)

        crit_count = sum(1 for f in prioritized_findings if f.mode_priority == "CRITICAL")
        high_count = sum(1 for f in prioritized_findings if f.mode_priority == "HIGH")
        med_count = sum(1 for f in prioritized_findings if f.mode_priority == "MEDIUM")
        low_count = sum(1 for f in prioritized_findings if f.mode_priority == "LOW")

        return SDLCAnalysisResponse(
            project_id=self.project_id,
            mode=effective_mode,
            persisted_project_mode=persisted_mode,
            is_override=is_override,
            mode_info=mode_config,
            kpis=kpis,
            summary=summary,
            prioritized_findings=prioritized_findings,
            recommendations=recommendations,
            recommended_workflow=mode_config.primary_pages,
            total_findings=len(prioritized_findings),
            critical_findings_count=crit_count,
            high_findings_count=high_count,
            medium_findings_count=med_count,
            low_findings_count=low_count,
            generated_at=datetime.now(timezone.utc).isoformat(),
        )

    def _prioritize_findings(
        self, raw_findings: List[Dict[str, Any]], mode_config: SDLCModeInfo
    ) -> List[PrioritizedFinding]:
        """
        Calculates mode-specific priority score without altering underlying raw finding severity.
        Deterministic tie-breaking preserves exact reproducibility.
        """
        prioritized: List[PrioritizedFinding] = []

        for f in raw_findings:
            orig_sev = f.get("severity", "MEDIUM").upper()
            base_score = SEVERITY_BASE_SCORES.get(orig_sev, 25.0)
            category = f.get("category", "General")
            cat_weight = mode_config.category_weights.get(category, 1.0)

            # Confidence multiplier
            conf_str = str(f.get("confidence", "MEDIUM")).upper()
            conf_weight = CONFIDENCE_MULTIPLIERS.get(conf_str, 1.0)

            mode_weight_score = round(base_score * cat_weight * conf_weight, 2)

            # Determine mode priority tier
            if mode_weight_score >= 80.0:
                mode_priority = "CRITICAL"
            elif mode_weight_score >= 40.0:
                mode_priority = "HIGH"
            elif mode_weight_score >= 15.0:
                mode_priority = "MEDIUM"
            else:
                mode_priority = "LOW"

            explanation = (
                f"Base severity {orig_sev} ({base_score} pts) weighted by {cat_weight}x for {category} "
                f"in {mode_config.label} mode with {conf_weight}x confidence factor."
            )
            factors = {
                "base_severity_score": base_score,
                "category_multiplier": cat_weight,
                "confidence_multiplier": conf_weight,
                "category": category,
            }

            prioritized.append(
                PrioritizedFinding(
                    rule_id=f.get("rule_id", "UNKNOWN"),
                    rule_name=f.get("rule_name", "Finding"),
                    category=category,
                    language=f.get("language", "generic"),
                    original_severity=orig_sev,
                    original_confidence=conf_str,
                    mode=mode_config.id,
                    mode_priority=mode_priority,
                    mode_priority_score=mode_weight_score,
                    mode_weight_score=mode_weight_score,
                    mode_priority_rank=1,  # will be assigned after sort
                    priority_explanation=explanation,
                    priority_factors=factors,
                    file=f.get("file", ""),
                    line_start=f.get("line_start", 1),
                    line_end=f.get("line_end"),
                    evidence=f.get("evidence", ""),
                    explanation=f.get("explanation", ""),
                    why_it_matters=f.get("why_it_matters", ""),
                    recommendation=f.get("recommendation", ""),
                    confidence=conf_str,
                    is_misra_inspired=f.get("is_misra_inspired", False),
                    tool_support=f.get("tool_support", "AST_VERIFIED"),
                )
            )

        # Deterministic sort: descending score, descending confidence factor, rule_id, file, line_start
        prioritized.sort(
            key=lambda x: (
                -x.mode_priority_score,
                -CONFIDENCE_MULTIPLIERS.get(x.original_confidence, 1.0),
                x.rule_id,
                x.file,
                x.line_start,
            )
        )

        # Assign ranks
        for rank, item in enumerate(prioritized, start=1):
            item.mode_priority_rank = rank

        return prioritized

    def _compute_mode_kpis(
        self,
        mode: str,
        project: Project,
        files: List[RepositoryFile],
        nodes: List[GraphNode],
        edges: List[GraphEdge],
        in_degrees: Dict[str, int],
        out_degrees: Dict[str, int],
        adj_list: Dict[str, List[str]],
        total_symbols: int,
        parsed_files_count: int,
        findings: List[PrioritizedFinding],
    ) -> List[ModeKPI]:
        """Compute grounded metrics tailored to the active SDLC mode using persisted project evidence."""
        kpis: List[ModeKPI] = []
        total_files = len(files) or project.total_files or 0
        total_nodes = len(nodes)
        total_edges = len(edges)

        source_files = [f for f in files if not f.is_config_file and not f.is_documentation]
        total_source_files = len(source_files)

        if mode == "reverse_engineering":
            # 1. Graph Edges per Node
            edges_per_node = round(total_edges / max(1, total_nodes), 2)
            kpis.append(ModeKPI(
                key="graph_edges_per_node",
                label="Graph Edges per Node",
                value=edges_per_node,
                unit="edges/node",
                status="healthy" if edges_per_node >= 1.0 else "info",
                description="Average relationship edges per program knowledge graph entity.",
            ))

            # 2. Recovered Symbols
            symbols_val = total_symbols if total_symbols > 0 else sum(
                1 for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() in ["CLASS", "FUNCTION", "METHOD"]
            )
            kpis.append(ModeKPI(
                key="recovered_symbols",
                label="Recovered Symbols",
                value=symbols_val,
                unit="symbols",
                status="healthy" if symbols_val > 0 else "info",
                description="Total classes, methods, functions and symbols extracted by multi-language parsers.",
            ))

            # 3. Unique Dependencies
            dep_labels = {
                n.label for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() == "DEPENDENCY"
            }
            kpis.append(ModeKPI(
                key="unique_dependencies",
                label="Unique Dependencies",
                value=len(dep_labels),
                unit="packages",
                status="info",
                description="Unique third-party external dependencies identified in import declarations.",
            ))

            # 4. Parsed-File Coverage
            if total_source_files > 0:
                coverage_pct = round((parsed_files_count / total_source_files) * 100, 1)
                cov_display = f"{min(100.0, coverage_pct)}%"
                cov_status = "healthy" if coverage_pct >= 70.0 else "warning" if coverage_pct >= 40.0 else "info"
            else:
                cov_display = "100.0%" if total_files == 0 else "0.0%"
                cov_status = "healthy" if total_files == 0 else "info"

            kpis.append(ModeKPI(
                key="file_parsing_coverage",
                label="Parsed-File Coverage",
                value=cov_display,
                unit="%" if total_source_files > 0 else None,
                status=cov_status,
                description=f"Percentage of supported source files ({parsed_files_count}/{max(1, total_source_files)}) with extracted symbols.",
            ))

        elif mode == "development":
            # 1. Coding Standards Violations
            std_findings = sum(1 for f in findings if f.category in ["Coding Standards & Style", "Coding Standards"])
            kpis.append(ModeKPI(
                key="coding_standards_violations",
                label="Standards Violations",
                value=std_findings,
                unit="findings",
                status="healthy" if std_findings == 0 else "warning" if std_findings < 10 else "critical",
                description="Coding standard deviations and naming conventions flagged by AST verification.",
            ))

            # 2. Clean Code Score (Heuristic)
            cs_findings: Set[int] = set()
            ma_findings: Set[int] = set()
            eh_findings: Set[int] = set()
            for idx, f in enumerate(findings):
                cat = (f.category or "").strip()
                if cat in ["Coding Standards & Style", "Coding Standards"]:
                    cs_findings.add(idx)
                elif cat in ["Maintainability & Clean Code", "Maintainability"]:
                    ma_findings.add(idx)
                elif cat in ["Error & Exception Handling", "Error Handling"]:
                    eh_findings.add(idx)

            n_cs = len(cs_findings)
            n_ma = len(ma_findings)
            n_eh = len(eh_findings)
            penalty = (n_cs * 3) + (n_ma * 2) + (n_eh * 4)
            clean_score = max(0, 100 - penalty)
            kpis.append(ModeKPI(
                key="clean_code_index",
                label="Clean Code Score (Heuristic)",
                value=f"{clean_score}/100",
                status="healthy" if clean_score >= 80 else "warning" if clean_score >= 55 else "critical",
                description="Heuristic code cleanliness score based on rule violations and maintainability findings.",
            ))

            # 3. Exported API Surface
            api_node_labels = {
                n.label for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() in ["API", "INTERFACE"]
            }
            api_count = max(project.total_api_endpoints or 0, len(api_node_labels))
            kpis.append(ModeKPI(
                key="exported_api_surface",
                label="Exported API Endpoints",
                value=api_count,
                unit="routes",
                status="info",
                description="Detected external entrypoints, HTTP routes, and public interfaces.",
            ))

            # 4. Git Version Control Status
            git_val = f"{project.git_branch or 'main'} ({project.git_commit_count or 0} commits)" if project.git_available else "Not a Git repo"
            kpis.append(ModeKPI(
                key="git_tracking",
                label="Version Control",
                value=git_val,
                status="healthy" if project.git_available else "info",
                description="Git repository integration and branch tracking status.",
            ))

        elif mode == "maintenance":
            # 1. Maintenance Risk Points (Heuristic)
            maint_findings = [
                f for f in findings if f.category in ["Maintainability & Clean Code", "Maintainability", "Error & Exception Handling", "Error Handling", "Resource Management", "Resources"]
            ]
            risk_points = round(sum(f.mode_priority_score for f in maint_findings), 1)
            kpis.append(ModeKPI(
                key="maintenance_risk_points",
                label="Maintenance Risk Points (Heuristic)",
                value=risk_points,
                unit="pts",
                status="healthy" if risk_points < 100 else "warning" if risk_points < 300 else "critical",
                description="Weighted risk points derived from maintainability and error-handling findings (heuristic).",
            ))

            # 2. Structural Hotspots (Nodes with high bidirectional coupling)
            hotspots = sum(1 for nid, ind in in_degrees.items() if ind >= 3 and out_degrees.get(nid, 0) >= 3)
            kpis.append(ModeKPI(
                key="structural_hotspots",
                label="Structural Hotspots",
                value=hotspots,
                unit="nodes",
                status="healthy" if hotspots == 0 else "warning" if hotspots < 4 else "critical",
                description="Components exhibiting high bidirectional coupling (fan-in >= 3 and fan-out >= 3).",
            ))

            # 3. Change Blast Radius (Average reachable nodes via BFS, depth <= 2)
            blast_radius_avg = 0.0
            if nodes:
                sample_nodes = list(in_degrees.keys())[:20]
                reachable_counts = []
                for root in sample_nodes:
                    visited = set([root])
                    queue = deque([(root, 0)])
                    while queue:
                        curr, dist = queue.popleft()
                        if dist >= 2:
                            continue
                        for nxt in adj_list.get(curr, []):
                            if nxt not in visited:
                                visited.add(nxt)
                                queue.append((nxt, dist + 1))
                    reachable_counts.append(len(visited) - 1)
                if reachable_counts:
                    blast_radius_avg = round(sum(reachable_counts) / len(reachable_counts), 1)

            kpis.append(ModeKPI(
                key="change_blast_radius",
                label="Change Blast Radius",
                value=blast_radius_avg,
                unit="nodes",
                status="healthy" if blast_radius_avg < 5.0 else "warning" if blast_radius_avg < 15.0 else "critical",
                description="Average downstream components reachable within 2 relationship hops.",
            ))

            # 4. Unhandled Error Paths
            err_findings = sum(1 for f in findings if f.category in ["Error & Exception Handling", "Error Handling"])
            kpis.append(ModeKPI(
                key="unhandled_error_paths",
                label="Unhandled Error Paths",
                value=err_findings,
                unit="findings",
                status="healthy" if err_findings == 0 else "warning",
                description="Missing try/catch blocks, bare exception handlers, or swallowed errors.",
            ))

        elif mode == "modernization":
            # 1. Inter-Module Coupling
            inter_file_calls = sum(
                1 for e in edges if str(getattr(e.relationship_type, "value", e.relationship_type)).upper() in ["CALLS", "IMPORTS", "DEPENDS_ON"]
            )
            coupling_ratio = round(inter_file_calls / max(1, total_files), 1)
            kpis.append(ModeKPI(
                key="inter_module_coupling",
                label="Inter-Module Coupling",
                value=coupling_ratio,
                unit="edges/file",
                status="healthy" if coupling_ratio < 6.0 else "warning" if coupling_ratio < 15.0 else "critical",
                description="Average cross-component relationships and call edges per repository file.",
            ))

            # 2. Monolithic Hotspots (>400 LOC)
            large_files = sum(1 for f in source_files if (f.lines_of_code or 0) > CONFIG_LOC_THRESHOLD)
            kpis.append(ModeKPI(
                key="monolithic_hotspots",
                label=f"Monolithic Files (>{CONFIG_LOC_THRESHOLD} LOC)",
                value=large_files,
                unit="files",
                status="healthy" if large_files == 0 else "warning" if large_files < 3 else "critical",
                description=f"Source files exceeding the {CONFIG_LOC_THRESHOLD} LOC screening threshold.",
            ))

            # 3. External Dependencies to Audit
            dep_count = sum(1 for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() == "DEPENDENCY")
            kpis.append(ModeKPI(
                key="legacy_dependencies",
                label="External Packages",
                value=dep_count,
                unit="packages",
                status="info",
                description="Third-party packages requiring migration and dependency compatibility auditing.",
            ))

            # 4. Modularization Targets (Deduplicated across large files and high out-degree entities)
            candidate_keys = set()
            for f in source_files:
                if (f.lines_of_code or 0) > CONFIG_LOC_THRESHOLD:
                    candidate_keys.add(f"file:{f.relative_path or f.filename}")
            node_map = {str(n.id): n for n in nodes}
            for nid, outd in out_degrees.items():
                if outd >= 5:
                    n_obj = node_map.get(nid)
                    if n_obj and getattr(n_obj, "file_path", None):
                        candidate_keys.add(f"file:{n_obj.file_path}")
                    elif n_obj and getattr(n_obj, "label", None):
                        candidate_keys.add(f"node:{n_obj.label}")
                    else:
                        candidate_keys.add(f"node:{nid}")
            modular_candidates = len(candidate_keys)
            kpis.append(ModeKPI(
                key="modularization_targets",
                label="Modularization Targets",
                value=modular_candidates,
                unit="candidates",
                status="warning" if modular_candidates > 0 else "healthy",
                description="Components exhibiting excessive outward dependencies or bloated file sizes (deduplicated).",
            ))

        elif mode == "security_reliability":
            # 1. Critical Security Findings
            sec_crit = sum(
                1 for f in findings
                if f.category in ["Security & Vulnerabilities", "Security", "Memory & Safety", "Memory"]
                and f.original_severity == "CRITICAL"
            )
            sec_high = sum(
                1 for f in findings
                if f.category in ["Security & Vulnerabilities", "Security", "Memory & Safety", "Memory"]
                and f.original_severity == "HIGH"
            )
            kpis.append(ModeKPI(
                key="critical_security_findings",
                label="Critical Security Findings",
                value=sec_crit,
                unit="critical",
                status="healthy" if sec_crit == 0 else "critical",
                description="Confirmed high-risk security findings (injection, buffer overflow, hardcoded secrets).",
            ))

            # 2. Memory Safety Violations
            mem_alerts = sum(1 for f in findings if f.category in ["Memory & Safety", "Memory"])
            kpis.append(ModeKPI(
                key="memory_safety_violations",
                label="Memory Safety Violations",
                value=mem_alerts,
                unit="findings",
                status="healthy" if mem_alerts == 0 else "warning" if mem_alerts < 4 else "critical",
                description="Pointer violations, unsafe memory manipulation, or missing buffer bounds.",
            ))

            # 3. Security Risk Index (Heuristic)
            total_sec = sum(1 for f in findings if f.category in ["Security & Vulnerabilities", "Security", "Memory & Safety", "Memory"])
            sec_penalty = (sec_crit * 30) + (sec_high * 15) + (total_sec * 2)
            sec_score = max(0, 100 - sec_penalty)
            kpis.append(ModeKPI(
                key="security_risk_index",
                label="Security Posture (Heuristic)",
                value=f"{sec_score}/100",
                status="healthy" if sec_score >= 80 else "warning" if sec_score >= 50 else "critical",
                description="Heuristic security posture score derived from static analysis findings.",
            ))

            # 4. Resilience Weaknesses
            resilience_count = sum(
                1 for f in findings if f.category in ["Error & Exception Handling", "Error Handling", "Resource Management", "Resources"]
            )
            kpis.append(ModeKPI(
                key="resilience_weaknesses",
                label="Resilience Weaknesses",
                value=resilience_count,
                unit="issues",
                status="healthy" if resilience_count == 0 else "warning",
                description="Unhandled error paths and resource leak risks that could impact operational stability.",
            ))

        return kpis

    def _generate_mode_recommendations(
        self,
        mode: str,
        project: Project,
        files: List[RepositoryFile],
        nodes: List[GraphNode],
        edges: List[GraphEdge],
        in_degrees: Dict[str, int],
        out_degrees: Dict[str, int],
        findings: List[PrioritizedFinding],
        node_map: Dict[str, GraphNode],
    ) -> List[ModeRecommendation]:
        """Produce concrete, actionable, evidence-linked recommendations grounded in real project data."""
        recs: List[ModeRecommendation] = []
        rec_counter = 0

        def add_rec(
            title: str,
            category: str,
            priority: str,
            reason: str,
            evidence: List[str],
            files_list: List[str],
            lines_list: List[int],
            nodes_list: List[str],
            finding_ids: List[str],
            step: str,
            target_page: str,
            limitations: Optional[str] = None,
        ):
            nonlocal rec_counter
            rec_counter += 1
            rec_id = f"rec_{mode}_{rec_counter}"
            recs.append(
                ModeRecommendation(
                    id=rec_id,
                    recommendation_id=rec_id,
                    title=title,
                    mode=mode,
                    category=category,
                    priority=priority,
                    reason=reason,
                    supporting_evidence=evidence,
                    evidence=evidence,
                    affected_files=files_list[:5],
                    file_paths=files_list[:5],
                    line_numbers=lines_list[:5],
                    affected_nodes=nodes_list[:5],
                    graph_node_ids=nodes_list[:5],
                    finding_ids=finding_ids[:5],
                    actionable_next_step=step,
                    confidence="CONFIRMED" if len(evidence) > 0 else "HIGH",
                    target_page=target_page,
                    limitations=limitations,
                )
            )

        # REC-1: Top prioritized findings (Security, Standards, Error Handling)
        for f in findings[:3]:
            if f.mode_priority in ["CRITICAL", "HIGH"]:
                target_p = "security" if "Security" in f.category else "standards" if "Standards" in f.category else "verification"
                add_rec(
                    title=f"Resolve {f.original_severity} {f.rule_name}",
                    category=f.category,
                    priority=f.mode_priority,
                    reason=f.explanation or f.why_it_matters or "Static rule violation requires remediation.",
                    evidence=[
                        f"Rule ID: {f.rule_id} in {f.file}:{f.line_start}",
                        f"Evidence: {f.evidence}" if f.evidence else f"Finding in {f.file}",
                    ],
                    files_list=[f.file] if f.file else [],
                    lines_list=[f.line_start] if f.line_start else [],
                    nodes_list=[],
                    finding_ids=[f.rule_id],
                    step=f.recommendation or "Inspect source file and address the flagged pattern.",
                    target_page=target_p,
                    limitations="Based on static code analysis rules without runtime validation.",
                )

        # REC-2: Structural Hotspot Recommendations (Maintenance, Modernization, Reverse Eng)
        hotspot_nodes = []
        for nid, ind in in_degrees.items():
            outd = out_degrees.get(nid, 0)
            if ind >= 3 and outd >= 3:
                node = node_map.get(nid)
                if node:
                    hotspot_nodes.append((node, ind, outd))

        hotspot_nodes.sort(key=lambda x: x[1] * x[2], reverse=True)
        if hotspot_nodes and mode in ["maintenance", "modernization", "reverse_engineering"]:
            top_node, ind, outd = hotspot_nodes[0]
            add_rec(
                title=f"Decouple Architectural Hotspot: {top_node.label}",
                category="Structural Fragility",
                priority="HIGH" if mode == "maintenance" else "MEDIUM",
                reason=(
                    f"Entity '{top_node.label}' exhibits high bidirectional coupling: "
                    f"called by {ind} components (fan-in) while depending on {outd} components (fan-out)."
                ),
                evidence=[
                    f"Node ID: {top_node.id} ({top_node.node_type})",
                    f"Fan-In: {ind} callers, Fan-Out: {outd} callees",
                    f"Source File: {top_node.file_path or 'unknown'}",
                ],
                files_list=[top_node.file_path] if top_node.file_path else [],
                lines_list=[],
                nodes_list=[top_node.label, str(top_node.id)],
                finding_ids=[],
                step="Extract shared interfaces or split functionality using Dependency Inversion to reduce blast radius.",
                target_page="impact",
                limitations="Coupling counts reflect static call and import relationships in the PKG.",
            )

        # REC-3: Monolithic File Recommendations (Modernization, Development)
        large_files = [f for f in files if (f.lines_of_code or 0) > CONFIG_LOC_THRESHOLD and not f.is_config_file and not f.is_documentation]
        large_files.sort(key=lambda f: f.lines_of_code or 0, reverse=True)
        if large_files and mode in ["modernization", "development"]:
            big_file = large_files[0]
            add_rec(
                title=f"Decompose Monolithic File: {big_file.filename}",
                category="Architectural Restructuring",
                priority="HIGH" if (big_file.lines_of_code or 0) > 600 else "MEDIUM",
                reason=f"File '{big_file.relative_path}' contains {big_file.lines_of_code} lines of code, exceeding the {CONFIG_LOC_THRESHOLD} LOC modularity threshold.",
                evidence=[
                    f"Path: {big_file.relative_path}",
                    f"Lines of Code: {big_file.lines_of_code}",
                    f"Language: {big_file.language}",
                ],
                files_list=[big_file.relative_path],
                lines_list=[1],
                nodes_list=[],
                finding_ids=[],
                step="Separate cohesive classes or functions into distinct module files under a dedicated package directory.",
                target_page="code",
                limitations=f"Screening threshold configured at {CONFIG_LOC_THRESHOLD} LOC. Does not prove complexity on its own.",
            )

        # REC-4: Reverse Engineering Mode Recommendations
        if mode == "reverse_engineering":
            dep_nodes = [n for n in nodes if str(getattr(n.node_type, "value", n.node_type)).upper() == "DEPENDENCY"]
            if dep_nodes:
                add_rec(
                    title=f"Audit Package Dependencies ({len(dep_nodes)} recovered)",
                    category="Knowledge Graph Verification",
                    priority="LOW",
                    reason="External third-party packages were discovered in source import statements.",
                    evidence=[f"Sample dependency: {d.label}" for d in dep_nodes[:3]],
                    files_list=[],
                    lines_list=[],
                    nodes_list=[d.label for d in dep_nodes[:4]],
                    finding_ids=[],
                    step="Review the Import Analysis page and Call Graph to verify external library boundary contracts.",
                    target_page="imports",
                    limitations="Reflects declared import names, including standard library packages.",
                )

        # REC-5: Security & Reliability Fallback if clean
        if mode == "security_reliability" and len(recs) == 0:
            add_rec(
                title="Maintain Proactive Security Hygiene",
                category="Security Baseline",
                priority="LOW",
                reason="No critical or high severity security vulnerabilities were detected in static AST analysis.",
                evidence=["Static scanner rule audit completed across all supported repository source files."],
                files_list=[],
                lines_list=[],
                nodes_list=[],
                finding_ids=[],
                step="Continue monitoring third-party dependency updates and run regression security scans upon pull requests.",
                target_page="security",
                limitations="Static analysis boundary: Negative findings indicate absence of known static AST patterns, not absence of all vulnerabilities or runtime security issues.",
            )

        return recs

    def _generate_summary(
        self,
        mode: str,
        project: Project,
        kpis: List[ModeKPI],
        findings: List[PrioritizedFinding],
        recs: List[ModeRecommendation],
    ) -> str:
        """Construct a grounded descriptive summary for the mode."""
        mode_label = SDLC_MODES.get(mode, SDLC_MODES[DEFAULT_SDLC_MODE]).label
        crit_count = sum(1 for f in findings if f.mode_priority == "CRITICAL")
        high_count = sum(1 for f in findings if f.mode_priority == "HIGH")

        return (
            f"Evaluated project '{project.name}' under '{mode_label}' perspective. "
            f"Derived {len(kpis)} evidence-grounded KPIs, prioritized {len(findings)} findings "
            f"({crit_count} Critical, {high_count} High in this mode), and generated "
            f"{len(recs)} actionable recommendations directly linked to source files and graph nodes."
        )


async def update_project_sdlc_mode(db: AsyncSession, project_id: str, mode: str) -> str:
    """Update and persist the active SDLC mode for a project."""
    if not mode:
        raise ValueError("Mode identifier is required")
    clean_mode = mode.strip().lower()
    if clean_mode not in SDLC_MODES:
        raise ValueError(f"Invalid SDLC mode '{mode}'. Supported modes: {list(SDLC_MODES.keys())}")

    project_res = await db.execute(select(Project).where(Project.id == project_id))
    project = project_res.scalar_one_or_none()
    if not project:
        raise ValueError(f"Project '{project_id}' not found")

    project.current_sdlc_mode = clean_mode
    await db.commit()
    logger.info("Project SDLC mode updated", project_id=project_id, new_mode=clean_mode)
    return clean_mode
