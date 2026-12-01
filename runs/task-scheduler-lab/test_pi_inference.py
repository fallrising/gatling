import json,sys,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from pi_inference import generate,EXPECTED,PROVIDER,MODEL
from proposal_bridge import task_id

P={'repo':'fallrising/gatling','pr':1,'head':'a'*40,'title':'Pi','checks':['Test'],'operation':'offline-pi-text-v1'}

class PiProfile(unittest.TestCase):
    def test_isolation_and_lease_checkpoints(self):
        seen=[]
        def cli(cmd,**kw):
            seen.append('cli');env=kw['env'];root=Path(env['PI_CODING_AGENT_DIR'])
            self.assertNotIn('OPENAI_API_KEY',env);self.assertNotIn('PILOT_WORKER_KEY',env)
            self.assertNotIn('fixture-secret',repr(cmd));self.assertIn('--no-tools',cmd);self.assertIn('--no-mcp',cmd)
            m=json.loads((root/'models.json').read_text())['providers'];self.assertEqual(set(m),{PROVIDER})
            self.assertEqual(m[PROVIDER]['models'][0]['id'],MODEL);self.assertEqual(m[PROVIDER]['apiKey'],'$GATLING_INFERENCE_KEY')
            self.assertFalse((root/'auth.json').exists());return SimpleNamespace(returncode=0,stdout=EXPECTED)
        with patch.dict('os.environ',{'OPENAI_API_KEY':'never-forward','PILOT_WORKER_KEY':'never-forward'}),patch('pi_inference.subprocess.run',side_effect=cli):
            self.assertEqual(generate(P,1234,'fixture-secret',sys.executable,__file__,lambda:seen.append('guard')),('Pi\n'+EXPECTED+'\n').encode())
        self.assertEqual(seen,['guard','cli','guard'])

    def test_no_launch_without_authority(self):
        with patch('pi_inference.subprocess.run') as cli:
            with self.assertRaises(PermissionError):generate(P,1234,'fixture',sys.executable,__file__,lambda:(_ for _ in ()).throw(PermissionError()))
            cli.assert_not_called()
        self.assertNotEqual(task_id(P),task_id(dict(P,operation='offline-add-v1')))

if __name__=='__main__':unittest.main()
