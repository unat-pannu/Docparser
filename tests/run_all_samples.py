"""Uploads every file in ./samples in ONE batch through the real app (in-memory MongoDB) and prints the outcome.
    python tests/run_all_samples.py"""
import contextlib, os, sys, tempfile, time
os.environ.setdefault("MONGO_URI", "mongomock://")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as A


def run_batch(folder="samples"):
    c = A.app.test_client()
    assert c.post("/api/login", json={"username": "admin", "password": "admin123"}).status_code == 200
    with contextlib.ExitStack() as st:
        paths = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(ROOT, folder)) for f in fs]
        files = [(st.enter_context(open(p, "rb")), os.path.basename(p)) for p in sorted(paths)]
        r = c.post("/api/upload", data={"files": files}, content_type="multipart/form-data")
    rejected = {x["filename"]: x["error"] for x in r.json["rejected"]}
    for _ in range(600):
        fl = c.get("/api/files").json["files"]
        if all(f["state"] not in ("queued", "processing") for f in fl):
            break
        time.sleep(0.2)
    return c, {f["filename"]: f for f in fl}, rejected


if __name__ == "__main__":
    c, files, rejected = run_batch(sys.argv[1] if len(sys.argv) > 1 else "samples")
    for n, e in sorted(rejected.items()): print(f"REJECTED  {n:34} {e[:60]}")
    for n, f in sorted(files.items()): print(f"{f['status']:22} {n:34} {(f.get('message') or '')[:95]}")
    print()
    for t in c.get("/api/tables").json["tables"]:
        fl = c.get(f"/api/tables/{t['id']}/rows?status=needs_review&size=200").json
        print(f"TABLE {t['name']:18} rows={t['row_count']:<4} flagged={fl['total']:<3} cols={[x['label'] for x in t['columns']][:7]}")
        for r in fl["rows"][:4]: print("      ⚠", [f["message"] for f in r["flags"]][:2])
