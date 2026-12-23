# Document Parser

Upload many .doc / .docx / XML / JSON (also PDF, XLSX/XLS, CSV/TSV, TXT) files. The app reads each file, **builds table columns from
the data it finds**, and stores the rows in MongoDB. File metadata is not what is stored: the content is. Anything
missing, wrong or unreadable is flagged and returned for manual handling.

## Run
```
pip install -r requirements.txt
# MongoDB must be running (default mongodb://localhost:27017)
python app.py                       # http://127.0.0.1:5000
```
Reading legacy `.doc` needs LibreOffice (preferred: it converts to .docx so tables survive) or `antiword` (macOS `brew install antiword`, Linux `apt install antiword`).

Settings (env vars): `MONGO_URI`, `MONGO_DB`, `SECRET_KEY`, `SESSION_MINUTES` (idle timeout, default 30),
`WORKERS` (parallel file workers, default 4), `UPLOAD_DIR`, `ADMIN_USER`, `ADMIN_PASSWORD`.

First start seeds `admin / admin123` (full access) and `viewer / viewer123` (read-only). Change them:
`flask --app app create-user alice s3cret --role admin`

## How it maps to the requirements
| Req | Where |
|---|---|
| REQ_01 login, logout, session timeout | `app.py` (`/api/login`, `/api/logout`, idle check in `session_guard`) |
| REQ_02 viewer vs full access | `need("admin")` guards every upload/edit/delete route; UI hides those controls for viewers |
| REQ_03 multi-file upload, DB check, format check, live status | `/api/upload` pings the DB, sniffs each file's real format, queues it; status goes `Queued → Validating... → Parsing... → Adding to Database... → Completed / Completed with issues / Failed` |
| REQ_04 parsing + validation | `engine/docs.py, xmlparse.py, sheets.py` produce datasets; `engine/infer.py` flags missing values and wrong types learned from each column's existing data |
| REQ_05 storage + final message | `engine/tables.py` finds a table with matching columns (or creates one, or adds new columns); each file ends with a message plus the list of flagged rows; a file that fails is rolled back entirely and returned with the reason |
| REQ_06 display, filter, search, CRUD | Database tab: table picker, global search, per-column filters (min/max for numbers/dates), sorting, paging, "Needs review" filter, add/edit/delete for full-access users. Editing a flagged row re-validates it |

## Notes
- Validation is learned, not hand-written: a column that is ≥80% numbers makes a text value a "wrong type"; a column
  that is ≥80% filled makes an empty cell "missing". It needs 5+ rows of evidence, so the first rows of a brand-new table are never flagged.
- JSON: an array of objects (or an object containing one, e.g. `{"data": [...]}`) gives one row per object; nested
  objects become `parent_child` columns; JSON Lines (`.jsonl`) gives one row per line. Top-level fields sitting
  next to the records array (e.g. `status`, `count`) are not copied into each row. The whole file is read into memory.
- Thousands of files: files are processed by a worker pool in 500-row batches, and XML is streamed in constant memory.
- Test without MongoDB: `MONGO_URI=mongomock:// python tests/smoke_test.py` (needs `pip install mongomock`).

## Parsing behaviour (what the sample files exercise)
- **Excel / CSV:** the header is found even with title rows or blank rows above it; blank/duplicate headers become `col_N`;
  extra cells beyond the header get `col_N`; `Total` footer rows and hidden sheets are skipped; `.xls`, `.tsv`, `;`/`|`
  delimiters, BOM and Windows-1252/Latin-1 text are handled.
- **Word / .doc:** `Label: value` lines, two-column label/value tables (blank values are kept so they can be flagged as
  missing), and wider tables (header + rows; merged banner rows and repeated header rows are dropped).
- **PDF:** ruled tables, borderless aligned tables and tables that continue across pages are detected; text outside
  tables is scanned for `Label: value`. Prose that merely contains a colon, scanned (image-only) and password-protected
  PDFs are not turned into data; they come back as failed with the reason.
- **Numbers/dates:** `1,20,000`, `1,200.50`, `1.250,50`, `980,00`, `Rs. 5,000`, `₹ 12,50,000`, ISO timestamps with `Z`;
  `05/02/2024` is read day-first (dd/mm/yyyy).
- **Table matching:** a file joins an existing table only if it shares 2+ columns and most of its columns; tables made from
  documents are named after their columns (`Fields: Invoice No, Customer, Total…`).
- Not done: OCR for scanned PDFs, and linking an invoice's line items back to its header fields.

## Sample files and tests
`samples/` holds 43 files: clean, messy, and deliberately bad ones (see `samples/README.md`).
```
python tests/make_samples.py        # (re)generate the samples
python tests/dump_samples.py        # show what the parser extracts from each file (optional filter: pdf, docx, ...)
python tests/test_samples.py        # regression test: every sample must give its expected result
python tests/run_all_samples.py     # upload all samples in one batch and print stored/flagged results
```

## Hosting
The app is a long-running service (it parses files in background threads and saves uploads to disk), so host it
on a platform that runs a normal server process (a VM, or Docker on Render / Railway / Fly.io / your own server).
It does not fit Vercel's serverless functions as built.
```
docker build -t docparser .
docker run -p 8000:8000 -v docparser-data:/data \
  -e MONGO_URI="mongodb+srv://USER:PASS@cluster.example.net/" -e MONGO_DB=docparser \
  -e SECRET_KEY="a-long-random-string" -e ADMIN_PASSWORD="choose-one" -e VIEWER_PASSWORD="choose-one" docparser
```
- Database: any MongoDB (local, your own server, or MongoDB Atlas). Set `MONGO_URI`; the app creates its collections itself.
- Always set `SECRET_KEY`, `ADMIN_PASSWORD` and `VIEWER_PASSWORD`; serve over HTTPS (the Docker image sets `COOKIE_SECURE=1`).
- Keep `/data` (uploaded originals) on a persistent volume, or Retry will not find old files.
- Use a single gunicorn worker (as in the Dockerfile): each worker would start its own parsing pool.
- `samples_defence/` holds fictional defence-style reports for demos; `python tests/make_defence_samples.py` recreates them.
