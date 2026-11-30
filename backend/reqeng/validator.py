"""
Phase 7 — Document Validator.

Validates generated document content for structural completeness,
traceability integrity, and evidence consistency. All checks are
heuristic and explicitly labelled as such; none claim objective correctness.
"""
from __future__ import annotations

import re
from typing import List, Dict, Any, Optional

from backend.reqeng.models import ValidationResult, RequirementItem

# ─── Required section markers per document type ───────────────────────────────

REQUIRED_SECTION_MARKERS: Dict[str, List[str]] = {
    "SRS": [
        "## 1.", "## 2.", "## 3.",
        "Functional Requirements", "Non-Functional",
    ],
    "FRD": [
        "## 1.", "Functional", "Inputs", "Processing", "Outputs",
    ],
    "SRD": [
        "## 1.", "Interface", "Quality",
    ],
    "ADD": [
        "## 1.", "Algorithm", "Complexity",
    ],
    "VMODEL": [
        "## 1.", "V-Model", "Stage",
    ],
}

# ─── Mermaid flowchart pattern ─────────────────────────────────────────────────

_MERMAID_FLOWCHART_RE = re.compile(
    r"```mermaid\s+(flowchart|graph)\s+(TD|LR|BT|RL)",
    re.IGNORECASE,
)

# ─── Evidence ref file pattern ─────────────────────────────────────────────────

_SOURCE_REF_RE = re.compile(r"\[Source: ([^\]]+)\]")


def _extract_mermaid_blocks(content: str) -> List[str]:
    """Return all mermaid code block bodies."""
    blocks: List[str] = []
    in_block = False
    current: List[str] = []
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("```mermaid") and not in_block:
            in_block = True
            current = []
        elif stripped == "```" and in_block:
            in_block = False
            blocks.append("\n".join(current))
        elif in_block:
            current.append(line)
    return blocks


def _validate_mermaid_blocks(content: str) -> List[str]:
    """Return list of warning strings for malformed mermaid blocks."""
    warnings: List[str] = []
    for idx, block in enumerate(_extract_mermaid_blocks(content), start=1):
        first_line = block.strip().splitlines()[0] if block.strip() else ""
        if not re.match(r"(flowchart|graph)\s+(TD|LR|BT|RL)", first_line.strip(), re.IGNORECASE):
            warnings.append(
                f"[HEURISTIC] Mermaid block #{idx} may be malformed — expected "
                f"'flowchart TD|LR' or 'graph TD|LR' as first directive; found: '{first_line[:60]}'"
            )
    return warnings


def validate_document(
    content: str,
    doc_type: str,
    requirements: Optional[List[RequirementItem]] = None,
    project_source_files: Optional[List[str]] = None,
) -> ValidationResult:
    """
    Validate a generated document.

    Parameters
    ----------
    content:
        Markdown content of the document.
    doc_type:
        One of SRS | FRD | SRD | ADD | VMODEL.
    requirements:
        Extracted requirements list (used for ID uniqueness checks).
    project_source_files:
        List of known source file paths in the project (used for
        evidence reference validation). Pass None to skip file checks.

    Returns
    -------
    ValidationResult with heuristic findings. The result is advisory;
    documents with warnings may still be used by reviewers.
    """
    warnings: List[str] = []
    errors: List[str] = []
    duplicate_req_ids: List[str] = []
    broken_evidence_links: List[str] = []

    if not content or not content.strip():
        errors.append("Document content is empty.")
        return ValidationResult(
            is_valid=False,
            warnings=warnings,
            errors=errors,
            unique_req_ids=0,
            broken_evidence_links=broken_evidence_links,
            duplicate_req_ids=duplicate_req_ids,
        )

    # ── 1. Required sections check (heuristic) ────────────────────────────────
    dt_upper = doc_type.upper()
    required_markers = REQUIRED_SECTION_MARKERS.get(dt_upper, [])
    missing_sections: List[str] = []
    for marker in required_markers:
        if marker not in content:
            missing_sections.append(marker)
    if missing_sections:
        warnings.append(
            f"[HEURISTIC] Document may be missing expected section markers: "
            + ", ".join(repr(m) for m in missing_sections)
        )

    # ── 2. Requirement ID uniqueness ──────────────────────────────────────────
    unique_req_ids = 0
    if requirements:
        seen_ids: Dict[str, int] = {}
        for req in requirements:
            seen_ids[req.req_id] = seen_ids.get(req.req_id, 0) + 1
        unique_req_ids = sum(1 for count in seen_ids.values() if count == 1)
        duplicate_req_ids = [rid for rid, count in seen_ids.items() if count > 1]
        if duplicate_req_ids:
            errors.append(
                f"Duplicate requirement IDs detected: {', '.join(duplicate_req_ids)}. "
                "Each requirement must have a unique ID."
            )

    # ── 3. Evidence file reference validation ─────────────────────────────────
    if project_source_files is not None:
        normalized_project_files = {
            p.replace("\\", "/").lower() for p in project_source_files
        }
        source_refs_found = _SOURCE_REF_RE.findall(content)
        for ref in source_refs_found:
            ref_normalized = ref.strip().replace("\\", "/").lower()
            # Accept partial path matches (file basename is sufficient)
            if not any(
                ref_normalized in pf or pf.endswith(ref_normalized)
                for pf in normalized_project_files
            ):
                broken_evidence_links.append(ref)
        if broken_evidence_links:
            warnings.append(
                f"[HEURISTIC] {len(broken_evidence_links)} source reference(s) in document could "
                "not be matched to known project files. These may be from analysed sub-paths or "
                "deleted files; reviewers should verify: "
                + ", ".join(broken_evidence_links[:5])
                + ("..." if len(broken_evidence_links) > 5 else "")
            )

    # ── 4. AI_PROPOSED labelling check ───────────────────────────────────────
    if requirements:
        ai_proposed = [r.req_id for r in requirements if r.origin.value == "AI_PROPOSED"]
        if ai_proposed:
            # Check content for any AI_PROPOSED req_id without the advisory marker
            unlabelled: List[str] = []
            for rid in ai_proposed:
                if rid in content:
                    # Look for the advisory note near the req_id
                    idx = content.find(rid)
                    context_window = content[max(0, idx - 20):idx + 300]
                    if "AI_PROPOSED" not in context_window and "stakeholder confirmation" not in context_window.lower():
                        unlabelled.append(rid)
            if unlabelled:
                warnings.append(
                    f"[HEURISTIC] AI_PROPOSED requirements appear in document without nearby "
                    "advisory label. Reviewers should confirm these are explicitly marked: "
                    + ", ".join(unlabelled[:5])
                )

    # ── 5. SOURCE_INFERRED labelling check ───────────────────────────────────
    if requirements:
        inferred = [r.req_id for r in requirements if r.origin.value == "SOURCE_INFERRED"]
        if inferred and "SOURCE_INFERRED" not in content and "stakeholder confirmation" not in content.lower():
            warnings.append(
                "[HEURISTIC] Document contains SOURCE_INFERRED requirements but no stakeholder "
                "confirmation advisory was found. Ensure the document header states that inferred "
                "requirements require stakeholder validation before acceptance."
            )

    # ── 6. Mermaid block syntax check ─────────────────────────────────────────
    mermaid_warnings = _validate_mermaid_blocks(content)
    warnings.extend(mermaid_warnings)

    # ── 7. Traceability link spot-check ──────────────────────────────────────
    # Look for broken internal cross-references such as "→ REQ-NNN" that reference
    # a req_id not in the requirements list.
    if requirements:
        all_req_ids = {r.req_id for r in requirements}
        # Find req_id patterns in content (e.g. SRS-FR-001, REQ-001, ADD-ALG-001)
        found_in_doc = set(re.findall(r"\b(?:SRS|FRD|SRD|ADD|VMODEL|REQ)-[A-Z0-9\-]+\b", content))
        unresolved_links = found_in_doc - all_req_ids
        if unresolved_links:
            warnings.append(
                f"[HEURISTIC] {len(unresolved_links)} requirement reference(s) in document body "
                "could not be matched to extracted requirement IDs. These may be from document "
                "template headers or regenerated IDs; verify traceability: "
                + ", ".join(sorted(unresolved_links)[:8])
            )

    is_valid = len(errors) == 0
    return ValidationResult(
        is_valid=is_valid,
        warnings=warnings,
        errors=errors,
        unique_req_ids=unique_req_ids if requirements else 0,
        broken_evidence_links=broken_evidence_links,
        duplicate_req_ids=duplicate_req_ids,
    )
