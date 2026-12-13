"""Single-user, loopback-only investigation workbench. Python 3.11+."""
import argparse, hashlib, json, os, re, sqlite3, sys, threading, webbrowser, traceback
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ingest, queries

HERE = Path(__file__).resolve().parent
BUNDLED_CASES = {"harbor": HERE / "practice", "rowan": HERE / "examples" / "rowan" / "logs"}
DEFAULT = Path(os.environ.get("LOCALAPPDATA", Path.home()/".local"/"share"))/"InvestigationWorkbench"
ROOT = Path(os.environ.get("WORKBENCH_HOME", DEFAULT)).expanduser().resolve()
LOCK = threading.RLock()
def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")
def valid(name):
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _-]{0,63}',name) or name.endswith(' '):
        raise ValueError("Use a case name starting with a letter or number, up to 64 characters, with spaces, hyphens or underscores.")
    return name
def cases():
    return sorted(p.stem[5:] for p in ROOT.glob("case_*.sqlite3"))
def connect(name):
    ROOT.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(ROOT/("case_"+valid(name)+".sqlite3"),timeout=15)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='wb_meta'").fetchone() is None:
        ingest.init(db)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS wb_meta(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS saved(name TEXT PRIMARY KEY,spec TEXT);
        CREATE TABLE IF NOT EXISTS evidence(id TEXT,revision INTEGER,payload TEXT,PRIMARY KEY(id,revision));
        CREATE TABLE IF NOT EXISTS members(id TEXT,event INTEGER REFERENCES events(id),PRIMARY KEY(id,event));
        """)
        db.commit()
    bundled = BUNDLED_CASES.get(name.casefold())
    if bundled is not None and bundled.is_dir():
        db.execute("INSERT OR IGNORE INTO wb_meta VALUES('folder',?)", (str(bundled),))
        db.commit()
    return db
def folder(db):
    row=db.execute("SELECT value FROM wb_meta WHERE key='folder'").fetchone()
    return row[0] if row else ''
def history(db,eid):
    return [json.loads(r[0]) for r in db.execute("SELECT payload FROM evidence WHERE id=? ORDER BY revision DESC",(eid,))]
def state(db,name):
    columns=db.execute("SELECT value FROM wb_meta WHERE key='explore_columns'").fetchone()
    return dict(case=name,cases=cases(),folder=folder(db),path=db.execute("pragma database_list").fetchone()[2],
        columns=json.loads(columns[0]) if columns else None,
        sources=[dict(r) for r in db.execute("SELECT id,name,hash,active,records AS count,size,folder,imported_at FROM sources ORDER BY id DESC")],
        saved=[dict(name=r[0],spec=json.loads(r[1])) for r in db.execute("SELECT name,spec FROM saved ORDER BY name")],
        evidence=[json.loads(r[0]) for r in db.execute("SELECT payload FROM evidence e WHERE revision=(SELECT max(revision) FROM evidence WHERE id=e.id) ORDER BY rowid DESC")])
def pin(db,spec):
    spec=dict(spec)
    if spec.get("sources") is None:
        spec["sources"]=[r[0] for r in db.execute("SELECT id FROM sources WHERE active=1 ORDER BY id")]
    spec['offset']=0
    return spec
def record(db,p,revise):
    if revise:
        old=history(db,p['id'])
        if not old or old[0]['revision']!=p['revision']:
            raise ValueError("This finding changed. Reload and review the latest revision.")
        item=old[0]
        item['revision']+=1
    else:
        spec=pin(db,p['spec'])
        result=queries.run(db,{**spec,'limit':1})
        ids=p.get('ids')
        if ids is not None:
            if not isinstance(ids,list) or not ids or any(type(i)!=int for i in ids):
                raise ValueError("Select valid event IDs.")
            ids=sorted(set(ids))
        eid="E%03d"%(1+db.execute("SELECT count(DISTINCT id) FROM evidence").fetchone()[0])
        select=queries.ids_sql(db,spec).strip().rstrip(';')
        args=[eid]
        if ids is not None:
            select="SELECT id FROM ("+select+") WHERE id IN (SELECT value FROM json_each('"+json.dumps(ids)+"'))"
        db.execute("INSERT INTO members SELECT ?,id FROM ("+select+")",args)
        count=db.execute("SELECT count(*) FROM members WHERE id=?",(eid,)).fetchone()[0]
        if not count or (ids is not None and count!=len(ids)):
            raise ValueError("No matches or selection changed. Refresh and select again.")
        manifest=[dict(r) for r in db.execute("SELECT id,name,hash,folder,imported_at FROM sources WHERE id IN (SELECT value FROM json_each(?))",(json.dumps(spec['sources']),))]
        item=dict(id=eid,revision=1,spec=spec,ids=ids,count=count,sources=spec['sources'],manifest=manifest,sql=result['sql'],
                  members_sql="SELECT * FROM events WHERE id IN ("+select+") ORDER BY id")
    for key in ('observed','interpretation','confidence','analyst','notes'):
        item[key]=str(p.get(key,'')).strip()
    if not item['observed']: raise ValueError("Enter an observation.")
    item['created']=now()
    db.execute("INSERT INTO evidence VALUES(?,?,?)",(item['id'],item['revision'],json.dumps(item)))
def export(db):
    out=[]
    for row in db.execute("SELECT payload FROM evidence ORDER BY id,revision"):
        item=json.loads(row[0])
        item['records']=[dict(r) for r in db.execute("""SELECT e.*,s.name,s.hash FROM members m JOIN events e ON e.id=m.event
            JOIN sources s ON s.id=e.source_id WHERE m.id=? ORDER BY e.id""",(item['id'],))]
        out.append(item)
    return out
def choose():
    import subprocess
    code="""import tkinter as t,json
from tkinter import filedialog
w=t.Tk()
w.withdraw()
w.attributes('-topmost',True)
print(json.dumps(filedialog.askdirectory(parent=w,title='Link evidence folder')))
w.destroy()"""
    return json.loads(subprocess.check_output([sys.executable,'-c',code]))
def dispatch(action,p,case=None):
    ROOT.mkdir(parents=True,exist_ok=True)
    marker=ROOT/'last-case.txt'
    if action=='case':
        case=valid(p['name'].strip())
        case=next((n for n in cases() if n.lower()==case.lower()),case)
    elif not case:
        if action!='state': raise ValueError("Open a case first.")
        case=marker.read_text().strip() if marker.exists() else "Harbor"
    elif case not in cases(): raise ValueError("Unknown case. Reload the page.")
    with closing(connect(case)) as db:
        if action=='case': marker.write_text(case)
        if action=='verify':
            checked=0
            failed=[]
            for i,name,digest in db.execute("SELECT id,name,hash FROM sources"):
                h=hashlib.sha256()
                with db.blobopen('sources','original',i,readonly=True) as f:
                    while chunk:=f.read(1024*1024): h.update(chunk)
                checked+=1
                if h.hexdigest()!=digest: failed.append(f"{name} (version {i})")
            integrity=' '.join(r[0] for r in db.execute("PRAGMA integrity_check"))
            if db.execute("PRAGMA foreign_key_check").fetchone(): integrity+=' | Broken references'
            return dict(database=integrity,checked=checked,failed=failed)
        if action=='backup':
            dest=ROOT/'backups'/(case+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
            dest.parent.mkdir(exist_ok=True)
            with closing(sqlite3.connect(dest)) as b: db.backup(b)
            return dict(path=str(dest))
        if action in ('scan','import'):
            path=folder(db)
            if not path or not Path(path).is_dir(): raise ValueError("Link an accessible source folder first.")
            if action=='scan': return ingest.scan(db,path)
            with db: return ingest.import_files(db,path,p['files'])
        if action=='run':
            db.execute('BEGIN')
            return queries.run(db,p['spec'])
        if action=='history': return history(db,p['id'])
        if action=='members':
            return [dict(r) for r in db.execute("""SELECT e.*,s.name,s.hash FROM members m
                JOIN events e ON e.id=m.event JOIN sources s ON s.id=e.source_id
                WHERE m.id=? ORDER BY e.id LIMIT 50 OFFSET ?""",(p['id'],max(0,int(p.get('offset',0)))))]
        if action=='export': return export(db)
        if action in ('sourceFields', 'columns'):
            source_id = p.get('source') if action=='columns' else p['source']
            meta_key = 'explore_columns'
            if source_id is not None:
                if type(source_id) is not int or not db.execute(
                    "SELECT 1 FROM sources WHERE id=?", (source_id,)
                ).fetchone():
                    raise ValueError("Source version is unavailable.")
                meta_key = f'explore_columns:{source_id}'
            if action=='sourceFields':
                previous = db.execute("SELECT value FROM wb_meta WHERE key=?", (meta_key,)).fetchone()
                return dict(fields=ingest.source_fields(db, source_id),
                            columns=json.loads(previous[0]) if previous else None)
            columns=p['columns']
            if columns is not None and (
                not isinstance(columns,list) or not columns or
                any(not isinstance(field,str) or not (field in queries.BASE or
                    (field.startswith('extra.') and len(field)>6)) for field in columns)
            ):
                raise ValueError("Select at least one valid record field.")
            with db:
                if columns is None:
                    db.execute("DELETE FROM wb_meta WHERE key=?", (meta_key,))
                else:
                    columns=list(dict.fromkeys(columns))
                    db.execute("INSERT OR REPLACE INTO wb_meta VALUES(?,?)", (meta_key, json.dumps(columns)))
            return dict(columns=columns)
        with db:
            if action=='folder':
                loc=p.get('folder','').strip().strip('"') or choose()
                if loc:
                    path=Path(loc).expanduser().resolve()
                    if not path.is_dir(): raise ValueError("Folder not found.")
                    db.execute("INSERT OR REPLACE INTO wb_meta VALUES('folder',?)",(str(path),))
            elif action in ('commit','revise','save'):
                db.execute("BEGIN IMMEDIATE")
                if action=='save':
                    name=p['name'].strip()
                    if not name: raise ValueError("Name this query.")
                    spec=pin(db,p['spec'])
                    queries.ids_sql(db,spec)
                    db.execute("INSERT OR REPLACE INTO saved VALUES(?,?)",(name,json.dumps(spec)))
                else: record(db,p,action=='revise')
            elif action not in ('state','case'): raise ValueError("Unknown action.")
        return state(db,case)

class Handler(BaseHTTPRequestHandler):
    def allowed(self):
        host='127.0.0.1:'+str(self.server.server_port)
        return self.headers.get('Host')==host and self.headers.get('Origin','http://'+host)=='http://'+host
    def reply(self,data,status=200,mime='application/json'):
        if mime=='application/json': data=json.dumps(data,ensure_ascii=True,default=str).encode()
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        path=self.path.partition('?')[0]
        if self.allowed() and path=='/api/health': return self.reply(dict(ok=True))
        types={'/':'text/html','/index.html':'text/html','/style.css':'text/css','/app.js':'text/javascript'}
        if not self.allowed() or path not in types: return self.reply({},404)
        self.reply((HERE/(path[1:] or 'index.html')).read_bytes(),mime=types[path])
    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Workbench')!='1' or not self.path.startswith('/api/'):
            return self.reply(dict(error='Local requests only.'),403)
        try:
            size=int(self.headers['Content-Length'])
            if not 0<=size<=8_000_000: raise ValueError("Request too large.")
            p=json.loads(self.rfile.read(size))
            with LOCK: answer=dispatch(self.path[5:],p,self.headers.get('X-Case'))
        except Exception as exc:
            traceback.print_exc()
            return self.reply(dict(error=str(exc) or type(exc).__name__),400)
        self.reply(answer)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--port',type=int,default=0)
    ap.add_argument('--no-browser',action='store_true')
    args=ap.parse_args()
    with ThreadingHTTPServer(('127.0.0.1',args.port),Handler) as server:
        url='http://127.0.0.1:'+str(server.server_port)+'/'
        print('Investigation Workbench',url,'\nCase directory',ROOT,'\nKeep this window open. Press Ctrl+C to stop.',flush=True)
        if not args.no_browser: webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
if __name__=='__main__': main()
