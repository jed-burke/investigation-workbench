"""Read-only source ingestion. The active view uses one immutable version per filename."""
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

FORMATS = {".log", ".json", ".jsonl", ".ndjson", ".csv", ".tsv"}


def init(db):
    # Avoid executescript's implicit commit, especially inside case setup.
    for statement in (
        """CREATE TABLE IF NOT EXISTS sources(
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, hash TEXT NOT NULL,
            active INTEGER NOT NULL CHECK(active IN (0,1)), size INTEGER NOT NULL,
            imported_at TEXT NOT NULL, folder TEXT NOT NULL, records INTEGER NOT NULL,
            original BLOB NOT NULL, UNIQUE(name,hash))""",
        "CREATE UNIQUE INDEX IF NOT EXISTS active_source ON sources(name) WHERE active=1",
        """CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id),
            ref TEXT NOT NULL, ts TEXT NOT NULL, kind TEXT NOT NULL, ip TEXT NOT NULL,
            actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL,
            raw TEXT NOT NULL, fields TEXT NOT NULL)""",
        "CREATE INDEX IF NOT EXISTS event_source ON events(source_id)",
        "CREATE INDEX IF NOT EXISTS event_time ON events(ts)",
        """CREATE TABLE IF NOT EXISTS import_history(
            id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES sources(id),
            folder TEXT NOT NULL,imported_at TEXT NOT NULL)""",
    ):
        db.execute(statement)


def _folder(folder):
    if not str(folder).strip():
        raise ValueError("Select a source folder.")
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a directory.")
    return root


def _safe(path):
    if path.is_symlink() or not path.is_file() or path.resolve().parent != path.parent:
        raise ValueError("Expected a regular file directly inside the selected folder.")
    if path.suffix.lower() not in FORMATS:
        raise ValueError("Supported formats are W3C .log, JSON, JSONL, NDJSON, CSV and TSV.")


def scan(db, folder):
    root = _folder(folder)
    old = {n: (h, size, count) for n, h, size, count in
           db.execute("SELECT name,hash,size,records FROM sources WHERE active=1")}
    out = []
    for p in sorted(root.iterdir(), key=lambda f: f.name.casefold()):
        if p.is_dir():
            continue
        previous = old.pop(p.name, None)
        item = dict(name=p.name, size=0, hash="", status="unsupported", detail="")
        try:
            item["size"] = p.lstat().st_size
            _safe(p)
            with p.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            item["hash"] = digest
            if not previous:
                item.update(status="new", detail="Available to import")
            elif previous[0] == digest:
                item.update(status="unchanged", detail=f"{previous[2]:,} records · matching SHA-256")
            else:
                item.update(status="changed", detail="Different SHA-256. Import to switch versions and retain prior evidence.")
        except (OSError, ValueError) as err:
            item["detail"] = str(err)
        out.append(item)
    for name, (digest, size, _) in old.items():
        out.append(dict(name=name, size=size, hash=digest, status="missing",
                        detail="Absent from this folder. The imported version remains active."))
    return out


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def _bad_number(token):
    raise ValueError("Invalid JSON number " + token)


_decoder = json.JSONDecoder(object_pairs_hook=_unique, parse_constant=_bad_number)


def _objects(text):
    # Preserve the original JSON spelling of each array element, including spacing.
    ws = re.compile(r"[ \t\r\n]*")
    i = ws.match(text).end()
    if text[i:i+1] != "[":
        obj = _decoder.decode(text)
        if isinstance(obj, dict):
            for key in ("value", "records", "events", "data", "items", "results"):
                if isinstance(obj.get(key), list) and all(isinstance(v, dict) for v in obj[key]):
                    for j, row in enumerate(obj[key]):
                        yield f"$.{key}[{j}]", row, json.dumps(row, ensure_ascii=False)
                    return
        yield "$", obj, text
        return
    i = ws.match(text, i+1).end()
    j = 0
    while text[i:i+1] != "]":
        if j:
            if text[i:i+1] != ",":
                raise ValueError(f"Expected JSON array separator at offset {i}.")
            i = ws.match(text, i+1).end()
        row, end = _decoder.raw_decode(text, i)
        yield f"$[{j}]", row, text[i:end]
        j += 1
        i = ws.match(text, end).end()
    if ws.match(text, i+1).end() != len(text):
        raise ValueError("Unexpected data after JSON array.")


def _rows(text, ext):
    if ext == ".json":
        yield from _objects(text)
    elif ext in (".jsonl", ".ndjson"):
        for i, line in enumerate(io.StringIO(text, newline=""), 1):
            if line.strip():
                try:
                    row = _decoder.decode(line)
                except ValueError as err:
                    raise ValueError(f"Line {i}: {err}") from err
                yield f"line {i}", row, line.rstrip("\r\n")
    elif ext in (".csv", ".tsv"):
        lines = io.StringIO(text, newline="").readlines()
        reader = csv.reader(lines, delimiter="\t" if ext == ".tsv" else ",", strict=True)
        columns = next(reader, [])
        _check_columns(columns)
        start = reader.line_num
        for values in reader:
            end = reader.line_num
            if values:
                if len(values) != len(columns):
                    raise ValueError(f"Line {start+1}: expected {len(columns)} columns, got {len(values)}.")
                yield f"line {start+1}", dict(zip(columns, values)), "".join(lines[start:end]).rstrip("\r\n")
            start = end
    else:
        columns = []
        for i, line in enumerate(io.StringIO(text, newline=""), 1):
            if line.lower().startswith("#fields:"):
                columns = line.split()[1:]
                _check_columns(columns)
            elif line.strip() and not line.startswith("#"):
                if not columns:
                    raise ValueError("Expected a W3C #Fields header before the first log entry.")
                values = line.split()
                if len(values) != len(columns):
                    raise ValueError(f"Line {i}: expected {len(columns)} fields, got {len(values)}.")
                yield f"line {i}", dict(zip(columns, values)), line.rstrip("\r\n")


def _check_columns(columns):
    if not columns or any(not x.strip() for x in columns) or len(set(columns)) != len(columns):
        raise ValueError("Column names must be nonempty and unique.")


def _flat(obj):
    result = {}

    def walk(value, key):
        if isinstance(value, dict) and value:
            for child, v in value.items():
                walk(v, f"{key}.{child}" if key else child)
        elif isinstance(value, list) and value:
            for i, v in enumerate(value):
                walk(v, f"{key}[{i}]")
        else:
            if key in result:
                raise ValueError(f"Ambiguous nested field {key!r}")
            result[key] = value if isinstance(value, str) else ("" if value is None else json.dumps(value))

    if obj:
        walk(obj, "")
    return result


def _utc(value):
    # Do not assign a timezone to ambiguous timestamps. The native field stays available.
    try:
        stamp = datetime.fromisoformat(value.strip())
        if stamp.tzinfo is not None:
            return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError):
        pass
    return ""


def _decode(data):
    return data.decode("utf-16" if data.startswith((b'\xff\xfe', b'\xfe\xff')) else "utf-8-sig")


def _epoch(value):
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return value


def source_fields(db, source_id):
    """Read original field names in source order from an immutable archive."""
    source = db.execute("SELECT name, original FROM sources WHERE id=?", (source_id,)).fetchone()
    if source is None:
        raise ValueError("Source version is unavailable.")
    name, data = source
    keys = {}
    for _, row, _ in _rows(_decode(data), Path(name).suffix.lower()):
        keys.update(dict.fromkeys(_flat(row)))
    return [key for key in keys if key]


def _event(ref, row, raw, ext):
    if not isinstance(row, dict):
        raise ValueError(f"{ref}: expected an object per event.")
    fields = _flat(row)
    lower = {k.lower(): v for k, v in fields.items()}

    def pick(*names):
        return next((lower[k.lower()] for k in names if lower.get(k.lower())), "")

    kind = pick("kind", "source_type") or {".ndjson": "JSONL"}.get(ext, ext[1:].upper())
    ts = pick("ts", "timestamp", "@timestamp", "timestamp_utc", "time_utc", "event_ts", "event_time",
              "datetime", "created_at", "createdDateTime", "activityDateTime", "CreationTime", "time")
    ip = pick("ip", "ip_address", "ipAddress", "source_ip", "src_ip", "client_ip", "ClientIPAddress", "c-ip")
    actor = pick("actor", "user", "username", "userPrincipalName", "user_id", "UserId", "account", "principal")
    action = pick("action", "operation", "activityDisplayName", "event", "event_type", "method", "message")
    target = pick("target", "resource", "destination", "dest_ip", "dst_ip", "url", "path", "object")
    if ext == ".log":
        kind = "IIS"
        ts = f"{pick('date')}T{pick('time')}Z"
        actor, action, target = pick("cs-username"), pick("cs-method"), pick("cs-uri-stem")
    elif "activitydisplayname" in lower and "activitydatetime" in lower:
        kind = "Entra audit"
        ip = pick("initiatedBy.user.ipAddress", "initiatedBy.app.ipAddress", "ipAddress")
        actor = pick("initiatedBy.user.userPrincipalName", "initiatedBy.app.displayName",
                     "initiatedBy.user.displayName", "initiatedBy.user.id", "initiatedBy.app.servicePrincipalId")
        target = " | ".join(v for k, v in lower.items() if re.fullmatch(r"targetresources\[\d+\]\.displayname", k))
        target = target or pick("targetResources[0].id")
    elif "createddatetime" in lower and ("signineventtypes" in lower or "appdisplayname" in lower or "conditionalaccessstatus" in lower):
        kind = "Entra sign-in"
        actor = pick("userPrincipalName", "servicePrincipalName", "userDisplayName", "appDisplayName")
        action, target = "Sign-in", pick("resourceDisplayName", "appDisplayName")
    elif {"eventid", "utctime", "processguid", "image"}.issubset(lower):
        kind = "Sysmon"
        event_time = pick("UtcTime")
        ts = event_time if _utc(event_time) else event_time + "Z"
        ip, actor = pick("SourceIp"), pick("User")
        action = {"1": "Process creation", "3": "Network connection"}.get(pick("EventID"), pick("EventID"))
        target = pick("DestinationIp", "Image")
    elif {"interface-id", "srcaddr", "dstaddr", "start", "end", "log-status"}.issubset(lower):
        kind, ts = "VPC flow", _epoch(pick("start"))
        ip, target = pick("srcaddr"), pick("dstaddr")
    elif {"uid", "id.orig_h", "id.resp_h", "query", "qtype_name"}.issubset(lower):
        kind, ts = "Zeek DNS", _epoch(ts)
        ip, action, target = pick("id.orig_h"), "DNS query", pick("query")
    elif "mailboxownerupn" in lower or action == "MailItemsAccessed":
        kind, target = "Mailbox", pick("MailboxOwnerUPN")
        for i, prop in enumerate(row.get("OperationProperties") or []):
            if isinstance(prop, dict) and prop.get("Name") == "MailAccessType":
                fields.setdefault("mail_access_type", pick(f"OperationProperties[{i}].Value"))
    elif "prompt" in lower and "completion" in lower:
        kind, action, target = "Transcript", "Conversation turn", pick("conversation_id")
    app = pick("appId", "ClientAppId", "app_id")
    if app:
        fields.setdefault("application_id", app)
    native_id = pick("id", "record_id", "event_id")
    if native_id:
        ref += f" · {native_id}"
    return ref, _utc(ts), kind, ip, actor, action, target, raw, json.dumps(fields, ensure_ascii=False)


def _load(db, root, item):
    name = item["name"]
    path = root / name
    if path.parent != root or path.name != name:
        raise ValueError("Invalid source filename.")
    _safe(path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != item["hash"]:
        raise ValueError("File changed since preview. Refresh and select the current version.")
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    existing = db.execute("SELECT id,active,records FROM sources WHERE name=? AND hash=?", (name,digest)).fetchone()
    if existing and existing[1]:
        return None
    db.execute("UPDATE sources SET active=0 WHERE name=? AND active=1", (name,))
    if existing:
        source_id, _, count = existing
        db.execute("UPDATE sources SET active=1 WHERE id=?", (source_id,))
    else:
        source_id = db.execute(
            "INSERT INTO sources(name,hash,active,size,imported_at,folder,records,original) VALUES(?,?,1,?,?,?,0,?)",
            (name,digest,len(data),now,str(root),data)).lastrowid
        text = _decode(data)
        ext = path.suffix.lower()
        events = ((source_id, *_event(ref,row,raw,ext)) for ref,row,raw in _rows(text,ext))
        db.executemany("INSERT INTO events(source_id,ref,ts,kind,ip,actor,action,target,raw,fields) VALUES(?,?,?,?,?,?,?,?,?,?)",events)
        count = db.execute("SELECT count(*) FROM events WHERE source_id=?", (source_id,)).fetchone()[0]
        if not count:
            raise ValueError("No event records found. No version was activated.")
        db.execute("UPDATE sources SET records=? WHERE id=?", (count,source_id))
    db.execute("INSERT INTO import_history(source_id,folder,imported_at) VALUES(?,?,?)",(source_id,str(root),now))
    return dict(name=name,id=source_id,records=count,hash=digest)


def import_files(db, folder, files):
    """Atomic per file. A failed parse never masks or removes an earlier version."""
    root = _folder(folder)
    report = dict(imported=[], skipped=[], errors=[])
    with db:
        for item in files:
            db.execute("SAVEPOINT ingest_one")
            try:
                result = _load(db,root,item)
            except (ValueError, OSError, csv.Error, sqlite3.Error, RecursionError, KeyError, TypeError) as exc:
                db.execute("ROLLBACK TO ingest_one")
                report["errors"].append(dict(name=item.get("name","") if isinstance(item,dict) else "",error=str(exc)))
            else:
                if result:
                    report["imported"].append(result)
                else:
                    report["skipped"].append(item["name"])
            finally:
                db.execute("RELEASE ingest_one")
    return report
