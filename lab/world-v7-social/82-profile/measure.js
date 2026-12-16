// Same 1000-account fixture, parent geometry, CSS and rendering code.
// Force layout; no screenshots, transport or simulation in timing scope.
async () => {
  const {content}=await import('/app/profile/render.js');
  const {R}=await import('/app/core/store.js');
  const source=fixture82.endpoint;
  const full=fixture82.bench();
  const dest={app:source.apps.find(a=>a.app_id===1),account_id:full.account.account_id,tab:'followers'};
  const shell=document.createElement('div');
  shell.className='page pf';
  shell.style.cssText='position:absolute;visibility:hidden;inset:0;pointer-events:none;';
  document.getElementById('view').append(shell);
  const small={...full,accounts:full.accounts.slice(0,40),next_cursor:'opaque:40'};
  const render=result=>{
    const t=performance.now();
    shell.innerHTML=content({world:R.world.value,source,dest,result,query:'',previous:0});
    const height=shell.querySelector('.pf-rows').offsetHeight;
    const ms=performance.now()-t;
    const row={rows:shell.querySelectorAll('.pf-rows .pf-entry').length,nodes:shell.querySelectorAll('*').length,height,ms};
    shell.replaceChildren();
    return row;
  };
  try {
    render(full);
    render(small);
    const rows=[];
    for (let i=0;i<7;i++) for (const item of (i%2?[full,small]:[small,full])) {
      const measure=render(item);
      if (measure.rows!==item.accounts.length) throw Error('lost IDs');
      rows.push(measure);
    }
    return {measurements:rows};
  } finally {
    shell.remove();
  }
}
