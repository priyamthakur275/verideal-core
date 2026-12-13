"""Canonical FolioProof objects. Field names follow the AU Bank Theme 2 problem statement,
section 5 ("Output object / Required components") and Task 1 (document metadata)."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum, IntEnum
from pathlib import Path
from typing import Any, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

Value = Union[Decimal, str, None]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class SourceTier(IntEnum):
    """Source hierarchy, Theme 2 Task 3 (lower number = higher authority)."""
    RHP = 1
    OFFICIAL_FILING = 2      # exchange, issuer or lead-manager filings
    ANCHOR_FILING = 3
    INVESTMENT_POLICY = 4
    PUBLIC_SNAPSHOT = 5      # approved, date- and time-stamped
    PREVIOUS_NOTE = 6        # format/logic reference only, never factual evidence


class Confidentiality(str, Enum):
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"


class ValidationStatus(str, Enum):
    EXTRACTED = "EXTRACTED"        # machine-extracted, awaiting reviewer
    VERIFIED = "VERIFIED"          # reviewer confirmed against source page
    CONFLICT = "CONFLICT"
    MISSING = "MISSING"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    SYNTHETIC = "SYNTHETIC"        # labelled demo data, never real


class DataProvenance(str, Enum):
    AU_PACKAGE_VERIFIED = "AU_PACKAGE_VERIFIED"
    OPERATOR_ATTESTED = "OPERATOR_ATTESTED"
    SYNTHETIC = "SYNTHETIC"
    UNVERIFIED = "UNVERIFIED"


class Criticality(str, Enum):
    CRITICAL = "CRITICAL"
    NON_CRITICAL = "NON_CRITICAL"


AU_DOMAINS: tuple[str, ...] = (
    "issuer", "issue", "financial", "valuation",
    "market", "risk", "objects", "anchor",
)
DOMAIN_LABELS: dict[str, str] = {
    "issuer": "Issuer Profile",
    "issue": "Issue Terms",
    "financial": "Financials",
    "valuation": "Valuation",
    "market": "Market & Subscription",
    "risk": "Risk Factors",
    "objects": "Objects of Issue",
    "anchor": "Anchor Book",
}


class DocumentRecord(BaseModel):
    """Task 1: the eight metadata fields recorded for every ingested file."""
    model_config = ConfigDict(frozen=True)
    document_id: str
    file_name: str
    type: str
    version_or_date: str
    source_owner: str
    confidentiality: Confidentiality
    checksum: str                   # SHA-256 of the file bytes
    ingestion_timestamp: datetime
    source_tier: SourceTier
    role: Optional[str] = None

    def to_au_metadata(self) -> dict[str, str]:
        return {
            "document_id": self.document_id,
            "file_name": self.file_name,
            "doc_type": self.type,
            "version_or_date": self.version_or_date,
            "source_owner": self.source_owner,
            "confidentiality": self.confidentiality.value,
            "sha256_checksum": self.checksum,
            "ingested_at_utc": self.ingestion_timestamp.isoformat(),
        }


def ingest_file(path: str | Path, document_id: str, type_: str, version_or_date: str,
                source_owner: str, confidentiality: Confidentiality, tier: SourceTier,
                role: Optional[str] = None) -> DocumentRecord:
    p = Path(path)
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    return DocumentRecord(document_id=document_id, file_name=p.name, type=type_, version_or_date=version_or_date,
                          source_owner=source_owner, confidentiality=confidentiality, checksum=digest,
                          ingestion_timestamp=now_utc(), source_tier=tier, role=role)


class ExtractedFieldRecord(BaseModel):
    """Section 5: Field name, value, unit, period, source file, page/section, confidence, validation status.
    Frozen: reviewer corrections are stored as overlays, never by mutating the source record (Task 6)."""
    model_config = ConfigDict(frozen=True)
    field_name: str
    value: Value
    unit: str
    period: str
    source_file: Optional[str]
    page_or_section: Optional[str]
    confidence: Decimal = Field(ge=0, le=1)
    validation_status: ValidationStatus
    # supporting attributes
    record_id: str
    domain: str                                   # issuer|issue|financial|valuation|market|risk|objects|anchor
    source_tier: SourceTier
    basis: str = ""
    retrieved_at: Optional[datetime] = None       # when the snapshot was captured (mandatory for PUBLIC_SNAPSHOT)
    data_as_of: Optional[datetime] = None         # market time the value describes, if stated by the source
    document_id: Optional[str] = None
    note: str = ""
    bbox: Optional[list[float]] = None


class ExceptionStatus(str, Enum):
    OK = "OK"
    MISSING_INPUT = "MISSING_INPUT"
    DIVISION_BY_ZERO = "DIVISION_BY_ZERO"
    NEGATIVE_DENOMINATOR = "NEGATIVE_DENOMINATOR"
    NON_COMPARABLE = "NON_COMPARABLE"
    INADMISSIBLE_SOURCE = "INADMISSIBLE_SOURCE"
    UNRESOLVED_CONFLICT = "UNRESOLVED_CONFLICT"


class CalculatedMetricRecord(BaseModel):
    """Section 5: Metric, result, formula, inputs, period, unit, exception status."""
    metric: str
    result: Optional[Decimal]                     # UNROUNDED
    formula: str
    inputs: dict[str, Any]                        # name -> {value, record_id, source_file, page_or_section}
    period: str
    unit: str
    exception_status: ExceptionStatus
    note: str = ""


class CheckStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    CONDITIONAL = "CONDITIONAL"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class ComplianceTestRecord(BaseModel):
    """Section 5: Rule, policy clause, threshold, actual value, status, reviewer note."""
    rule: str
    policy_clause: str
    threshold: str
    actual_value: Optional[str]
    status: CheckStatus
    reviewer_note: str = ""
    system_note: str = ""
    is_synthetic: bool = False
    clause_pending: bool = False
    data_provenance: str = ""


class ICNoteSection(BaseModel):
    """Section 5: Section name, verified facts, calculated facts, narrative, sources, reviewer status."""
    section_name: str
    verified_facts: list[str] = []
    calculated_facts: list[str] = []
    narrative: str = ""                           # always labelled AI-GENERATED in outputs
    sources: list[str] = []
    reviewer_status: str = "PENDING_REVIEW"


class AuditEvent(BaseModel):
    """Section 5: User/system action, timestamp, before/after value, reason, version.
    Plus Task 6 export fields (source file, page/section, reviewer) and hash-chain fields."""
    model_config = ConfigDict(frozen=True)
    user_or_system_action: str
    timestamp: datetime
    before_value: Optional[str]
    after_value: Optional[str]
    reason: str
    version: int
    actor: str
    role: str
    source_file: Optional[str] = None
    page_or_section: Optional[str] = None
    prev_hash: str
    hash: str


class ExceptionCategory(str, Enum):
    """Task 3: the six exception-report categories."""
    MISSING_FIELD = "MISSING_FIELD"
    CONFLICTING_VALUE = "CONFLICTING_VALUE"
    STALE_MARKET_DATA = "STALE_MARKET_DATA"
    UNSUPPORTED_CALCULATION = "UNSUPPORTED_CALCULATION"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    POLICY_BREACH = "POLICY_BREACH"


class ExceptionRecord(BaseModel):
    exception_id: str
    category: ExceptionCategory
    severity: str                                 # CRITICAL | HIGH | MEDIUM | LOW
    subject: str
    message: str
    evidence: list[str]
    required_action: str
    # reviewer resolution (Task 3: selected value, rationale, source, timestamp)
    selected_value: Optional[str] = None
    rationale: Optional[str] = None
    selected_source: Optional[str] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None

    @property
    def resolved(self) -> bool:
        return self.selected_value is not None


class CommentTargetType(str, Enum):
    FIELD = "field"
    POLICY = "policy"
    SECTION = "section"


class ReviewerComment(BaseModel):
    """Non-destructive reviewer commentary attached to a field, policy check, or IC Note section."""
    model_config = ConfigDict(frozen=True)
    comment_id: str
    target_type: CommentTargetType
    target_id: str
    text: str
    actor: str
    role: str
    timestamp: datetime
