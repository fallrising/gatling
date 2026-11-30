import json
import unittest
from pilot_preflight import inspect


class Preflight(unittest.TestCase):
    def setUp(self):
        self.bindings = {'hzv':'private-node-a','de-1':'private-node-b'}
        self.nodes = [dict(ID=v, HostName='private-host', DNSName=k+'.example.',
                           TailscaleIPs=['private-address'], Online=True) for k,v in self.bindings.items()]
        self.status = dict(Self=self.nodes[0], Peer={'secret':self.nodes[1]}, BackendState='Running')

    def test_known_nodes_still_require_policy(self):
        r = inspect(self.status,self.bindings)
        self.assertTrue(r['inventory_matched']); self.assertEqual(r['deployment'],'blocked')
        self.assertNotIn('private',json.dumps(r))

    def test_name_is_not_identity(self):
        self.assertEqual(inspect(self.status,{})['roles']['hzv'],'name_only_unconfirmed')
        self.nodes[1]['DNSName']='hzv.example.'
        self.assertEqual(inspect(self.status,{})['roles'],{'hzv':'ambiguous','de-1':'not_visible'})

    def test_stale_binding_does_not_fall_back(self):
        self.assertEqual(inspect(self.status,{'hzv':'obsolete'})['roles']['hzv'],'not_visible')
        self.nodes[1]['Online']=False
        self.assertEqual(inspect(self.status,self.bindings)['roles']['de-1'],'not_online')

    def test_same_node_cannot_fill_both_roles(self):
        with self.assertRaises(ValueError): inspect(self.status,dict.fromkeys(self.bindings,'same'))


if __name__=='__main__': unittest.main()
