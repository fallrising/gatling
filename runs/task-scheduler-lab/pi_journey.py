"""Real Pi CLI -> real thinrouter -> local fixture, within the proposal acceptance journey."""
import argparse,json,os,subprocess,sys,tempfile
from pathlib import Path
from gateway_journey import PIN
from pi_inference import MODEL,PROVIDER
from test_node import run


def journey(source,binary,node,cli,export):
    if not os.environ.get('PILOT_BUNDLE'):raise ValueError('runtime required')
    if subprocess.check_output(['git','-C',source,'rev-parse','HEAD'],text=True).strip()!=PIN:raise ValueError('wrong gateway revision')
    subprocess.run(['git','-C',source,'diff','--quiet','HEAD','--','gateways/pokercase'],check=True)
    sys.path.insert(0,str(source/'gateways/pokercase/scripts'))
    from offline_fixture import Fixture
    from offline_walkthrough import Gateway
    with tempfile.TemporaryDirectory() as scratch,Fixture() as fixture:
        d=Path(scratch);g=Gateway(binary,fixture,d)
        version=subprocess.check_output([node,cli,'--version'],env={'HOME':scratch,'PATH':'/usr/bin:/bin','PI_OFFLINE':'1'},cwd=d,text=True,timeout=10).strip()
        if version!='1.7.0':raise ValueError('Pi version not verified')
        try:
            g.start();g.key=g.api('POST','keys',{'name':'pi-fixture-only'})['secret']
            cid=g.api('POST','connections',{'name':'fixture','base_url':fixture.base_url,'api_key':fixture.api_key,'default_model':'demo-text'})['id']
            g.api('POST','routes',{'public_model':MODEL,'targets':[{'connection_id':cid,'model_override':'demo-text'}]})
            work=d/'scheduler';work.mkdir()
            run(work,explicit=True,proposal=True,export=export,inference=(g.port,g.key),pi_cli=(node,cli))
            rows=g.api('GET','usage')['data'];events=fixture.snapshot()
            if len(rows)!=1 or len(events)!=1 or fixture.denied_count:raise RuntimeError('unexpected inference count')
            r=rows[0];e=events[0]
            if (r['public_model'],r['status'],e['model'],e['status'],e['stream'])!=(MODEL,200,'demo-text',200,True):raise RuntimeError('route/stream mismatch')
            (export/'pi.json').write_text(json.dumps(dict(cli='pi',version=version,provider=PROVIDER,model=MODEL,
                gateway_commit=PIN,upstream='demo-text fixture',stream=e['stream'],accounted_calls=len(rows),tools_enabled=False,
                native_auth_access=False,live_provider_calls=0),indent=2)+'\n')
            print('PASS Pi 1.7.0: isolated gateway provider, one stream, one accepted receipt')
        finally:g.stop()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','binary','node','cli','export'):p.add_argument(name,type=Path)
    journey(*(v.resolve() for v in vars(p.parse_args()).values()))
