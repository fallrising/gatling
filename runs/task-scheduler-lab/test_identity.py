"""Ephemeral principals; no secrets are printed or persisted by the fixture."""
import os, secrets, subprocess, tempfile, sqlite3
from pathlib import Path
from test_lab import call
from test_windows import line


def run(root):
    keys={r:secrets.token_hex(32) for r in ('CONTROL','DEV','VERIFY','READER')}
    env=dict(os.environ, **{'LAB_KEY_'+r:k for r,k in keys.items()})
    cmd=['java','IdentityLab',str(root/'jobs'),'60000']
    bad=subprocess.run(cmd, env=dict(env,LAB_KEY_DEV=keys['VERIFY']),capture_output=True,timeout=5)
    assert bad.returncode and not bad.stdout and keys['DEV'].encode() not in bad.stderr
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,text=True,env=env) as p:
        try:
            port=int(line(p))
            def ask(r,msg): return call(port,keys[r]+' '+msg)
            assert call(port,'claim worker-dev')=='DENIED'
            assert call(port,secrets.token_hex(32)+' claim')=='DENIED'
            assert ask('CONTROL','add dev:1')==ask('CONTROL','add verify:1')=='OK'
            assert ask('READER','claim')==ask('DEV','claim worker-verify')=='DENIED'
            tasks={r:ask(r,'claim').split() for r in ('VERIFY','DEV')}
            for r,receipt in tasks.items():
                k=r.lower(); assert receipt[:3]==[k+':1','1','worker-'+k]
                assert ask(r,'history '+receipt[0])==ask(r,'publish')=='DENIED'
                msg='done '+' '.join([*receipt[:2],receipt[3]])
                assert ask('VERIFY' if r=='DEV' else 'DEV',msg)=='DENIED'
                assert ask(r,msg)=='OK'
                hist=ask('READER','history '+receipt[0]); assert 'publishing' in hist and receipt[3] not in hist
            assert ask('CONTROL','publish')==ask('CONTROL','publish')=='OK'
            with sqlite3.connect(root/'jobs') as db:
                assert db.execute("select count(*) from jobs where state='succeeded'").fetchone()==(2,)
            print('PASS identity startup, no fallback, scoped claims, foreign lease denial, read authorization')
        finally: p.kill()

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d: run(Path(d))
