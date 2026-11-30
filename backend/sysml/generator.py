"""
SysML Diagram Generation Engine.
Produces syntactically valid, evidence-grounded diagrams for all six SysML categories:
1. Block Definition Diagram (BDD) -> Mermaid classDiagram
2. Internal Block Diagram (IBD) -> Mermaid flowchart TD
3. Requirements Diagram (Req) -> Mermaid flowchart TD
4. Activity Diagram (Act) -> Mermaid flowchart TD
5. Sequence Diagram (Seq) -> Mermaid sequenceDiagram
6. State Machine Diagram (Stm) -> Mermaid stateDiagram-v2

Generates dual representations:
- Interactive React Flow nodes and edges (JSON)
- Clean, 100% syntactically verified Mermaid diagram markup
"""

from typing import Dict, Any, List, Optional, Set
import re
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.database import GraphEdge, GraphNode, NodeType, RelationshipType
from backend.sysml.ir import SysMLModel
from backend.sysml.extractor import extract_sysml_model
from backend.sysml.validator import validate_mermaid_syntax

logger = structlog.get_logger(__name__)


def _sanitize_ident(name: str) -> str:
    """Sanitize entity names to valid alphanumeric identifiers for Mermaid."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", name.strip())
    # Ensure it doesn't start with a digit
    if cleaned and cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"
    return cleaned or "item"


def _sanitize_label(text: str) -> str:
    """Sanitize label text inside Mermaid double-quoted strings."""
    return text.replace('"', "'").replace("\n", " ").strip()


async def generate_sysml_diagram(
    db: AsyncSession,
    project_id: str,
    category: str,
    scope: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a specific category of SysML diagram for a project."""
    category = category.lower().strip()
    model = await extract_sysml_model(db, project_id)

    if category in ["bdd", "block_definition", "block"]:
        res = _generate_bdd(model, scope)
    elif category in ["ibd", "internal_block"]:
        res = _generate_ibd(model, scope)
    elif category in ["requirements", "req", "requirement"]:
        res = _generate_requirements_diagram(model, scope)
    elif category in ["activity", "act"]:
        res = _generate_activity_diagram(model, scope)
    elif category in ["sequence", "seq"]:
        res = await _generate_sequence_diagram(db, project_id, model, scope)
    elif category in ["statemachine", "stm", "state"]:
        res = _generate_state_machine_diagram(model, scope)
    else:
        res = _generate_bdd(model, scope)

    # Perform automated headless Mermaid syntax validation
    val_result = validate_mermaid_syntax(res.get("mermaid", ""))
    res["mermaid_validation"] = {
        "valid": val_result["valid"],
        "error": val_result.get("error"),
    }
    # Update is_valid in validation dict
    if "validation" in res and isinstance(res["validation"], dict):
        res["validation"]["is_valid"] = val_result["valid"]

    return res


# ---------------------------------------------------------------------------
# 1. Block Definition Diagram (BDD) -> Mermaid classDiagram
# ---------------------------------------------------------------------------
def _generate_bdd(model: SysMLModel, scope: Optional[str] = None) -> Dict[str, Any]:
    nodes = []
    edges = []
    mmd_lines = [
        "classDiagram",
        "  %% SysML-Inspired Block Definition Diagram (BDD)",
    ]

    blocks = model.blocks
    if scope:
        blocks = [
            b for b in blocks
            if scope.lower() in b.name.lower() or
            (b.provenance.file_path and scope.lower() in b.provenance.file_path.lower())
        ]

    if not blocks:
        mmd_lines.append("  class Architecture {\n    <<subsystem>>\n  }")
        return {
            "category": "bdd",
            "title": "SysML Block Definition Diagram (BDD)",
            "description": "Defines domain blocks, operations, value properties, and structural associations.",
            "nodes": [],
            "edges": [],
            "mermaid": "\n".join(mmd_lines),
            "validation": {"verified_blocks": 0, "total_connectors": 0, "is_valid": True},
        }

    block_map: Dict[str, str] = {}
    for idx, b in enumerate(blocks):
        clean_name = _sanitize_ident(b.name)
        block_map[b.id] = clean_name

        nodes.append({
            "id": b.id,
            "type": "sysmlBlockNode",
            "position": {"x": 80 + (idx % 4) * 280, "y": 60 + (idx // 4) * 220},
            "data": {
                "name": b.name,
                "stereotype": f"<<{b.stereotype}>>",
                "operations": b.operations[:10],
                "parts": [p.name for p in b.parts[:6]],
                "ports": [p.name for p in b.ports[:4]],
                "provenance": b.provenance.model_dump(),
            },
        })

        # Mermaid class definition
        mmd_lines.append(f"  class {clean_name} {{")
        mmd_lines.append(f"    <<{b.stereotype}>>")

        seen_parts = set()
        for p in b.parts[:4]:
            p_ident = _sanitize_ident(p.name)
            if p_ident not in seen_parts:
                seen_parts.add(p_ident)
                mmd_lines.append(f"    +{p_ident}: {p.type_name}")

        seen_ops = set()
        for op in b.operations[:8]:
            clean_op = _sanitize_ident(op.replace("()", ""))
            if clean_op not in seen_ops:
                seen_ops.add(clean_op)
                mmd_lines.append(f"    +{clean_op}()")

        mmd_lines.append("  }")

    # Connectors / Relationships between blocks
    block_ids = {b.id for b in blocks}
    seen_edges = set()

    for c in model.connectors:
        if c.source_block_id in block_ids and c.target_block_id in block_ids:
            sn = block_map.get(c.source_block_id)
            tn = block_map.get(c.target_block_id)
            if not sn or not tn or sn == tn:
                continue

            edge_key = (sn, tn, c.connector_type)
            if edge_key in seen_edges:
                continue
            seen_edges.add(edge_key)

            edges.append({
                "id": c.id,
                "source": c.source_block_id,
                "target": c.target_block_id,
                "label": c.name or "uses",
                "type": "smoothstep",
                "data": c.provenance.model_dump(),
            })

            label = _sanitize_ident(c.name or "uses")
            if c.connector_type == "generalization":
                mmd_lines.append(f"  {tn} <|-- {sn}")
            else:
                mmd_lines.append(f"  {sn} --> {tn} : {label}")

    return {
        "category": "bdd",
        "title": "SysML Block Definition Diagram (BDD)",
        "description": "Defines domain blocks, operations, value properties, and structural associations.",
        "nodes": nodes,
        "edges": edges,
        "mermaid": "\n".join(mmd_lines),
        "validation": {
            "verified_blocks": len(blocks),
            "total_connectors": len(edges),
            "is_valid": True,
        },
    }


# ---------------------------------------------------------------------------
# 2. Internal Block Diagram (IBD) -> Mermaid flowchart TD
# ---------------------------------------------------------------------------
def _generate_ibd(model: SysMLModel, scope: Optional[str] = None) -> Dict[str, Any]:
    nodes = []
    edges = []
    mmd_lines = [
        "flowchart TD",
        "  %% SysML-Inspired Internal Block Diagram (IBD)",
    ]

    blocks = model.blocks
    if not blocks:
        mmd_lines.append('  Notice["Notice: Single-block architecture - no internal composite connections"]')
        return {
            "category": "ibd",
            "title": "SysML Internal Block Diagram (IBD)",
            "description": "Internal structural decomposition and composite block connections.",
            "nodes": [],
            "edges": [],
            "mermaid": "\n".join(mmd_lines),
            "validation": {"composite_block": "None", "parts_count": 0, "is_valid": True, "insufficient_data": True},
        }

    mmd_lines.append('  subgraph System["System Architecture Context"]')
    mmd_lines.append("    direction TB")

    block_map: Dict[str, str] = {}
    for idx, b in enumerate(blocks[:8]):
        bid = f"blk_{_sanitize_ident(b.name)}"
        block_map[b.id] = bid
        lbl = _sanitize_label(f"{b.name} Block")
        mmd_lines.append(f'    {bid}["{lbl}"]')

        nodes.append({
            "id": b.id,
            "type": "sysmlPartNode",
            "position": {"x": 100 + (idx % 3) * 260, "y": 120 + (idx // 3) * 160},
            "data": {
                "name": b.name,
                "type": b.stereotype,
                "ports": [p.name for p in b.ports[:3]],
                "provenance": b.provenance.model_dump(),
            },
        })

    mmd_lines.append("  end")

    # Connectors between internal parts
    valid_ids = set(block_map.keys())
    seen_edges = set()

    for c in model.connectors:
        if c.source_block_id in valid_ids and c.target_block_id in valid_ids:
            sn = block_map[c.source_block_id]
            tn = block_map[c.target_block_id]
            if sn == tn:
                continue

            pair = (sn, tn)
            if pair in seen_edges:
                continue
            seen_edges.add(pair)

            label = _sanitize_label(c.name or "uses")
            mmd_lines.append(f'  {sn} -->|"{label}"| {tn}')

            edges.append({
                "id": c.id,
                "source": c.source_block_id,
                "target": c.target_block_id,
                "label": c.name or "connector",
                "type": "smoothstep",
            })

    return {
        "category": "ibd",
        "title": "SysML Internal Block Diagram (IBD)",
        "description": "Internal structural decomposition, encapsulated components, and connectors.",
        "nodes": nodes,
        "edges": edges,
        "mermaid": "\n".join(mmd_lines),
        "validation": {
            "parts_count": len(blocks),
            "internal_connectors": len(edges),
            "is_valid": True,
        },
    }


# ---------------------------------------------------------------------------
# 3. Requirements Diagram -> Mermaid flowchart TD
# ---------------------------------------------------------------------------
def _generate_requirements_diagram(model: SysMLModel, scope: Optional[str] = None) -> Dict[str, Any]:
    nodes = []
    edges = []
    mmd_lines = [
        "flowchart TD",
        "  %% SysML-Inspired Requirements Diagram",
    ]

    reqs = model.requirements
    block_map = {b.id: b for b in model.blocks}

    # If no requirements were extracted, explicitly report insufficient evidence without fabrication
    if not reqs:
        mmd_lines.append('  Notice["Notice: No explicit requirements specification detected in project"]')
        return {
            "category": "requirements",
            "title": "SysML Requirements Diagram",
            "description": "No formal requirement specifications or traceability tags were extracted from this codebase. Requirements diagrams represent explicit system specifications.",
            "nodes": [],
            "edges": [],
            "mermaid": "\n".join(mmd_lines),
            "validation": {
                "total_requirements": 0,
                "satisfied_requirements": 0,
                "is_valid": True,
                "insufficient_data": True,
            },
        }

    for idx, r in enumerate(reqs):
        r_node_id = f"req_{_sanitize_ident(r.req_id)}"
        clean_title = _sanitize_label(f"[{r.req_id}] {r.title}")
        mmd_lines.append(f'  {r_node_id}["Requirement: {clean_title}"]')

        nodes.append({
            "id": r_node_id,
            "type": "sysmlRequirementNode",
            "position": {"x": 80, "y": 60 + idx * 140},
            "data": {
                "req_id": r.req_id,
                "title": r.title,
                "text": r.text,
                "category": r.category,
                "status": r.status,
                "provenance": r.provenance.model_dump(),
            },
        })

        # Satisfy Links to Concrete Blocks
        for bid in r.satisfied_by_blocks:
            if bid in block_map:
                blk = block_map[bid]
                b_ident = f"blk_{_sanitize_ident(blk.name)}"
                b_title = _sanitize_label(f"Block: {blk.name}")
                mmd_lines.append(f'  {b_ident}["{b_title}"] -.->|satisfies| {r_node_id}')
                edges.append({
                    "id": f"satisfy_{r.req_id}_{blk.id}",
                    "source": bid,
                    "target": r_node_id,
                    "label": "satisfies",
                    "type": "smoothstep",
                })

    return {
        "category": "requirements",
        "title": "SysML Requirements Diagram",
        "description": "Functional and quality requirements mapped with evidence links to concrete code blocks.",
        "nodes": nodes,
        "edges": edges,
        "mermaid": "\n".join(mmd_lines),
        "validation": {
            "total_requirements": len(reqs),
            "satisfied_requirements": len([r for r in reqs if r.status == "SATISFIED"]),
            "is_valid": True,
        },
    }


# ---------------------------------------------------------------------------
# 4. Activity Diagram -> Mermaid flowchart TD
# ---------------------------------------------------------------------------
def _generate_activity_diagram(model: SysMLModel, scope: Optional[str] = None) -> Dict[str, Any]:
    nodes = []
    edges = []
    mmd_lines = [
        "flowchart TD",
        "  %% SysML-Inspired Activity Diagram",
    ]

    activity = None
    if scope and model.activities:
        activity = next((a for a in model.activities if scope.lower() in a.name.lower()), None)
    if not activity and model.activities:
        activity = model.activities[0]

    if not activity or not activity.actions:
        mmd_lines.append('  Notice["Notice: No workflow functions detected for activity modeling"]')
        return {
            "category": "activity",
            "title": "SysML Activity Diagram",
            "description": "No procedural execution functions found for activity modeling in this scope.",
            "nodes": [],
            "edges": [],
            "mermaid": "\n".join(mmd_lines),
            "validation": {
                "actions_count": 0,
                "control_flows_count": 0,
                "is_valid": True,
                "insufficient_data": True,
            },
        }

    act_node_map: Dict[str, str] = {}
    for idx, act in enumerate(activity.actions):
        act_ident = f"act_{idx}"
        act_node_map[act.id] = act_ident

        clean_name = _sanitize_label(act.name)

        if act.action_type == "initial":
            mmd_lines.append(f'  {act_ident}(["{clean_name}"])')
        elif act.action_type == "final":
            mmd_lines.append(f'  {act_ident}(["{clean_name}"])')
        elif act.action_type == "decision":
            mmd_lines.append(f'  {act_ident}{{"{clean_name}"}}')
        else:
            mmd_lines.append(f'  {act_ident}["{clean_name}"]')

        nodes.append({
            "id": act.id,
            "type": "sysmlActionNode",
            "position": {"x": 200, "y": 60 + idx * 90},
            "data": {
                "name": act.name,
                "action_type": act.action_type,
                "function": act.function_name,
                "provenance": act.provenance.model_dump(),
            },
        })

    for f in activity.flows:
        sn = act_node_map.get(f.source_id)
        tn = act_node_map.get(f.target_id)
        if sn and tn:
            guard_label = f'|"{_sanitize_label(f.guard)}"|' if f.guard else ""
            mmd_lines.append(f"  {sn} -->{guard_label} {tn}")
            edges.append({
                "id": f.id,
                "source": f.source_id,
                "target": f.target_id,
                "label": f.guard or "",
                "type": "smoothstep",
            })

    return {
        "category": "activity",
        "title": f"SysML Activity Diagram: {activity.name}",
        "description": activity.description or "Evidence-grounded procedural execution flow.",
        "nodes": nodes,
        "edges": edges,
        "mermaid": "\n".join(mmd_lines),
        "validation": {
            "actions_count": len(activity.actions),
            "control_flows_count": len(activity.flows),
            "is_valid": True,
        },
    }


# ---------------------------------------------------------------------------
# 5. Sequence Diagram -> Mermaid sequenceDiagram
# ---------------------------------------------------------------------------
async def _generate_sequence_diagram(
    db: AsyncSession, project_id: str, model: SysMLModel, scope: Optional[str] = None
) -> Dict[str, Any]:
    nodes = []
    edges = []
    mmd_lines = [
        "sequenceDiagram",
        "  autonumber",
    ]

    # Fetch verified CALLS and INSTANTIATES edges
    edge_res = await db.execute(
        select(GraphEdge).where(
            GraphEdge.project_id == project_id,
            GraphEdge.relationship_type.in_([
                RelationshipType.CALLS, RelationshipType.INSTANTIATES, "CALLS", "INSTANTIATES"
            ]),
        ).limit(25)
    )
    edges_raw = edge_res.scalars().all()

    if not edges_raw:
        mmd_lines.append('  participant System as "System Architecture"')
        mmd_lines.append("  Note over System: No inter-component call interactions detected")
        return {
            "category": "sequence",
            "title": "SysML Sequence Diagram (Call Interaction)",
            "description": "Chronological interaction sequence and synchronous message exchanges derived from verified call edges.",
            "nodes": [],
            "edges": [],
            "mermaid": "\n".join(mmd_lines),
            "validation": {"lifelines_count": 0, "messages_count": 0, "is_valid": True, "insufficient_data": True},
        }

    # Fetch involved nodes
    node_ids = set()
    for e in edges_raw:
        node_ids.add(str(e.source_id))
        node_ids.add(str(e.target_id))

    node_res = await db.execute(
        select(GraphNode).where(GraphNode.id.in_(list(node_ids)))
    )
    node_map = {str(n.id): n for n in node_res.scalars().all()}

    # Map methods to their enclosing class names for semantic lifelines
    method_parent_res = await db.execute(
        select(GraphEdge.target_id, GraphNode.label)
        .join(GraphNode, GraphNode.id == GraphEdge.source_id)
        .where(
            GraphEdge.project_id == project_id,
            GraphEdge.relationship_type.in_([RelationshipType.DEFINES, RelationshipType.CONTAINS, "DEFINES", "CONTAINS"]),
            GraphNode.node_type.in_([NodeType.CLASS, "CLASS"]),
        )
    )
    method_to_class_label = {str(r[0]): str(r[1]) for r in method_parent_res.fetchall()}

    def get_lifeline_label(n: Optional[GraphNode]) -> str:
        if not n:
            return "Component"
        nid = str(n.id)
        if nid in method_to_class_label:
            return method_to_class_label[nid]
        ntype = str(getattr(n.node_type, "value", n.node_type)).upper()
        if ntype == "CLASS":
            return n.label
        if n.file_path:
            return n.file_path.split("/")[-1].split("\\")[-1]
        return n.label

    # Determine participant lifelines (Classes or Modules)
    participant_labels: Dict[str, str] = {}
    participant_idents: Dict[str, str] = {}
    p_counter = 0

    for nid in node_ids:
        node = node_map.get(nid)
        label = get_lifeline_label(node)
        if label not in participant_idents:
            p_counter += 1
            p_id = f"p_{p_counter}"
            participant_idents[label] = p_id
            participant_labels[p_id] = _sanitize_label(label)

    # Output participant declarations with explicit IDs and aliases
    for pid, plabel in participant_labels.items():
        mmd_lines.append(f'  participant {pid} as "{plabel}"')
        nodes.append({
            "id": pid,
            "type": "sysmlLifelineNode",
            "position": {"x": 80 + len(nodes) * 180, "y": 40},
            "data": {"name": plabel, "id": pid},
        })

    seen_interactions = set()
    for edge in edges_raw:
        snode = node_map.get(str(edge.source_id))
        tnode = node_map.get(str(edge.target_id))
        if not snode or not tnode:
            continue

        s_label = get_lifeline_label(snode)
        t_label = get_lifeline_label(tnode)
        p_src = participant_idents.get(s_label)
        p_tgt = participant_idents.get(t_label)
        if not p_src or not p_tgt or p_src == p_tgt:
            continue

        msg_name = _sanitize_label(tnode.label)
        if not msg_name.endswith("()"):
            msg_name += "()"

        interaction_key = (p_src, p_tgt, msg_name)
        if interaction_key in seen_interactions:
            continue
        seen_interactions.add(interaction_key)

        mmd_lines.append(f"  {p_src}->>+{p_tgt}: {msg_name}")
        mmd_lines.append(f"  {p_tgt}-->>-{p_src}: return")

        edges.append({
            "id": f"seq_{edge.id}",
            "source": p_src,
            "target": p_tgt,
            "label": msg_name,
            "data": {
                "confidence": float(edge.confidence or 1.0),
                "file": edge.evidence_file,
                "line": edge.evidence_line_start,
            },
        })

    return {
        "category": "sequence",
        "title": "SysML Sequence Diagram (Call Interaction)",
        "description": "Chronological interaction sequence and synchronous message exchanges derived from verified static call graph edges.",
        "nodes": nodes,
        "edges": edges,
        "mermaid": "\n".join(mmd_lines),
        "validation": {
            "lifelines_count": len(participant_labels),
            "messages_count": len(edges),
            "is_valid": True,
        },
    }


# ---------------------------------------------------------------------------
# 6. State Machine Diagram -> Mermaid stateDiagram-v2
# ---------------------------------------------------------------------------
def _generate_state_machine_diagram(model: SysMLModel, scope: Optional[str] = None) -> Dict[str, Any]:
    nodes = []
    edges = []
    mmd_lines = [
        "stateDiagram-v2",
        "  %% SysML-Inspired State Machine Diagram",
    ]

    sm = model.state_machines[0] if model.state_machines else None
    if not sm or not sm.states:
        mmd_lines.append('  state "Notice: Insufficient state-transition evidence detected in source code" as NoState')
        return {
            "category": "statemachine",
            "title": "SysML State Machine Diagram",
            "description": "No explicit finite state machine (FSM), state variables, or lifecycle transitions were detected in this codebase. SysML State Machine diagrams require verified state models.",
            "nodes": [],
            "edges": [],
            "mermaid": "\n".join(mmd_lines),
            "validation": {
                "states_count": 0,
                "transitions_count": 0,
                "is_valid": True,
                "insufficient_data": True,
            },
        }

    state_ident_map: Dict[str, str] = {}
    for idx, s in enumerate(sm.states):
        clean_ident = _sanitize_ident(s.name)
        state_ident_map[s.id] = clean_ident

        nodes.append({
            "id": s.id,
            "type": "sysmlStateNode",
            "position": {"x": 100 + (idx % 3) * 220, "y": 80 + (idx // 3) * 160},
            "data": {
                "name": s.name,
                "state_type": s.state_type,
                "entry": s.entry_action,
                "exit": s.exit_action,
            },
        })

    for tr in sm.transitions:
        src = state_ident_map.get(tr.source_state_id, "[*]")
        tgt = state_ident_map.get(tr.target_state_id, "[*]")
        trigger_label = _sanitize_label(tr.trigger or "")
        label_part = f" : {trigger_label}" if trigger_label else ""
        mmd_lines.append(f"  {src} --> {tgt}{label_part}")

        edges.append({
            "id": tr.id,
            "source": tr.source_state_id,
            "target": tr.target_state_id,
            "label": tr.trigger or "",
            "type": "smoothstep",
        })

    return {
        "category": "statemachine",
        "title": f"SysML State Machine Diagram: {sm.name}",
        "description": "Lifecycle states, trigger events, conditional guards, and state transitions extracted from verified models.",
        "nodes": nodes,
        "edges": edges,
        "mermaid": "\n".join(mmd_lines),
        "validation": {
            "states_count": len(sm.states),
            "transitions_count": len(sm.transitions),
            "is_valid": True,
        },
    }
