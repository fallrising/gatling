"""Loopback rehearsal only: no tailnet access or persistent credentials."""
import os, secrets, subprocess, tempfile, time
from pathlib import Path
from test_lab import call
from test_windows import line


def run(db):
    keys={r:secrets.token_hex(32) for r in ('CONTROL','DEV','DEV_PEER','VERIFY','READER')}
    def start():
        return subprocess.Popen(['java','IdentityLab',str(db),'2000'],stdout=subprocess.PIPE,text=True,
                                env={**os.environ, **{'LAB_KEY_'+r:k for r,k in keys.items()}})
    def ask(role,msg): return call(port,keys[role]+' '+msg)
    def action(op,lease): return ' '.join([op,*lease[:2],lease[3]])
    with start() as proc:
        try:
            port=int(line(proc)); assert ask('CONTROL','add dev:handoff')=='OK'
            a=ask('DEV','claim').split(); assert a[:3]==['dev:handoff','1','worker-dev']
            # Even a valid, still-live lease is useless to the wrong same-role principal.
            for op in ('renew','release','fail','done'): assert ask('DEV_PEER',action(op,a))=='STALE'
            assert ask('DEV_PEER','claim')=='EMPTY'
            end=time.monotonic()+7
            while time.monotonic()<end:
                result=ask('DEV_PEER','claim')
                if result!='EMPTY': break
                time.sleep(.05)
            b=result.split(); assert b[:3]==['dev:handoff','2','worker-dev-peer']
            assert ask('DEV',action('done',a))=='STALE' and ask('DEV',action('done',b))=='STALE'
            assert ask('DEV_PEER',action('done',b))==ask('CONTROL','publish')=='OK'
        finally: proc.kill()
    old=keys['DEV_PEER']; keys['DEV_PEER']=secrets.token_hex(32)
    with start() as proc:
        try:
            port=int(line(proc)); assert call(port,old+' claim')=='DENIED'
            assert ask('DEV_PEER','claim')=='EMPTY'
            h=ask('READER','history dev:handoff'); assert h.startswith('succeeded ') and ':2:worker-dev-peer:' in h
            assert ask('CONTROL','publish')=='EMPTY'
        finally: proc.kill()
    print('PASS same-kind holder isolation, expiry takeover, durable history, restart key rotation')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d: run(Path(d)/'jobs')
