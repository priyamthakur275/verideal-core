"""The 7-stage MVP journey (Ingestion -> Public inputs -> Extraction -> Analytics -> Compliance -> Output
-> Review) as a reviewable Session. Every reviewer action is audited, never mutates source records, and
invalidates any earlier approval."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from . import anchor as anchor_mod
from . import au_ocr
from . import au_package as pkg
from . import cme_book
from . import market_snapshot
from . import rating as rating_mod
from .audit import AuditLog, Workflow
from decimal import Decimal

from .calc import fmt, public_valuation_basis, resolve_valuation_price, run_metrics
from .exceptions import detect
from .extraction import LLMExtractor, RuleExtractor, cross_check, to_records
from .models import (CommentTargetType, Confidentiality, ExceptionCategory, ExceptionStatus, ICNoteSection,
                     ReviewerComment, SourceTier, ValidationStatus, ingest_file, now_utc)
from .parsing import parse_pdf
from .policy import evaluate
from .store import FactStore, load_reference

DATA = Path(__file__).resolve().parent.parent / "data"
FILINGS = DATA / "filings"
SNAPSHOTS = DATA / "snapshots"
REAL_FILINGS = [  # (file, document_id, type, tier, version) - real public Tonbo filings
    ("Tonbo_RHP_2026-10-10.pdf", "TONBO-RHP", "Red Herring Prospectus", SourceTier.RHP, "2026-10-10"),
    ("Tonbo_Abridged_Prospectus_2026-10.pdf", "TONBO-AP", "Abridged Prospectus (with RHP)", SourceTier.OFFICIAL_FILING, "2026-10"),
    ("Tonbo_Anchor_Intimation_2026-10-14.pdf", "TONBO-ANCHOR", "Anchor Intimation Letter to BSE/NSE", SourceTier.ANCHOR_FILING, "2026-10-14"),
]
MARKET_SNAPSHOTS = [  # (file, document_id, source_owner) - approved time-stamped HTML/JSON snapshots
    ("tonbo_subscription_nse_2026-10-19.html", "SNAP-TONBO-SUB", "NSE / Chittorgarh approved snapshot"),
    ("tonbo_market_listing_peers_2026-10-23.json", "SNAP-TONBO-MKT", "NSE / BSE approved market snapshot"),
]
RATING_FILE = DATA / "confidential" / "Tonbo_CRISIL_Rating_Rationale_2026-08-14.html"   # licensed; never redistributed

# (section, [(field, period)], [metrics]) - sections not listed in a template are skipped
SECTION_CONTENT = {
    "Executive summary": ([("issuer_name", "n/a"), ("cin", "n/a"), ("objects_ofs_shares", "offer"),
                           ("fresh_issue_amount", "offer"), ("total_subscription", "issue close"),
                           ("listing_price", "2026-10-23")], ["post_issue_market_cap"]),
    "Company and industry profile": ([("issuer_name", "n/a"), ("cin", "n/a"), ("incorporation_date", "n/a"),
                                      ("registered_office", "n/a"), ("promoters", "as at RHP"),
                                      ("business_overview", "as at RHP"), ("electro_optics_segment", "as at RHP"),
                                      ("thermal_imaging_export_market_share_pct", "FY2024-FY2026"),
                                      ("systems_deployed_count", "Q1FY2027"), ("countries_deployed_count", "Q1FY2027"),
                                      ("order_book", "Q1FY2027"), ("rd_engineers_count", "Q1FY2027"),
                                      ("credit_rating", "current"), ("rating_outlook", "current")], []),
    "Issue details": ([("offer_for_sale_shares", "offer"), ("objects_ofs_shares", "offer"), ("issue_price", "offer"),
                       ("lot_size", "offer"), ("fresh_issue_amount", "offer"),
                       ("fresh_issue_size_disclosure", "offer"), ("fresh_issue_vs_ofs_split", "offer"),
                       ("stated_objects_of_issue", "offer"), ("book_running_lead_managers", "offer"),
                       ("qib_subscription", "issue close"), ("nii_subscription", "issue close"),
                       ("retail_subscription", "issue close"), ("total_subscription", "issue close"),
                       ("listing_price", "2026-10-23"), ("market_price_close", "2026-10-23")],
                      ["post_issue_market_cap"]),
    "Market-making arrangement": ([("market_maker", "offer")], []),
    "Financial analysis": ([("revenue_from_operations", p) for p in ("FY2024", "FY2025", "FY2026")]
                           + [("restated_profit", p) for p in ("FY2024", "FY2025", "FY2026")]
                           + [("net_worth", "FY2026"), ("total_borrowings", "FY2026")],
                           ["revenue_growth_FY2025", "revenue_growth_FY2026", "pat_margin_FY2026",
                            "pat_margin_on_total_income_FY2026", "gross_debt_to_net_worth_FY2026"]),
    "Strengths": ([("net_worth", "FY2026"), ("total_borrowings", "FY2026"), ("anchor_dmf_shares", "2026-10-14")],
                  ["gross_debt_to_net_worth_FY2026", "pat_margin_on_total_income_FY2026", "anchor_dmf_share_pct"]),
    "Risks": ([("revenue_from_operations", "Q1FY2027"), ("restated_profit", "Q1FY2027"), ("total_borrowings", "Q1FY2027"),
               ("risk_defence_procurement_cyclicality", "as at RHP"), ("top5_customer_revenue_pct", "FY2026"),
               ("top10_customer_revenue_pct", "FY2026"), ("risk_q1_fy27_loss_disclosure", "Q1FY2027"),
               ("risk_deferred_order_west_asia", "FY2026"), ("operating_cash_flow", "FY2026"),
               ("operating_cash_flow", "Q1FY2027"), ("risk_regulatory_export_controls", "as at RHP"),
               ("risk_scomet_export_licences", "as at RHP"), ("tax_proceedings_amount", "as at RHP"),
               ("tax_proceedings_count", "as at RHP"), ("complaints_on_previous_drhp", "as at RHP")],
              ["pat_margin_Q1FY2027", "gross_debt_to_net_worth_Q1FY2027", "eps_basic_to_diluted_FY2024"]),
    "Valuation": ([("issue_price", "offer"), ("eps_diluted", "FY2026"), ("nav_per_share", "FY2026"), ("ronw_reported", "FY2026")],
                  ["pe_at_issue_price_FY2026_diluted", "peer_median_pe_FY2026", "price_to_book_at_issue_FY2026",
                   "price_to_sales_x", "enterprise_value_inr_mn", "ev_to_ebitda_x",
                   "return_on_net_worth_FY2026", "ronw_on_average_net_worth_FY2026"]),
    "Anchor assessment": ([("anchor_shares_allotted", "2026-10-14"), ("anchor_allocation_price", "2026-10-14"),
                           ("anchor_total_amount_inr", "2026-10-14"), ("anchor_dmf_shares", "2026-10-14"),
                           ("anchor_insurer_shares", "2026-10-14")],
                          ["anchor_amount_computed", "anchor_share_of_offer_pct", "anchor_reconciliation",
                           "anchor_top5_allocation_pct", "anchor_dmf_share_pct", "anchor_insurer_share_pct",
                           "anchor_other_investor_share_pct"]),
    "Compliance status": ([], []),
    "Recommendation fields (human decision only)": ([], []),
}
NARRATIVE_PLACEHOLDER = ("[AI NARRATIVE] Not yet drafted. The narrative is written only from the cited and computed "
                         "facts in this section; a reviewer must approve it.")


class Session:
    def __init__(self, template: str = "mainboard", scenario_on: bool = True, reference: bool = True,
                 filings: bool = True, au_dir: str | Path | None = None):
        self.log = AuditLog()
        self.au_dir = pkg.resolve_au_dir(au_dir)
        self.template = json.loads((DATA / "templates" / f"{template}.json").read_text())
        # Auto-discover verified AU policy/CME files when present in au_dir, else env var, else Theme 2 / synthetic defaults
        env_pol = os.environ.get("VERIDEAL_POLICY_FILE")
        au_pol = self.au_dir / "policy_au.json"
        policy_file = Path(env_pol) if env_pol else (au_pol if au_pol.exists() else DATA / "policy_theme2.json")
        raw_policy = json.loads(policy_file.read_text(encoding="utf-8"))
        self.policy = pkg.gate_policy(raw_policy, policy_file, au_dir=self.au_dir)

        if not scenario_on:
            self.scenario = None
        else:
            env_exp = os.environ.get("VERIDEAL_EXPOSURE_FILE")
            au_cme_json = self.au_dir / "cme_2026-09-30.json"
            au_cme_books = pkg.files_with_role(self.au_dir, pkg.Role.CME_EXPOSURE_BOOK)
            if env_exp:
                exposure_file = Path(env_exp)
            elif au_cme_json.exists():
                exposure_file = au_cme_json
            elif au_cme_books:
                exposure_file = self.au_dir / au_cme_books[0]["relative_path"]
            else:
                exposure_file = DATA / "synthetic_scenario.json"

            if exposure_file.suffix.lower() in {".csv", ".xlsx", ".xlsm", ".pdf"}:
                self.scenario = cme_book.load_cme_scenario(exposure_file, au_dir=self.au_dir)
            else:
                raw_sc = json.loads(exposure_file.read_text(encoding="utf-8"))
                raw_sc["_au_provenance"] = pkg.stamp_exposure_json(raw_sc, exposure_file, au_dir=self.au_dir)
                self.scenario = raw_sc
        base = json.loads((DATA / "mandatory_fields.json").read_text())["fields"]
        self.mandatory = base + self.template["extra_mandatory_fields"]
        self.store = load_reference(DATA / "tonbo_reference.json") if reference else FactStore([], [], now_utc())
        self.files: dict[str, Path] = {}
        self.snapshot_files: dict[str, Path] = {}
        self.parsed: dict = {}
        self.resolutions: dict[str, dict] = {}
        self.narratives: dict[str, str] = {}
        self.comments: list[ReviewerComment] = []
        self.exceptions: list = []
        self.rejected: list = []
        self.wf = Workflow(self.log)
        self.anchor = None
        self.anchor_metrics = []
        self.valuation_basis: dict = {}
        for d in self.store.documents.values():
            self.log.record("INGEST_DOCUMENT", "system", "SYSTEM", f"{d.type}; tier {int(d.source_tier)}",
                            after=d.document_id, source_file=d.file_name)
        self.log.record("LOAD_TEMPLATE", "system", "SYSTEM", self.template["label"], after=self.template["template_id"])
        if reference and filings:
            for fname, did, dtype, tier, ver in REAL_FILINGS:
                if (FILINGS / fname).exists():
                    self.ingest_pdf(FILINGS / fname, did, dtype, tier, ver, recompute=False)
            if RATING_FILE.exists():
                self.ingest_rating(RATING_FILE, "CRISIL-RR", "2026-08-14", recompute=False)
            for fname, did, owner in MARKET_SNAPSHOTS:
                if (SNAPSHOTS / fname).exists():
                    self.ingest_market_snapshot(SNAPSHOTS / fname, did, source_owner=owner, recompute=False)
        self.recompute()

    # ---------------- stages 1-3: ingestion and extraction ----------------
    def ingest_pdf(self, path, document_id: str, doc_type: str, tier: SourceTier, version_or_date: str,
                   source_owner: str = "Issuer", confidentiality: Confidentiality = Confidentiality.PUBLIC,
                   llm_client=None, actor: str = "system", recompute: bool = True) -> dict:
        path = Path(path)
        doc_rec = ingest_file(path, document_id, doc_type, version_or_date, source_owner, confidentiality, tier)
        parsed = parse_pdf(path)
        self.files[document_id], self.parsed[document_id] = path, parsed
        self.log.record("INGEST_DOCUMENT", actor, "SYSTEM" if actor == "system" else "MAKER",
                        f"{doc_type}; tier {int(tier)}; {parsed.page_count} pages; checksum {doc_rec.checksum[:12]}",
                        after=document_id, source_file=path.name)
        ocr_pages = [p.pdf_page for p in parsed.pages if p.method == "OCR"]
        rule = RuleExtractor().extract(parsed)
        cands = list(rule)
        if "anchor" in doc_type.lower():
            self.anchor = anchor_mod.parse_letter(parsed)
            cands += anchor_mod.candidates(self.anchor)
        disagreements = []
        if llm_client is not None:
            llm = LLMExtractor(llm_client, log=self.log).extract(parsed)
            disagreements = cross_check(rule, llm)
            cands += llm
        recs, rejected = to_records(cands, parsed, document_id, tier, document_id, pdf_path=path)
        self.store.add([doc_rec], recs)
        self.rejected += [(document_id, c, why) for c, why in rejected]
        self.log.record("EXTRACT_FIELDS", "system", "SYSTEM",
                        f"{len(recs)} cited fields accepted, {len(rejected)} rejected by citation check; "
                        f"OCR pages {ocr_pages or 'none'}; extractor disagreements {len(disagreements)}",
                        after=document_id, source_file=path.name)
        self._invalidate_approval(actor)          # new evidence after sign-off needs a fresh approval
        if recompute:
            self.recompute()
        return {"accepted": len(recs), "rejected": [(c.field_name, why) for c, why in rejected],
                "ocr_pages": ocr_pages, "disagreements": disagreements, "pages": parsed.page_count}

    def ingest_rating(self, path, document_id: str, version_or_date: str, actor: str = "system", recompute: bool = True):
        """Licensed Rating Rationale: confidential tier, header facts only (rating, outlook, date, facility scope)."""
        path = Path(path)
        doc_rec = ingest_file(path, document_id, "Credit Rating Rationale (licensed; header facts only)", version_or_date,
                              "Credit rating agency", Confidentiality.CONFIDENTIAL, SourceTier.OFFICIAL_FILING)
        parsed = rating_mod.parse_rationale(path)
        recs = rating_mod.extract(parsed, document_id, SourceTier.OFFICIAL_FILING)
        self.parsed[document_id] = parsed          # header text only; no page image is served for this source
        self.store.add([doc_rec], recs)
        self.log.record("INGEST_DOCUMENT", actor, "SYSTEM" if actor == "system" else "MAKER",
                        f"Rating Rationale (confidential, licensed); {len(recs)} header facts kept; prose discarded",
                        after=document_id, source_file=path.name)
        if recompute:
            self.recompute()
        return {"accepted": len(recs)}

    def ingest_market_snapshot(self, path, document_id: str, source_owner: str = "Approved Public Snapshot",
                               actor: str = "system", recompute: bool = True,
                               retrieved_at: datetime | None = None, data_as_of: datetime | None = None,
                               role: str | None = None) -> dict:
        """Ingest an approved time-stamped HTML/JSON/CSV market snapshot (strictly requires retrieved_at + as_of)."""
        path = Path(path)
        self.snapshot_files[document_id] = path
        doc_rec, recs, rejected = market_snapshot.extract_market_snapshot(
            path,
            document_id,
            source_owner,
            retrieved_at_override=retrieved_at,
            as_of_override=data_as_of,
            role=role,
        )
        self.store.add([doc_rec], recs)
        self.rejected += [(document_id, fname, why) for fname, why in rejected]
        self.log.record("INGEST_DOCUMENT", actor, "SYSTEM" if actor == "system" else "MAKER",
                        f"{doc_rec.type}; tier {int(doc_rec.source_tier)}; checksum {doc_rec.checksum[:12]}",
                        after=document_id, source_file=path.name)
        self.log.record("EXTRACT_FIELDS", "system", "SYSTEM",
                        f"Market snapshot: {len(recs)} verified fields accepted, {len(rejected)} rejected",
                        after=document_id, source_file=path.name)
        self._invalidate_approval(actor)
        if recompute:
            self.recompute()
        rec_ids = {r.record_id for r in recs}
        stale_excs = [
            e.exception_id
            for e in getattr(self, "exceptions", [])
            if e.category == ExceptionCategory.STALE_MARKET_DATA and e.subject in rec_ids
        ]
        return {
            "document_id": document_id,
            "accepted": len(recs),
            "rejected": rejected,
            "record_ids": [r.record_id for r in recs],
            "stale_exceptions": stale_excs,
        }

    def ingest_price_band_ads(self, sources: list[tuple[str | Path, str, str]], actor: str = "system",
                              recompute: bool = True) -> dict:
        """Ingest Financial Express (en) / Jansatta (hi) / bilingual (bi) scanned price-band ads with
        eng+hin OCR, ProofGraph bounding boxes, <= 0.85 confidence cap, and cross-language check."""
        ocr_inputs: list[tuple[au_ocr.OcrDocument, str, str]] = []
        doc_recs = []
        for raw_path, doc_id, lang in sources:
            path = Path(raw_path)
            role = pkg.Role.PRICE_BAND_AD_HI if lang == "hi" else pkg.Role.PRICE_BAND_AD_EN
            doc_type, owner, conf, tier, _ = pkg.ROLE_META[role]
            ver = pkg.version_from_name(path.name)
            doc_rec = ingest_file(path, doc_id, doc_type, ver, owner, conf, tier, role=role.value)
            doc_recs.append(doc_rec)
            ocr_doc = au_ocr.ocr_document(path, lang=au_ocr.DEFAULT_LANG, cache_dir=self.au_dir / pkg.CACHE_DIRNAME)
            ocr_inputs.append((ocr_doc, doc_id, lang))
            if path.suffix.lower() == ".pdf":
                self.files[doc_id] = path
                self.parsed[doc_id] = parse_pdf(path)
            self.log.record("INGEST_DOCUMENT", actor, "SYSTEM" if actor == "system" else "MAKER",
                            f"{doc_type}; tier {int(tier)}; {ocr_doc.page_count} OCR pages; checksum {doc_rec.checksum[:12]}",
                            after=doc_id, source_file=path.name)
        chk = au_ocr.cross_check_price_band(ocr_inputs)
        self.store.add(doc_recs, chk.records)
        self.log.record("EXTRACT_FIELDS", "system", "SYSTEM",
                        f"Bilingual price-band OCR cross-check: {chk.status} "
                        f"({len(chk.records)} records, {len(chk.conflicts)} conflicts)",
                        after=",".join(d.document_id for d in doc_recs))
        self._invalidate_approval(actor)
        if recompute:
            self.recompute()
        return {"status": chk.status, "fields": chk.fields, "conflicts": chk.conflicts, "records": len(chk.records)}

    # ---------------- stages 4-6 ----------------
    def recompute(self):
        self.valuation_basis = public_valuation_basis(resolve_valuation_price(self.store))
        self.metrics = run_metrics(self.store)
        if self.anchor and self.anchor.get("allocations"):
            ofs, _ = self.store.resolve("offer_for_sale_shares", "offer")
            self.anchor_metrics = anchor_mod.metrics(self.anchor, ofs.value if ofs is not None else None)
        else:
            self.anchor_metrics = []
        self.tests, self.exposure, self.conclusion = evaluate(self.store, {m.metric: m for m in self.metrics},
                                                              self.policy, self.scenario)
        if self.template.get("template_id") == "SME":
            ps = pkg.policy_stamp(self.policy)
            sme_elig = self.policy.get("sme_eligibility") or {}
            if ps.real and sme_elig.get("status") not in (None, "PENDING"):
                if sme_elig.get("status") != "PERMITTED":
                    self.conclusion["blocked"] = True
                    self.conclusion["text"] = "AUTOMATED CONCLUSION BLOCKED - human review required"
                    self.conclusion["reasons"].insert(0, sme_elig.get("note") or f"SME IPO {sme_elig['status']}")
            elif self.template.get("policy_note"):
                self.conclusion["blocked"] = True
                self.conclusion["text"] = "AUTOMATED CONCLUSION BLOCKED - human review required"
                self.conclusion["reasons"].insert(0, self.template["policy_note"])
        elif self.template.get("policy_note"):
            self.conclusion["blocked"] = True
            self.conclusion["text"] = "AUTOMATED CONCLUSION BLOCKED - human review required"
            self.conclusion["reasons"].insert(0, self.template["policy_note"])
        self.exceptions = detect(self.store, self.mandatory, self.metrics + self.exposure + self.anchor_metrics, self.tests,
                                 self.resolutions)
        self._sync_policy_comments()
        self.sections = self._sections()

    def _sync_policy_comments(self) -> None:
        by_rule: dict[str, list[ReviewerComment]] = {}
        for c in self.comments:
            if c.target_type == CommentTargetType.POLICY:
                by_rule.setdefault(c.target_id, []).append(c)
        for t in self.tests:
            matches = by_rule.get(t.rule, [])
            t.reviewer_note = "; ".join(f"{c.actor} ({c.role}): {c.text}" for c in matches)

    def _fact_line(self, f, p):
        r, st = self.store.resolve(f, p)
        if r is None:
            return f"[EXTRACTED] {f} ({p}): {'UNAVAILABLE' if st == 'MISSING' else 'UNRESOLVED CONFLICT - see exception report'}"
        return (f"[EXTRACTED] {f} ({p}) = {r.value} {r.unit} [{r.source_file}, {r.page_or_section}; "
                f"{r.validation_status.value}{'; reviewer-selected' if st == 'SELECTED' else ''}]")

    def _sections(self) -> list[ICNoteSection]:
        md = {m.metric: m for m in self.metrics + self.anchor_metrics}
        out = []
        for name in self.template["ic_sections"]:
            facts, mets = SECTION_CONTENT.get(name, ([], []))
            calc = [
                f"[COMPUTED] {n} = {fmt(md[n].result)} {md[n].unit} ({md[n].formula})"
                if n in md and md[n].result is not None
                else (
                    f"[COMPUTED] {n}: {md[n].note}"
                    if n in md and md[n].exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR and md[n].note
                    else f"[COMPUTED] {n}: UNAVAILABLE ({md[n].exception_status.value if n in md else 'not defined'})"
                )
                for n in mets
            ]
            srcs = set()
            for f, p in facts:
                r, _ = self.store.resolve(f, p)
                if r is not None:
                    srcs.add(f"{r.source_file}, {r.page_or_section}")
            out.append(ICNoteSection(section_name=name, verified_facts=[self._fact_line(f, p) for f, p in facts],
                                     calculated_facts=calc, narrative=self.narratives.get(name, NARRATIVE_PLACEHOLDER),
                                     sources=sorted(srcs)))
        for s in out:
            if s.section_name == "Risks":
                s.calculated_facts = self.risk_insights() + s.calculated_facts
            if s.section_name == "Compliance status":
                s.calculated_facts = [f"{t.rule}: {t.status.value} ({t.actual_value or 'n/a'})" for t in self.tests]
                if s.narrative == NARRATIVE_PLACEHOLDER:
                    s.narrative = self._compliance_summary()
            if s.section_name.startswith("Recommendation"):
                s.narrative = (f"{self.conclusion['text']}. Decision, amount and approver: TO BE COMPLETED BY "
                               "AUTHORISED HUMANS. FolioProof does not recommend.")
        return out

    def _compliance_summary(self) -> str:
        """Plain-language roll-up of the rules engine output; no model involved."""
        counts: dict[str, int] = {}
        for t in self.tests:
            counts[t.status.value] = counts.get(t.status.value, 0) + 1
        order = [("PASS", "pass"), ("CONDITIONAL", "are conditional"), ("FAIL", "fail"), ("MANUAL_REVIEW", "need manual review")]
        bits = [f"{counts[k]} {w}" for k, w in order if counts.get(k)]
        joined = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]
        fails = [t.rule for t in self.tests if t.status.value == "FAIL"]
        text = f"[RULES ENGINE] Of {len(self.tests)} policy checks, {joined}."
        if fails:
            text += (" The failing check is " if len(fails) == 1 else " The failing checks are ") + ", ".join(fails) + "."
        if any(t.clause_pending for t in self.tests):
            text += " AU's own policy clauses are not loaded yet, so thresholds are marked PENDING."
        if any(t.is_synthetic for t in self.tests):
            text += " Exposure limits run on a clearly labelled SYNTHETIC scenario until AU's book is loaded."
        return text

    def risk_insights(self) -> list[str]:
        """Deterministic DCM risk flags from cited facts. Rule-based wording only; no model text, no recommendation."""
        out = []
        q_pat, _ = self.store.resolve("restated_profit", "Q1FY2027")
        q_rev, _ = self.store.resolve("revenue_from_operations", "Q1FY2027")
        if q_pat is not None and isinstance(q_pat.value, Decimal) and q_pat.value < 0:
            out.append(f"[COMPUTED] RISK FLAG - interim loss: three months to 30 Jun 2026 restated loss Rs{-q_pat.value} mn"
                       + (f" on revenue Rs{q_rev.value} mn" if q_rev is not None else "")
                       + f" ({q_pat.source_file}, {q_pat.page_or_section}). Not annualised; the filings describe H2-weighted "
                       "revenue. The 3-year profit test uses full years only, so a reviewer must judge this separately.")
        b26, _ = self.store.resolve("total_borrowings", "FY2026")
        bq1, _ = self.store.resolve("total_borrowings", "Q1FY2027")
        if b26 is not None and bq1 is not None and bq1.value > b26.value:
            out.append(f"[COMPUTED] RISK FLAG - borrowings up {fmt((bq1.value - b26.value) / b26.value * 100)}% in the quarter: "
                       f"Rs{b26.value} mn (31 Mar 2026) to Rs{bq1.value} mn (30 Jun 2026) ({bq1.source_file}, {bq1.page_or_section}).")
        md = {m.metric: m for m in self.metrics}
        pe, med = md.get("pe_at_issue_price_FY2026_diluted"), md.get("peer_median_pe_FY2026")
        if pe is not None and med is not None and pe.result is not None and med.result is not None:
            px_raw = (getattr(self, "valuation_basis", None) or {}).get("price_inr")
            if px_raw is not None:
                px_d = Decimal(str(px_raw))
                px_txt = f"Rs{int(px_d)}" if px_d == int(px_d) else f"Rs{fmt(px_d)}"
            else:
                px_txt = "issue price"
            out.append(f"[COMPUTED] Valuation context: {fmt(pe.result)}x FY26 diluted P/E at {px_txt} vs listed-peer median "
                       f"{fmt(med.result)}x (RHP peer table); FY26 revenue fell {fmt(-md['revenue_growth_FY2026'].result)}% YoY.")
        return out

    # ---------------- stage 7: review ----------------
    def _invalidate_approval(self, actor):
        if self.wf.approved_by:
            self.log.record("APPROVAL_INVALIDATED", actor, "SYSTEM", "Data changed after approval; re-approval required")
            self.wf.approved_by = None

    def verify_field(self, record_id: str, reviewer: str, reason: str):
        r = self.store.original(record_id)
        before, after = self.store.apply_overlay(record_id, self.store.effective(record_id).value,
                                                 ValidationStatus.VERIFIED, reviewer, reason, self.log.version + 1)
        self.log.record("VERIFY_FIELD", reviewer, "CHECKER", reason, before=f"{before.value} {before.validation_status.value}",
                        after=f"{after.value} {after.validation_status.value}", source_file=r.source_file,
                        page_or_section=r.page_or_section)
        self._invalidate_approval(reviewer)
        self.recompute()

    def correct_field(self, record_id: str, value, reviewer: str, reason: str):
        r = self.store.original(record_id)
        before, after = self.store.apply_overlay(record_id, value, ValidationStatus.VERIFIED, reviewer, reason,
                                                 self.log.version + 1)
        self.log.record("CORRECT_FIELD", reviewer, "CHECKER", reason, before=str(before.value), after=str(after.value),
                        source_file=r.source_file, page_or_section=r.page_or_section)
        self._invalidate_approval(reviewer)
        self.recompute()

    def resolve_conflict(self, exception_id: str, record_id: str, reviewer: str, rationale: str):
        exc = next((e for e in self.exceptions if e.exception_id == exception_id), None)
        if exc is None or exc.category != ExceptionCategory.CONFLICTING_VALUE:
            raise KeyError("no open conflict with that id")
        if not rationale.strip():
            raise ValueError("resolution needs a rationale")
        r = self.store.effective(record_id)
        if r is None or f"{r.field_name} {r.period}" != exc.subject:
            raise ValueError("record does not belong to this conflict")
        self.store.select(r.field_name, r.period, record_id)
        self.resolutions[exception_id] = {"selected_value": str(r.value), "rationale": rationale,
                                          "selected_source": f"{r.source_file}, {r.page_or_section}",
                                          "resolved_by": reviewer, "resolved_at": now_utc()}
        self.log.record("RESOLVE_CONFLICT", reviewer, "CHECKER", rationale, before=f"{exception_id} open",
                        after=f"{r.field_name} {r.period} = {r.value} ({record_id})", source_file=r.source_file,
                        page_or_section=r.page_or_section)
        self._invalidate_approval(reviewer)
        self.recompute()

    def acknowledge_exception(self, exception_id: str, reviewer: str, rationale: str):
        exc = next((e for e in self.exceptions if e.exception_id == exception_id), None)
        if exc is None:
            raise KeyError(exception_id)
        if exc.category == ExceptionCategory.CONFLICTING_VALUE:
            raise ValueError("conflicts are resolved by selecting a source record")
        if not rationale.strip():
            raise ValueError("needs a rationale")
        self.resolutions[exception_id] = {"selected_value": "ACKNOWLEDGED", "rationale": rationale,
                                          "selected_source": "reviewer", "resolved_by": reviewer,
                                          "resolved_at": now_utc()}
        self.log.record("ACKNOWLEDGE_EXCEPTION", reviewer, "CHECKER", rationale, after=exception_id)
        self.recompute()

    def set_narrative(self, section: str, text: str, author: str):
        if not text.startswith("[AI NARRATIVE]") and not text.startswith("[REVIEWER]"):
            text = "[AI NARRATIVE] " + text
        self.narratives[section] = text
        self.log.record("SET_NARRATIVE", author, "MAKER", f"Narrative for {section}", after=text[:80])
        self._invalidate_approval(author)
        self.recompute()

    def add_comment(self, target_type: str, target_id: str, text: str, actor: str, role: str) -> ReviewerComment:
        """Persist a free-text reviewer comment without ever mutating original extracted records."""
        if role not in {"MAKER", "CHECKER"}:
            raise PermissionError(f"role {role} cannot add comments")
        clean = (text or "").strip()
        if not clean:
            raise ValueError("comment text is required")
        try:
            tt = CommentTargetType(target_type.strip().lower())
        except ValueError as exc:
            raise ValueError(f"unknown comment target_type '{target_type}'") from exc
        if tt == CommentTargetType.FIELD:
            rec = self.store.original(target_id)
            if rec is None:
                raise KeyError(f"unknown record_id: {target_id}")
            source_file, page_or_section = rec.source_file, rec.page_or_section
        elif tt == CommentTargetType.POLICY:
            if not any(t.rule == target_id for t in self.tests):
                raise KeyError(f"unknown policy rule: {target_id}")
            source_file, page_or_section = self.policy.get("policy_version"), target_id
        else:
            if not any(s.section_name == target_id for s in self.sections):
                raise KeyError(f"unknown IC Note section: {target_id}")
            source_file, page_or_section = "IC Note", target_id
        ts = now_utc()
        cid = "CMT-" + hashlib.sha256(
            f"{tt.value}|{target_id}|{actor}|{ts.isoformat()}|{len(self.comments)}".encode()
        ).hexdigest()[:10].upper()
        comment = ReviewerComment(
            comment_id=cid,
            target_type=tt,
            target_id=target_id,
            text=clean,
            actor=actor,
            role=role,
            timestamp=ts,
        )
        self.comments.append(comment)
        self.log.record(
            "ADD_COMMENT",
            actor,
            role,
            f"[{tt.value}:{target_id}] {clean}",
            before=None,
            after=clean[:200],
            source_file=source_file,
            page_or_section=page_or_section,
        )
        self._sync_policy_comments()
        return comment

    def draft_narratives(self, llm_client=None, author: str = "llm") -> dict:
        """[AI NARRATIVE] drafting through verideal.llm_narrator: the model sees only each section's cited records
        and computed metrics; any number not in them, or any recommendation language, gets the draft rejected,
        retried once with the violations, then blocked for manual drafting. Every step is audited."""
        from .llm_narrator import draft_all
        results = draft_all(self, llm_client, actor=author)
        self._invalidate_approval(author)
        self.recompute()
        return results

    def prepare(self, maker: str):
        self.wf.prepare(maker)

    def approve(self, checker: str, role: str, reason: str):
        open_high = [e for e in self.exceptions if e.severity in ("HIGH", "CRITICAL") and not e.resolved]
        self.wf.approve(checker, role, reason)
        if open_high:
            self.log.record("APPROVAL_NOTE", checker, "CHECKER",
                            f"Approved with {len(open_high)} open HIGH/CRITICAL exceptions acknowledged in note")

    def regenerate(self, out_dir, actor: str = "system", role: str | None = None) -> dict:
        from .ic_note import render_docx, render_pdf
        from .xlsx_export import build
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        self.log.record("REGENERATE_OUTPUTS", actor, role or ("SYSTEM" if actor == "system" else "MAKER"),
                        "IPO Working, IC note (Word/PDF), exception report, audit trail", bump_version=True)
        res = self.as_dict()
        v = self.log.version
        paths = {"ipo_working": out / f"FolioProof_IPO_Working_v{v}.xlsx", "ic_note": out / f"FolioProof_IC_Note_Draft_v{v}.docx",
                 "exception_report": out / f"FolioProof_Exception_Report_v{v}.md", "audit_trail": out / f"FolioProof_Audit_Trail_v{v}.csv"}
        build(res, str(paths["ipo_working"]))
        render_docx(res, str(paths["ic_note"]))
        pdf_res = render_pdf(paths["ic_note"], out)
        if pdf_res.get("ok") and pdf_res.get("path"):
            paths["ic_note_pdf"] = Path(pdf_res["path"])
        paths["exception_report"].write_text(exception_report_md(res))
        self.log.export_csv(paths["audit_trail"])
        return {k: str(p) for k, p in paths.items()}

    def as_dict(self) -> dict:
        return dict(store=self.store, metrics=self.metrics, exposure=self.exposure, anchor=self.anchor,
                    anchor_metrics=self.anchor_metrics, risk_insights=self.risk_insights(), tests=self.tests,
                    conclusion=self.conclusion, exceptions=self.exceptions, sections=self.sections, log=self.log,
                    workflow=self.wf, policy=self.policy, scenario=self.scenario, template=self.template,
                    badges=pkg.badges(self.policy, self.scenario), comments=list(self.comments),
                    valuation_basis=getattr(self, "valuation_basis", {}))


DEMO_RESOLUTIONS = [  # (conflict subject, preferred document_id, rationale)
    ("restated_profit FY2026", "TONBO-RHP", "RHP restated summary shows profit Rs508.80 mn; Inc42's Rs362.6 cr is FY26 "
                                            "revenue from operations, mislabelled as profit."),
    ("offer_for_sale_shares offer", "TONBO-RHP", "RHP (10 Oct 2026, tier 1) cover: up to 12,174,046 shares; the Aug 2026 "
                                                 "DRHP's 18,085,246 was revised down."),
    ("total_subscription issue close", "SNAP-CHITTORGARH", "Chittorgarh figure carries a close-of-issue timestamp; the "
                                                           "other has none."),
]


def apply_demo_review(s: Session, reviewer: str = "reviewer_b"):
    """Scripted reviewer decisions for the demo. Every one is an audited human-role action."""
    for subject, doc_id, why in DEMO_RESOLUTIONS:
        exc = next((e for e in s.exceptions if e.subject == subject and e.category == ExceptionCategory.CONFLICTING_VALUE), None)
        if exc is None:
            continue
        field, period = subject.rsplit(" ", 1) if not subject.endswith("issue close") else ("total_subscription", "issue close")
        cands = [r for r in s.store.candidates(field, period) if r.document_id == doc_id]
        if not cands:
            continue
        best = min(cands, key=lambda r: (int(r.source_tier), -r.confidence))
        s.resolve_conflict(exc.exception_id, best.record_id, reviewer, why)


def exception_report_md(res: dict) -> str:
    lines = ["# FolioProof Exception Report", "",
             f"As-of: {res['store'].as_of.isoformat()} | Policy: {res['policy']['policy_version']} | "
             f"Template: {res['template']['label']}", "", f"**{res['conclusion']['text']}**", ""]
    lines += [f"- {r}" for r in res["conclusion"]["reasons"]] + [""]
    if res.get("risk_insights"):
        lines += ["## DCM risk insights (deterministic, from cited filings)", ""] + [f"- {x}" for x in res["risk_insights"]] + [""]
    lines += ["## Exceptions", ""]
    lines += ["| ID | Category | Severity | Subject | Message | Required action | Resolution |", "|---|---|---|---|---|---|---|"]
    for e in res["exceptions"]:
        reso = f"{e.selected_value} - {e.rationale} ({e.resolved_by})" if e.resolved else "OPEN"
        lines.append(f"| {e.exception_id} | {e.category.value} | {e.severity} | {e.subject} | {e.message} | "
                     f"{e.required_action} | {reso} |")
    lines += ["", "## Policy checks", "", "| Rule | Threshold | Actual | Status | Note |", "|---|---|---|---|---|"]
    for t in res["tests"]:
        lines.append(f"| {t.rule} | {t.threshold} | {t.actual_value or 'UNAVAILABLE'} | {t.status.value} | {t.system_note} |")
    sc = res.get("scenario")
    b = res.get("badges") or pkg.badges(res["policy"], sc)
    if sc and b["synthetic_inputs"]:
        lines += ["", f"Synthetic inputs are labelled {sc.get('label')} and are not AU Bank data."]
    return "\n".join(lines)


def run(scenario_on: bool = True, reviewer_verifies: bool = False, demo_review: bool = False,
        template: str = "mainboard") -> dict:
    s = Session(template=template, scenario_on=scenario_on)
    if demo_review:
        apply_demo_review(s)
    if reviewer_verifies:
        for period in ["FY2024", "FY2025", "FY2026"]:
            rec, _ = s.store.resolve("restated_profit", period)
            if rec is not None:
                s.verify_field(rec.record_id, "reviewer_b", f"Checked against {rec.source_file} {rec.page_or_section}")
    s.prepare("analyst_a")
    d = s.as_dict()
    d["session"] = s
    return d
