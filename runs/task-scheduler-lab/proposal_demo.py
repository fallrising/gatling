"""One offline acceptance journey. Export only nonsecret product/evidence on request."""
import json,sqlite3,sys
from pathlib import Path
from fake_board import Board
from proposal_bridge import Bridge,REPO,canonical,sha,task_id
from split_check import check


def run(d,keys,port,control,history,export=None,inference=None,pi_cli=None):
    board=Board(d/'github.db'); bridge=Bridge(d/'bridge.db')
    p=dict(repo=REPO,pr=17,head='a'*40,title='Review the mobile task status',checks=['Show the active worker','Link the final receipt'])
    if inference:p.update(operation='offline-add-v1',title='Verify the approved offline calculation',checks=['Use add once for 2 + 3','Return Tool result: 5.'])
    if pi_cli:p.update(operation='offline-pi-text-v1',title='Verify Pi CLI delivery',checks=['Return the fixture greeting via thinrouter'])
    key=task_id(p);board.update(p)
    for cid in (11,12):board.approve(cid,p,key)
    assert bridge.capture(board,11)==bridge.capture(board,11)==bridge.capture(board,12)==key
    # A lost add acknowledgement must replay with the same queue ID.
    def dropped(cmd):
        assert control(cmd)=='OK';raise TimeoutError('queue reply lost')
    try: bridge.enqueue(key,dropped)
    except TimeoutError: pass
    else: raise AssertionError('expected lost queue response')
    bridge=Bridge(d/'bridge.db');bridge.enqueue(key,control);bridge.enqueue(key,control)
    modified={**p,'head':'b'*40,'title':'A different request'};board.update(modified);board.approve(13,modified,key)
    assert bridge.capture(board,13)=='BLOCKED' and bridge.snapshot(key)==p
    snap=d/'approved.json';snap.write_text(canonical(bridge.snapshot(key)));artifact=d/'checklist.txt'
    assert bridge.report(key,history,b'',board)=='NOT_READY'
    def command(role,n):return [sys.executable,Path(__file__).with_name('proposal_actor.py'),role,str(port),d/'ca.crt',d/(n+'.crt'),d/(n+'.key'),snap,artifact]
    check(d,keys,control,lambda:history(key),task=key,actor_command=command,inference=inference,pi_cli=pi_cli)
    with sqlite3.connect(d/'jobs') as db:assert db.execute('select id,gen,state from jobs').fetchall()==[(key,2,'succeeded')]
    data=artifact.read_bytes()
    try:bridge.report(key,history,b'invalid',board)
    except ValueError:pass
    else:raise AssertionError('bad product accepted')
    board.post(17,key,'untrusted reply',user=999);board.drop_reply=True
    try:bridge.report(key,history,data,board)
    except TimeoutError:pass
    else:raise AssertionError('expected lost board acknowledgement')
    # Simulate an entirely new bridge and board reader with temporarily stale visibility.
    bridge=Bridge(d/'bridge.db');board=Board(d/'github.db');board.hidden=True
    assert bridge.report(key,history,data,board)=='uncertain';board.hidden=False
    assert bridge.report(key,history,data,board)==bridge.report(key,history,data,board)=='sent'
    rows=board.find(17,key);assert len(rows)==1 and not board.find(18,key)
    receipt=json.loads(rows[0]['body']);assert receipt==dict(repo=REPO,pr=17,approval_comment=11,head=p['head'],task=key,result='PASS',generation=2,artifact_sha256=sha(data),artifact_ref='fixture:sha256:'+sha(data))
    assert Board(d/'github.db').download(receipt['artifact_ref'])==data
    evidence={'board':'sqlite fixture, not GitHub','pr':17,'receipt_id':rows[0]['id'],'receipt':receipt,'latest_unapproved_head':modified['head'],'java_tasks':1,'valid_public_receipts':1,'events':history(key)}
    if export:
        export=Path(export);export.mkdir(mode=0o700,parents=True,exist_ok=False)
        (export/'approved.json').write_text(canonical(p));(export/'checklist.txt').write_bytes(data);(export/'receipt.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(f'PASS mock PR #17 -> one pinned task -> generation 2 -> artifact -> one reconciled receipt #{rows[0]["id"]}')
