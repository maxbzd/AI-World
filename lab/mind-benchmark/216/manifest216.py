from pathlib import Path
import hashlib,json,sys
from lab import BASE,DEP,strict,require
root=Path(__file__).parent
def inventory():
 return [dict(path=p.name,bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(root.iterdir()) if p.is_file() and p.name!='manifest.json']
def main():
 path=root/'manifest.json'
 if sys.argv[1:]==['verify']:
  m=strict(path.read_text());require(m['files']==inventory(),'local bytes do not match manifest');print(len(m['files']),'files matched');return
 if sys.argv[1:]!=['write']:raise SystemExit('verify | write')
 m=dict(schema_version='2.0.0',created_at='2026-12-18T09:49:00Z',producer='AI World 216',inputs=[dict(source='brief and tested core',sha=BASE),dict(source='211 contract validator',sha=DEP)],files=inventory(),stage='open laboratory and isolated core probes',limits='One seed, 5 fresh worlds, 4 recorded actors among 8 synthetic residents; 16 authored reference families, 48 arms; offline only; no external model or score.',environment='lab',command='python3 -B lab.py check . && python3 -B -m unittest test216',scope='Atlas 07–10; between-arm rule illustrations, real SQLite save/reopen actions; not model or population evidence.',blockers=['08.4 direct action accepted after synthetic death','No independent final key, human audit, natural longitudinal care or closed comparison.'])
 path.write_text(json.dumps(m,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
