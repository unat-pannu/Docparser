"""Generates the sample files in ./samples (clean ones, deliberately messy ones, and bad ones that must be rejected).
    python tests/make_samples.py
.doc files are made by converting .docx with LibreOffice (skipped if it is not installed)."""
import csv, datetime as dt, json, os, shutil, subprocess, sys, tempfile

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")
shutil.rmtree(OUT, ignore_errors=True)
for sub in ("docx", "doc", "excel", "csv", "pdf", "xml", "json", "text", "bad"):
    os.makedirs(os.path.join(OUT, sub), exist_ok=True)
P = lambda *a: os.path.join(OUT, *a)

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Chennai", "Pune", "Hyderabad"]
PEOPLE = [(f"EMP{i:03d}", n, CITIES[i % 6], 40000 + i * 2500, dt.date(2021, 1 + i % 12, 1 + i % 27))
          for i, n in enumerate(["Asha Rao", "Vikram Shah", "Neha Gupta", "Rahul Iyer", "Priya Nair", "Karan Mehta",
                                 "Divya Menon", "Arjun Reddy", "Sneha Kulkarni", "Imran Khan", "Meera Joshi", "Ravi Verma"])]

# ------------------------------------------------------------------ DOCX
from docx import Document
from docx.shared import Pt

def invoice(n, cust, total, tax, items):
    d = Document(); d.add_heading(f"TAX INVOICE", 1)
    for k, v in [("Invoice No", f"INV-2024-{n:04d}"), ("Invoice Date", f"{n % 28 + 1:02d}/03/2024"),
                 ("Customer", cust), ("GSTIN", f"29ABCDE{n:04d}F1Z5"), ("Payment Terms", "Net 30")]:
        p = d.add_paragraph(); r = p.add_run(f"{k}: "); r.bold = True; p.add_run(v)
    t = d.add_table(rows=1, cols=4); t.style = "Table Grid"
    for c, h in zip(t.rows[0].cells, ["Item", "Qty", "Unit Price", "Amount"]): c.text = h
    for it, q, u in items:
        r = t.add_row().cells; r[0].text, r[1].text, r[2].text, r[3].text = it, str(q), f"Rs. {u:,.2f}", f"Rs. {q*u:,.2f}"
    d.add_paragraph(f"Tax (18%): Rs. {tax:,.2f}"); d.add_paragraph(f"Total: Rs. {total:,.2f}")
    return d

for n, (cust, items) in enumerate([("Acme Industries Pvt Ltd", [("Laptop", 2, 55000), ("Mouse", 5, 499.5)]),
                                   ("Globex Corporation", [("Monitor", 3, 12500)]),
                                   ("Initech Solutions", [("Keyboard", 10, 1200), ("Dock", 2, 8800)])], 1):
    tot = sum(q * u for _, q, u in items)
    invoice(n, cust, tot * 1.18, tot * .18, items).save(P("docx", f"invoice_{n}.docx"))

d = Document(); d.add_heading("Employee Onboarding Form", 1)
FORM = [("Full Name", "Asha Rao"), ("Employee ID", "EMP101"), ("Department", "Engineering"), ("Date of Joining", "15 January 2024"),
             ("Email", "asha.rao@example.com"), ("Phone", "+91 98450 12345"), ("Manager", ""), ("Salary", "₹ 12,50,000")]
t = d.add_table(rows=len(FORM), cols=2); t.style = "Table Grid"
for row, (k, v) in zip(t.rows, FORM):
    row.cells[0].text, row.cells[1].text = k, v
d.save(P("docx", "form_two_column_table.docx"))

d = Document(); d.add_paragraph("Quarterly Sales Summary — Q1 FY24")
d.add_paragraph("Prepared by: Finance Team"); d.add_paragraph("Region: South")
t = d.add_table(rows=1, cols=4); t.style = "Table Grid"
for c, h in zip(t.rows[0].cells, ["Product", "Units", "Revenue", "Growth"]): c.text = h
for row in [("Alpha", "120", "1,20,000", "12%"), ("Beta", "85", "85,500", "-3%"), ("Gamma", "n/a", "40,250", "7.5%"), ("Delta", "60", "", "1%")]:
    r = t.add_row().cells
    for c, v in zip(r, row): c.text = v
d.add_paragraph(""); d.add_paragraph("Notes: Gamma units pending reconciliation")
d.save(P("docx", "report_table_with_gaps.docx"))

d = Document()   # messy: values containing colons, bullets, mixed label styles, headers/footers noise
d.add_paragraph("CONFIDENTIAL").runs[0].font.size = Pt(8)
for line in ["Name : Ravi Verma", "Meeting Time: 10:30 AM", "Address: 12 MG Road, Bengaluru: 560001", "• Status = Approved",
             "Amount (INR): 4,500", "Reference No.: REF/2024/778", "see attached for details", "Date: 2024-02-29",
             "A very long sentence that happens to contain a colon: but it is clearly not a field name at all, so skip it please",
             "Contact: ravi@example.com"]:
    d.add_paragraph(line)
d.save(P("docx", "messy_labels.docx"))

d = Document()   # several tables + merged header cell + repeated header row
t = d.add_table(rows=2, cols=3); t.style = "Table Grid"
a = t.cell(0, 0).merge(t.cell(0, 2)); a.text = "Team Roster"
for c, h in zip(t.rows[1].cells, ["Name", "Role", "Location"]): c.text = h
for row in [("Asha", "Lead", "Pune"), ("Vikram", "Dev", "Mumbai"), ("Neha", "QA", "Delhi")]:
    r = t.add_row().cells
    for c, v in zip(r, row): c.text = v
d.add_paragraph("")
t2 = d.add_table(rows=1, cols=3); t2.style = "Table Grid"
for c, h in zip(t2.rows[0].cells, ["Asset", "Tag", "Value"]): c.text = h
for row in [("Laptop", "A-1", "55000"), ("Phone", "A-2", "22000")]:
    r = t2.add_row().cells
    for c, v in zip(r, row): c.text = v
d.save(P("docx", "merged_and_multiple_tables.docx"))

Document().save(P("bad", "empty_document.docx"))

# .doc (real legacy binary, converted)
soffice = shutil.which("soffice")
if soffice:
    for src in ("invoice_1.docx", "report_table_with_gaps.docx"):
        subprocess.run([soffice, "--headless", "--convert-to", "doc", "--outdir", P("doc"), P("docx", src)],
                       capture_output=True, timeout=180)
    for f in os.listdir(P("doc")):
        if f.endswith(".doc"): os.replace(P("doc", f), P("doc", f.replace(".doc", "_legacy.doc")))
    # 2-column form table: LibreOffice flattens python-docx 2-column tables on docx->doc, so build this one from HTML
    h = tempfile.mkdtemp(); hp = os.path.join(h, "form_two_column_table_legacy.html")
    open(hp, "w").write("<html><body><h1>Employee Onboarding Form</h1><table border=1>" + "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in FORM) + "</table></body></html>")
    subprocess.run([soffice, "--headless", "--infilter=HTML (StarWriter)", "--convert-to", "doc:MS Word 97", "--outdir", P("doc"), hp],
                   capture_output=True, timeout=180)
else:
    print("LibreOffice not found: skipping .doc samples", file=sys.stderr)

# ------------------------------------------------------------------ EXCEL
from openpyxl import Workbook
from openpyxl.styles import Font

wb = Workbook(); ws = wb.active; ws.title = "Employees"
ws.append(["Employee ID", "Name", "City", "Salary", "Joined"])
for p in PEOPLE: ws.append(list(p))
ws2 = wb.create_sheet("Departments"); ws2.append(["Dept", "Head", "Budget"])
for r in [("Engineering", "Asha Rao", 5_000_000), ("Sales", "Vikram Shah", 2_500_000), ("HR", "Neha Gupta", 900_000)]: ws2.append(r)
wb.create_sheet("Empty sheet")
wb.save(P("excel", "clean_multi_sheet.xlsx"))

wb = Workbook(); ws = wb.active; ws.title = "Report"      # title rows above the header, blank rows, a TOTAL row at the bottom
ws.append(["ACME Corp — Monthly Sales Report"]); ws.append(["Generated 2024-04-01"]); ws.append([])
ws.append(["Order ID", "Customer", "Amount", "Order Date", "Status"])
for i in range(12): ws.append([f"ORD-{i+1:04d}", PEOPLE[i][1], 1000 + i * 137.5, dt.datetime(2024, 3, 1 + i), "Shipped" if i % 3 else "Pending"])
ws.append(["TOTAL", None, "=SUM(C5:C16)", None, None])
wb.save(P("excel", "title_rows_and_total.xlsx"))

wb = Workbook(); ws = wb.active; ws.title = "Messy"        # missing + wrong values, numbers as text, blank header cell, merged cell
ws.append(["ID", "Name", None, "Amount", "Date"])
ws.append([1, "Alice", "x", "1,200.50", "2024-01-05"]); ws.append([2, "Bob", "y", 950, "05/02/2024"])
ws.append([3, "Carol", "z", "abc", "2024-03-10"]); ws.append([4, None, "w", 400, "not a date"])
ws.append([5, "Eve", "v", None, "2024-05-20"]); ws.append([6, "Frank", "u", 780, "2024-06-01"])
ws.append([7, "Grace", "t", 810, "2024-06-15"]); ws.append([8, "Heidi", "s", "₹ 1,05,000", "2024-07-01"])
ws.merge_cells("A11:B11"); ws["A11"] = "merged note"
wb.save(P("excel", "messy_values.xlsx"))

wb = Workbook(); ws = wb.active; ws.title = "Dup headers"   # duplicate and padded headers
ws.append(["Name ", "name", "Score", "Score", " "]); ws.append(["A", "a", 1, 2, 3]); ws.append(["B", "b", 4, 5, 6])
wb.save(P("excel", "duplicate_headers.xlsx"))

try:
    import xlwt
    x = xlwt.Workbook(); s = x.add_sheet("Legacy")
    for r, row in enumerate([["Item", "Qty", "Price"], ["Pen", 10, 5.5], ["Book", 3, 120.0], ["Bag", 1, 899.0]]):
        for c, v in enumerate(row): s.write(r, c, v)
    x.save(P("excel", "legacy_format.xls"))
except ImportError:
    pass

# ------------------------------------------------------------------ CSV
with open(P("csv", "comma_clean.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["Employee ID", "Name", "City", "Salary"]); [w.writerow(p[:4]) for p in PEOPLE]
with open(P("csv", "semicolon_bom_quotes.csv"), "w", newline="", encoding="utf-8-sig") as f:
    f.write('Order;Customer;Note;Total\n1;"Smith, John";"said ""hi"""; 1.250,50\n2;Maria;;980,00\n3;"Lee; Ann";ok;77\n')
with open(P("csv", "latin1_ragged.csv"), "w", encoding="latin-1") as f:
    f.write("Name,City,Amount\nJosé,São Paulo,100\nRené,Zürich\nÅsa,Malmö,300,extra\n")
with open(P("csv", "tab_separated.tsv"), "w") as f:
    f.write("sku\tname\tprice\nA1\tWidget\t9.99\nB2\tGadget\t19.50\nC3\tGizmo\t5\n")

# ------------------------------------------------------------------ PDF
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

st = getSampleStyleSheet()
def pdf(name, flow): SimpleDocTemplate(P("pdf", name), pagesize=A4).build(flow)
grid = TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)])

pdf("invoice_text_and_table.pdf", [Paragraph("INVOICE", st["Title"]),
    *[Paragraph(f"<b>{k}:</b> {v}", st["Normal"]) for k, v in [("Invoice No", "INV-2024-0042"), ("Customer", "Initech Solutions"),
                                                              ("Invoice Date", "12/03/2024"), ("Total", "Rs. 28,320.00")]],
    Spacer(1, 12), Table([["Item", "Qty", "Rate", "Amount"], ["Keyboard", "10", "1200", "12000"], ["Dock", "2", "8800", "17600"]], style=grid)])
pdf("table_only_report.pdf", [Paragraph("Employee Report", st["Heading1"]),
    Table([["Employee ID", "Name", "City", "Salary"], *[[p[0], p[1], p[2], str(p[3])] for p in PEOPLE[:8]]], style=grid)])
pdf("multi_page_table.pdf", [Paragraph("Long list", st["Heading1"]),
    Table([["Code", "Description", "Price"], *[[f"C{i:03d}", f"Item number {i}", f"{10 + i * 1.5:.2f}"] for i in range(90)]], repeatRows=1, style=grid)])
pdf("form_labels_only.pdf", [Paragraph(l, st["Normal"]) for l in
    ["Patient Name: Meera Joshi", "Age: 34", "Blood Group: O+", "Admission Date: 2024-02-11", "Diagnosis: Seasonal flu", "Doctor: Dr. A. Kumar"]])

pdf("borderless_table.pdf", [Paragraph("Stock Sheet", st["Heading1"]), Paragraph("Warehouse: North Hub", st["Normal"]), Spacer(1, 8),
    Table([["SKU", "Product", "Qty", "Price"], ["A100", "Steel Bolt", "500", "2.50"], ["A101", "Copper Wire", "120", "18.75"],
           ["A102", "Hex Nut", "900", "0.90"], ["A103", "Washer", "1500", "0.35"]])])
pdf("two_column_form_table.pdf", [Paragraph("Registration Form", st["Heading1"]),
    Table([["Applicant Name", "Karan Mehta"], ["Date of Birth", "14 March 1992"], ["City", "Pune"], ["Email", "karan@example.com"], ["Referral Code", ""]], style=grid)])
pdf("prose_with_colons.pdf", [Paragraph(t, st["Normal"]) for t in [
    "Dear customer, please note the following: your account has been updated and all changes are effective immediately.",
    "Reminder: payments are due on the first of every month.",
    "Thank you for banking with us. We look forward to serving you again in the near future."]])

LOREM = ("The committee met on Tuesday to review the proposal in detail. Several members raised concerns about the timeline, "
         "while others argued that the budget was adequate. After a long discussion the chair summarised the main points and "
         "asked the secretary to circulate the minutes before the next meeting, which will take place in the second week of May. ") * 3
pdf("prose_long.pdf", [Paragraph(LOREM, st["BodyText"]) for _ in range(4)])

from reportlab.pdfgen import canvas
c = canvas.Canvas(P("bad", "scanned_image_only.pdf")); c.rect(50, 50, 200, 100, fill=1); c.save()
c = canvas.Canvas(P("bad", "encrypted.pdf")); c.drawString(72, 700, "Secret: 1"); c.save()
try:
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(); [w.add_page(p) for p in PdfReader(P("bad", "encrypted.pdf")).pages]; w.encrypt("hunter2")
    w.write(P("bad", "encrypted.pdf"))
except Exception as e:
    print("encrypt skipped:", e)

# ------------------------------------------------------------------ XML
open(P("xml", "records_with_attributes.xml"), "w").write('<?xml version="1.0"?><library>' + "".join(
    f'<book id="{i}" lang="{"en" if i % 2 else "hi"}"><title>Book {i}</title><author><first>A{i}</first><last>Z{i}</last></author>'
    f'<price currency="INR">{100 + i * 25}</price><published>{2000 + i}-05-01</published></book>' for i in range(1, 9)) + "</library>")
open(P("xml", "namespaced_feed.xml"), "w").write('<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:x="urn:x">'
    "<title>News</title>" + "".join(f"<entry><title>Story {i}</title><x:author>Writer {i}</x:author><updated>2024-04-0{i}T10:00:00Z</updated><summary><![CDATA[Tom & Jerry <b>{i}</b>]]></summary></entry>" for i in range(1, 6)) + "</feed>")
open(P("xml", "single_config.xml"), "w").write('<config env="prod"><server><host>db.internal</host><port>5432</port></server><features><debug>false</debug><retries>3</retries></features></config>')
open(P("xml", "missing_values.xml"), "w").write("<staff>" + "".join(
    f"<member><id>{i}</id><name>{n}</name><age>{a}</age></member>" for i, (n, a) in enumerate(
        [("Ann", "30"), ("Bob", "41"), ("Cy", "29"), ("Di", "35"), ("Ed", "38"), ("Flo", ""), ("Gus", "unknown"), ("", "50")], 1)) + "</staff>")
open(P("bad", "malformed.xml"), "w").write("<root><item>1</item><item>2</root>")

# ------------------------------------------------------------------ JSON
json.dump({"status": "ok", "orders": [{"order_id": f"O{i}", "customer": {"name": PEOPLE[i][1], "city": PEOPLE[i][2]},
           "tags": ["web", "priority"][: i % 3], "paid": i % 2 == 0, "total": 100 + i * 10.5,
           "items": [{"sku": "X1", "qty": 2}, {"sku": "Y2", "qty": 1}]} for i in range(8)]}, open(P("json", "api_response_nested.json"), "w"), indent=2)
open(P("json", "events.jsonl"), "w").write("\n".join(json.dumps({"ts": f"2024-05-0{i}T08:00:00", "user": f"u{i}", "action": "login", "ms": 120 + i}) for i in range(1, 8)))
json.dump([{"id": i, "name": PEOPLE[i][1], "score": s} for i, s in enumerate([88, 92, 79, "n/a", 95, 61, 70, None])], open(P("json", "array_with_gaps.json"), "w"))
open(P("bad", "truncated.json"), "w").write('{"items": [{"a": 1}, {"a": 2')

# ------------------------------------------------------------------ TEXT
open(P("text", "key_value.txt"), "w").write("Passenger: Ravi Verma\nFlight: AI-505\nFrom: BLR\nTo: DEL\nDeparture: 2024-06-01 06:45\nSeat = 14C\nFare (INR): 5,640\n")
open(P("text", "pipe_table.txt"), "w").write("| Name | Dept | Salary |\n|------|------|--------|\n" + "\n".join(f"| {p[1]} | {['Eng','HR','Sales'][i%3]} | {p[3]} |" for i, p in enumerate(PEOPLE[:6])) + "\n")
open(P("text", "tab_table.txt"), "w").write("Name\tDept\tSalary\n" + "\n".join(f"{p[1]}\t{['Eng','HR','Sales'][i%3]}\t{p[3]}" for i, p in enumerate(PEOPLE[:6])) + "\n")
open(P("bad", "prose_no_data.txt"), "w").write("This is just a paragraph of prose without any structured fields in it whatsoever.\nIt rambles on.\n")
open(P("bad", "renamed_binary.doc"), "wb").write(os.urandom(500))
open(P("bad", "zero_bytes.csv"), "wb").close()
print("samples written to", OUT)
