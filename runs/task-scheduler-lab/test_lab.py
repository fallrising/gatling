"""Run with Lab.class and sqlite-jdbc on CLASSPATH, Java 21 on PATH."""
import concurrent.futures, multiprocessing, socket, sqlite3, subprocess, tempfile, time
from pathlib import Path


def call(port, msg):
    with socket.create_connection(('127.0.0.1', port), timeout=5) as sock:
        sock.sendall((msg+'\n').encode())
        return sock.makefile().readline().strip()


def claim(port, owner, gate):
    gate.wait(5)
    return call(port, 'claim '+owner)


def run(root):
    db = root/'jobs.db'
    def start():
        proc = subprocess.Popen(['java','Lab',str(db),'500'], stdout=subprocess.PIPE, text=True)
        return proc, int(proc.stdout.readline())
    p, port = start()
    try:
        for _ in range(2): assert call(port,'add one') == 'OK'
        with multiprocessing.Manager() as manager, concurrent.futures.ProcessPoolExecutor(2) as pool:
            gate = manager.Barrier(2)
            contenders = [pool.submit(claim,port,x,gate) for x in ('A','B')]
            replies = [f.result() for f in contenders]
        # A losing claim may observe the winner or hit the documented busy timeout.
        winners=[r for r in replies if r.startswith('one 1 ')]
        assert len(winners)==1 and sum(r in ('EMPTY','BUSY') for r in replies)==1
        old=winners[0]
        time.sleep(.55)
        assert call(port,'claim next')=='EMPTY'  # expiry starts backoff
        time.sleep(1.05)
        new = call(port,'claim next'); assert new.startswith('one 2 '), new
        for op in ('renew','release','fail','done'): assert call(port,op+' '+old)=='STALE'
        assert call(port,'done '+new)=='OK'
        assert call(port,'dropReply')=='UNKNOWN'
        p.kill(); p.wait(); p,port=start()
        assert call(port,'publish')=='OK' and call(port,'publish')=='EMPTY'
        with sqlite3.connect(db) as c: assert c.execute('select id,state,gen from jobs').fetchall()==[('one','succeeded',2)]
        with sqlite3.connect(str(db)+'.sink') as c: assert c.execute('select * from receipts').fetchall()==[('one',)]
        assert call(port,'add conflict')=='OK'
        with sqlite3.connect(db) as lock:
            lock.execute('begin immediate')
            assert call(port,'claim locked')=='BUSY'
            lock.rollback()
        lease=call(port,'claim C'); assert lease.startswith('conflict 1 ')
        assert call(port,'done '+lease)=='OK'
        assert call(port,'dropReply')=='UNKNOWN'
        with sqlite3.connect(str(db)+'.sink') as sink:
            sink.execute("update evidence set result='WRONG' where id='conflict'")
        assert call(port,'publish')=='CONFLICT'
        with sqlite3.connect(db) as c: assert c.execute("select state from jobs where id='conflict'").fetchone()==('quarantine',)
        assert call(port,'add poison')=='OK'
        for i in range(1,4):
            receipt=call(port,'claim F'); assert receipt.startswith(f'poison {i} ')
            assert call(port,'fail '+receipt)=='OK' and call(port,'claim F')=='EMPTY'
            if i<3: time.sleep(i+.05)
        with sqlite3.connect(db) as c: assert c.execute("select state from jobs where id='poison'").fetchone()==('dead',)
        timeline=call(port,'history one')
        assert timeline.startswith('succeeded ') and ':1:'+old.split()[2]+':ready->running' in timeline
        for event in ('lease-expired','rejected-done-lease-mismatch-or-expired','publishing->succeeded'):
            assert event in timeline
        assert all(key.split()[-1] not in timeline for key in (old,new))
        cursor=timeline.split()[-1].split(':')[0]
        assert call(port,'history one '+cursor)=='succeeded' and call(port,'history one')==timeline
        assert call(port,'history absent')=='NOT_FOUND'
        dead=call(port,'history poison'); assert dead.count('worker-fail')==3 and ':3:F:running->dead' in dead
        print('PASS history: owners, generations, rejection, retry exhaustion, cursor, credential omission')
        print('PASS contention, expiry, fencing, restart, receipt reconciliation, retry and dead letter')
    finally:
        p.kill(); p.wait()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d: run(Path(d))
