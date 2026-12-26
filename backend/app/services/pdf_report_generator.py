from __future__ import annotations

import base64
import hashlib
import io
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape

import pymupdf
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas.case_management import (
    CaseEventResponse,
    CasePartyResponse,
    CaseSummaryResponse,
    ClientResponse,
)
from app.schemas.documents import (
    DocumentAnalysisResponse,
    DocumentSummaryResponse,
    ExtractedEntityResponse,
)
from app.schemas.legal_research import LegalResearchSessionDetail
from app.schemas.reports import ReportPreviewPage, ReportSummaryMetrics, ReportType
from app.schemas.schedule import HearingResponse, TaskResponse

_NAVY = colors.HexColor("#16324F")
_ACCENT = colors.HexColor("#1D4ED8")
_MUTED = colors.HexColor("#475569")
_BORDER = colors.HexColor("#CBD5E1")
_BG_LIGHT = colors.HexColor("#F8FAFC")
_BG_TINT = colors.HexColor("#EFF6FF")
_WARN_BG = colors.HexColor("#FEF3C7")
_WARN_TEXT = colors.HexColor("#92400E")


@dataclass
class CaseReportBundle:
    """All authorized real workspace & case records assembled for PDF rendering."""

    report_type: ReportType
    title: str
    firm_name: str
    generated_by_name: str
    generated_at: datetime
    case: CaseSummaryResponse | None = None
    primary_client: ClientResponse | None = None
    parties: list[CasePartyResponse] = field(default_factory=list)
    events: list[CaseEventResponse] = field(default_factory=list)
    hearings: list[HearingResponse] = field(default_factory=list)
    tasks: list[TaskResponse] = field(default_factory=list)
    documents: list[DocumentSummaryResponse] = field(default_factory=list)
    analyses_by_doc: dict[str, DocumentAnalysisResponse] = field(default_factory=dict)
    entities_by_doc: dict[str, list[ExtractedEntityResponse]] = field(default_factory=dict)
    research_sessions: list[LegalResearchSessionDetail] = field(default_factory=list)
    firm_cases: list[CaseSummaryResponse] = field(default_factory=list)
    custom_notes: str | None = None
    include_ai_analysis: bool = True
    include_documents: bool = True
    include_research: bool = True

    def metrics(self) -> ReportSummaryMetrics:
        done = sum(1 for t in self.tasks if t.status == "done")
        overdue = sum(1 for t in self.tasks if t.is_overdue)
        citations = sum(len(s.citations) for s in self.research_sessions)
        return ReportSummaryMetrics(
            hearings_count=len(self.hearings),
            tasks_total=len(self.tasks),
            tasks_done=done,
            tasks_overdue=overdue,
            documents_count=len(self.documents),
            analyses_count=len(self.analyses_by_doc),
            events_count=len(self.events),
            research_sessions_count=len(self.research_sessions),
            citations_count=citations,
        )


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    raw = str(text or "").strip() or "-"
    safe = escape(raw).replace("\n", "<br/>")
    return Paragraph(safe, style)


def _rich(markup: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(markup, style)


def _fmt_dt(dt: datetime | None) -> str:
    if dt is None:
        return "-"
    utc = dt.astimezone(timezone.utc) if dt.tzinfo else dt
    return utc.strftime("%Y-%m-%d %H:%M UTC")


def _fmt_date(d: Any) -> str:
    if d is None:
        return "-"
    return str(d)[:10]


def _fmt_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


class _NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        self.saveState()
        self.setStrokeColor(_BORDER)
        self.setLineWidth(0.5)
        self.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
        self.setFont("Helvetica", 8)
        self.setFillColor(_MUTED)
        self.drawString(
            18 * mm,
            9.5 * mm,
            "Lawora • Confidential Legal Case Report (Verify against official court & statutory records)",
        )
        self.drawRightString(
            A4[0] - 18 * mm,
            9.5 * mm,
            f"Page {self._pageNumber} of {page_count}",
        )
        self.restoreState()


def _table_style(*, header_bg=_NAVY) -> TableStyle:
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), header_bg),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _BG_LIGHT]),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]
    )


def build_report_pdf(bundle: CaseReportBundle) -> tuple[bytes, str, list[str]]:
    """Build a structured, paginated ReportLab PDF and return (bytes, sha256, sections)."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=bundle.title,
        author=bundle.generated_by_name or "Lawora",
    )

    base = getSampleStyleSheet()
    s_title = ParagraphStyle(
        "CDTitle",
        parent=base["Title"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=21,
        textColor=_NAVY,
        spaceAfter=4,
    )
    s_sub = ParagraphStyle(
        "CDSub",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=_MUTED,
        spaceAfter=6,
    )
    s_h2 = ParagraphStyle(
        "CDH2",
        parent=base["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=_NAVY,
        spaceBefore=10,
        spaceAfter=5,
        keepWithNext=True,
    )
    s_h3 = ParagraphStyle(
        "CDH3",
        parent=base["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=13,
        textColor=_ACCENT,
        spaceBefore=6,
        spaceAfter=3,
        keepWithNext=True,
    )
    s_body = ParagraphStyle(
        "CDBody",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
    )
    s_hdr = ParagraphStyle(
        "CDTblHdr",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=colors.white,
    )
    s_cell = ParagraphStyle(
        "CDCell",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor("#0F172A"),
    )
    s_label = ParagraphStyle(
        "CDLabel",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11.5,
        textColor=_MUTED,
    )

    page_width = A4[0] - 36 * mm
    story: list[Any] = []
    sections: list[str] = []

    report_label = bundle.report_type.replace("_", " ").title()
    banner = Table(
        [
            [
                Paragraph(
                    f"<b>LAWORA</b> &nbsp;|&nbsp; {escape(report_label.upper())}",
                    ParagraphStyle("Bnr", fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.white),
                ),
                Paragraph(
                    escape(_fmt_dt(bundle.generated_at)),
                    ParagraphStyle("BnrR", fontName="Helvetica", fontSize=8.5, textColor=colors.white, alignment=2),
                ),
            ]
        ],
        colWidths=[page_width * 0.65, page_width * 0.35],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(banner)
    story.append(Spacer(1, 8))
    story.append(_p(bundle.title, s_title))
    story.append(
        _p(
            f"Workspace: {bundle.firm_name}   |   Prepared by: {bundle.generated_by_name}",
            s_sub,
        )
    )

    metrics = bundle.metrics()
    if bundle.case is not None:
        kpi = Table(
            [
                [
                    _p(f"Status: {bundle.case.status.upper()}", s_cell),
                    _p(f"Priority: {bundle.case.priority.upper()}", s_cell),
                    _p(f"Hearings: {metrics.hearings_count}", s_cell),
                    _p(f"Tasks: {metrics.tasks_done}/{metrics.tasks_total} done ({metrics.tasks_overdue} overdue)", s_cell),
                    _p(f"Docs / AI: {metrics.documents_count} / {metrics.analyses_count}", s_cell),
                ]
            ],
            colWidths=[
                page_width * 0.17,
                page_width * 0.17,
                page_width * 0.15,
                page_width * 0.31,
                page_width * 0.20,
            ],
        )
        kpi.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _BG_TINT),
                    ("BOX", (0, 0), (-1, -1), 0.6, _ACCENT),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(kpi)
        story.append(Spacer(1, 8))

    if bundle.custom_notes:
        sections.append("Counsel Notes")
        story.append(_p("Counsel Notes / Instructions", s_h2))
        story.append(_p(bundle.custom_notes, s_body))

    # ------------------------------------------------------------------
    # Case Details & Client Information
    # ------------------------------------------------------------------
    if bundle.case is not None:
        c = bundle.case
        sections.append("Case Overview & Status")
        story.append(_p("1. Case Overview & Court Details", s_h2))
        meta_rows = [
            [_p("Case Title", s_label), _p(c.title, s_cell), _p("Case Number", s_label), _p(c.case_number, s_cell)],
            [_p("Case Type", s_label), _p(c.case_type.replace("_", " ").title(), s_cell), _p("Status / Priority", s_label), _p(f"{c.status.title()} / {c.priority.title()}", s_cell)],
            [_p("Court Name", s_label), _p(c.court_name, s_cell), _p("Judge", s_label), _p(c.judge_name, s_cell)],
            [_p("Location", s_label), _p(c.court_location, s_cell), _p("Jurisdiction", s_label), _p(c.jurisdiction, s_cell)],
            [_p("Filing Date", s_label), _p(_fmt_date(c.filing_date), s_cell), _p("Next Hearing", s_label), _p(_fmt_dt(c.next_hearing_at), s_cell)],
        ]
        meta_tbl = Table(
            meta_rows,
            colWidths=[page_width * 0.16, page_width * 0.34, page_width * 0.16, page_width * 0.34],
        )
        meta_tbl.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("BACKGROUND", (0, 0), (0, -1), _BG_LIGHT),
                    ("BACKGROUND", (2, 0), (2, -1), _BG_LIGHT),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(meta_tbl)
        if c.description:
            story.append(Spacer(1, 5))
            story.append(_rich(f"<b>Case Summary:</b> {escape(c.description).replace(chr(10), '<br/>')}", s_body))

        if bundle.report_type != "hearing_digest":
            sections.append("Client & Case Parties")
            story.append(_p("2. Client Information & Case Parties", s_h2))
            if bundle.primary_client is not None:
                cl = bundle.primary_client
                cl_tbl = Table(
                    [
                        [_p("Primary Client", s_label), _p(cl.full_name, s_cell), _p("Type", s_label), _p(cl.client_type.title(), s_cell)],
                        [_p("Phone", s_label), _p(cl.phone, s_cell), _p("Email", s_label), _p(cl.email, s_cell)],
                        [_p("ID Ref", s_label), _p(cl.identification_ref, s_cell), _p("Address", s_label), _p(cl.address, s_cell)],
                    ],
                    colWidths=[page_width * 0.16, page_width * 0.34, page_width * 0.16, page_width * 0.34],
                )
                cl_tbl.setStyle(
                    TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                            ("BACKGROUND", (0, 0), (0, -1), _BG_LIGHT),
                            ("BACKGROUND", (2, 0), (2, -1), _BG_LIGHT),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 6),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                story.append(cl_tbl)
            elif c.primary_client_name:
                story.append(_p(f"Primary Client: {c.primary_client_name}", s_body))
            else:
                story.append(_p("No primary client linked to this case.", s_sub))

            if bundle.parties:
                story.append(Spacer(1, 5))
                p_rows = [[_p("Party Name", s_hdr), _p("Role", s_hdr), _p("Advocate", s_hdr), _p("Contact", s_hdr)]]
                for pt in bundle.parties:
                    contact = " / ".join(x for x in (pt.contact_phone, pt.contact_email) if x) or "-"
                    p_rows.append(
                        [
                            _p(pt.full_name, s_cell),
                            _p(pt.party_role.replace("_", " ").title(), s_cell),
                            _p(pt.advocate_name, s_cell),
                            _p(contact, s_cell),
                        ]
                    )
                pt_tbl = Table(
                    p_rows,
                    colWidths=[page_width * 0.28, page_width * 0.20, page_width * 0.24, page_width * 0.28],
                    repeatRows=1,
                )
                pt_tbl.setStyle(_table_style())
                story.append(pt_tbl)

    # ------------------------------------------------------------------
    # Firm Activity Overview (when case_id is None & firm_activity / digest)
    # ------------------------------------------------------------------
    if bundle.case is None and bundle.firm_cases:
        sections.append("Workspace Cases Summary")
        story.append(_p("Workspace Cases Overview", s_h2))
        fc_rows = [[_p("Case Title", s_hdr), _p("Case No.", s_hdr), _p("Client", s_hdr), _p("Status", s_hdr), _p("Next Hearing", s_hdr)]]
        for fc in bundle.firm_cases[:30]:
            fc_rows.append(
                [
                    _p(fc.title, s_cell),
                    _p(fc.case_number, s_cell),
                    _p(fc.primary_client_name, s_cell),
                    _p(fc.status.title(), s_cell),
                    _p(_fmt_dt(fc.next_hearing_at), s_cell),
                ]
            )
        fc_tbl = Table(
            fc_rows,
            colWidths=[page_width * 0.30, page_width * 0.16, page_width * 0.22, page_width * 0.12, page_width * 0.20],
            repeatRows=1,
        )
        fc_tbl.setStyle(_table_style())
        story.append(fc_tbl)

    # ------------------------------------------------------------------
    # Hearing History & Upcoming Dates
    # ------------------------------------------------------------------
    if bundle.report_type in ("case_summary", "hearing_digest", "client_update", "firm_activity", "custom"):
        sections.append("Hearing History & Schedule")
        story.append(_p("Hearing History & Important Court Dates", s_h2))
        if bundle.hearings:
            h_rows = [[_p("Date / Time", s_hdr), _p("Hearing & Type", s_hdr), _p("Court / Judge", s_hdr), _p("Status", s_hdr), _p("Outcome / Next Date", s_hdr)]]
            for h in bundle.hearings:
                loc = " • ".join(x for x in (h.court_name, h.courtroom, h.judge_name) if x) or "-"
                outcome_parts = [h.outcome_summary] if h.outcome_summary else []
                if h.next_hearing_at:
                    outcome_parts.append(f"Next: {_fmt_dt(h.next_hearing_at)}")
                h_rows.append(
                    [
                        _p(_fmt_dt(h.scheduled_at), s_cell),
                        _p(f"{h.title}\n({h.hearing_type.replace('_', ' ').title()})", s_cell),
                        _p(loc, s_cell),
                        _p(h.status.title(), s_cell),
                        _p("\n".join(outcome_parts) or "-", s_cell),
                    ]
                )
            h_tbl = Table(
                h_rows,
                colWidths=[page_width * 0.18, page_width * 0.23, page_width * 0.22, page_width * 0.11, page_width * 0.26],
                repeatRows=1,
            )
            h_tbl.setStyle(_table_style())
            story.append(h_tbl)
        else:
            story.append(_p("No hearings recorded yet.", s_sub))

    # ------------------------------------------------------------------
    # Task Progress (Pending / Overdue & Completed)
    # ------------------------------------------------------------------
    if bundle.report_type in ("case_summary", "client_update", "firm_activity", "custom", "hearing_digest"):
        pending = [t for t in bundle.tasks if t.status in ("todo", "in_progress", "blocked")]
        completed = [t for t in bundle.tasks if t.status == "done"]
        sections.append("Task Progress (Pending & Completed)")
        story.append(_p(f"Task Progress ({len(completed)} Completed, {len(pending)} Pending/Open)", s_h2))
        if bundle.tasks:
            t_rows = [[_p("Task", s_hdr), _p("Priority", s_hdr), _p("Status", s_hdr), _p("Assignee", s_hdr), _p("Due / Completed", s_hdr)]]
            for t in pending + completed + [x for x in bundle.tasks if x.status == "cancelled"]:
                st_label = "OVERDUE" if t.is_overdue else t.status.replace("_", " ").title()
                dt_txt = (
                    f"Completed: {_fmt_dt(t.completed_at)}"
                    if t.status == "done" and t.completed_at
                    else _fmt_dt(t.due_at)
                )
                title_desc = f"{t.title}" + (f"\n{t.description[:140]}" if t.description else "")
                t_rows.append(
                    [
                        _p(title_desc, s_cell),
                        _p(t.priority.title(), s_cell),
                        _p(st_label, s_cell),
                        _p(t.assigned_to_name or "Unassigned", s_cell),
                        _p(dt_txt, s_cell),
                    ]
                )
            t_tbl = Table(
                t_rows,
                colWidths=[page_width * 0.34, page_width * 0.12, page_width * 0.14, page_width * 0.18, page_width * 0.22],
                repeatRows=1,
            )
            t_tbl.setStyle(_table_style())
            story.append(t_tbl)
        else:
            story.append(_p("No tasks recorded.", s_sub))

    # ------------------------------------------------------------------
    # Timeline Events
    # ------------------------------------------------------------------
    if bundle.case is not None and bundle.report_type in ("case_summary", "client_update", "custom"):
        sections.append("Timeline & Important Events")
        story.append(_p(f"Important Case Events & Diary Timeline ({len(bundle.events)})", s_h2))
        if bundle.events:
            e_rows = [[_p("Event Date", s_hdr), _p("Type", s_hdr), _p("Title & Details", s_hdr)]]
            for ev in bundle.events[:40]:
                desc = f"{ev.title}" + (f"\n{ev.description}" if ev.description else "")
                e_rows.append(
                    [
                        _p(_fmt_dt(ev.event_at), s_cell),
                        _p(ev.event_type.replace("_", " ").title(), s_cell),
                        _p(desc, s_cell),
                    ]
                )
            e_tbl = Table(
                e_rows,
                colWidths=[page_width * 0.20, page_width * 0.18, page_width * 0.62],
                repeatRows=1,
            )
            e_tbl.setStyle(_table_style())
            story.append(e_tbl)
        else:
            story.append(_p("No timeline events recorded yet.", s_sub))

    # ------------------------------------------------------------------
    # Uploaded Documents & Available AI Analysis
    # ------------------------------------------------------------------
    if bundle.include_documents and bundle.case is not None and bundle.report_type in ("case_summary", "custom", "research_brief"):
        sections.append("Uploaded Documents & AI Analysis")
        story.append(_p(f"Case Documents & AI Document Intelligence ({len(bundle.documents)})", s_h2))
        if bundle.documents:
            d_rows = [[_p("Filename", s_hdr), _p("Category", s_hdr), _p("Pages / Size", s_hdr), _p("Uploaded", s_hdr), _p("AI Status", s_hdr)]]
            for d in bundle.documents:
                d_rows.append(
                    [
                        _p(d.original_filename, s_cell),
                        _p(d.document_category.replace("_", " ").title(), s_cell),
                        _p(f"{d.page_count} pg / {_fmt_bytes(d.file_size_bytes)}", s_cell),
                        _p(_fmt_dt(d.created_at), s_cell),
                        _p((d.latest_analysis_status or d.processing_status).replace("_", " ").title(), s_cell),
                    ]
                )
            d_tbl = Table(
                d_rows,
                colWidths=[page_width * 0.34, page_width * 0.16, page_width * 0.16, page_width * 0.18, page_width * 0.16],
                repeatRows=1,
            )
            d_tbl.setStyle(_table_style())
            story.append(d_tbl)

            if bundle.include_ai_analysis:
                analyzed_docs = [d for d in bundle.documents if str(d.id) in bundle.analyses_by_doc]
                if analyzed_docs:
                    story.append(Spacer(1, 6))
                    notice = Table(
                        [[_p("AI ANALYSIS NOTICE: Below summaries and interpretations are AI-generated from extracted document text and require advocate verification before filing or reliance.", ParagraphStyle("WN", fontName="Helvetica-Bold", fontSize=8.2, textColor=_WARN_TEXT))]],
                        colWidths=[page_width],
                    )
                    notice.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), _WARN_BG), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
                    story.append(notice)

                    for d in analyzed_docs:
                        an = bundle.analyses_by_doc[str(d.id)]
                        story.append(_p(f"Document: {d.original_filename} (Model: {an.model_name})", s_h3))
                        if an.summary:
                            story.append(_rich(f"<b>Summary:</b> {escape(an.summary).replace(chr(10), '<br/>')}", s_body))
                        facts = an.structured_output.get("extracted_facts") or []
                        if isinstance(facts, list) and facts:
                            story.append(_rich("<b>Key Extracted Facts:</b> " + "; ".join(escape(str(x)) for x in facts[:8]), s_body))
                        obligations = an.structured_output.get("obligations") or []
                        if isinstance(obligations, list) and obligations:
                            ob_texts = [
                                ob.get("obligation") if isinstance(ob, dict) else str(ob)
                                for ob in obligations[:6]
                            ]
                            story.append(_rich("<b>Obligations:</b> " + "; ".join(escape(str(x)) for x in ob_texts if x), s_body))
                        ents = bundle.entities_by_doc.get(str(d.id)) or []
                        if ents:
                            ent_str = ", ".join(f"{e.entity_type}: {e.entity_value}" for e in ents[:12])
                            story.append(_rich(f"<b>Extracted Entities:</b> {escape(ent_str)}", s_body))
        else:
            story.append(_p("No documents uploaded to this case.", s_sub))

    # ------------------------------------------------------------------
    # Legal Research Sessions & Verified Citations
    # ------------------------------------------------------------------
    if bundle.include_research and bundle.research_sessions and bundle.report_type in ("case_summary", "research_brief", "custom"):
        sections.append("Legal Research & Citations")
        story.append(_p(f"Legal Research & Verified Citations ({len(bundle.research_sessions)} sessions)", s_h2))
        for sess in bundle.research_sessions[:10]:
            story.append(_p(f"Query: {sess.query_text}", s_h3))
            if sess.synthesized_answer:
                story.append(_p(sess.synthesized_answer, s_body))
            if sess.citations:
                cit_rows = [[_p("Citation / Act", s_hdr), _p("Section / Pinpoint", s_hdr), _p("Status", s_hdr)]]
                for cit in sess.citations[:10]:
                    cit_rows.append(
                        [
                            _p(cit.citation_text, s_cell),
                            _p(cit.section_ref or "-", s_cell),
                            _p(cit.verification_status.title(), s_cell),
                        ]
                    )
                cit_tbl = Table(
                    cit_rows,
                    colWidths=[page_width * 0.45, page_width * 0.37, page_width * 0.18],
                    repeatRows=1,
                )
                cit_tbl.setStyle(_table_style())
                story.append(cit_tbl)

    doc.build(story, canvasmaker=_NumberedCanvas)
    pdf_bytes = buffer.getvalue()
    checksum = hashlib.sha256(pdf_bytes).hexdigest()
    return pdf_bytes, checksum, sections


def render_pdf_preview_pages(
    pdf_bytes: bytes, *, max_pages: int = 8, dpi: int = 120
) -> tuple[int, list[ReportPreviewPage]]:
    """Render PDF pages to PNG base64 thumbnails via PyMuPDF for cross-platform preview."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = len(doc)
        pages: list[ReportPreviewPage] = []
        for idx in range(min(total_pages, max_pages)):
            page = doc[idx]
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            png_bytes = pix.tobytes("png")
            pages.append(
                ReportPreviewPage(
                    page_number=idx + 1,
                    width=int(pix.width),
                    height=int(pix.height),
                    image_base64=base64.b64encode(png_bytes).decode("ascii"),
                )
            )
        return total_pages, pages
    finally:
        doc.close()
