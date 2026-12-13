# Investigation Workbench

A single-investigator desktop workflow for exploring logs, reproducing queries in VS Code and recording findings. The browser talks to a Python process on this computer. No package installation, API key or external lookup is required.

## Start here

**Launch with Start Workbench.cmd.** Opening index.html directly cannot connect to the case database. If a tab loses its connection, reopen the launcher and use the new tab. Keep the command window open while investigating. Harbor automatically links the bundled practice folder unless you already linked another folder.

1. Extract the whole ZIP if using the download. On Windows, double-click **Start Workbench.cmd**. Alternatively run `python workbench.py` in this folder. Use Python 3.11 or newer with SQLite JSON support. The optional native folder picker uses Tk. Pasting a folder path works without Tk.
2. Keep the console open. If the browser does not open, copy the printed loopback URL. Stop with Ctrl+C in that console. Reopen with the same launcher next time.
3. Use **New case** to open **Harbor** and try the bundled synthetic logs in [Exercises](EXERCISES.md), or link your own log folder in **Sources**.
4. **Scan folder**, review the list and choose **Import selected**.
5. In **Explore**, select a file and add filters or search. Choose **Pivot by** or click **Group** beside a column heading. Click a group to drill into its records or click a column name to sort.
6. **View SQL / Python** exposes the query for the whole result. Practice mode lets you work first. Save frequently used queries. Open a saved query against its original source versions or rerun against all active files. Recheck the scope when switching.
7. **Add to evidence** commits checked rows across pages. With no boxes checked it commits every matching event across all pages and groups. Drill into a group first to commit just that group. Record what happened separately from your assessment and alternatives.
8. In **Evidence registry**, inspect the committed records, reopen the broader query, revise the judgment and export. CSV is a summary. Full JSON includes the revisions, source references, query, exact membership SQL and supporting records. A revision keeps the same supporting records. Commit a new finding for new evidence and cross-reference its ID in notes.

## Compare records across logs

Click a numbered row to open the **Record details** sidebar. Click **Pin #…** above the record, then open another row from any imported log in the case. The sidebar aligns the fields in a table, marks rows with differing values, and shows the original records under **Show original**. A dash marks a field absent from that source record, and **(empty)** marks an empty value.

Pins stay in view as you change sources, filters, pages or pivots. **Record details** reopens a closed sidebar. Pins are scoped to the current case and browser tab session. **Add pinned to evidence** commits exactly those pinned records, including their original source versions. Use **Add this record to evidence** for just the inspected row.

## Recognize source fields

Explore defaults to **Original fields** when the query covers one source version and uses normalized columns across sources. In a single-source view, use **Fields** to switch to the normalized layout. Filter, sort, group, or drill down on an original field the same way you would on a normalized one. JSON paths use dots for nested keys and brackets for array positions. The original record is available in the sidebar.

**Choose columns** saves a layout for the source version when viewing original fields, or for the case when viewing normalized fields. Query exports use the case database's field identifiers even when the grid shows a source header. For example, grouping the IIS `sc-status` header reads that key from the stored field data.

Use **Log field guide** in Explore to see recognition clues, what each log family can establish, and where to look next. The [Rowan case](examples/rowan/README.md) uses synthetic activity in recognizable identity, web server, app, endpoint, flow, DNS, and proxy schemas.

## Reproduce in VS Code

The database path appears below the workspace. Open that SQLite file read-only with your preferred SQLite extension and run the downloaded SQL. The query includes all pages. Checkbox selections apply only when committing evidence. For the exact subset, use the finding's committed records or its members_sql in the JSON export.

Download the Python script, open it in VS Code and run it with the Python interpreter. It defaults to the current case path. To use a copied database instead, run the following in the script directory.

```powershell
python investigation.py "C:\path\to\case_copy.sqlite3"
```

The script checks the stored source identifiers and hash metadata, calculates results in Python, compares every output row with SQL and emits JSON Lines. Both paths use the same imported records. Agreement tests the query logic. Spot-check original fields and the parsing separately. Scripts contain local paths, search terms and source details. Review before sharing.

## What gets counted

- A pivot counts matching event rows. An audit record can summarize multiple operations. Counts alone cannot establish unique messages or bytes transferred.
- Search is one literal substring across normalized fields, source filename and record contents. It folds ASCII case. Filters combine with AND. Equality is exact. Extra fields compare as text, so numeric-looking values can sort lexically. For numeric sums, cast in your own SQL after checking the field.
- Time is UTC. ISO date filters start at midnight. For an inclusive full day use an upper bound such as 2026-07-12T23:59:59.999999Z. Source timestamps with no zone remain blank unless the format establishes UTC, as W3C IIS does. Undated transcript turns remain searchable.
- Generic normalization is best effort. Check original names under extra fields. JSON array positions are zero-based. Text line numbers are one-based. Some JSON envelopes are reserialized for display. Original bytes remain in the case.
- An IP or client match is a pivot. Document separately what connects it to an operator.

## Source handling

Scan checks top-level files on demand. Supported inputs are W3C logs with a #Fields header, CSV, TSV, JSON objects or arrays, JSONL and NDJSON. Use UTF-8 or BOM-marked UTF-16. Extract archives separately. There is no recursive scan, arbitrary SQLite import or custom mapping wizard in this version.

The filename identifies a source within a case. A changed hash produces a separate version on import. Reimporting the same version avoids duplicate rows. A missing file remains available and active in the case. Linking another folder does not clear prior imports. Use a fresh case for unrelated material. Renaming a file or importing overlapping exports under different names can double-count events. Review file scope before drawing conclusions.

**Verify archive** checks stored original bytes against their recorded SHA-256 hashes and checks database integrity. Scan compares files currently on disk. Neither establishes custody before ingestion or protects against someone editing the database and its hashes. Keep original evidence and an independent acquisition record.

## Storage, privacy and recovery

The default Windows directory is `%LOCALAPPDATA%\InvestigationWorkbench`. Override with WORKBENCH_HOME before launch if needed. Use a private local folder outside live sync. Each case is a separate SQLite file. Case databases, backups and exports contain sensitive plaintext. Apply your organization's storage, access, encryption and retention controls. The server listens on IPv4 loopback only. Use on a trusted single-user machine. Do not expose it through a tunnel or shared network.

**Back up case** creates a consistent SQLite snapshot in the backups subfolder. Copy snapshots to approved protected storage. To restore, stop the app and copy a backup into the case directory under a fresh filename such as case_Restored.sqlite3. Relaunch and select Restored. Preserve the original database. The registry export alone is insufficient for a full restore.

This release targets modest local cases. Imports read each file into memory. Large pivots, Python verification and full JSON exports can use substantial memory. Use one app instance per case. Browser downloads and clipboard copies leave the workspace.

New registry IDs start at E001 within each case. Prefix cross-references with the case or legacy register name.

## Preparing a repository

Keep the repository to source files, documentation, tests and synthetic fixtures. The Harbor fixture lives in `practice/activity.csv`, and its synthetic follow-up lives in `follow_up/change.jsonl`. The Rowan demo is bundled under `examples/rowan`. Keep local case databases, linked originals, saved exports and editor settings outside the files you publish.

## Check the installation

Run `python -m unittest -v`. Tests create temporary cases, check refresh, version replay, Python parity, revisions and backup.
