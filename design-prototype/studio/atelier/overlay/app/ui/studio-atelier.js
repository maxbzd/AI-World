import { cityName, avatar, profName } from '/app/core/dict.js';
// Desktop-only presentation and navigation. Studio model, drafts, assets and actions stay in studio.js.
(() => {
 const root=document.getElementById('studio');
 if(!root)return;
 const q=(s,area=root)=>area.querySelector(s);
 const all=(s,area=root)=>[...area.querySelectorAll(s)];
 const svg=(body,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
 const bars=svg('<path d="M3 5h18M3 12h18M3 19h18"/>',20),
       board=svg('<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/><rect x="3" y="13" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>'),
       edit=svg('<path d="M20 12v8H4V4h8M16 5l3 3M9 15l3-.5L22 5l-3-3L9 12v3Z"/>'),
       lens=svg('<circle cx="10" cy="10" r="6"/><path d="M15 15l5 5"/>'),
       arrow=svg('<path d="M4 12h16M14 6l6 6-6 6"/>');
 const word=`<svg viewBox="-1 -1 501 79" fill="currentColor" fill-rule="evenodd" aria-hidden="true">
 <path d="M0 77L29 0H50L80 77H59L54 62H25L20 77ZM30 47H49L39 20Z M86 77V24H104V77Z"/><circle cx="95" cy="10" r="10" fill="#f29482"/>
 <path d="M123 0H143L154 49L167 0H184L197 49L207 0H227L206 77H188L175 31L162 77H144Z"/>
 <circle cx="260" cy="38.5" r="39"/><circle cx="260" cy="38.5" r="21" fill="#151422"/>
 <g transform="translate(260 38.5)" fill="none" stroke="#e9bb8c" stroke-width="1.5"><circle r="4"/><circle r="7"/><circle r="10"/><circle r="13"/><circle r="16"/></g>
 <path d="M305 77V0H339C372 0 380 38 350 49L369 77H347L330 52H324V77ZM324 16V37H337C352 37 352 16 337 16Z M374 77V0H393V59H420V77Z"/>
 <path transform="translate(426)" d="M0 77V0H30C88 0 88 77 30 77ZM19 16V61H30C61 61 61 16 30 16Z"/>
 </svg>`;
 let playing=false,talk=false,lastChat,rosterId,frame,header,previousBoardFocus,boardCreation;
 const motionMedia=matchMedia('(prefers-reduced-motion: reduce)'),running=new Map();
 let lastHero,lastTab;
 function play(key,elem,frames,duration){
   running.get(key)?.cancel();running.delete(key);
   if(!elem?.animate||motionMedia.matches)return;
   const animation=elem.animate(frames,{duration,easing:'cubic-bezier(.2,.76,.22,.99)'});
   animation.id='atelier-'+key;
   running.set(key,animation);
   animation.finished.catch(()=>{}).finally(()=>{if(running.get(key)===animation)running.delete(key)});
 }
 motionMedia.addEventListener('change',()=>{if(motionMedia.matches){for(const a of running.values())a.cancel();running.clear()}});
 const slide=(x,y,light)=>[{opacity:light,transform:'translate('+x+'px,'+y+'px)'},{opacity:1,transform:'none'}];
 const selected=()=>q('.st-list [data-pick][aria-pressed=true]');
 function focusEditor(){(q('.st-tabs [aria-selected=true]')||q('.st-tabs .active')||q('.st-identity h1')||q('[data-atelier=board]'))?.focus({preventScroll:true})}
 function activeList(){return all('.st-list [data-pick]')}
 function rosterFocus(id,scroll=false){
   const rows=activeList();
   let row=rows.find(el=>el.dataset.pick===id)||selected()||rows[0];
   rows.forEach(el=>el.tabIndex=el===row?0:-1);
   rosterId=row?.dataset.pick;
   if(scroll)row?.focus({preventScroll:false});
 }
 function changeBoard(value,reason){
   // A required field must remain visible if the stock editor cannot leave it.
   const invalid=value&&!playing&&q('.st-fields :invalid');
   if(invalid){invalid.reportValidity();invalid.focus();return}
   if(talk)setTalk(false);
   const was=playing;playing=value;
   root.classList.toggle('atelier-board',playing);
   const b=q('[data-atelier=board]'), live=q('[data-atelier=editor]');
   b?.setAttribute('aria-expanded',String(playing));
   if(!was&&playing)previousBoardFocus=document.activeElement;
   if(live)live.hidden=!playing;
   if(was!==playing){
     play('editor',playing?q('.st-sidebar'):q('.st-main'),slide(playing?-10:10,3,.76),260);
     if(playing)play('catalogue',q('.st-list'),slide(0,10,.78),310)
   }
   if(reason==='open')q('.st-sidebar input[type=search]')?.focus();
   if(!playing)boardCreation=null;
   if(reason==='cancel'){
     if(previousBoardFocus?.isConnected&&previousBoardFocus!==document.body)previousBoardFocus.focus({preventScroll:true});
     else b?.focus({preventScroll:true})
   }
   if(reason==='picked')focusEditor()
 }
 function setTalk(value,trigger){
   if(value&&playing)changeBoard(false);
   talk=value;root.classList.toggle('atelier-talk-open',talk);
   const chat=q('.st-chat'),scrim=q('.atelier-scrim');
   for(const s of ['.st-bar','.st-main','.st-sidebar']){const pane=q(s);if(pane)pane.inert=talk}
   if(scrim)scrim.hidden=!talk;
   if(!chat)return;
   chat.hidden=!talk;
   if(value){
      play('chat',chat,slide(18,2,.62),240);
      play('scrim',scrim,[{opacity:0},{opacity:1}],210);
      lastChat=trigger;
      requestAnimationFrame(()=>{
        if(talk&&!chat.contains(document.activeElement))
          (q('form textarea',chat)||q('details summary',chat)||q('[data-do=close]',chat))?.focus({preventScroll:true});
      })
   }else if(lastChat){
      play('chat',null,[],0);
      play('editor',q('.st-main'),[{opacity:.89},{opacity:1}],180);
      (lastChat.isConnected?lastChat:q('.st-head [data-do=chat]'))?.focus({preventScroll:true});
      lastChat=null
   }
 }
 function toolbar(bar){
   if(bar===header)return;
   header=bar;
   const back=q('a.leave',bar);
   const brand=document.createElement('div');
   brand.className='atelier-brand';
   brand.innerHTML=`<button type="button" class="atelier-toggle" data-atelier="board" aria-label="Состав мира" aria-controls="atelier-roster" aria-expanded="false">${bars}</button><span class="atelier-logo" aria-label="AI World" role="img">${word}</span>`;
   bar.prepend(brand);
   const tag=q(':scope > strong',bar);
   if(tag)tag.textContent='СТУДИЯ ПЕРСОНАЖЕЙ';
   const status=q('[role=status]',bar);if(status?.textContent==='Подготовка мира')status.textContent='Черновик ещё не сохранён';
   if(back)back.setAttribute('aria-label','Вернуться к мирам. Сохранить черновик.');
   const sidebar=q('.st-sidebar');
   if(sidebar){
     sidebar.id='atelier-roster';
     q('.st-list',sidebar).id='atelier-people';
     const search=q('input[type=search]',sidebar),wrap=document.createElement('div');
     wrap.className='atelier-search';wrap.innerHTML=lens;search.before(wrap);wrap.append(search);
     search.setAttribute('aria-controls','atelier-people');
     search.placeholder='Имя, город, профессия, №';
     const switcher=document.createElement('div');
     switcher.className='atelier-mode';
     switcher.innerHTML=`<p class="atelier-board-intro" hidden>Выберите героя, чтобы открыть досье. Черновик остаётся на этом устройстве.</p><button type="button" data-atelier="expand" title="Открыть весь состав">${board} <span>Весь состав</span></button><button type="button" data-atelier="editor" hidden>${edit} К досье ${arrow}</button>`;
     wrap.after(switcher);
     const h=q('.st-sidebar .st-row h2');h.firstChild.nodeValue=(h.firstChild.nodeValue.includes('Новые')?'Новые жители':'Состав')+' ';
     const create=q('[data-do=create]',sidebar);if(create)create.textContent='＋ Герой';
     const quick=q('.st-quick');
     quick.setAttribute('aria-label','Создать героя без модели');quick.setAttribute('role','group');
     const backList=q('[data-do=page-prev]'),nextList=q('[data-do=page-next]');
     backList.setAttribute('aria-label','Предыдущая страница состава');
     nextList.setAttribute('aria-label','Следующая страница состава');
   }
   const canvas=q('.st-layout');
   if(canvas){
     const shade=document.createElement('button');
     shade.type='button';shade.className='atelier-scrim';shade.dataset.atelier='chat-scrim'; shade.hidden=true;shade.tabIndex=-1;
     shade.setAttribute('aria-label','Закрыть соавтора');
     canvas.append(shade)
   }
 }
 function decorate(){
   frame=null;
   root.classList.add('atelier');
   const bar=q('.st-bar');if(!bar)return;
   toolbar(bar);
   const search=q('input[type=search]'),rows=activeList();
   for(const b of rows){
     if(q('.atelier-num',b))continue;
     const no=document.createElement('span');
     no.className='atelier-num';no.textContent=String(b.dataset.pick).padStart(2,'0');no.setAttribute('aria-hidden','true');
     b.prepend(no);
   }
   if(!rows.some(b=>b===document.activeElement))rosterFocus(rosterId,false);
   const count=Number(q('.st-sidebar sup')?.textContent);
   if(playing&&boardCreation&&count>boardCreation.before&&!q('.workshop[open]')){
      const nameFirst=boardCreation.native==='add';
      changeBoard(false);
      const name=q('.st-fields [data-k=name]');
      if(nameFirst&&name){name.focus({preventScroll:true});name.select()}
      else focusEditor()
   }
   const tabs=q('.st-tabs'),fields=q('.st-fields');
   if(tabs&&fields){
     tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Разделы досье');
     fields.id='atelier-fields';fields.setAttribute('role','tabpanel');
     for(const [index,t] of all('button',tabs).entries()){
       t.id='atelier-tab-'+index;
       t.setAttribute('role','tab');t.setAttribute('aria-controls','atelier-fields');
       const is=t.classList.contains('active');t.tabIndex=is?0:-1;
       t.setAttribute('aria-selected',String(is));
       if(is)fields.setAttribute('aria-labelledby',t.id)
     }
   }
   const profession=q('.st-fields input[data-k=profession]');
   if(profession&&profession.value&&profession.value!==profName(profession.value)&&
     [...(profession.list?.options||[])].some(e=>e.value===profession.value)){
       profession.value=profName(profession.value);
   }
   const hero=q('.st-identity');
   const heroNo=q('.st-identity strong')?.textContent, tabName=q('.st-tabs .active')?.dataset.do;
   if(lastHero&&heroNo&&lastHero!==heroNo&&hero?.getBoundingClientRect().width)
      play('subject',hero,slide(7,4,.70),235);
   if(lastTab&&tabName&&lastTab!==tabName&&fields?.getBoundingClientRect().width)
      play('section',fields,slide(0,5,.83),185);
   lastHero=heroNo;lastTab=tabName;
   if(hero){
     q('h1',hero).tabIndex=-1;
     const hint=q('.st-head [data-do=chat]');
     hint?.setAttribute('aria-haspopup','dialog');
     const section=q('.st-chat');section.setAttribute('role','dialog');section.setAttribute('aria-label','Соавтор');section.setAttribute('aria-modal','true');
     if(search)q('.atelier-board-intro').hidden=!playing
   }
   const chat=q('.st-chat');if(chat)chat.hidden=!talk;
 }
 function pend(){if(!frame)frame=requestAnimationFrame(decorate)}
 new MutationObserver(records=>{
   if(records.some(r=>[...r.addedNodes,...r.removedNodes].some(n=>n.nodeType===1&&
      (n.classList.contains('st-bar')||n.classList.contains('st-list')||
      r.target.matches?.('.st-main,.st-list,.st-chat,.st-layout')))))pend()
 }).observe(root,{childList:true,subtree:true});
 root.addEventListener('click',e=>{
   const b=e.target.closest('button');
   if(!b)return;
   const action=b.dataset.atelier, native=b.dataset.do, isKey=e.detail===0;
   if(action==='board'){changeBoard(!playing,playing?'cancel':'open');pend();return}
   if(action==='expand'){changeBoard(true,'open');pend();return}
   if(action==='editor'){changeBoard(false,'picked');pend();return}
   if(action==='chat-scrim'||native==='close'){setTalk(false);return}
   if(native==='ask'||native==='chat'){setTalk(true,b);return}
   if(playing&&['add','random','create'].includes(native)){
      boardCreation={native,before:Number(q('.st-sidebar sup')?.textContent)||0};
   }
   if(b.dataset.pick){
     const id=b.dataset.pick;rosterId=id;
     setTimeout(()=>{
       if(selected()?.dataset.pick!==id)return;
       // The stock validation can prevent selecting another person; don't hide the list until it succeeds.
       if(playing){changeBoard(false,isKey?'picked':undefined);pend()}
       else if(isKey){decorate();rosterFocus(id,true)}
     })
   }
   if(isKey&&b.closest('.st-tabs')&&native){
     setTimeout(()=>{decorate();q('.st-tabs .active')?.focus({preventScroll:true})})
   }
   if(native==='apply'){
     setTimeout(()=>{if(!q('.st-chat .st-diff'))setTalk(false)})
   }
 },true);
 root.addEventListener('keydown',e=>{
   const dialog=q('.workshop[open]');
   if(dialog)return;
   if(talk&&e.key==='Escape'){e.preventDefault();e.stopPropagation();setTalk(false);return}
   if(playing&&e.key==='Escape'){e.preventDefault();changeBoard(false,'cancel');pend();return}
   if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!e.target.matches('input,textarea,select,[contenteditable]')){
      e.preventDefault();q('.st-sidebar input[type=search]')?.focus();return
   }
   const a=e.target.closest('.st-list [data-pick]'),t=e.target.closest('.st-tabs button'),search=e.target.matches('.st-sidebar input[type=search]');
   if(search&&e.key==='ArrowDown'){e.preventDefault();rosterFocus(rosterId,true);return}
   if(a&&['ArrowDown','ArrowUp','Home','End','ArrowLeft','ArrowRight'].includes(e.key)){
      const rows=activeList(),i=rows.indexOf(a),col=playing?Math.max(1,Math.round((q('.st-list').clientWidth+13)/(a.offsetWidth+13))):1;
      const step=({ArrowDown:col,ArrowUp:-col,ArrowLeft:-1,ArrowRight:1})[e.key]||0,
         next=e.key==='Home'?0:e.key==='End'?rows.length-1:Math.min(rows.length-1,Math.max(0,i+step));
      e.preventDefault();rosterFocus(rows[next].dataset.pick,true);return
   }
   if(t&&['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
      const ts=all('.st-tabs button'),n=ts.length,i=ts.indexOf(t);
      e.preventDefault();ts[e.key==='Home'?0:e.key==='End'?n-1:(i+(e.key==='ArrowRight'?1:-1)+n)%n].focus()
   }
 });
 let gate,respond,phase,backTarget;
 function gateClose(answer){
   const resolve=respond;respond=null;
   if(gate?.open)gate.close();
   if(backTarget?.isConnected)backTarget.focus({preventScroll:true});
   if(resolve)resolve(answer)
 }
 root.addEventListener('studio-launch',event=>{
   const d=event.detail;
   event.preventDefault();
   if(!gate){
     gate=document.createElement('dialog');
     gate.className='atelier-gate';
     gate.setAttribute('aria-labelledby','gate-title');
     gate.addEventListener('cancel',e=>{
       e.preventDefault();
       if(phase==='confirm'||phase==='error')gateClose(false)
     });
     gate.addEventListener('click',e=>{
       const action=e.target.closest('[data-gate]')?.dataset.gate;
       if(action==='yes'&&phase==='confirm'&&respond){
          const resolve=respond;respond=null;phase='saving';
          all('button',gate).forEach(b=>b.disabled=true);resolve(true)
       }else if(action==='back'&&['confirm','error'].includes(phase))gateClose(false);
       else if(action==='retry'&&phase==='error'){
         gateClose(false);
         backTarget?.click()
       }
     });
     document.body.append(gate)
   }
   if(d.phase==='confirm'){respond=d.resolve;backTarget=q('.st-bar [data-do=start]')}
   phase=d.phase;
   gate.dataset.phase=phase;
   gate.innerHTML=`<div class="gate-card">
    <p class="gate-kicker">AI WORLD <span></span> ПЕРЕД ПЕРВЫМ ДНЁМ</p>
    <h1 id="gate-title"></h1>
    <div class="gate-meta"><span class="gate-name"></span><span class="gate-date"></span><span class="gate-count"></span></div>
    <div class="gate-cast" aria-hidden="true"></div>
    <p class="gate-message" role="status"></p>
    <div class="gate-actions"></div>
   </div>`;
   const title={confirm:d.admit?'Добавить в состав мира?':'Войти в мир?',saving:'Закрепляем черновик',sending:d.admit?'Добавляем жителей':'Открываем мир',opening:'Мир готов',error:'Мир не открылся'};
   q('#gate-title',gate).textContent=title[phase];
   q('.gate-name',gate).textContent=d.name;
   q('.gate-date',gate).textContent=d.date;
   q('.gate-count',gate).textContent=d.count+' · состав';
   const cast=q('.gate-cast',gate);
   for(const [i,p] of d.cast.entries()){
     const cell=document.createElement('span');
     cell.title=p.name+' · '+cityName(p.city);
     cell.style.setProperty('--cell-i',i%12);
     cell.innerHTML=avatar(p.name,32);
     cast.append(cell)
   }
   if(d.count>d.cast.length){const more=document.createElement('b');more.textContent='+'+(d.count-d.cast.length);cast.append(more)}
   const message={
     confirm:(d.admit?'Новые герои появятся в мире. Прежняя история не изменится.':'Игра начнётся с этого состава.')+(d.outstanding?' Непринятые предложения модели не попадут в мир.':''),
     saving:'Сохраняем черновик на этом устройстве.',
     sending:'Черновик уже на этом устройстве. Ждём ответа игры.',
     opening:'Открываем первый день.',
     error:(d.stored?'Черновик сохранён на этом устройстве. ':'Правки пока открыты в редакторе. ')+(d.message||'Запрос не завершился.')
   };
   q('.gate-message',gate).textContent=message[phase];
   q('.gate-actions',gate).innerHTML=phase==='confirm'?
     `<button type="button" data-gate="back">Вернуться в студию</button><button type="button" data-gate="yes" class="go">${d.admit?'Добавить жителей':'Войти в мир'}</button>`:
     phase==='error'?'<button type="button" data-gate="back">Вернуться в студию</button><button type="button" data-gate="retry" class="go">Повторить запуск</button>':
     '<div class="gate-progress" role="progressbar" aria-label="Предстартовая подготовка"></div>';
   if(!gate.open)gate.showModal();
   const target=q('[data-gate=back]',gate)||q('#gate-title',gate);
   target.tabIndex=target.matches('button')?0:-1;
   target.focus({preventScroll:true});
   play('gate',q('.gate-card',gate),slide(0,5,.82),phase==='confirm'?280:160);
 });
 decorate()
})();
