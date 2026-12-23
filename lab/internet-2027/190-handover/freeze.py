"""Capture documented claims, not feature acceptance. Inputs: pinned ledger and git ls-remote."""
import argparse,json,re
from pathlib import Path
from handover import HERE,BASE,LEDGER,validate,lines,guard
def freeze(ledger,refs,specdir):
    heads={ref:sha for sha,ref in (row.split() for row in refs.splitlines())}
    guard(heads.get('refs/heads/ai/internet-2027')==BASE and heads.get('refs/heads/ai/internet-2027-progress')==LEDGER,'source pins changed')
    titles={}
    for p in specdir.glob('[0-1][0-9]/*.md'):
        if not p.stem.isdigit():continue
        n=int(p.stem)
        if not 92<=n<=191: continue
        h=p.read_text().splitlines()[0]
        guard(n not in titles and h.startswith(f'# №{n} · '),'incorrect spec');titles[n]=(h.split(' · ',1)[1],p.relative_to(specdir).as_posix())
    rows=[]
    for line in ledger.splitlines():
        col=[s.strip() for s in line.strip('|').split('|')]
        if not col[0].isdigit() or not 92<=int(col[0])<=191: continue
        n=int(col[0]);_,status,agent,pr,sha,checks,limits=col
        number=int(re.fullmatch(r'\[#(\d+)\]\(https://github.com/maxbzd/AI-World/pull/\1\)',pr)[1]) if pr!='—' else None
        rows.append(dict(id=n,title=titles[n][0],spec=titles[n][1],status=status,pr=number,sha=sha.strip('`') if number else None,head=heads['refs/pull/%d/head'%number] if number else None,checks=checks,limits=limits))
    doc=dict(base=BASE,ledger=LEDGER,integrated=False,rows=rows);validate(doc);return doc
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('ledger',type=Path);a.add_argument('refs',type=Path);a.add_argument('specdir',type=Path);v=a.parse_args()
    doc=freeze(v.ledger.read_text(),v.refs.read_text(),v.specdir);(HERE/'readiness.json').write_text(json.dumps(doc,indent=2,ensure_ascii=False)+'\n');(HERE/'MAP.md').write_text('\n'.join(lines(doc))+'\n')
