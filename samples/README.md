# Sample files

Upload any of these (or the whole folder) on the Upload tab. `python tests/make_samples.py` regenerates them.

| Folder | File | What it tests |
|---|---|---|
| docx | invoice_1/2/3.docx | `Label: value` header fields + a line-items table (3 invoices -> rows join the same tables) |
| docx | form_two_column_table.docx | two-column form table, one blank field (Manager), Indian-rupee amount |
| docx | report_table_with_gaps.docx | header fields + table with `n/a` and blank cells |
| docx | messy_labels.docx | colons inside values, bullets, `=`, sentences that must NOT become fields |
| docx | merged_and_multiple_tables.docx | merged banner row above the header; two tables in one file |
| doc | *_legacy.doc | real binary .doc versions (needs LibreOffice or antiword) |
| excel | clean_multi_sheet.xlsx | two sheets (one table each) + an empty sheet |
| excel | title_rows_and_total.xlsx | title lines above the header, a TOTAL row at the bottom |
| excel | messy_values.xlsx | text in numeric column, bad date, missing name, blank header, a note row, Indian number format |
| excel | duplicate_headers.xlsx | duplicate / blank-after-trim headers |
| excel | legacy_format.xls | old Excel 97-2003 format |
| csv | comma_clean.csv, tab_separated.tsv | plain CSV, tab-separated |
| csv | semicolon_bom_quotes.csv | `;` delimiter, UTF-8 BOM, quoted commas, European decimals (`1.250,50`) |
| csv | latin1_ragged.csv | Windows/Latin-1 accents, short row, row with an extra cell |
| pdf | invoice_text_and_table.pdf | text fields + ruled table |
| pdf | table_only_report.pdf, multi_page_table.pdf | ruled table; 90-row table spanning pages with repeated header |
| pdf | borderless_table.pdf | table with no lines (columns found by alignment) |
| pdf | two_column_form_table.pdf, form_labels_only.pdf | form as a 2-column table; form as `Label: value` lines |
| pdf | prose_with_colons.pdf, prose_long.pdf | must NOT produce data (prose) |
| xml | records_with_attributes.xml, namespaced_feed.xml | repeating records, attributes, nesting, namespaces, CDATA |
| xml | single_config.xml, missing_values.xml | one-record file; blank / text values in a numeric column |
| json | api_response_nested.json, events.jsonl, array_with_gaps.json | nested API response, JSON Lines, null / "n/a" gaps |
| text | key_value.txt, pipe_table.txt, tab_table.txt | `Label: value` text, pipe table, tab table |
| bad | empty_document.docx, scanned_image_only.pdf, encrypted.pdf | fail with a reason (no text / password) |
| bad | malformed.xml, truncated.json, prose_no_data.txt | fail with a reason (syntax error / no structured data) |
| bad | renamed_binary.doc, zero_bytes.csv | rejected at upload |
