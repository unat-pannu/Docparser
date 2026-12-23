"""Background processing of one uploaded file:
Validating... -> Parsing... -> Adding to Database... -> Completed / Completed with issues / Failed.
All-or-nothing per file: if anything fails midway, the file's rows are rolled back and the file is returned
with the reason so it can be handled manually."""
import os

from . import PARSERS, detect_type, ACCEPTED
from .db import utcnow
from .tables import remove_file_rows, store_chunk

CHUNK = 500
MAX_ISSUES = 200


def _set(db, fid, **kw):
    db.files.update_one({"_id": fid}, {"$set": {**kw, "updated_at": utcnow()}})


def process_file(db, fid):
    f = db.files.find_one({"_id": fid})
    if not f:
        return
    remove_file_rows(db, fid)  # makes Retry safe
    issues, tables, stored, flagged, skipped = [], [], 0, 0, 0
    try:
        _set(db, fid, status="Validating...", state="processing", error=None, result=None)
        if not os.path.exists(f["path"]):
            raise ValueError("stored file is missing; please upload it again")
        kind = detect_type(f["path"], f["filename"])
        if kind is None:
            raise ValueError(f"unsupported or corrupt file. Accepted: {ACCEPTED}")

        _set(db, fid, status="Parsing...", kind=kind)
        for ds in PARSERS[kind](f["path"], f["filename"]):
            tid, buf, info_t = None, [], {"name": ds["name"], "table_id": None, "rows": 0, "flagged": 0,
                                          "created": False, "new_columns": []}

            def flush():
                nonlocal tid, buf, stored, flagged, skipped
                if not buf:
                    return
                _set(db, fid, status="Adding to Database...", rows_done=stored)
                tid, info = store_chunk(db, f, tid, ds["name"], buf)
                skipped += len(buf) - info["rows"]
                stored += info["rows"]
                flagged += info["flagged"]
                info_t["rows"] += info["rows"]
                info_t["flagged"] += info["flagged"]
                info_t["created"] = info_t["created"] or info["created"]
                info_t["new_columns"] += info["new"]
                if info["rows"]:
                    info_t["table_id"] = tid
                issues.extend(info["preview"][: max(0, MAX_ISSUES - len(issues))])
                buf = []

            for row in ds["rows"]:
                buf.append(row)
                if len(buf) >= CHUNK:
                    flush()
            flush()
            if info_t["rows"]:
                tables.append(info_t)

        if stored == 0:
            raise ValueError("no structured data found (looked for header rows, 'Label: value' lines, "
                             "tables and XML records)")
        state = "issues" if flagged else "done"
        msg = (f"Stored {stored} row(s) in {len(tables)} table(s). " +
               (f"{flagged} row(s) flagged for manual review." if flagged else "No problems found.") +
               (f" {skipped} empty row(s) skipped." if skipped else ""))
        _set(db, fid, status="Completed with issues" if flagged else "Completed", state=state, message=msg,
             result={"rows": stored, "flagged": flagged, "skipped": skipped, "tables": tables, "issues": issues},
             rows_done=stored)
    except Exception as e:  # noqa: BLE001 - every failure must come back to the user
        remove_file_rows(db, fid)
        err = str(e).replace(f["path"], f["filename"])
        _set(db, fid, status="Failed", state="failed", error=err, message=f"Could not process this file: {err}",
             result=None)
