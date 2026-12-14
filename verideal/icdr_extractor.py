"""Issuer-agnostic extraction from the sections that SEBI ICDR requires in every Red Herring Prospectus.

The rules here key on the mandated structure of an RHP (cover page, Objects of the Issue/Offer, the restated
consolidated statement of profit and loss, the "Other Financial Information" accounting-ratio table, risk-factor
disclosures on customer concentration and operating cash flow) rather than on any one issuer's wording. No issuer
name, industry term or figure appears in a pattern.

Every candidate still goes through `extraction.verify_candidate`: the evidence must be a verbatim quote from the
cited page and must contain the value.
"""
from __future__ import annotations

import re

from .parsing import ParsedDocument

MONTHS = {"june 30": ("Q1", 1), "september 30": ("H1", 1), "december 31": ("9M", 1), "march 31": ("FY", 0)}
NUMX = r"\(?-?[\d,]+\.\d+\)?[#*^]?"
_MN = re.compile(r"(?:₹|Rs\.?|INR)\s*(?:in\s*)?million|in\s*(?:₹|Rs\.?|INR)\s*million", re.I)

# label regex, field, domain, unit (None = INR_mn when the page states ₹ million)
ROWS = [
    (r"(?:I\.\s*)?Revenue\s+from\s+operations", "revenue_from_operations", "financial", None),
    (r"(?:III\.\s*)?Total\s+Incomes?\s*(?:\(\s*I\s*\+\s*II\s*\))?", "total_income", "financial", None),
    (r"(?:IX\.\s*)?(?:Restated\s+)?Profit\s*/?\s*\(\s*loss\s*\)\s*for\s+the\s+(?:period\s*/\s*year|year\s*/\s*period)"
     r"\s*(?:\(\s*[IVX]+\s*-\s*[IVX]+\s*\))?", "restated_profit", "financial", None),
    (r"Profit\s+After\s+Tax\s*\(\s*₹\s*in\s*millions?\s*\)", "restated_profit", "financial", "INR_mn"),
    (r"EBITDA\s*\(\s*(?:₹\s*in\s*million|in\s*₹\s*million|₹\s*million)\s*\)", "ebitda", "financial", "INR_mn"),
    (r"Net\s+worth", "net_worth", "financial", None),
    (r"Return\s+on\s+net\s+worth\s*\(\s*%\s*\)", "ronw_reported", "valuation", "%"),
    (r"Earnings\s+per\s+share\s*\(\s*diluted\s*\)\s*\(\s*in\s*₹\s*\)", "eps_diluted", "financial", "INR"),
    (r"Net\s+cash\s+(?:flows?\s+)?(?:\(\s*used\s+in\s*\)\s*/?\s*)?(?:generated\s+)?(?:from|used\s+in)"
     r"(?:\s*/\s*\(\s*used\s+in\s*\))?\s+operating\s+activities", "operating_cash_flow", "risk", None),
]


def _flat(t: str) -> str:
    return re.sub(r"\s+", " ", t or "")


_STUB = re.compile(r"(?:three|six|nine)\s+months?(?:\s+period)?\s+ended(?:\s+on)?\s+(?:Fiscals?\s+)?"
                   r"(June\s+30|September\s+30|December\s+31),?\s*(20\d\d)", re.I)


def header_periods(text: str) -> list[str] | None:
    """Column periods from a financial table header: an optional interim stub, then fiscal years in print order.

    Uses the last header in `text`, so pass the text that precedes a row. Handles 'March 31, 2026 2025 2024',
    'Fiscal 2026 Fiscal 2025 Fiscal 2024' and the bare-year form 'June 30, 2026 2026 2025 2024'."""
    flat = _flat(text)
    stubs = list(_STUB.finditer(flat))
    stub, rest = None, flat
    if stubs:
        m = stubs[-1]
        tag, add = MONTHS[re.sub(r"\s+", " ", m.group(1).lower())]
        stub = f"{tag}FY{int(m.group(2)) + add}"
        rest = flat[m.end():]
    else:
        mm = list(re.finditer(r"(?:Fiscal|FY|March\s+31,?)\s*20\d\d", flat, re.I))
        if not mm:
            return None
        rest = flat[max(0, mm[0].start() - 1):] if len(mm) < 3 else flat[mm[-3].start():]
    years = re.findall(r"(?:Fiscal\s+|FY\s*|March\s+31,?\s*)(20\d\d)", rest[:300], re.I)
    if len(years) < 2:
        mm = re.match(r"[^\w]*((?:20\d\d[^\w]+){1,3}20\d\d)", rest)
        years = re.findall(r"20\d\d", mm.group(1)) if mm else []
    if len(years) < 2:
        return None
    return ([stub] if stub else []) + [f"FY{y}" for y in years[:3]]


def page_priority(flat: str, field: str) -> int:
    """Prefer the statutory statement or ratio table over summaries, segment splits and subsidiary highlights."""
    low = flat.lower()
    if ("financial highlights" in low and ("subsidiar" in low or "group compan" in low)) or "% of total" in low:
        return -1
    if field in {"revenue_from_operations", "total_income", "restated_profit", "eps_diluted"} and \
            "restated consolidated statement of profit and loss" in low:
        return 3
    if field in {"net_worth", "ronw_reported", "ebitda", "eps_diluted", "restated_profit"} and \
            "accounting ratios" in low and "restated" in low:
        return 3
    if field == "operating_cash_flow" and ("statement of cash flows" in low or "negative cash flow" in low
                                           or "negative net cash flow" in low):
        return 2
    return 1 if "restated" in low else 0


def _clean(v: str) -> str:
    return v.rstrip("#*^").strip()


class ICDRStandardExtractor:
    name = "rule"

    def extract(self, doc: ParsedDocument):
        from .extraction import Candidate

        out = []
        seen: set[tuple[str, str]] = set()
        best: dict[tuple[str, str], tuple[int, object]] = {}

        def add(field, domain, val, unit, period, page, ev, heading="", basis="icdr_standard"):
            if (field, period) in seen:
                return
            seen.add((field, period))
            out.append(Candidate(field, domain, val, unit, period, page, ev, self.name, basis, heading))

        for pg in doc.pages:
            if pg.method != "TEXT_LAYER":
                continue
            flat = _flat(pg.text)

            # ---- cover page / corporate profile ----
            m = re.search(r"OUR PROMOTERS?:\s*([A-Z][A-Z .,'’&-]+?)(?=\s+(?:DETAILS OF THE (?:OFFER|ISSUE)|INITIAL PUBLIC|"
                          r"FOR FURTHER|THIS ISSUE|THE ISSUE))", flat)
            if m:
                add("promoters", "issuer", m.group(1).strip(" ,"), "text", "as at RHP", pg.pdf_page, m.group(0), "COVER PAGE")
            m = re.search(r"name (?:of our Company )?was changed\s+to [“\"]([A-Z][^”\"]{2,100}?Limited)[”\"]", flat)
            if m:
                add("issuer_name", "issuer", m.group(1), "text", "n/a", pg.pdf_page, m.group(0), "CORPORATE PROFILE")
            m = re.search(r"(?:INITIAL PUBLIC OFFER(?:ING)?|PUBLIC (?:ISSUE|OFFER)) OF UP TO \S+ EQUITY SHARES OF FACE VALUE OF "
                          r"(?:Rs\.?|₹)\s*(\d+) EACH", flat, re.I)
            if m:
                add("face_value", "issue", m.group(1), "INR", "offer", pg.pdf_page, m.group(0), "COVER PAGE")
            m = re.search(r"Fresh Issue of up to \S+ Equity Shares(?: of face value of (?:Rs\.?|₹)\s*\d+ each)?,? aggregating up to "
                          r"(?:Rs\.?|₹)\s*([\d,]+\.\d+) million", flat, re.I)
            if m:
                add("fresh_issue_amount", "objects", m.group(1), "INR_mn", "offer", pg.pdf_page, m.group(0), "OBJECTS OF THE ISSUE")

            # ---- risk factor: customer concentration sentence ----
            m = re.search(r"((?:three|six|nine) months.{0,160}?)top (?:10|ten) customers contributed.{0,220}?which constituted "
                          r"((?:[\d.]+\s?%,?\s*(?:and\s+)?){2,4})respectively", flat, re.I)
            if m:
                pers = header_periods(m.group(1) + " " + m.group(0))
                vals = re.findall(r"([\d.]+)\s?%", m.group(2))
                if pers and len(pers) == len(vals):
                    for per, v in zip(pers, vals):
                        add("top10_customer_revenue_pct", "risk", v, "%", per, pg.pdf_page, m.group(0),
                            "RISK FACTORS — Customer concentration")

            # ---- tables printed as label + number sequences (best page per field wins) ----
            mn = bool(_MN.search(flat))
            for label, field, domain, unit in ROWS:
                for rm0 in re.finditer(label, flat, re.I):
                    pers = header_periods(flat[max(0, rm0.start() - 900):rm0.start()])
                    if not pers:
                        continue
                    n = len(pers)
                    rm = re.compile(label + r"\s*[#*]?\s+((?:" + NUMX + r"\s+){" + str(n - 1) + r"}" + NUMX + r")",
                                    re.I).match(flat, rm0.start())
                    if not rm:
                        continue
                    u = unit or ("INR_mn" if mn else "UNKNOWN")
                    pr = page_priority(flat, field)
                    if u == "UNKNOWN" or pr < 0:
                        continue
                    nums = re.findall(NUMX, rm.group(1))
                    for per, num in zip(pers, nums):
                        k = (field, per)
                        if k not in best or pr > best[k][0]:
                            best[k] = (pr, Candidate(field, domain, _clean(num), u, per, pg.pdf_page, rm.group(0),
                                                     self.name, "restated_consolidated" if pr == 3 else "icdr_standard", ""))
                    break
        out += [c for k, (pr, c) in best.items() if k not in seen]
        return out
