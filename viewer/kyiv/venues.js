// Businesses have districts and owners, but no street coordinates. Never write
// visual shift counters to world finances or identify a demo as a real company.
export const kinds = {
  cafe: ['Кофейня', 'Каштан', 7, 21, 85],
  shop: ['Книжный', 'Folio', 9, 20, 320],
  office: ['Офис', 'Forma', 8, 19, 650],
  flat: ['Квартира', 'Гостиная', 0, 24, 0],
};
// A small visual index into the *shipped* packs. Each game district has one
// representative cell: [atlas district relation, cell key, anonymous building IDs...]
// No street names or coordinates. Validate against the cell and polygon before use.
// See docs/initiatives/city-addresses.md for coverage, grouping and regeneration checks.
const anchors = {
  kyiv: {
    holosiivskyi: [1754513, '-3_0', 276303122, 64071440, 64070928],
    solomianskyi: [1754514, '-7_-5', 58178892, 61900358, 61900378],
    sviatoshynskyi: [1754751, '-18_-10', 173630438, 397263924, 173629994],
    darnytskyi: [1754757, '11_0', 58028402, 174176822, 324888132],
    dniprovskyi: [1754781, '7_-9', 74969896, 1257982600, 89956768],
    desnianskyi: [1754820, '8_-20', 74151054, 74150002, 73703356],
    obolonskyi: [1754928, '-4_-20', 1234034264, 49092710, 47386140],
    podilskyi: [1754975, '-3_-12', 231136994, 231135812, 81896650],
    pecherskyi: [1755013, '1_-7', 47296874, 89118868, 94467596],
    shevchenkivskyi: [1755014, '-2_-9', 4635303, 236381004, 93989860],
  },
  newyork: {
    lower_manhattan: [8398124, '-4_-2', 556139136, 556139116, 556152780],
    midtown_manhattan: [8398124, '-1_-9', 530523684, 530604168, 530080260],
    upper_west_east_manhattan: [8398124, '0_-15', 538617770, 538594470, 538627756],
    northern_manhattan: [8398124, '4_-20', 543597788, 543615956, 1251181720],
    brooklyn_northwest: [369518, '-2_-1', 657860438, 483705804, 483696964],
    brooklyn_central_east: [369518, '8_3', 500729428, 500734860, 500729676],
    brooklyn_southwest: [369518, '-6_10', 497095332, 496972644, 499159588],
    brooklyn_southeast: [369518, '3_16', 499446780, 495837560, 6716029],
    bronx: [2552450, '7_-24', 550689808, 550687320, 550688272],
    queens: [369519, '7_-12', 561198924, 561199452, 561225022],
    staten_island: [962876, '-13_12', 483658948, 480878706, 480878122],
  },
  warsaw: {
    mokotow: [2536106, '-2_8', 187244310, 187255822, 205343126],
    praga_poludnie: [2544288, '2_-2', 757300930, 62120156, 634741116],
    ursynow: [2536107, '-4_15', 55170660, 192553800, 58600252],
    wola: [2531982, '-11_-1', 437408366, 498402018, 437410120],
    bielany: [2531981, '-15_-11', 322334196, 315656400, 577012384],
    bialoleka: [2556629, '-8_-15', 560598164, 1075956616, 808121876],
    bemowo: [2531595, '-17_-3', 1145758906, 419057224, 419056972],
    targowek: [2556630, '0_-8', 1103409928, 926893190, 926893188],
    srodmiescie: [2534036, '-5_-1', 1899043, 122105016, 449241268],
    ochota: [2534033, '-11_3', 56504944, 1056683548, 294832588],
    wawer: [2579782, '12_4', 637967232, 637967220, 637967228],
    praga_polnoc: [2553341, '-4_-6', 248390812, 248388818, 248388816],
    ursus: [2534034, '-19_7', 586430282, 269643332, 240062244],
    other: [2531983, '-9_-7', 387594022, 326716508, 384704552],
  },
  berlin: {
    mitte: [16347, '-7_-5', 57344334, 106381570, 57344388],
    friedrichshain_kreuzberg: [55764, '2_0', 4095733, 15342791, 774076726],
    pankow: [164723, '1_-16', 98848680, 98848692, 98848696],
    charlottenburg_wilmersdorf: [404538, '-17_-1', 111576564, 16660251, 98846528],
    spandau: [16343, '-26_-4', 54121188, 54120664, 214270768],
    steglitz_zehlendorf: [55734, '-17_12', 85977430, 215945468, 85475906],
    tempelhof_schoeneberg: [158437, '-6_12', 490388324, 401534720, 411482984],
    neukoelln: [162902, '0_11', 399237000, 98266712, 258693512],
    treptow_koepenick: [55754, '21_15', 881802734],
    marzahn_hellersdorf: [164712, '16_-3', 769942982, 769943268, 152127228],
    lichtenberg: [404554, '6_-5', 44183078, 499338768, 88262672],
    reinickendorf: [16334, '-15_-15', 81824588, 81824586, 187321508],
  },
  london: {
    city_westminster: [51781, '-7_-5', 498434776, 4465281, 728697520],
    kensington_hammersmith: [51793, '-12_-3', 536223466, 258257176, 3485111],
    camden_islington: [51827, '-9_-9', 154193650, 154193652, 154193654],
    hackney_tower_hamlets: [51805, '6_-5', 394576762, 748908938, 745907376],
    southwark_lambeth: [8450265, '2_4', 96688892, 70417804, 142655200],
    wandsworth_merton_richmond_kingston: [51906, '-13_7', 863347308, 863325052, 863347300],
    greenwich_lewisham_bexley: [184724, '8_5', 642969230, 1051537696, 630005842],
    newham_barking_havering: [185505, '11_-5', 112111764, 860339792, 860339784],
    redbridge_waltham_forest: [65595, '6_-20', 16533061, 16533057, 840101934],
    barnet_enfield_haringey: [51831, '-12_-20', 403708940, 403708908, 404355460],
    brent_harrow: [75767, '-21_-13', 659920520, 327182664, 86614634],
    ealing_hillingdon_hounslow: [181321, '-24_-7', 628491502, 604717514, 165219432],
    bromley_croydon_sutton: [51907, '2_22', 490890524, 490890530, 490890512],
  },
  lviv: {
    center: [2123677, '1_-1', 342161812, 4550491, 4550497],
    north: [2128329, '-3_-6', 17008437, 1228103440, 1228103432],
    south: [2126575, '3_7', 316490252, 322395794, 281428344],
  },
  prague: {
    center: [428812, '-6_-5', 4636691, 74172108, 328149],
    north: [426327, '-4_-14', 226997190, 399426594, 281644954],
    south: [428988, '3_5', 359110820, 359109424, 359109380],
  },
  istanbul: {
    center: [1765892, '-1_25', 1143425644, 1143425632, 1143396400],
    north: [1765895, '3_2', 1122344760, 1122344762],
    south: [1276013, '32_46', 1093817810, 1093817806, 1093805600],
  },
  tbilisi: {
    center: [2011903, '-3_5', 5091093, 1130172406, 381174128],
    north: [2012278, '3_-9', 927363672, 927365632, 159611684],
    south: [2012258, '14_6', 116224240, 116219844, 124729372],
  },
};
export const cityKey = (id) => (id === 'new_york' ? 'newyork' : id);
const zones = new Map();
const inferredCity = new Map();
for (const [city, entries] of Object.entries(anchors)) {
  const byDistrict = new Map();
  zones.set(city, byDistrict);
  for (const [district, [relation, cell, ...ids]] of Object.entries(entries)) {
    byDistrict.set(district, { city, district, relation, cell, ids });
    // A district like "center" isn't enough to tell several cities apart.
    inferredCity.set(district, inferredCity.has(district) ? null : city);
  }
}
export function zonesFor(city) {
  return zones.get(cityKey(city));
}
export function insideDistrict(districts, relation, x, z) {
  const parts = districts?.find(([id]) => id === relation)?.[2];
  return !!parts?.some((poly) => {
    let inside = false;
    for (let j = poly.length - 2, i = 0; i < poly.length; j = i, i += 2) {
      const a = poly[i + 1],
        b = poly[j + 1];
      if (a > z !== b > z && x < ((poly[j] - poly[i]) * (z - a)) / (b - a) + poly[i]) inside = !inside;
    }
    return inside;
  });
}
export function districtAt(districts, x, z) {
  for (const { relation, district } of zonesFor('kyiv').values())
    if (insideDistrict(districts, relation, x, z)) return district;
}
// Only an explicit city or an unambiguous district can establish a location.
export const recordCity = (row) => cityKey(row?.city_id || row?.city) || inferredCity.get(row?.district);
export function inhabitants(world, city, district) {
  return (world?.residents || []).filter(
    (r) => r.alive !== false && recordCity(r) === cityKey(city) && (!district || district === r.district),
  );
}
export function companies(world, city, district) {
  return (world?.businesses || []).filter((b) => {
    if (b.open === false || b.closed || (district && district !== b.district)) return false;
    // Old gallery fixtures without a district can preview the owner's city;
    // a move of the owner must never move an actual business address.
    return (recordCity(b) || (!b.district && recordCity(world._by?.get(b.owner)))) === cityKey(city);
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
