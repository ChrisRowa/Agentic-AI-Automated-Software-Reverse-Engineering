"""
SysML Evidence and Validation Engine.
Validates extracted SysML models against underlying Program Knowledge Graph (PKG)
entities and source files. Enforces provenance integrity and provides automated
Mermaid syntax validation via headless Mermaid parser.
"""

from typing import Dict, Any, List, Optional
import os
import json
import shutil
import subprocess
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import GraphNode, RepositoryFile
from backend.sysml.ir import SysMLModel

logger = structlog.get_logger(__name__)


def validate_mermaid_syntax(code: str) -> Dict[str, Any]:
    """
    Validates Mermaid diagram code using the official headless Mermaid parser.
    Returns: {"valid": bool, "error": Optional[str]}
    """
    if not code or not code.strip():
        return {"valid": False, "error": "Empty diagram markup"}

    cleaned = code.strip()
    # Strip markdown code fences if accidentally present
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    node_bin = shutil.which("node")
    script_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../../scripts/validate_mermaid.mjs")
    )

    if node_bin and os.path.exists(script_path):
        try:
            proc = subprocess.run(
                [node_bin, script_path],
                input=cleaned,
                text=True,
                capture_output=True,
                timeout=10,
            )
            out = proc.stdout.strip()
            if out:
                data = json.loads(out)
                return {"valid": bool(data.get("valid", False)), "error": data.get("error")}
            err = proc.stderr.strip()
            if err:
                return {"valid": False, "error": err}
        except Exception as exc:
            logger.warning("Mermaid node parser execution failed, falling back to static lint", error=str(exc))

    return _fallback_mermaid_lint(cleaned)


def _fallback_mermaid_lint(code: str) -> Dict[str, Any]:
    """Static fallback verification for Mermaid syntax when Node is unavailable."""
    lines = [l.strip() for l in code.splitlines() if l.strip() and not l.strip().startswith("%%")]
    if not lines:
        return {"valid": False, "error": "Diagram has no executable statements"}

    header = lines[0].split()[0]
    valid_headers = [
        "classDiagram", "classDiagram-v2",
        "flowchart", "graph",
        "sequenceDiagram",
        "stateDiagram", "stateDiagram-v2",
        "erDiagram", "gantt", "pie", "requirementDiagram"
    ]
    if not any(header.startswith(vh) for vh in valid_headers):
        return {"valid": False, "error": f"Invalid Mermaid diagram header: '{header}'"}

    # Basic brace balance check
    open_braces = code.count("{")
    close_braces = code.count("}")
    if open_braces != close_braces:
        return {"valid": False, "error": f"Unbalanced braces: {open_braces} open vs {close_braces} close"}

    return {"valid": True, "error": None}


async def validate_sysml_model(
    db: AsyncSession, project_id: str, model: SysMLModel
) -> Dict[str, Any]:
    """
    Perform deep validation of a SysML model:
    1. Node Provenance: verify referenced PKG nodes exist in database
    2. Source Grounding: verify referenced source files exist in repository
    3. Fact vs Inference: categorize verified facts vs heuristic inferences
    4. Relationship Integrity: check for dangling connectors
    """
    logger.info("Validating SysML Model against PKG", project_id=project_id)

    # 1. Fetch valid PKG node IDs and File paths
    node_res = await db.execute(
        select(GraphNode.id).where(GraphNode.project_id == project_id)
    )
    valid_node_ids = {str(nid) for nid in node_res.scalars().all()}

    file_res = await db.execute(
        select(RepositoryFile.relative_path).where(RepositoryFile.project_id == project_id)
    )
    valid_files = {f.replace("\\", "/") for f in file_res.scalars().all() if f}

    warnings: List[str] = []
    verified_blocks = 0
    inferred_blocks = 0
    grounded_provenance_count = 0

    # 2. Validate Blocks
    for b in model.blocks:
        prov = b.provenance
        if prov.pkg_node_id and prov.pkg_node_id in valid_node_ids:
            grounded_provenance_count += 1
        elif prov.pkg_node_id:
            warnings.append(f"Block '{b.name}' references non-existent PKG node ID '{prov.pkg_node_id}'.")

        if prov.file_path:
            norm_path = prov.file_path.replace("\\", "/")
            if not any(vf in norm_path or norm_path in vf for vf in valid_files):
                warnings.append(f"Block '{b.name}' references unindexed file path '{prov.file_path}'.")

        if prov.resolution_status == "RESOLVED":
            verified_blocks += 1
        else:
            inferred_blocks += 1

    # 3. Validate Connectors
    valid_block_ids = {b.id for b in model.blocks}
    verified_connectors = 0
    for c in model.connectors:
        if c.source_block_id not in valid_block_ids or c.target_block_id not in valid_block_ids:
            warnings.append(f"Connector '{c.id}' has dangling endpoints: {c.source_block_id} -> {c.target_block_id}")
        else:
            verified_connectors += 1

    # 4. Validate Requirements Satisfy Links
    orphan_requirements = 0
    satisfied_requirements = 0
    for r in model.requirements:
        if not r.satisfied_by_blocks:
            orphan_requirements += 1
        else:
            satisfied_requirements += 1

    total_blocks = len(model.blocks)
    provenance_integrity_pct = (
        round((grounded_provenance_count / total_blocks) * 100, 1) if total_blocks else 100.0
    )

    return {
        "is_valid": len(warnings) == 0,
        "provenance_integrity_pct": provenance_integrity_pct,
        "total_blocks": total_blocks,
        "verified_blocks": verified_blocks,
        "inferred_blocks": inferred_blocks,
        "total_connectors": len(model.connectors),
        "verified_connectors": verified_connectors,
        "total_requirements": len(model.requirements),
        "satisfied_requirements": satisfied_requirements,
        "orphan_requirements": orphan_requirements,
        "warnings": warnings,
        "semantics_level": "SysML v1.6 Evidence-Grounded Profile",
    }
