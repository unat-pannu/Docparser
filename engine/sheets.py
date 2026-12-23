import csv
import datetime as dt
import decimal
import os
import re

from .infer import coerce_cell

_TOTAL = re.compile(r"^\s*(grand\s+|sub\s*-?\s*)?totals?\b", re.I)
SCAN_ROWS = 40  # how far down to look for the real header row


def _cell(v):
    if isinstance(v, dt.time):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, str):
        return v.strip()
    return v


def _filled(vals):
    return sum(1 for v in vals if v not in (None, ""))


def _texty(v):
    return isinstance(v, str) and v != "" and isinstance(coerce_cell(v), str)


def _pick_header(buf):
    """buf = [(row_no, values)] of the first non-empty rows. Titles, 'Generated on ...' lines and blank rows
    above the table are skipped: the header is the first wide row that is mostly text and is followed by data."""
    widest = max(_filled(v) for _, v in buf)
    if widest <= 1:
        return 0
    need = max(2, -(-widest * 6 // 10))
    for i, (_, v) in enumerate(buf[:-1]):
        n = _filled(v)
        if n >= need and sum(_texty(x) for x in v) >= 0.6 * n and _filled(buf[i + 1][1]) >= max(1, n // 2):
            return i
    return 0


def _rows(rows):
    """Header row = the columns. Each later row = one database row. Extra cells beyond the header get col_N names,
    blank/duplicate-looking headers get col_N, and 'Total' footer rows are dropped."""
    it = ((i, [_cell(v) for v in row]) for i, row in enumerate(rows, 1))
    it = ((i, v) for i, v in it if _filled(v))
    buf = []
    for item in it:
        buf.append(item)
        if len(buf) >= SCAN_ROWS:
            break
    if not buf:
        return
    h = _pick_header(buf)
    header = [re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "") else "" for v in buf[h][1]]
    header = [x or f"col_{j + 1}" for j, x in enumerate(header)]

    def body():
        yield from buf[h + 1:]
        yield from it

    for i, vals in body():
        first = next((v for v in vals if v not in (None, "")), None)
        if isinstance(first, str) and _TOTAL.match(first):
            continue
        pairs = [((header[j] if j < len(header) else f"col_{j + 1}"), v) for j, v in enumerate(vals)
                 if j < len(header) or v not in (None, "")]
        yield {"pairs": pairs, "source": {"row": i}}


def parse_xlsx(path, filename=""):
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue  # hidden helper/lookup sheets are not data
            try:
                ws.reset_dimensions()  # some exporters write wrong dimensions
            except Exception:
                pass
            yield {"name": ws.title, "rows": _rows(ws.iter_rows(values_only=True))}
    finally:
        wb.close()


def parse_xls(path, filename=""):
    """Legacy Excel 97-2003 (.xls)."""
    import xlrd

    try:
        wb = xlrd.open_workbook(path, on_demand=True)
    except xlrd.XLRDError as e:
        raise ValueError(f"cannot read this .xls file ({e}); it may be corrupt or password-protected")
    try:
        for sh in wb.sheets():
            if sh.visibility != 0:
                continue

            def rows(sh=sh):
                for r in range(sh.nrows):
                    out = []
                    for c in sh.row(r):
                        if c.ctype == xlrd.XL_CELL_DATE:
                            try:
                                out.append(xlrd.xldate.xldate_as_datetime(c.value, wb.datemode))
                            except Exception:
                                out.append(c.value)
                        elif c.ctype == xlrd.XL_CELL_BOOLEAN:
                            out.append("true" if c.value else "false")
                        elif c.ctype in (xlrd.XL_CELL_ERROR, xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                            out.append(None)
                        elif c.ctype == xlrd.XL_CELL_NUMBER and float(c.value).is_integer():
                            out.append(int(c.value))
                        else:
                            out.append(c.value)
                    yield out

            yield {"name": sh.name, "rows": _rows(rows())}
    finally:
        wb.release_resources()


def parse_csv(path, filename=""):
    """CSV / TSV / semicolon / pipe separated. Tries UTF-8 (with BOM), then Windows-1252, then Latin-1."""
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            with open(path, newline="", encoding=enc) as f:
                sample = f.read(8192)
                f.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                except csv.Error:
                    dialect = csv.excel
                csv.field_size_limit(10_000_000)
                yield {"name": os.path.splitext(filename)[0] or "CSV", "rows": _rows(csv.reader(f, dialect))}
            return
        except UnicodeDecodeError:
            continue
