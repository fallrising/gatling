"""Hold a real gateway result at the worker boundary until its lease has expired."""
import sqlite3
import time
from unittest.mock import patch
from tool_agent import execute


class LostLease(Exception): pass


def check(d,keys,ask,control,history,request):
    task='dev:x'; lease=ask('a',keys['DEV']+' claim').split()
    assert lease[:3]==[task,'1','worker-dev']
    def cmd(cert,key,op):return ask(cert,key+f' {op} {task} 1 '+lease[3])
    assert cmd('b',keys['DEV_PEER'],'begininfer')!='OK'
    assert cmd('a',keys['DEV'],'begininfer')=='OK'
    assert cmd('a',keys['DEV'],'begininfer')!='OK'
    calls=[]
    def delayed(body):
        calls.append(1);response=request(body)  # gateway and fake upstream already counted it
        with sqlite3.connect(f'file:{d}/jobs?mode=ro',uri=True) as db:
            due=db.execute('select due from jobs where id=?',(task,)).fetchone()[0]
        time.sleep(max(0,due/1000-time.time())+.1)
        assert ask('b',keys['DEV_PEER']+' claim')=='EMPTY'
        return response
    def guard():
        if cmd('a',keys['DEV'],'renew')!='OK':raise LostLease()
    with patch('tool_agent.step',side_effect=AssertionError('stale tool action')) as tool:
        try:execute({'title':'Delayed add','checks':[]},delayed,guard)
        except LostLease:pass
        else:raise AssertionError('stale response accepted')
        tool.assert_not_called()
    assert len(calls)==1 and cmd('a',keys['DEV'],'done')=='STALE' and control('publish')=='EMPTY'
    log=history();assert log.startswith('quarantine ') and 'inference-reserved' in log and 'running->quarantine' in log
    assert ask('b',keys['DEV_PEER']+' claim')=='EMPTY'
    print('PASS accounted request outlived lease; zero tool actions, no second inference, quarantine, no publish')
