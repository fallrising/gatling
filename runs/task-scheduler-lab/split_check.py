"""Drive independent synthetic workers by redacted checkpoints, not shared lease tokens."""
from contextlib import ExitStack
from pathlib import Path
import select
import sqlite3
import subprocess
import sys


def check(d,keys,control,history,*,task='dev:x',actor_command=None,inference=None,pi_cli=None):
    with ExitStack() as cleanup:
        def spawn(role,n,key):
            command=actor_command(role,n) if actor_command else [sys.executable,Path(__file__).with_name('pilot_actor.py'),role,'127.0.0.1',d/'ca.crt',d/(n+'.crt'),d/(n+'.key')]
            p=subprocess.Popen(command,
                               env={'PILOT_WORKER_KEY':keys[key],**({'LOCAL_NODE_BIN':str(pi_cli[0]),'LOCAL_PI_CLI':str(pi_cli[1])} if pi_cli and role=='B' else {}),**({'LOCAL_INFERENCE_PORT':str(inference[0]),'LOCAL_INFERENCE_KEY':inference[1]} if inference and role=='B' else {})},stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
            def stop():
                if p.poll() is None: p.kill()
                p.wait(timeout=3);p.stdin.close();p.stdout.close()
            cleanup.callback(stop);return p
        def wait(p,expected):
            assert select.select([p.stdout],[],[],20)[0], 'checkpoint timeout'
            assert p.stdout.readline().strip()==expected, 'unexpected checkpoint'
        def advance(p): p.stdin.write('CHECK\n');p.stdin.flush()
        a=spawn('A','a','DEV');wait(a,'HELD A 1')
        b=spawn('B','b','DEV_PEER');wait(b,'WAIT B');wait(b,'HELD B 2')
        advance(a);wait(a,'FENCED A');assert a.wait(timeout=3)==0 and control('publish')=='EMPTY'
        advance(b);wait(b,'COMPLETED B');assert b.wait(timeout=3)==0
        assert control('publish')=='OK' and control('publish')=='EMPTY'
        log=history();assert log.startswith('succeeded ') and ':2:worker-dev-peer:running->publishing' in log
        with sqlite3.connect(f'file:{d}/jobs.sink?mode=ro',uri=True) as c:
            assert c.execute('select id,result from evidence').fetchall()==[(task,'PASS:'+task)]
            assert c.execute('select id from receipts').fetchall()==[(task,)]
        print('PASS split actors: A fenced before B completed, one PASS receipt')
