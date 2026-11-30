"""Static precheck, not an authorization or an execution test. Linux/glibc x86_64 only."""
import ctypes
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path


def output(*args):
    return subprocess.check_output(args, env={**os.environ,'LC_ALL':'C'},text=True)


def version(s): return tuple(map(int,s.split('.')))


def requirements(root):
    supplied, needed, versions, sqlite = set(), set(), set(), set()
    for f in root.rglob('*'):
        if f.is_symlink() or not f.is_file(): continue
        with f.open('rb') as stream:
            if stream.read(4)!=b'\x7fELF': continue
        h=output('readelf','-Wh',f)
        if 'Advanced Micro Devices X86-64' not in h or 'ELF64' not in h: raise ValueError('unexpected bundle architecture')
        dyn=output('readelf','-Wd',f)
        supplied.add(f.name); supplied.update(re.findall(r'\(SONAME\).*?\[(.*?)\]',dyn))
        needed.update(re.findall(r'\(NEEDED\).*?\[(.*?)\]',dyn))
        syms=output('readelf','-W','--dyn-syms',f)
        for line in syms.splitlines():
            if ' UND ' in line:
                versions.update(re.findall(r'@GLIBC_(\d+(?:\.\d+)+)',line))
                sqlite.update(re.findall(r'\bUND (sqlite3_\w+)',line))
    if not versions or not sqlite: raise ValueError('incomplete runtime/JNI input')
    return dict(arch='x86_64',glibc_floor=max(versions,key=version),sonames=sorted(needed-supplied),sqlite_symbols=sorted(sqlite))


def compare(req,arch,glibc,names,symbols):
    missing=sorted(set(req['sonames'])-names); unresolved=sorted(set(req['sqlite_symbols'])-symbols)
    return dict(static_match=arch==req['arch'] and version(glibc)>=version(req['glibc_floor']) and not missing and not unresolved,
                arch=arch,glibc=glibc,missing_sonames=missing,missing_sqlite_symbols=unresolved,deployment='not_authorized')


def probe(req):
    cache=output('/sbin/ldconfig','-p')
    names=set(re.findall(r'^\s*(\S+) \([^)]*x86-64[^)]*\) =>',cache,re.M))
    try: lib=ctypes.CDLL('libsqlite3.so.0'); symbols={s for s in req['sqlite_symbols'] if hasattr(lib,s)}
    except OSError: symbols=set()
    return compare(req,platform.machine(),os.confstr('CS_GNU_LIBC_VERSION').split()[1],names,symbols)


if __name__=='__main__':
    mode,arg=sys.argv[1:]
    if mode=='build': print(json.dumps(requirements(Path(arg)),sort_keys=True))
    elif mode=='probe':
        r=probe(json.loads(arg));print(json.dumps(r,sort_keys=True));sys.exit(0 if r['static_match'] else 2)
    else: raise SystemExit('use build DIR or probe JSON')
