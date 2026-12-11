# Картинки для AI World: промпты для Nano Banana

Игра работает и без картинок: меню само рисует вечерний Киев. Картинки просто делают её красивее. Как только вы положите файл в нужную папку, меню подхватит его само.

## Куда класть файлы

Самый простой способ, без пересборки программы: папка `art` внутри папки данных.

- Windows: `%APPDATA%\AI World\art\`  (вставьте в проводник, папку `art` создайте сами)
- Портативная версия: `UserData\art\` рядом с программой

Внутри программы: меню → «О программе» → «Данные (миры, настройки)» → «Открыть».

Чтобы картинки стали частью релиза для всех, их кладут в репозиторий в `app/ui/art/` с теми же именами.

| Файл | Где виден | Формат |
|---|---|---|
| `title.jpg` | фон главного экрана (и приглушённый фон остальных) | 16:9, 2K или 4K |
| `slot-1.jpg` … `slot-6.jpg` | обложки сохранений в «Мои миры» (выбор по номеру мира) | 16:10, 1K достаточно |

Формат файла — JPG. Если Nano Banana отдаёт PNG, просто сохраните как JPG (подойдёт любой конвертер, качество 85–90).

## Как генерировать

- Формат и размер задавайте в настройках генератора, а не только текстом. Когда размеры не заданы, модель выбирает пропорции сама по смыслу запроса.
- Промпты ниже на английском: на нём модели обычно рисуют стабильнее. Текста на картинках быть не должно: надписи меню рисует сама программа.
- Сначала сделайте 3–4 варианта `title.jpg` и выберите лучший. Остальное можно делать в том же стиле, добавляя в начало промпта фразу: «Same art direction as the reference image» и прикладывая выбранный `title.jpg` как образец.
- Если результат слишком яркий и «открыточный», допишите: «darker, more muted, less saturated, no glow, no lens flare».

## Настроение (важно)

Это игра про живых людей в живом городе, а не про катастрофу. Картинка должна давать ощущение «тут идёт жизнь»: тёплый свет, зелень, люди, кафе, транспорт. Стиль «Valve» нужен только для качества и аккуратности, мрачность оттуда брать не надо. Слова «Half-Life», «Metro», «dystopian», «gloomy», «fog», «overcast», «abandoned», «Soviet decay» в промптах не используйте: от них получается фильм ужасов.

## 1. `title.jpg`: главный экран (самое важное)

Картинка не привязана к конкретному городу: просто красивый современный город, где идёт жизнь. Слева 35–40% кадра должно быть спокойным, без деталей (небо, размытая листва): туда ложится меню.

```
A beautiful, warm, lived-in establishing shot of a large modern river city at golden hour, no recognisable landmarks. A wide river with sparkling water, a pedestrian bridge, green parks and trees along the embankment, a mix of older mid-rise buildings and modern glass residential towers, a tram on the embankment, small distant people walking and cycling, a few warm lit windows. Rich natural colours, warm sunlight with soft long shadows, clear sky with a few soft clouds fading to peach and pale blue. Realistic high-end video game key art, polished and inviting, the feel of a modern life-simulation game: optimistic, calm, full of life. Composition: the left 35% of the frame is open sky and softly blurred tree foliage with very little detail; the city and the river sit on the right and in the centre. No text, no logos, no watermark. 16:9, 2K.
```

Вариант «весь мир» (подходит к названию игры):

```
The Earth seen from low orbit at the moment of sunset, the thin glowing atmosphere, the night side dotted with warm golden city lights connected by faint threads of roads, a soft blue dawn line on the horizon. Realistic, calm, beautiful, high-end video game key art, not sci-fi, no spaceships. The left 35% of the frame is deep dark space with very little detail. No text, no logos, no watermark. 16:9, 2K.
```

## 2. `slot-1.jpg` … `slot-6.jpg`: обложки сохранений

Одинаковый стиль, разные сцены, ни одной узнаваемой достопримечательности. К каждому добавляйте общую строку:

> Polished realistic video game key art, warm natural light, rich natural colours, lived-in and inviting, people going about everyday life. No text, no logos, no watermark. 16:10, 1K.

1. `slot-1`: `A green courtyard of a residential block on a sunny June morning: blooming lilac, kids on the playground, an elderly couple on a bench, parked small cars, laundry on a balcony.`
2. `slot-2`: `The glass entrance pavilion of a metro station in the morning rush, commuters with coffee and backpacks, bright warm sunlight, trees in the foreground.`
3. `slot-3`: `A busy street market on a sunny Saturday: stalls with fresh vegetables, berries and flowers, friendly vendors, shoppers with bags, warm light.`
4. `slot-4`: `A cozy modern apartment in the evening, a young person at a desk with a laptop and a cup of tea, big window with a golden sunset view over the city, warm lamp light.`
5. `slot-5`: `A river embankment on a warm evening: people jogging, cycling and walking dogs, couples on the grass, the river glowing orange at sunset.`
6. `slot-6`: `A cosy café on a city street in the evening, warm yellow light through big windows, friends laughing at a table, blue hour sky, string lights.`

## 3. Необязательно: иконка программы

Нужна квадратная картинка; я превращу её в `.ico` и вшью в программу.

```
A minimal flat app icon, square, rounded corners: a simplified geometric silhouette of a city skyline with a few apartment blocks, a church dome and a tree, in warm off-white on a dark graphite background, one small orange accent. No gradients, no glow, no text. Clean vector look. 1:1, 1024 px.
```

## Если что-то пошло не так

- Картинка не появилась: проверьте имя файла (`title.jpg`, строго маленькими буквами) и обновите окно меню (F5).
- Картинка мешает читать меню: сделайте левую часть темнее, допишите в промпт «left side very dark and empty» и сгенерируйте заново.
- Чтобы вернуть нарисованный город, просто удалите файл.
