"""Durable local substitute for GitHub. No token, gh process, HTTP or deploy path."""
import json
import sqlite3
from contextlib import closing
from proposal_bridge import BOT,OWNER,REPO,canonical


class Board:
    def __init__(self,path):
        self.path=path;self.drop_reply=False;self.hidden=False
        with closing(sqlite3.connect(path)) as db:
            db.executescript('''create table if not exists proposals(pr integer primary key, snapshot text);
                create table if not exists artifacts(digest text primary key,data blob not null);
                create table if not exists approvals(cid integer primary key, comment text);
                create table if not exists comments(id integer primary key, pr integer, marker text,user_id integer,body text);''')

    def update(self,p):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('insert or replace into proposals values(?,?)',(p['pr'],canonical(p)))

    def approve(self,cid,p,key,**changes):
        c=dict(pr=p['pr'],repo=REPO,user_id=OWNER,association='OWNER',edited=False,body='approve '+key);c.update(changes)
        with closing(sqlite3.connect(self.path)) as db,db:db.execute('insert into approvals values(?,?)',(cid,canonical(c)))

    def read(self,cid):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('begin');c=json.loads(db.execute('select comment from approvals where cid=?',(cid,)).fetchone()[0]);p=json.loads(db.execute('select snapshot from proposals where pr=?',(c['pr'],)).fetchone()[0])
            return c,p

    def artifact(self,data):
        from proposal_bridge import sha
        digest=sha(data)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('insert or ignore into artifacts values(?,?)',(digest,data))
        return 'fixture:sha256:'+digest

    def download(self,ref):
        kind,alg,digest=ref.split(':')
        if (kind,alg)!=('fixture','sha256'):raise ValueError('unknown artifact store')
        with closing(sqlite3.connect(self.path)) as db:return db.execute('select data from artifacts where digest=?',(digest,)).fetchone()[0]

    def post(self,pr,key,body,user=BOT):
        with closing(sqlite3.connect(self.path)) as db,db:db.execute('insert into comments(pr,marker,user_id,body) values(?,?,?,?)',(pr,key,user,body))
        if self.drop_reply:self.drop_reply=False;raise TimeoutError('reply lost after board commit')

    def find(self,pr,key):
        if self.hidden:return []
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute('select id,body from comments where pr=? and marker=? and user_id=?',(pr,key,BOT))]
