"""Recheck the published controlled series without a Rust build or GPU."""
import json,sys
from pathlib import Path
from statistics import median

def summary(path):
    rows=[json.loads(x) for x in Path(path).read_text().splitlines()]
    expected=[156001,156002] if len(rows)==2 else list(range(156101,156107))
    assert [r['seed'] for r in rows]==expected
    series=['base','repeat','off','changed']
    metric=lambda mode,key:[r['series'][mode][key] for r in rows]
    for row in rows:
        runs=row['series']
        assert set(runs)==set(series)
        assert row['natural']==0 and row['assigned']==4
        for key in ['sha','stock_events','cash','minute','meet_attempts','world_digest']:
            assert len({v[key] for v in runs.values()})==1
        assert [runs[m]['maps'] for m in series]==[0,0,0,3]
        rec=row['observed']
        assert rec['before']=='pecherskyi' and rec['after']=='obolonskyi'
        assert rec['source']==row['base_count']+2 and rec['revision']==row['base_count']+3
        assert rec['disabled_reopened'] and rec['replayed']
        assert rec['rating']=={'count':1,'sum':4}
    print('Seeds',expected)
    print('Pairs',len(rows),'stock events per mode',sum(metric('base','stock_events')),
          'meet attempts per mode',sum(metric('base','meet_attempts')))
    print('Identification by first name / stale office / current card',
          [sum(r['observed']['matches'][i] for r in rows) for i in range(3)],'of',len(rows)*2)
    for mode in series:
        ms=metric(mode,'ms');rss=metric(mode,'rss_kib')
        print(mode,'median ms',round(median(ms),2),'range',min(ms),max(ms),
              'median MiB',round(median(rss)/1024,2),'max',round(max(rss)/1024,2))
    print('First view median ms',round(median(r['observed']['first_ms'] for r in rows),2))
    print('Changed slower',sum(a>b for a,b in zip(metric('changed','ms'),metric('base','ms'))))

if __name__=='__main__':
    for file in sys.argv[1:] or sorted(Path(__file__).with_name('evidence').glob('controlled-*.jsonl')):
        summary(file)
