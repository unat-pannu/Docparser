"""Worker-side storage: find or create the table whose columns match a dataset, grow it when new
columns appear, store rows with validation flags, and keep per-column stats up to date."""
import os
import re
import time
from collections import Counter

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from .db import utcnow
from .infer import MAX_COLS, coerce_cell, contribution, eff_stats, flag_row, safe_col


class table_lock:
    """Cross-process lock (a document in MongoDB) so two workers never create duplicate tables."""
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        while True:
            now = utcnow()
            try:
                got = self.db.locks.find_one_and_update(
                    {"_id": "tables", "$or": [{"until": None}, {"until": {"$lt": now}}]},
                    {"$set": {"until": now.replace(microsecond=0) + __import__("datetime").timedelta(seconds=30), "owner": os.getpid()}},
                    upsert=True)
                return self
            except DuplicateKeyError:
                time.sleep(0.05)

    def __exit__(self, *a):
        self.db.locks.update_one({"_id": "tables"}, {"$set": {"until": None}})


def _zero(label):
    return {"label": label, "n": 0, "num": 0, "date": 0, "str": 0}


def add_columns(db, tid, new: dict):
    """Race-safe: $inc by 0 creates counters without overwriting ones another worker just incremented."""
    if not new:
        return
    inc, setl = {}, {}
    for c, label in new.items():
        for k in ("n", "num", "date", "str"):
            inc[f"columns.{c}.{k}"] = 0
        setl[f"columns.{c}.label"] = label
    db.tables.update_one({"_id": tid}, {"$addToSet": {"col_order": {"$each": list(new)}}, "$inc": inc, "$set": setl})


def assign_table(db, cols: dict, name_hint: str):
    """Reuse the existing table whose columns overlap enough (2+ shared columns and Jaccard >= 0.6, or a near-subset of
    3+ columns); otherwise create one. Two datasets that only share generic columns such as id/name stay separate.
    Returns (table, created, new column labels)."""
    A = set(cols)
    with table_lock(db):
        best, best_j = None, 0.0
        for t in db.tables.find({}, {"col_order": 1}):
            B = set(t["col_order"])
            inter = len(A & B)
            if not inter:
                continue
            j = inter / len(A | B)
            if ((inter >= 2 and j >= 0.6) or (inter >= 3 and inter / min(len(A), len(B)) >= 0.8)) and j > best_j:
                best, best_j = t, j
        if best:
            new = {c: l for c, l in cols.items() if c not in set(best["col_order"])}
            if len(best["col_order"]) + len(new) > MAX_COLS:
                raise ValueError(f"table would exceed {MAX_COLS} columns")
            add_columns(db, best["_id"], new)
            return db.tables.find_one({"_id": best["_id"]}), False, list(new.values())
        if name_hint in ("Document fields", "Document table"):  # describe by content, not by a generic label
            labels = list(cols.values())
            name_hint = ("Fields" if name_hint == "Document fields" else "Table") + ": " + ", ".join(labels[:3])[:55] + ("…" if len(labels) > 3 else "")
        n = db.tables.count_documents({"name": {"$regex": f"^{re.escape(name_hint)}( \\(\\d+\\))?$"}})
        ts = utcnow()
        doc = {"_id": ObjectId(), "name": name_hint if n == 0 else f"{name_hint} ({n + 1})", "row_count": 0,
               "col_order": list(cols), "columns": {c: _zero(l) for c, l in cols.items()},
               "created_at": ts, "updated_at": ts}
        db.tables.insert_one(doc)
        return doc, True, list(cols.values())


def store_chunk(db, f, tid, name_hint, chunk):
    """Type, validate and insert a batch of rows. -> (table id, info dict)."""
    parsed, cols = [], {}
    for r in chunk:
        data, seen = {}, Counter()
        for label, raw in r["pairs"]:
            key = safe_col(label)
            seen[key] += 1
            if seen[key] > 1:
                key = f"{key}_{seen[key]}"
            cols.setdefault(key, str(label).strip()[:80] or key)
            v = coerce_cell(raw)
            if v is not None:
                data[key] = v
        if data:
            parsed.append((data, r["source"]))
    if not parsed:
        return tid, {"rows": 0, "flagged": 0, "created": False, "new": [], "preview": []}
    if len(cols) > MAX_COLS:
        raise ValueError(f"too many distinct columns ({len(cols)}); is this really tabular data?")

    created, new_labels = False, []
    if tid is None:
        table, created, new_labels = assign_table(db, cols, name_hint)
        tid = table["_id"]
    else:
        table = db.tables.find_one({"_id": tid})
        new = {c: l for c, l in cols.items() if c not in table["col_order"]}
        if new:
            if len(table["col_order"]) + len(new) > MAX_COLS:
                raise ValueError(f"table would exceed {MAX_COLS} columns")
            add_columns(db, tid, new)
            new_labels = list(new.values())
    table = db.tables.find_one({"_id": tid})  # fresh stats, including columns just added

    stats, n_rows = eff_stats(table, adds=[d for d, _ in parsed])
    ts, rows, flagged, preview = utcnow(), [], 0, []
    for data, source in parsed:
        flags = flag_row(stats, n_rows, data)
        if flags:
            flagged += 1
            for fl in flags:
                if len(preview) < 20:
                    preview.append({"message": fl["message"], "where": source, "table": table["name"]})
        rows.append({"_id": ObjectId(), "table_id": tid, "file_id": f["_id"], "source_file": f["filename"],
                     "source": source, "data": data, "flags": flags,
                     "status": "needs_review" if flags else "ok",
                     "search_text": " ".join(v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v)
                                             for v in data.values()).lower(),
                     "manual": False, "created_at": ts, "updated_at": ts})
    db.rows.insert_many(rows, ordered=False)
    inc = Counter()
    for d, _ in parsed:
        inc.update(contribution(d))
    inc["row_count"] = len(rows)
    db.tables.update_one({"_id": tid}, {"$inc": dict(inc), "$set": {"updated_at": ts}})
    return tid, {"rows": len(rows), "flagged": flagged, "created": created, "new": new_labels, "preview": preview}


def remove_file_rows(db, file_id):
    """Delete a file's rows and take their numbers back out of the table stats (used by Retry and file delete)."""
    per_table = {}
    for r in db.rows.find({"file_id": file_id}, {"table_id": 1, "data": 1}):
        inc = per_table.setdefault(r["table_id"], Counter())
        for k, v in contribution(r["data"]).items():
            inc[k] -= v
        inc["row_count"] -= 1
    db.rows.delete_many({"file_id": file_id})
    for tid, inc in per_table.items():
        db.tables.update_one({"_id": tid}, {"$inc": dict(inc)})
        if (db.tables.find_one({"_id": tid}, {"row_count": 1}) or {}).get("row_count", 1) <= 0:
            db.tables.delete_one({"_id": tid})
