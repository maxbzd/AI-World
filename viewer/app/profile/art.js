// AI World paper landscapes. Local decorative artwork, never remote avatars or video.
import { hash, initials, esc } from '../core/util.js';

const palettes = [
  ['#47385e','#d4797c','#ffd6a0','#664263','#362b50'],
  ['#184158','#568e96','#ffdc9f','#365560','#192d47'],
  ['#323a69','#9870b0','#ffd7ad','#534276','#2c2751'],
  ['#702e4c','#c77855','#ffe9a1','#834553','#452a48']
];

export function monogram(a) {
  return `<span aria-hidden="true" class="pf-avatar" style="--tone:${hash(a.account_id)%360}">${esc(initials(a.display_name))}</span>`;
}

export function landscape(seed) {
  const n = hash(seed);
  const [sky,light,sun,middle,near] = palettes[n%palettes.length];
  const x = 440 + n%205;
  const city = Array.from({length:32},(_,i)=>{
    const h = 7 + hash(seed+':'+i)%38;
    return `<rect x="${i*26}" y="${154-h}" width="22" height="${h}" rx="1"/>`;
  }).join('');
  return `<svg class="pf-art" viewBox="0 0 820 180" preserveAspectRatio="xMidYMid slice" aria-hidden="true"
    style="background:linear-gradient(167deg,${sky},${light})">
    <g fill="${sun}"><circle cx="${x}" cy="90" r="47"/>
      <g stroke="${sun}" opacity=".4" fill="none">
        <circle cx="${x}" cy="90" r="56"/><circle cx="${x}" cy="90" r="68"/>
        <path d="M20 72 Q345 -42 810 65"/></g>
      <circle cx="172" cy="35" r="3"/><circle cx="667" cy="36" r="2"/>
      <path d="M318 61h16m-8-8v16M735 77h12m-6-6v12" stroke="${sun}"/></g>
    <g fill="${middle}"><path opacity=".68" d="M0 99Q110 61 305 112T631 100T820 56V180H0Z"/>
      <path d="M0 140Q145 86 281 114T526 126T820 95V180H0Z"/></g>
    <g fill="${near}">${city}
      <path d="M0 142Q146 109 359 145T820 118V180H0ZM204 150l11-84 11 84zm489 0V66l6-15 6 15v84z"/>
      <path d="M0 150H820V180H0Z"/></g>
    <path stroke="${sun}" opacity=".55" d="M223 160h92m-50 6h73m175-6h103m-62 7h98m-200 4h57"/>
  </svg>`;
}
