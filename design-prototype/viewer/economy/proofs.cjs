// Build labelled proof pages only from screenshots already captured in the QA run.
const fs=require('node:fs'),path=require('node:path'),{chromium}=require('playwright');
(async()=>{
 const folder=path.resolve(process.argv[2]),dest=path.resolve(process.argv[3]),cols=Number(process.argv[4]||2),rows=Number(process.argv[5]||3);
 const photos=fs.readdirSync(folder).filter(f=>/\.(jpg|png)$/.test(f)).filter(f=>!f.startsWith('failed-')).sort();
 fs.mkdirSync(dest,{recursive:true});
 const b=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--disable-gpu','--disable-dev-shm-usage']});
 try{
  const p=await b.newPage({viewport:{width:cols*758+22,height:rows*469+16}});
  for(let n=0;n<photos.length;n+=cols*rows){
   const group=photos.slice(n,n+cols*rows);
   const content=group.map(f=>{
    const bytes=fs.readFileSync(path.join(folder,f)).toString('base64');
    return '<figure><figcaption>'+f.replace(/\.[^.]+$/,'').replace(/[^-._a-zA-Z0-9 ]/g,'')+'</figcaption><img src="data:image/'+(f.endsWith('.png')?'png':'jpeg')+';base64,'+bytes+'"></figure>';
   }).join('');
   await p.setViewportSize({width:cols*758+22,height:Math.ceil(group.length/cols)*469+16});
   await p.setContent('<!doctype html><style>body{margin:0;background:#0e0c15;padding:0 20px 16px;display:grid;grid-template-columns:repeat('+cols+',742px);gap:0 16px;color:#eedbb3}figure{padding:0;margin:0}figcaption{font:500 15px/42px system-ui}img{display:block;width:742px;height:427px;object-fit:contain;object-position:left top}</style>'+content);
   await p.evaluate(()=>Promise.all([...document.images].map(i=>i.decode())));
   await p.screenshot({path:path.join(dest,'proof-'+String(n/(cols*rows)+1).padStart(2,'0')+'.jpg'),type:'jpeg',quality:93});
  }
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
