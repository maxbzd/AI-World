// New-game and opened-world controls. The absence of a setting means R6,
// not "romance off". No browser-wide defaults or localStorage.
export function relationships(root, initial, editing = false) {
  root.classList.add('romance');
  root.innerHTML = `<label for="romance-frequency">Новые романы</label>
    <select id="romance-frequency" aria-describedby="romance-hint">
      ${editing ? '' : '<option value="">Как раньше · R6</option>'}
      <option value="Regular">По взаимному интересу</option>
      <option value="Rare">Дольше знакомиться</option>
      <option value="Occasional">Реже приглашать на свидание</option>
      <option value="Off">Выключены</option>
    </select>
    <p class="small muted" id="romance-hint" role="status"></p>
    <div class="romance-options">
      <label><input type="checkbox" name="different_only">Только разнополые пары</label>
      <label><input type="checkbox" name="activities">Встречи по общим увлечениям</label>
      <label><input type="checkbox" name="express">Вспоминать знакомых, даже из других районов, при выборе свидания</label>
      <p class="small muted">Встроенные правила могут предложить общее дело, например вторую партию в шахматы. Обе стороны вправе отказаться от романа. Дружба и сложившиеся пары сохраняются.</p>
    </div>`;
  const frequency = root.querySelector('select');
  const fields = root.querySelectorAll('input');
  frequency.value = initial?.frequency ?? '';
  for (const el of fields) el.checked = initial?.[el.name] ?? el.name === 'activities';
  const describe = () => {
    root.querySelector('#romance-hint').textContent = ({
      '': 'Прежние правила игры. Чтобы настроить отношения, выберите другой режим.',
      Regular: 'Нужны хорошие контакты в разные дни и время на знакомство. Согласие не гарантировано.',
      Rare: 'До приглашения нужно втрое больше времени. Отказ даёт паузу для обоих.',
      Occasional: 'В среднем один день из трёх есть настрой пригласить. Ответ другого человека не зависит от его готовности приглашать.',
      Off: 'Без новых пар, в том числе при создании в Студии. Дружеские встречи продолжаются.'
    })[frequency.value];
    root.querySelector('.romance-options').hidden = !frequency.value;
    for (const el of fields) el.disabled = !frequency.value || (frequency.value === 'Off' && el.name !== 'activities');
  };
  frequency.addEventListener('change', describe);
  describe();
  return () => frequency.value ? { frequency:frequency.value, ...Object.fromEntries(Array.from(fields, el => [el.name, el.checked])) } : undefined;
}

export async function savedRelationships(slot, id, api, act, toast) {
  const path = '/worlds/' + encodeURIComponent(id) + '/relationships';
  const existing = slot.querySelector('.romance-editor');
  if (existing) { existing.remove(); return; }
  let {settings} = await api(path);
  if (!slot.isConnected) return;
  if (!settings) return toast('У этого мира прежние правила R6. Настройки доступны при создании нового мира.');
  const form = document.createElement('div');
  form.className = 'romance-editor';
  form.innerHTML = '<div></div><button class="primary sm" type="button">Сохранить для этого мира</button><span class="small muted" role="status"></span>';
  slot.append(form);
  const read = relationships(form.firstElementChild, settings, true);
  const save = form.querySelector('button');
  save.onclick = () => act(save, async () => {
    const next = read();
    form.firstElementChild.inert = true;
    try {
      const response = await api(path, 'POST', {expected:settings, next});
      settings = response.settings;
      form.lastElementChild.textContent = 'Сохранено';
    } finally {
      form.firstElementChild.inert = false;
    }
  });
  form.addEventListener('change', () => { form.lastElementChild.textContent = ''; });
  form.querySelector('select').focus();
}
