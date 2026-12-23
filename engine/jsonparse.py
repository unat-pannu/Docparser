"""JSON / JSON Lines -> datasets, following the same idea as the XML parser:
 - a top-level array of objects                  -> one row per object
 - an object holding array(s) of objects         -> the shallowest such arrays are the records
                                                    (one table per array, named after its key)
 - an object with no such array                  -> the whole file is one row
 - JSON Lines / NDJSON (one object per line)     -> one row per line
Nested objects become columns joined with '_' (address.city -> address_city); lists of plain values are joined
with ', '; lists of objects inside a record become key_1_field, key_2_field, ..."""
import json
import os

MAX_PAIRS = 5000


def _text(path):
    raw = open(path, "rb").read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("JSON file is not valid UTF-8 text")


def _load(path):
    """-> (kind, data) where kind is 'json' or 'lines'."""
    text = _text(path)
    try:
        return "json", json.loads(text)
    except json.JSONDecodeError as first:
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) > 1:
            try:
                return "lines", [json.loads(ln) for ln in lines]
            except json.JSONDecodeError:
                pass
        raise ValueError(f"invalid JSON: {first.msg} (line {first.lineno}, column {first.colno})")


def _scalar(v):
    return ("true" if v else "false") if isinstance(v, bool) else v


def _flat(v, prefix, out):
    if isinstance(v, dict):
        for k, x in v.items():
            _flat(x, f"{prefix}_{k}" if prefix else str(k), out)
    elif isinstance(v, list):
        if not any(isinstance(x, (dict, list)) for x in v):
            out.append((prefix or "value", ", ".join(str(_scalar(x)) for x in v if x is not None)))
        else:
            for i, x in enumerate(v, 1):
                _flat(x, f"{prefix}_{i}" if prefix else f"item_{i}", out)
    else:
        out.append((prefix or "value", _scalar(v)))
    if len(out) > MAX_PAIRS:
        raise ValueError("JSON record has too many distinct values to treat as one row")


def _row(obj, i):
    pairs = []
    _flat(obj, "", pairs)
    return {"pairs": pairs, "source": {"row": i}}


def _rows(items):
    for i, it in enumerate(items, 1):
        yield _row(it, i)


def _find_record_lists(node, key=""):
    """Shallowest lists whose items are all objects. Does not descend into a list once found."""
    if isinstance(node, list):
        return [(key, node)] if node and all(isinstance(x, dict) for x in node) else []
    if not isinstance(node, dict):
        return []
    found = []
    level = [(k, v) for k, v in node.items()]
    found = [(k, v) for k, v in level if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
    if found:
        return found
    for k, v in level:
        if isinstance(v, dict):
            found += _find_record_lists(v, k)
    if found:
        return found
    return []


def parse_json(path, filename=""):
    kind, data = _load(path)
    stem = os.path.splitext(filename)[0] or "JSON"
    if kind == "lines" or isinstance(data, list):
        if not data:
            raise ValueError("JSON file contains no records")
        yield {"name": stem, "rows": _rows(data)}
        return
    if not isinstance(data, dict):
        raise ValueError("JSON file contains only a single value, not records")
    lists = _find_record_lists(data)
    if lists:
        for key, items in lists:
            yield {"name": str(key), "rows": _rows(items)}
        return
    row = _row(data, 1)
    if not row["pairs"]:
        raise ValueError("JSON file contains no values")
    yield {"name": "Document fields", "rows": [row]}
