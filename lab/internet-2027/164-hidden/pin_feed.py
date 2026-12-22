"""Materialize only the three native feed fragments/tests. Does not claim a full merged game."""
import argparse, subprocess
from pathlib import Path
A='adbee3f6a642a713d0453d8220cc146ef2ecaa34'
C='2edfb838643b2c19e064c407250ea9ba740f4a8c'
P='cecf59ed282840a0f1580a3e5c0981c8fc394854'
def git(ref,path):return subprocess.check_output(['git','show',ref+':'+path],text=True)
def between(s,first,last):
    a=s.index(first);return s[a:s.index(last,a)]
def main():
    p=argparse.ArgumentParser();p.add_argument('dest',type=Path);out=p.parse_args().dest
    out.mkdir(parents=True,exist_ok=True)
    stock=git(P,'server/src/events_db.rs');a=git(A,'server/src/events_db.rs');c=git(C,'server/src/events_db.rs')
    ours=Path('server/src/events_db.rs').read_text()
    assert 'pub fn events_after' in stock and 'pub fn events_after' in ours
    pos=ours.index('        public_effects(&mut payload);')
    # Preserve every original guard, once, before the unconditional public row.
    merged=(ours[:pos]+between(c,'        if kind == "community"','        public_effects(&mut payload);')+
        between(a,'        let (kind, subject) = if','        out.push(json!')+
        ours[pos+len('        public_effects(&mut payload);\n'):])
    test=between(c,'    #[test]\n    fn private_community_rows','    #[test]\n    fn replay_only_research')
    merged=merged.replace('    #[test]\n    fn hidden_rows',test+'    #[test]\n    fn hidden_rows')
    merged+='\n#[cfg(test)] #[path="address100.rs"] mod address100;\n'
    (out/'feed.rs').write_text(merged);(out/'address100.rs').write_text(git(A,'lab/internet-2027/100-addresses/feed.rs'))
    # Formatting only; none of these tests use the clock formatter for access control.
    (out/'harness.rs').write_text('mod adapter { pub fn format_time(t:i64)->String{t.to_string()} } #[path="feed.rs"] mod feed;')
if __name__=='__main__':main()
