"""
Advanced Code Explorer Service.
Provides hierarchical repository tree navigation, in-file symbol outlines,
and deep symbol context (callers, callees, inheritance, dependencies)
backed directly by the Program Knowledge Graph.
"""

from typing import Dict, Any, List, Optional
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import (
    RepositoryFile, Symbol, GraphNode, GraphEdge,
)

logger = structlog.get_logger(__name__)


async def get_project_file_tree(db: AsyncSession, project_id: str) -> List[Dict[str, Any]]:
    """
    Build a nested directory and file hierarchy from RepositoryFile records.
    Returns a list of root-level tree nodes with nested children.
    """
    result = await db.execute(
        select(RepositoryFile).where(RepositoryFile.project_id == project_id)
    )
    files = result.scalars().all()

    # Pre-fetch symbol counts per file
    sym_result = await db.execute(
        select(Symbol.file_id).where(Symbol.project_id == project_id)
    )
    symbol_counts: Dict[str, int] = {}
    for fid in sym_result.scalars().all():
        if fid:
            fid_str = str(fid)
            symbol_counts[fid_str] = symbol_counts.get(fid_str, 0) + 1

    # Build hierarchical tree
    root_dict: Dict[str, Any] = {"name": "root", "type": "directory", "children": {}}

    for f in files:
        rel_path = (f.relative_path or f.file_path or "").replace("\\", "/").strip("/")
        parts = rel_path.split("/") if rel_path else ["unnamed_file"]
        
        curr = root_dict
        for i, part in enumerate(parts):
            is_last = (i == len(parts) - 1)
            if is_last:
                curr["children"][part] = {
                    "id": str(f.id),
                    "name": part,
                    "path": rel_path,
                    "type": "file",
                    "language": f.language,
                    "size_bytes": f.size_bytes or 0,
                    "lines_of_code": f.lines_of_code or 0,
                    "symbol_count": symbol_counts.get(str(f.id), 0),
                    "is_test": "test" in rel_path.lower() or part.startswith("test_"),
                    "is_config": part.lower() in [
                        "package.json", "requirements.txt", "setup.py", "dockerfile",
                        "tsconfig.json", "vite.config.ts", ".gitignore", "pyproject.toml"
                    ],
                }
            else:
                if part not in curr["children"]:
                    curr["children"][part] = {
                        "name": part,
                        "path": "/".join(parts[: i + 1]),
                        "type": "directory",
                        "children": {},
                    }
                curr = curr["children"][part]

    def flatten_tree(node: Dict[str, Any]) -> List[Dict[str, Any]]:
        children = []
        for key, child in sorted(
            node.get("children", {}).items(),
            key=lambda x: (0 if x[1]["type"] == "directory" else 1, x[0].lower()),
        ):
            if child["type"] == "directory":
                children.append({
                    "name": child["name"],
                    "path": child["path"],
                    "type": "directory",
                    "children": flatten_tree(child),
                })
            else:
                children.append(child)
        return children

    return flatten_tree(root_dict)


async def get_file_symbol_outline(
    db: AsyncSession, project_id: str, file_id: str
) -> List[Dict[str, Any]]:
    """
    Get structured symbol outline (classes, functions, methods) for a file.
    Hierarchically groups methods under their parent classes.
    """
    result = await db.execute(
        select(Symbol).where(
            Symbol.project_id == project_id,
            Symbol.file_id == file_id,
        ).order_by(Symbol.line_start)
    )
    symbols = result.scalars().all()

    # Separate classes, methods, and functions
    classes: Dict[str, Dict[str, Any]] = {}
    top_level: List[Dict[str, Any]] = []

    for s in symbols:
        item = {
            "id": str(s.id),
            "name": s.name,
            "qualified_name": s.qualified_name,
            "type": s.symbol_type,
            "line_start": s.line_start,
            "line_end": s.line_end,
            "signature": s.signature,
            "docstring": s.docstring,
            "parent_symbol_id": str(s.parent_symbol_id) if s.parent_symbol_id else None,
            "methods": [],
        }
        if s.symbol_type == "CLASS":
            classes[str(s.id)] = item
            top_level.append(item)
        elif s.parent_symbol_id and str(s.parent_symbol_id) in classes:
            classes[str(s.parent_symbol_id)]["methods"].append(item)
        elif s.symbol_type == "METHOD" and s.qualified_name and "." in s.qualified_name:
            parent_name = s.qualified_name.split(".")[-2]
            parent_match = next((c for c in classes.values() if c["name"] == parent_name), None)
            if parent_match:
                parent_match["methods"].append(item)
            else:
                top_level.append(item)
        else:
            top_level.append(item)

    return top_level


async def get_symbol_context(
    db: AsyncSession, project_id: str, symbol_name_or_id: str
) -> Dict[str, Any]:
    """
    Retrieve comprehensive architectural context for a symbol:
    - Originating PKG node and source file location
    - Callers (incoming CALLS edges with resolution status)
    - Callees (outgoing CALLS edges with resolution status)
    - Base classes & derived classes (INHERITS edges)
    - Module dependencies (DEPENDS_ON / IMPORTS edges)
    """
    # 1. Resolve seed node
    node_query = select(GraphNode).where(
        GraphNode.project_id == project_id,
        (GraphNode.id == symbol_name_or_id)
        | (GraphNode.label == symbol_name_or_id)
        | (GraphNode.qualified_name == symbol_name_or_id),
    )
    node_res = await db.execute(node_query)
    seed = node_res.scalars().first()

    if not seed:
        # Fallback substring search
        node_res2 = await db.execute(
            select(GraphNode).where(
                GraphNode.project_id == project_id,
                GraphNode.label.ilike(f"%{symbol_name_or_id}%"),
            ).limit(1)
        )
        seed = node_res2.scalars().first()

    if not seed:
        return {
            "found": False,
            "symbol": symbol_name_or_id,
            "error": f"Symbol '{symbol_name_or_id}' not found in project knowledge graph.",
        }

    seed_id = str(seed.id)

    # 2. Incoming Edges (Callers, Inherited-by)
    in_edges_res = await db.execute(
        select(GraphEdge, GraphNode)
        .join(GraphNode, GraphNode.id == GraphEdge.source_id)
        .where(
            GraphEdge.project_id == project_id,
            GraphEdge.target_id == seed_id,
        )
        .limit(50)
    )
    callers = []
    derived_classes = []
    for edge, snode in in_edges_res.all():
        item = {
            "id": str(snode.id),
            "label": snode.label,
            "type": snode.node_type,
            "file": snode.file_path,
            "line_start": snode.line_start,
            "relationship": edge.relationship_type,
            "confidence": float(edge.confidence or 1.0),
            "resolution_status": (edge.properties or {}).get("resolution_status", "RESOLVED"),
        }
        if edge.relationship_type == "CALLS":
            callers.append(item)
        elif edge.relationship_type == "INHERITS":
            derived_classes.append(item)

    # 3. Outgoing Edges (Callees, Inherits, Depends_On)
    out_edges_res = await db.execute(
        select(GraphEdge, GraphNode)
        .join(GraphNode, GraphNode.id == GraphEdge.target_id)
        .where(
            GraphEdge.project_id == project_id,
            GraphEdge.source_id == seed_id,
        )
        .limit(50)
    )
    callees = []
    base_classes = []
    dependencies = []
    for edge, tnode in out_edges_res.all():
        item = {
            "id": str(tnode.id),
            "label": tnode.label,
            "type": tnode.node_type,
            "file": tnode.file_path,
            "line_start": tnode.line_start,
            "relationship": edge.relationship_type,
            "confidence": float(edge.confidence or 1.0),
            "resolution_status": (edge.properties or {}).get("resolution_status", "RESOLVED"),
        }
        if edge.relationship_type == "CALLS":
            callees.append(item)
        elif edge.relationship_type == "INHERITS":
            base_classes.append(item)
        elif edge.relationship_type in ["DEPENDS_ON", "IMPORTS", "CONNECTS_TO"]:
            dependencies.append(item)

    return {
        "found": True,
        "symbol": {
            "id": str(seed.id),
            "label": seed.label,
            "qualified_name": seed.qualified_name,
            "type": seed.node_type,
            "file_path": seed.file_path,
            "line_start": seed.line_start,
            "line_end": seed.line_end,
            "language": seed.language,
            "properties": seed.properties or {},
        },
        "context": {
            "callers": callers,
            "callees": callees,
            "base_classes": base_classes,
            "derived_classes": derived_classes,
            "dependencies": dependencies,
            "metrics": {
                "incoming_calls_count": len(callers),
                "outgoing_calls_count": len(callees),
                "inheritance_depth": len(base_classes),
                "dependency_fan_out": len(dependencies),
            },
        },
    }
