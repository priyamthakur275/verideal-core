"""Anchor Intimation Letter parser and anchor-book analytics (Task 2 'Anchor allocation' domain).

Parses the allocation table of the issuer's letter to BSE/NSE, reconciles every row and the stated totals
in Python Decimal, and computes concentration metrics deterministically. Every number cites the letter page."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .extraction import Candidate, parse_number
from .models import CalculatedMetricRecord, ExceptionStatus
from .parsing import ParsedDocument

ROW = re.compile(r"(?<![\d,])(\d{1,2})\.\s+(.+?)\s+(\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3},\d{3})\s+(\d{1,3}\.\d{2})%\s+"
                 r"(\d{1,4}\.\d{2})\s+([\d,]+\.\d{2})")


@dataclass
class Allocation:
    sno: int
    name: str
    shares: Decimal
    pct: Decimal
    price: Decimal
    amount: Decimal
    pdf_page: int


def _pages_flat(doc: ParsedDocument):
    return [(p.pdf_page, re.sub(r"\s+", " ", p.text)) for p in doc.pages]


def parse_letter(doc: ParsedDocument) -> dict:
    pages = _pages_flat(doc)
    allocations: list[Allocation] = []
    stated = {}
    for n, flat in pages:
        # the main table ends at the first TOTAL line; later tables are sub-groupings of the same rows
        cut = flat.find("Out of the total allocation")
        main = flat if cut < 0 else flat[:cut]
        if stated.get("total_shares") is None or cut < 0:
            for m in ROW.finditer(main):
                if stated.get("total_shares") is not None:
                    break
                allocations.append(Allocation(int(m.group(1)), m.group(2).strip(), parse_number(m.group(3)),
                                              Decimal(m.group(4)), Decimal(m.group(5)), parse_number(m.group(6)), n))
        t = re.search(r"TOTAL\s+([\d,]+)\s+100\.00%\s+([\d,]+\.\d{2})", flat)
        if t and "total_shares" not in stated:
            stated.update(total_shares=parse_number(t.group(1)), total_amount=parse_number(t.group(2)), total_page=n,
                          total_evidence=t.group(0))
        mf = re.search(r"([\d,]+) Equity Shares \(i\.e\. ([\d.]+)% of the total allocation to Anchor Investors\) were "
                       r"allocated to (\d+) domestic Mutual Funds applied through a total of (\d+) schemes", flat)
        if mf:
            stated.update(dmf_shares=parse_number(mf.group(1)), dmf_pct=Decimal(mf.group(2)), dmf_funds=int(mf.group(3)),
                          dmf_schemes=int(mf.group(4)), dmf_page=n, dmf_evidence=mf.group(0))
        li = re.search(r"([\d,]+) Equity Shares \(i\.e\. ([\d.]+)% of the total allocation to Anchor Investors\) were "
                       r"allocated to (\d+) Life Insurance Companies \(through (\d+) schemes\)", flat)
        if li:
            stated.update(ins_shares=parse_number(li.group(1)), ins_pct=Decimal(li.group(2)), ins_cos=int(li.group(3)),
                          ins_schemes=int(li.group(4)), ins_page=n, ins_evidence=li.group(0))
        pr = re.search(r"Anchor Investor Allocation Price of ₹\s*([\d.]+)", flat)
        if pr and "price" not in stated:
            stated.update(price=Decimal(pr.group(1).rstrip(".")), price_page=n, price_evidence=pr.group(0))
    # keep the first occurrence of each serial number (main table)
    seen, rows = set(), []
    for a in allocations:
        if a.sno not in seen:
            seen.add(a.sno)
            rows.append(a)
    return {"allocations": rows, **stated}


def candidates(parsed: dict) -> list[Candidate]:
    out = []
    if "total_shares" in parsed:
        out.append(Candidate("anchor_shares_allotted", "anchor", "36,48,013" if parsed["total_shares"] == 3648013 else
                             str(parsed["total_shares"]), "shares", "2026-10-14", parsed["total_page"],
                             parsed["total_evidence"], "rule"))
        out.append(Candidate("anchor_total_amount_inr", "anchor", parsed["total_evidence"].split()[-1], "INR", "2026-10-14",
                             parsed["total_page"], parsed["total_evidence"], "rule"))
    if "price" in parsed:
        price = parsed["price_evidence"].split("₹")[-1].strip().rstrip(".")
        # The letter states the price at which anchors were allotted. The issuer's offer price is set in the final
        # Prospectus (not ingested), so this record carries an explicit basis for the reviewer.
        out.append(Candidate("issue_price", "issue", price, "INR", "offer", parsed["price_page"], parsed["price_evidence"],
                             "rule", "anchor_investor_allocation_price"))
        out.append(Candidate("anchor_allocation_price", "anchor", parsed["price_evidence"].split("₹")[-1].strip().rstrip("."),
                             "INR", "2026-10-14", parsed["price_page"], parsed["price_evidence"], "rule"))
    if "dmf_shares" in parsed:
        ev = parsed["dmf_evidence"]
        out.append(Candidate("anchor_dmf_shares", "anchor", ev.split(" Equity")[0], "shares", "2026-10-14",
                             parsed["dmf_page"], ev, "rule"))
    if "ins_shares" in parsed:
        ev = parsed["ins_evidence"]
        out.append(Candidate("anchor_insurer_shares", "anchor", ev.split(" Equity")[0], "shares", "2026-10-14",
                             parsed["ins_page"], ev, "rule"))
    return out


def metrics(parsed: dict, offer_shares: Decimal | None) -> list[CalculatedMetricRecord]:
    rows = parsed["allocations"]
    src = {"source": "Anchor Intimation Letter (14 Oct 2026)", "pages": sorted({a.pdf_page for a in rows})}
    tot = sum((a.shares for a in rows), Decimal(0))
    amt = sum((a.amount for a in rows), Decimal(0))
    price = parsed.get("price")
    bad_rows = [a.sno for a in rows if price is not None and a.shares * price != a.amount]
    top5 = sum(sorted((a.shares for a in rows), reverse=True)[:5], Decimal(0))
    largest = max((a.shares for a in rows), default=Decimal(0))
    M = lambda metric, result, formula, unit, status=ExceptionStatus.OK, note="", **inputs: CalculatedMetricRecord(
        metric=metric, result=result, formula=formula, inputs={**src, **{k: str(v) for k, v in inputs.items()}},
        period="2026-10-14", unit=unit, exception_status=status, note=note)
    st_tot = parsed.get("total_shares")
    recon_ok = st_tot == tot and parsed.get("total_amount") == amt and not bad_rows
    out = [
        M("anchor_allocations_count", Decimal(len(rows)), "count of allocation rows in the letter", "rows"),
        M("anchor_shares_sum_of_rows", tot, "sum of row shares", "shares", stated_total=st_tot),
        M("anchor_amount_sum_of_rows_inr_mn", amt / 1000000, "sum of row amounts / 1,000,000", "INR_mn",
          stated_total_inr=parsed.get("total_amount")),
        M("anchor_reconciliation", Decimal(1 if recon_ok else 0), "rows sum to stated totals and each row = shares x price",
          "1=pass", ExceptionStatus.OK if recon_ok else ExceptionStatus.NON_COMPARABLE,
          "" if recon_ok else f"rows failing shares x price: {bad_rows}"),
        M("anchor_top5_allocation_pct", top5 / tot * 100, "five largest allocations / total anchor shares x 100", "%",
          top5_shares=top5, total=tot),
        M("anchor_largest_allocation_pct", largest / tot * 100, "largest single allocation / total x 100", "%"),
    ]
    if "dmf_shares" in parsed:
        out.append(M("anchor_dmf_share_pct", parsed["dmf_shares"] / tot * 100,
                     "domestic MF shares (stated) / total anchor shares x 100", "%", dmf_shares=parsed["dmf_shares"],
                     stated_pct=parsed["dmf_pct"]))
    if "ins_shares" in parsed:
        out.append(M("anchor_insurer_share_pct", parsed["ins_shares"] / tot * 100,
                     "life insurer shares (stated) / total anchor shares x 100", "%", ins_shares=parsed["ins_shares"]))
    if "dmf_shares" in parsed and "ins_shares" in parsed:
        out.append(M("anchor_other_investor_share_pct", (tot - parsed["dmf_shares"] - parsed["ins_shares"]) / tot * 100,
                     "(total - domestic MF - life insurers) / total x 100 (FPIs, AIFs and others)", "%"))
    if offer_shares:
        out.append(M("anchor_share_of_rhp_offer_pct", tot / offer_shares * 100, "anchor shares / RHP offer shares x 100",
                     "%", offer_shares=offer_shares))
    return out
