"""Read-only explorer queries. Every exported query pins immutable source IDs."""

from datetime import datetime, timezone
import re
import textwrap


BASE = ["ts", "kind", "ip", "actor", "action", "target", "name", "ref",
        "id", "source_id", "raw"]
GROUPED = ["value", "count", "first", "last"]
OPS = {"eq": "IS", "ne": "IS NOT", "gte": ">=", "lte": "<=", "contains": None}


def _quote(value):
    if value is None:
        return "NULL"
    value = str(value)
    if "\x00" in value:
        return "CAST(X'" + value.encode().hex() + "' AS TEXT)"
    return "'" + value.replace("'", "''") + "'"


def _column(field):
    if field == "name":
        return "s.name"
    if field in BASE:
        return "e." + field
    if field.startswith("extra.") and field[6:]:
        key = field[6:]
        if re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", key):
            return "CAST(json_extract(e.fields, " + _quote("$." + key) + ") AS TEXT)"
        # Literal keys, including nested names containing dots, quotes and brackets.
        return ("(SELECT CAST(j.value AS TEXT) FROM json_each(e.fields) AS j "
                "WHERE j.key = " + _quote(key) + " LIMIT 1)")
    raise ValueError("Unknown field: " + field)


def _contains(expr, value):
    return f"instr(lower({expr}), lower({_quote(value)})) > 0"


def _timestamp(value):
    """Interpret analyst-entered dates and offset-free bounds in UTC."""
    try:
        stamp = datetime.fromisoformat(value.strip())
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError) as exc:
        raise ValueError("Use an ISO date or timestamp. Dates start at midnight UTC.") from exc


def _prepare(db, spec):
    requested = spec.get("sources")
    versions = dict(db.execute("SELECT id, hash FROM sources WHERE active = 1 ORDER BY id"
                               if requested is None else "SELECT id, hash FROM sources ORDER BY id"))
    if requested is not None:
        if not isinstance(requested, list):
            raise ValueError("sources must be a list of source IDs")
        chosen = set(map(int, requested))
        if not chosen.issubset(versions):
            raise ValueError("A selected source is unavailable in this case.")
        versions = {i: h for i, h in versions.items() if i in chosen}
    versions_sql = ", ".join(map(str, versions)) or "NULL"
    scope = ("FROM events AS e JOIN sources AS s ON s.id = e.source_id\n"
             f"WHERE e.source_id IN ({versions_sql})")
    search = str(spec.get("search") or "")
    if search:
        expressions = [_column(f) for f in BASE] + ["e.fields"]
        scope += "\n  AND (" + "\n       OR ".join(_contains(c, search) for c in expressions) + ")"
    cuts = []
    for item in spec.get("filters") or []:
        field, op = str(item.get("field", "")), str(item.get("op", "eq"))
        if op not in OPS:
            raise ValueError("Unknown filter operator")
        col = _column(field)
        val = item.get("value")
        if val is not None:
            val = str(val)
        if op == "contains":
            val = val or ""
            test = _contains(col, val)
        else:
            if field == "ts":
                if val:
                    val = _timestamp(val)
                if op in ("gte", "lte"):
                    col = "NULLIF(e.ts, '')"
            if field in ("id", "source_id") and val is not None:
                val = int(val)
            test = f"{col} {OPS[op]} {_quote(val)}"
        cuts.append((field, op, val))
        scope += "\n  AND " + test
    group = str(spec.get("group") or "")
    sort = str(spec.get("sort") or ("count" if group else "ts"))
    desc = bool(spec.get("desc", bool(group)))
    direction = "DESC" if desc else "ASC"
    if group:
        if sort not in GROUPED:
            raise ValueError("Sort grouped results by value, count, first or last.")
        sql = (f"SELECT {_column(group)} AS value, COUNT(*) AS count,\n"
               "       MIN(NULLIF(e.ts, '')) AS first, MAX(NULLIF(e.ts, '')) AS last\n"
               f"{scope}\nGROUP BY 1\nORDER BY {sort} {direction}, value ASC")
    else:
        sql = (f"SELECT e.*, s.name\n{scope}\n"
               f"ORDER BY {_column(sort)} {direction}, e.id ASC")
    return versions, scope, sql, (search, cuts, group, sort, desc)


def ids_sql(db, spec):
    """Return all contributing IDs, independent of pagination or grouping."""
    return "SELECT e.id AS id\n" + _prepare(db, spec)[1]


def run(db, spec):
    versions, scope, sql, settings = _prepare(db, spec)
    offset = max(0, int(spec.get("offset", 0)))
    limit = min(500, max(1, int(spec.get("limit", 100))))
    matched = db.execute("SELECT COUNT(*)\n" + scope).fetchone()[0]
    total = (db.execute("SELECT COUNT(*) FROM (" + sql + ")").fetchone()[0]
             if settings[2] else matched)
    rows = [dict(row) for row in db.execute(sql + "\nLIMIT ? OFFSET ?", (limit, offset))]
    ids = ", ".join(map(str, versions)) or "NULL"
    extra = [r[0] for r in db.execute(
        "SELECT DISTINCT j.key FROM events AS e, json_each(e.fields) AS j "
        f"WHERE e.source_id IN ({ids}) AND j.key <> '' ORDER BY j.key")]
    path = db.execute("PRAGMA database_list").fetchone()[2]
    script = _script(path, versions, settings, sql)
    return dict(rows=rows, total=total, matched=matched, sql=sql + ";", python=script,
                fields=BASE + ["extra." + k for k in extra], sources=list(versions))


def _script(path, versions, settings, sql):
    search, filters, group, sort, desc = settings
    return textwrap.dedent('''\
        # Run in VS Code with Python 3.10+ or use: python verify.py [case.sqlite]
        # Read-only. Outputs one JSON object per line, including all pages.
        # Rebuilds the result in Python, then compares every row to SQLite.
        import json
        import sqlite3
        import sys
        from pathlib import Path

    ''') + (
        f"database = Path(sys.argv[1] if len(sys.argv) > 1 else {path!r})\n"
        f"versions = {versions!r}  # source IDs and expected SHA-256 metadata\n"
        f"search = {search!r}\nfilters = {filters!r}\ngroup = {group!r}\n"
        f"sort = {sort!r}\ndescending = {desc!r}\n"
        f"search_fields = {BASE + ['fields']!r}\n"
        f"reference_sql = {sql!r}\n"
    ) + _PYTHON


_PYTHON = r'''
# Match SQLite's built-in lower(), which folds ASCII letters only.
letters = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def contains(value, term):
    return value is not None and str(term).translate(letters) in str(value).translate(letters)


def field(row, key):
    if not key.startswith("extra."):
        return row[key]
    value = json.loads(row["fields"]).get(key[6:])
    if value is None:
        return None
    if isinstance(value, bool):
        return str(int(value))
    return str(value)


def matches(row):
    if search and not any(contains(row[k], search) for k in search_fields):
        return False
    for key, operation, wanted in filters:
        actual = field(row, key)
        if operation == "eq" and actual != wanted:
            return False
        if operation == "ne" and actual == wanted:
            return False
        if operation == "contains" and not contains(actual, wanted):
            return False
        if operation in ("gte", "lte"):
            if key == "ts" and not actual:
                return False
            if actual is None or wanted is None:
                return False
            if operation == "gte" and actual < wanted:
                return False
            if operation == "lte" and actual > wanted:
                return False
    return True


def nullable(value):
    # SQLite sorts NULL first in ascending order.
    return (value is not None, value)


def summarize(records):
    groups = {}
    for row in records:
        value = field(row, group)
        bucket = groups.setdefault(value, dict(value=value, count=0, first=None, last=None))
        bucket["count"] += 1
        if row["ts"]:
            bucket["first"] = min(bucket["first"] or row["ts"], row["ts"])
            bucket["last"] = max(bucket["last"] or row["ts"], row["ts"])
    return sorted(groups.values(), key=lambda item: nullable(item["value"]))


db = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
db.row_factory = sqlite3.Row
db.execute("BEGIN")
available = dict(db.execute("SELECT id, hash FROM sources"))
if any(available.get(i) != digest for i, digest in versions.items()):
    raise SystemExit("The case does not contain the expected source versions.")

# Only the source selection and filename lookup are shared with SQLite.
# Python handles the search, filters, grouping and ordering independently.
marks = ", ".join("?" for _ in versions) or "NULL"
base = f"""SELECT e.*, s.name FROM events e JOIN sources s ON s.id = e.source_id
           WHERE e.source_id IN ({marks}) ORDER BY e.id"""
records = (dict(row) for row in db.execute(base, list(versions)))
selected = (row for row in records if matches(row))
result = summarize(selected) if group else list(selected)
result.sort(key=lambda row: nullable(field(row, sort)), reverse=descending)

reference = db.execute(reference_sql)
for number, row in enumerate(result, 1):
    expected = reference.fetchone()
    if expected is None or dict(expected) != row:
        raise SystemExit(f"Python and SQL disagree at result {number}. Check field types and filters.")
if reference.fetchone() is not None:
    raise SystemExit("SQL returned additional rows.")
db.close()
print(f"Verified {len(result)} result rows against SQL.", file=sys.stderr)
for row in result:
    print(json.dumps(row))
'''
