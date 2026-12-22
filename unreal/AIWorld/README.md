# AI World - клиент для Unreal Engine 5 (скелет)

> **ВНИМАНИЕ: код НЕ компилировался и НЕ запускался.** Он написан «вслепую» по публичному
> API UE5 в Linux-контейнере без движка. Ожидайте мелкие ошибки компиляции (см. список
> «Что не проверено» ниже) — их нужно поправить на месте.

Клиент подключается к Rust-серверу AI World (`127.0.0.1:8787`), забирает снапшот мира,
создаёт по одному актору на жителя, расставляет их по районам Киева, показывает мысли
жителей над головой и отображает простой HUD с датой.

## Требования

- Unreal Engine **5.4+** (в `.uproject` указано `"EngineAssociation": "5.4"`;
  `Target.cs` написаны с `BuildSettingsVersion.V4` / `Unreal5_3`, чтобы собираться и на 5.3-5.5).
- Visual Studio 2022 с рабочей нагрузкой **«Game development with C++»** (Windows 10/11 SDK,
  MSVC v143, .NET 6+ targeting pack).
- Запущенный сервер AI World (`cargo run -p server` или как у вас принято) на порту 8787.

## Запуск

1. Сменить версию движка (если не 5.4): ПКМ по `AIWorld.uproject` -> **Switch Unreal Engine version...**
   или вручную отредактировать `"EngineAssociation"` в `AIWorld.uproject` (JSON не допускает
   комментариев, поэтому подсказка здесь). Для установки из Epic Launcher это строка вида `"5.5"`.
2. ПКМ по `AIWorld.uproject` -> **Generate Visual Studio project files** (появится `AIWorld.sln`).
3. Открыть `AIWorld.sln`, конфигурация **Development Editor**, платформа **Win64**,
   стартовый проект `AIWorld` -> Build (Ctrl+B).
4. Запустить редактор (F5 или двойной клик по `.uproject`). Создать/открыть любой уровень
   (File -> New Level -> Empty/Basic). Game Mode по умолчанию задан в `Config/DefaultEngine.ini`
   (`AIWorldGameMode`): он ставит SpectatorPawn, `AAIWorldHUD` и сам спавнит `AAIWorldDirector`
   (если вы не положили его в уровень вручную).
5. Нажать **Play**. Камера переносится над Киевом; WASD + мышь (ПКМ) - полёт.
   Клавиши: **1** = +1 день, **2** = +1 неделя, **3** = +1 месяц, **R** = обновить снапшот.

## Как указать сервер

Приоритет: аргумент командной строки `-AIWorldServer=http://host:port` >
`Config/DefaultGame.ini`, секция `[AIWorld] ServerUrl=http://127.0.0.1:8787` > значение по умолчанию.
WebSocket-адрес выводится автоматически (`http` -> `ws`, плюс `/ws`).
Из Blueprint/C++: `UAIWorldSubsystem::SetServerUrl(...)`.

## Состав

| Файл | Назначение |
|---|---|
| `AIWorldTypes.h` | `FAIWorldResident`, `FAIWorldEvent` (USTRUCT) |
| `AIWorldSubsystem.*` | `UGameInstanceSubsystem`: HTTP (`/api/world`, `/api/events`, `POST /api/run`), WebSocket `/ws`, `TMap` жителей, делегаты `OnWorldState`, `OnEvents`, `OnResidentThought`, `OnRunState` |
| `AIWorldResidentActor.*` | капсула + цилиндр, `UTextRenderComponent` (имя/профессия и «пузырь» мысли), цвет по настроению через `UMaterialInstanceDynamic` |
| `AIWorldDirector.*` | спавн актора на жителя, 10 якорей районов (`TMap<FName,FVector>`, 1 км = 1000 uu, +X север, +Y восток; левый берег восточнее Днепра), перемещение при смене района, пузыри из событий |
| `AIWorldHUD.*` | отладочный HUD (Canvas, без UMG), опрос клавиш 1/2/3/R |
| `AIWorldGameMode.*` | Game Mode по умолчанию |

Мысли берутся из событий `reflected` (`payload.thought`), действия - из `action_resolved`
(`payload.intent` + `note` первого действия). Сетевые события при старте синхронизируются
«тихо» (без пузырей), чтобы не показывать всю историю.

## Известные ограничения

- Модели - заглушки (цилиндр); ни анимаций, ни навигации, жители скользят по прямой.
- Земля - плоскость 40x40 км без карты. Реки и границы районов нет.
- Шкала `body.*` неизвестна: код считает, что значения в 0..1, значения > 1.5 делит на 100,
  отрицательные трактует как -1..1.
- Цвет задаётся параметрами `Color` / `BaseColor` материала. Если у `BasicShapeMaterial`
  параметр называется иначе, цвет не изменится - задайте `BaseMaterial` у `AAIWorldResidentActor`
  (материал с вектор-параметром `Color`).
- Нет обработки больших объёмов (сотни/тысячи жителей): каждый `state` перечитывает весь снапшот.
- Id жителей/subject могут быть числом или строкой - код приводит к строке.
- Нет авторизации и TLS-проверок (локальный сервер).
- Ввод 1/2/3 опрашивается в `AHUD::DrawHUD()`; при кастомном HUD/Game Mode клавиши перестанут работать.

## Что НЕ проверено

- Компиляция вообще (включая `Build.cs`, `Target.cs`, `UCLASS/UFUNCTION`, сигнатуры делегатов).
- Что `ASpectatorPawn` реагирует на WASD при Enhanced Input по умолчанию в вашей версии.
- Подключение WebSocket (`WebSockets` модуль, вызов делегатов из игрового потока - добавлен `AsyncTask`
  на всякий случай), формат сообщений `/ws` (код реагирует только на `type`: `hello`, `run_started`,
  `events`, `state`, `run_finished`, а сами данные перечитывает по HTTP).
- Реальные формат и шкалы ответов сервера; семантику `last_seq` (предполагается «последний seq на сервере»).
- Что `GetTypeHash`/`FRandomStream` раскладывают жителей без пересечений, видимость текста с высоты камеры.
- Работу с UE 5.3 и 5.5+ (на них возможны предупреждения/ошибки об устаревших API).
- Цвет через `Color`/`BaseColor`, наличие `/Engine/BasicShapes/*` (должны быть в любом проекте).

## Cesium for Unreal (на будущее, только заметка)

Cesium даст реальную карту/рельеф Киева: установить плагин **Cesium for Unreal** из Fab/Marketplace,
создать Cesium ion-аккаунт, добавить в уровень `Cesium World Terrain` и `CesiumGeoreference` (origin
50.4501 N, 30.5234 E). Тогда вместо `DistrictAnchors` в uu использовать широту/долготу центров
районов и преобразовывать через `ACesiumGeoreference::TransformLongitudeLatitudeHeightToUnreal(...)`;
`Ground` в `AAIWorldDirector` отключить, а в `AIWorld.Build.cs` добавить зависимость `CesiumRuntime`.
