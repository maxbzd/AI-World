"""Apply pinned core dependencies ONLY inside a fresh detached temporary worktree.
Usage: from an exact №175 checkout, python lab/internet-2027/175-culture/joint.py NEW_DIRECTORY.
The linked server endpoints are not integrated by this script. No network/account/payment.
"""
import pathlib,subprocess,sys
base="5f3e190d7498f94ad6a0635a7e2181822f46b224"
trend="4b5ff7d6f5714eb3e00cb0978247a0ac6ce95547"
learn="16698ee89741024e5d5603ea506b794ae962342c"
def git(*a, cwd=None, data=None):
    return subprocess.run(["git",*a],cwd=cwd,input=data,check=True,stdout=subprocess.PIPE).stdout
w=pathlib.Path(sys.argv[1]).resolve()
if w.exists(): raise SystemExit("destination must not exist")
for pin in [base,trend,learn]:git("cat-file","-e",pin+"^{commit}")
own=git("rev-parse","HEAD").decode().strip()
git("worktree","add","--no-checkout","--detach",str(w),own)
git("sparse-checkout","init","--cone",cwd=w)
git("sparse-checkout","set","core","server",".cargo","app/src","data/world/kyiv-2019","data/world/cities","data/initiative-needs","data/initiative-needs-atlas","lab/initiatives","lab/idea_diversity","lab/world-v6/80-social","lab/internet-2027/175-culture",cwd=w)
git("checkout","--detach",own,cwd=w)
def edit(path,a,b):
    f=w/path;s=f.read_text();assert s.count(a)==1,(path,a);f.write_text(s.replace(a,b))
special=["core/src/model.rs","core/src/replay.rs","core/src/world.rs","core/src/store.rs"]
for pin in [trend,learn]:
    files=git("diff","--name-only",base,pin,"--","core","Cargo.lock","lab/internet-2027/130-trends/run.rs").decode().splitlines()
    for file in files:
        if pin==trend and file in special:continue
        diff=git("diff",base,pin,"--",file)
        git("apply","--whitespace=nowarn","-",cwd=w,data=diff)
edit("core/src/model.rs","    pub culture: Option<crate::culture::Receipt>,","    pub culture: Option<crate::culture::Receipt>,\n    #[serde(default, skip_serializing_if = \"Option::is_none\")]\n    pub trend: Option<Box<crate::social::trends::Receipt>>,")
edit("core/src/model.rs","culture: None, effects:","culture: None, trend: None, effects:")
(w/"core/src/replay.rs").write_bytes(git("show",trend+":core/src/replay.rs"))
edit("core/src/replay.rs","        match ev {","        crate::culture::check(world,at,ev)?;\n        match ev {")
edit("core/src/world.rs","pub struct World {","pub struct World {\n    pub trends: crate::social::trends::Trends,")
edit("core/src/world.rs","        self.culture.record(t,ev);","        if crate::social::trends::observe(self,t,ev).is_err(){return;}\n        self.culture.record(t,ev);")
edit("core/src/world.rs","        if self.pilots.is_empty()", "        let original=self.trends.fingerprint().map_or(original,|x|mix(original,x));\n        if self.pilots.is_empty()")
edit("core/src/store.rs","    pub fn begin(&self)", "    pub(crate) fn trend_db(&self)->&Connection{&self.conn}\n    pub fn begin(&self)")
edit("core/src/store.rs","if crate::culture::marked(&ev) {","if crate::culture::marked(&ev) || crate::social::trends::marked(&ev) {")
(w/"core/tests/culture175_joint.rs").write_bytes((w/"lab/internet-2027/175-culture/joint.rs").read_bytes())
print("temporary checkout",w,"candidate",own,"130",trend,"173",learn,flush=True)
