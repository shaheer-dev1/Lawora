"""Idempotent demo data seeder: populates strictly 5 realistic fictional Pakistani
legal cases (clients, parties, hearings, tasks, reminders, timeline events,
sample legal PDFs in Storage, AI analyses/entities, and linked research/citations)
into an existing or newly created Supabase Auth user's workspace.

Usage (from backend/):
    # Seed 5 demo cases into an existing user account (signed up in Flutter):
    python -m scripts.seed_demo_data --email your.email@example.com

    # Or create a Supabase Auth user first and seed it:
    python -m scripts.seed_demo_data --email demo.advocate@casediary.ai --create-user --password "<YOUR_PASSWORD>"
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import io
import json
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.config.settings import Settings
from app.database.connection import DatabaseManager
from app.services.onboarding_service import OnboardingService
from app.services.storage_service import CASE_DOCUMENTS_BUCKET, SupabaseStorageClient
from app.utils.pdf_extractor import extract_pdf_text

DEMO_CASE_NUMBERS = (
    "WP-2026-412",
    "CS-2026-108",
    "Cr.Misc-2026-77",
    "FC-2026-219",
    "Rent-2026-054",
)


def _render_sample_pdf(title: str, subtitle: str, paragraphs: list[str]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=title,
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=14, spaceAfter=6)
    sub = ParagraphStyle("Sub", parent=styles["Italic"], fontSize=10, spaceAfter=10)
    body = ParagraphStyle("Body", parent=styles["Normal"], fontSize=10.5, leading=15, spaceAfter=8)
    story: list[Any] = [Paragraph(title, h1), Paragraph(subtitle, sub), Spacer(1, 4)]
    for para in paragraphs:
        story.append(Paragraph(para, body))
    doc.build(story)
    return buf.getvalue()


async def _find_auth_user_by_email(
    http: httpx.AsyncClient, settings: Settings, email: str
) -> dict[str, Any] | None:
    base = settings.supabase_url.rstrip("/")
    headers = {"apikey": settings.supabase_service_role_key.get_secret_value()}
    page = 1
    target = email.strip().lower()
    while True:
        resp = await http.get(
            f"{base}/auth/v1/admin/users",
            headers=headers,
            params={"page": page, "per_page": 100},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Failed to query Supabase Auth users (HTTP {resp.status_code}).")
        users = resp.json().get("users") or []
        for u in users:
            if (u.get("email") or "").strip().lower() == target:
                return u
        if len(users) < 100:
            return None
        page += 1


async def _resolve_or_create_user(
    settings: Settings,
    *,
    email: str,
    full_name: str,
    create_user: bool,
    password: str | None,
) -> tuple[UUID, str | None]:
    if not (settings.is_supabase_configured and settings.is_supabase_admin_configured):
        raise RuntimeError("SUPABASE_URL, SUPABASE_ANON_KEY, and SUPABASE_SERVICE_ROLE_KEY are required.")

    async with httpx.AsyncClient(timeout=20.0) as http:
        existing = await _find_auth_user_by_email(http, settings, email)
        if existing is not None:
            return UUID(existing["id"]), None

        if not create_user:
            raise RuntimeError(
                f"No Supabase Auth user found with email '{email}'. "
                "Sign up in the app first or re-run with --create-user."
            )

        chosen_pw = password or f"Demo!{secrets.token_urlsafe(12)}"
        resp = await http.post(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users",
            headers={
                "apikey": settings.supabase_service_role_key.get_secret_value(),
                "Content-Type": "application/json",
            },
            json={
                "email": email.strip(),
                "password": chosen_pw,
                "email_confirm": True,
                "user_metadata": {"full_name": full_name},
            },
        )
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Failed to create demo Auth user (HTTP {resp.status_code}).")
        return UUID(resp.json()["id"]), chosen_pw


def _build_demo_specs(now: datetime) -> list[dict[str, Any]]:
    return [
        {
            "case_number": "WP-2026-412",
            "title": "Bilal Textiles (Pvt.) Ltd. v. Federation of Pakistan",
            "case_type": "constitutional",
            "status": "open",
            "priority": "urgent",
            "court_name": "Lahore High Court",
            "court_location": "Lahore",
            "jurisdiction": "Punjab, Pakistan",
            "judge_name": "Justice M. Tariq",
            "filing_date": date.today() - timedelta(days=21),
            "description": (
                "Constitutional Writ Petition under Article 199 challenging retrospective "
                "customs valuation demand without fair-hearing notice under Article 10-A."
            ),
            "client": {
                "client_type": "organization",
                "full_name": "Bilal Textiles (Pvt.) Ltd.",
                "email": "legal@bilaltextiles.example.com",
                "phone": "+92-42-35761234",
                "address": "Suite 14, Industrial Estate, Kot Lakhpat, Lahore",
                "identification_ref": "NTN-4198201-7",
                "notes": "Authorized representative: Bilal Ahmed (Director Legal).",
            },
            "parties": [
                {
                    "party_role": "petitioner",
                    "full_name": "Bilal Textiles (Pvt.) Ltd.",
                    "organization_name": "Bilal Textiles (Pvt.) Ltd.",
                    "advocate_name": "Adv. Salman Qureshi",
                },
                {
                    "party_role": "respondent",
                    "full_name": "Federation of Pakistan & Collector Customs",
                    "organization_name": "Federal Board of Revenue",
                    "advocate_name": "Deputy Attorney General (Punjab)",
                },
            ],
            "events": [
                ("filing", "Writ Petition WP-2026-412 Instituted", "Filed before Lahore High Court under Article 199.", now - timedelta(days=21)),
                ("order", "Interim Stay Order Granted", "Court suspended recovery notice subject to security bond of PKR 1,500,000.", now - timedelta(days=12)),
                ("client_communication", "Client Submitted Bond Receipt", "Original bank guarantee copy verified and placed in record.", now - timedelta(days=5)),
            ],
            "hearings": [
                {
                    "title": "Admission & Stay Application Hearing",
                    "hearing_type": "motion",
                    "court_name": "Lahore High Court",
                    "courtroom": "Courtroom No. 4",
                    "judge_name": "Justice M. Tariq",
                    "scheduled_at": now - timedelta(days=12),
                    "end_at": now - timedelta(days=12) + timedelta(hours=1),
                    "status": "completed",
                    "outcome_summary": "Pre-admission notice issued; interim stay granted subject to surety.",
                    "next_hearing_at": now + timedelta(days=2),
                },
                {
                    "title": "Main Arguments on Maintainability & Article 199",
                    "hearing_type": "arguments",
                    "court_name": "Lahore High Court",
                    "courtroom": "Courtroom No. 4",
                    "judge_name": "Justice M. Tariq",
                    "scheduled_at": (now + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0),
                    "end_at": (now + timedelta(days=2)).replace(hour=11, minute=0, second=0, microsecond=0),
                    "status": "scheduled",
                },
            ],
            "tasks": [
                ("Collect Certified Copy of Stay Order", "Obtain attested LHC stay order for Customs release.", "done", "high", now - timedelta(days=10)),
                ("Prepare Customs Valuation Rebuttal Index", "Compile past valuation rulings & show-cause replies.", "todo", "urgent", now - timedelta(days=1)),
                ("Finalize Article 199 Arguments Synopsis", "Prepare written submissions citing Article 10-A & 199.", "in_progress", "high", now + timedelta(days=1)),
            ],
            "reminder": (
                "Carry attested stay order & Customs bond papers to LHC Courtroom No. 4",
                (now + timedelta(days=2)).replace(hour=8, minute=0, second=0, microsecond=0),
            ),
            "document": {
                "filename": "LHC_Stay_Order_WP_2026_412.pdf",
                "category": "order",
                "pdf": _render_sample_pdf(
                    "IN THE LAHORE HIGH COURT, LAHORE — WRIT PETITION NO. WP-2026-412",
                    "Bilal Textiles (Pvt.) Ltd. vs. Federation of Pakistan & Collector Customs (Order dated 08-12-2026)",
                    [
                        "Present: Advocate for Petitioner Bilal Textiles (Pvt.) Ltd. and learned Deputy Attorney General on Court call.",
                        "1. Petitioner assails the impugned customs demand notice dated 22-11-2026 for PKR 4,850,000 issued without affording meaningful hearing as guaranteed under Article 10-A and Article 4 of the Constitution of Pakistan, 1973.",
                        "2. Subject to furnishing bank security equivalent to PKR 1,500,000 before the Deputy Registrar (Judicial) within 7 days, operation of the impugned demand notice is suspended until the next date of hearing.",
                        "3. Respondent Department shall file its parawise comments before the main arguments hearing fixed for final adjudication under Article 199.",
                    ],
                ),
                "analysis": {
                    "summary": "Lahore High Court granted interim stay suspending Customs recovery of PKR 4,850,000 in WP-2026-412, conditioned on furnishing PKR 1,500,000 bank security within 7 days while Respondents submit parawise comments.",
                    "structured_output": {
                        "summary": "Lahore High Court granted interim stay suspending Customs recovery of PKR 4,850,000 in WP-2026-412.",
                        "extracted_facts": [
                            "Impugned demand notice dated 22-11-2026 amounts to PKR 4,850,000.",
                            "Article 10-A and Article 4 Constitution of Pakistan invoked.",
                            "Interim stay ordered subject to PKR 1,500,000 bank security before Deputy Registrar.",
                        ],
                        "obligations": [
                            {"party": "Bilal Textiles", "obligation": "Furnish PKR 1,500,000 bank security within 7 days."},
                            {"party": "Federation / Customs", "obligation": "Submit parawise comments before next hearing."},
                        ],
                        "ai_interpretation": {
                            "overview": "Favourable interim protection in force; maintain strict proof of surety compliance.",
                            "key_issues": ["Want of fair-hearing opportunity under Article 10-A"],
                            "risks_or_gaps": ["Ensure Customs formal reply is reviewed once filed."],
                            "disclaimer": "Demo AI analysis generated from sample PDF text for educational demonstration.",
                        },
                    },
                    "entities": [
                        ("court", "Lahore High Court"),
                        ("case_number", "WP-2026-412"),
                        ("organization", "Bilal Textiles (Pvt.) Ltd."),
                        ("statute", "Constitution of Pakistan, 1973"),
                        ("section", "Article 199"),
                        ("section", "Article 10-A"),
                        ("monetary_amount", "PKR 4,850,000"),
                    ],
                },
            },
            "research": {
                "query": "Explain High Court writ jurisdiction under Article 199 of the Constitution.",
                "answer": "Under Article 199 of the Constitution of Pakistan, 1973, a High Court may issue writ directions where no other adequate remedy is provided by law, alongside Article 10-A due-process guarantees.",
                "citation_match": "Article 199",
            },
        },
        {
            "case_number": "CS-2026-108",
            "title": "Tariq Mahmood v. Al-Noor Construction Developers",
            "case_type": "civil",
            "status": "pending",
            "priority": "high",
            "court_name": "Senior Civil Judge Court, Lahore",
            "court_location": "Lahore",
            "jurisdiction": "Punjab, Pakistan",
            "judge_name": "Civil Judge S. Nawaz",
            "filing_date": date.today() - timedelta(days=34),
            "description": (
                "Civil suit for breach of commercial construction contract, compensation under "
                "Sections 73-74 Contract Act 1872, and specific performance / injunction."
            ),
            "client": {
                "client_type": "individual",
                "full_name": "Tariq Mahmood",
                "email": "tariq.mahmood@example.com",
                "phone": "+92-300-4411223",
                "address": "House 42-B, Johar Town, Lahore",
                "identification_ref": "35202-1234567-1",
            },
            "parties": [
                {"party_role": "plaintiff", "full_name": "Tariq Mahmood", "advocate_name": "Adv. Salman Qureshi"},
                {"party_role": "defendant", "full_name": "Al-Noor Construction Developers", "organization_name": "Al-Noor Developers"},
            ],
            "events": [
                ("filing", "Civil Plaint & Stay Application Filed", "Suit for PKR 3,200,000 damages and injunction under Order XXXIX Rules 1-2 CPC.", now - timedelta(days=34)),
                ("hearing", "Issues Framed in Civil Suit", "Written statement submitted by defendant; evidence schedule ordered.", now - timedelta(days=9)),
            ],
            "hearings": [
                {
                    "title": "Framing of Issues Hearing",
                    "hearing_type": "mention",
                    "court_name": "Senior Civil Judge Court, Lahore",
                    "courtroom": "Civil Court 7",
                    "judge_name": "Civil Judge S. Nawaz",
                    "scheduled_at": now - timedelta(days=9),
                    "status": "completed",
                    "outcome_summary": "5 legal and factual issues framed; Plaintiff witness list directed within 7 days.",
                    "next_hearing_at": now + timedelta(days=4),
                },
                {
                    "title": "Plaintiff Evidence Recording (PW-1 & Agreement)",
                    "hearing_type": "evidence",
                    "court_name": "Senior Civil Judge Court, Lahore",
                    "courtroom": "Civil Court 7",
                    "judge_name": "Civil Judge S. Nawaz",
                    "scheduled_at": (now + timedelta(days=4)).replace(hour=9, minute=30, second=0, microsecond=0),
                    "status": "scheduled",
                },
            ],
            "tasks": [
                ("Verify Original Construction Contract & Witnesses", "Confirm two attesting witnesses per Article 79 QSO 1984.", "done", "high", now - timedelta(days=6)),
                ("Draft Examination-in-Chief Affidavit of PW-1", "Include milestone receipts and delay penalty calculations.", "todo", "high", now + timedelta(days=2)),
            ],
            "document": {
                "filename": "Al_Noor_Construction_Agreement_2025.pdf",
                "category": "contract",
                "pdf": _render_sample_pdf(
                    "COMMERCIAL CONSTRUCTION AGREEMENT — TARIQ MAHMOOD & AL-NOOR DEVELOPERS",
                    "Contract Dated 15-03-2025 | Reference Suit No. CS-2026-108",
                    [
                        "Clause 4 — Completion Timeline: Contractor Al-Noor Developers agrees that time is of the essence and shall complete commercial grey structure & finishing at Plot 19-C Johar Town Lahore on or before 30-01-2026.",
                        "Clause 9 — Liquidated Damages for Delay: Upon failure to hand over completed premises by 30-01-2026, Contractor shall pay liquidated delay damages of PKR 25,000 per week (capped at PKR 1,200,000) plus refund of unadjusted advance PKR 2,000,000.",
                        "Witnesses Attesting Execution: Signed before two attesting witnesses Abdul Rehman (CNIC 35201-8899001-3) and Farhan Sadiq (CNIC 35202-4455667-5).",
                    ],
                ),
                # Intentionally leave analysis=None so presenter can demo triggering live Gemini analysis or asking Document Intelligence!
                "analysis": None,
            },
            "research": {
                "query": "Pakistan mein contract breach ke related relevant legal provisions kya hain?",
                "answer": "Contract Act, 1872 Sections 39, 55, 73, and 74 govern refusal to perform, time-of-essence breach, compensatory damages, and stipulated liquidated damages.",
                "citation_match": "Section 73",
            },
        },
        {
            "case_number": "Cr.Misc-2026-77",
            "title": "Zainab Bibi v. SHO Police Station Kohsar & Rashid Ali",
            "case_type": "criminal",
            "status": "open",
            "priority": "high",
            "court_name": "Additional Sessions Judge / Ex-Officio Justice of Peace, Islamabad",
            "court_location": "Islamabad",
            "jurisdiction": "ICT Islamabad, Pakistan",
            "judge_name": "ASJ K. Mehmood",
            "filing_date": date.today() - timedelta(days=8),
            "description": (
                "Petition under Section 22-A(6) CrPC seeking registration of FIR under Section 489-F PPC "
                "regarding dishonoured security/repayment cheque of PKR 950,000."
            ),
            "client": {
                "client_type": "individual",
                "full_name": "Zainab Bibi",
                "email": "zainab.bibi@example.com",
                "phone": "+92-333-9988776",
                "address": "Street 8, Sector G-9/2, Islamabad",
                "identification_ref": "61101-7788990-2",
            },
            "parties": [
                {"party_role": "petitioner", "full_name": "Zainab Bibi", "advocate_name": "Adv. Salman Qureshi"},
                {"party_role": "respondent", "full_name": "Rashid Ali & SHO PS Kohsar"},
            ],
            "events": [
                ("filing", "Section 22-A(6) CrPC Petition Submitted", "Filed with original cheque dishonour memo & SSP complaint diary receipt.", now - timedelta(days=8)),
            ],
            "hearings": [
                {
                    "title": "Police Comments & 22-A Hearing (Tight Schedule Demo)",
                    "hearing_type": "motion",
                    "court_name": "Sessions Court Islamabad",
                    "courtroom": "Justice of Peace Room 2",
                    "judge_name": "ASJ K. Mehmood",
                    # 15 mins after WP-2026-412 hearing so Deadline Agent detects tight scheduling conflict!
                    "scheduled_at": (now + timedelta(days=2)).replace(hour=10, minute=15, second=0, microsecond=0),
                    "end_at": (now + timedelta(days=2)).replace(hour=11, minute=0, second=0, microsecond=0),
                    "status": "scheduled",
                }
            ],
            "tasks": [
                ("Verify SSP Complaint Diary Number (Younas Abbas Compliance)", "Confirm proof of prior recourse to SHO & SSP per PLD 2016 SC 581.", "todo", "urgent", now - timedelta(days=2)),
                ("Bring Original Bank Dishonour Memo for Inspection", "Cheque #884210 for PKR 950,000 drawn on HBL F-8.", "todo", "high", now + timedelta(days=1)),
            ],
            "document": {
                "filename": "Petition_22A_Cheque_489F_Zainab_Bibi.pdf",
                "category": "pleading",
                "pdf": _render_sample_pdf(
                    "BEFORE EX-OFFICIO JUSTICE OF PEACE, ISLAMABAD — CR.MISC NO. Cr.Misc-2026-77",
                    "Zainab Bibi vs. SHO PS Kohsar & Rashid Ali (Under Section 22-A(6) CrPC & S. 489-F PPC)",
                    [
                        "1. Petitioner Zainab Bibi advanced a documented friendly loan of PKR 950,000 to Respondent No. 2 Rashid Ali, who issued HBL Cheque No. 884210 dated 01-11-2026 towards repayment.",
                        "2. On presentation on 10-11-2026, the cheque was returned dishonoured with bank remark 'Insufficient Funds', disclosing a cognizable offence under Section 489-F PPC.",
                        "3. Petitioner approached SHO PS Kohsar on 14-11-2026 and submitted written complaint to SSP Operations Islamabad on 20-11-2026 (Diary No. 4412-SSP), fulfilling the hierarchy prerequisite laid down in Younas Abbas v. ASJ Chakwal (PLD 2016 SC 581).",
                    ],
                ),
                "analysis": {
                    "summary": "Section 22-A(6) CrPC petition seeks direction for FIR under Section 489-F PPC regarding dishonoured HBL Cheque #884210 of PKR 950,000 after approaching both SHO Kohsar and SSP Operations.",
                    "structured_output": {
                        "summary": "Petition under Section 22-A(6) CrPC & S. 489-F PPC for PKR 950,000 dishonoured cheque.",
                        "extracted_facts": [
                            "Cheque #884210 for PKR 950,000 dishonoured on 10-11-2026 ('Insufficient Funds').",
                            "SSP complaint Diary No. 4412-SSP submitted 20-11-2026.",
                        ],
                        "obligations": [
                            {"party": "Petitioner", "obligation": "Produce SSP Diary No. 4412-SSP and original cheque before Justice of Peace."}
                        ],
                        "ai_interpretation": {
                            "overview": "Petition aligns with PLD 2016 SC 581 hierarchy requirement.",
                            "key_issues": ["Cognizable offence disclosure under S. 489-F PPC"],
                            "risks_or_gaps": ["Police report awaited on prior civil/loan dispute claim."],
                            "disclaimer": "Demo AI analysis generated from sample PDF text.",
                        },
                    },
                    "entities": [
                        ("court", "Ex-Officio Justice of Peace, Islamabad"),
                        ("person", "Zainab Bibi"),
                        ("person", "Rashid Ali"),
                        ("monetary_amount", "PKR 950,000"),
                        ("section", "Section 489-F PPC"),
                        ("case_citation", "PLD 2016 SC 581"),
                    ],
                },
            },
        },
        {
            "case_number": "FC-2026-219",
            "title": "Ayesha Siddiqui v. Kamran Raza",
            "case_type": "family",
            "status": "open",
            "priority": "medium",
            "court_name": "Family Court West, Islamabad",
            "court_location": "Islamabad",
            "jurisdiction": "ICT Islamabad, Pakistan",
            "judge_name": "Family Judge N. Jabeen",
            "filing_date": date.today() - timedelta(days=15),
            "description": (
                "Family suit under Family Courts Act 1964 for dissolution of marriage by way of "
                "Khula, recovery of unpaid Haq Mehr PKR 200,000, and minor child maintenance."
            ),
            "client": {
                "client_type": "individual",
                "full_name": "Ayesha Siddiqui",
                "email": "ayesha.s@example.com",
                "phone": "+92-321-7766554",
                "address": "Apartment 9, Sector F-11/3, Islamabad",
            },
            "parties": [
                {"party_role": "plaintiff", "full_name": "Ayesha Siddiqui", "advocate_name": "Adv. Salman Qureshi"},
                {"party_role": "defendant", "full_name": "Kamran Raza"},
            ],
            "events": [
                ("filing", "Family Suit Instituted under Schedule of Family Courts Act 1964", "Pre-trial reconciliation notice issued under Section 10.", now - timedelta(days=15)),
            ],
            "hearings": [
                {
                    "title": "Pre-Trial Reconciliation Proceedings (S. 10 FCA)",
                    "hearing_type": "conciliation",
                    "court_name": "Family Court West, Islamabad",
                    "courtroom": "Family Chamber 1",
                    "judge_name": "Family Judge N. Jabeen",
                    "scheduled_at": (now + timedelta(days=6)).replace(hour=11, minute=0, second=0, microsecond=0),
                    "status": "scheduled",
                }
            ],
            "tasks": [
                ("Verify Attested Nikahnama & Birth Certificates", "Original documents checked and photocopies tagged.", "done", "medium", now - timedelta(days=12)),
                ("Prepare Minor Monthly School & Medical Expense Schedule", "Itemized breakdown for interim maintenance under S. 17-A.", "todo", "medium", now + timedelta(days=4)),
            ],
        },
        {
            "case_number": "Rent-2026-054",
            "title": "Haji Muhammad Ashraf v. Crescent Electronics Traders",
            "case_type": "commercial",
            "status": "pending",
            "priority": "medium",
            "court_name": "Special Judge (Rent Tribunal), Lahore",
            "court_location": "Lahore",
            "jurisdiction": "Punjab, Pakistan",
            "judge_name": "Rent Controller F. Abbas",
            "filing_date": date.today() - timedelta(days=27),
            "description": (
                "Eviction petition under Section 15 of Punjab Rented Premises Act, 2009 on grounds of "
                "wilful rent default for 6 months; tenant's Section 22 leave-to-contest application pending."
            ),
            "client": {
                "client_type": "individual",
                "full_name": "Haji Muhammad Ashraf",
                "email": "ashraf.landlord@example.com",
                "phone": "+92-345-1122334",
                "address": "Shop No. 11, Hall Road Commercial Plaza, Lahore",
            },
            "parties": [
                {"party_role": "petitioner", "full_name": "Haji Muhammad Ashraf", "advocate_name": "Adv. Salman Qureshi"},
                {"party_role": "respondent", "full_name": "Crescent Electronics Traders"},
            ],
            "events": [
                ("filing", "Eviction Petition Filed Under PRPA 2009 S. 15", "Registered tenancy deed and rent default notice attached.", now - timedelta(days=27)),
                ("note", "Tenant Applied for Leave to Contest (S. 22)", "Reply being finalized before Tribunal arguments.", now - timedelta(days=4)),
            ],
            "hearings": [
                {
                    "title": "First Appearance & Service Verification",
                    "hearing_type": "mention",
                    "court_name": "Special Judge (Rent Tribunal), Lahore",
                    "scheduled_at": now - timedelta(days=14),
                    "status": "completed",
                    "outcome_summary": "Respondent appeared and sought statutory window for leave to contest.",
                    "next_hearing_at": now + timedelta(days=9),
                },
                {
                    "title": "Arguments on Section 22 Leave to Contest",
                    "hearing_type": "arguments",
                    "court_name": "Special Judge (Rent Tribunal), Lahore",
                    "courtroom": "Rent Tribunal 2",
                    "judge_name": "Rent Controller F. Abbas",
                    "scheduled_at": (now + timedelta(days=9)).replace(hour=9, minute=0, second=0, microsecond=0),
                    "status": "scheduled",
                },
            ],
            "tasks": [
                ("Compile 6-Month Unpaid Rent Ledger", "Prepared signed statement showing arrears since June 2026.", "done", "medium", now - timedelta(days=16)),
                ("Draft Reply Opposing Leave to Contest Application", "Highlight failure to show substantial rent payment defence.", "todo", "high", now + timedelta(days=5)),
            ],
            "reminder": (
                "Review PRPA 2009 S. 22 leave-to-contest reply prior to Rent Tribunal hearing",
                (now + timedelta(days=8)).replace(hour=9, minute=0, second=0, microsecond=0),
            ),
        },
    ]


async def seed_demo(
    *,
    email: str,
    full_name: str,
    create_user: bool,
    password: str | None,
    reset_demo_cases: bool,
) -> None:
    settings = Settings()
    if not settings.is_database_configured:
        raise RuntimeError("DATABASE_URL is not configured in backend/.env.")

    user_id, created_password = await _resolve_or_create_user(
        settings,
        email=email,
        full_name=full_name,
        create_user=create_user,
        password=password,
    )

    db = DatabaseManager(settings)
    storage = SupabaseStorageClient(settings)
    await db.connect()

    try:
        onboarding = OnboardingService(db)
        boot = await onboarding.bootstrap_user_workspace(
            user_id=user_id,
            email=email,
            full_name=full_name,
        )
        firm_id = boot.default_firm_id or boot.personal_firm_id

        if reset_demo_cases:
            async with db.system_transaction() as conn:
                old_paths = await conn.fetch(
                    """
                    SELECT cd.storage_bucket, cd.storage_path
                    FROM public.case_documents cd
                    JOIN public.cases c ON c.id = cd.case_id
                    WHERE c.firm_id = $1 AND c.case_number = ANY($2::text[])
                    """,
                    firm_id,
                    list(DEMO_CASE_NUMBERS),
                )
                for row in old_paths:
                    try:
                        await storage.delete_object(
                            bucket=row["storage_bucket"], path=row["storage_path"]
                        )
                    except Exception:
                        pass
                await conn.execute(
                    "DELETE FROM public.cases WHERE firm_id = $1 AND case_number = ANY($2::text[])",
                    firm_id,
                    list(DEMO_CASE_NUMBERS),
                )

        now = datetime.now(timezone.utc)
        specs = _build_demo_specs(now)
        cases_created = 0
        docs_uploaded = 0

        async with db.system_transaction() as conn:
            for spec in specs:
                existing_case_id = await conn.fetchval(
                    "SELECT id FROM public.cases WHERE firm_id = $1 AND case_number = $2",
                    firm_id,
                    spec["case_number"],
                )
                if existing_case_id is not None:
                    continue

                cl = spec["client"]
                client_id = await conn.fetchval(
                    """
                    SELECT id FROM public.clients
                    WHERE firm_id = $1 AND full_name = $2
                    LIMIT 1
                    """,
                    firm_id,
                    cl["full_name"],
                )
                if client_id is None:
                    client_id = await conn.fetchval(
                        """
                        INSERT INTO public.clients (
                            firm_id, owner_user_id, client_type, full_name,
                            email, phone, address, identification_ref, notes
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                        RETURNING id
                        """,
                        firm_id,
                        user_id,
                        cl.get("client_type", "individual"),
                        cl["full_name"],
                        cl.get("email"),
                        cl.get("phone"),
                        cl.get("address"),
                        cl.get("identification_ref"),
                        cl.get("notes"),
                    )

                next_h = next(
                    (h["scheduled_at"] for h in spec["hearings"] if h["status"] == "scheduled"),
                    None,
                )
                case_id = await conn.fetchval(
                    """
                    INSERT INTO public.cases (
                        firm_id, owner_user_id, assigned_lawyer_id, primary_client_id,
                        case_number, title, description, case_type,
                        court_name, court_location, jurisdiction, judge_name,
                        status, priority, visibility, filing_date, next_hearing_at
                    )
                    VALUES (
                        $1, $2, $2, $3,
                        $4, $5, $6, $7,
                        $8, $9, $10, $11,
                        $12, $13, 'firm', $14, $15
                    )
                    RETURNING id
                    """,
                    firm_id,
                    user_id,
                    client_id,
                    spec["case_number"],
                    spec["title"],
                    spec["description"],
                    spec["case_type"],
                    spec["court_name"],
                    spec["court_location"],
                    spec["jurisdiction"],
                    spec["judge_name"],
                    spec["status"],
                    spec["priority"],
                    spec["filing_date"],
                    next_h,
                )
                cases_created += 1

                for pt in spec["parties"]:
                    await conn.execute(
                        """
                        INSERT INTO public.case_parties (
                            firm_id, case_id, party_role, full_name,
                            organization_name, advocate_name
                        )
                        VALUES ($1, $2, $3, $4, $5, $6)
                        """,
                        firm_id,
                        case_id,
                        pt["party_role"],
                        pt["full_name"],
                        pt.get("organization_name"),
                        pt.get("advocate_name"),
                    )

                for ev_type, ev_title, ev_desc, ev_at in spec["events"]:
                    await conn.execute(
                        """
                        INSERT INTO public.case_events (
                            firm_id, case_id, created_by, event_type,
                            title, description, event_at, visibility
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, $7, 'firm')
                        """,
                        firm_id,
                        case_id,
                        user_id,
                        ev_type,
                        ev_title,
                        ev_desc,
                        ev_at,
                    )

                first_scheduled_hid = None
                for h in spec["hearings"]:
                    hid = await conn.fetchval(
                        """
                        INSERT INTO public.hearings (
                            firm_id, case_id, created_by, assigned_lawyer_id,
                            title, hearing_type, court_name, courtroom, judge_name,
                            scheduled_at, end_at, status, outcome_summary, next_hearing_at
                        )
                        VALUES ($1, $2, $3, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
                        RETURNING id
                        """,
                        firm_id,
                        case_id,
                        user_id,
                        h["title"],
                        h["hearing_type"],
                        h["court_name"],
                        h.get("courtroom"),
                        h.get("judge_name"),
                        h["scheduled_at"],
                        h.get("end_at"),
                        h["status"],
                        h.get("outcome_summary"),
                        h.get("next_hearing_at"),
                    )
                    if h["status"] == "scheduled" and first_scheduled_hid is None:
                        first_scheduled_hid = hid

                for t_title, t_desc, t_status, t_prio, t_due in spec["tasks"]:
                    await conn.execute(
                        """
                        INSERT INTO public.tasks (
                            firm_id, case_id, hearing_id, created_by, assigned_to,
                            title, description, status, priority, due_at, completed_at, visibility
                        )
                        VALUES ($1, $2, $3, $4, $4, $5, $6, $7, $8, $9, $10, 'firm')
                        """,
                        firm_id,
                        case_id,
                        first_scheduled_hid,
                        user_id,
                        t_title,
                        t_desc,
                        t_status,
                        t_prio,
                        t_due,
                        now if t_status == "done" else None,
                    )

                if "reminder" in spec:
                    rem_title, rem_at = spec["reminder"]
                    await conn.execute(
                        """
                        INSERT INTO public.reminders (
                            firm_id, user_id, case_id, hearing_id, title, remind_at, channel, status
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, 'in_app', 'pending')
                        """,
                        firm_id,
                        user_id,
                        case_id,
                        first_scheduled_hid,
                        rem_title,
                        rem_at,
                    )

                if "document" in spec:
                    doc_spec = spec["document"]
                    pdf_bytes = doc_spec["pdf"]
                    extraction = extract_pdf_text(
                        pdf_bytes, max_size_bytes=settings.document_max_size_bytes
                    )
                    doc_id = uuid4()
                    blob_id = uuid4()
                    storage_path = f"{firm_id}/{case_id}/{doc_id}/{blob_id}.pdf".lower()
                    await storage.upload_bytes(
                        bucket=CASE_DOCUMENTS_BUCKET,
                        path=storage_path,
                        content=pdf_bytes,
                        content_type="application/pdf",
                    )
                    await conn.execute(
                        """
                        INSERT INTO public.case_documents (
                            id, firm_id, case_id, uploaded_by, storage_bucket, storage_path,
                            original_filename, mime_type, file_size_bytes, sha256_checksum,
                            page_count, document_category, processing_status, ocr_used,
                            extracted_text_preview, visibility
                        )
                        VALUES (
                            $1, $2, $3, $4, $5, $6,
                            $7, 'application/pdf', $8, $9,
                            $10, $11, 'ready', false,
                            $12, 'firm'
                        )
                        """,
                        doc_id,
                        firm_id,
                        case_id,
                        user_id,
                        CASE_DOCUMENTS_BUCKET,
                        storage_path,
                        doc_spec["filename"],
                        len(pdf_bytes),
                        extraction.sha256_checksum,
                        extraction.page_count,
                        doc_spec["category"],
                        extraction.preview or None,
                    )
                    for ch in extraction.chunks:
                        await conn.execute(
                            """
                            INSERT INTO public.document_chunks (
                                document_id, firm_id, case_id, chunk_index,
                                page_start, page_end, content, token_count
                            )
                            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                            """,
                            doc_id,
                            firm_id,
                            case_id,
                            ch.chunk_index,
                            ch.page_start,
                            ch.page_end,
                            ch.content,
                            max(1, len(ch.content) // 4),
                        )
                    docs_uploaded += 1

                    if doc_spec.get("analysis") is not None:
                        an = doc_spec["analysis"]
                        an_id = await conn.fetchval(
                            """
                            INSERT INTO public.document_analyses (
                                firm_id, case_id, document_id, created_by, analysis_type,
                                provider, model_name, prompt_version, status, summary, structured_output
                            )
                            VALUES ($1, $2, $3, $4, 'summary', 'gemini', 'gemini-3.5-flash-lite', 'doc_summary_v1', 'completed', $5, $6::jsonb)
                            RETURNING id
                            """,
                            firm_id,
                            case_id,
                            doc_id,
                            user_id,
                            an["summary"],
                            json.dumps(an["structured_output"]),
                        )
                        for etype, eval_txt in an["entities"]:
                            await conn.execute(
                                """
                                INSERT INTO public.extracted_entities (
                                    firm_id, case_id, document_id, analysis_id,
                                    entity_type, entity_value
                                )
                                VALUES ($1, $2, $3, $4, $5, $6)
                                """,
                                firm_id,
                                case_id,
                                doc_id,
                                an_id,
                                etype,
                                eval_txt,
                            )

                if "research" in spec:
                    res_spec = spec["research"]
                    chunk_row = await conn.fetchrow(
                        """
                        SELECT lc.id AS chunk_id, lc.legal_document_id, ld.title,
                               ld.citation_string, lc.section_ref, left(lc.content, 500) AS snippet
                        FROM public.legal_document_chunks lc
                        JOIN public.legal_documents ld ON ld.id = lc.legal_document_id
                        WHERE lc.firm_id IS NULL
                          AND lc.section_ref ILIKE $1
                        LIMIT 1
                        """,
                        f"%{res_spec['citation_match']}%",
                    )
                    sess_id = await conn.fetchval(
                        """
                        INSERT INTO public.legal_research_sessions (
                            firm_id, case_id, owner_user_id, title, query_text,
                            jurisdiction, status, visibility, synthesized_answer
                        )
                        VALUES ($1, $2, $3, $4, $5, 'Pakistan', 'completed', 'firm', $6)
                        RETURNING id
                        """,
                        firm_id,
                        case_id,
                        user_id,
                        res_spec["query"][:120],
                        res_spec["query"],
                        res_spec["answer"],
                    )
                    if chunk_row is not None:
                        rr_id = await conn.fetchval(
                            """
                            INSERT INTO public.legal_research_results (
                                firm_id, session_id, legal_document_id, legal_chunk_id,
                                source_kind, rank_order, retrieval_method, relevance_score,
                                snippet, snapshot_title, snapshot_citation
                            )
                            VALUES ($1, $2, $3, $4, 'legal_corpus', 1, 'hybrid', 0.85, $5, $6, $7)
                            RETURNING id
                            """,
                            firm_id,
                            sess_id,
                            chunk_row["legal_document_id"],
                            chunk_row["chunk_id"],
                            chunk_row["snippet"],
                            chunk_row["title"],
                            chunk_row["citation_string"],
                        )
                        await conn.execute(
                            """
                            INSERT INTO public.citations (
                                firm_id, case_id, session_id, research_result_id,
                                legal_document_id, legal_chunk_id,
                                citation_text, quoted_excerpt, pinpoint_ref,
                                verification_status, verified_by, verified_at, created_by
                            )
                            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'verified', $10, now(), $10)
                            """,
                            firm_id,
                            case_id,
                            sess_id,
                            rr_id,
                            chunk_row["legal_document_id"],
                            chunk_row["chunk_id"],
                            chunk_row["citation_string"] or chunk_row["title"],
                            chunk_row["snippet"][:300],
                            chunk_row["section_ref"],
                            user_id,
                        )

            total_cases = await conn.fetchval(
                "SELECT count(*) FROM public.cases WHERE firm_id = $1", firm_id
            )
            print(
                f"Demo seed complete for {email} (firm_id={firm_id}): "
                f"cases_added={cases_created}, sample_pdfs_uploaded={docs_uploaded}, total_firm_cases={total_cases}."
            )
            if created_password is not None:
                print(f"Created Auth account email={email} (password set via CLI/generated).")
    finally:
        await db.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed 5 realistic fictional Pakistani legal cases for demo.")
    parser.add_argument("--email", required=True, help="Target Supabase Auth user email.")
    parser.add_argument("--full-name", default="Adv. Salman Qureshi", help="Advocate display name if bootstrapping.")
    parser.add_argument("--create-user", action="store_true", help="Create the Auth user if missing.")
    parser.add_argument("--password", default=None, help="Password when creating a new user (or prompt if omitted with --prompt-password).")
    parser.add_argument("--prompt-password", action="store_true", help="Securely prompt for password instead of CLI argument.")
    parser.add_argument("--reset-demo-cases", action="store_true", help="Delete and re-seed the 5 demo cases.")
    args = parser.parse_args()

    pw = args.password
    if args.prompt_password and pw is None:
        pw = getpass.getpass("Password for demo Auth account: ")

    asyncio.run(
        seed_demo(
            email=args.email,
            full_name=args.full_name,
            create_user=args.create_user,
            password=pw,
            reset_demo_cases=args.reset_demo_cases,
        )
    )


if __name__ == "__main__":
    main()
