"""AU Bank internal package: discovery, role classification, the 8 Task-1 metadata fields, and the
provenance gate that decides whether PENDING / SYNTHETIC badges may retire.

Badges retire ONLY for data traced to a file that (a) sits inside the AU package directory, (b) is listed
in that directory's au_manifest.json with the right role, and (c) still hashes to the manifest SHA-256.
Anything else is SYNTHETIC (labelled demo data) or OPERATOR_ATTESTED (a hand-filled JSON pointed at by an
environment variable): the latter drops the SYNTHETIC label but keeps the automated conclusion BLOCKED.

The provenance stamp is a Python object, never a JSON value, so no file on disk can claim it for itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from .models import Confidentiality, DataProvenance, SourceTier

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DEFAULT_AU_DIRS = (DATA / "au_internal", DATA / "au")
MANIFEST_JSON = "au_manifest.json"
MANIFEST_TXT = "MANIFEST.txt"
ROLES_OVERRIDE = "package_roles.json"          # optional maker-written {file_name: role} overrides
CACHE_DIRNAME = ".folioproof_cache"            # OCR caches stay inside the git-ignored AU directory
GENERATED = {MANIFEST_JSON, MANIFEST_TXT, "policy_au.json", "cme_2026-09-30.json", ".DS_Store", "Thumbs.db"}
KNOWN_RHP_SHA256 = "85e1fde8bb467bb48ef2ef63f771bee0992ab0f916e91a63c911a036ec6533bf"
EXPECTED_CME_AS_ON = "2026-09-30"


class Role(str, Enum):
    INVESTMENT_POLICY_SCAN = "investment_policy_scan"
    CME_EXPOSURE_BOOK = "cme_exposure_book"
    PRICE_BAND_AD_EN = "price_band_ad_en"
    PRICE_BAND_AD_HI = "price_band_ad_hi"
    RHP_PDF = "rhp_pdf"
    SAMPLE_EXCEL_TEMPLATE = "sample_excel_template"
    SAMPLE_WORD_TEMPLATE = "sample_word_template"
    POLICY_CLAUSE_MAP = "policy_clause_map"     # maker/checker transcription of clause numbers (JSON)
    DEAL_INPUTS = "deal_inputs"                 # maker-entered proposed amount, industry group, issuer (JSON)
    UNCLASSIFIED = "unclassified"


ROLE_META = {  # role -> (doc_type, source_owner, confidentiality, tier, id code)
    Role.INVESTMENT_POLICY_SCAN: ("AU Investment Policy (scanned extract)", "AU Small Finance Bank - Treasury / Risk",
                                  Confidentiality.CONFIDENTIAL, SourceTier.INVESTMENT_POLICY, "POLICY"),
    Role.CME_EXPOSURE_BOOK: ("AU CME / exposure book", "AU Small Finance Bank - Treasury / Risk",
                             Confidentiality.CONFIDENTIAL, SourceTier.INVESTMENT_POLICY, "CME"),
    Role.PRICE_BAND_AD_EN: ("Price-band advertisement (English)", "Financial Express (newspaper)",
                            Confidentiality.PUBLIC, SourceTier.OFFICIAL_FILING, "AD-EN"),
    Role.PRICE_BAND_AD_HI: ("Price-band advertisement (Hindi)", "Jansatta (newspaper)",
                            Confidentiality.PUBLIC, SourceTier.OFFICIAL_FILING, "AD-HI"),
    Role.RHP_PDF: ("Red Herring Prospectus", "Issuer / BRLMs (SEBI filing)", Confidentiality.PUBLIC, SourceTier.RHP, "RHP"),
    Role.SAMPLE_EXCEL_TEMPLATE: ("AU sample IPO working (layout reference only)", "AU Small Finance Bank - DCM",
                                 Confidentiality.CONFIDENTIAL, SourceTier.PREVIOUS_NOTE, "XLSX-TPL"),
    Role.SAMPLE_WORD_TEMPLATE: ("AU sample IC note (layout reference only)", "AU Small Finance Bank - DCM",
                                Confidentiality.CONFIDENTIAL, SourceTier.PREVIOUS_NOTE, "DOCX-TPL"),
    Role.POLICY_CLAUSE_MAP: ("Policy clause transcription (maker/checker)", "FolioProof reviewers",
                             Confidentiality.CONFIDENTIAL, SourceTier.INVESTMENT_POLICY, "CLAUSES"),
    Role.DEAL_INPUTS: ("Deal inputs (maker-entered)", "FolioProof reviewers", Confidentiality.CONFIDENTIAL,
                       SourceTier.INVESTMENT_POLICY, "DEAL"),
    Role.UNCLASSIFIED: ("Unclassified AU package file", "AU Small Finance Bank (unconfirmed)",
                        Confidentiality.CONFIDENTIAL, SourceTier.PREVIOUS_NOTE, "FILE"),
}

SCAN_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
BOOK_EXT = {".csv", ".xlsx", ".xlsm", ".pdf"}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_au_dir(explicit: str | Path | None = None) -> Path:
    """VERIDEAL_AU_DIR, else data/au_internal/, else data/au/ (legacy), else data/au_internal/ (not yet created)."""
    if explicit:
        return Path(explicit)
    env = os.environ.get("VERIDEAL_AU_DIR")
    if env:
        return Path(env)
    for d in DEFAULT_AU_DIRS:
        if d.is_dir():
            return d
    return DEFAULT_AU_DIRS[0]


def package_files(au_dir: Path) -> list[Path]:
    if not au_dir.is_dir():
        return []
    return sorted(p for p in au_dir.rglob("*")
                  if p.is_file() and p.name not in GENERATED and p.name != ROLES_OVERRIDE
                  and CACHE_DIRNAME not in p.parts and not p.name.startswith("~$"))


# ---------------- classification ----------------
def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower())


def classify(path: Path, sha256: str | None = None, overrides: dict | None = None) -> Role:
    """Filename + extension rules; package_roles.json overrides win; the known Tonbo RHP is recognised by hash."""
    if overrides and path.name in overrides:
        return Role(overrides[path.name])
    n, ext = f"_{_norm_name(path.stem)}_", path.suffix.lower()
    if sha256 == KNOWN_RHP_SHA256:
        return Role.RHP_PDF
    if ext == ".json":
        if "clause" in n:
            return Role.POLICY_CLAUSE_MAP
        if "deal" in n:
            return Role.DEAL_INPUTS
        return Role.UNCLASSIFIED
    if ext in BOOK_EXT and any(k in n for k in ("_cme", "cme_", "exposure", "capital_market", "limit_book", "limits_book")):
        return Role.CME_EXPOSURE_BOOK
    if ext in SCAN_EXT and "polic" in n:
        return Role.INVESTMENT_POLICY_SCAN
    ad = any(k in n for k in ("_ad_", "_ads_", "advert", "price_band", "priceband", "newspaper"))
    if ext in SCAN_EXT and ("jansatta" in n or (ad and any(k in n for k in ("_hi_", "hindi")))):
        return Role.PRICE_BAND_AD_HI
    if ext in SCAN_EXT and ("financial_express" in n or "financialexpress" in n or "_fe_" in n
                            or (ad and any(k in n for k in ("_en_", "english")))):
        return Role.PRICE_BAND_AD_EN
    if ext == ".pdf" and ("_rhp_" in n or "red_herring" in n):
        return Role.RHP_PDF
    if ext in {".xlsx", ".xlsm", ".xls"}:
        return Role.SAMPLE_EXCEL_TEMPLATE
    if ext in {".docx", ".doc"}:
        return Role.SAMPLE_WORD_TEMPLATE
    return Role.UNCLASSIFIED


_DATE_PATTERNS = [
    (re.compile(r"(20\d\d)[-_.](\d\d)[-_.](\d\d)"), lambda m: f"{m[1]}-{m[2]}-{m[3]}"),
    (re.compile(r"(\d\d)[-_.](\d\d)[-_.](20\d\d)"), lambda m: f"{m[3]}-{m[2]}-{m[1]}"),
    (re.compile(r"(\d{1,2})[-_ ]?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-_ ]?(20\d\d)", re.I),
     lambda m: f"{m[3]}-{['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'].index(m[2].lower()[:3]) + 1:02d}-{int(m[1]):02d}"),
    (re.compile(r"(?<!\d)(20\d\d)(\d\d)(\d\d)(?!\d)"), lambda m: f"{m[1]}-{m[2]}-{m[3]}"),
]


def version_from_name(name: str) -> str:
    """Date printed in the file name, else an explicit marker (never a guessed date)."""
    for rx, f in _DATE_PATTERNS:
        m = rx.search(name)
        if m:
            try:
                return datetime.strptime(f(m), "%Y-%m-%d").date().isoformat()
            except ValueError:
                continue
    return "UNDATED - reviewer to confirm"


def metadata(path: Path, au_dir: Path, overrides: dict | None = None) -> dict:
    """The 8 AU / Task-1 metadata fields, plus role, tier and size for the manifest."""
    digest = sha256_file(path)
    role = classify(path, digest, overrides)
    doc_type, owner, conf, tier, code = ROLE_META[role]
    return {
        "document_id": f"AU-{code}-{digest[:8].upper()}",
        "file_name": path.name,
        "doc_type": doc_type,
        "version_or_date": version_from_name(path.name),
        "source_owner": owner,
        "confidentiality": conf.value,
        "sha256_checksum": digest,
        "ingested_at_utc": now_utc().isoformat(),
        # supporting attributes
        "role": role.value,
        "source_tier": int(tier),
        "relative_path": str(path.relative_to(au_dir)),
        "size_bytes": path.stat().st_size,
    }


METADATA_FIELDS = ("document_id", "file_name", "doc_type", "version_or_date", "source_owner", "confidentiality",
                   "sha256_checksum", "ingested_at_utc")


def build_manifest(au_dir: Path) -> dict:
    overrides = {}
    ov = au_dir / ROLES_OVERRIDE
    if ov.exists():
        overrides = json.loads(ov.read_text(encoding="utf-8"))
        bad = {k: v for k, v in overrides.items() if v not in {r.value for r in Role}}
        if bad:
            raise ValueError(f"{ROLES_OVERRIDE}: unknown roles {bad}")
    entries = [metadata(p, au_dir, overrides) for p in package_files(au_dir)]
    return {"generated_at_utc": now_utc().isoformat(), "au_dir": str(au_dir), "files": entries}


def write_manifest(au_dir: Path, manifest: dict) -> Path:
    au_dir.mkdir(parents=True, exist_ok=True)
    p = au_dir / MANIFEST_JSON
    p.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [f"# FolioProof AU Bank Package Manifest (generated {manifest['generated_at_utc']})",
             "# sha256  size_bytes  role  relative_path"]
    lines += [f"{e['sha256_checksum']}  {e['size_bytes']}  {e['role']}  {e['relative_path']}" for e in manifest["files"]]
    (au_dir / MANIFEST_TXT).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def read_manifest(au_dir: Path) -> dict | None:
    p = au_dir / MANIFEST_JSON
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def files_with_role(au_dir: Path, role: Role, manifest: dict | None = None) -> list[dict]:
    manifest = manifest if manifest is not None else read_manifest(au_dir)
    return [e for e in (manifest or {}).get("files", []) if e.get("role") == role.value]


# ---------------- provenance gate ----------------
Provenance = DataProvenance


@dataclass(frozen=True)
class ProvenanceStamp:
    level: Provenance
    source_file: str | None
    source_sha256: str | None
    reason: str

    @property
    def real(self) -> bool:
        return self.level == Provenance.AU_PACKAGE_VERIFIED


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def verify_package_file(au_dir: Path, path: Path, role: Role) -> tuple[bool, str]:
    """True only when `path` is inside the AU dir, manifest-listed under `role`, and its bytes still match."""
    path = Path(path)
    if not path.exists():
        return False, f"{path.name} not found"
    if not _inside(path, au_dir):
        return False, f"{path.name} is outside the AU package directory {au_dir}"
    manifest = read_manifest(au_dir)
    if manifest is None:
        return False, f"no {MANIFEST_JSON} in {au_dir}: run scripts/day1_onboard.py"
    rel = str(path.resolve().relative_to(au_dir.resolve()))
    entry = next((e for e in manifest.get("files", []) if e.get("relative_path") == rel), None)
    if entry is None:
        return False, f"{rel} is not listed in {MANIFEST_JSON}"
    if entry.get("role") != role.value:
        return False, f"{rel} is classified as {entry.get('role')}, not {role.value}"
    if sha256_file(path) != entry.get("sha256_checksum"):
        return False, f"{rel} changed since onboarding (SHA-256 mismatch)"
    return True, f"{rel} verified against {MANIFEST_JSON} (sha256 {entry['sha256_checksum'][:12]})"


def verify_package_sha(au_dir: Path, sha256: str | None, role: Role) -> tuple[bool, str, Path | None]:
    """Find the manifest entry with this hash and role and re-hash the file on disk."""
    if not sha256:
        return False, "no source SHA-256 recorded", None
    for e in files_with_role(au_dir, role):
        if e.get("sha256_checksum") == sha256:
            p = au_dir / e["relative_path"]
            ok, why = verify_package_file(au_dir, p, role)
            return ok, why, p if ok else None
    return False, f"SHA-256 {sha256[:12]} is not a manifest-listed {role.value}", None


def _mentions_synthetic(d: dict) -> bool:
    return any("SYNTHETIC" in str(d.get(k, "")).upper() for k in ("label", "_warning", "source_document"))


def _exposure_numbers_complete(sc: dict) -> bool:
    ex = sc.get("exposures") or {}
    if ex.get("industry_group_existing_inr_mn") in (None, ""):
        return False
    for k in ("issuer", "annual_ipo", "cme"):
        e = ex.get(k) or {}
        if e.get("limit_inr_mn") in (None, "") or e.get("utilised_inr_mn") in (None, ""):
            return False
    return sc.get("proposed_investment_inr_mn") not in (None, "")


def cme_content_sha256(sc: dict) -> str:
    payload = {k: sc.get(k) for k in ("cme_summary_as_on", "proposed_investment_inr_mn",
                                       "acquisition_price_inr", "industry_group", "exposures")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def stamp_exposure_json(sc: dict, path: Path | None, au_dir: Path | None = None) -> ProvenanceStamp:
    """Provenance of a JSON exposure file (env override, onboarded cme_2026-09-30.json, or raw dict).
    Returns AU_PACKAGE_VERIFIED ONLY when backed by a manifest-listed AU CME book whose SHA-256 and
    content_sha256 both re-verify."""
    name = path.name if path else sc.get("source_document")
    if sc.get("synthetic", True) is not False or _mentions_synthetic(sc):
        return ProvenanceStamp(Provenance.SYNTHETIC, name, None, "labelled synthetic demonstration inputs")
    if not _exposure_numbers_complete(sc):
        return ProvenanceStamp(Provenance.SYNTHETIC, name, None, "exposure file has unfilled values: treated as synthetic")
    meta = sc.get("_au_cme_provenance") or {}
    if meta:
        resolved_dir = resolve_au_dir(au_dir or meta.get("au_dir"))
        if meta.get("content_sha256") != cme_content_sha256(sc):
            return ProvenanceStamp(Provenance.SYNTHETIC, name, None,
                                   "CME exposure JSON was modified after book ingestion (content hash mismatch)")
        ok, why, _ = verify_package_sha(resolved_dir, meta.get("cme_book_sha256"), Role.CME_EXPOSURE_BOOK)
        if ok:
            return ProvenanceStamp(Provenance.AU_PACKAGE_VERIFIED, meta.get("source_file") or name,
                                   meta.get("cme_book_sha256"), why)
        return ProvenanceStamp(Provenance.SYNTHETIC, name, None, f"unverified CME provenance: {why}")
    if not sc.get("reviewed_by"):
        return ProvenanceStamp(Provenance.SYNTHETIC, name, None, "exposure file has no reviewed_by: treated as synthetic")
    return ProvenanceStamp(Provenance.OPERATOR_ATTESTED, name, sha256_file(path) if path and path.exists() else None,
                           f"hand-filled exposure file reviewed by {sc['reviewed_by']}; not traced to a manifest-listed "
                           "AU CME book")


def exposure_stamp(sc: dict | None, au_dir: Path | None = None) -> ProvenanceStamp | None:
    """The stamp a loader attached, or (for raw dicts handed straight to policy.evaluate) a fresh JSON assessment."""
    if sc is None:
        return None
    st = sc.get("_au_provenance")
    if isinstance(st, ProvenanceStamp):
        return st
    return stamp_exposure_json(sc, None, au_dir=au_dir)


def policy_content_sha256(policy: dict) -> str:
    payload = {k: policy.get(k) for k in ("policy_version", "clause_references_verified", "rules", "limits",
                                          "sme_eligibility")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


PENDING_PREFIX = "PENDING"


def gate_policy(raw: dict, path: Path | None, au_dir: Path | None = None) -> dict:
    """Return the effective policy. Clause references count as verified only for a policy updated by
    verideal.policy_updater whose source scan is manifest-listed and unchanged inside au_dir, whose
    rules are byte-identical to what the updater signed, and with zero PENDING clauses.
    Otherwise every clause stays PENDING."""
    import copy
    pol = copy.deepcopy(raw)
    meta = pol.get("_au_provenance") or {}
    resolved_dir = resolve_au_dir(au_dir or meta.get("au_dir"))
    ok, why = False, "policy file was not generated from a verified AU Investment Policy scan"
    if meta:
        if meta.get("content_sha256") != policy_content_sha256(pol):
            why = f"{Path(path).name if path else 'policy'} was edited after verification (content hash mismatch)"
        else:
            ok, why, _ = verify_package_sha(resolved_dir, meta.get("policy_scan_sha256"), Role.INVESTMENT_POLICY_SCAN)
            if ok:
                auto_ok = meta.get("extracted_by") == "au_policy_updater"
                dual_ok = bool(meta.get("transcribed_by") and meta.get("verified_by")
                               and meta["transcribed_by"] != meta["verified_by"])
                if not (auto_ok or dual_ok):
                    ok, why = False, "clause transcription lacks automated updater provenance or separate maker/checker sign-off"
    pending_rules = [r.get("rule") for r in pol.get("rules", []) + pol.get("limits", [])
                     if str(r.get("policy_clause") or "").upper().startswith(PENDING_PREFIX) or not r.get("policy_clause")]
    if ok and pol.get("clause_references_verified") is True and not pending_rules:
        level = Provenance.AU_PACKAGE_VERIFIED
    else:
        if ok and pending_rules:
            why = f"policy still has pending rules: {', '.join(str(x) for x in pending_rules)}"
        elif ok and pol.get("clause_references_verified") is not True:
            why = "clause_references_verified is false"
        level = Provenance.UNVERIFIED
        pol["clause_references_verified"] = False
        for r in pol.get("rules", []) + pol.get("limits", []):
            c = str(r.get("policy_clause") or "")
            if not c.upper().startswith(PENDING_PREFIX):
                r["policy_clause"] = f"PENDING VERIFICATION - {c}" if c else "PENDING - Investment Policy extract"
        if "sme_eligibility" in pol:
            pol["sme_eligibility"] = {"status": "PENDING", "note": "SME eligibility pending verified policy extract"}
    pol["_provenance"] = ProvenanceStamp(level, Path(path).name if path else None, meta.get("policy_scan_sha256"), why)
    return pol


def policy_stamp(policy: dict) -> ProvenanceStamp:
    st = policy.get("_provenance")
    if isinstance(st, ProvenanceStamp):
        return st
    return ProvenanceStamp(Provenance.UNVERIFIED, None, None, "policy not passed through the provenance gate")


def badges(policy: dict, scenario: dict | None) -> dict:
    """What the outputs show. PENDING / SYNTHETIC can only switch off on AU_PACKAGE_VERIFIED provenance."""
    ps, es = policy_stamp(policy), exposure_stamp(scenario)
    pending = [r["rule"] for r in policy.get("rules", []) + policy.get("limits", [])
               if str(r.get("policy_clause", "")).upper().startswith(PENDING_PREFIX)]
    clauses_real = ps.real and not pending and bool(policy.get("clause_references_verified"))
    synthetic = es is not None and es.level == Provenance.SYNTHETIC
    return {
        "pending_clauses": not clauses_real,
        "pending_rules": pending,
        "synthetic_inputs": synthetic,
        "exposure_real": es is not None and es.real,
        "policy_provenance": ps.level.value,
        "policy_provenance_reason": ps.reason,
        "exposure_provenance": es.level.value if es else None,
        "exposure_provenance_reason": es.reason if es else "no exposure inputs loaded",
        "exposure_label": (scenario or {}).get("label"),
        "cme_as_on": (scenario or {}).get("cme_summary_as_on"),
    }
