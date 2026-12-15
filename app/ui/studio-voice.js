// At most one recorder OR uncommitted audio buffer per Studio page.
// Raw bytes live only in this closure. Neither Draft nor chat receives them.
let active;
export function cancelVoice() {
  active?.discard();
}

window.addEventListener('pagehide', cancelVoice);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) cancelVoice();
});

export function mountVoice(host, input, { worldId, revision, admit, ready }) {
  if (!host || !input) return;
  const mime = window.MediaRecorder && ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus']
    .find(type => MediaRecorder.isTypeSupported(type));
  if (!ready || !mime || !navigator.mediaDevices?.getUserMedia) {
    host.textContent = !ready
      ? 'Диктовка выключена. Ключ Deepgram можно добавить в настройках.'
      : 'Микрофон недоступен в этом браузере. Введите текст с клавиатуры.';
    return;
  }
  host.innerHTML = `<div class="voice-row">
    <select aria-label="Язык диктовки">
      <option value="multi">RU + UK</option><option value="ru">Русский</option><option value="uk">Українська</option>
    </select>
    <button type="button" data-voice="start">Начать запись</button>
    <button type="button" data-voice="stop" hidden>Остановить</button>
    <button type="button" data-voice="cancel" hidden>Отменить</button>
  </div>
  <span role="status"></span>
  <div class="voice-confirm" hidden>
    <p>Запись получит Deepgram Nova-3. Возможна оплата по вашему тарифу. Не отправляйте личные данные. Отмена после отправки не отзывает запись у сервиса.</p>
    <button type="button" data-voice="send">Отправить аудио в Deepgram</button>
  </div>`;
  const language = host.querySelector('select');
  const status = host.querySelector('[role=status]');
  const control = action => host.querySelector(`[data-voice="${action}"]`);
  const upload = host.querySelector('.voice-confirm');
  const show = (stage, message) => {
    host.dataset.stage = stage;
    language.disabled = stage !== 'idle';
    control('start').hidden = stage !== 'idle';
    control('stop').hidden = stage !== 'recording';
    control('cancel').hidden = stage === 'idle';
    upload.hidden = stage !== 'ready';
    status.textContent = message;
  };
  show('idle', 'До 90 секунд. Запись не отправляется автоматически.');
  control('start').onclick = async () => {
    cancelVoice();
    let stream, recorder, clock, audio, size = 0;
    const parts = [];
    const request = new AbortController();
    const session = { discard };
    active = session;
    const current = () => active === session && host.isConnected && input.isConnected;
    const release = () => {
      clearInterval(clock);
      stream?.getTracks().forEach(track => track.stop());
    };
    function discard(message = 'Отменено. Текст сохранён.') {
      if (active !== session) return;
      active = undefined;
      request.abort();
      if (recorder?.state === 'recording') recorder.stop();
      release();
      audio = undefined;
      parts.length = 0;
      show('idle', message);
      control('stop').onclick = control('cancel').onclick = control('send').onclick = null;
    }
    function stop() {
      if (!current() || recorder?.state !== 'recording') return;
      show('stopping', 'Завершаем запись…');
      recorder.stop();
      release();
    }
    control('cancel').onclick = () => discard();
    control('stop').onclick = stop;
    show('permission', 'Разрешите доступ к микрофону в браузере.');
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // A late permission grant after cancellation must never start recording.
      if (!current()) { release(); return; }
      recorder = new MediaRecorder(stream, { mimeType: mime, audioBitsPerSecond: 64000 });
      recorder.ondataavailable = ({ data }) => {
        if (!current() || !data.size) return;
        size += data.size;
        if (size > 4 * 1024 * 1024) return discard('Запись больше 4 МБ. Продиктуйте короче.');
        parts.push(data);
      };
      recorder.onerror = () => discard('Не удалось записать речь. Введите текст с клавиатуры.');
      recorder.onstop = () => {
        release();
        if (!current()) return;
        if (!size) return discard('Пустая запись. Попробуйте ещё раз.');
        audio = new Blob(parts, { type: mime.split(';')[0] });
        parts.length = 0;
        show('ready', 'Микрофон выключен. Отправить запись на распознавание?');
      };
      recorder.start(1000);
      const started = performance.now();
      const tick = () => {
        const seconds = Math.floor((performance.now() - started) / 1000);
        if (seconds >= 90) return stop();
        show('recording', `● Идёт запись · ${seconds} / 90 с`);
      };
      tick();
      clock = setInterval(tick, 250);
    } catch {
      discard('Нет доступа к микрофону. Разрешите его в браузере или введите текст с клавиатуры.');
      return;
    }
    control('send').onclick = async () => {
      if (!current() || !audio || host.dataset.stage !== 'ready') return;
      show('upload', 'Deepgram распознаёт речь…');
      const query = new URLSearchParams({ language: language.value, revision, admit });
      try {
        const result = await fetch(`/app/api/studio/${encodeURIComponent(worldId)}/dictation?${query}`, {
          method: 'POST', body: audio, signal: request.signal,
          headers: { 'X-AIWorld': '1', 'X-Studio-Consent': 'deepgram', 'Content-Type': audio.type },
        });
        const data = await result.json().catch(() => ({}));
        if (!current()) return;
        if (!result.ok || !data.transcript) return discard(data.error || 'Распознавание недоступно. Введите текст с клавиатуры.');
        const combined = input.value + (input.value && !/\s$/.test(input.value) ? ' ' : '') + data.transcript;
        if (combined.length > input.maxLength) return discard('Не хватает места для расшифровки. Текст не обрезан. Продиктуйте короче.');
        input.value = combined;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        discard('Проверьте имена, числа и поправки. Модели текст ещё не отправлен.');
        input.focus();
      } catch {
        discard('Не удалось получить расшифровку. Можно продолжить с клавиатуры.');
      }
    };
  };
}
