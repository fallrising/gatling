"""Offline proposal adapter. Board is a trusted readback interface, not webhook input."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing

REPO='fallrising/gatling'
OWNER=101  # synthetic numeric identities, never live GitHub credentials
BOT=202


def canonical(obj): return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def sha(data): return hashlib.sha256(data).hexdigest()


def task_id(p):
    fields={'repo','pr','head','title','checks'}
    if 'operation' in p:
        if p['operation'] not in ('offline-add-v1','offline-pi-text-v1'):raise ValueError('unknown operation')
        fields.add('operation')
    if (set(p)!=fields or p['repo']!=REPO or type(p['pr'])!=int or p['pr']<=0
            or not re.fullmatch(r'[0-9a-f]{40}',p['head']) or not isinstance(p['checks'],list) or not 1<=len(p['checks'])<=12):
        raise ValueError('invalid pinned proposal')
    for text in [p['title'],*p['checks']]:
        if not isinstance(text,str) or not 1<=len(text)<=160 or not text.isprintable(): raise ValueError('invalid display text')
    return 'dev:'+sha(canonical(p).encode())


def product(p):
    # Fixed mock agent operation; proposal text is data, never a command.
    if p.get('operation')=='offline-pi-text-v1':return (p['title']+'\nHello from the offline gateway.\n').encode()
    if p.get('operation')=='offline-add-v1':return (p['title']+'\nTool result: 5.\n').encode()
    return (p['title']+'\n'+'\n'.join('- [ ] '+line for line in p['checks'])+'\n').encode()


class Bridge:
    def __init__(self,path):
        self.path=path
        with closing(sqlite3.connect(path)) as db:
            db.executescript('''create table if not exists decisions(cid integer primary key, decision text not null);
                create table if not exists tasks(id text primary key, snapshot text not null, approval integer not null,
                queued integer not null default 0, phase text not null default 'pending', receipt integer);''')

    def capture(self,board,cid):
        # Read the comment and its own PR from authority. Event only supplies its ID.
        comment,p=board.read(cid)
        key=task_id(p)
        ok=(comment['repo']==REPO and comment['pr']==p['pr'] and comment['user_id']==OWNER and
            comment['association']=='OWNER' and not comment['edited'] and comment['body']=='approve '+key)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('begin immediate')
            old=db.execute('select decision from decisions where cid=?',(cid,)).fetchone()
            if old:return old[0]
            decision=key if ok else 'BLOCKED'
            if ok:db.execute('insert or ignore into tasks(id,snapshot,approval) values(?,?,?)',(key,canonical(p),cid))
            db.execute('insert into decisions values(?,?)',(cid,decision));return decision

    def enqueue(self,key,control):
        with closing(sqlite3.connect(self.path)) as db, db:
            row=db.execute('select queued from tasks where id=?',(key,)).fetchone()
            if row is None:raise ValueError('unapproved')
            if not row[0]:
                if control('add '+key)!='OK':raise RuntimeError('queue unavailable')
                db.execute('update tasks set queued=1 where id=?',(key,))

    def snapshot(self,key):
        with closing(sqlite3.connect(self.path)) as db:
            return json.loads(db.execute('select snapshot from tasks where id=?',(key,)).fetchone()[0])

    def report(self,key,history,artifact,board):
        p=self.snapshot(key)
        # Require authority evidence for the completing generation, not just an agent assertion.
        events=history(key).split();generation=[e.split(':')[1] for e in events[1:] if e.endswith(':running->publishing')]
        if not events or events[0]!='succeeded' or len(generation)!=1:return 'NOT_READY'
        if artifact!=product(p):raise ValueError('artifact failed acceptance')
        with closing(sqlite3.connect(self.path)) as db:
            approval=db.execute('select approval from tasks where id=?',(key,)).fetchone()[0]
        body=canonical(dict(repo=REPO,pr=p['pr'],approval_comment=approval,task=key,head=p['head'],result='PASS',generation=int(generation[0]),artifact_ref=board.artifact(artifact),artifact_sha256=sha(artifact)))
        # Commit the send intent BEFORE external I/O. Only the first caller may POST.
        with closing(sqlite3.connect(self.path)) as db, db:
            fresh=db.execute("update tasks set phase='uncertain' where id=? and phase='pending'",(key,)).rowcount
            phase=db.execute('select phase from tasks where id=?',(key,)).fetchone()[0]
            if phase in ('sent','quarantine'):return phase
        matches=board.find(p['pr'],key)
        if not matches and fresh:
            board.post(p['pr'],key,body)  # may save successfully then raise TimeoutError
            matches=board.find(p['pr'],key)
        if not matches:return 'uncertain'  # absence is not proof of non-delivery
        good=len(matches)==1 and matches[0]['body']==body
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("update tasks set phase=?,receipt=? where id=? and phase='uncertain'",('sent' if good else 'quarantine',matches[0]['id'] if good else None,key))
            return db.execute('select phase from tasks where id=?',(key,)).fetchone()[0]
