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
from decimal import Decimal, InvalidOperation

from .parsing import ParsedDocument

MONTH_NAMES = ("january|february|march|april|may|june|july|august|september|october|november|december")
# interim column label from (months in period, period-end month); fiscal year ends March 31
STUB_TAG = {("three", "june"): "Q1", ("three", "september"): "Q2", ("three", "december"): "Q3",
            ("six", "september"): "H1", ("nine", "december"): "9M"}
DEFAULT_TAG = {"june": "Q1", "september": "H1", "december": "9M"}

_CUR = r"(?:₹|Rs\.?|INR)"
_DASH = r"[-–—−]"
_BRACK_NUM = (
    r"(?:"
    + _CUR + r"\s*\(\s*\d[\d,]*(?:\.\d+)?\s*%?\s*\)\s*%?"
    + r"|\(\s*" + _CUR + r"\s*\d[\d,]*(?:\.\d+)?\s*%?\s*\)\s*%?"
    + r"|\(\s*\d[\d,]*(?:\.\d+)?\s*%\s*\)\s*%?"
    + r"|\(\s*\d[\d,]*(?:\.\d+)?\s*\)\s*%"
    + r"|\(\s*(?:\d[\d,]*\.\d+|\d{1,3}(?:,\d{2,3})+|\d{1,3})\s*\)"
    + r")"
)
_PLAIN_NUM = r"(?:" + _DASH + r"\s*)?(?:" + _CUR + r"\s*)?(?:" + _DASH + r"\s*)?\d[\d,]*(?:\.\d+)?%?"
_CORE_PAT = r"(?:" + _BRACK_NUM + r"|" + _PLAIN_NUM + r")"
NUM = _CORE_PAT + r"(?:(?:\^?\(\s*(?:\d{1,2}|[a-z])\s*\))|[#*^@†‡])*"
CELL = r"(?:" + NUM + r"|-)"
LABEL_FN = r"(?:\s*(?:\^?\s*\(\s*(?:[1-9]\d?|[a-z*#])\s*\)|[#*^@†‡]))*?"
_MN = re.compile(r"(?:₹|Rs\.?|INR)\s*(?:in\s*)?millions?|in\s*(?:₹|Rs\.?|INR)\s*millions?", re.I)
_NUM_CORE = re.compile(r"^" + _CORE_PAT, re.I)

# label regex, field, domain, unit (None = INR_mn when the page states ₹ million)
ROWS = [
    (r"(?:I\.\s*)?Revenue\s+from\s+operations", "revenue_from_operations", "financial", None),
    (r"(?:III\.\s*)?Total\s+Incomes?\s*(?:\(\s*I\s*\+\s*II\s*\))?", "total_income", "financial", None),
    (r"(?:[IVX]+\.\s*)?(?:Restated\s+)?(?:Net\s+)?Profit\s*(?:/\s*\(\s*loss\s*\)|\(\s*loss\s*\))?\s*for\s+the\s+(?:period|year)"
     r"(?:\s*/\s*(?:period|year))?(?:\s*\(\s*[IVX]+\s*[-–+]\s*[IVX]+(?:\s*=\s*[IVX]+)?\s*\))?"
     r"(?:\s*\(\s*(?:A|(?:in\s*)?(?:₹|Rs\.?|INR)\s*(?:in\s*)?millions?)\s*\))?",
     "restated_profit", "financial", None),
    (r"(?:[IVX]+\.\s*)?(?:Restated\s+)?(?:Net\s+)?Profit\s*(?:/\s*\(\s*loss\s*\))?\s*after\s+tax"
     r"(?:\s*\(\s*PAT\s*\))?(?:\s*for\s+the\s+(?:period|year)(?:\s*/\s*(?:period|year))?)?"
     r"(?:\s*\(\s*(?:in\s*)?(?:₹|Rs\.?|INR)\s*(?:in\s*)?millions?\s*\))?",
     "restated_profit", "financial", None),
    (r"(?<!Adjusted\s)(?<!\w)EBITDA(?:\s*\(\s*(?:(?:in\s*)?(?:₹|Rs\.?|INR)\s*(?:in\s*)?millions?)\s*\))?",
     "ebitda", "financial", None),
    (r"(?<!Return on )Net\s+worth(?:\s*\(\s*(?:in\s*)?(?:₹|Rs\.?|INR)\s*(?:in\s*)?millions?\s*\))?",
     "net_worth", "financial", None),
    (r"(?:Return\s+on\s+net\s+worth(?:\s*\(\s*[“\"'‘]?RoNW[”\"'’]?\s*\))?|RoNW)\s*\(\s*(?:in\s*)?%\s*\)",
     "ronw_reported", "valuation", "%"),
    (r"(?:Earnings\s+per\s+(?:equity\s+)?share\s*(?:[-–—:]\s*|\(\s*)diluted\s*\)?|"
     r"Diluted\s+(?:(?:earnings|profit\s*/\s*\(?loss\)?|loss)\s*(?:/\s*\(?loss\)?)?\s*per\s+(?:equity\s+)?share"
     r"(?:\s+attributable\s+to\s+(?:the\s+)?owners\s+of\s+(?:the\s+)?(?:Holding\s+Company|Parent(?:\s+Company)?))?"
     r"|EPS))\s*[\(\[]\s*(?:in\s*)?(?:₹|Rs\.?|INR)\s*[\)\]]",
     "eps_diluted", "financial", "INR"),
    (r"(?:[-–—]\s*)?Diluted\s*[\(\[]\s*(?:in\s*)?(?:₹|Rs\.?|INR)\s*[\)\]]", "eps_diluted", "financial", "INR"),
    (r"(?<!anti-)(?:[-–—]\s*)?Diluted\b", "eps_diluted", "financial", "INR"),
    (r"Net\s+cash\s+(?:flows?\s+)?[a-z/(), -]{0,55}?operating\s+activities(?:\s*[-–—]?\s*\(\s*[AI1]\s*\))?",
     "operating_cash_flow", "risk", None),
    (r"Cash\s+(?:and|&)\s+cash\s+equivalents\s+at\s+(?:the\s+)?end\s+of\s+(?:the\s+)?(?:year|period)"
     r"(?:\s*/\s*(?:year|period))?(?:\s*\(\s*refer\s+note\s+\d+\s*\))?",
     "cash_and_cash_equivalents", "financial", None),
]

_TOK = re.compile(
    r"(?P<md>\b(?P<mon>" + MONTH_NAMES + r")\s+\d{1,2},?\s*(?P<y1>20\d\d))"
    r"|(?P<dm>\b\d{1,2}\s+(?P<mon2>" + MONTH_NAMES + r"),?\s*(?P<y3>20\d\d))"
    r"|(?P<fys>\bFiscals\s+(?P<ylist>20\d\d(?:\s*(?:,|and)\s*20\d\d)+))"
    r"|(?P<fy>\b(?:Fiscal|FY|Financial\s+Year)\s*'?(?P<y2>20\d\d))"
    r"|(?P<bare>\b20\d\d\b)", re.I)


def _flat(t: str) -> str:
    return re.sub(r"\s+", " ", t or "")


def _tokens(text: str):
    """Ordered (start, end, period label) tokens; bare years count only right after another date token."""
    out, last_end = [], None
    for m in _TOK.finditer(text):
        if m.group("md") or m.group("dm"):
            is_md = bool(m.group("md"))
            mon = (m.group("mon") if is_md else m.group("mon2")).lower()
            y = int(m.group("y1") if is_md else m.group("y3"))
            is_mar31 = (mon == "march" and (
                re.match(r"\s*31\b", text[m.start("mon") + 5:]) if is_md else re.match(r"31\b", text[m.start("dm"):])
            ))
            if is_mar31:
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
    s = v.strip()
    m = _NUM_CORE.match(s)
    if not m:
        return s
    core = m.group(0)
    if core.endswith("%") and not core.startswith("(") and not re.match(r"^(?:₹|Rs\.?|INR)\s*\(", core, re.I):
        core = core[:-1].rstrip()
    return core


_STMT_BREAK = re.compile(
    r"\b(?:NOTES\s+TO|SIGNIFICANT\s+ACCOUNTING|OTHER\s+FINANCIAL\s+INFORMATION|"
    r"CAPITALISATION\s+STATEMENT|RISK\s+FACTORS|MANAGEMENT['’]S\s+DISCUSSION)\b",
    re.I,
)


_NON_CONSOL_GUARD = re.compile(
    r"(?:interest\s+in\s+(?:a\s+)?(?:joint\s+venture|associate)"
    r"|joint\s+venture\s+company"
    r"|unquoted\s+equity\s+shares\s+of\s+(?:joint\s+venture|associate)"
    r"|summarised\s+(?:restated\s+)?(?:consolidated\s+)?(?:financial\s+information|statement\s+of)"
    r"|revised\s+amount\s+previously\s+reported"
    r"|previously\s+reported\s+(?:audited\s+)?amount"
    r"|material\s+regrouping\s*/?\s*reclassification)",
    re.I,
)


def page_priority(flat: str, field: str) -> int:
    """Prefer the statutory statement or ratio table over summaries, segment splits and subsidiary highlights."""
    low = flat.lower()
    if ("financial highlights" in low and ("subsidiar" in low or "group compan" in low)) or "% of total" in low:
        return -1
    if re.search(r"shareholding pattern of (?!our company)", low):     # another entity's profile and financials
        return -1
    if _NON_CONSOL_GUARD.search(low):
        return -1
    if field in {"revenue_from_operations", "total_income", "restated_profit", "eps_diluted"} and \
            re.search(r"restated\s+(?:consolidated\s+|standalone\s+)?statement\s+of\s+profit\s+and\s+loss", low):
        return 3
    if field in {"net_worth", "ronw_reported", "ebitda", "eps_diluted", "restated_profit"} and \
            "accounting ratios" in low and ("restated" in low or "sebi icdr" in low or "other financial information" in low):
        return 3
    if field in {"operating_cash_flow", "cash_and_cash_equivalents"} and (
            re.search(r"statement\s+of\s+cash\s+flows?\b|cash\s+flow\s+statement", low)
            or "negative cash flow" in low or "negative net cash flow" in low):
        return 2
    return 1 if "restated" in low else 0


def _pos_dec(s: str) -> Decimal | None:
    try:
        v = Decimal((s or "").replace(",", "").strip())
        return v if v > 0 else None
    except InvalidOperation:
        return None


_PB_RANGE_LABELED = re.compile(
    r"(?:Offer\s+|Issue\s+)?Price\s+Band\s*(?:of|is|has\s+been\s+fixed\s+at|:|-|–)?\s*"
    r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*(?:/-)?\s*(?:to|[-–—])\s*"
    r"(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)\s*(?:/-)?(?:\s*per\s+Equity\s+Share)?",
    re.I,
)
_PB_RANGE_PER_SHARE = re.compile(
    r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*(?:/-)?\s*(?:to|[-–—])\s*"
    r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*(?:/-)?\s*per\s+Equity\s+Share",
    re.I,
)
_PB_FLOOR = re.compile(
    r"(?:Floor\s+Price|Lower\s+(?:End|Limit)\s+of\s+(?:the\s+)?Price\s+Band)(?:\s*\([^)]*\))?\s*"
    r"(?:of|is|:|-|–)?\s*(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*(?:/-)?(?!\s*times)",
    re.I,
)
_PB_CAP = re.compile(
    r"(?:Cap\s+Price|Upper\s+(?:End|Limit)\s+of\s+(?:the\s+)?Price\s+Band)(?:\s*\([^)]*\))?\s*"
    r"(?:of|is|:|-|–)?\s*(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*(?:/-)?(?!\s*times)",
    re.I,
)


class ICDRStandardExtractor:
    name = "rule"

    def extract(self, doc: ParsedDocument):
        from .extraction import Candidate

        out = []
        seen: set[tuple[str, str]] = set()
        best: dict[tuple[str, str], tuple[int, object]] = {}
        stmt_ctx: dict | None = None

        def add(field, domain, val, unit, period, page, ev, heading="", basis="icdr_standard"):
            if (field, period) in seen:
                return
            seen.add((field, period))
            out.append(Candidate(field, domain, val, unit, period, page, ev, self.name, basis, heading))

        for pg in doc.pages:
            if pg.method != "TEXT_LAYER":
                continue
            flat = _flat(pg.text)
            low = flat.lower()

            # ---- cover page / corporate profile ----
            m = re.search(r"Corporate Identity Number\s*:?\s*([A-Z]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})", flat, re.I)
            if m:
                add("cin", "issuer", m.group(1), "cin", "n/a", pg.pdf_page, m.group(0), "COVER PAGE")
            m = re.search(
                r"(?:OUR\s+PROMOTERS?\s*:|(?:THE\s+)?PROMOTERS?\s+OF\s+OUR\s+COMPANY\s*(?:IS|ARE|:))\s*"
                r"([A-Z0-9][A-Z0-9 .,'’&()/-]{1,240}?)"
                r"(?=\s+(?:DETAILS OF (?:THE )?(?:OFFER|ISSUE)|INITIAL PUBLIC|PUBLIC (?:ISSUE|OFFER)|"
                r"FOR FURTHER|THIS (?:ISSUE|OFFER)|THE (?:ISSUE|OFFER)|RISKS IN RELATION|GENERAL RISKS)\b)",
                flat,
            )
            if m:
                add("promoters", "issuer", m.group(1).strip(" ,.;:"), "text", "as at RHP", pg.pdf_page, m.group(0), "COVER PAGE")
            # an IPO issuer is a public company: its current name is the last change on the page that is not 'Private Limited'
            names = [x for x in re.finditer(r"name (?:of our Company )?(?:was )?changed\s+to\s+[“\"‘']([A-Z][^”\"’']{2,100}?Limited)[”\"’']", flat)
                     if not re.search(r"\bPrivate\s+Limited$", x.group(1), re.I)]
            m = names[-1] if names else None
            if m:
                add("issuer_name", "issuer", m.group(1), "text", "n/a", pg.pdf_page, m.group(0), "CORPORATE PROFILE")
            if pg.pdf_page <= 5:
                m = re.search(
                    r"certificate of incorporation dated (\d{1,2}(?:st|nd|rd|th)?\s+(?:" + MONTH_NAMES + r"),?\s*\d{4}|(?:"
                    + MONTH_NAMES + r")\s+\d{1,2},?\s*\d{4})",
                    flat, re.I,
                )
                if m:
                    add("incorporation_date", "issuer", m.group(1), "date", "n/a", pg.pdf_page, m.group(0), "CORPORATE PROFILE")
            m = re.search(
                r"(?:INITIAL PUBLIC OFFER(?:ING)?|PUBLIC (?:ISSUE|OFFER)) OF (?:UP TO )?\S+ EQUITY SHARES OF FACE VALUE OF "
                r"(?:Rs\.?|₹|INR)\s*(\d+) EACH", flat, re.I,
            )
            if m:
                add("face_value", "issue", m.group(1), "INR", "offer", pg.pdf_page, m.group(0), "COVER PAGE")
            m = re.search(
                r"Fresh\s+Issue\s+of\s+(?:up\s+to\s+)?\S+\s+Equity\s+Shares"
                r"(?:(?!offer\s+for\s+sale|aggregating)[^.]){0,140}?"
                r"aggregating\s+(?:up\s+)?to\s+(?:Rs\.?|₹|INR)\s*([\d,]+(?:\.\d+)?)\s*million",
                flat, re.I,
            )
            if m:
                add("fresh_issue_amount", "objects", m.group(1), "INR_mn", "offer", pg.pdf_page, m.group(0), "OBJECTS OF THE ISSUE")
            m = re.search(
                r"(?:(?:entirely|only|comprises\s+(?:only\s+)?(?:of\s+)?an|is\s+an|carry\s+out\s+the)\s+)?"
                r"Offer\s+for\s+Sale[^.]{0,200}?"
                r"(our\s+Company\s+will\s+not\s+receive\s+any\s+proceeds\s+from\s+the\s+Offer)(?!\s+for\s+Sale)",
                flat,
                re.I,
            )
            if not m:
                m = re.search(
                    r"(our\s+Company\s+will\s+not\s+receive\s+any\s+proceeds\s+from\s+the\s+Offer)(?!\s+for\s+Sale)"
                    r"(?:.{0,220}?(?:Selling\s+Shareholders?|Offer\s+for\s+Sale))",
                    flat,
                    re.I,
                )
            if m:
                add("fresh_issue_amount", "objects", "0", "INR_mn", "offer", pg.pdf_page, m.group(0)[:200],
                    "OFFER FOR SALE ONLY", basis="pure_ofs_no_company_proceeds")

            # ---- generic SEBI price band (range / floor / cap) ----
            pb_m = _PB_RANGE_LABELED.search(flat) or _PB_RANGE_PER_SHARE.search(flat)
            if pb_m:
                lo_v, hi_v = _pos_dec(pb_m.group(1)), _pos_dec(pb_m.group(2))
                if lo_v is not None and hi_v is not None and lo_v <= hi_v:
                    add("price_band_lower_inr", "issue", pb_m.group(1), "INR", "offer", pg.pdf_page, pb_m.group(0),
                        "PRICE BAND", basis="sebi_price_band_range")
                    add("price_band_upper_inr", "issue", pb_m.group(2), "INR", "offer", pg.pdf_page, pb_m.group(0),
                        "PRICE BAND", basis="sebi_price_band_range")
            else:
                fm, cm = _PB_FLOOR.search(flat), _PB_CAP.search(flat)
                fv = _pos_dec(fm.group(1)) if fm else None
                cv = _pos_dec(cm.group(1)) if cm else None
                if fv is not None and cv is not None and fv <= cv:
                    add("price_band_lower_inr", "issue", fm.group(1), "INR", "offer", pg.pdf_page, fm.group(0),
                        "PRICE BAND", basis="sebi_price_band_floor_cap")
                    add("price_band_upper_inr", "issue", cm.group(1), "INR", "offer", pg.pdf_page, cm.group(0),
                        "PRICE BAND", basis="sebi_price_band_floor_cap")
                elif cv is not None and fm is None:
                    add("price_band_upper_inr", "issue", cm.group(1), "INR", "offer", pg.pdf_page, cm.group(0),
                        "PRICE BAND", basis="sebi_price_band_cap")
                elif fv is not None and cm is None:
                    add("price_band_lower_inr", "issue", fm.group(1), "INR", "offer", pg.pdf_page, fm.group(0),
                        "PRICE BAND", basis="sebi_price_band_floor")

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

            # ---- rolling statement context for two-page split restated statements ----
            mn = bool(_MN.search(flat))
            bad_page = (("financial highlights" in low and ("subsidiar" in low or "group compan" in low))
                        or "% of total" in low
                        or bool(re.search(r"shareholding pattern of (?!our company)", low))
                        or bool(_NON_CONSOL_GUARD.search(low)))
            if bad_page or (stmt_ctx and pg.pdf_page - stmt_ctx["start_page"] > 2):
                stmt_ctx = None
            if not bad_page:
                stmt_pers = header_periods(flat[:1500]) or header_periods(flat[:2500])
                if stmt_pers and re.search(
                    r"(?:summary\s+of\s+)?restated\s+(?:consolidated\s+|standalone\s+)?statement\s+of\s+cash\s+flows?\b",
                    low,
                ):
                    stmt_ctx = {"kind": "cash_flow", "pers": stmt_pers, "mn": mn, "start_page": pg.pdf_page}
                elif stmt_pers and re.search(
                    r"(?:summary\s+of\s+)?restated\s+(?:consolidated\s+|standalone\s+)?statement\s+of\s+profit\s+and\s+loss",
                    low,
                ):
                    stmt_ctx = {"kind": "pnl", "pers": stmt_pers, "mn": mn, "start_page": pg.pdf_page}
                elif stmt_pers and re.search(
                    r"(?:summary\s+of\s+)?restated\s+(?:consolidated\s+|standalone\s+)?statement\s+of\s+(?:assets|balance)",
                    low,
                ):
                    stmt_ctx = {"kind": "balance", "pers": stmt_pers, "mn": mn, "start_page": pg.pdf_page}
                elif stmt_ctx and _STMT_BREAK.search(flat[:500]):
                    stmt_ctx = None

            # ---- tables printed as label + number sequences (best page per field wins) ----
            for label, field, domain, unit in ROWS:
                needs_parent_unit = label == r"(?<!anti-)(?:[-–—]\s*)?Diluted\b"
                is_diluted_subrow = needs_parent_unit or label.startswith(r"(?:[-–—]\s*)?Diluted")
                for rm0 in re.finditer(label, flat, re.I):
                    if is_diluted_subrow:
                        prev = flat[max(0, rm0.start() - 300):rm0.start()].lower()
                        if "earnings per" not in prev:
                            continue
                        if needs_parent_unit and not re.search(
                            r"earnings\s+per\s+(?:equity\s+)?shares?\s*\(\s*(?:in\s*)?(?:₹|rs\.?|inr)\s*\)",
                            prev,
                            re.I,
                        ):
                            continue
                    pr = page_priority(flat, field)
                    if pr < 0:
                        continue
                    ctx_ok = (stmt_ctx is not None
                              and not _STMT_BREAK.search(flat[:rm0.start()]))
                    if pr == 0 and ctx_ok:
                        if stmt_ctx["kind"] == "cash_flow" and field in {"operating_cash_flow", "cash_and_cash_equivalents"}:
                            pr = 2
                        elif stmt_ctx["kind"] == "pnl" and field in {"revenue_from_operations", "total_income", "restated_profit", "eps_diluted"}:
                            pr = 3
                    if pr < 1:
                        continue
                    pers = (header_periods(flat[max(0, rm0.start() - 900):rm0.start()])
                            or header_periods(flat[:min(rm0.start(), 1500)])   # statement pages: header at page top
                            or (stmt_ctx["pers"] if ctx_ok else None))
                    if not pers:
                        continue
                    n = len(pers)
                    rm = re.compile(
                        label + LABEL_FN + r"\s+((?:" + CELL + r"\s+){" + str(n - 1) + r"}" + CELL + r")(?=\s|$)"
                        + r"(?!\s+(?!\(\s*[1-9]\d?\s*\)\s+[A-Za-z])" + CELL + r"(?=\s|$))",
                        re.I,
                    ).match(flat, rm0.start())
                    if not rm:
                        continue
                    from .extraction import parse_number

                    cells = re.findall(CELL, rm.group(1))
                    if len(cells) != n or all(c == "-" for c in cells):
                        continue
                    if any(c != "-" and parse_number(_clean(c), allow_table_parens=True) is None for c in cells):
                        continue
                    eff_mn = mn or (ctx_ok and stmt_ctx["mn"])
                    u = unit or ("INR_mn" if eff_mn else "UNKNOWN")
                    if u == "UNKNOWN":
                        continue
                    if u == "INR_mn" and any("%" in c for c in cells):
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
