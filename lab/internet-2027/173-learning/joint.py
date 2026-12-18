"""Build a temporary compatibility tree, never a merge. Run from candidate repo root.
Usage: python lab/internet-2027/173-learning/joint.py /tmp/NEW-173-JOINT
Fetch the four exact objects below first. No network or modification of the source tree by this script.
"""
import sys,subprocess,pathlib,shutil,os
j=pathlib.Path(sys.argv[1]); j.mkdir(exist_ok=False)
base='5f3e190d7498f94ad6a0635a7e2181822f46b224'
for d in ['core','server','app','lab','data']:shutil.copytree(d,j/d)
for d in ['Cargo.lock','Cargo.toml','providers.toml']:shutil.copy(d,j/d)
pins=[('4ee9b056953efdd4c3718b87dbaf390616b18281','f7057dd94e94d4e85c858d60f956b4ebda2eba1c'),(base,'0a1951e91063fcd0a099b30a9560766257c3b351'),(base,'48ff64f15a7f750af9e451cda3d3ab044400bdeb')]
expected_failures=[4,1,3]
for (a,b),n_failed in zip(pins,expected_failures):
    diff=subprocess.check_output(['git','diff','--no-renames',a,b,'--','core/src'])
    result=subprocess.run(['patch','--batch','--forward','-p1'],input=diff,cwd=j,stdout=subprocess.PIPE)
    assert result.returncode==1 and result.stdout.count(b" FAILED at ")==n_failed, result.stdout.decode()
def replace(file,old,new):
    p=j/'core/src'/file;s=p.read_text();assert s.count(old)==1,(file,old);p.write_text(s.replace(old,new))
replace('world.rs','pub struct World {','pub struct World {\n    pub sources:crate::sources::State,\n    pub school:crate::learn::School,')
replace('world.rs','let original = self.sources.fingerprint()', 'let original=self.school.digest(original);\n        let original = self.sources.fingerprint()')
replace('store.rs','if crate::sources::receipt(&event).is_some() {','if crate::sources::receipt(&event).is_some() || matches!(event,Event::LearnV1{..}) || row.get_ref(3)?.as_str()?=="learn_v1" {')
replace('model.rs','ResolvedAction { primitive, ok: false','ResolvedAction { primitive, promise:None, ok: false')
replace('sim.rs','pub reading: social::reading::Reading,','pub promise_mode:crate::promises::Mode,\n    pub reading: social::reading::Reading,')
replace('sim.rs','Sim { reading: social::reading::Reading::from_env()', 'Sim { promise_mode:crate::promises::Mode::Off, reading: social::reading::Reading::from_env()')
replace('sim.rs','let minutes = action.minutes;\n                self.emit(clock, Event::ActionResolved { id, intent, actions: vec![action] })?;\n                clock = clock.plus_minutes(minutes);\n                self.stats.actions_ok += 1;','''if offline && self.promise_mode!=crate::promises::Mode::Off {
                    let judge=Judge{pack:&self.pack,brain:&self.brain,store:&self.store};
                    crate::promises::offer(self.promise_mode,&judge,&self.world,id,clock,t.plus_days(1),&mut action);
                }
                let ok=action.ok;let minutes=action.minutes;
                self.emit(clock,Event::ActionResolved{id,intent,actions:vec![action]})?;
                clock=clock.plus_minutes(minutes);
                if ok{self.stats.actions_ok+=1}else{self.stats.actions_refused+=1}''')
# The test is deliberately compiled inside the temporary promises module to obtain actual consent,
# not by manufacturing a private receipt. The tested sources & course APIs remain unchanged.
dest=j/'core/src/promises/tests.rs';dest.write_text(dest.read_text()+'\n'+pathlib.Path('lab/internet-2027/173-learning/joined.rs').read_text())
