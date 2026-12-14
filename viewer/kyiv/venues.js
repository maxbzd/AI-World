// Businesses have districts and owners, but no street coordinates. Never write
// visual shift counters to world finances or identify a demo as a real company.
export const kinds = {
  cafe: ['Кофейня', 'Каштан', 7, 21, 85],
  shop: ['Книжный', 'Folio', 9, 20, 320],
  office: ['Офис', 'Forma', 8, 19, 650],
  flat: ['Квартира', 'Гостиная', 0, 24, 0],
};
const kyivDistricts = {
  1754513: 'holosiivskyi',
  1754514: 'solomianskyi',
  1754751: 'sviatoshynskyi',
  1754757: 'darnytskyi',
  1754781: 'dniprovskyi',
  1754820: 'desnianskyi',
  1754928: 'obolonskyi',
  1754975: 'podilskyi',
  1755013: 'pecherskyi',
  1755014: 'shevchenkivskyi',
};
export function districtAt(districts, x, z) {
  for (const [id, , parts] of districts)
    for (const poly of parts) {
      let inside = false;
      for (let j = poly.length - 2, i = 0; i < poly.length; j = i, i += 2) {
        const a = poly[i + 1],
          b = poly[j + 1];
        if (a > z !== b > z && x < ((poly[j] - poly[i]) * (z - a)) / (b - a) + poly[i]) inside = !inside;
      }
      if (inside) return kyivDistricts[id];
    }
}
export function inhabitants(world, city, district) {
  const key = city === 'newyork' ? 'new_york' : city;
  return (world?.residents || []).filter(
    (r) =>
      r.alive !== false && (r.city_id || r.city || 'kyiv') === key && (!district || district === r.district),
  );
}
export function companies(world, city, district) {
  const key = city === 'newyork' ? 'new_york' : city;
  return (world?.businesses || []).filter((b) => {
    const owner = world._by?.get(b.owner);
    const place =
      b.city_id ||
      b.city ||
      (Object.values(kyivDistricts).includes(b.district) ? 'kyiv' : owner?.city_id || owner?.city || 'kyiv');
    return place === key && (!district || district === b.district);
  });
}
export function companyKind(b) {
  if (b.archetype === 'food_venue') return 'cafe';
  if (['retail_shop', 'online_store', 'wholesale_trade'].includes(b.archetype)) return 'shop';
  return 'office';
}
export function kindFor(home) {
  if (/office|commercial|industrial/.test(home.type)) return 'office';
  if (/retail|supermarket/.test(home.type)) return 'shop';
  if (/house|residential|apartments/.test(home.type)) return 'flat';
  return Object.keys(kinds)[Math.abs(Math.imul(home.id, 2654435761) >>> 0) % 4];
}
export function shift(kind, hour, b) {
  const [, , from, to] = kinds[kind];
  return b?.open !== false && hour >= from && hour < to;
}
export function ledger(key, storage) {
  let data = { sales: 0, stock: 12, expense: 0, closed: false };
  try {
    const old = JSON.parse(storage.getItem(key));
    if (old && [old.stock, old.sales, old.expense].every((x) => Number.isSafeInteger(x) && x >= 0))
      data = old;
  } catch {}
  function save() {
    try {
      storage.setItem(key, JSON.stringify(data));
    } catch {}
  }
  return {
    data,
    sell() {
      if (data.stock <= 0 || data.closed) return false;
      data.stock--;
      data.sales++;
      save();
      return true;
    },
    supply(price) {
      if (data.stock > 6) return;
      data.stock += 12;
      data.expense += Math.round(12 * price * 0.35);
      save();
    },
    toggle() {
      data.closed = !data.closed;
      save();
    },
  };
}
