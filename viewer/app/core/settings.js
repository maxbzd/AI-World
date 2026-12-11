// Пользовательские настройки интерфейса (хранятся в localStorage).
import { ls } from './util.js';

export const settings = {
  density: ls.get('density', 'comfortable'),     // comfortable | compact
  motion: ls.get('motion', true),                // анимации
};

export function applySettings() {
  document.body.classList.toggle('density-compact', settings.density === 'compact');
  document.body.classList.toggle('no-motion', !settings.motion);
}
export function setSetting(k, v) { settings[k] = v; ls.set(k, v); applySettings(); document.dispatchEvent(new CustomEvent('aiw:settings')); }
