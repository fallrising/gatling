import unittest
from runtime_abi import compare

class ABI(unittest.TestCase):
    def test_gate(self):
        req=dict(arch='x86_64',glibc_floor='2.38',sonames=['libsqlite3.so.0'],sqlite_symbols=['sqlite3_open'])
        for arch,v,libs,symbols,ok in [('x86_64','2.41',1,1,True),('x86_64','2.9',1,1,False),('aarch64','2.41',1,1,False),('x86_64','2.41',0,1,False),('x86_64','2.41',1,0,False)]:
            with self.subTest(arch=arch,v=v,libs=libs,symbols=symbols):
                r=compare(req,arch,v,set(req['sonames']*libs),set(req['sqlite_symbols']*symbols))
                self.assertEqual(r['static_match'],ok);self.assertEqual(r['deployment'],'not_authorized')

if __name__=='__main__': unittest.main()
