"""Ephemeral test CA; both transport and worker authentication are real, local only."""
import hashlib, os, secrets, socket, ssl, subprocess, tempfile
import argparse
from pathlib import Path
from test_windows import line
from test_lab import call


def run(d, explicit=False, dns_only=False, handoff=False, split=False, proposal=False, export=None, inference=None, delayed_request=None, pi_cli=None):
    endpoint=['127.0.0.1'] if explicit else []
    pw=secrets.token_hex(16)
    def cmd(*args): subprocess.run(args,cwd=d,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    cmd('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=fixture','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign','-keyout','ca.key','-out','ca.crt')
    for n in ('server','a','b','other'):
        cmd('openssl','req','-new','-newkey','rsa:2048','-nodes','-subj','/CN='+n,'-keyout',n+'.key','-out',n+'.csr')
        (d/'ext').write_text(('subjectAltName=DNS:localhost,IP:127.0.0.1' if explicit and not dns_only else 'subjectAltName=DNS:localhost')+'\nextendedKeyUsage='+('serverAuth' if n=='server' else 'clientAuth')+'\n')
        cmd('openssl','x509','-req','-in',n+'.csr','-CA','ca.crt','-CAkey','ca.key','-CAcreateserial','-days','1','-extfile','ext','-out',n+'.crt')
    cmd('openssl','pkcs12','-export','-inkey','server.key','-in','server.crt','-certfile','ca.crt','-out','server.p12','-passout','pass:'+pw)
    cmd('keytool','-importcert','-noprompt','-storetype','PKCS12','-keystore','trust.p12','-storepass',pw,'-file','ca.crt')
    keys={k:secrets.token_hex(32) for k in ('CONTROL','DEV','DEV_PEER','READER','VERIFY')}
    env={**os.environ,**{'LAB_KEY_'+k:v for k,v in keys.items()}}
    pins={'LAB_PIN_'+k:hashlib.sha256(ssl.PEM_cert_to_DER_cert((d/(n+'.crt')).read_text())).hexdigest() for k,n in [('DEV','a'),('DEV_PEER','b')]}
    bundle=os.environ.get('PILOT_BUNDLE')
    launcher=str(Path(bundle).resolve()/'launch') if bundle else 'java'
    isolated={'PATH':'/nonexistent','LD_LIBRARY_PATH':'','CLASSPATH':'','JAVA_HOME':''} if bundle else {}
    env.update(isolated)
    with subprocess.Popen([launcher,'IdentityLab',str(d/'jobs'),'2000' if delayed_request else '6000' if split or proposal else ('3000' if handoff else '60000')],env=env,stdout=subprocess.PIPE,text=True) as backend:
        try:
            port=int(line(backend))
            if not proposal: assert call(port,keys['CONTROL']+' add dev:x')=='OK'
            gate_env={**os.environ,**isolated,**pins,'LAB_KEY_DEV':keys['DEV'],'LAB_KEY_DEV_PEER':keys['DEV_PEER'],'LAB_STORE_PASS':pw}
            with subprocess.Popen([launcher,'NodeGate',str(port),str(d/'server.p12'),str(d/'trust.p12'),*endpoint],env=gate_env,stdout=subprocess.PIPE,text=True) as gate:
                try:
                    entry=int(line(gate))
                    if explicit: assert entry==18443
                    def ask(n,msg):
                        ctx=ssl.create_default_context(cafile=str(d/'ca.crt'))
                        if n: ctx.load_cert_chain(d/(n+'.crt'),d/(n+'.key'))
                        with socket.create_connection(('127.0.0.1',entry),timeout=5) as tcp,ctx.wrap_socket(tcp,server_hostname='127.0.0.1' if handoff else 'localhost') as s:
                            s.sendall((msg+'\n').encode());return s.makefile().readline().strip()
                    if delayed_request:
                        from inference_window import check
                        check(d,keys,ask,lambda cmd:call(port,keys['CONTROL']+' '+cmd),
                              lambda:call(port,keys['READER']+' history dev:x'),delayed_request);return
                    if proposal:
                        from proposal_demo import run as journey
                        journey(d,keys,entry,lambda cmd:call(port,keys['CONTROL']+' '+cmd),
                                lambda key:call(port,keys['READER']+' history '+key),export,inference,pi_cli);return
                    if split:
                        from split_check import check
                        check(d,keys,lambda cmd: call(port,keys['CONTROL']+' '+cmd),
                              lambda: call(port,keys['READER']+' history dev:x'))
                        return
                    if handoff:
                        from handoff_check import rehearse
                        rehearse(lambda cmd: ask('a',keys['DEV']+' '+cmd),
                                 lambda cmd: ask('b',keys['DEV_PEER']+' '+cmd),
                                 lambda cmd: call(port,keys['CONTROL']+' '+cmd),
                                 lambda: call(port,keys['READER']+' history dev:x'),d/'jobs')
                        return
                    # Two authenticated idle sessions occupy the pilot budget. Excess work
                    # is rejected before TLS/forwarding; no retry or load generator here.
                    ctx=ssl.create_default_context(cafile=str(d/'ca.crt'))
                    ctx.load_cert_chain(d/'a.crt',d/'a.key')
                    def idle():
                        return ctx.wrap_socket(socket.create_connection(('127.0.0.1',entry),timeout=9),server_hostname='localhost')
                    with idle() as first, idle() as second:
                        try: ask('a',keys['DEV']+' claim')
                        except (ssl.SSLError,ConnectionResetError): pass
                        else: raise AssertionError('excess session admitted')
                        for held in (first,second): assert held.recv(1)==b''
                    assert call(port,keys['READER']+' history dev:x').startswith('ready ')
                    print('PASS two-slot admission, excess rejected, idle slots reclaimed without queue mutation')
                    try: assert not ask(None,keys['DEV']+' claim')
                    except (ssl.SSLError,ConnectionResetError): pass
                    for n,k in [('a','DEV_PEER'),('b','DEV'),('other','DEV'),('a','CONTROL')]: assert ask(n,keys[k]+' claim')=='DENIED'
                    assert ask('a',keys['DEV']+' publish')=='DENIED'
                    lease=ask('b',keys['DEV_PEER']+' claim').split();assert lease[:3]==['dev:x','1','worker-dev-peer']
                    assert ask('b',keys['DEV_PEER']+' done dev:x 1 '+lease[3])=='OK'
                    assert call(port,keys['CONTROL']+' publish')=='OK'
                    if bundle:
                        cmd('openssl','pkcs12','-export','-inkey','b.key','-in','b.crt','-certfile','ca.crt','-out','b.p12','-passout','pass:'+pw)
                        assert call(port,keys['CONTROL']+' add dev:runtime-smoke')=='OK'
                        completed=subprocess.run([launcher,'SmokeWorker',str(entry),str(d/'b.p12'),str(d/'trust.p12'),*endpoint],timeout=15,capture_output=True,text=True,
                                       env={**isolated,'LAB_STORE_PASS':pw,'LAB_KEY_DEV_PEER':keys['DEV_PEER']})
                        if dns_only:
                            assert completed.returncode!=0 and 'SSLHandshakeException' in completed.stderr
                            assert call(port,keys['READER']+' history dev:runtime-smoke').startswith('ready ')
                            print('PASS wrong IP SAN rejected before claim');return
                        completed.check_returncode();print(completed.stdout.strip())
                        assert call(port,keys['CONTROL']+' publish')=='OK'
                        assert call(port,keys['READER']+' history dev:runtime-smoke').startswith('succeeded ')
                    print('PASS authenticated TLS peer + bearer binding, unknown peer, worker-only ingress, valid completion')
                finally: gate.kill()
        finally: backend.kill()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--explicit',action='store_true');p.add_argument('--dns-only',action='store_true');p.add_argument('--handoff',action='store_true');p.add_argument('--split',action='store_true');p.add_argument('--proposal',action='store_true');p.add_argument('--export',type=Path);args=p.parse_args()
    if args.proposal and (not args.explicit or args.split or args.handoff or args.dns_only): p.error('proposal requires explicit mode alone')
    if args.export and not args.proposal: p.error('export requires proposal')
    if args.split and (not args.explicit or args.dns_only or args.handoff): p.error('split requires explicit mode alone')
    if args.handoff and (not args.explicit or args.dns_only): p.error('handoff requires explicit IP with matching SAN')
    if (args.explicit and not os.environ.get('PILOT_BUNDLE')) or (args.dns_only and not args.explicit): p.error('endpoint tests require bundle and explicit mode')
    with tempfile.TemporaryDirectory() as d: run(Path(d),args.explicit,args.dns_only,args.handoff,args.split,args.proposal,args.export)
