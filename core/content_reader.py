"""Offline smart document content reader and keyword/topic classifier."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

# Suppress noisy pypdf warnings on slightly malformed real-world PDFs.
logging.getLogger("pypdf").setLevel(logging.ERROR)

READABLE_EXTENSIONS: frozenset[str] = frozenset({
    ".pdf",
    ".docx",
    ".xlsx",
    ".pptx",
    ".txt",
    ".md",
    ".rtf",
    ".csv",
    ".tsv",
    ".log",
})

MAX_CONTENT_FILE_BYTES = 25 * 1024 * 1024  # 25 MB safety cap
MAX_EXTRACTED_CHARS = 16_000
MAX_PDF_PAGES = 2


@dataclass(frozen=True)
class SmartRule:
    """Weighted topic rule matching filename hints and extracted document text."""

    category: str
    filename_hints: tuple[str, ...]
    strong_phrases: tuple[str, ...]
    supporting_terms: tuple[str, ...]
    min_score: int = 3


@dataclass(frozen=True)
class ContentMatch:
    """Result returned when document content matches a smart category."""

    category: str
    score: int
    matched_terms: tuple[str, ...]

    @property
    def reason(self) -> str:
        shown = ", ".join(self.matched_terms[:3])
        return f"content: {shown}" if shown else "smart match"


SMART_DOCUMENT_RULES: tuple[SmartRule, ...] = (
    SmartRule(
        category="Documents/Invoices & Receipts",
        filename_hints=("invoice", "receipt", "bill", "inv_", "inv-", "order_confirm", "purchase_order"),
        strong_phrases=(
            "tax invoice",
            "invoice number",
            "invoice no",
            "invoice #",
            "amount due",
            "total due",
            "balance due",
            "bill to",
            "purchase order",
            "payment receipt",
            "payment confirmation",
            "order confirmation",
            "sales receipt",
            "paid in full",
        ),
        supporting_terms=(
            "invoice",
            "receipt",
            "subtotal",
            "grand total",
            "billing address",
            "unit price",
            "qty",
            "gst",
            "vat",
            "payment method",
            "due date",
        ),
    ),
    SmartRule(
        category="Documents/Resumes & CVs",
        filename_hints=("resume", "cv", "curriculum", "cover_letter", "cover-letter", "biodata"),
        strong_phrases=(
            "curriculum vitae",
            "work experience",
            "professional experience",
            "professional summary",
            "career objective",
            "technical skills",
            "dear hiring manager",
            "references available",
            "linkedin.com/in/",
        ),
        supporting_terms=(
            "resume",
            "cv",
            "education",
            "skills",
            "certifications",
            "projects",
            "intern",
            "bachelor",
            "master of",
            "gpa",
            "portfolio",
        ),
    ),
    SmartRule(
        category="Documents/Contracts & Legal",
        filename_hints=("contract", "agreement", "nda", "lease", "policy", "terms", "memorandum", "mou"),
        strong_phrases=(
            "non-disclosure agreement",
            "employment agreement",
            "service agreement",
            "lease agreement",
            "terms and conditions",
            "hereby agrees",
            "hereby agree",
            "governing law",
            "indemnification",
            "effective date",
            "in witness whereof",
            "this agreement is entered",
            "confidential information",
        ),
        supporting_terms=(
            "agreement",
            "contract",
            "hereinafter",
            "witnesseth",
            "confidentiality",
            "termination",
            "jurisdiction",
            "liability",
            "parties",
            "signature",
        ),
    ),
    SmartRule(
        category="Documents/Tax & Finance",
        filename_hints=("statement", "payslip", "salary", "tax", "form16", "form-16", "w2", "w-2", "1040", "budget"),
        strong_phrases=(
            "bank statement",
            "account statement",
            "credit card statement",
            "opening balance",
            "closing balance",
            "tax return",
            "income tax",
            "form 1040",
            "form 16",
            "salary slip",
            "pay stub",
            "net pay",
            "gross pay",
            "earnings and deductions",
            "routing number",
            "account summary",
        ),
        supporting_terms=(
            "payslip",
            "payroll",
            "deductions",
            "taxable income",
            "withholding",
            "ifsc",
            "iban",
            "interest earned",
            "debit",
            "credit",
            "balance",
        ),
    ),
    SmartRule(
        category="Documents/Travel & Tickets",
        filename_hints=("ticket", "boarding", "itinerary", "flight", "hotel", "booking", "visa", "eticket", "e-ticket"),
        strong_phrases=(
            "boarding pass",
            "booking confirmation",
            "flight confirmation",
            "hotel reservation",
            "travel itinerary",
            "e-ticket",
            "departure time",
            "arrival time",
            "passenger name",
            "check-in date",
            "check-out date",
            "record locator",
        ),
        supporting_terms=(
            "flight",
            "itinerary",
            "pnr",
            "airline",
            "departure",
            "arrival",
            "terminal",
            "gate",
            "seat",
            "reservation",
            "hotel",
            "luggage",
        ),
    ),
    SmartRule(
        category="Documents/Medical & Health",
        filename_hints=("prescription", "medical", "lab_report", "lab-report", "blood", "health", "hospital", "diagnosis"),
        strong_phrases=(
            "patient name",
            "lab report",
            "laboratory report",
            "medical report",
            "discharge summary",
            "blood test",
            "complete blood count",
            "prescription",
            "reference range",
            "date of collection",
        ),
        supporting_terms=(
            "diagnosis",
            "dosage",
            "physician",
            "hospital",
            "clinic",
            "hemoglobin",
            "cholesterol",
            "radiology",
            "medication",
            "mg",
            "patient",
        ),
    ),
    SmartRule(
        category="Documents/Certificates & IDs",
        filename_hints=("certificate", "cert_", "diploma", "transcript", "degree", "marksheet", "award"),
        strong_phrases=(
            "certificate of completion",
            "certificate of achievement",
            "certificate of participation",
            "hereby certifies",
            "this is to certify",
            "awarded to",
            "successfully completed",
            "academic transcript",
            "grade point average",
        ),
        supporting_terms=(
            "certificate",
            "diploma",
            "transcript",
            "marksheet",
            "degree",
            "issued on",
            "credential",
            "accredited",
            "honors",
        ),
    ),
    SmartRule(
        category="Documents/Study & Notes",
        filename_hints=("notes", "lecture", "assignment", "homework", "syllabus", "chapter", "thesis", "essay", "paper"),
        strong_phrases=(
            "table of contents",
            "literature review",
            "course syllabus",
            "research paper",
            "problem statement",
            "learning objectives",
            "due date:",
            "submission instructions",
            "chapter 1",
        ),
        supporting_terms=(
            "lecture",
            "assignment",
            "homework",
            "syllabus",
            "abstract",
            "methodology",
            "bibliography",
            "references",
            "conclusion",
            "theorem",
            "exercise",
        ),
    ),
)

_RTF_CONTROL_RE = re.compile(r"\\[a-zA-Z]+-?\d* ?|[{}]")
_WHITESPACE_RE = re.compile(r"\s+")


def _compile_term_pattern(term: str) -> re.Pattern[str]:
    """Compile a case-insensitive pattern using word boundaries for short alpha terms."""
    escaped = re.escape(term)
    if term[0].isalnum() and term[-1].isalnum() and len(term) <= 6 and " " not in term:
        return re.compile(rf"\b{escaped}\b", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


_COMPILED_RULES = [
    (
        rule,
        tuple((term, _compile_term_pattern(term)) for term in rule.filename_hints),
        tuple((term, _compile_term_pattern(term)) for term in rule.strong_phrases),
        tuple((term, _compile_term_pattern(term)) for term in rule.supporting_terms),
    )
    for rule in SMART_DOCUMENT_RULES
]


def _extract_pdf_text(file_path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""

    try:
        reader = PdfReader(str(file_path), strict=False)
        if reader.is_encrypted:
            return ""
        chunks: list[str] = []
        total_len = 0
        for page in reader.pages[:MAX_PDF_PAGES]:
            text = page.extract_text() or ""
            if text:
                chunks.append(text)
                total_len += len(text)
                if total_len >= MAX_EXTRACTED_CHARS:
                    break
        return "\n".join(chunks)[:MAX_EXTRACTED_CHARS]
    except Exception:
        return ""


def _extract_docx_text(file_path: Path) -> str:
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            raw_xml = zf.read("word/document.xml")
        root = ET.fromstring(raw_xml)
        texts = [elem.text for elem in root.iter() if elem.tag.endswith("}t") and elem.text]
        return " ".join(texts)[:MAX_EXTRACTED_CHARS]
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
        return ""


def _extract_xlsx_text(file_path: Path) -> str:
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            if "xl/sharedStrings.xml" not in zf.namelist():
                return ""
            raw_xml = zf.read("xl/sharedStrings.xml")
        root = ET.fromstring(raw_xml)
        texts = [elem.text for elem in root.iter() if elem.tag.endswith("}t") and elem.text]
        return " ".join(texts)[:MAX_EXTRACTED_CHARS]
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
        return ""


def _extract_pptx_text(file_path: Path) -> str:
    try:
        chunks: list[str] = []
        with zipfile.ZipFile(file_path, "r") as zf:
            slide_names = sorted(
                name
                for name in zf.namelist()
                if name.startswith("ppt/slides/slide") and name.endswith(".xml")
            )[:3]
            for sname in slide_names:
                raw_xml = zf.read(sname)
                root = ET.fromstring(raw_xml)
                texts = [elem.text for elem in root.iter() if elem.tag.endswith("}t") and elem.text]
                if texts:
                    chunks.append(" ".join(texts))
        return " ".join(chunks)[:MAX_EXTRACTED_CHARS]
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
        return ""


def _extract_plain_text(file_path: Path) -> str:
    try:
        with file_path.open("rb") as fh:
            data = fh.read(MAX_EXTRACTED_CHARS)
        return data.decode("utf-8", errors="ignore")
    except OSError:
        return ""


def _extract_rtf_text(file_path: Path) -> str:
    try:
        with file_path.open("rb") as fh:
            data = fh.read(24_576)
        raw = data.decode("latin-1", errors="ignore")
        cleaned = _RTF_CONTROL_RE.sub(" ", raw)
        return _WHITESPACE_RE.sub(" ", cleaned)[:MAX_EXTRACTED_CHARS]
    except OSError:
        return ""


def extract_text(file_path: Path) -> str:
    """Extract a bounded text snippet from supported document formats."""
    ext = file_path.suffix.lower()
    if ext not in READABLE_EXTENSIONS:
        return ""

    try:
        if file_path.stat().st_size > MAX_CONTENT_FILE_BYTES:
            return ""
    except OSError:
        return ""

    if ext == ".pdf":
        return _extract_pdf_text(file_path)
    if ext == ".docx":
        return _extract_docx_text(file_path)
    if ext == ".xlsx":
        return _extract_xlsx_text(file_path)
    if ext == ".pptx":
        return _extract_pptx_text(file_path)
    if ext == ".rtf":
        return _extract_rtf_text(file_path)
    return _extract_plain_text(file_path)


def classify_document_content(file_path: Path) -> ContentMatch | None:
    """Inspect a readable document's filename and text to detect its topic category."""
    ext = file_path.suffix.lower()
    if ext not in READABLE_EXTENSIONS:
        return None

    stem = file_path.stem.replace("_", " ").replace("-", " ")
    text = extract_text(file_path)
    if text:
        text = _WHITESPACE_RE.sub(" ", text)

    best_match: ContentMatch | None = None

    for rule, fn_patterns, strong_patterns, support_patterns in _COMPILED_RULES:
        score = 0
        matched: list[str] = []
        strong_hits = 0

        for term, pat in fn_patterns:
            if pat.search(stem):
                score += 2
                matched.append(term.strip("_-"))

        if text:
            for term, pat in strong_patterns:
                if pat.search(text):
                    score += 3
                    strong_hits += 1
                    if term not in matched:
                        matched.append(term)
                    if strong_hits >= 3:
                        break

            for term, pat in support_patterns:
                if pat.search(text):
                    score += 1
                    if term not in matched:
                        matched.append(term)
                    if len(matched) >= 6:
                        break

        # Require a confident match (e.g. 1 strong phrase, or filename hint + supporting term, or 3+ supporting terms)
        if score >= rule.min_score:
            if best_match is None or score > best_match.score:
                best_match = ContentMatch(
                    category=rule.category,
                    score=score,
                    matched_terms=tuple(matched),
                )

    return best_match
