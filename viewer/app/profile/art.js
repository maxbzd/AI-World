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

// The projection can select a local illustration, not supply markup, files
// or fetch URLs. These are jacket designs, not fabricated media frames.
export function jacket(seed,style) {
  if (!['tram','bridge','river','rain','sky'].includes(style)) return landscape(seed);
  const [sky,light,sun,middle,near] = palettes[hash(seed)%palettes.length];
  const patterns = {
    tram: `<path stroke="${near}" d="M0 14L220 49L400 14M125 0L235 46L300 0" fill="none"/>
      <g fill="${near}"><path d="M0 45h95v170H0zM318 32h95v183h-95zM92 90h48v88h-48z"/>
      <path d="M134 240l48-72h8l-19 72zm132 0l-48-72h-8l19 72z"/>
      <rect x="141" y="64" width="118" height="123" rx="20"/>
      <rect x="179" y="54" width="42" height="14" rx="4"/></g>
      <g fill="${sun}"><rect x="152" y="78" width="45" height="48" rx="6"/>
      <rect x="203" y="78" width="45" height="48" rx="6"/>
      <circle cx="164" cy="158" r="7"/><circle cx="236" cy="158" r="7"/>
      <path d="M141 137h118v6H141zM35 64h12v23H35zM70 64h12v23H70zM344 98h18v28h-18z"/></g>`,
    bridge: `<path stroke="${near}" stroke-width="10" fill="none"
      d="M-20 160H420M0 160Q100 -38 200 160Q300 -38 400 160M100 55v103M300 55v103"/>
      <path fill="${near}" d="M0 166H400V174H0zM187 174h26v66h-26z"/>
      <path fill="${sun}" d="M48 186h65v3H48zM258 204h76v3h-76z"/>`,
    river: `<path d="M0 82Q190 150 400 105V240H0Z" fill="${middle}"/>
      <path d="M140 235Q340 163 241 137Q206 120 309 113Q169 118 211 140Q273 173 0 228V240Z" fill="${sun}"/>
      <path d="M0 163L80 91L138 169L0 202ZM278 220L369 118L410 159V240H236Z" fill="${near}"/>`,
    rain: `<path d="M0 190H400V240H0Z" fill="${middle}"/>
      <path d="M124 128Q200 12 276 128Q230 113 200 128Q170 113 124 128Z" fill="${near}"/>
      <path d="M200 125V178Q199 193 188 183" stroke="${near}" stroke-width="5" fill="none"/>
      <path d="M90 32l-9 32M148 41l-9 32M306 135l-9 32M104 151l-9 32M242 20l-9 32" stroke="${sun}" stroke-width="2"/>`,
    sky: `<path fill="${near}" d="M0 190h84l34-50 21 39h68l34-18 45 19 50-69 20 43h50v86H0z"/>
      <path d="M33 84Q53 82 60 93Q66 85 82 81M108 38Q114 37 123 44Q129 37 138 35" stroke="${sun}" fill="none" stroke-width="2"/>`
  };
  return `<svg class="pf-art" viewBox="0 0 400 240" preserveAspectRatio="xMidYMid slice" aria-hidden="true"
    style="background:linear-gradient(160deg,${sky},${light})">
    <circle cx="241" cy="91" r="55" fill="${sun}"/>${patterns[style]}</svg>`;
}
