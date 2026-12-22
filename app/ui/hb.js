// Tells the program that a window is still open (it closes itself some minutes after the last one).
(() => {
  const beat = () => fetch('/app/api/heartbeat', { method: 'POST', headers: { 'X-AIWorld': '1' } }).catch(() => {});
  beat();
  setInterval(beat, 20000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) beat(); });
})();
