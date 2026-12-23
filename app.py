"""Document Parser web app: login + roles, multi-file upload, background parsing, database browser with CRUD.
Run:  python app.py        (needs MongoDB; see README)"""
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from functools import wraps

import click
from bson import ObjectId
from bson.errors import InvalidId
from flask import Flask, abort, jsonify, request, send_from_directory, session
from flask.json.provider import DefaultJSONProvider
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename

from engine import ACCEPTED, detect_type
from engine.db import add_user, db_ok, ensure_setup, get_db, utcnow
from engine.infer import coerce_cell, contribution, dom_type, eff_stats, flag_row
from engine.pipeline import process_file
from engine.tables import remove_file_rows

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", os.path.join(BASE, "uploads"))
SESSION_MINUTES = int(os.environ.get("SESSION_MINUTES", "30"))
os.makedirs(UPLOAD_DIR, exist_ok=True)


class Json(DefaultJSONProvider):
    def default(self, o):
        if isinstance(o, ObjectId):
            return str(o)
        if hasattr(o, "isoformat"):
            return o.isoformat()
        return super().default(o)


app = Flask(__name__, static_folder=os.path.join(BASE, "static"), static_url_path="")
app.json = Json(app)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=1024 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
                  SESSION_COOKIE_SAMESITE="Lax", SESSION_REFRESH_EACH_REQUEST=False)
db = get_db()
pool = ThreadPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4")))


def oid(s):
    try:
        return ObjectId(s)
    except (InvalidId, TypeError):
        abort(404)


# ---------------------------------------------------------------- auth (REQ_01, REQ_02)
@app.before_request
def session_guard():
    """Idle timeout: the session ends SESSION_MINUTES after the user's last action.
    Background status polling (header X-Poll) does not count as activity."""
    if not request.path.startswith("/api/") or request.path == "/api/login":
        return
    if "user" in session:
        if time.time() - session.get("last", 0) > SESSION_MINUTES * 60:
            session.clear()
            return jsonify(error="Your session timed out. Please log in again."), 401
        if not request.headers.get("X-Poll"):
            session["last"] = time.time()


def need(role=None):
    def deco(fn):
        @wraps(fn)
        def inner(*a, **kw):
            if "user" not in session:
                return jsonify(error="Please log in."), 401
            if role == "admin" and session.get("role") != "admin":
                return jsonify(error="Your account has view-only access."), 403
            return fn(*a, **kw)
        return inner
    return deco


@app.post("/api/login")
def login():
    d = request.get_json(silent=True) or {}
    u = db.users.find_one({"username": (d.get("username") or "").strip()})
    if not u or not check_password_hash(u["password"], d.get("password") or ""):
        return jsonify(error="Invalid username or password."), 401
    session.clear()
    session.update(user=u["username"], role=u["role"], last=time.time())
    return jsonify(user=u["username"], role=u["role"], timeout_minutes=SESSION_MINUTES)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
@need()
def me():
    return jsonify(user=session["user"], role=session["role"], timeout_minutes=SESSION_MINUTES)


# ---------------------------------------------------------------- upload (REQ_03)
def run(fid):
    try:
        process_file(db, fid)
    except Exception as e:  # noqa: BLE001
        db.files.update_one({"_id": fid}, {"$set": {"status": "Failed", "state": "failed", "error": str(e)}})


@app.post("/api/upload")
@need("admin")
def upload():
    if not db_ok(db):
        return jsonify(error="Cannot reach the database. Nothing was uploaded; try again shortly."), 503
    files = request.files.getlist("files")
    if not files:
        return jsonify(error="No files received."), 400
    accepted, rejected = [], []
    for fs in files:
        name = fs.filename or "file"
        fid = ObjectId()
        path = os.path.join(UPLOAD_DIR, f"{fid}_{secure_filename(name) or 'file'}")
        fs.save(path)
        size = os.path.getsize(path)
        kind = detect_type(path, name) if size else None
        if kind is None:
            os.remove(path)
            rejected.append({"filename": name, "error": "File is empty." if not size else
                             f"Unsupported or corrupt file format. Accepted: {ACCEPTED}"})
            continue
        db.files.insert_one({"_id": fid, "filename": name, "path": path, "kind": kind, "size": size,
                             "status": "Queued", "state": "queued", "uploaded_by": session["user"],
                             "created_at": utcnow(), "updated_at": utcnow()})
        pool.submit(run, fid)
        accepted.append({"id": fid, "filename": name})
    return jsonify(accepted=accepted, rejected=rejected), 202


@app.get("/api/files")
@need()
def list_files():
    out = list(db.files.find({}, {"path": 0}).sort("created_at", -1).limit(200))
    return jsonify(files=[{**f, "id": f.pop("_id")} for f in out])


@app.post("/api/files/<fid>/retry")
@need("admin")
def retry_file(fid):
    f = db.files.find_one({"_id": oid(fid)})
    if not f:
        abort(404)
    db.files.update_one({"_id": f["_id"]}, {"$set": {"status": "Queued", "state": "queued"}})
    pool.submit(run, f["_id"])
    return jsonify(ok=True)


@app.delete("/api/files/<fid>")
@need("admin")
def delete_file(fid):
    f = db.files.find_one({"_id": oid(fid)})
    if not f:
        abort(404)
    if f.get("state") in ("queued", "processing"):
        return jsonify(error="This file is still being processed."), 409
    remove_file_rows(db, f["_id"])
    db.files.delete_one({"_id": f["_id"]})
    try:
        os.remove(f["path"])
    except OSError:
        pass
    return jsonify(ok=True)


# ---------------------------------------------------------------- data display + CRUD (REQ_06)
def _table(tid):
    t = db.tables.find_one({"_id": oid(tid)})
    if not t:
        abort(404)
    return t


def _meta(t):
    cols = [{"key": c, "label": t["columns"][c]["label"], "type": dom_type(t["columns"][c])} for c in t["col_order"]]
    return {"id": t["_id"], "name": t["name"], "row_count": t["row_count"], "columns": cols,
            "updated_at": t["updated_at"]}


def _row_out(r):
    return {"id": r["_id"], "data": r["data"], "flags": r.get("flags", []), "status": r["status"],
            "source_file": r.get("source_file"), "manual": r.get("manual", False)}


@app.get("/api/tables")
@need()
def tables():
    return jsonify(tables=[_meta(t) for t in db.tables.find().sort("created_at", 1)])


@app.get("/api/tables/<tid>/rows")
@need()
def rows(tid):
    t = _table(tid)
    a = request.args
    q = {"table_id": t["_id"]}
    if a.get("q"):
        q["search_text"] = {"$regex": re.escape(a["q"].strip().lower())}
    if a.get("status") in ("ok", "needs_review"):
        q["status"] = a["status"]
    if a.get("file"):
        q["file_id"] = oid(a["file"])
    for c in t["col_order"]:
        cond = {}
        if a.get(f"f.{c}"):
            cond.update({"$regex": re.escape(a[f"f.{c}"]), "$options": "i"})
        for op, key in (("$gte", "min"), ("$lte", "max")):
            v = coerce_cell(a.get(f"f.{c}.{key}"))
            if v is not None and not isinstance(v, str):
                cond[op] = v
        if cond:
            q[f"data.{c}"] = cond
    sort = a.get("sort")
    key = f"data.{sort}" if sort in t["col_order"] else "created_at"
    size = min(max(int(a.get("size", 50)), 1), 200)
    page = max(int(a.get("page", 1)), 1)
    cur = db.rows.find(q).sort([(key, -1 if a.get("dir") == "desc" else 1), ("_id", 1)])
    return jsonify(table=_meta(t), total=db.rows.count_documents(q), page=page, size=size,
                   rows=[_row_out(r) for r in cur.skip((page - 1) * size).limit(size)])


def _clean(t, raw):
    data = {}
    for c, v in (raw or {}).items():
        if c not in t["col_order"]:
            abort(400, f"Unknown column: {c}")
        v = coerce_cell(v)
        if v is not None:
            data[c] = v
    if not data:
        abort(400, "A row needs at least one value.")
    return data


def _text(data):
    return " ".join(v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v) for v in data.values()).lower()


def _inc(new, old):
    inc = {}
    for d, s in ((new, 1), (old, -1)):
        for k, v in (contribution(d) if d else {}).items():
            inc[k] = inc.get(k, 0) + s * v
    return inc


@app.post("/api/tables/<tid>/rows")
@need("admin")
def create_row(tid):
    t = _table(tid)
    data = _clean(t, (request.get_json(silent=True) or {}).get("data"))
    stats, n = eff_stats(t, adds=[data])
    flags, ts = flag_row(stats, n, data), utcnow()
    r = {"_id": ObjectId(), "table_id": t["_id"], "file_id": None, "source_file": "(manual entry)", "source": {},
         "data": data, "flags": flags, "status": "needs_review" if flags else "ok", "search_text": _text(data),
         "manual": True, "created_at": ts, "updated_at": ts}
    db.rows.insert_one(r)
    db.tables.update_one({"_id": t["_id"]}, {"$inc": {**_inc(data, None), "row_count": 1}, "$set": {"updated_at": ts}})
    return jsonify(_row_out(r)), 201


@app.put("/api/rows/<rid>")
@need("admin")
def update_row(rid):
    r = db.rows.find_one({"_id": oid(rid)})
    if not r:
        abort(404)
    t = _table(r["table_id"])
    data = _clean(t, (request.get_json(silent=True) or {}).get("data"))
    stats, n = eff_stats(t, adds=[data], removes=[r["data"]])
    flags, ts = flag_row(stats, n, data), utcnow()
    upd = {"data": data, "flags": flags, "status": "needs_review" if flags else "ok", "search_text": _text(data),
           "manual": True, "updated_at": ts}
    db.rows.update_one({"_id": r["_id"]}, {"$set": upd})
    db.tables.update_one({"_id": t["_id"]}, {"$inc": _inc(data, r["data"]), "$set": {"updated_at": ts}})
    return jsonify(_row_out({**r, **upd}))


@app.delete("/api/rows/<rid>")
@need("admin")
def delete_row(rid):
    r = db.rows.find_one({"_id": oid(rid)})
    if not r:
        abort(404)
    db.rows.delete_one({"_id": r["_id"]})
    db.tables.update_one({"_id": r["table_id"]}, {"$inc": {**{k: -v for k, v in contribution(r["data"]).items()},
                                                           "row_count": -1}, "$set": {"updated_at": utcnow()}})
    t = db.tables.find_one({"_id": r["table_id"]}, {"row_count": 1})
    if t and t["row_count"] <= 0:
        db.tables.delete_one({"_id": t["_id"]})
    return jsonify(ok=True)


@app.errorhandler(400)
@app.errorhandler(404)
def err(e):
    return jsonify(error=getattr(e, "description", "Error")), e.code


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.cli.command("create-user")
@click.argument("username")
@click.argument("password")
@click.option("--role", type=click.Choice(["admin", "viewer"]), default="viewer")
def create_user(username, password, role):
    """Create or update a user. admin = full access, viewer = read-only."""
    add_user(db, username, password, role)
    print(f"User '{username}' saved with role '{role}'.")


def _startup():
    ensure_setup(db)
    # files left mid-processing by a crash/restart go back in the queue
    for f in db.files.find({"state": {"$in": ["queued", "processing"]}}, {"_id": 1}):
        pool.submit(run, f["_id"])


_startup()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000")), threaded=True)
