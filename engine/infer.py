"""Schema-less typing and validation. Columns come from the data itself; the rules below are learned
from the values already in a table (its 'stats'), not from a hand-written schema."""
import datetime as dt
import math
import re
from collections import Counter

MAX_COLS = 200
EMPTY = {"", "-", "--", "n/a", "na", "null", "none", "nil"}
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y",
                "%b %d, %Y", "%d/%m/%y", "%Y/%m/%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]
# thousands groups must be valid: western 1,234,567 or Indian 12,34,567 (last group of 3); 980,00 is NOT a thousands number
_NUM = re.compile(r"^[-+]?(\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})+,\d{3}|\d+)(\.\d+)?$|^[-+]?\.\d+$")
_EU_NUM = re.compile(r"^[-+]?(\d{1,3}(\.\d{3})+|\d+),\d{1,2}$")   # 1.250,50 / 980,00 / 12,5  (decimal comma)
_ISO_DT = re.compile(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)?$")
_DATEISH = re.compile(r"\d")


def safe_col(label) -> str:
    """Mongo-safe, stable column key: 'Reference No.' -> 'reference_no'."""
    return re.sub(r"[^a-z0-9]+", "_", str(label).lower()).strip("_")[:60] or "col"


def is_empty(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip().lower() in EMPTY)


def coerce_cell(v):
    """Raw cell -> float/int/datetime/str, or None when empty. Identifiers (leading zeros, 16+ digits) stay text."""
    if is_empty(v):
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v if not isinstance(v, float) or math.isfinite(v) else str(v)
    if isinstance(v, dt.datetime):
        return v.replace(tzinfo=None)
    if isinstance(v, dt.date):
        return dt.datetime.combine(v, dt.time())
    s = str(v).strip()
    t = re.sub(r"^(rs\.?|inr|usd|eur)\s*", "", s, flags=re.I)
    t = re.sub(r"^([-+]?)\s*[₹$€£]\s*", r"\1", t)
    if _NUM.match(t):
        digits = re.sub(r"\D", "", t)
        plain = "," not in t and "." not in t
        if not (plain and len(digits) > 1 and digits.startswith("0")) and len(digits) <= 15:
            n = t.replace(",", "")
            return float(n) if "." in n else int(n)
        return s
    if _EU_NUM.match(t):
        return float(t.replace(".", "").replace(",", "."))
    if _ISO_DT.match(s):  # incl. 'Z' / offsets -> naive UTC
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
            if d.tzinfo:
                d = d.astimezone(dt.timezone.utc).replace(tzinfo=None)
            return d
        except ValueError:
            pass
    if _DATEISH.search(s) and len(s) <= 30:
        for fmt in DATE_FORMATS:
            try:
                d = dt.datetime.strptime(s, fmt)
            except ValueError:
                continue
            if 1900 <= d.year <= 2100:
                return d
    return s


def vtype(v) -> str:
    if isinstance(v, dt.datetime):
        return "date"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return "num"
    return "str"


def dom_type(st: dict) -> str:
    """The type most of a column's values have, for filters and forms: number | date | text."""
    tot = st.get("num", 0) + st.get("date", 0) + st.get("str", 0)
    if tot and st.get("num", 0) / tot >= 0.8:
        return "number"
    if tot and st.get("date", 0) / tot >= 0.8:
        return "date"
    return "text"


def contribution(data: dict) -> Counter:
    inc = Counter()
    for c, v in data.items():
        inc[f"columns.{c}.n"] += 1
        inc[f"columns.{c}.{vtype(v)}"] += 1
    return inc


def eff_stats(table: dict, adds=(), removes=()):
    """The table's column stats with some rows added and/or removed -> (stats, row count)."""
    stats = {c: {"n": 0, "num": 0, "date": 0, "str": 0, "label": c, **table["columns"].get(c, {})} for c in table["col_order"]}
    for sign, rows in ((1, adds), (-1, removes)):
        for d in rows:
            for c, v in d.items():
                st = stats.setdefault(c, {"n": 0, "num": 0, "date": 0, "str": 0, "label": c})
                st["n"] += sign
                st[vtype(v)] += sign
    return stats, table["row_count"] + len(adds) - len(removes)


def flag_row(stats: dict, n_rows: int, data: dict) -> list:
    """Learned validation. Needs at least 5 rows of evidence, so brand-new tables raise no false alarms.
      missing: column is filled in >= 80% of rows but empty here
      wrong_type: column is >= 80% numbers (or dates) but this value is not"""
    flags = []
    for c, st in stats.items():
        label, v = st.get("label", c), data.get(c)
        if v is None:
            if n_rows >= 5 and st["n"] / n_rows >= 0.8:
                flags.append({"column": c, "code": "missing",
                              "message": f"{label} is missing (it is filled in {round(100 * st['n'] / n_rows)}% of rows)"})
            continue
        tot = st["num"] + st["date"] + st["str"]
        if tot >= 5:
            for t, word in (("num", "a number"), ("date", "a date")):
                if st[t] / tot >= 0.8 and vtype(v) != t:
                    flags.append({"column": c, "code": "wrong_type", "message": f"{label}: '{str(v)[:40]}' is not {word}"})
                    break
    return flags
