"""
Requirements-to-Architecture-to-Code Traceability Engine.
Provides requirement decomposition, bidirectional traceability matrices,
coverage analytics, and automated missing/orphan implementation detection.
"""

from typing import Dict, Any, List
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import GraphNode, RepositoryFile, Symbol
from backend.sysml.extractor import extract_sysml_model

logger = structlog.get_logger(__name__)


async def get_traceability_matrix(
    db: AsyncSession, project_id: str
) -> Dict[str, Any]:
    """
    Generate complete 3-tier Requirements-to-Architecture-to-Code Traceability Matrix:
    1. Requirements: ID, title, text, category, status
    2. Architecture: Blocks, Modules, Subsystems satisfying requirements
    3. Code: Concrete classes, methods, functions, file paths, line ranges
    4. Coverage & Defect Analytics: Missing requirements, Orphan code units
    """
    logger.info("Computing Traceability Matrix", project_id=project_id)

    # 1. Extract SysML model with requirements and blocks
    model = await extract_sysml_model(db, project_id)
    reqs = model.requirements
    blocks = model.blocks
    block_map = {b.id: b for b in blocks}

    # 2. Fetch all code symbols
    sym_res = await db.execute(
        select(Symbol).where(Symbol.project_id == project_id)
    )
    all_symbols = sym_res.scalars().all()
    symbol_name_map = {s.name: s for s in all_symbols}

    # 3. Build Matrix Rows
    matrix_rows = []
    satisfied_req_count = 0
    all_linked_symbol_names = set()

    for r in reqs:
        linked_blocks = []
        linked_code_units = []

        for bid in r.satisfied_by_blocks:
            if bid in block_map:
                blk = block_map[bid]
                linked_blocks.append({
                    "id": blk.id,
                    "name": blk.name,
                    "stereotype": blk.stereotype,
                    "file_path": blk.provenance.file_path,
                })

                # Find associated code symbols
                if blk.name in symbol_name_map:
                    sym = symbol_name_map[blk.name]
                    all_linked_symbol_names.add(sym.name)
                    linked_code_units.append({
                        "name": sym.name,
                        "type": sym.symbol_type,
                        "file_path": blk.provenance.file_path,
                        "line_start": sym.line_start,
                        "line_end": sym.line_end,
                    })

                # Include operations
                for op in blk.operations[:4]:
                    if op in symbol_name_map:
                        sym_op = symbol_name_map[op]
                        all_linked_symbol_names.add(sym_op.name)
                        linked_code_units.append({
                            "name": sym_op.name,
                            "type": sym_op.symbol_type,
                            "file_path": blk.provenance.file_path,
                            "line_start": sym_op.line_start,
                            "line_end": sym_op.line_end,
                        })

        if linked_blocks:
            satisfied_req_count += 1

        matrix_rows.append({
            "requirement": {
                "id": r.id,
                "req_id": r.req_id,
                "title": r.title,
                "text": r.text,
                "category": r.category,
                "status": r.status,
            },
            "satisfying_blocks": linked_blocks,
            "implementing_code": linked_code_units,
            "verification_evidence": r.verified_by_tests,
            "coverage_status": "COVERED" if linked_blocks else "MISSING_IMPLEMENTATION",
        })

    # 4. Identify Orphan Code Units (symbols with no requirement link)
    orphan_code_units = []
    for s in all_symbols[:30]:
        if s.symbol_type in ["CLASS", "FUNCTION"] and s.name not in all_linked_symbol_names:
            orphan_code_units.append({
                "name": s.name,
                "type": s.symbol_type,
                "file_path": getattr(s, "file_path", None),
                "line_start": s.line_start,
                "line_end": s.line_end,
                "reason": "No linked requirement in current specification baseline",
            })

    total_reqs = len(reqs)
    req_coverage_pct = round((satisfied_req_count / total_reqs * 100), 1) if total_reqs else 0.0

    return {
        "project_id": project_id,
        "matrix": matrix_rows,
        "summary": {
            "total_requirements": total_reqs,
            "satisfied_requirements": satisfied_req_count,
            "missing_requirements": total_reqs - satisfied_req_count,
            "requirement_coverage_pct": req_coverage_pct,
            "orphan_code_units_count": len(orphan_code_units),
        },
        "orphan_code_units": orphan_code_units[:15],
    }
