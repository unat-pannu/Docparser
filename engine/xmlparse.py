from collections import Counter

from lxml import etree

MAX_PAIRS = 5000


def _walk(path):
    return etree.iterparse(path, events=("start", "end"), resolve_entities=False, no_network=True, load_dtd=False)


def _record_path(path):
    """Pass 1 (constant memory): the shallowest element path that repeats and has children/attributes
    is the 'record' (e.g. /library/book). None when the file is a single record."""
    count, nonleaf, stack = Counter(), set(), []
    for ev, el in _walk(path):
        if ev == "start":
            if stack:
                nonleaf.add("/".join(stack))
            stack.append(etree.QName(el).localname)
            p = "/".join(stack)
            count[p] += 1
            if el.attrib:
                nonleaf.add(p)
        else:
            stack.pop()
            el.clear()
            while el.getprevious() is not None:
                del el.getparent()[0]
    cands = [p for p, c in count.items() if c >= 2 and p in nonleaf]
    return min(cands, key=lambda p: (p.count("/"), -count[p])) if cands else None


def _records(path, rec_path):
    depth, stack, pairs = len(rec_path.split("/")), [], None
    for ev, el in _walk(path):
        if ev == "start":
            stack.append(etree.QName(el).localname)
            if "/".join(stack) == rec_path:
                pairs = []
                pairs.extend((etree.QName(k).localname, v) for k, v in el.attrib.items())
            elif pairs is not None:
                rel = stack[depth:]
                pairs.extend(("_".join([*rel, etree.QName(k).localname]), v) for k, v in el.attrib.items())
            continue
        if pairs is not None and len(stack) > depth:
            text = (el.text or "").strip()
            if text:
                pairs.append(("_".join(stack[depth:]), text))
        if "/".join(stack) == rec_path and pairs is not None:
            if pairs:
                yield {"pairs": pairs, "source": {}}
            pairs = None
        stack.pop()
        el.clear()
        while el.getprevious() is not None:
            del el.getparent()[0]


def _single(path):
    pairs, stack = [], []
    for ev, el in _walk(path):
        if ev == "start":
            stack.append(etree.QName(el).localname)
            pairs.extend((etree.QName(k).localname, v) for k, v in el.attrib.items())
            continue
        text = (el.text or "").strip()
        if text:
            pairs.append((stack[-1], text))
        stack.pop()
        if len(pairs) > MAX_PAIRS:
            raise ValueError("XML file has too many distinct values to treat as one record")
    return pairs


def parse_xml(path, filename=""):
    rec = _record_path(path)
    if rec:
        yield {"name": rec.rsplit("/", 1)[-1], "rows": _records(path, rec)}
        return
    pairs = _single(path)
    if not pairs:
        raise ValueError("XML file contains no values")
    yield {"name": "Document fields", "rows": [{"pairs": pairs, "source": {}}]}
