import pathlib,subprocess,sys
r=pathlib.Path.cwd();dest=pathlib.Path(sys.argv[1]);dest.mkdir(exist_ok=False)
sha=subprocess.check_output(['git','rev-parse',sys.argv[2]]).decode().strip();paths=['Cargo.toml','Cargo.lock','providers.toml','core','app','server','viewer/app','viewer/index.html','data/world/kyiv-2019','data/world/start_cities.toml','data/world/migration.toml','data/initiative-needs','data/initiative-needs-atlas','lab/internet-2027/116-mail','lab/fixtures.json','lab/evaluation.json','lab/study-v1.json','lab/fork_lab','lab/initiatives','lab/idea_diversity','lab/world-v6/80-social']
p=subprocess.Popen(['git','archive',sha,*paths],stdout=subprocess.PIPE);subprocess.run(['tar','-x','-C',str(dest)],stdin=p.stdout,check=True);assert p.wait()==0
print(sha,subprocess.check_output(['git','rev-parse',sha+'^{tree}']).decode().strip())
