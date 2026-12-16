// At most one recorder OR uncommitted audio buffer per Studio page.
// Raw bytes live only in this closure and (locally) a single-use worker.
import { ask, choosePack, currentWorld, hasSignal, localText, modelName, pcm16k, safeText, startWorker } from './voice-local.js';
import { mountReview } from './voice-review.js';

let active, selectedPack, selectedEngine;
// A hidden co-author can already be mounted behind the creation dialog.
// Keep the explicit choice consistent without retaining detached dialogs.
const panels = new WeakMap();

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
  if (!mime || !navigator.mediaDevices?.getUserMedia) {
    host.textContent = 'Микрофон недоступен в этом браузере. Введите текст с клавиатуры.';
    return;
  }
  host.innerHTML = `<div class="voice-row">
    <select aria-label="Распознавание речи">
      <option value="local">На устройстве</option>
      <option value="deepgram" ${ready ? '' : 'disabled'}>Deepgram · облако${ready ? '' : ' (нет ключа)'}</option>
    </select>
    <select aria-label="Язык диктовки">
      <option value="multi">RU + UK</option><option value="ru">Русский</option><option value="uk">Українська</option>
      <option value="ru-pause">Русский · по паузам</option>
      <option value="uk-pause">Українська · за паузами</option>
    </select>
    <button type="button" data-voice="pack">Выбрать модель</button>
    <input type="file" hidden accept=".awv" aria-label="Файл модели Whisper">
    <button type="button" data-voice="start">Начать запись</button>
    <button type="button" data-voice="stop" hidden>Остановить</button>
    <button type="button" data-voice="cancel" hidden>Отменить</button>
  </div>
  <span role="status"></span>
  <details><summary>Где взять модель?</summary>
    Один раз запустите в папке проекта: <code>py scripts/voice-local-pack.py --download base</code>.
    Выберите полученный файл .awv. Запись не загружается в сеть. В режиме RU + UK
    Whisper выбирает один основной язык на всю запись. Часть фразы может быть переведена.
    «По паузам» делит запись на части (до трёх). Сделайте паузу около секунды. Это медленнее, результат может быть хуже.
    Пакет Small вместо Base: параметр <code>--download small</code>. Требует больше памяти.
  </details>
  <div class="voice-confirm" hidden>
    <p></p>
    <button type="button" data-voice="send"></button>
  </div>`;
  const [engine, language] = host.querySelectorAll('select');
  const status = host.querySelector('[role=status]');
  const file = host.querySelector('input[type=file]');
  const guide = host.querySelector('details');
  const control = action => host.querySelector(`[data-voice="${action}"]`);
  const upload = host.querySelector('.voice-confirm');
  const review = mountReview(host, input);
  const show = (stage, message) => {
    review.stage(stage === 'idle');
    host.dataset.stage = stage;
    language.disabled = engine.disabled = stage !== 'idle';
    control('pack').hidden = stage !== 'idle' || engine.value !== 'local';
    control('start').hidden = stage !== 'idle';
    control('stop').hidden = stage !== 'recording';
    control('cancel').hidden = stage === 'idle';
    guide.hidden = control('pack').hidden;
    upload.hidden = stage !== 'ready';
    status.textContent = message;
  };
  function refresh() {
    engine.value = ready ? selectedEngine || 'deepgram' : 'local';
    const cloud = engine.value === 'deepgram';
    if (cloud) language.value = language.value.replace(/-pause$/, '');
    for (const option of language.querySelectorAll('option[value$="-pause"]')) {
      option.disabled = option.hidden = cloud;
    }
    show('idle', 'До 90 секунд. Запись не отправляется автоматически.');
    control('start').disabled = false;
    if (engine.value === 'local') choosePack(selectedPack, status, control('start'));
  }
  panels.set(host, refresh);
  function refreshSelection() {
    refresh();
    for (const panel of document.querySelectorAll('.studio-voice')) {
      if (panel !== host && panel.dataset.stage === 'idle') panels.get(panel)?.();
    }
  }
  engine.onchange = () => {
    cancelVoice();
    selectedEngine = engine.value;
    refreshSelection();
  };
  control('pack').onclick = () => {
    file.value = '';
    file.click();
  };
  file.onchange = event => {
    // Do not route a model selection through the portrait uploader.
    event.stopPropagation();
    if (!host.isConnected || host.dataset.stage !== 'idle') { file.value = ''; return; }
    selectedEngine = 'local';
    selectedPack = file.files[0];
    file.value = '';
    refreshSelection();
  };
  refresh();
  control('start').onclick = async () => {
    if (host.dataset.stage !== 'idle' || !host.isConnected) return;
    const local = engine.value === 'local';
    const pack = selectedPack;
    const split = local && language.value.endsWith('-pause');
    const lang = language.value.replace(/-pause$/, '');
    if (local ? !modelName(pack) : !ready || engine.value !== 'deepgram') return;
    cancelVoice();
    let stream, recorder, clock, audio, worker, size = 0;
    const parts = [];
    const request = new AbortController();
    const session = { discard };
    const original = input.value;
    const limit = local ? 29 : 90;
    active = session;
    const current = () => active === session && host.isConnected && input.isConnected;
    const cleanup = new MutationObserver(() => { if (!current()) discard(); });
    cleanup.observe(document.body, {childList: true, subtree: true});
    const edited = () => discard('Текст изменён. Запись отменена.');
    input.addEventListener('input', edited);
    const release = () => {
      clearInterval(clock);
      stream?.getTracks().forEach(track => track.stop());
    };
    function discard(message = 'Отменено. Текст сохранён.') {
      if (active !== session) return;
      active = undefined;
      cleanup.disconnect();
      input.removeEventListener('input', edited);
      request.abort();
      worker?.terminate();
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
    if (local) {
      show('loading', 'Проверка Whisper ' + modelName(pack) + '… Микрофон пока выключен.');
      try {
        worker = startWorker();
        await ask(worker, {file: pack}, request.signal);
        if (!current()) return;
      } catch (err) {
        return discard(err.message === 'pack'
          ? 'Пакет повреждён. Выберите проверенный файл .awv.'
          : 'Не удалось запустить Whisper. Проверьте память и поддержку WebAssembly.');
      }
    }
    show('permission', 'Разрешите доступ к микрофону в браузере.');
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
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
        upload.querySelector('p').textContent = local
          ? 'Звук останется в браузере. Расшифровка добавится в черновик. Проверьте текст перед отправкой редактору.'
          : 'Запись получит Deepgram Nova-3. Возможна оплата по вашему тарифу. Не отправляйте личные данные. Отмена после отправки не отзывает запись у сервиса.';
        control('send').textContent = local ? 'Распознать на устройстве' : 'Отправить аудио в Deepgram';
        show('ready', 'Микрофон выключен.');
      };
      recorder.start(1000);
      const started = performance.now();
      const tick = () => {
        const seconds = Math.floor((performance.now() - started) / 1000);
        if (seconds >= limit) return stop();
        show('recording', `● Идёт запись · ${seconds} / ${limit} с`);
      };
      tick();
      clock = setInterval(tick, 250);
    } catch {
      return discard('Нет доступа к микрофону. Разрешите его в браузере или введите текст с клавиатуры.');
    }
    control('send').onclick = async () => {
      if (!current() || !audio || host.dataset.stage !== 'ready') return;
      show('upload', local ? 'Whisper распознаёт на устройстве…' : 'Deepgram распознаёт речь…');
      try {
        let text;
        if (local) {
          const pcm = await pcm16k(audio);
          audio = undefined;
          if (!current()) return pcm.fill(0);
          if (!hasSignal(pcm)) {
            pcm.fill(0);
            return discard('Тишина или шум. Повторите запись в тихом месте.');
          }
          const seconds = pcm.length / 16000; // buffer ownership moves to the worker
          const reply = await ask(worker, {language: lang, split, pcm}, request.signal);
          worker.terminate();
          if (!current()) return;
          if (!localText(reply.text, seconds)) {
            return discard('Не удалось разобрать речь. Попробуйте ещё раз или введите текст вручную.');
          }
          if (!await currentWorld(worldId, revision, request.signal)) {
            return discard('Мир изменился или недоступен. Расшифровка не добавлена.');
          }
          text = reply.text;
        } else {
          const query = new URLSearchParams({ language: lang, revision, admit });
          const result = await fetch(`/app/api/studio/${encodeURIComponent(worldId)}/dictation?${query}`, {
            method: 'POST', body: audio, signal: request.signal, redirect: 'error', mode: 'same-origin',
            headers: { 'X-AIWorld': '1', 'X-Studio-Consent': 'deepgram', 'Content-Type': audio.type },
          });
          const data = await result.json().catch(() => ({}));
          if (!result.ok) return discard(data.error || 'Распознавание недоступно. Введите текст с клавиатуры.');
          text = data.transcript;
        }
        if (!current()) return;
        if (!safeText(text)) return discard('Речь не распознана. Попробуйте ещё раз.');
        if (input.value !== original || input.disabled) return edited();
        const combined = original + (original && !/\s$/.test(original) ? ' ' : '') + text;
        if (combined.length > input.maxLength) return discard('Не хватает места для расшифровки. Текст не обрезан. Продиктуйте короче.');
        discard('Проверьте имена, числа и поправки. Модели текст ещё не отправлен.');
        input.value = combined;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        review.open();
        input.focus();
      } catch {
        discard('Не удалось получить расшифровку. Можно продолжить с клавиатуры.');
      }
    };
  };
}
