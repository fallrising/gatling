"""Deterministic JVM kill points and a paused sink; Linux CI."""
import select
import sqlite3
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from test_lab import call


def line(p):
    assert select.select([p.stdout], [], [], 5)[0], 'checkpoint timeout'
    return p.stdout.readline().strip()


def window(db, point):
    with subprocess.Popen(['java', 'FaultLab', str(db), '60000', point], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as p, ThreadPoolExecutor(1) as pool:
        try:
            port = int(line(p))
            assert call(port, 'add first') == 'OK'
            lease = call(port, 'claim A')
            if point == 'before-sink':
                assert call(port, 'done '+lease) == 'OK'
                request = pool.submit(call, port, 'publish')
                assert line(p) == point
                assert call(port, 'add second') == 'OK'
                assert call(port, 'claim B').startswith('second 1 B ')
                assert not request.done()
                p.stdin.write('G'); p.stdin.flush()
                assert request.result() == 'OK'
            else:
                request = pool.submit(call, port, 'done '+lease)
                assert line(p) == point
                p.kill(); p.wait()
                assert request.result() == ''  # no acknowledgement
                with sqlite3.connect(db) as c:
                    pair = c.execute('select state,(select count(*) from outbox where id=jobs.id) from jobs').fetchone()
                assert pair == (('running', 0) if point=='before-outbox' else ('publishing', 1)), pair
                # Restart normally: repeat the unacknowledged completion or drain the saved intent.
                with subprocess.Popen(['java','Lab',str(db),'60000'], stdout=subprocess.PIPE,text=True) as new:
                    try:
                        port = int(line(new))
                        assert call(port,'done '+lease) == ('OK' if point=='before-outbox' else 'STALE')
                        assert call(port,'publish')=='OK' and call(port,'publish')=='EMPTY'
                    finally: new.kill()
            with sqlite3.connect(str(db)+'.sink') as sink:
                assert sink.execute('select * from receipts').fetchall()==[('first',)]
            with sqlite3.connect(db) as c:
                assert c.execute("select state from jobs where id='first'").fetchone()==('succeeded',)
            print('PASS', point)
        finally: p.kill()


if __name__=='__main__':
    for point in ('before-outbox','after-commit','before-sink'):
        with tempfile.TemporaryDirectory() as d: window(Path(d)/'jobs.db',point)
