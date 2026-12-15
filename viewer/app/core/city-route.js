// Идентификатор симуляции и имя каталога модели различаются у Нью-Йорка.
export const modelId = id => id === 'new_york' ? 'newyork' : id;
export const planetId = id => id === 'newyork' ? 'new_york' : id;
export const frameUrl = id => id === 'kyiv' ? 'kyiv.html' : 'kyiv.html?city=' + encodeURIComponent(id);

// Не передавать произвольные названия в kyiv/cities.js: его fallback — Киев.
// Закреплено по профилям viewer/kyiv/cities.js на baf7050, не по городам симуляции.
const profiles = new Set(['kyiv', 'lviv', 'warsaw', 'berlin', 'prague', 'london', 'newyork', 'istanbul', 'tbilisi']);
let request;
export function readModels() {
  if (!request) request = fetch('data/cities.json').then(async res => {
    if (!res.ok) throw new Error('catalogue');
    const json = await res.json();
    const cities = json.cities.filter(c => profiles.has(c.id) && typeof c.name === 'string');
    if (!cities.length) throw new Error('empty catalogue');
    return { cities, defaultCity: cities.some(c => c.id === json.default) ? json.default : cities[0].id };
  }).catch(err => { request = null; throw err; });
  return request;
}
export function resolveModel(catalogue, requested, remembered) {
  const lookup = id => catalogue.cities.find(c => c.id === modelId(id));
  // Сохранённая локация нужна только при открытии общего раздела без указанной цели.
  if (requested != null) return lookup(requested) || null;
  return lookup(remembered) || lookup(catalogue.defaultCity) || null;
}
