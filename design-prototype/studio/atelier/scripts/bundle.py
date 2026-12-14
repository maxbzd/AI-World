"""Bundle the untouched Studio editor and original local assets for a disconnected demo."""
from pathlib import Path
import base64,hashlib,json,re,sys
if len(sys.argv)!=2:
 raise SystemExit('Usage: python3 scripts/bundle.py /path/to/full/baf7050/checkout')
t=Path(__file__).resolve().parent
r=Path(sys.argv[1]).resolve()
o=t.parent/'overlay/app/ui'
a=r/'app/ui/art'
def b64(p,typ):
 return 'data:'+typ+';base64,'+base64.b64encode(p.read_bytes()).decode()
art={p:b64(a/(p+'.jpg'),'image/jpeg') for p in ['title','city-kyiv','city-warsaw','city-berlin','city-london']}
def css(p):
 s=p.read_text()
 return re.sub(r"url\(['\"]?art/([a-z-]+)\.jpg['\"]?\)",lambda m:'url("'+art[m[1] if m[1] in art else 'title']+'")',s)
# Emit a tiny ESM-to-IIFE wrapper, this source only uses explicit named imports/exports.
def mod(p,name=None,fn=lambda x:x):
 s=p.read_text()
 s=re.sub(r"^import\s+\{([^}]+)\}\s+from\s+['\"](?:/app/core/|\./)([\w-]+)\.js['\"];\s*$",
       lambda m:'const {'+m[1]+'} = sources['+json.dumps(m[2])+'];',s,flags=re.M)
 names=re.findall(r'^export\s+(?:const|let|function|class)\s+([\w$]+)\b',s,flags=re.M)
 s=re.sub(r'^export\s+','',s,flags=re.M)
 assert not re.search(r'^(import|export)\s',s,flags=re.M)
 return (f'sources[{name!r}] = ' if name else '')+ '(() => {\n'+fn(s)+(('\nreturn {'+','.join(names)+'};') if names else '')+'\n})();\n'
head=(o/'studio.html').read_text()
head=re.sub(r'<link rel="stylesheet" href="[^"]+">\n', '', head)
head=head.replace('art/icon.png',b64(a/'icon.png','image/png'))
head=head.replace('</head>','<style>'+css(r/'app/ui/menu.css')+'\n'+css(r/'app/ui/studio.css')+'\n'+css(o/'studio-atelier.css')+'\n</style>\n</head>')
head=re.sub(r'<script .*</script>\n','',head)
artJSON=json.dumps(art,separators=(',',':'))
base_modules=''.join(mod(r/'viewer/app/core'/(f+'.js'),f) for f in ['translit','util','dict'])
js=(t/'demo-shell.js').read_text()
src=mod((o/'studio.js') if (o/'studio.js').exists() else (r/'app/ui/studio.js'),fn=lambda s:s.replace("'url(\"art/' + image + '.jpg\")'", "'url(\"' + (demoArt[image] || demoArt.title) + '\")'"))
assert 'demoArt[image]' in src
head=head.replace('</body>','<script type="module">\nconst sources = {};\nconst demoArt = '+artJSON+';\n'+base_modules+'\n'+(t/'actors.js').read_text()+'\n'+js+'\nif (!demoEntry) {\n'+src+'\n'+mod(o/'studio-atelier.js')+'\n}\n</script>\n</body>')
(t.parent/'AI-World-Studio-Atelier.html').write_text(head)
print('Standalone',len(head.encode()),hashlib.sha256(head.encode()).hexdigest())
