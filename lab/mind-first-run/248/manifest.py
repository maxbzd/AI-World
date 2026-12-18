from pathlib import Path
import hashlib,json,sys
D=Path(__file__).resolve().parent
F=['PREREG.md','README.md','app.js','browser_test.py','build.py','index.html','manifest.py','shell.html','source-lock.json','status.json','style.css','test248.py']
data={'schema':'ai-world-248-manifest-v1','inputs':'source-lock.json: pinned commits and original Git blobs','files_sha256':{p:hashlib.sha256((D/p).read_bytes()).hexdigest() for p in F}}
expected=json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n'
if '--check' in sys.argv:
 if (D/'manifest.json').read_text()!=expected:raise SystemExit('manifest mismatch')
 print(len(F),'file hashes OK')
else:(D/'manifest.json').write_text(expected)
