// Only bundled plates may enter a CSS url. An unknown city gets its own
// neutral relief, never another place's panorama or a request to the network.
const plates = {
  kyiv:'kyiv', new_york:'newyork', san_francisco:'sanfrancisco', warsaw:'warsaw',
  berlin:'berlin', tokyo:'tokyo', london:'london', lisbon:'lisbon'
};
export function cityPlate(id) {
  return Object.hasOwn(plates,id) ? "--art:url('/menu/art/city-" + plates[id] + ".jpg')" : '';
}
