"""Two-turn fixture agent. Fixed localhost transport; only one pure integer-add tool."""
import http.client
import json
import re

TOOLS=[{'type':'function','function':{'name':'add','description':'Add two integers','parameters':{'type':'object','properties':{'a':{'type':'integer'},'b':{'type':'integer'}},'required':['a','b'],'additionalProperties':False}}}]


def step(response):
    choices=response['choices']
    if len(choices)!=1: raise ValueError('ambiguous choice')
    c=choices[0];msg=c['message'];calls=msg.get('tool_calls',[])
    if c['finish_reason']!='tool_calls' or msg.get('role')!='assistant' or len(calls)!=1:raise ValueError('expected one tool action')
    action=calls[0];fn=action['function'];tag=action['id']
    if action['type']!='function' or fn['name']!='add' or not re.fullmatch('[a-zA-Z0-9_-]{1,64}',tag):raise ValueError('operation not approved')
    args=json.loads(fn['arguments'])
    if set(args)!={'a','b'} or any(type(v)!=int or abs(v)>100 for v in args.values()):raise ValueError('invalid operands')
    # The approved smoke work package specifically asks for 2+3, not an arbitrary calculation.
    if args!={'a':2,'b':3}:raise ValueError('arguments not approved')
    return {'role':'assistant','content':None,'tool_calls':[{'id':tag,'type':'function','function':{'name':'add','arguments':json.dumps(args)}}]}, {'role':'tool','tool_call_id':tag,'content':str(args['a']+args['b'])}


def execute(p,request,guard):
    messages=[{'role':'user','content':json.dumps({'task':'compute 2+3 with add and report the result','title':p['title'],'criteria':p['checks']})}]
    def turn():
        guard()  # fresh authority decision before sending the turn
        response=request({'model':'gatling-add','messages':messages,'tools':TOOLS,'stream':False,'max_tokens':128})
        guard()  # discard late replies before evaluating add or accepting the product
        return response
    messages.extend(step(turn()));choices=turn()['choices']
    if len(choices)!=1:raise ValueError('ambiguous final response')
    c=choices[0];msg=c['message']
    if c['finish_reason']!='stop' or msg.get('role')!='assistant' or msg.get('tool_calls') or msg.get('content')!='Tool result: 5.':raise ValueError('final acceptance failed')
    return (p['title']+'\n'+msg['content']+'\n').encode()


def infer(p,port,key,guard):
    def request(body):
        conn=http.client.HTTPConnection('127.0.0.1',int(port),timeout=3)
        try:
            conn.request('POST','/v1/chat/completions',json.dumps(body),{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
            r=conn.getresponse();raw=r.read(16385)
            if r.status!=200 or len(raw)>16384:raise ValueError('gateway response rejected')
            return json.loads(raw)
        finally:conn.close()
    return execute(p,request,guard)
