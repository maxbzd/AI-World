"""Check all Markdown references in this module against a Git checkout and GitHub PR refs.
After cloning, pass --fetch to fetch only commit objects; Git may lazily fetch trees/blobs.
No branch checkout, update, push or game execution.
"""
import argparse,json,re,subprocess
from pathlib import Path
from urllib.parse import urlsplit
from handover import BASE,LEDGER,HERE,ROOT,guard,validate
from freeze import freeze
def git(*a):return subprocess.check_output(['git','-C',str(HERE),*a],text=True)
def main():
    a=argparse.ArgumentParser();a.add_argument('--fetch',action='store_true');args=a.parse_args()
    doc=json.loads((HERE/'readiness.json').read_text());rows=validate(doc)
    refs=git('ls-remote',ROOT+'.git','refs/pull/*/head');remote={k:v for v,k in (r.split() for r in refs.splitlines())}
    urls=set();local=set()
    for name in ('MAP.md','README.md','RESULTS.md','PROTOCOL.md'):
        for link in re.findall(r'\]\(([^)\s]+)\)',(HERE/name).read_text()):
            if link.startswith('https://'):
                guard(link.startswith(ROOT+'/'),'foreign URL '+link);urls.add(link[len(ROOT)+1:])
            else:
                path=(HERE/link).resolve();guard(path.is_relative_to(HERE) and path.is_file(),'missing local link '+link);local.add(link)
    commits={BASE,LEDGER};objects=[];prs=set()
    for u in urls:
        kind,val,*tail=u.split('/')
        if kind=='pull':
            guard(val.isdecimal() and not tail and 'refs/pull/'+val+'/head' in remote,'missing PR');prs.add(int(val))
        else:
            guard(kind in ('blob','commit') and re.fullmatch('[0-9a-f]{40}',val) and bool(tail)==(kind=='blob'),'unpinned destination '+u)
            commits.add(val)
            if tail:objects.append(val+':'+ '/'.join(tail))
    if args.fetch:git('fetch','--quiet','--depth=1','--no-tags','--filter=tree:0',ROOT+'.git',*sorted(commits))
    for sha in commits:guard(git('cat-file','-t',sha).strip()=='commit','missing commit')
    for ref in objects:guard(git('cat-file','-t',ref).strip()=='blob','not a file '+ref)
    # Compare evidence to its external ledger (not just two generated views of the same JSON).
    source=git('show',LEDGER+':docs/internet-2027/STATUS.md')
    snapshot='\n'.join([BASE+' refs/heads/ai/internet-2027',LEDGER+' refs/heads/ai/internet-2027-progress']+[r['head']+' refs/pull/'+str(r['pr'])+'/head' for r in rows if r['pr']])
    rebuild=freeze(source,snapshot,HERE.parents[2]/'docs/internet-2027');guard(rebuild==doc,'register differs from source evidence')
    guard(set(r['pr'] for r in rows if r['pr'])<=prs,'map omits a PR link')
    print(json.dumps(dict(remote_links=len(urls),local_links=len(local),pinned_commits=len(commits),pinned_files=len(objects),PRs=len(prs),catalogue_rows=len(rows),later_PR_heads=sum(remote['refs/pull/%d/head'%r['pr']]!=r['head'] for r in rows if r['pr']))))
if __name__=='__main__':main()
