"""Offline synthetic worker. No shell/model; the only product is a bounded text checklist."""
import json,os,select,socket,ssl,sys,time
from pathlib import Path
from proposal_bridge import task_id,product


def run(role,port,ca,cert,keyfile,snapshot,out):
    p=json.loads(Path(snapshot).read_text());task=task_id(p)
    ctx=ssl.create_default_context(cafile=ca);ctx.load_cert_chain(cert,keyfile)
    def ask(command):
        with socket.create_connection(('127.0.0.1',int(port)),timeout=3) as raw,ctx.wrap_socket(raw,server_hostname='127.0.0.1') as tls:
            tls.sendall((os.environ['PILOT_WORKER_KEY']+' '+command+'\n').encode())
            return tls.makefile().readline(513).strip()
    claim=ask('claim')
    if role=='B':
        if claim!='EMPTY':raise RuntimeError('expected active first lease')
        print('WAIT B',flush=True);until=time.monotonic()+20
        while claim=='EMPTY' and time.monotonic()<until:time.sleep(.2);claim=ask('claim')
    gen,owner=('1','worker-dev') if role=='A' else ('2','worker-dev-peer')
    fields=claim.split()
    if len(fields)!=4 or fields[:3]!=[task,gen,owner]:raise RuntimeError('unexpected task/lease')
    print(f'HELD {role} {gen}',flush=True)
    if not select.select([sys.stdin],[],[],15)[0] or sys.stdin.readline().strip()!='CHECK':raise RuntimeError('barrier timeout')
    if role=='B':
        if p.get('operation') in ('offline-add-v1','offline-pi-text-v1'):
            def lease_command(op):
                if ask(f'{op} {task} {gen} {fields[3]}')!='OK':raise RuntimeError('inference authority denied; do not retry')
            lease_command('begininfer')
            route=(p,os.environ['LOCAL_INFERENCE_PORT'],os.environ['LOCAL_INFERENCE_KEY'])
            if p['operation']=='offline-pi-text-v1':
                from pi_inference import generate
                data=generate(*route,os.environ['LOCAL_NODE_BIN'],os.environ['LOCAL_PI_CLI'],lambda:lease_command('renew'))
            else:
                from tool_agent import infer
                data=infer(*route,lambda:lease_command('renew'))
        else:data=product(p)
        with Path(out).open('xb') as f:f.write(data)
    for op in (('renew','release','fail','done') if role=='A' else ('done',)):
        if ask(f'{op} {task} {gen} {fields[3]}')!=('STALE' if role=='A' else 'OK'):raise RuntimeError('completion not confirmed')
    print('FENCED A' if role=='A' else 'COMPLETED B',flush=True)

if __name__=='__main__':run(*sys.argv[1:])
