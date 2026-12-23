"""Every parser is a generator of *datasets*: {"name": str, "rows": iterable of {"pairs": [(label, value)], "source": {}}}.
 - spreadsheet sheet / CSV: header row = columns, each row = one row
 - JSON / JSON Lines: array of objects = rows (like XML records)
 - XML: the repeating record element = one row each; otherwise the whole file is one row
 - Word / PDF / text: 'Label: value' lines make one row; real tables become tables of rows"""
import os
import zipfile

from .docs import parse_doc, parse_docx, parse_pdf, parse_text
from .sheets import parse_csv, parse_xls, parse_xlsx
from .jsonparse import parse_json
from .xmlparse import parse_xml

PARSERS = {"pdf": parse_pdf, "doc": parse_doc, "docx": parse_docx, "xml": parse_xml,
           "xlsx": parse_xlsx, "xls": parse_xls, "csv": parse_csv, "text": parse_text, "json": parse_json}
STORE_EXT = {"pdf": ".pdf", "doc": ".doc", "docx": ".docx", "xml": ".xml", "xlsx": ".xlsx", "xls": ".xls", "csv": ".csv", "text": ".txt", "json": ".json"}
ACCEPTED = ".doc, .docx, .xml, .json, .jsonl, .pdf, .xlsx, .xls, .csv, .tsv, .txt"

_EXT = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx", ".xml": "xml",
        ".csv": "csv", ".tsv": "csv", ".txt": "text", ".json": "json", ".jsonl": "json", ".ndjson": "json", ".md": "text", ".log": "text"}
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy Word/Excel binary container


def detect_type(path: str, filename: str):
    """Sniff the content first (a misnamed file still works), fall back to the extension."""
    ext = os.path.splitext(filename)[1].lower()
    with open(path, "rb") as f:
        head = f.read(2048)
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(_OLE):
        return {".doc": "doc", ".xls": "xls"}.get(ext)
    if head.startswith(b"{\\rtf") and ext in (".doc", ".rtf"):
        return "doc"
    if head.startswith(b"PK"):
        try:
            names = zipfile.ZipFile(path).namelist()
        except zipfile.BadZipFile:
            return None
        if any(n.startswith("word/") for n in names):
            return "docx"
        if any(n.startswith("xl/") for n in names):
            return "xlsx"
        return None
    if ext in (".json", ".jsonl", ".ndjson"):  # must at least look like JSON; real syntax errors are reported on parse
        return "json" if head.lstrip(b"\xef\xbb\xbf \r\n\t").startswith((b"{", b"[")) or head.startswith((b"\xff\xfe", b"\xfe\xff")) else None
    if head.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<?xml") or ext == ".xml":
        return "xml"
    return _EXT.get(ext)
