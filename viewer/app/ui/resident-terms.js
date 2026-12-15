// У краткой сводки и досье один словарь. Неполные данные не раскрывают пол.
const female = { alive:'жива', dead:'умерла', label:'женщина', born:'Родилась' };
const male = { alive:'жив', dead:'умер', label:'мужчина', born:'Родился' };
const neutral = { alive:'в живых', dead:'нет в живых', label:'', born:'Дата рождения:' };
export function lifeTerms(person) {
  switch (String(person?.sex ?? '').trim().toLowerCase()) {
    case 'female': case 'f': case 'ж': case 'женщина': case 'женский': return female;
    case 'male': case 'm': case 'м': case 'мужчина': case 'мужской': return male;
    default: return neutral;
  }
}
