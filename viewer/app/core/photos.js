// Фото жителей: список с сервера, сжатие в браузере (квадрат до 512 px, JPEG), загрузка и удаление.
import { view } from './view.js';
import { api } from './api.js';
import { R, syncPhotoNames } from './store.js';
import { photoReg } from './dict.js';

const SIDE = 512;
export const hasPhoto = id => photoReg.ver.has(Number(id));

/** Перерисовать всё, что показывает людей (страницы подписаны на мир). */
function refresh() {
  syncPhotoNames(R.world.value);
  R.world._notify();
}

export async function loadPhotos() {
  try {
    const d = await api.photos();
    photoReg.ver = new Map(Object.entries(d.photos || {}).map(([k, v]) => [Number(k), v]));
  } catch { /* сервер без фото: остаются инициалы */ }
  refresh();
}

/** Картинка → квадрат SIDE×SIDE (обрезка по центру, чуть выше середины: лицо обычно в верхней части) → JPEG. */
export async function shrink(file) {
  if (!/^image\//.test(file.type)) throw new Error('Нужна картинка: JPEG, PNG или WebP');
  const bmp = await createImageBitmap(file).catch(() => { throw new Error('Не удалось прочитать картинку'); });
  const side = Math.min(bmp.width, bmp.height);
  const sx = (bmp.width - side) / 2, sy = (bmp.height - side) * 0.3;
  const out = Math.min(SIDE, side);
  const cv = document.createElement('canvas'); cv.width = cv.height = out;
  const cx = cv.getContext('2d'); cx.imageSmoothingQuality = 'high';
  cx.drawImage(bmp, sx, sy, side, side, 0, 0, out, out);
  bmp.close?.();
  return await new Promise((res, rej) => cv.toBlob(b => b ? res(b) : rej(new Error('Не удалось сжать картинку')), 'image/jpeg', 0.88));
}

export async function setPhoto(id, file) {
  const owner = view;
  const blob = await shrink(file);
  if (!owner || owner !== view) throw new Error('Мир изменился');
  await api.putPhoto(id, blob);
  photoReg.ver.set(Number(id), Math.floor(Date.now() / 1000));
  refresh();
}

export async function removePhoto(id) {
  await api.delPhoto(id);
  photoReg.ver.delete(Number(id));
  refresh();
}
