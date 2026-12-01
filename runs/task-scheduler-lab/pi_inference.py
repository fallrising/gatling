"""No-tool Pi worker profile. Never repoint a native provider (and its stored credentials)."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

PROVIDER='gatling-thinrouter';MODEL='gatling-pi-text'
EXPECTED='Hello from the offline gateway.'


def generate(p,port,key,node,cli,guard):
    if p.get('operation')!='offline-pi-text-v1' or not 0<int(port)<65536:raise ValueError('unapproved Pi profile')
    if not all(Path(s).is_absolute() and Path(s).is_file() for s in (node,cli)):raise ValueError('explicit installed CLI required')
    with tempfile.TemporaryDirectory(prefix='gatling-pi-') as tmp:
        root=Path(tmp);config=root/'agent';config.mkdir(mode=0o700)
        models={'providers':{PROVIDER:{'baseUrl':f'http://127.0.0.1:{int(port)}/v1','api':'openai-completions',
                    'apiKey':'$GATLING_INFERENCE_KEY','models':[{'id':MODEL,'reasoning':False,'input':['text'],'maxTokens':128}]}}}
        (config/'models.json').write_text(json.dumps(models));(config/'settings.json').write_text(json.dumps({'retry':{'enabled':False,'provider':{'maxRetries':0,'timeoutMs':3000}}}))
        # Allowlist env: no queue lease, no stored native credentials, no upstream/admin key.
        env={'HOME':tmp,'PI_CODING_AGENT_DIR':str(config),'PATH':str(Path(node).parent)+':/usr/bin:/bin',
             'PI_OFFLINE':'1','GATLING_INFERENCE_KEY':key}
        command=[node,cli,'-p','--offline','--no-session','--no-tools','--no-extensions','--no-mcp','--no-skills',
                 '--no-context-files','--no-prompt-templates','--no-themes','--provider',PROVIDER,'--model',MODEL,
                 '--thinking','off','--system-prompt','Return the fixture greeting as plain text. No tools.']
        guard()
        # Trusted localhost synthetic upstream; stderr is not a credential-safe artifact.
        r=subprocess.run(command,input=json.dumps({'title':p['title'],'checks':p['checks']}),text=True,capture_output=True,
                         timeout=10,cwd=tmp,env=env)
        guard()
        if r.returncode or r.stdout.strip()!=EXPECTED:raise RuntimeError('Pi fixture response not accepted')
        return (p['title']+'\n'+r.stdout.strip()+'\n').encode()
