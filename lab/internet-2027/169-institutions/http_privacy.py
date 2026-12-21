"""Real synthetic Sim.act_now -> SQLite -> released resident HTTP adapter, then restart.
No private databases, scraped accounts or mocked endpoints. --before is an optional OLD binary
that must fail the episode guarantee using exactly the same new fixture as the corrected binary.
"""
import argparse, json, os, pathlib, socket, sqlite3, subprocess, tempfile, time, urllib.request
p=argparse.ArgumentParser();p.add_argument('--fixture',type=pathlib.Path,required=True);p.add_argument('--server',type=pathlib.Path,required=True);p.add_argument('--before',type=pathlib.Path);p.add_argument('--seed',type=int,default=16922537)
a=p.parse_args();env=dict(os.environ,AIWORLD_INSTITUTIONS='open',AIWORLD_MIND='mock')
private='PRIVATE-169-CAST';public='Открытый читательский совет о голосовании: PUBLIC-169'
def read(bin,db):
 with socket.socket() as s:
  s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 proc=subprocess.Popen([str(bin.resolve()),'--db',str(db),'--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  def get(path):
   with urllib.request.urlopen('http://127.0.0.1:'+str(port)+path,timeout=8) as r:
    assert r.status==200;return json.load(r)
  for i in range(120):
   try: d=get('/api/resident/2');break
   except OSError:
    if proc.poll() is not None or i==119:raise
    time.sleep(.1)
  events=get('/api/events?after=0&limit=200');return d,events
 finally:
  proc.terminate()
  try:proc.wait(timeout=5)
  except subprocess.TimeoutExpired:proc.kill();proc.wait()
def render(v): return json.dumps(v,ensure_ascii=False,sort_keys=True)
with tempfile.TemporaryDirectory(prefix='aiworld169-http-') as tmp:
 db=pathlib.Path(tmp)/'owner.db'
 subprocess.run([str(a.fixture.resolve()),'prepare','--db',str(db),'--seed',str(a.seed)],env=env,capture_output=True,check=True)
 def owner():
  with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:return c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
 raw=owner(); mine=[json.loads(row[4]) for row in raw if row[3]==2 and private in row[4]]
 assert len(mine)==1 and mine[0]['actions'][0]['ok'] and mine[0]['actions'][0]['primitive']['change']['choice']=='yes'
 assert 'Учтён один голос' in mine[0]['actions'][0]['note']; assert any(public in row[4] for row in raw)
 red=None
 if a.before:
  old,_=read(a.before,db);red=any(private in ep for ep in old['episodes'])
  assert red, 'old binary did not reproduce the episode leak'
 outputs=[]
 for run in (1,2):
  d,feed=read(a.server,db);episode=d['episodes'];assert any(public in ep for ep in episode),'ordinary episode lost'
  assert all(x not in render(d) for x in (private,'Учтён один голос','Внутреннее дело игрового клуба')),'named dossier exposed private participation'
  assert private not in render(feed) and 'Учтён один голос' not in render(feed),'owner receipt escaped public feed'
  assert public in render(feed),'ordinary public event lost'
  assert d['club_charters'][0]['yes']==2 and d['club_charters'][0]['no']==1
  outputs.append([d,feed]); assert owner()==raw, 'observer changed authoritative owner log'
 assert outputs[0]==outputs[1], 'projections changed across independent server restarts'
 print(json.dumps(dict(seed=a.seed,red_on_old_server=red,green_on_fresh_server=True,launches=2,actual_named_resident_endpoint=True,
   ordinary_episode_and_ordinary_event_preserved=True,full_owner_intent_note_choice_preserved=True,named_ballot_participation_absent=True,
   same_aggregate_across_restarts=True,unchanged_owner_rows=len(raw)),ensure_ascii=False))
