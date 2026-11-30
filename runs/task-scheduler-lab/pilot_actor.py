"""One phase-B synthetic actor. No control/reader key; keep the lease in memory."""
import argparse
import ipaddress
import os
import select
import socket
import ssl
import sys
import time

TASK = 'dev:x'


def expect(value, message):
    if not value: raise RuntimeError(message)


def run(role, host, ca, cert, private_key):
    ip = ipaddress.IPv4Address(host)
    expect(str(ip) == '127.0.0.1' or ip in ipaddress.IPv4Network('100.64.0.0/10'), 'invalid pilot address')
    key = os.environ['PILOT_WORKER_KEY']
    ctx = ssl.create_default_context(cafile=ca)
    ctx.load_cert_chain(cert, private_key)

    def ask(cmd):
        with socket.create_connection((str(ip),18443),timeout=3) as tcp, ctx.wrap_socket(tcp,server_hostname=str(ip)) as conn:
            conn.sendall((key+' '+cmd+'\n').encode('ascii'))
            reply = conn.makefile('rb').readline(513)
            expect(len(reply)<=512 and reply.endswith(b'\n'), 'incomplete reply; do not blindly retry')
            return reply.decode('ascii').strip()

    reply = ask('claim')
    if role == 'B':
        expect(reply=='EMPTY', 'B must not claim before expiry')
        print('WAIT B',flush=True)
        deadline = time.monotonic()+20
        while reply=='EMPTY' and time.monotonic()<deadline:
            time.sleep(.2)
            reply = ask('claim')
    parts = reply.split()
    generation,owner = ('1','worker-dev') if role=='A' else ('2','worker-dev-peer')
    expect(len(parts)==4 and parts[:3]==[TASK,generation,owner], 'unexpected claim; stop fixture')
    print('HELD '+role+' '+generation,flush=True)
    expect(select.select([sys.stdin],[],[],15)[0] and sys.stdin.readline().strip()=='CHECK', 'operator barrier closed or expired')
    for op in (('renew','release','fail','done') if role=='A' else ('done',)):
        expect(ask(f'{op} {TASK} {generation} {parts[3]}')==('STALE' if role=='A' else 'OK'), 'result unconfirmed; stop and inspect history')
    print('FENCED A' if role=='A' else 'COMPLETED B',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('role',choices=('A','B'))
    for name in ('host','ca','cert','private_key'): p.add_argument(name)
    args=p.parse_args();run(**vars(args))
