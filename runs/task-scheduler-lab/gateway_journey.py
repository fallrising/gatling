"""Run M7 against pinned newclear offline fixture and an actual thinrouter executable."""
import argparse, hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path
from test_node import run

PIN='699590379d3a55c32b3b9b4da6fc1bbe4a95de7e'


def journey(root,binary,export):
    if not os.environ.get('PILOT_BUNDLE'): raise ValueError('verified Java bundle required')
    scripts=root/'gateways/pokercase/scripts'
    if subprocess.check_output(['git','-C',root,'rev-parse','HEAD'],text=True).strip()!=PIN:raise ValueError('wrong gateway source')
    subprocess.run(['git','-C',root,'diff','--quiet','HEAD','--','gateways/pokercase'],check=True)
    sys.path.insert(0,str(scripts))
    from offline_fixture import Fixture
    from offline_walkthrough import Gateway
    with tempfile.TemporaryDirectory() as tmp,Fixture() as fixture:
        d=Path(tmp);g=Gateway(binary,fixture,d)
        try:
            g.start();g.key=g.api('POST','keys',{'name':'fixture-inference-only'})['secret']
            cid=g.api('POST','connections',{'name':'loopback-fake','base_url':fixture.base_url,'api_key':fixture.api_key,'default_model':'demo-tool'})['id']
            g.api('POST','routes',{'public_model':'gatling-add','targets':[{'connection_id':cid,'model_override':'demo-tool'}]})
            node=d/'node';node.mkdir()
            run(node,explicit=True,proposal=True,export=export,inference=(g.port,g.key))
            rows=g.api('GET','usage')['data'];events=fixture.snapshot()
            assert len(rows)==len(events)==2 and fixture.denied_count==0
            assert all(r['public_model']=='gatling-add' and r['status']==200 and r['prompt_tokens']==5 and r['completion_tokens']==3 for r in rows)
            assert all(e['kind']=='upstream' and e['model']=='demo-tool' and e['status']==200 for e in events)
            with binary.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
            report=dict(gateway_source=PIN,binary_sha256=digest,client='Chat Completions',route='gatling-add',upstream='synthetic demo-tool',calls=2,tool='add',tool_calls=1,synthetic_usage={'input':10,'output':6},external_provider_calls=0)
            (export/'gateway.json').write_text(json.dumps(report,indent=2)+'\n')
            print('PASS real thinrouter: two accounted local calls; one approved add; no live provider')
            expired=d/'expired';expired.mkdir()
            run(expired,explicit=True,delayed_request=lambda body:json.loads(g.infer('chat',body)))
            after=g.api('GET','usage')['data'];assert len(after)==3 and len(fixture.snapshot())==3 and fixture.denied_count==0
            assert all(r['public_model']=='gatling-add' and r['status']==200 for r in after)
            (export/'inference-window.json').write_text(json.dumps(dict(extra_accounted_requests=1,tool_actions=0,
                    replayed_requests=0,board_receipts=0,state='quarantine',live_provider=False),indent=2)+'\n')
        finally:g.stop()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('binary',type=Path);p.add_argument('export',type=Path);a=p.parse_args()
    journey(a.source.resolve(),a.binary.resolve(),a.export.resolve())
