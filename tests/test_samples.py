"""Regression test: every file in ./samples must give the expected outcome.   python tests/test_samples.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_all_samples import run_batch
from engine.infer import coerce_cell as cc
import datetime as dt

# --- value typing
assert cc("980,00") == 980.0 and cc("1.250,50") == 1250.5 and cc("1,20,000") == 120000 and cc("₹ 12,50,000") == 1250000
assert cc("Rs. 28,320.00") == 28320.0 and cc("007") == "007" and cc("2024-04-01T10:00:00Z") == dt.datetime(2024, 4, 1, 10)
assert cc("15 January 2024") == dt.datetime(2024, 1, 15) and cc("n/a") is None and cc("  ") is None

c, files, rejected = run_batch()
bad = []
def check(cond, msg):
    if not cond: bad.append(msg)

# --- must be rejected at upload
for n in ("renamed_binary.doc", "zero_bytes.csv"): check(n in rejected, f"{n} should be rejected at upload")
# --- must fail with a useful reason (returned for manual handling)
FAIL = {"empty_document.docx": "no readable text", "scanned_image_only.pdf": "no readable text", "encrypted.pdf": "password",
        "malformed.xml": "mismatch", "truncated.json": "invalid JSON", "prose_no_data.txt": "no structured data",
        "prose_long.pdf": "no structured data", "prose_with_colons.pdf": "no structured data"}
for n, why in FAIL.items():
    f = files.get(n); check(f and f["state"] == "failed" and why in f["error"], f"{n}: expected failure containing {why!r}, got {f and f['status']} {f and f.get('error')}")
# --- rows stored per file
ROWS = {"comma_clean.csv": 12, "clean_multi_sheet.xlsx": 15, "title_rows_and_total.xlsx": 12, "legacy_format.xls": 3,
        "tab_separated.tsv": 3, "semicolon_bom_quotes.csv": 3, "latin1_ragged.csv": 3, "duplicate_headers.xlsx": 2,
        "messy_values.xlsx": 9, "multi_page_table.pdf": 90, "borderless_table.pdf": 4, "table_only_report.pdf": 8,
        "invoice_text_and_table.pdf": 3, "two_column_form_table.pdf": 1, "form_labels_only.pdf": 1,
        "invoice_1.docx": 3, "invoice_1_legacy.doc": 3, "form_two_column_table.docx": 1, "form_two_column_table_legacy.doc": 1,
        "report_table_with_gaps.docx": 5, "report_table_with_gaps_legacy.doc": 5, "merged_and_multiple_tables.docx": 5,
        "messy_labels.docx": 1, "api_response_nested.json": 8, "events.jsonl": 7, "array_with_gaps.json": 8,
        "records_with_attributes.xml": 8, "namespaced_feed.xml": 5, "single_config.xml": 1, "missing_values.xml": 8,
        "key_value.txt": 1, "pipe_table.txt": 6, "tab_table.txt": 6}
for n, k in ROWS.items():
    f = files.get(n); got = f and f.get("result") and f["result"]["rows"]
    check(got == k, f"{n}: expected {k} rows, got {got} ({f and f['status']} {f and f.get('error')})")
# --- validation flags
check(files["messy_values.xlsx"]["result"]["flagged"] == 3, "messy_values.xlsx should flag 3 rows")
check(files["missing_values.xml"]["result"]["flagged"] == 3, "missing_values.xml should flag 3 rows (blank age, text age, blank name)")
for n, f in files.items():
    if f["state"] == "issues" and n not in ("messy_values.xlsx", "missing_values.xml", "array_with_gaps.json"):
        bad.append(f"{n}: unexpected flags {f['message']}")
# --- tables: generic id/name data from different sources must not be merged; names describe content
tabs = c.get("/api/tables").json["tables"]
check(not any({"score", "age"} <= {x["key"] for x in t["columns"]} for t in tabs), "json (score) and xml (age) tables were merged")
check(not any(t["name"].startswith("Document ") for t in tabs), "generic table names leaked through")
check(len(tabs) >= 20, f"expected 20+ tables, got {len(tabs)}")

print(f"{len(files)} files processed, {len(rejected)} rejected at upload, {len(tabs)} tables")
if bad:
    print("FAILURES:"); [print("  -", b) for b in bad]; sys.exit(1)
print("ALL SAMPLE CHECKS PASSED")
