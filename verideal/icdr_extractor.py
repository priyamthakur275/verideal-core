"""Issuer-agnostic extraction from the sections that SEBI ICDR requires in every Red Herring Prospectus.

The rules key on the mandated structure of an RHP (cover page, Objects of the Issue/Offer, the restated consolidated
statements, the "Other Financial Information" accounting-ratio table, risk-factor disclosures on customer concentration
and operating cash flow) rather than on any one issuer's wording. No issuer name, industry term or figure appears in a
pattern; a test enforces that.

Financial tables are read structurally: column periods come from the header tokens nearest the row (dates such as
"March 31, 2026" or "September 30, 2025", "Fiscal 2026", or bare years after an interim date), so 3-, 4- and 5-column
layouts with one or two interim columns are handled. Amounts may be decimal or whole numbers, negative in
parentheses, carry a % sign or a footnote marker, or be a dash for nil (skipped).

Every candidate still goes through `extraction.verify_candidate`: the evidence must be a verbatim quote from the
cited page and must contain the value.
"""
from __future__ import annotations

import re

from .parsing import ParsedDocument

MONTH_NAMES = ("january|february|march|april|may|june|july|august|september|october|november|december")
# interim column label from (months in period, period-end month); fiscal year ends March 31
STUB_TAG = {("three", "june"): "Q1", ("three", "september"): "Q2", ("three", "december"): "Q3",
            ("six", "september"): "H1", ("nine", "december"): "9M"}
DEFAULT_TAG = {"june": "Q1", "september": "H1", "december": "9M"}

NUM = r"\(?-?\d[\d,]*(?:\.\d+)?\)?%?[#*^]?"
CELL = r"(?:" + NUM + r"|-)"
_MN = re.compile(r"(?:₹|Rs\.?|INR)\s*(?:in\s*)?millions?|in\s*(?:₹|Rs\.?|INR)\s*millions?", re.I)

# label regex, field, domain, unit (None = INR_mn when the page states ₹ million)
ROWS = [
    (r"(?:I\.\s*)?Revenue\s+from\s+operations", "revenue_from_operations", "financial", None),
    (r"(?:III\.\s*)?Total\s+Incomes?\s*(?:\(\s*I\s*\+\s*II\s*\))?", "total_income", "financial", None),
    (r"(?:IX\.\s*)?(?:Restated\s+)?Profit\s*/?\s*\(\s*loss\s*\)\s*for\s+the\s+(?:period\s*/\s*year|year\s*/\s*period)"
     r"\s*(?:\(\s*[IVX]+\s*-\s*[IVX]+\s*\))?", "restated_profit", "financial", None),
    (r"Restated\s+profit\s+for\s+the\s+(?:year|period)(?:\s*/\s*(?:year|period))?\s*"
     r"(?:\(\s*A\s*\)|\(\s*in\s*₹\s*millions?\s*\))?", "restated_profit", "financial", None),
    (r"Profit\s+After\s+Tax\s*\(\s*₹\s*in\s*millions?\s*\)", "restated_profit", "financial", "INR_mn"),
    (r"EBITDA\s*\(\s*(?:₹\s*in\s*millions?|in\s*₹\s*millions?|₹\s*millions?)\s*\)", "ebitda", "financial", "INR_mn"),
    (r"Net\s+worth(?:\s*\(\s*(?:in\s*)?₹\s*(?:in\s*)?millions?\s*\))?", "net_worth", "financial", None),
    (r"Return\s+on\s+net\s+worth\s*\(\s*%\s*\)", "ronw_reported", "valuation", "%"),
    (r"(?:Earnings\s+per\s+(?:equity\s+)?share\s*\(\s*diluted\s*\)|Diluted\s+earnings\s+per\s+(?:equity\s+)?share)"
     r"\s*\(\s*in\s*₹\s*\)", "eps_diluted", "financial", "INR"),
    (r"Net\s+cash\s+(?:flows?\s+)?[a-z/() ]{0,45}?operating\s+activities(?:\s*\(\s*A\s*\))?",
     "operating_cash_flow", "risk", None),
]

_TOK = re.compile(
    r"(?P<md>\b(?P<mon>" + MONTH_NAMES + r")\s+\d{1,2},?\s*(?P<y1>20\d\d))"
    r"|(?P<fys>\bFiscals\s+(?P<ylist>20\d\d(?:\s*(?:,|and)\s*20\d\d)+))"
    r"|(?P<fy>\b(?:Fiscal|FY|Financial\s+Year)\s*'?(?P<y2>20\d\d))"
    r"|(?P<bare>\b20\d\d\b)", re.I)


def _flat(t: str) -> str:
    return re.sub(r"\s+", " ", t or "")


def _tokens(text: str):
    """Ordered (start, end, period label) tokens; bare years count only right after another date token."""
    out, last_end = [], None
    for m in _TOK.finditer(text):
        if m.group("md"):
            mon, y = m.group("mon").lower(), int(m.group("y1"))
            if mon == "march" and re.match(r"\s*31", text[m.start("mon") + 5:]):
                out.append((m.start(), m.end(), f"FY{y}"))
            elif mon in DEFAULT_TAG:
                before = text[max(0, m.start() - 160):m.start()].lower()
                words = re.findall(r"\b(three|six|nine)\s+months?", before)
                tag = STUB_TAG.get((words[-1], mon), DEFAULT_TAG[mon]) if words else DEFAULT_TAG[mon]
                out.append((m.start(), m.end(), f"{tag}FY{y + 1}"))
            else:
                continue
        elif m.group("fys"):
            for y in re.findall(r"20\d\d", m.group("ylist")):
                out.append((m.start(), m.end(), f"FY{y}"))
        elif m.group("fy"):
            out.append((m.start(), m.end(), f"FY{m.group('y2')}"))
        elif m.group("bare"):
            if last_end is None or m.start() - last_end > 12:
                continue
            out.append((m.start(), m.end(), f"FY{m.group('bare')}"))
        last_end = m.end()
    return out


def period_list(text: str) -> list[str]:
    """All period labels in a sentence, in order (e.g. 'six months ended September 30, 2026 and Fiscals 2026, 2025 and 2024')."""
    seen, out = set(), []
    for _, _, p in _tokens(_flat(text)):
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def header_periods(text: str) -> list[str] | None:
    """Column periods of the table header nearest the end of `text` (pass the text preceding a row).

    Takes the last cluster of date tokens (gaps of at most 90 characters of header wording between them)."""
    flat = _flat(text)
    toks = _tokens(flat)
    if not toks:
        return None
    cluster = [toks[-1]]
    for t in reversed(toks[:-1]):
        if cluster[0][0] - t[1] > 90:
            break
        cluster.insert(0, t)
    pers, seen = [], set()
    for _, _, p in cluster:
        if p not in seen:
            seen.add(p)
            pers.append(p)
    if len(pers) < 2 or not any(p.startswith("FY") for p in pers):
        return None
    return pers[:5]


def _clean(v: str) -> str:
    return v.rstrip("#*^").rstrip("%").strip()


def page_priority(flat: str, field: str) -> int:
    """Prefer the statutory statement or ratio table over summaries, segment splits and subsidiary highlights."""
    low = flat.lower()
    if ("financial highlights" in low and ("subsidiar" in low or "group compan" in low)) or "% of total" in low:
        return -1
    if re.search(r"shareholding pattern of (?!our company)", low):     # another entity's profile and financials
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
            m = re.search(r"Corporate Identity Number\s*:?\s*([A-Z]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})", flat, re.I)
            if m:
                add("cin", "issuer", m.group(1), "cin", "n/a", pg.pdf_page, m.group(0), "COVER PAGE")
            m = (re.search(r"OUR PROMOTERS?:\s*([A-Z][A-Z .,'’&-]+?)(?=\s+(?:DETAILS OF THE (?:OFFER|ISSUE)|INITIAL PUBLIC|"
                           r"FOR FURTHER|THIS ISSUE|THE ISSUE))", flat)
                 or re.search(r"THE PROMOTERS? OF OUR COMPANY (?:IS|ARE)\s+([A-Z][A-Z .,'’&-]+?)(?=\s+(?:DETAILS OF THE "
                              r"(?:OFFER|ISSUE)|INITIAL PUBLIC|FOR FURTHER|THIS (?:ISSUE|OFFER)|THE (?:ISSUE|OFFER)))", flat))
            if m:
                add("promoters", "issuer", m.group(1).strip(" ,"), "text", "as at RHP", pg.pdf_page, m.group(0), "COVER PAGE")
            # an IPO issuer is a public company: its current name is the last change on the page that is not 'Private Limited'
            names = [x for x in re.finditer(r"name (?:of our Company )?(?:was )?changed\s+to\s+[“\"‘']([A-Z][^”\"’']{2,100}?Limited)[”\"’']", flat)
                     if not re.search(r"\bPrivate\s+Limited$", x.group(1), re.I)]
            m = names[-1] if names else None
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
            m = re.search(r"(?:entirely|only|comprises (?:only )?(?:of )?an) Offer for Sale[^.]{0,120}?"
                          r"(our Company will not receive any proceeds from the Offer)(?!\s+for\s+Sale)", flat, re.I)
            if m:
                add("fresh_issue_amount", "objects", "0", "INR_mn", "offer", pg.pdf_page, m.group(0),
                    "OFFER FOR SALE ONLY", basis="pure_ofs_no_company_proceeds")

            # ---- risk factor: customer concentration, either sentence order ----
            m = re.search(r"((?:three|six|nine) months.{0,160}?)top (?:10|ten) customers contributed.{0,220}?which constituted "
                          r"((?:[\d.]+\s?%,?\s*(?:and\s+)?){2,5})respectively", flat, re.I)
            if m:
                pers, vals = period_list(m.group(1)), re.findall(r"([\d.]+)\s?%", m.group(2))
            else:
                m = re.search(r"top (?:10|ten) customers contributed(?: to)?\s+((?:[\d.]+\s?%,?\s*(?:and\s+)?){2,5})of our "
                              r"(?:total )?revenue from operations (?:in|for|during) the (.{0,200}?),? respectively", flat, re.I)
                pers, vals = (period_list(m.group(2)), re.findall(r"([\d.]+)\s?%", m.group(1))) if m else ([], [])
            if m and pers and len(pers) == len(vals):
                for per, v in zip(pers, vals):
                    add("top10_customer_revenue_pct", "risk", v, "%", per, pg.pdf_page, m.group(0),
                        "RISK FACTORS — Customer concentration")

            # ---- tables printed as label + number sequences (best page per field wins) ----
            mn = bool(_MN.search(flat))
            for label, field, domain, unit in ROWS:
                for rm0 in re.finditer(label, flat, re.I):
                    pers = (header_periods(flat[max(0, rm0.start() - 900):rm0.start()])
                            or header_periods(flat[:min(rm0.start(), 1500)]))   # statement pages: header at page top
                    if not pers:
                        continue
                    n = len(pers)
                    rm = re.compile(label + r"\s*[#*]?\s+((?:" + CELL + r"\s+){" + str(n - 1) + r"}" + CELL + r")(?=\s|$)",
                                    re.I).match(flat, rm0.start())
                    if not rm:
                        continue
                    cells = re.findall(CELL, rm.group(1))
                    if len(cells) != n or all(c == "-" for c in cells):
                        continue
                    # column-count guard: a row with more cells than header periods is misaligned; reject, never truncate
                    if re.match(r"\s+" + CELL + r"(?=\s|$)", flat[rm.end():]):
                        continue
                    u = unit or ("INR_mn" if mn else "UNKNOWN")
                    pr = page_priority(flat, field)
                    # the issuer's own figures come from its restated financial information (or a risk-factor
                    # disclosure); a table on any other page may belong to another entity
                    if u == "UNKNOWN" or pr < 1:
                        continue
                    for per, num in zip(pers, cells):
                        if num == "-":
                            continue
                        k = (field, per)
                        if k not in best or pr > best[k][0]:
                            best[k] = (pr, Candidate(field, domain, _clean(num), u, per, pg.pdf_page, rm.group(0),
                                                     self.name, "restated_consolidated" if pr == 3 else "icdr_standard", ""))
                    break
        out += [c for k, (pr, c) in best.items() if k not in seen]
        return out
