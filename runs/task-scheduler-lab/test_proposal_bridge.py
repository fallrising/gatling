import sqlite3,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fake_board import Board
from proposal_bridge import Bridge,REPO,task_id,product


class Intake(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);d=Path(tmp.name)
        self.b=Board(d/'fake');self.s=Bridge(d/'bridge')
        self.p=dict(repo=REPO,pr=1,head='a'*40,title='Example',checks=['Review output']);self.k=task_id(self.p);self.b.update(self.p)

    def approve(self,i=1,**changes):
        self.b.approve(i,self.p,self.k,**changes);return self.s.capture(self.b,i)

    def test_identity_edited_and_cross_pr(self):
        for i,changes in enumerate([{'user_id':77},{'association':'MEMBER'},{'edited':True},{'repo':'other/repo'}],1):
            self.assertEqual(self.approve(i,**changes),'BLOCKED')
        other={**self.p,'pr':2};self.b.update(other);self.b.approve(5,other,self.k)
        self.assertEqual(self.s.capture(self.b,5),'BLOCKED')
        with self.assertRaises(ValueError):self.s.enqueue(self.k,lambda cmd:self.fail('unapproved dispatch'))

    def test_snapshot_and_fresh_approval(self):
        self.assertEqual(self.approve(),self.k)
        p={**self.p,'checks':['New criterion']};self.b.update(p);self.b.approve(2,p,self.k)
        self.assertEqual(self.s.capture(self.b,2),'BLOCKED')
        self.b.approve(3,p,task_id(p));self.assertEqual(self.s.capture(self.b,3),task_id(p))
        self.assertEqual(self.s.snapshot(self.k),self.p)

    def test_racing_approved_events_create_one_task(self):
        for i in range(8):self.b.approve(i+1,self.p,self.k)
        with ThreadPoolExecutor(4) as workers:
            self.assertEqual(list(workers.map(lambda i:self.s.capture(self.b,i+1),range(8))),[self.k]*8)
        with sqlite3.connect(self.s.path) as db:self.assertEqual(db.execute('select count(*) from tasks').fetchone(),(1,))

    def test_conflict_is_quarantined(self):
        self.approve();self.b.post(1,self.k,'conflicting bot receipt')
        status=lambda k:'succeeded 3:2:worker-dev-peer:running->publishing'
        self.assertEqual(self.s.report(self.k,status,product(self.p),self.b),'quarantine')
        self.assertEqual(len(self.b.find(1,self.k)),1)

    def test_crash_before_external_write_never_blind_reposts(self):
        self.approve();status=lambda k:'succeeded 3:2:worker-dev-peer:running->publishing'
        def offline(*args):raise TimeoutError()
        self.b.post=offline
        with self.assertRaises(TimeoutError):self.s.report(self.k,status,product(self.p),self.b)
        self.assertEqual(Bridge(self.s.path).report(self.k,status,product(self.p),Board(self.b.path)),'uncertain')
        self.assertFalse(self.b.find(1,self.k))

if __name__=='__main__':unittest.main()
