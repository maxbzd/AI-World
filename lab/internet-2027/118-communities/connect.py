"""Rebase only the #118 registrations onto #89's disposable #81+#83 checkout."""
import difflib
from pathlib import Path
import subprocess
import sys


base = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
out = Path(sys.argv[1])
assert out.resolve() != Path.cwd().resolve()


def source(ref):
    return subprocess.check_output(["git", "show", ref]).decode().splitlines(True)


for name in "events judge lib life replay sim social/reading store world".split():
    file = f"core/src/{name}.rs"
    old, new = source(f"{base}:{file}"), source(f"HEAD:{file}")
    current = (out / file).read_text()
    for tag, i, j, a, b in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        # Use the first unique unchanged context, never an offset. Prefer the
        # right context for insertion immediately before a stock match arm.
        for n in range(1, 7):
            for lo, hi in [(i, j+n), (i-n, j), (i-n, j+n)]:
                if lo < 0 or hi > len(old):
                    continue
                anchor = "".join(old[lo:hi])
                if anchor.strip() and current.count(anchor) == 1:
                    current = current.replace(anchor, "".join(old[lo:i]+new[a:b]+old[j:hi]))
                    break
            else:
                continue
            break
        else:
            raise AssertionError((file, tag, i, j))
    (out / file).write_text(current)


def patch(file, before, replacement):
    path = out / f"core/src/{file}.rs"
    s = path.read_text()
    assert s.count(before) == 1, (file, before)
    path.write_text(s.replace(before, replacement))


# This test registers the server and the room under the originating seq in
# their respective namespaces. Neither an account nor the world ID is inferred.
with (out / "core/src/social/boundaries/mod.rs").open("a") as stream:
    stream.write("""
impl State {
    pub(crate) fn binding118(&self) -> Option<&str> {self.world_id.as_deref()}
    pub(crate) fn inside118(&self, g: &impl Gate, who:Id, id:Id) -> bool {
        self.group(7,id).is_ok_and(|club|club.inside(g,who,Some(id)))
    }
}
""")
with (out / "core/src/social/boundaries/bridge.rs").open("a") as stream:
    stream.write("""
pub(crate) fn room118(w:&World, p:u32, t:SimTime, club:Id)->bool {
    let registry=&w.social_registry;
    let Some(scope)=registry.boundaries.binding118() else {return false};
    let session=archive::Session{id:scope.to_owned(),..Default::default()};
    let acl=Acl{w,s:&session,at:t.0};
    let mut accounts=registry.nodes.values().filter(|n|n.owner_id==p && n.app==7 &&
        n.owner==Owner::Resident && b::Gate::personal_app(&acl,n.id)==Some(7));
    let Some(a)=accounts.next() else {return false};
    accounts.next().is_none() && registry.boundaries.inside118(&acl,a.id,club)
}
""")
patch("communities/mod", "struct Club {", "struct Club {\n    bridge_id: Id,")
patch("communities/mod", "c.owner = p;", "c.owner = p; c.bridge_id = id;")
patch("communities/mod", "(!voice || self.voice.contains(&p))",
      "(!voice || (self.voice.contains(&p) && crate::social::accounts::discussion83::policies89::room118(w,p,t,self.bridge_id)))")
patch("communities/view", "if c.voice.contains(&p) {", "if c.room(w,p,t,true) {")
patch("communities/view", "(m.voice && !c.voice.contains(&p))", "(m.voice && !c.room(w,p,t,true))")
# An actual #89 revocation also relinquishes a previously held R6 slot, not
# only the card. During replay this runs in the same journal order.
with (out / "core/src/communities/mod.rs").open("a") as stream:
    stream.write("""
impl World {
    pub(crate) fn sync_room118(&mut self, t:Time) {
        let mut revoke=Vec::new();
        for (id,club) in &self.communities.clubs {
            for &p in &club.voice {
                if !club.room(self,p,t,true) {revoke.push((*id,p));}
            }
        }
        for (id,p) in revoke {self.communities.clubs.get_mut(&id).unwrap().eject(&mut self.paths,p,true);}
    }
}
""")
patch("world", "self.social_registry.advance();",
      "self.social_registry.advance();\n        if let Event::BoundaryV7 {..}=ev { self.sync_room118(t); }")
