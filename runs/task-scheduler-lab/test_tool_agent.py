import copy
import unittest
from tool_agent import execute,step
from proposal_bridge import task_id

CALL={'choices':[{'finish_reason':'tool_calls','message':{'role':'assistant','tool_calls':[{'type':'function','id':'call_1','function':{'name':'add','arguments':'{"a":2,"b":3}'}}]}}]}
FINAL={'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':'Tool result: 5.'}}]}
P={'repo':'fallrising/gatling','pr':1,'head':'a'*40,'title':'Test','checks':['Verify']}

class AgentContract(unittest.TestCase):
    def test_two_turn_budget(self):
        turns=[]
        def request(body):
            turns.append(copy.deepcopy(body))
            return CALL if len(turns)==1 else FINAL
        self.assertEqual(execute(P,request,lambda:None),b'Test\nTool result: 5.\n');self.assertEqual(len(turns),2)
        self.assertEqual(turns[1]['messages'][-1],{'role':'tool','tool_call_id':'call_1','content':'5'})

    def test_reject_unapproved_tools_and_operands(self):
        for name,args in [('other','{}'),('add','{"a":2,"b":true}'),('add','{"a":1,"b":4}'),('add','{"a":2,"b":3,"extra":0}')]:
            reply=copy.deepcopy(CALL);reply['choices'][0]['message']['tool_calls'][0]['function']={'name':name,'arguments':args}
            with self.assertRaises(ValueError):step(reply)

    def test_second_tool_request_not_executed(self):
        seen=[]
        def again(body):seen.append(1);return CALL
        with self.assertRaises(ValueError):execute(P,again,lambda:None)
        self.assertEqual(len(seen),2)

    def test_operation_changes_approval_digest(self):
        self.assertNotEqual(task_id(P),task_id(dict(P,operation='offline-add-v1')))
        with self.assertRaises(ValueError):task_id(dict(P,operation='other'))

if __name__=='__main__':unittest.main()
