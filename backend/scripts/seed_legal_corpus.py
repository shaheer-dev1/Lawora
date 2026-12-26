"""Idempotent seed & embedding backfill script for CaseDiary AI's Pakistani Legal Corpus.

IMPORTANT HONESTY NOTE:
- Global entries (`firm_id IS NULL`) are concise, factual reference summaries
  of core Pakistani constitutional provisions, Acts, procedural Rules, and
  widely cited reported Superior Court principles for academic/research use.
- They are NOT full Gazette/law-report reproductions. Users should import
  official gazette/judgment PDFs into the library when full verbatim text is
  required, and always verify citations against the official Pakistan Code,
  Gazette of Pakistan, or official law reports.
- Safe to re-run: preserves existing chunk indices, inserts only missing docs/
  chunks, and backfills Gemini 768-dim embeddings where `embedding IS NULL`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.config.settings import Settings
from app.database.connection import DatabaseManager
from app.services.embedding_service import GeminiEmbeddingClient, format_pgvector

_DISCLAIMER = (
    "Curated Pakistani legal reference summary for academic/research assistance. "
    "Always verify exact statutory wording and reported judgments against the official "
    "Pakistan Code / Gazette of Pakistan / official law reports."
)

CORPUS: list[dict] = [
    # -------------------------------------------------------------------------
    # 1. Contract Act, 1872
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_CONTRACT_ACT_1872",
        "title": "The Contract Act, 1872 (Pakistan)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "contract-act-1872-breach",
                "citation_string": "Contract Act, 1872 (Sections 39, 55, 73, 74)",
                "title": "Breach of Contract, Performance & Compensation Provisions",
                "chunks": [
                    (
                        "Section 73",
                        "Compensation for loss or damage caused by breach of contract",
                        "Under Section 73 of the Contract Act, 1872, when a contract has been broken, the party who suffers by such breach is entitled to receive from the party who has broken the contract compensation for any loss or damage caused thereby which naturally arose in the usual course of things from such breach, or which the parties knew when they made the contract to be likely to result from the breach. Compensation is not given for any remote and indirect loss or damage sustained by reason of the breach.",
                    ),
                    (
                        "Section 74",
                        "Compensation for breach where penalty or liquidated damages stipulated",
                        "Under Section 74 of the Contract Act, 1872, when a contract has been broken and a sum is named in the contract as the amount to be paid in case of such breach, or if the contract contains any other stipulation by way of penalty, the party complaining of the breach is entitled (whether or not actual damage or loss is proved) to receive reasonable compensation not exceeding the amount so named or the penalty stipulated for.",
                    ),
                    (
                        "Section 39",
                        "Effect of refusal of party to perform promise wholly",
                        "Under Section 39 of the Contract Act, 1872, when a party to a contract has refused to perform, or disabled himself from performing, his promise in its entirety, the promisee may put an end to the contract, unless he has signified by words or conduct his acquiescence in its continuance.",
                    ),
                    (
                        "Section 55",
                        "Effect of failure to perform at fixed time when time is essential",
                        "Under Section 55 of the Contract Act, 1872, when a party promises to do a certain thing at or before a specified time and fails to do so, the contract becomes voidable at the option of the promisee if the intention of the parties was that time should be of the essence of the contract. If time was not essential, the contract is not voidable, but the promisee is entitled to compensation for any loss occasioned by the failure.",
                    ),
                ],
            },
            {
                "external_id": "contract-act-1872-validity-consent",
                "citation_string": "Contract Act, 1872 (Sections 10, 14, 17, 19, 23)",
                "title": "Valid Contracts, Free Consent, Fraud & Lawful Consideration",
                "chunks": [
                    (
                        "Section 10",
                        "What agreements are contracts",
                        "Under Section 10 of the Contract Act, 1872, all agreements are contracts if they are made by the free consent of parties competent to contract, for a lawful consideration and with a lawful object, and are not hereby expressly declared to be void.",
                    ),
                    (
                        "Section 14 & Section 17",
                        "Free consent and Fraud",
                        "Under Section 14, consent is free when it is not caused by coercion, undue influence, fraud, misrepresentation, or mistake. Section 17 defines fraud to include active concealment of a fact, a promise made without any intention of performing it, or any act fitted to deceive committed by a party to a contract with intent to deceive or induce another party to enter into the contract.",
                    ),
                    (
                        "Section 19 & Section 23",
                        "Voidability of agreements without free consent and unlawful consideration",
                        "Under Section 19 of the Contract Act, 1872, when consent to an agreement is caused by coercion, fraud, or misrepresentation, the agreement is a contract voidable at the option of the party whose consent was so caused. Under Section 23, an agreement whose consideration or object is forbidden by law, fraudulent, or opposed to public policy is unlawful and void.",
                    ),
                ],
            },
        ],
    },
    # -------------------------------------------------------------------------
    # 2. Constitution of Pakistan, 1973
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_CONSTITUTION_1973",
        "title": "Constitution of the Islamic Republic of Pakistan, 1973",
        "jurisdiction": "Pakistan",
        "authority_level": "constitutional",
        "source_type": "constitution",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "pk-const-fundamental-writs",
                "citation_string": "Constitution of Pakistan, 1973 (Articles 10-A, 184(3), 185, 199)",
                "title": "Writ Jurisdiction, Fair Trial & Appellate Provisions",
                "chunks": [
                    (
                        "Article 199",
                        "Jurisdiction of High Court (Constitutional Writ Jurisdiction)",
                        "Under Article 199 of the Constitution of Pakistan, 1973, a High Court may, on the application of an aggrieved party and subject to the Constitution, if satisfied that no other adequate remedy is provided by law, issue writs directing a person performing functions in connection with affairs of the Federation, a Province, or a local authority to refrain from doing anything not permitted by law or to do what they are required by law to do, or declaring an act done without lawful authority to be of no legal effect.",
                    ),
                    (
                        "Article 10-A",
                        "Right to fair trial and due process",
                        "Under Article 10-A of the Constitution of Pakistan, 1973, for the determination of his civil rights and obligations or in any criminal charge against him, a person shall be entitled to a fair trial and due process.",
                    ),
                    (
                        "Article 184(3)",
                        "Original jurisdiction of Supreme Court on public importance",
                        "Under Article 184(3) of the Constitution of Pakistan, 1973, the Supreme Court may make an order if it considers that a question of public importance with reference to the enforcement of any of the Fundamental Rights conferred by Chapter 1 of Part II is involved.",
                    ),
                    (
                        "Article 185",
                        "Appellate jurisdiction of Supreme Court",
                        "Article 185 governs appeals to the Supreme Court from judgments, decrees, final orders, or sentences of a High Court, both as of right in specified categories and by leave of the Supreme Court.",
                    ),
                ],
            },
            {
                "external_id": "pk-const-core-rights",
                "citation_string": "Constitution of Pakistan, 1973 (Articles 4, 9, 14, 24, 25)",
                "title": "Due Process, Dignity, Property & Equality Guarantees",
                "chunks": [
                    (
                        "Article 4",
                        "Right of individuals to be dealt with in accordance with law",
                        "Under Article 4 of the Constitution of Pakistan, 1973, to enjoy the protection of law and to be treated in accordance with law is the inalienable right of every citizen, wherever he may be, and of every other person for the time being within Pakistan. No action detrimental to life, liberty, body, reputation, or property of any person shall be taken except in accordance with law.",
                    ),
                    (
                        "Article 9 & Article 14",
                        "Security of person and inviolability of dignity",
                        "Under Article 9, no person shall be deprived of life or liberty save in accordance with law. Under Article 14, the dignity of man and, subject to law, the privacy of home, shall be inviolable, and no person shall be subjected to torture for the purpose of extracting evidence.",
                    ),
                    (
                        "Article 24 & Article 25",
                        "Protection of property rights and equality of citizens",
                        "Under Article 24, no person shall be compulsorily deprived of his property save in accordance with law and on public purpose with compensation where required. Under Article 25, all citizens are equal before law and are entitled to equal protection of law, with reasonable classification permitted subject to constitutional standards.",
                    ),
                ],
            },
        ],
    },
    # -------------------------------------------------------------------------
    # 3. Specific Relief Act, 1877
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_SPECIFIC_RELIEF_1877",
        "title": "The Specific Relief Act, 1877 (Pakistan)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "sra-1877-remedies",
                "citation_string": "Specific Relief Act, 1877 (Sections 12, 42, 54)",
                "title": "Specific Performance, Declaratory Decrees & Injunctions",
                "chunks": [
                    (
                        "Section 12",
                        "Cases in which specific performance is enforceable",
                        "Under Section 12 of the Specific Relief Act, 1877, specific performance of a contract may be enforced at the discretion of the Court, including where there exists no standard for ascertaining actual damage caused by non-performance or where pecuniary compensation would not afford adequate relief for breach of contract.",
                    ),
                    (
                        "Section 42",
                        "Discretion of Court as to declaration of status or right",
                        "Under Section 42 of the Specific Relief Act, 1877, any person entitled to any legal character or to any right as to any property may institute a suit against any person denying or interested to deny his title to such character or right, seeking a declaratory decree.",
                    ),
                    (
                        "Section 54",
                        "Perpetual injunctions when granted",
                        "Under Section 54 of the Specific Relief Act, 1877, a perpetual injunction may be granted to prevent the breach of an obligation existing in favour of the applicant, whether expressly or by implication, including when compensation in money would not afford adequate relief or where injunction is necessary to prevent multiplicity of judicial proceedings.",
                    ),
                ],
            },
            {
                "external_id": "sra-1877-possession-cancellation",
                "citation_string": "Specific Relief Act, 1877 (Sections 9, 39, 55)",
                "title": "Dispossession Recovery, Cancellation of Instruments & Mandatory Injunctions",
                "chunks": [
                    (
                        "Section 9",
                        "Suit by person dispossessed of immovable property",
                        "Under Section 9 of the Specific Relief Act, 1877, if any person is dispossessed without his consent of immovable property otherwise than in due course of law, he may, by suit instituted within six months from the date of dispossession, recover possession thereof, notwithstanding any other title that may be set up in such suit.",
                    ),
                    (
                        "Section 39",
                        "When cancellation of written instruments may be ordered",
                        "Under Section 39 of the Specific Relief Act, 1877, any person against whom a written instrument is void or voidable, and who has reasonable apprehension that such instrument, if left outstanding, may cause him serious injury, may sue to have it adjudged void or voidable, and the Court may, in its discretion, so adjudge it and order it to be delivered up and cancelled.",
                    ),
                    (
                        "Section 55",
                        "Mandatory injunctions",
                        "Under Section 55 of the Specific Relief Act, 1877, when, to prevent the breach of an obligation, it is necessary to compel the performance of certain acts which the Court is capable of enforcing, the Court may in its discretion grant an injunction to prevent the breach complained of and also to compel performance of the requisite acts.",
                    ),
                ],
            },
        ],
    },
    # -------------------------------------------------------------------------
    # 4. Code of Civil Procedure, 1908
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_CPC_1908",
        "title": "Code of Civil Procedure, 1908 (Pakistan)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "cpc-1908-key-provisions",
                "citation_string": "CPC, 1908 (Section 11, Order VII Rule 11, Order XXXIX Rules 1-2)",
                "title": "Res Judicata, Rejection of Plaint & Temporary Injunctions",
                "chunks": [
                    (
                        "Section 11",
                        "Res judicata",
                        "Under Section 11 of the Code of Civil Procedure, 1908, no Court shall try any suit or issue in which the matter directly and substantially in issue has been directly and substantially in issue in a former suit between the same parties litigating under the same title in a competent Court and has been heard and finally decided.",
                    ),
                    (
                        "Order VII Rule 11",
                        "Rejection of plaint",
                        "Under Order VII Rule 11 CPC, a plaint shall be rejected where it does not disclose a cause of action, where the relief claimed is undervalued and not corrected, where it is insufficiently stamped and not remedied, or where the suit appears from the statement in the plaint to be barred by any law (such as limitation).",
                    ),
                    (
                        "Order XXXIX Rules 1 & 2",
                        "Temporary injunctions",
                        "Under Order XXXIX Rules 1 and 2 CPC, a Court may grant a temporary injunction to restrain threatened injury, alienation, or breach of contract during the pendency of a suit, typically assessed against the principles of prima facie case, balance of convenience, and irreparable loss.",
                    ),
                ],
            },
            {
                "external_id": "cpc-1908-jurisdiction-fraud-summary",
                "citation_string": "CPC, 1908 (Sections 9, 12(2), 151 & Order XXXVII)",
                "title": "Civil Jurisdiction, Challenging Fraudulent Decrees & Summary Suits",
                "chunks": [
                    (
                        "Section 12(2)",
                        "Challenging validity of judgment, decree or order on fraud or misrepresentation",
                        "Under Section 12(2) of the Code of Civil Procedure, 1908 (inserted in Pakistan), where a person challenges the validity of a judgment, decree, or order on the plea of fraud, misrepresentation, or want of jurisdiction, he shall seek his remedy by making an application to the Court which passed the final judgment, decree, or order, and not by a separate suit.",
                    ),
                    (
                        "Section 9 & Section 151",
                        "Jurisdiction of civil courts and inherent powers",
                        "Under Section 9 CPC, Civil Courts have jurisdiction to try all suits of a civil nature except those whose cognizance is either expressly or impliedly barred. Section 151 preserves the inherent power of the Court to make such orders as may be necessary for the ends of justice or to prevent abuse of the process of the Court.",
                    ),
                    (
                        "Order XXXVII Rules 1-3",
                        "Summary procedure on negotiable instruments",
                        "Order XXXVII CPC prescribes summary suit procedure in specified Courts upon bills of exchange, hundies, and promissory notes (cheques under Negotiable Instruments law). The defendant cannot defend the suit unless granted leave to defend upon showing a plausible defence or triable issue.",
                    ),
                ],
            },
        ],
    },
    # -------------------------------------------------------------------------
    # 5. Limitation Act, 1908
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_LIMITATION_ACT_1908",
        "title": "The Limitation Act, 1908 (Pakistan)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "limitation-1908-core",
                "citation_string": "Limitation Act, 1908 (Sections 3, 5)",
                "title": "Bar of Limitation & Condonation of Delay",
                "chunks": [
                    (
                        "Section 3",
                        "Dismissal of suits instituted after period of limitation",
                        "Under Section 3 of the Limitation Act, 1908, subject to provisions contained in Sections 4 to 25, every suit instituted, appeal preferred, and application made after the prescribed period of limitation shall be dismissed, although limitation has not been set up as a defence.",
                    ),
                    (
                        "Section 5",
                        "Extension of period in certain cases (sufficient cause)",
                        "Under Section 5 of the Limitation Act, 1908, any appeal or application for revision, review, or leave to appeal may be admitted after the prescribed period if the appellant or applicant satisfies the Court that he had sufficient cause for not preferring the appeal or making the application within such period.",
                    ),
                ],
            },
            {
                "external_id": "limitation-1908-exclusion-fraud",
                "citation_string": "Limitation Act, 1908 (Sections 14, 18, 19)",
                "title": "Exclusion of Wrong-Forum Time, Concealed Fraud & Acknowledgment",
                "chunks": [
                    (
                        "Section 14",
                        "Exclusion of time of proceeding bona fide in Court without jurisdiction",
                        "Under Section 14 of the Limitation Act, 1908, in computing the period of limitation for any suit or application, the time during which the plaintiff has been prosecuting with due diligence another civil proceeding founded upon the same cause of action in good faith in a Court lacking jurisdiction may be excluded.",
                    ),
                    (
                        "Section 18 & Section 19",
                        "Effect of fraud and acknowledgment in writing",
                        "Under Section 18 of the Limitation Act, 1908, where a person having a right to institute a suit has by means of fraud been kept from the knowledge of such right or title, time runs from when the fraud first became known to the injured party. Under Section 19, a signed acknowledgment in writing before expiration of the prescribed period triggers a fresh period of limitation.",
                    ),
                ],
            },
        ],
    },
    # -------------------------------------------------------------------------
    # 6. Qanun-e-Shahadat Order, 1984 (Pakistan Evidence Law)
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_QSO_1984",
        "title": "Qanun-e-Shahadat Order, 1984 (Pakistan)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "qso-1984-attestation-evidence",
                "citation_string": "Qanun-e-Shahadat Order, 1984 (Articles 17, 73, 79, 114, 117, 164)",
                "title": "Attestation of Documents, Primary Evidence, Estoppel & Modern Devices",
                "chunks": [
                    (
                        "Article 17 & Article 79",
                        "Competence of witnesses and proof of attested documents",
                        "Article 17(2)(a) of the Qanun-e-Shahadat Order, 1984 requires documents pertaining to financial or future obligations reduced into writing to be attested by two men, or one man and two women, so that one may remind the other if necessary. Under Article 79, a document required by law to be attested shall not be used as evidence until two attesting witnesses at least have been called to prove its execution, if alive and subject to the Court's process.",
                    ),
                    (
                        "Article 73 & Article 74",
                        "Primary and secondary evidence of documents",
                        "Under Article 73 of QSO 1984, primary evidence means the document itself produced for the inspection of the Court. Secondary evidence under Article 74 (such as certified copies or mechanical reproductions) may only be given when a statutory foundation under Article 76 is established (e.g., original lost, destroyed, or in adverse party's possession despite notice).",
                    ),
                    (
                        "Article 114 & Article 117",
                        "Estoppel and burden of proof",
                        "Under Article 114 of QSO 1984, when one person has by declaration, act, or omission intentionally caused another to believe a thing to be true and act upon such belief, neither he nor his representative shall be allowed in any suit or proceeding to deny the truth of that thing (estoppel). Under Article 117, whoever desires any Court to give judgment as to any legal right or liability dependent on the existence of facts must prove that those facts exist.",
                    ),
                    (
                        "Article 164",
                        "Evidence available because of modern devices",
                        "Under Article 164 of QSO 1984, the Court may allow to be produced any evidence that may have become available because of modern devices or techniques (including CCTV footage, audio/video recordings, digital communications, or electronic records), subject to strict proof of authenticity, origin, and non-tampering.",
                    ),
                ],
            }
        ],
    },
    # -------------------------------------------------------------------------
    # 7. Code of Criminal Procedure, 1898 (Pakistan)
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_CRPC_1898",
        "title": "Code of Criminal Procedure, 1898 (Pakistan)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "crpc-1898-fir-bail-quashment",
                "citation_string": "CrPC, 1898 (Sections 22-A, 154, 491, 497, 498, 561-A)",
                "title": "FIR Registration, Ex-Officio Justice of Peace, Bail & Inherent Powers",
                "chunks": [
                    (
                        "Section 154 & Section 22-A(6)",
                        "Recording of FIR and Ex-Officio Justice of Peace directions",
                        "Under Section 154 CrPC, every information relating to the commission of a cognizable offence given orally or in writing to an officer in charge of a police station must be reduced to writing and entered in the prescribed book (FIR). Under Section 22-A(6) CrPC, a Sessions Judge or Additional Sessions Judge acting as Ex-Officio Justice of Peace may issue appropriate directions to police authorities regarding complaints of non-registration of a criminal case, transfer of investigation, or neglect/excess by police.",
                    ),
                    (
                        "Section 497",
                        "When bail may be taken in case of non-bailable offence (post-arrest bail)",
                        "Under Section 497(1) CrPC, bail is ordinarily withheld where there appear reasonable grounds for believing that an accused is guilty of an offence punishable with death, imprisonment for life, or imprisonment for ten years (prohibitory clause), subject to provisos including delay, women, minors, and sick/infirm persons. Under Section 497(2), where there are no reasonable grounds for believing the accused has committed a non-bailable offence but there are sufficient grounds for further inquiry into his guilt, the accused shall be released on bail.",
                    ),
                    (
                        "Section 498",
                        "Power to direct admission to bail (pre-arrest bail)",
                        "Under Section 498 CrPC, the High Court or Court of Session may in any case direct that any person be admitted to bail (including pre-arrest / protective bail). Under settled Pakistani jurisprudence, extraordinary concession of pre-arrest bail requires showing mala fide, ulterior motive, or unjustified humiliation on the part of complainant or police.",
                    ),
                    (
                        "Section 491 & Section 561-A",
                        "Habeas corpus directions and High Court inherent jurisdiction",
                        "Under Section 491 CrPC, a High Court may direct that a person illegally or improperly detained in public or private custody be brought before the Court to be dealt with according to law (habeas corpus). Under Section 561-A CrPC, the High Court retains inherent power to make such orders as may be necessary to give effect to any order under the Code, prevent abuse of the process of any Court, or otherwise secure the ends of justice (including FIR/proceedings quashment in exceptional cases).",
                    ),
                ],
            }
        ],
    },
    # -------------------------------------------------------------------------
    # 8. Pakistan Penal Code, 1860
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_PPC_1860",
        "title": "Pakistan Penal Code, 1860 (XLV of 1860)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "ppc-1860-cheque-trust-fraud",
                "citation_string": "PPC, 1860 (Sections 34, 405, 406, 420, 468, 489-F)",
                "title": "Criminal Breach of Trust, Cheating, Forgery & Dishonoured Cheques",
                "chunks": [
                    (
                        "Section 489-F",
                        "Dishonestly issuing a cheque",
                        "Under Section 489-F of the Pakistan Penal Code, whoever dishonestly issues a cheque towards repayment of a loan or fulfilment of an obligation which is dishonoured on presentation shall be punishable with imprisonment which may extend to three years, or with fine, or with both, unless he establishes that he had made arrangements with his bank to ensure honouring of the cheque and the bank was at fault.",
                    ),
                    (
                        "Section 405 & Section 406",
                        "Criminal breach of trust",
                        "Under Section 405 PPC, whoever, being in any manner entrusted with property or with any dominion over property, dishonestly misappropriates or converts to his own use that property in violation of any legal direction or contract commits criminal breach of trust, punishable under Section 406 PPC.",
                    ),
                    (
                        "Section 420 & Section 468",
                        "Cheating and dishonestly inducing delivery of property; forgery for cheating",
                        "Under Section 420 PPC, whoever cheats and thereby dishonestly induces the person deceived to deliver any property or alter/destroy a valuable security commits an aggravated cheating offence. Under Section 468 PPC, whoever commits forgery intending that the forged document shall be used for the purpose of cheating is punishable with imprisonment up to seven years and fine.",
                    ),
                ],
            }
        ],
    },
    # -------------------------------------------------------------------------
    # 9. Negotiable Instruments Act, 1881 & Arbitration Act, 1940
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_COMMERCIAL_LAWS",
        "title": "Commercial Laws: Negotiable Instruments Act, 1881 & Arbitration Act, 1940",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "ni-1881-arbitration-1940",
                "citation_string": "Negotiable Instruments Act, 1881 (S. 6, 118); Arbitration Act, 1940 (S. 20, 30, 34)",
                "title": "Cheques, Presumption of Consideration & Commercial Arbitration Remedies",
                "chunks": [
                    (
                        "NI Act Sections 6 & 118",
                        "Cheques and presumptions as to negotiable instruments",
                        "Under Section 6 of the Negotiable Instruments Act, 1881, a cheque is a bill of exchange drawn on a specified banker and not expressed to be payable otherwise than on demand. Under Section 118, until the contrary is proved, presumptions apply that every negotiable instrument was made or drawn for consideration, and bears the date shown on it.",
                    ),
                    (
                        "Arbitration Act Section 20 & Section 34",
                        "Enforcing arbitration agreements and staying civil suits",
                        "Under Section 34 of the Arbitration Act, 1940, where any party to an arbitration agreement commences any legal proceedings in respect of any matter agreed to be referred, another party may, before filing a written statement or taking any other steps in the proceedings, apply to the Court to stay the proceedings in favour of arbitration. Section 20 permits applying to file an arbitration agreement in Court for reference to an arbitrator.",
                    ),
                    (
                        "Arbitration Act Section 30",
                        "Grounds for setting aside arbitral award",
                        "Under Section 30 of the Arbitration Act, 1940, an arbitral award shall not be set aside except on specified grounds: (a) that an arbitrator or umpire has misconducted himself or the proceedings; (b) that an award has been made after the issue of an order by the Court superseding the arbitration; or (c) that an award has been improperly procured or is otherwise invalid.",
                    ),
                ],
            }
        ],
    },
    # -------------------------------------------------------------------------
    # 10. Family Laws (West Pakistan Family Courts Act, 1964 & MFLO, 1961)
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_FAMILY_LAWS",
        "title": "West Pakistan Family Courts Act, 1964 & Muslim Family Laws Ordinance, 1961",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "pk-family-courts-mflo",
                "citation_string": "Family Courts Act, 1964 (S. 5, 10); MFLO, 1961 (S. 7, 9)",
                "title": "Family Court Jurisdiction, Khula, Talaq Notice Procedure & Maintenance",
                "chunks": [
                    (
                        "Family Courts Act Section 5 & Section 10",
                        "Exclusive jurisdiction of Family Courts, pre-trial reconciliation and Khula",
                        "Under Section 5 and the Schedule of the Family Courts Act, 1964, Family Courts have exclusive jurisdiction to entertain suits relating to dissolution of marriage (including Khula), dower (Haq Mehr), maintenance, restitution of conjugal rights, custody of children, and guardianship. Under Section 10, pre-trial reconciliation is mandatory; if reconciliation fails in a suit for dissolution on the basis of Khula, the Court passes a decree for dissolution on restoration of stipulated dower consideration in accordance with law.",
                    ),
                    (
                        "MFLO 1961 Section 7 & Section 9",
                        "Talaq notice procedure, 90-day reconciliation and maintenance",
                        "Under Section 7 of the Muslim Family Laws Ordinance, 1961, any man who wishes to divorce his wife shall, as soon as may be after pronouncement of Talaq, give written notice to the Chairman of the Union/Arbitration Council and supply a copy to the wife; Talaq does not take legal effect until expiry of ninety days from receipt of notice (or delivery of child if pregnant), during which an Arbitration Council is constituted to explore reconciliation. Under Section 9, if a husband fails to maintain his wife adequately, she may apply to the Arbitration Council or seek relief before the Family Court.",
                    ),
                ],
            }
        ],
    },
    # -------------------------------------------------------------------------
    # 11. Prevention of Electronic Crimes Act, 2016 (PECA)
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_PECA_2016",
        "title": "Prevention of Electronic Crimes Act, 2016 (PECA)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "statute",
        "base_url": "https://pakistancode.gov.pk/",
        "documents": [
            {
                "external_id": "peca-2016-core-offences",
                "citation_string": "PECA, 2016 (Sections 3, 4, 20, 24, 31)",
                "title": "Unauthorized Access, Online Dignity Offences, Cyber Stalking & Warrants",
                "chunks": [
                    (
                        "PECA Sections 3 & 4",
                        "Unauthorized access and copying or transmission of data",
                        "Under Section 3 of the Prevention of Electronic Crimes Act, 2016 (PECA), whoever with dishonest intention gains unauthorized access to any information system or data commits an offence. Under Section 4, dishonestly and without authorization copying or otherwise transmitting any data carries enhanced punishment.",
                    ),
                    (
                        "PECA Section 20 & Section 24",
                        "Offences against dignity of natural person and cyber stalking",
                        "Under Section 20 PECA, intentionally and publicly exhibiting, displaying, or transmitting false information knowing it to be false that intimidates or harms the reputation or privacy of a natural person is an offence (subject to amendments and judicial safeguards). Section 24 criminalizes cyber stalking, including persistent unconsented digital contact, monitoring, or non-consensual sharing of personal images/videos to harass or intimidate.",
                    ),
                ],
            }
        ],
    },
    # -------------------------------------------------------------------------
    # 12. Court Rules & Rent Regulation (Supreme Court Rules, 1980 & Rent Laws)
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_COURT_RULES_REGS",
        "title": "Pakistan Court Rules & Rent Regulations (SC Rules 1980 & PRPA 2009)",
        "jurisdiction": "Pakistan",
        "authority_level": "statutory",
        "source_type": "regulation",
        "base_url": "https://www.supremecourt.gov.pk/",
        "documents": [
            {
                "external_id": "sc-rules-1980-rent-2009",
                "citation_string": "Supreme Court Rules, 1980 (Orders XIII, XXVI); Punjab Rented Premises Act, 2009 (S. 15, 22)",
                "title": "Supreme Court Leave/Review Rules & Rent Tribunal Eviction Procedure",
                "chunks": [
                    (
                        "Supreme Court Rules Order XIII & Order XXVI",
                        "Petitions for Leave to Appeal and Review Petitions",
                        "Under Order XIII of the Supreme Court Rules, 1980, civil petitions for leave to appeal against High Court judgments must ordinarily be filed within 60 days accompanied by certified copies of impugned judgments/decrees and relevant pleadings. Under Order XXVI, a review petition before the Supreme Court must be filed within 30 days and lies on grounds analogous to Order XLVII Rule 1 CPC (discovery of new important matter or error apparent on the face of the record), not as a rehearing of the original appeal.",
                    ),
                    (
                        "PRPA 2009 Sections 15 & 22",
                        "Grounds for eviction of tenant and leave to contest",
                        "Under Section 15 of the Punjab Rented Premises Act, 2009, a landlord may seek eviction of a tenant before the Rent Tribunal on statutory grounds including expiry of tenancy period, wilful default in payment of rent, material breach of tenancy agreement, subletting without consent, or personal bona fide need (where applicable). Under Section 22, the respondent-tenant must apply for leave to contest within the statutory window (10 days of first appearance/service) disclosing plausible grounds, failing which eviction may follow.",
                    ),
                ],
            }
        ],
    },
    # -------------------------------------------------------------------------
    # 13. Verified Landmark Superior Court Judgments (Case Law)
    # -------------------------------------------------------------------------
    {
        "source_code": "PK_SUPREME_COURT_PRECEDENTS",
        "title": "Selected Landmark Judgments of Superior Courts of Pakistan",
        "jurisdiction": "Pakistan",
        "authority_level": "appellate",
        "source_type": "case_law",
        "base_url": "https://www.supremecourt.gov.pk/",
        "documents": [
            {
                "external_id": "pld-1995-sc-34-tariq-bashir",
                "citation_string": "PLD 1995 SC 34",
                "title": "Tariq Bashir and others v. The State (Principles of Bail under S. 497 CrPC)",
                "court_name": "Supreme Court of Pakistan",
                "decision_date": "1994-10-05",
                "chunks": [
                    (
                        "PLD 1995 SC 34 — Rule vs Exception",
                        "Bail as a rule in offences outside the prohibitory clause of S. 497(1) CrPC",
                        "In Tariq Bashir v. The State (PLD 1995 SC 34), the Supreme Court of Pakistan authoritatively held that in non-bailable offences not falling within the prohibitory clause of Section 497(1) CrPC (i.e., offences carrying less than 10 years' imprisonment), grant of bail is a rule and refusal is an exception. Bail in such cases may only be refused in extraordinary circumstances, such as: (a) likelihood of abscondence, (b) reasonable apprehension of tampering with prosecution evidence or witnesses, (c) danger of repetition of the offence, or (d) previous conviction record.",
                    )
                ],
            },
            {
                "external_id": "pld-2016-sc-581-younas-abbas",
                "citation_string": "PLD 2016 SC 581",
                "title": "Younas Abbas and others v. Additional Sessions Judge, Chakwal (S. 22-A(6) CrPC)",
                "court_name": "Supreme Court of Pakistan",
                "decision_date": "2016-05-12",
                "chunks": [
                    (
                        "PLD 2016 SC 581 — Section 22-A(6) CrPC",
                        "Quasi-judicial nature of Ex-Officio Justice of Peace powers & exhaustion of remedies",
                        "In Younas Abbas v. Additional Sessions Judge, Chakwal (PLD 2016 SC 581), a larger bench of the Supreme Court of Pakistan upheld the constitutional validity of Section 22-A(6) CrPC and clarified that functions performed by an Ex-Officio Justice of Peace under Section 22-A(6) are quasi-judicial rather than purely mechanical. Before approaching the Justice of Peace for registration of an FIR, an aggrieved person should first approach the concerned SHO under Section 154 CrPC and, upon refusal, higher police officers (such as DPO/SP), and the Justice of Peace must verify whether a cognizable offence is disclosed.",
                    )
                ],
            },
            {
                "external_id": "pld-2018-sc-595-sughra-bibi",
                "citation_string": "PLD 2018 SC 595",
                "title": "Mst. Sughra Bibi v. The State (Prohibition of Second FIR under S. 154 CrPC)",
                "court_name": "Supreme Court of Pakistan",
                "decision_date": "2018-08-23",
                "chunks": [
                    (
                        "PLD 2018 SC 595 — Single FIR Rule",
                        "No second FIR for the same occurrence; cross-versions under S. 161 CrPC",
                        "In Mst. Sughra Bibi v. The State (PLD 2018 SC 595), a 7-member bench of the Supreme Court of Pakistan held that under Section 154 CrPC only one FIR can be registered in respect of a single occurrence/incident, and no second or subsequent FIR can be recorded for a competing or cross version of the same incident. Any alternative version or newly disclosed facts must be recorded by the Investigating Officer under Section 161 CrPC during the single investigation and placed before the Court under Section 173 CrPC. The Court also emphasized that mere registration of an FIR does not mandate immediate arrest without sufficient incriminating material.",
                    )
                ],
            },
            {
                "external_id": "pld-1996-sc-324-al-jehad",
                "citation_string": "PLD 1996 SC 324",
                "title": "Al-Jehad Trust v. Federation of Pakistan (Judges' Case & Judicial Independence)",
                "court_name": "Supreme Court of Pakistan",
                "decision_date": "1996-03-20",
                "chunks": [
                    (
                        "PLD 1996 SC 324 — Judicial Independence",
                        "Meaningful consultation and judicial primacy under Constitutional appointment clauses",
                        "In Al-Jehad Trust v. Federation of Pakistan (PLD 1996 SC 324), the Supreme Court of Pakistan held that the independence of the judiciary is a foundational constitutional principle linked directly to judicial appointments. Constitutional consultation with the Chief Justice of Pakistan and High Court Chief Justices must be effective, meaningful, purposive, and consensus-oriented, and permanent vacancies should not be indefinitely left to acting appointments.",
                    )
                ],
            },
            {
                "external_id": "pld-2008-sc-650-order7-rule11",
                "citation_string": "PLD 2008 SC 650 / 1994 SCMR 826 / PLD 2017 SC 1",
                "title": "CPC Order VII Rule 11 Precedents (Plaint Four-Corners Rule & No Piecemeal Rejection)",
                "court_name": "Supreme Court of Pakistan",
                "chunks": [
                    (
                        "PLD 2008 SC 650 & 1994 SCMR 826",
                        "Four-corners examination of plaint under Order VII Rule 11 CPC",
                        "As affirmed by the Supreme Court of Pakistan in Jewan v. Federation of Pakistan (1994 SCMR 826), Saleem Malik v. Pakistan Cricket Board (PLD 2008 SC 650), and Al Meezan Investment Management Ltd. v. WAPDA First Sukuk (PLD 2017 SC 1), while deciding an application for rejection of plaint under Order VII Rule 11 CPC, the Court must restrict itself to the averments inside the four corners of the plaint (presuming them true) without relying on disputed defence pleas or written statements, cannot reject a plaint in piecemeal if any cause of action survives, and must distinguish a legally barred plaint from factual disputes requiring evidence.",
                    )
                ],
            },
        ],
    },
]


async def seed(*, embed: bool = True) -> None:
    from datetime import date

    settings = Settings()
    db = DatabaseManager(settings=settings)
    await db.connect()
    embed_client = GeminiEmbeddingClient(settings)
    try:
        async with db.system_transaction() as conn:
            sources_added = 0
            docs_added = 0
            chunks_added = 0

            for src in CORPUS:
                src_id = await conn.fetchval(
                    "SELECT id FROM public.legal_sources WHERE firm_id IS NULL AND source_code = $1",
                    src["source_code"],
                )
                if src_id is None:
                    src_id = await conn.fetchval(
                        """
                        INSERT INTO public.legal_sources (
                            firm_id, source_code, title, jurisdiction,
                            authority_level, source_type, base_url, is_active
                        )
                        VALUES (NULL, $1, $2, $3, $4, $5, $6, true)
                        RETURNING id
                        """,
                        src["source_code"],
                        src["title"],
                        src["jurisdiction"],
                        src["authority_level"],
                        src["source_type"],
                        src["base_url"],
                    )
                    sources_added += 1

                for doc in src["documents"]:
                    doc_id = await conn.fetchval(
                        """
                        SELECT id FROM public.legal_documents
                        WHERE source_id = $1 AND external_id = $2 AND firm_id IS NULL
                        """,
                        src_id,
                        doc["external_id"],
                    )
                    if doc_id is None:
                        raw_dt = doc.get("decision_date")
                        decision_dt = (
                            date.fromisoformat(raw_dt) if isinstance(raw_dt, str) else None
                        )
                        doc_id = await conn.fetchval(
                            """
                            INSERT INTO public.legal_documents (
                                source_id, firm_id, external_id, citation_string,
                                title, court_name, jurisdiction, decision_date,
                                status, source_url, metadata
                            )
                            VALUES ($1, NULL, $2, $3, $4, $5, $6, $7, 'in_force', $8, $9::jsonb)
                            RETURNING id
                            """,
                            src_id,
                            doc["external_id"],
                            doc["citation_string"],
                            doc["title"],
                            doc.get("court_name"),
                            src["jurisdiction"],
                            decision_dt,
                            src.get("base_url"),
                            json.dumps(
                                {
                                    "kind": "curated_summary",
                                    "note": _DISCLAIMER,
                                }
                            ),
                        )
                        docs_added += 1

                    for idx, (section_ref, heading, content) in enumerate(doc["chunks"]):
                        exists = await conn.fetchval(
                            """
                            SELECT 1 FROM public.legal_document_chunks
                            WHERE legal_document_id = $1 AND chunk_index = $2
                            """,
                            doc_id,
                            idx,
                        )
                        if not exists:
                            await conn.execute(
                                """
                                INSERT INTO public.legal_document_chunks (
                                    legal_document_id, firm_id, chunk_index,
                                    section_ref, heading, content, token_count
                                )
                                VALUES ($1, NULL, $2, $3, $4, $5, $6)
                                """,
                                doc_id,
                                idx,
                                section_ref,
                                heading,
                                content,
                                max(1, len(content) // 4),
                            )
                            chunks_added += 1

            total_s = await conn.fetchval("SELECT count(*) FROM public.legal_sources")
            total_d = await conn.fetchval("SELECT count(*) FROM public.legal_documents")
            total_c = await conn.fetchval("SELECT count(*) FROM public.legal_document_chunks")
            print(f"Added: sources={sources_added}, docs={docs_added}, chunks={chunks_added}")
            print(f"Totals: legal_sources={total_s}, legal_documents={total_d}, legal_document_chunks={total_c}")

        # Backfill missing embeddings outside held DB write locks, then store atomically.
        embedded_count = 0
        if embed and embed_client.is_configured:
            async with db.system_transaction() as conn:
                missing_rows = await conn.fetch(
                    """
                    SELECT lc.id, ld.title AS doc_title, ld.citation_string,
                           lc.section_ref, lc.heading, lc.content
                    FROM public.legal_document_chunks lc
                    JOIN public.legal_documents ld ON ld.id = lc.legal_document_id
                    WHERE lc.embedding IS NULL
                    ORDER BY lc.created_at ASC
                    """
                )

            if missing_rows:
                texts_to_embed = [
                    " | ".join(
                        p
                        for p in (
                            r["doc_title"],
                            r["citation_string"],
                            r["section_ref"],
                            r["heading"],
                            r["content"],
                        )
                        if p
                    )
                    for r in missing_rows
                ]
                vectors = await embed_client.embed_documents(texts_to_embed)
                async with db.system_transaction() as conn:
                    for row, vec in zip(missing_rows, vectors, strict=True):
                        await conn.execute(
                            """
                            UPDATE public.legal_document_chunks
                            SET embedding = $2::extensions.vector,
                                embedding_model = $3,
                                embedding_version = 1
                            WHERE id = $1
                            """,
                            row["id"],
                            format_pgvector(vec),
                            embed_client.model_name,
                        )
                        embedded_count += 1
            print(f"Backfilled embeddings: {embedded_count} chunk(s) using {embed_client.model_name} (768d)")
        elif embed:
            print("GEMINI_API_KEY not configured; skipped embedding backfill.")
    finally:
        await db.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed CaseDiary AI Pakistani legal corpus and backfill pgvector embeddings.")
    parser.add_argument("--no-embed", action="store_true", help="Skip generating Gemini embeddings for missing chunks.")
    args = parser.parse_args()
    asyncio.run(seed(embed=not args.no_embed))


if __name__ == "__main__":
    main()
