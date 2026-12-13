"""Run python -m unittest -v from this directory. All writes use disposable cases."""
import json, shutil, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path
import workbench as w

class Case(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old=w.ROOT
        self.addCleanup(setattr,w,'ROOT',old)
        w.ROOT=Path(self.tmp.name)/'cases'
        self.folder=Path(self.tmp.name)/'logs'
        self.folder.mkdir()
        shutil.copy2(w.HERE/'practice'/'activity.csv',self.folder)
        w.dispatch('case',{'name':'Test'})
        self.api('folder',folder=str(self.folder))
    def api(self,op,**data):
        return w.dispatch(op,data,'Test')
    def load(self):
        return self.api('import',files=[x for x in self.api('scan') if x['status'] in ('new','changed')])
    def test_revision_replay_and_backup(self):
        self.assertEqual(self.load()['imported'][0]['records'],9)
        spec=dict(filters=[dict(field='actor',op='eq',value='report-service')],group='ip',limit=1)
        r=self.api('run',spec=spec)
        self.assertEqual((r['total'],r['matched'],r['rows'][0]['count']),(2,7,4))
        script=self.folder/'verify.py'
        script.write_text(r['python'],encoding='utf8')
        out=subprocess.check_output([sys.executable,str(script)])
        self.assertEqual([json.loads(line)['count'] for line in out.splitlines()],[4,3])
        self.api('save',name='baseline',spec=spec)
        item=self.api('commit',observed='Two addresses',spec=spec)['evidence'][0]
        self.assertEqual(item['count'],7)
        self.api('revise',id=item['id'],revision=1,observed='Revised')
        with self.assertRaises(ValueError): self.api('revise',id=item['id'],revision=1,observed='Stale')
        f=self.folder/'activity.csv'
        original=f.read_bytes()
        f.write_bytes(original.splitlines(keepends=True)[0]+original.splitlines(keepends=True)[1])
        self.load()
        self.assertEqual(self.api('run',spec={})['matched'],1)
        saved=self.api('state')['saved'][0]['spec']
        self.assertEqual(self.api('run',spec=saved)['matched'],7)
        self.assertEqual([len(x['records']) for x in self.api('export')],[7,7])
        f.write_bytes(original)
        self.load()
        self.assertEqual(len(self.api('state')['sources']),2)
        backup=self.api('backup')['path']
        db=sqlite3.connect(backup)
        try:
            self.assertEqual(db.execute('pragma integrity_check').fetchone()[0],'ok')
            self.assertEqual(len(db.execute(item['members_sql']).fetchall()),7)
        finally: db.close()
    def test_selection_and_bad_import(self):
        before=self.api('scan')
        self.load()
        r=self.api('run',spec={})
        ids=[r['rows'][0]['id']]
        self.api('commit',observed='One row',ids=ids,spec={})
        self.assertEqual(len(self.api('export')[0]['records']),1)
        with self.assertRaises(ValueError): self.api('commit',observed='invalid',ids=[9999],spec={})
        (self.folder/'activity.csv').write_text('a,b\n1,2,3\n')
        self.assertTrue(self.api('import',files=before)['errors'])
        self.assertTrue(self.load()['errors'])
        self.assertEqual(self.api('run',spec={})['matched'],9)
        (self.folder/'activity.csv').unlink()
        self.assertEqual(self.api('scan')[0]['status'],'missing')
        self.assertFalse(w.dispatch('case',{'name':'Separate'})['sources'])
    def test_archive_and_followup(self):
        self.load()
        shutil.copy2(w.HERE/'follow_up'/'change.jsonl',self.folder)
        self.load()
        self.assertEqual(self.api('verify'),dict(database='ok',checked=2,failed=[]))
        self.assertEqual(self.api('run',spec={})['matched'],10)
        db=w.connect('Test')
        try:
            with db: db.execute("UPDATE sources SET original=X'00' WHERE name='change.jsonl'")
        finally: db.close()
        self.assertEqual(len(self.api('verify')['failed']),1)
if __name__=='__main__': unittest.main()
