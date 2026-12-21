"""Create a disposable sparse source tree. Never write into either upstream worktree."""
import argparse,pathlib,subprocess
P=pathlib.Path
p=argparse.ArgumentParser();p.add_argument('base',type=P);p.add_argument('out',type=P);p.add_argument('--address',default='adbee3f6a642a713d0453d8220cc146ef2ecaa34');p.add_argument('--mail',default='HEAD');o=p.parse_args();src=o.base.resolve();out=o.out.resolve();out.mkdir(exist_ok=False,parents=True)
def git(*args):return subprocess.check_output(['git','-C',str(src),*args])
base='5f3e190d7498f94ad6a0635a7e2181822f46b224';paths=['Cargo.toml','Cargo.lock','core','server','app','viewer/app','viewer/index.html','data/world/kyiv-2019','data/world/start_cities.toml','data/world/migration.toml','data/initiative-needs','data/initiative-needs-atlas','lab/study-v1.json','lab/fork_lab','lab/initiatives','lab/world-v6/80-social','lab/idea_diversity','lab/internet-2027/100-addresses']
arc=subprocess.Popen(['git','-C',str(src),'archive',o.address,*paths],stdout=subprocess.PIPE);subprocess.run(['tar','x','-C',str(out)],stdin=arc.stdout,check=True);assert arc.wait()==0
patch=git('diff',base,o.mail,'--','core');subprocess.run(['git','apply','--directory=.', '-'],cwd=out,input=patch,check=True)
(out/'core/examples/mail116_address_joint.rs').write_bytes(git('show',o.mail+':lab/internet-2027/116-mail/address_joint.rs'))
print('Temporary build inputs:',git('rev-parse',o.address).decode().strip(),git('rev-parse',o.mail).decode().strip())
