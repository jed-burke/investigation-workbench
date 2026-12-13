# Investigation Workbench

Investigation Workbench is a local tool for exploring logs, tracing activity across sources, and recording findings. It displays original field names when you open a single log and uses normalized columns for cross-source analysis. You can pin records side by side and reproduce queries in SQLite or Python.

## Try Rowan

An export job at Rowan coincided with an unusual sign-in and outbound traffic. The demo includes 31 synthetic records across seven logs. The filenames are numbered so you can practice identifying the sources by their fields.

1. Download or clone this repository. On Windows, double-click **Start Workbench.cmd**, or run `python workbench.py` from the repository folder with Python 3.11 or newer. Keep the console open and use the browser tab that launches. If it doesn't open, copy the loopback URL printed in the console.
2. Click **New case**, enter **Rowan**, then go to **Sources → Scan folder → Import selected**. The bundled case links to `examples/rowan/logs`.
3. In **Explore**, select one source at a time and look at **Original fields**. Find the IIS export request, then use its `x-request-id` to look for `requestId` in the application log.
4. Pin one record from each source to compare them. Use **Log field guide** for a hint about what each source can establish and where to look next. Use **View SQL / Python** to reproduce a filter or pivot, or **Add to evidence** to record your observation.

The [Rowan exercise](examples/rowan/README.md) has the full walkthrough and a collapsed debrief. For a shorter first run, try [Harbor](EXERCISES.md). To use your own logs, create a fresh case and link their folder in **Sources**. The app needs only Python with SQLite JSON support.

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

## License

[MIT](LICENSE)
