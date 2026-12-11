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

## 1. `title.jpg`: главный экран (самое важное)

Слева 40% кадра должно быть спокойным и тёмным: туда ложится меню.

```
A cinematic wide establishing shot of Kyiv, Ukraine at dusk in winter, 2019. Soviet-era prefabricated nine-storey apartment blocks in the foreground and midground, slightly weathered concrete panels, a few warm yellow lit windows, rooftop antennas. In the far distance, the lattice Kyiv TV tower with a tiny red aircraft light, and the Dnipro river valley under an overcast blue-grey sky with low fog. Realistic matte painting, like the loading screen art of a high-budget AAA game, in the spirit of Half-Life 2 and Metro. Muted desaturated palette: slate blue, graphite, concrete grey, with only small warm orange window accents. Soft diffuse light, subtle film grain, slight atmospheric haze. Composition: the left 40% of the frame is a calm, dark, low-detail area (deep shadow, fog), the detail and the tower sit on the right side. No people, no text, no logos, no watermark. 16:9, 2K.
```

Вариант с утром (если захотите сменить настроение):

```
Same scene and art direction, but early winter morning: cold pale blue light, thin mist between the buildings, a few windows glowing warm, breath-of-city atmosphere, very muted colours. 16:9, 2K.
```

## 2. `slot-1.jpg` … `slot-6.jpg`: обложки сохранений

Одинаковый стиль, разные сцены. К каждому добавляйте общую строку:

> Realistic matte painting, muted desaturated palette with a single warm accent, overcast soft light, subtle film grain, AAA game concept art. No people close to the camera, no text, no watermark. 16:10, 1K.

1. `slot-1`: `A quiet Kyiv courtyard between Soviet apartment blocks on a grey winter morning, parked cars, bare trees, a playground, warm light in a few windows.`
2. `slot-2`: `The entrance of a Kyiv metro station in the evening, a long escalator-lit glass pavilion, wet pavement, a few silhouettes of commuters far away.`
3. `slot-3`: `A busy Kyiv street market in late afternoon, stalls with vegetables and winter clothes, steam from food stalls, blurred crowd, apartment blocks behind.`
4. `slot-4`: `View from a high-floor apartment window over the left bank of Kyiv at blue hour, city lights beginning to turn on, the Dnipro river and a bridge in the distance.`
5. `slot-5`: `The Dnipro embankment in Kyiv at sunset, cold orange sky over frozen river edges, a lone bench, distant bridge, golden light reflecting on ice.`
6. `slot-6`: `A snowy Kyiv street at night, trams and trolleybus wires overhead, yellow street lamps, snow falling, a lit corner shop window.`

## 3. Необязательно: иконка программы

Нужна квадратная картинка; я превращу её в `.ico` и вшью в программу.

```
A minimal flat app icon, square, rounded corners: a simplified geometric silhouette of a city skyline with a tall lattice TV tower, in off-white on a dark graphite background, one small orange square accent. No gradients, no glow, no text. Clean vector look. 1:1, 1024 px.
```

## Если что-то пошло не так

- Картинка не появилась: проверьте имя файла (`title.jpg`, строго маленькими буквами) и обновите окно меню (F5).
- Картинка мешает читать меню: сделайте левую часть темнее, допишите в промпт «left side very dark and empty» и сгенерируйте заново.
- Чтобы вернуть нарисованный город, просто удалите файл.
