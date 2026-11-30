"""
Phase 7 — Multi-format Document Exporter.

Exports generated document content to Markdown, JSON, DOCX, or PDF.
Files are written to workspaces/{project_id}/documents/.
Features:
- DOCX: Native Word headings, real XML tables, bullet/numbered lists, callouts, cover page.
- PDF: ReportLab Flowable hierarchy, wrapped cell Paragraphs, real tables, no clipping.
- Diagrams: Structured textual workflow representation with accurate limitation disclosure.
- Zero raw Markdown table delimiters (| or ---) in export files.
"""
from __future__ import annotations

import json
import os
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

import structlog

logger = structlog.get_logger(__name__)


# ─── Output directory helper ──────────────────────────────────────────────────

def _ensure_output_dir(project_id: str) -> Path:
    """Create and return the documents output directory for a project."""
    base = Path("workspaces") / project_id / "documents"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _safe_filename(doc_type: str, version: int, ext: str) -> str:
    return f"{doc_type.lower()}_v{version}.{ext}"


# ─── Clean text helpers ───────────────────────────────────────────────────────

def _strip_markdown_inline(text: str) -> str:
    """Strip inline markdown markers (**bold**, *italic*, `code`) for plain text."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return text.strip()


def _clean_for_reportlab(text: str) -> str:
    """Convert inline markdown to ReportLab HTML tags and escape XML entities."""
    # Escape ampersands first, except if already an entity
    text = text.replace("&", "&amp;")
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    # Convert bold & italic
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    text = re.sub(r"`(.+?)`", r"<font name='Courier' color='#0F172A'>\1</font>", text)
    return text.strip()


# ─── Diagram Flow Extractor ───────────────────────────────────────────────────

def _extract_diagram_flow(raw_mermaid: str) -> Dict[str, Any]:
    """Parse mermaid code into structured flow steps and summary for document export."""
    lines = [line.strip() for line in raw_mermaid.strip().splitlines() if line.strip()]
    diag_type = "Diagram"
    transitions = []

    if lines:
        first = lines[0].lower()
        if "flowchart" in first or "graph" in first:
            diag_type = "Flowchart / Control-Flow Graph"
        elif "sequencediagram" in first:
            diag_type = "Sequence Diagram"
        elif "statediagram" in first:
            diag_type = "State Machine Diagram"
        elif "classdiagram" in first:
            diag_type = "Class Diagram"

    for line in lines[1:]:
        # Remove mermaid styling/class declarations
        if line.startswith("classDef") or line.startswith("class ") or line.startswith("style "):
            continue
        # Extract arrow transitions: --> or ->> or -->
        if "-->" in line or "->>" in line or "->" in line:
            clean = re.sub(r"\[\"|\"\]|\[|\]|\(|\)|\{|\}", "", line)
            clean = re.sub(r"CALL_\w+_\d+", "", clean).strip()
            if clean:
                transitions.append(clean)
        elif line.startswith("participant "):
            transitions.append(f"Participant: {line.replace('participant ', '').strip()}")
        elif line.startswith("Note ") or line.startswith("autonumber"):
            continue

    return {
        "type": diag_type,
        "transitions": transitions[:12],  # Cap to top transitions for clean layout
        "raw_line_count": len(lines),
    }


# ─── Markdown Block Parser ────────────────────────────────────────────────────

class ParsedBlock:
    def __init__(self, block_type: str, content: Any = None, level: int = 0):
        self.type = block_type  # 'h1', 'h2', 'h3', 'h4', 'p', 'bullet', 'num_list', 'table', 'code', 'diagram', 'quote'
        self.content = content
        self.level = level


def _parse_markdown_into_blocks(markdown_text: str) -> List[ParsedBlock]:
    """Parse markdown text into structured blocks (headings, tables, lists, diagrams)."""
    blocks: List[ParsedBlock] = []
    lines = markdown_text.splitlines()
    i = 0
    n = len(lines)

    while i < n:
        raw_line = lines[i]
        stripped = raw_line.strip()

        if not stripped:
            i += 1
            continue

        # 1. Mermaid Diagram Block
        if stripped.startswith("```mermaid"):
            diag_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                diag_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1  # Skip closing fence
            diag_info = _extract_diagram_flow("\n".join(diag_lines))
            blocks.append(ParsedBlock("diagram", diag_info))
            continue

        # 2. Code Block
        if stripped.startswith("```"):
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            blocks.append(ParsedBlock("code", "\n".join(code_lines)))
            continue

        # 3. Headings
        if stripped.startswith("#### "):
            blocks.append(ParsedBlock("h4", stripped[5:].strip(), level=4))
            i += 1
            continue
        elif stripped.startswith("### "):
            blocks.append(ParsedBlock("h3", stripped[4:].strip(), level=3))
            i += 1
            continue
        elif stripped.startswith("## "):
            blocks.append(ParsedBlock("h2", stripped[3:].strip(), level=2))
            i += 1
            continue
        elif stripped.startswith("# "):
            blocks.append(ParsedBlock("h1", stripped[2:].strip(), level=1))
            i += 1
            continue

        # 4. Markdown Table
        if stripped.startswith("|") and "|" in stripped[1:]:
            table_rows = []
            while i < n and lines[i].strip().startswith("|"):
                row_line = lines[i].strip()
                # Check if divider line: |:---|:---| or |---|---|
                cells = [c.strip() for c in row_line.split("|")]
                # Strip leading/trailing empty cells from splitting | cell |
                if cells and not cells[0]:
                    cells.pop(0)
                if cells and not cells[-1]:
                    cells.pop()

                is_divider = all(re.match(r"^:?-+:?$", c) for c in cells if c)
                if not is_divider and cells:
                    table_rows.append(cells)
                i += 1

            if table_rows:
                blocks.append(ParsedBlock("table", table_rows))
            continue

        # 5. Bullet List
        if stripped.startswith("- ") or stripped.startswith("* "):
            blocks.append(ParsedBlock("bullet", stripped[2:].strip()))
            i += 1
            continue

        # 6. Numbered List
        if re.match(r"^\d+\.\s+", stripped):
            item_text = re.sub(r"^\d+\.\s+", "", stripped)
            blocks.append(ParsedBlock("num_list", item_text))
            i += 1
            continue

        # 7. Blockquote
        if stripped.startswith("> "):
            blocks.append(ParsedBlock("quote", stripped[2:].strip()))
            i += 1
            continue

        # 8. Regular Paragraph
        blocks.append(ParsedBlock("p", stripped))
        i += 1

    return blocks


# ─── DOCX EXPORTER ────────────────────────────────────────────────────────────

def _export_docx(
    content: str,
    doc_type: str,
    version: int,
    project_id: str,
    title: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """Export content to a fully-formatted DOCX file with real Word elements."""
    try:
        from docx import Document as DocxDocument
        from docx.shared import Pt, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.oxml import OxmlElement, parse_xml
        from docx.oxml.ns import nsdecls, qn
    except ImportError as exc:
        raise RuntimeError(
            "python-docx is required for DOCX export. "
            "Add 'python-docx' to requirements.txt."
        ) from exc

    output_dir = _ensure_output_dir(project_id)
    output_path = output_dir / _safe_filename(doc_type, version, "docx")

    doc = DocxDocument()

    # Set page margins (1 inch)
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Helper: Set Cell Shading
    def set_cell_background(cell, hex_color: str):
        shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
        cell._tc.get_or_add_tcPr().append(shading)

    # ─── COVER PAGE & METADATA ────────────────────────────────────────────────
    cover_title = title or f"{doc_type} Specification"
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(36)
    title_p.paragraph_format.space_after = Pt(12)
    run_title = title_p.add_run(cover_title)
    run_title.font.size = Pt(24)
    run_title.font.bold = True
    run_title.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)  # Navy #1E293B

    meta = metadata or {}
    audience = meta.get("audience", "Technical")
    detail_level = meta.get("detail_level", "Standard")

    meta_table = doc.add_table(rows=6, cols=2)
    meta_table.alignment = WD_TABLE_ALIGNMENT.LEFT
    meta_data = [
        ("Document Type:", f"{doc_type}"),
        ("Persisted Version:", f"v{version}"),
        ("Target Audience:", f"{str(audience).capitalize()}"),
        ("Detail Level:", f"{str(detail_level).capitalize()}"),
        ("Generated Date:", datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")),
        ("Status:", "DRAFT — Requires Stakeholder Review"),
    ]
    for row_idx, (label, val) in enumerate(meta_data):
        row = meta_table.rows[row_idx]
        cell_lbl, cell_val = row.cells[0], row.cells[1]
        cell_lbl.width = Inches(2.0)
        cell_val.width = Inches(4.5)
        
        p_lbl = cell_lbl.paragraphs[0]
        r_l = p_lbl.add_run(label)
        r_l.font.bold = True
        r_l.font.size = Pt(9.5)
        r_l.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

        p_val = cell_val.paragraphs[0]
        r_v = p_val.add_run(val)
        r_v.font.size = Pt(9.5)

    doc.add_paragraph().paragraph_format.space_after = Pt(18)

    # Disclaimer Callout Box
    disc_table = doc.add_table(rows=1, cols=1)
    disc_cell = disc_table.rows[0].cells[0]
    disc_cell.width = Inches(6.5)
    set_cell_background(disc_cell, "F1F5F9")
    disc_p = disc_cell.paragraphs[0]
    disc_r1 = disc_p.add_run("IMPORTANT VERIFICATION NOTICE:\n")
    disc_r1.font.bold = True
    disc_r1.font.size = Pt(8.5)
    disc_r1.font.color.rgb = RGBColor(0x02, 0x84, 0xC7)
    disc_r2 = disc_p.add_run(
        "All requirements and architectural models in this document were automatically derived "
        "via static code analysis (AST and Program Knowledge Graph). Requirements labeled "
        "SOURCE_INFERRED represent reverse-engineered system behavior and require formal stakeholder validation. "
        "Unverified tests are reported strictly as TEST_NOT_FOUND or UNRESOLVED."
    )
    disc_r2.font.size = Pt(8.5)
    disc_r2.font.color.rgb = RGBColor(0x33, 0x41, 0x55)

    doc.add_page_break()

    # ─── PARSED BODY RENDERING ────────────────────────────────────────────────
    blocks = _parse_markdown_into_blocks(content)

    for block in blocks:
        if block.type == "h1":
            h = doc.add_heading(level=1)
            h.paragraph_format.space_before = Pt(18)
            h.paragraph_format.space_after = Pt(6)
            r = h.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(16)
            r.font.bold = True
            r.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

        elif block.type == "h2":
            h = doc.add_heading(level=2)
            h.paragraph_format.space_before = Pt(14)
            h.paragraph_format.space_after = Pt(4)
            r = h.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(13)
            r.font.bold = True
            r.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

        elif block.type == "h3":
            h = doc.add_heading(level=3)
            h.paragraph_format.space_before = Pt(10)
            h.paragraph_format.space_after = Pt(3)
            r = h.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(11)
            r.font.bold = True
            r.font.color.rgb = RGBColor(0x33, 0x41, 0x55)

        elif block.type == "h4":
            h = doc.add_heading(level=4)
            h.paragraph_format.space_before = Pt(8)
            h.paragraph_format.space_after = Pt(2)
            r = h.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(10)
            r.font.bold = True
            r.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

        elif block.type == "bullet":
            p_b = doc.add_paragraph(style="List Bullet")
            p_b.paragraph_format.space_after = Pt(2)
            r = p_b.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(9.5)

        elif block.type == "num_list":
            p_n = doc.add_paragraph(style="List Number")
            p_n.paragraph_format.space_after = Pt(2)
            r = p_n.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(9.5)

        elif block.type == "quote":
            q_table = doc.add_table(rows=1, cols=1)
            q_cell = q_table.rows[0].cells[0]
            q_cell.width = Inches(6.5)
            set_cell_background(q_cell, "F8FAFC")
            q_p = q_cell.paragraphs[0]
            r = q_p.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(8.5)
            r.font.italic = True
            r.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

        elif block.type == "code":
            c_table = doc.add_table(rows=1, cols=1)
            c_cell = c_table.rows[0].cells[0]
            c_cell.width = Inches(6.5)
            set_cell_background(c_cell, "F1F5F9")
            c_p = c_cell.paragraphs[0]
            r = c_p.add_run(block.content)
            r.font.name = "Consolas"
            r.font.size = Pt(8.5)
            r.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

        elif block.type == "diagram":
            diag_info = block.content
            d_table = doc.add_table(rows=1, cols=1)
            d_cell = d_table.rows[0].cells[0]
            d_cell.width = Inches(6.5)
            set_cell_background(d_cell, "F0F9FF")
            d_p = d_cell.paragraphs[0]

            r_hdr = d_p.add_run(f"STRUCTURED DIAGRAM: {diag_info['type'].upper()}\n")
            r_hdr.font.bold = True
            r_hdr.font.size = Pt(9)
            r_hdr.font.color.rgb = RGBColor(0x03, 0x69, 0xA1)

            if diag_info["transitions"]:
                d_p.add_run("Workflow Transitions & State Relations:\n")
                for t in diag_info["transitions"]:
                    d_p.add_run(f"  • {t}\n")
            
            r_ftr = d_p.add_run(
                "[Note: Visual diagram rendering is unavailable in static export format; "
                "textual structural representation is provided above. Full visual diagrams are viewable "
                "in the interactive Code Explorer and Markdown views.]"
            )
            r_ftr.font.size = Pt(7.5)
            r_ftr.font.italic = True
            r_ftr.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

        elif block.type == "table":
            rows = block.content
            if not rows:
                continue
            col_count = max(len(r) for r in rows)
            docx_tbl = doc.add_table(rows=len(rows), cols=col_count)
            docx_tbl.style = "Table Grid"
            docx_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

            for r_idx, row in enumerate(rows):
                for c_idx in range(col_count):
                    cell = docx_tbl.cell(r_idx, c_idx)
                    cell_text = _strip_markdown_inline(row[c_idx]) if c_idx < len(row) else ""
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_after = Pt(2)
                    p.paragraph_format.space_before = Pt(2)
                    run = p.add_run(cell_text)

                    if r_idx == 0:
                        # Header Row
                        set_cell_background(cell, "1E293B")
                        run.font.bold = True
                        run.font.size = Pt(8.5)
                        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                    else:
                        # Alternating zebra background
                        if r_idx % 2 == 1:
                            set_cell_background(cell, "F8FAFC")
                        run.font.size = Pt(8.5)
                        run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

            doc.add_paragraph().paragraph_format.space_after = Pt(6)

        elif block.type == "p":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(4)
            r = p.add_run(_strip_markdown_inline(block.content))
            r.font.size = Pt(9.5)
            r.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    doc.save(str(output_path))
    logger.info("docx_exported", path=str(output_path))
    return str(output_path)


# ─── PDF EXPORTER (REPORTLAB) ─────────────────────────────────────────────────

def _export_pdf(
    content: str,
    doc_type: str,
    version: int,
    project_id: str,
    title: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """Export content to a PDF file using ReportLab with native tables and styled elements."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm, inch
        from reportlab.lib import colors
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, PageBreak,
            Table, TableStyle, HRFlowable, KeepTogether,
        )
    except ImportError as exc:
        raise RuntimeError(
            "reportlab is required for PDF export. "
            "Add 'reportlab>=4.0.0' to requirements.txt."
        ) from exc

    output_dir = _ensure_output_dir(project_id)
    output_path = output_dir / _safe_filename(doc_type, version, "pdf")

    styles = getSampleStyleSheet()
    custom_styles = {
        "title": ParagraphStyle("DocTitle", parent=styles["Heading1"], fontSize=20, leading=24, textColor=colors.HexColor("#1E293B"), spaceAfter=10),
        "h1": ParagraphStyle("H1", parent=styles["Heading1"], fontSize=14, leading=18, textColor=colors.HexColor("#1E293B"), spaceBefore=14, spaceAfter=8, keepWithNext=True),
        "h2": ParagraphStyle("H2", parent=styles["Heading2"], fontSize=12, leading=16, textColor=colors.HexColor("#0F172A"), spaceBefore=10, spaceAfter=6, keepWithNext=True),
        "h3": ParagraphStyle("H3", parent=styles["Heading3"], fontSize=10, leading=14, textColor=colors.HexColor("#334155"), spaceBefore=8, spaceAfter=4, keepWithNext=True),
        "h4": ParagraphStyle("H4", parent=styles["Heading4"], fontSize=9, leading=12, textColor=colors.HexColor("#475569"), spaceBefore=6, spaceAfter=3, keepWithNext=True),
        "body": ParagraphStyle("Body", parent=styles["Normal"], fontSize=8.5, leading=12, textColor=colors.HexColor("#1E293B"), spaceAfter=4),
        "bullet": ParagraphStyle("Bullet", parent=styles["Normal"], fontSize=8.5, leading=12, leftIndent=12, textColor=colors.HexColor("#1E293B"), spaceAfter=2),
        "code": ParagraphStyle("Code", parent=styles["Code"], fontSize=7.5, leading=10, fontName="Courier", textColor=colors.HexColor("#0F172A")),
        "table_header": ParagraphStyle("TH", parent=styles["Normal"], fontSize=8, leading=10, fontName="Helvetica-Bold", textColor=colors.white, alignment=0),
        "table_cell": ParagraphStyle("TC", parent=styles["Normal"], fontSize=7.5, leading=9.5, textColor=colors.HexColor("#1E293B"), alignment=0),
        "note": ParagraphStyle("Note", parent=styles["Normal"], fontSize=8, leading=11, textColor=colors.HexColor("#475569")),
        "diagram_title": ParagraphStyle("DT", parent=styles["Normal"], fontSize=8.5, leading=11, fontName="Helvetica-Bold", textColor=colors.HexColor("#0369A1")),
        "diagram_body": ParagraphStyle("DB", parent=styles["Normal"], fontSize=7.5, leading=9.5, fontName="Courier", textColor=colors.HexColor("#0F172A")),
        "diagram_ftr": ParagraphStyle("DF", parent=styles["Normal"], fontSize=7, leading=8.5, fontName="Helvetica-Oblique", textColor=colors.HexColor("#64748B")),
    }

    story = []

    # ─── COVER PAGE & METADATA ────────────────────────────────────────────────
    meta = metadata or {}
    audience = meta.get("audience", "Technical")
    detail_level = meta.get("detail_level", "Standard")

    doc_title = title or f"{doc_type} Specification"
    story.append(Paragraph(doc_title, custom_styles["title"]))

    meta_table_data = [
        [Paragraph("<b>Document Type:</b>", custom_styles["note"]), Paragraph(doc_type, custom_styles["note"])],
        [Paragraph("<b>Persisted Version:</b>", custom_styles["note"]), Paragraph(f"v{version}", custom_styles["note"])],
        [Paragraph("<b>Target Audience:</b>", custom_styles["note"]), Paragraph(str(audience).capitalize(), custom_styles["note"])],
        [Paragraph("<b>Detail Level:</b>", custom_styles["note"]), Paragraph(str(detail_level).capitalize(), custom_styles["note"])],
        [Paragraph("<b>Generated Date:</b>", custom_styles["note"]), Paragraph(datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), custom_styles["note"])],
        [Paragraph("<b>Status:</b>", custom_styles["note"]), Paragraph("DRAFT — Requires Stakeholder Review", custom_styles["note"])],
    ]
    meta_table = Table(meta_table_data, colWidths=[3.5 * cm, 12 * cm])
    meta_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 0.3 * cm))

    # Formal Disclaimer Banner
    disc_text = (
        "<b>VERIFICATION NOTICE:</b> Requirements and architectural models were derived via static program analysis "
        "of the codebase. Items marked <i>SOURCE_INFERRED</i> require stakeholder confirmation. "
        "Unverified tests are reported strictly as <i>TEST_NOT_FOUND</i> or <i>UNRESOLVED</i>."
    )
    disc_table = Table([[Paragraph(disc_text, custom_styles["note"])]], colWidths=[16.5 * cm])
    disc_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(disc_table)
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#94A3B8"), spaceAfter=15, spaceBefore=10))

    # ─── PARSED BODY RENDERING ────────────────────────────────────────────────
    blocks = _parse_markdown_into_blocks(content)

    for block in blocks:
        if block.type == "h1":
            story.append(Paragraph(_clean_for_reportlab(block.content), custom_styles["h1"]))
        elif block.type == "h2":
            story.append(Paragraph(_clean_for_reportlab(block.content), custom_styles["h2"]))
        elif block.type == "h3":
            story.append(Paragraph(_clean_for_reportlab(block.content), custom_styles["h3"]))
        elif block.type == "h4":
            story.append(Paragraph(_clean_for_reportlab(block.content), custom_styles["h4"]))
        elif block.type == "bullet":
            story.append(Paragraph("• " + _clean_for_reportlab(block.content), custom_styles["bullet"]))
        elif block.type == "num_list":
            story.append(Paragraph("1. " + _clean_for_reportlab(block.content), custom_styles["bullet"]))
        elif block.type == "quote":
            q_p = Paragraph("<i>" + _clean_for_reportlab(block.content) + "</i>", custom_styles["note"])
            q_table = Table([[q_p]], colWidths=[16.5 * cm])
            q_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ]))
            story.append(q_table)
            story.append(Spacer(1, 0.2 * cm))

        elif block.type == "code":
            c_text = block.content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            c_table = Table([[Paragraph(c_text, custom_styles["code"])]], colWidths=[16.5 * cm])
            c_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                ("PADDING", (0, 0), (-1, -1), 6),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ]))
            story.append(c_table)
            story.append(Spacer(1, 0.2 * cm))

        elif block.type == "diagram":
            d_info = block.content
            flow_lines = [Paragraph(f"<b>STRUCTURED DIAGRAM: {d_info['type'].upper()}</b>", custom_styles["diagram_title"])]
            for t in d_info["transitions"]:
                flow_lines.append(Paragraph(f"• {t}", custom_styles["diagram_body"]))
            flow_lines.append(Spacer(1, 0.1 * cm))
            flow_lines.append(Paragraph(
                "[Note: Visual diagram rendering is unavailable in static export format; textual representation "
                "is provided above. Full visual diagrams are viewable in the interactive Code Explorer and Markdown views.]",
                custom_styles["diagram_ftr"]
            ))

            d_table = Table([[flow_lines]], colWidths=[16.5 * cm])
            d_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F0F9FF")),
                ("PADDING", (0, 0), (-1, -1), 6),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#0284C7")),
            ]))
            story.append(d_table)
            story.append(Spacer(1, 0.2 * cm))

        elif block.type == "table":
            rows = block.content
            if not rows:
                continue

            num_cols = max(len(r) for r in rows)
            # Available printable width on A4 with 1.5cm margins: ~18cm = 510pt
            total_w = 16.5 * cm
            col_w = total_w / num_cols

            formatted_table_data = []
            for r_idx, row in enumerate(rows):
                row_data = []
                for c_idx in range(num_cols):
                    cell_val = row[c_idx] if c_idx < len(row) else ""
                    if r_idx == 0:
                        p_cell = Paragraph(_clean_for_reportlab(cell_val), custom_styles["table_header"])
                    else:
                        p_cell = Paragraph(_clean_for_reportlab(cell_val), custom_styles["table_cell"])
                    row_data.append(p_cell)
                formatted_table_data.append(row_data)

            pdf_table = Table(formatted_table_data, colWidths=[col_w] * num_cols)
            t_style = [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ]
            for r_idx in range(1, len(rows)):
                if r_idx % 2 == 1:
                    t_style.append(("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))

            pdf_table.setStyle(TableStyle(t_style))
            story.append(pdf_table)
            story.append(Spacer(1, 0.3 * cm))

        elif block.type == "p":
            story.append(Paragraph(_clean_for_reportlab(block.content), custom_styles["body"]))

    pdf_doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        rightMargin=1.5 * cm,
        leftMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
    )
    pdf_doc.build(story)
    logger.info("pdf_exported", path=str(output_path))
    return str(output_path)


# ─── Public export function ───────────────────────────────────────────────────

async def export_document(
    content: str,
    doc_type: str,
    format: str,
    project_id: str,
    version: int = 1,
    title: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """
    Export a document to the requested format with full Word/PDF tables and structured fallbacks.

    Returns
    -------
    (result, mime_type)
        For markdown/json: result is the content string.
        For docx/pdf: result is the absolute file path.
    """
    fmt = format.lower()
    if fmt == "md":
        fmt = "markdown"

    if fmt == "markdown":
        return content, "text/markdown"

    if fmt == "json":
        meta = metadata or {}
        payload = {
            "document_type": doc_type,
            "version": version,
            "title": title or f"{doc_type} Document",
            "project_id": project_id,
            "status": "COMPLETED",
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "metadata": {
                "document_type": doc_type,
                "version": version,
                "project_id": project_id,
                "title": title,
                "audience": meta.get("audience", "technical"),
                "detail_level": meta.get("detail_level", "standard"),
                "primary_format": fmt,
            },
            "content": content,
            "note": (
                "This document was generated by automated static analysis. "
                "Requirements labelled SOURCE_INFERRED require stakeholder validation."
            ),
        }
        return json.dumps(payload, indent=2, ensure_ascii=False), "application/json"

    if fmt == "docx":
        path = _export_docx(content, doc_type, version, project_id, title, metadata=metadata)
        return path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    if fmt == "pdf":
        path = _export_pdf(content, doc_type, version, project_id, title, metadata=metadata)
        return path, "application/pdf"

    raise ValueError(f"Unsupported export format: {format!r}. Supported: markdown, json, docx, pdf")
