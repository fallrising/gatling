"""Bounded single-job rehearsal. Workers only use the authenticated ingress."""
import sqlite3
import time


def rehearse(worker_a, worker_b, control, history, job_db):
    task = 'dev:x'
    a = worker_a('claim').split()
    assert len(a) == 4 and a[:3] == [task, '1', 'worker-dev']
    assert worker_b('claim') == 'EMPTY'
    assert 'lease-expired' not in history()  # B tried during A's active lease

    # A sends no heartbeat. Only the scheduler's clock decides when the job is due.
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        time.sleep(.15)
        reply = worker_b('claim')
        if reply != 'EMPTY': break
    else: raise AssertionError('no takeover within bounded window')
    b = reply.split()
    assert len(b) == 4 and b[:3] == [task, '2', 'worker-dev-peer']
    for op in ('renew','release','fail','done'):
        assert worker_a(f'{op} {task} 1 {a[3]}') == 'STALE'
    assert control('publish') == 'EMPTY'  # stale completion did not enqueue an effect
    assert worker_b(f'done {task} 2 {b[3]}') == 'OK'
    assert control('publish') == 'OK' and control('publish') == 'EMPTY'

    log = history()
    assert log.startswith('succeeded ') and a[3] not in log and b[3] not in log
    assert ':1:worker-dev:lease-expired' in log
    assert log.count(':2:worker-dev-peer:running->publishing') == 1
    assert log.count('publishing->succeeded') == 1
    for op in ('renew','release','fail','done'):
        assert f':1:null:rejected-{op}-lease-mismatch-or-expired' in log
    # The synthetic sink keys receipts by task, not generation. Attribute the result
    # using the committed generation and accepted completion in the authority DB.
    with sqlite3.connect(f'file:{job_db}?mode=ro',uri=True) as db:
        assert db.execute('select id,state,gen,owner from jobs').fetchall()==[(task,'succeeded',2,'worker-dev-peer')]
        assert db.execute('select count(*) from outbox').fetchone()==(0,)
    with sqlite3.connect(f'file:{job_db}.sink?mode=ro',uri=True) as db:
        assert db.execute('select id from receipts').fetchall()==[(task,)]
        assert db.execute('select id,result from evidence').fetchall()==[(task,'PASS:'+task)]
    print('PASS mTLS takeover: A/gen1 expired, B/gen2 completed, 4 stale operations rejected, 1 receipt')
