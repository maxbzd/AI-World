import "./flow.js";
// Общие элементы трёх страниц. Здесь нет изменения мира и расчётов симуляции.
import { esc } from '../core/util.js';
import { icon } from './icons.js';

const sheet=document.createElement('link');
sheet.rel='stylesheet';
sheet.href=new URL('../css/economy.css',import.meta.url).href;
// Не показывать содержимое на один кадр без сетки при первом переходе.
const styled = document.fonts && new Promise(resolve => {
  sheet.addEventListener('load', resolve, {once:true});
  sheet.addEventListener('error', resolve, {once:true});
});
document.head.append(sheet);
if (styled) await styled;

export function segment(id,label,items,current,disabled=false){
  return `<div class="seg" id="${id}" role="group" aria-label="${esc(label)}">${items.map(([k,name])=>
    `<button data-v="${esc(k)}" class="${k===current?'on':''}" aria-pressed="${k===current}" ${disabled?'disabled':''}>${esc(name)}</button>`).join('')}</div>`;
}
export function pick(group,button){
  for(const el of group.querySelectorAll('button')){
    el.classList.toggle('on',el===button);
    el.setAttribute('aria-pressed',el===button?'true':'false');
  }
}
export function search(id,value,label,short=label){
  return `<div class="search-box">${icon('search')}<input class="input" data-local-search id="${id}" value="${esc(value)}" type="search" aria-label="${esc(label)}" title="${esc(label)}" placeholder="${esc(short)}  /" autocomplete="off"></div>`;
}
export function note(resource,text){
  if(!resource.error)return '';
  return `<div class="ec-warning" role="status">${esc(text)} <button class="btn sm" data-retry="${esc(resource.name)}">Повторить</button></div>`;
}
export function remember(host){
  const active=document.activeElement;
  if(!host.contains(active))return ()=>{};
  const sel=active.id?'#'+CSS.escape(active.id):active.dataset.l?'[data-l="'+CSS.escape(active.dataset.l)+'"]':
    active.dataset.sec?'button[data-sec="'+CSS.escape(active.dataset.sec)+'"]':
    active.dataset.v!=null&&active.parentElement.id?'#'+CSS.escape(active.parentElement.id)+' [data-v="'+CSS.escape(active.dataset.v)+'"]':
    active.dataset.k?'th[data-k="'+CSS.escape(active.dataset.k)+'"]':null;
  const start=active.selectionStart,end=active.selectionEnd;
  return ()=>{
    if(!sel)return;
    const next=host.querySelector(sel);
    if(!next)return;
    next.focus({preventScroll:true});
    if(start!=null&&end!=null&&next.setSelectionRange)next.setSelectionRange(start,end);
  };
}
