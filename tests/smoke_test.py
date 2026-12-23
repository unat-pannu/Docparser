"""End-to-end check against an in-memory MongoDB:  MONGO_URI=mongomock:// python tests/smoke_test.py"""
import io, os, sys, tempfile, time
os.environ.setdefault("MONGO_URI", "mongomock://")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A

def client(user, pw):
    c = A.app.test_client()
    assert c.post("/api/login", json={"username": user, "password": pw}).status_code == 200
    return c

adm, viewer = client("admin", "admin123"), client("viewer", "viewer123")
assert A.app.test_client().post("/api/login", json={"username": "admin", "password": "x"}).status_code == 401
assert A.app.test_client().get("/api/tables").status_code == 401

csv = "Employee ID,Name,Salary,Joined\n" + "\n".join(f"E{i:03d},Person {i},{50000+i*100},2024-01-{i%28+1:02d}" for i in range(10))
csv += "\nE010,Missing Salary,,2024-02-01\nE011,Bad Salary,lots,2024-02-02\n"
xml = "<people>" + "".join(f"<person id='{i}'><name>N{i}</name><city>C{i}</city></person>" for i in range(4)) + "</people>"
from docx import Document
d = Document(); d.add_paragraph("Invoice No: INV-77"); d.add_paragraph("Customer: Acme Ltd"); d.add_paragraph("Total: Rs. 12,500.50")
buf = io.BytesIO(); d.save(buf)

import json
orders = {"status": "ok", "orders": [
    {"order_id": f"O{i}", "customer": {"name": f"Cust {i}", "city": "Pune"}, "tags": ["a", "b"], "paid": i % 2 == 0,
     "total": 100 + i, "items": [{"sku": "X1", "qty": 2}, {"sku": "Y2", "qty": 1}]} for i in range(8)]}
orders["orders"].append({"order_id": "O8", "customer": {"name": "Bad Total", "city": "Pune"}, "total": "n/a"})
lines = "\n".join(json.dumps({"sensor": f"S{i}", "temp": 20 + i, "ok": True}) for i in range(6))
files = [(io.BytesIO(json.dumps(orders).encode()), "orders.json"), (io.BytesIO(lines.encode()), "sensors.jsonl"),
         (io.BytesIO(json.dumps({"title": "Single", "meta": {"author": "Ann", "year": 2020}}).encode()), "single.json"),
         (io.BytesIO(b'{"a": 1,'), "broken.json"), (io.BytesIO(b"hello"), "notjson.json"),
         (io.BytesIO(csv.encode()), "staff.csv"), (io.BytesIO(xml.encode()), "people.xml"),
         (io.BytesIO(buf.getvalue()), "inv.docx"), (io.BytesIO(b"\x00\x01garbage"), "bad.doc"),
         (io.BytesIO(b"<a><b>"), "broken.xml")]
r = adm.post("/api/upload", data={"files": files}, content_type="multipart/form-data")
print("upload", r.status_code, [x["filename"] for x in r.json["rejected"]])
for _ in range(100):
    fl = adm.get("/api/files").json["files"]
    if all(f["state"] not in ("queued", "processing") for f in fl): break
    time.sleep(0.2)
for f in fl: print(f"  {f['filename']:12} {f['status']:24} {f.get('message') or f.get('error')}")

assert viewer.post("/api/upload", data={"files": []}, content_type="multipart/form-data").status_code == 403
tabs = adm.get("/api/tables").json["tables"]
print("tables:", [(t["name"], t["row_count"], [c["label"] for c in t["columns"]]) for t in tabs])
staff = next(t for t in tabs if "Employee ID" in [c["label"] for c in t["columns"]])
r = adm.get(f"/api/tables/{staff['id']}/rows?status=needs_review").json
print("flagged:", [(x["data"].get("name"), [f["message"] for f in x["flags"]]) for x in r["rows"]])
assert r["total"] == 2
byname = {t["name"]: t for t in tabs}
print("json tables:", {n: [c["label"] for c in t["columns"]] for n, t in byname.items() if n in ("orders", "sensors", "Document fields")})
o = byname["orders"]; assert o["row_count"] == 9
orows = adm.get(f"/api/tables/{o['id']}/rows?status=needs_review").json
print("order flags:", [(x["data"]["order_id"], [f["message"] for f in x["flags"]]) for x in orows["rows"]])
assert any(x["data"]["order_id"] == "O8" for x in orows["rows"])
assert adm.get(f"/api/tables/{o['id']}/rows?f.customer_name=cust 3").json["total"] == 1
assert byname["sensors"]["row_count"] == 6
assert adm.get(f"/api/tables/{staff['id']}/rows?q=person 3").json["total"] == 1
assert adm.get(f"/api/tables/{staff['id']}/rows?f.salary.min=50500&f.salary.max=50800").json["total"] == 4
row = r["rows"][0]
up = adm.put(f"/api/rows/{row['id']}", json={"data": {"employee_id": "E010", "name": "Fixed", "salary": "61000", "joined": "2024-02-01"}})
print("after manual fix:", up.json["status"])
assert viewer.put(f"/api/rows/{row['id']}", json={"data": {"name": "x"}}).status_code == 403
assert adm.post(f"/api/tables/{staff['id']}/rows", json={"data": {"name": "New Hire", "salary": "52000"}}).status_code == 201
assert adm.delete(f"/api/rows/{row['id']}").status_code == 200
fid = next(f["id"] for f in fl if f["filename"] == "staff.csv")
assert adm.delete(f"/api/files/{fid}").status_code == 200
print("tables after deleting staff.csv:", [t["name"] for t in adm.get("/api/tables").json["tables"]])
adm.post("/api/logout"); assert adm.get("/api/me").status_code == 401
print("ALL OK")
