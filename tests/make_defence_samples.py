"""Creates FICTIONAL defence-style sample reports in ./samples_defence (daily sitreps, activity logs, operations
summary, incident reports, equipment status). Units, places, grids and codes are invented. Contains no real data.
    python tests/make_defence_samples.py"""
import csv, datetime as dt, json, os, random, shutil, subprocess
random.seed(7)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples_defence")
shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
P = lambda n: os.path.join(OUT, n)
UNITS = ["1 Coy", "2 Coy", "3 Coy", "Signals Det", "Engr Det", "Logistics Sec", "Medical Sec"]
SECTORS = ["Sector North-1", "Sector North-2", "Sector East-1", "Sector East-2", "Sector South-1"]
ACT = ["Patrol", "Training", "Maintenance", "Supply Run", "Recce", "Drill", "Radio Check", "Perimeter Check"]
LOC = [f"Grid {random.randint(100,999)}-{random.randint(100,999)}" for _ in range(12)]
D0 = dt.date(2026, 11, 2)

# ---- daily situation reports (Word): header fields + events table
from docx import Document
def sitrep(i, flaw=False):
    d = D0 + dt.timedelta(days=i); doc = Document(); doc.add_heading("DAILY SITUATION REPORT (FICTIONAL SAMPLE)", 1)
    fields = [("Report No", f"SITREP/{d:%Y%m%d}/{i+1:03d}"), ("Date", d.strftime("%d/%m/%Y")), ("Time of Report", "1800 hrs"),
              ("Unit", UNITS[i % 3]), ("Sector", "" if flaw else SECTORS[i % 5]), ("Weather", random.choice(["Clear", "Overcast", "Light rain", "Fog"])),
              ("Personnel Present", str(random.randint(88, 120))), ("Personnel on Leave", str(random.randint(2, 12))),
              ("Overall Status", "Normal"), ("Prepared By", "Duty Officer")]
    for k, v in fields:
        p = doc.add_paragraph(); p.add_run(f"{k}: ").bold = True; p.add_run(v)
    t = doc.add_table(rows=1, cols=5); t.style = "Table Grid"
    for c, h in zip(t.rows[0].cells, ["Time", "Event", "Location", "Personnel Involved", "Status"]): c.text = h
    for j in range(4):
        r = t.add_row().cells
        for c, v in zip(r, [f"{6+j*3:02d}30", random.choice(ACT), random.choice(LOC), str(random.randint(4, 30)) if not (flaw and j == 2) else "several", random.choice(["Completed", "Ongoing", "Completed"])]): c.text = v
    doc.add_paragraph("Remarks: No unusual activity observed.")
    doc.save(P(f"daily_sitrep_day{i+1}.docx"))
for i in range(3): sitrep(i, flaw=(i == 2))
sf = shutil.which("soffice")
if sf:
    subprocess.run([sf, "--headless", "--convert-to", "doc", "--outdir", OUT, P("daily_sitrep_day1.docx")], capture_output=True, timeout=180)
    os.replace(P("daily_sitrep_day1.doc"), P("daily_sitrep_day1_legacy.doc"))

# ---- weekly activity log (Excel): title rows above header, bad rows, TOTAL row
from openpyxl import Workbook
wb = Workbook(); ws = wb.active; ws.title = "Activity Log"
ws.append(["DAILY ACTIVITY LOG - WEEK 45"]); ws.append(["FICTIONAL SAMPLE DATA - NOT REAL"]); ws.append([])
ws.append(["Date", "Time", "Unit", "Activity Type", "Location", "Personnel", "Duration (hrs)", "Status", "Remarks"])
for n in range(42):
    d = D0 + dt.timedelta(days=n // 6)
    row = [d, f"{random.randint(5,20):02d}:{random.choice(['00','15','30','45'])}", random.choice(UNITS), random.choice(ACT), random.choice(LOC),
           random.randint(4, 40), round(random.uniform(0.5, 6), 1), random.choice(["Completed", "Completed", "Ongoing", "Postponed"]), random.choice(["", "", "On schedule", "Delayed - weather"])]
    ws.append(row)
ws["C9"] = None; ws["F14"] = "many"; ws["A20"] = "not a date"; ws["G27"] = "n/a"
ws.append(["TOTAL", None, None, None, None, "=SUM(F5:F46)", None, None, None])
wb.save(P("activity_log_week45.xlsx"))

# ---- daily events (CSV)
with open(P("daily_events.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["Date", "Time", "Event", "Unit", "Location", "Category", "Priority"])
    for n in range(30):
        w.writerow([(D0 + dt.timedelta(days=n // 5)).isoformat(), f"{random.randint(0,23):02d}:{random.choice(['05','20','40'])}", random.choice(["Routine patrol returned", "Supply convoy arrived", "Radio check completed", "Equipment inspection", "Training serial started", "Visitor entry logged"]),
                    random.choice(UNITS), random.choice(LOC), random.choice(["Routine", "Logistics", "Training", "Security"]), random.choice(["Low", "Low", "Medium", "High"]) if n != 11 else ""])

# ---- operations summary (PDF, ruled table)
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
st = getSampleStyleSheet()
rows = [["Op Code", "Phase", "Start", "End", "Units Involved", "Status"]] + [[f"OP-{100+i}", random.choice(["Planning", "Preparation", "Execution", "Review"]), (D0 + dt.timedelta(days=i*3)).strftime("%d/%m/%Y"), (D0 + dt.timedelta(days=i*3+5)).strftime("%d/%m/%Y"), str(random.randint(2, 9)), random.choice(["Completed", "Ongoing", "Planned"])] for i in range(10)]
SimpleDocTemplate(P("operations_summary.pdf"), pagesize=landscape(A4)).build([Paragraph("Operations Summary (FICTIONAL SAMPLE)", st["Heading1"]), Paragraph("Prepared by: Operations Cell", st["Normal"]), Spacer(1, 10),
    Table(rows, style=TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))])

# ---- incident reports (JSON, nested)
inc = []
for i in range(14):
    inc.append({"report_id": f"INC-{200+i}", "reported_at": f"{(D0+dt.timedelta(days=i//3)).isoformat()}T{random.randint(0,23):02d}:{random.choice(['10','30','50'])}:00Z", "unit": random.choice(UNITS) if i != 9 else None,
                "location": {"sector": random.choice(SECTORS), "grid": random.choice(LOC)}, "category": random.choice(["Equipment fault", "Vehicle breakdown", "Communication loss", "Minor injury", "Access control"]),
                "severity": random.choice(["Low", "Medium", "High"]), "personnel_affected": random.randint(0, 5) if i != 4 else "unknown", "actions": ["Reported to duty officer", "Inspection done"][: 1 + i % 2], "resolved": i % 3 != 0})
json.dump({"generated": D0.isoformat(), "reports": inc}, open(P("incident_reports.json"), "w"), indent=2)

# ---- equipment status (XML)
with open(P("equipment_status.xml"), "w") as f:
    f.write("<equipment>")
    for i in range(12):
        f.write(f'<asset id="EQ-{300+i}"><type>{random.choice(["Vehicle","Radio set","Generator","Night-vision","Medical kit"])}</type><unit>{random.choice(UNITS)}</unit><status>{random.choice(["Serviceable","Serviceable","Under repair","Unserviceable"])}</status><last_service>{(D0-dt.timedelta(days=random.randint(5,120))).isoformat()}</last_service><hours_used>{random.randint(10,900) if i!=7 else "check"}</hours_used></asset>')
    f.write("</equipment>")
print("written to", OUT, sorted(os.listdir(OUT)))
