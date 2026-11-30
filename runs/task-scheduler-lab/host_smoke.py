"""Local-only phase A acceptance; no SSH, tailnet listener or deployment action."""
import hashlib
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import tarfile
import tempfile

# This is the reviewed artifact, not a digest obtained from its download directory.
CANDIDATE = '183254676c9fde966f91ef82c1b543d5a550ddbb96ac0577db0870c0c99c7acd'


def check(source):
    with open(source,'rb') as archive:
        if hashlib.file_digest(archive,'sha256').hexdigest()!=CANDIDATE:
            raise ValueError('candidate digest mismatch')
        archive.seek(0)
        with tempfile.TemporaryDirectory(prefix='gatling-host-smoke-') as scratch:
            root=Path(scratch); image=root/'image'; image.mkdir()
            with tarfile.open(fileobj=archive,mode='r:gz') as tf:
                tf.extractall(image,filter='data')
            subprocess.run(['sha256sum','--quiet','-c','SHA256SUMS'],cwd=image,check=True,timeout=60)
            keys={'LAB_KEY_'+r:secrets.token_hex(32) for r in ('CONTROL','READER','DEV','VERIFY')}
            with subprocess.Popen([image/'launch','IdentityLab',root/'fixture.db','30000'],
                                  env={**keys,'PATH':'/nonexistent','HOME':scratch},stdout=subprocess.PIPE,text=True) as proc:
                try:
                    if not select.select([proc.stdout],[],[],10)[0]: raise TimeoutError('startup timeout')
                    port=int(proc.stdout.readline())
                    def ask(role,msg):
                        with socket.create_connection(('127.0.0.1',port),timeout=3) as conn:
                            conn.sendall((keys['LAB_KEY_'+role]+' '+msg+'\n').encode())
                            return conn.makefile().readline().strip()
                    if ask('CONTROL','add dev:host-smoke')!='OK' or not ask('READER','history dev:host-smoke').startswith('ready '):
                        raise RuntimeError('JDBC write/read failed')
                finally:
                    proc.kill();proc.wait(timeout=5)
    print('PASS candidate digest, unpack, JVM startup, loopback JDBC write/read, cleanup')

if __name__=='__main__': check(sys.argv[1])
