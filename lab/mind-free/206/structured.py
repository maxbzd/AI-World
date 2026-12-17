"""Post-hoc representation control, distinct from the preregistered narrative probes."""
import json,sys,time
from pathlib import Path
from audit import HERE,read,sha,enc

def main():
    ns={'__file__':'pinned-pack203.py'};exec(compile(read(203,'pack203.py'),'pinned-pack203.py','exec'),ns)
    pairs=json.loads((HERE/'prereg.json').read_bytes())['pairs'];spec=json.loads((HERE/'structured.json').read_bytes())
    out=[]
    for row,(family,minutes,goals) in zip(pairs,spec,strict=True):
        assert row['family']==family
        ru=row['lang']=='ru'
        for j in [0,1]:
            goal=goals[j];view='\n'.join([('Профессия: ' if ru else 'Фах: ')+row['profession']+'.',('Моя цель: ' if ru else 'Моя мета: ')+goal+'.',('Ситуация: ' if ru else 'Ситуація: ')+row[['input','alternative'][j]],'—',('Свободно: ' if ru else 'Вільно: ')+str(minutes)+(' минут.' if ru else ' хвилин.'),row[['input','alternative'][j]]])
            start=time.perf_counter_ns();v=ns['rules'](view);latency_us=(time.perf_counter_ns()-start)//1000
            out.append(dict(case_id=family+'-'+str(j),method='rules',language=row['lang'],profession=row['profession'],input=view,output=v,latency_us=latency_us))
    return dict(label='exploratory structured encoding, no model generations or independent human ratings',rows=out,
      equal_first_step_pairs=[pairs[i]['family'] for i in range(len(pairs)) if out[2*i]['output']['first_step']==out[2*i+1]['output']['first_step']])
if __name__=='__main__':sys.stdout.buffer.write(enc(main()))
