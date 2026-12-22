"""Produce a *local test commit only*, never move a branch. Stop on unexpected conflicts."""
import argparse, os, re, subprocess, tempfile
from pathlib import Path
from pin_feed import A,C,P,git,between
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
def sh(*args,env=None,stdin=None):return subprocess.check_output(['git',*args],env=env,input=stdin,text=True).strip()
def feed(candidate):
    a=git(A,'server/src/events_db.rs');c=git(C,'server/src/events_db.rs')
    guard=between(c,'        if kind == "community"','        public_effects(&mut payload);')
    if candidate:
        h=git(candidate,'server/src/events_db.rs')
        guard=between(h,'        if kind == "club_move"','        public_effects(&mut payload);')+guard
    text=a.replace('        let (kind, subject) = if',guard+'        let (kind, subject) = if',1)
    tests=between(c,'    #[test]\n    fn private_community_rows','    #[test]\n    fn replay_only_research')
    if candidate: tests+=between(h,'    #[test]\n    fn hidden_rows','    #[test]\n    fn replay_only_research')
    return text.replace('    #[test]\n    fn replay_only_research',tests+'    #[test]\n    fn replay_only_research',1)
def merge(left,right,candidate=None):
    r=subprocess.run(['git','merge-tree','--write-tree','--merge-base='+BASE,'--name-only','--messages',left,right],capture_output=True,text=True)
    if r.returncode not in (0,1):raise RuntimeError(r.stderr)
    tree,*paths=r.stdout.split('\n\n',1)[0].strip().splitlines()
    with tempfile.TemporaryDirectory() as td:
        env=os.environ|{'GIT_INDEX_FILE':td+'/index'}
        sh('read-tree',tree,env=env)
        for p in paths:
            if p=='server/src/events_db.rs':text=feed(candidate)
            elif p in ('core/src/world.rs','core/src/replay.rs','core/src/events.rs'):
                def resolve(m):
                    x,y=m.group(1),m.group(2)
                    if p=='core/src/events.rs' and 'Event::WorldCreated' in x and 'Event::WorldCreated' in y:
                        s=x if 'ClubMove' in x else y;other=y if s==x else x
                        assert 'Event::ClubMove { .. } | Event::WorldCreated' in s
                        return '            Event::ClubMove { .. } => None,\n'+other
                    # Both branches add disjoint fields, enum arms or successive digest folds.
                    if not all(any(t in side for t in ['pub(crate) communities','pub hidden:', 'journal_revision','Event::Community','Event::Address','Event::ClubMove','ClubMove {','Community {','fingerprint','self.addresses']) for side in (x,y)):
                        raise ValueError(f'Unreviewed {p}: {x!r} {y!r}')
                    return x+y
                text=re.sub(r'^<<<<<<< [^\n]*\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]*\n',resolve,git(tree,p),flags=re.M|re.S)
            else:raise ValueError(f'Unreviewed conflict: {p}')
            assert '<<<<<<<' not in text
            blob=sh('hash-object','-w','--stdin',stdin=text);sh('update-index','--cacheinfo','100644,'+blob+','+p,env=env)
        tree=sh('write-tree',env=env)
    print('temporary integration:',left[:10],right[:10],paths,flush=True)
    return sh('-c','user.name=AI World QA','-c','user.email=local@localhost','commit-tree',tree,'-p',BASE,'-m','Temporary local pinned acceptance tree')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('candidate');o=p.parse_args()
    joined=merge(merge(P,A),C);print(merge(joined,o.candidate,o.candidate))
