import os
import re
import shutil
import subprocess
import tempfile

from .infer import coerce_cell

# "Label: value", "Label = value", "Label | value" or "Label<TAB>value" at the start of a line.
_LINE = re.compile(r"^\s*[-*•]?\s*([^:=|\t]{1,40}?)\s*[:=|\t]\s*(\S.*?)\s*$")
_KEY_HDR = {"field", "key", "name", "item", "property", "attribute", "label", "parameter", "particulars", "description"}
_VAL_HDR = {"value", "details", "detail", "data", "description", "information", "info", "answer", "response", "entry"}


def _kv(line):
    """'Label: value'. Rejects prose that merely contains a colon: labels with commas or more than 5 words, and values
    that are whole sentences."""
    m = _LINE.match(line)
    if not m:
        return None
    label, value = m.group(1), m.group(2)
    if not re.search(r"[A-Za-z]", label) or len(label.split()) > 5 or "," in label:
        return None
    if value.endswith(".") and len(value.split()) >= 6:
        return None
    return label, value


def _cells(line):
    """3+ cells separated by | or tabs -> a table row, else None."""
    if "|" in line:
        c = [x.strip() for x in line.strip().strip("|").split("|")]
    elif "\t" in line:
        c = [x.strip() for x in line.split("\t")]
    else:
        return None
    return c if len(c) >= 3 else None


# ---------------------------------------------------------------- tables
def _clean_grid(grid):
    rows = [[re.sub(r"\s+", " ", (c or "")).strip() for c in row] for row in grid]
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


def _is_blank(r):
    return not any(r)


def _is_title_row(r):
    """A merged banner such as 'Team Roster' repeated across every cell (or a lone filled cell)."""
    vals = {c for c in r if c}
    return len(r) > 1 and len(vals) == 1


def _header_like(row):
    """Header cells are labels: unique, non-numeric, and mostly digit-free (data rows nearly always carry a number)."""
    cells = [c for c in row if c]
    if len(cells) < 2 or len({c.lower() for c in cells}) != len(cells):
        return False
    if any(not isinstance(coerce_cell(c), str) for c in cells):
        return False
    return sum(1 for c in cells if not re.search(r"\d", c)) >= 0.6 * len(cells)


def _table_dataset(rows, name="Document table"):
    rows = [r for r in _clean_grid(rows) if not _is_blank(r) and not all(re.fullmatch(r"[-:\s]*", c) for c in r)]
    while rows and _is_title_row(rows[0]) and len(rows) > 1:   # banner rows above the real header
        rows.pop(0)
    if len(rows) < 2:
        return None
    first = rows[0]
    if _header_like(first):
        header = [c or f"col_{j + 1}" for j, c in enumerate(first)]
        body = [r for r in rows[1:] if r != first]              # repeated header rows (page breaks)
    else:
        header, body = [f"col_{j + 1}" for j in range(len(first))], rows
    if not body:
        return None
    return {"name": name, "rows": [{"pairs": list(zip(header, r)), "source": {"row": i}} for i, r in enumerate(body, 1)]}


def _kv_dataset(pairs, name="Document fields"):
    return {"name": name, "rows": [{"pairs": pairs, "source": {}}]} if len(pairs) >= 2 else None


def _grids_to_parts(grids):
    """Two-column table = label/value form fields (blank values kept, so they can be flagged as missing);
    wider table = header + rows."""
    pairs, tables = [], []
    for grid in grids:
        grid = _clean_grid(grid)
        width = max((len(r) for r in grid), default=0)
        if width == 2:
            if grid and grid[0][0].lower() in _KEY_HDR and grid[0][1].lower() in _VAL_HDR:
                grid = grid[1:]
            pairs.extend((a, b) for a, b in grid if a and a != b)
        elif (ds := _table_dataset(grid)):
            tables.append(ds)
    return pairs, tables


# ---------------------------------------------------------------- text
def _scan_text(text: str):
    lines, pairs, tables, i = text.splitlines(), [], [], 0
    while i < len(lines):
        cells = _cells(lines[i])
        if cells:
            j, block = i, []
            while j < len(lines) and (c := _cells(lines[j])) and len(c) == len(cells):
                block.append(c)
                j += 1
            if len(block) >= 3 and (ds := _table_dataset(block)):
                tables.append(ds)
                i = j
                continue
        if (p := _kv(lines[i])):
            pairs.append(p)
        i += 1
    return pairs, tables


def datasets_from_text(text: str):
    pairs, tables = _scan_text(text)
    return [d for d in [_kv_dataset(pairs), *tables] if d]


def _need_text(text):
    if not text.strip():
        raise ValueError("document has no readable text (empty or scanned/image-only)")
    return text


# ---------------------------------------------------------------- PDF
_TEXT_TABLE = {"vertical_strategy": "text", "horizontal_strategy": "text", "min_words_vertical": 3,
               "min_words_horizontal": 2, "snap_tolerance": 3, "intersection_tolerance": 5}


def _plausible_grid(g, page_words):
    """Gate for tables found by word alignment (no ruling lines): must be clearly tabular, never prose. Columns cut
    through the middle of words (what happens on paragraphs of text) are rejected."""
    g = _clean_grid(g)
    g = [r for r in g if not _is_blank(r)]
    if len(g) < 3:
        return None
    keep = [j for j in range(len(g[0])) if any(r[j] for r in g)]
    g = [[r[j] for j in keep] for r in g]
    if not 3 <= len(keep) <= 15:
        return None
    cells = [c for r in g for c in r]
    tokens = [t for c in cells for t in c.split()]
    if not tokens or sum(t in page_words for t in tokens) < 0.97 * len(tokens):
        return None
    if sum(1 for c in cells if c) < 0.85 * len(cells) or sum(len(c) for c in cells) / len(cells) > 30:
        return None
    return g


def _merge_page_tables(grids):
    """A table that runs over several pages comes back as one grid per page: join them (repeated headers are dropped)."""
    out, cur = [], None
    for g in (_clean_grid(g) for g in grids):
        g = [r for r in g if not _is_blank(r)]
        if not g:
            continue
        if cur and len(g[0]) == len(cur[0]) and len(cur[0]) > 2 and (g[0] == cur[0] or not _header_like(g[0])):
            cur.extend(g)
        else:
            if cur:
                out.append(cur)
            cur = list(g)
    if cur:
        out.append(cur)
    return out


def _pdf_text_and_tables(path):
    import pdfplumber

    texts, grids = [], []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            found = page.find_tables()
            boxes = [t.bbox for t in found]
            for t in found:
                grids.append(t.extract())
            if not found:  # borderless table: columns found by word alignment, accepted only if clearly tabular
                for t in page.find_tables(_TEXT_TABLE):
                    if (g := _plausible_grid(t.extract(), {w["text"] for w in page.extract_words()})):
                        grids.append(g)
                        boxes.append(t.bbox)
            if boxes:  # text that is not inside a table (the tables are handled as grids)
                page = page.filter(lambda o, b=boxes: o.get("object_type") != "char" or not any(
                    x0 - 1 <= o["x0"] <= x1 + 1 and top - 1 <= o["top"] <= bot + 1 for x0, top, x1, bot in b))
            texts.append(page.extract_text() or "")
    return "\n".join(texts), grids


def parse_pdf(path, filename=""):
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("PDF is password-protected")
    try:
        text, grids = _pdf_text_and_tables(path)
    except Exception:  # pdfplumber missing or choked: plain text extraction still works
        text, grids = "\n".join(p.extract_text() or "" for p in reader.pages), []
    if not text.strip() and not grids:
        raise ValueError("document has no readable text (empty or scanned/image-only)")
    pairs, text_tables = _scan_text(text)
    gpairs, gtables = _grids_to_parts(_merge_page_tables(grids))
    yield from [d for d in [_kv_dataset(pairs + gpairs), *gtables, *text_tables] if d]


# ---------------------------------------------------------------- Word
def parse_docx(path, filename=""):
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(path)
    pairs, grids, any_text = [], [], False
    for child in doc.element.body.iterchildren():  # paragraphs and tables, in document order
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, doc).text
            any_text = any_text or bool(text.strip())
            if (p := _kv(text)):
                pairs.append(p)
        elif tag == "tbl":
            grid = [[c.text for c in row.cells] for row in Table(child, doc).rows]
            any_text = any_text or any(any(c.strip() for c in r) for r in grid)
            grids.append(grid)
    _need_text("x" if any_text else "")
    gpairs, tables = _grids_to_parts(grids)
    yield from [d for d in [_kv_dataset(pairs + gpairs), *tables] if d]


def _find_soffice():
    for name in ("soffice", "libreoffice"):
        if shutil.which(name):
            return shutil.which(name)
    mac = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    return mac if os.path.exists(mac) else None


def _soffice_convert(soffice, src, fmt, workdir):
    subprocess.run([soffice, f"-env:UserInstallation=file://{workdir}/profile", "--headless",
                    "--convert-to", fmt, "--outdir", workdir, src], capture_output=True, timeout=180)
    out = os.path.splitext(src)[0] + "." + fmt.split(":")[0]
    return out if os.path.exists(out) else None


def _antiword_text(path):
    antiword = shutil.which("antiword")
    if antiword:
        for args in (["-m", "UTF-8.txt"], []):
            r = subprocess.run([antiword, *args, path], capture_output=True, timeout=120)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.decode("utf-8", "replace")
    return None


def parse_doc(path, filename=""):
    """Legacy .doc. Preferred route: LibreOffice converts it to .docx so tables survive and then the .docx parser
    runs. Fallback: antiword text (tables come out pipe-separated)."""
    soffice = _find_soffice()
    if soffice:
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "in.doc")
            shutil.copy(path, src)
            out = _soffice_convert(soffice, src, "docx", d)
            if out:
                parts = list(parse_docx(out))
                yield from parts
                return
    text = _antiword_text(path)
    if text:
        yield from datasets_from_text(_need_text(text))
        return
    if not soffice and not shutil.which("antiword"):
        raise RuntimeError("Reading .doc files needs LibreOffice or antiword installed on the worker machine "
                           "(macOS: brew install antiword). Install one, then press Retry.")
    raise ValueError("could not read this .doc file (corrupt or password-protected?)")


def parse_text(path, filename=""):
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    yield from datasets_from_text(_need_text(text))
