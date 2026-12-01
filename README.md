# SafeTrip Mangystau

<p align="center"><a href="https://safetrip-mangystau.onrender.com"><img src="docs/assets/banner.svg" alt="SafeTrip Mangystau — одна система от SOS до находки. Живое демо: safetrip-mangystau.onrender.com" width="100%"></a></p>

<p align="center">
<a href="https://safetrip-mangystau.onrender.com"><img alt="Живое демо" src="https://img.shields.io/badge/%D0%B6%D0%B8%D0%B2%D0%BE%D0%B5%20%D0%B4%D0%B5%D0%BC%D0%BE-safetrip--mangystau.onrender.com-C42B2B"></a>
<a href="https://github.com/otarernazar-eng/raycast/releases/latest"><img alt="Офлайн-пакет" src="https://img.shields.io/badge/%D0%BE%D1%84%D0%BB%D0%B0%D0%B9%D0%BD--%D0%BF%D0%B0%D0%BA%D0%B5%D1%82-release-0B2540"></a>
<a href="https://github.com/otarernazar-eng/raycast/actions/workflows/docker-offline.yml"><img alt="docker-offline-check" src="https://github.com/otarernazar-eng/raycast/actions/workflows/docker-offline.yml/badge.svg?branch=main"></a>
<a href="https://github.com/otarernazar-eng/raycast/actions/workflows/e2e.yml"><img alt="e2e-platform-check" src="https://github.com/otarernazar-eng/raycast/actions/workflows/e2e.yml/badge.svg?branch=main"></a>
</p>

**Русский** · [English below](#english)

> **Живое демо без установки: https://safetrip-mangystau.onrender.com** · консоль 112: код смены `1120` · 3D: [`/3d/?place=bozzhyra`](https://safetrip-mangystau.onrender.com/3d/?place=bozzhyra)
> Бесплатный хостинг засыпает без посетителей: первая загрузка может занять до минуты. Демо-вызовы SOS вымышленные и помечены как учебные, полёт дрона на хостинге — симуляция. Помощник на хостинге отвечает по базе знаний без локальной модели Gemma (её нет в 512 МБ памяти); полная версия с моделью — офлайн-пакет ниже.

## По-русски: руководство для жюри

**Единая офлайн-платформа безопасности туристов в Мангистау.** Турист планирует маршрут и получает оценку рисков, а при беде отправляет SOS, который работает без сети. Спасатель на пульте 112 принимает вызов и запускает дрон: он ищет человека по описанию и записывает находку в ячейку карты. Эта же сетка и та же находка видны в 3D/VR. Это не четыре отдельных демо, а одна цепочка с одним инцидентом внутри.

AI Hackathon 2026 (Актау, Mangystau Hub) · трек **SafeTrip Mangystau** · официальная сдача: слой [`safetrip_app/`](safetrip_app/) · манифест: [`SUBMISSION.md`](SUBMISSION.md)

**Локальный ИИ на устройстве, без интернета.** Помощник: квантованная `Gemma-3-270M` (Q4 ONNX, 308 МБ, CPU через onnxruntime, ответ ≈ 1,2 с, замер в [`SUBMISSION.md`](safetrip_app/SUBMISSION.md)) поверх гибридного поиска BM25 + TF-IDF. Дрон: `YOLO11n` ищет человека на кадре прямо на ноутбуке. Километры, минуты и факты считает не модель, а граф дорог и база знаний, и у каждого есть ссылка на источник. Модель лежит в офлайн-пакете; в облачном демо её нет только потому, что бесплатный хостинг даёт 512 МБ памяти. Все сторонние компоненты, данные и ИИ-инструменты: [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md).

### Одна система, четыре звена

| Звено | Что делает | Что получает и отдаёт |
|---|---|---|
| **Телефон туриста** | Маршрут, 12 факторов риска, помощник, SOS с геолокацией (в очередь, если нет сети) | отдаёт `uid` вызова; видит путь своего вызова: принят → экипаж → дрон ищет → найден → закрыт |
| **Пульт 112** | Карточки инцидентов (5 статусов), план облёта из 16 / 44 / 172 / 716 ячеек, проекторный режим `?display=wall` | меняет статус инцидента, запускает миссию; «Спасён» закрывает инцидент и останавливает дрон |
| **Дрон ESP32-CAM** | Ищет человека по описанию (YOLO11n + проверка описания), пишет находку в `alerts.json` с номером ячейки | находка попадает в пульт и в 3D |
| **3D / VR** | Рельеф Мангистау (three.js, WebXR) | те же ячейки с сервера, отметки пилота и находка онлайн, строка в VR-табло |

Честность важнее эффекта: позиция по ячейке подписана «оценка», а не «координата». «Осмотрено» не значит «найдено». Находка по цвету без интернета остаётся кандидатом, и подтверждает её спасатель на месте.

### Посмотреть за 1 минуту, ничего не устанавливая

Всё работает на живом сайте: **https://safetrip-mangystau.onrender.com** (если сайт спал, первая загрузка до минуты).

| Что | Ссылка |
|---|---|
| Приложение туриста: маршрут, риски, помощник, SOS, «Погода сейчас» | https://safetrip-mangystau.onrender.com/ |
| Пульт 112 (код смены `1120`) | https://safetrip-mangystau.onrender.com/?role=rescuer |
| Пульт на проектор | https://safetrip-mangystau.onrender.com/?display=wall&role=rescuer |
| 3D-макет Бозжыры | https://safetrip-mangystau.onrender.com/3d/?place=bozzhyra |
| VR: откройте в браузере Meta Quest 3 и нажмите ENTER VR | https://safetrip-mangystau.onrender.com/3d/?place=bozzhyra |

Сквозной сценарий «SOS → пульт → облёт дрона → находка» прямо на живом сайте (нужен только Python):

```bash
git clone https://github.com/otarernazar-eng/raycast.git
python raycast/scripts/demo_story.py --base https://safetrip-mangystau.onrender.com
```

На сайте полёт дрона — симуляция, а модель Gemma не помещается в бесплатный хостинг. Полная версия с локальным ИИ — офлайн-пакет или запуск ниже.

### Запуск за 3 минуты

Нужен только Python 3.11+.

```bash
git clone https://github.com/otarernazar-eng/raycast.git
cd raycast/safetrip_app
pip install -r requirements.txt
SAFETRIP_DEMO=1 python main.py            # Windows PowerShell: $env:SAFETRIP_DEMO="1"; python main.py
```

Откройте http://127.0.0.1:8000. Вход спасателя в демо-режиме: код смены `1120`. Чтобы включить локальную модель Gemma (308 МБ, не лежит в git): `python tools/download_slm.py`. Без неё помощник отвечает по базе знаний, и всё работает офлайн.

### Прогон для жюри (≈ 1,5 минуты)

1. Откройте на проекторе пульт: `http://127.0.0.1:8000/?display=wall&role=rescuer`.
2. Откройте на телефоне туриста: `http://127.0.0.1:8000/`.
3. В третьем окне запустите сквозной сценарий:

```bash
python scripts/demo_story.py
```

Он отправит SOS, назначит экипаж, запустит миссию дрона, закрасит ячейки по одной и запишет находку. Те же события видны на телефоне, на пульте и по кнопке «Облёт в 3D / VR» в карточке миссии. **Это симуляция полёта**, она так и подписана в самом скрипте (`provider = DEMO-симуляция`); контракты API и файлов те же, что у настоящего вылета.

### 3D / VR: данные рельефа

3D-сцене нужны открытые данные региона (рельеф, снимки Sentinel-2, дороги OSM, 30–80 МБ). В git их нет, скачайте один раз с интернетом:

```bash
cd safetrip_app/static/3d
python tools/fetch_region.py --only bozzhyra tuzbair sherkala
```

Без них страница честно пишет «Нет данных региона», а плашка связи с пультом всё равно работает.

### Что можно проверить

| Утверждение | Как проверить | Статус |
|---|---|---|
| CLI `assess` и `ask` работают без сети и дают те же байты | Docker `--network none`, побайтовое сравнение с эталоном (`cmp -s`) | проверяется в CI на каждом коммите |
| Сквозной контракт: вход → SOS → инцидент → миссия → ячейки → находка → пульт | `python scripts/e2e_platform.py` (7 шагов, без сети) | CI, 7/7 |
| Официальный слой | `cd safetrip_app && python -m unittest discover -s tests` | 113 тестов, 1 пропускается без Node |
| Корневой слой / модуль дрона | `python -m pytest -q` / `cd esp32_cam_usb && python -m pytest -q tests` | 11 / 45 |
| Время ответа `ask` на CPU | `python tools/evaluate.py` | без модели: среднее 39 мс, P95 66 мс (N=96); с Gemma-3-270M Q4: среднее 1,2 с (N=11) |

Выборка `val` сгенерирована для самопроверки и не является скрытым тестом жюри.

### Чего мы не измеряли

- **FPS на шлеме Meta Quest 3** — не измерено (шлем не подключался по ADB).
- **Точность и задержка ESP32-CAM в полёте на 5 / 10 / 15 м** — не измерено; профиль камеры в расчёте ячеек это допущение, не полевая цифра.
- **Захват камеры DJI через `scrcpy`** — не измерено.
- **Казахский текст** — машинный перевод, нужна проверка носителем.
- На дроне нет собственного GPS: положение находки — ячейка сетки облёта, а не координата.

### Устройство репозитория

| Папка | Что внутри |
|---|---|
| [`safetrip_app/`](safetrip_app/) | приложение: туристы, пульт 112, SOS, дрон, 3D/VR, локальная модель |
| `esp32_cam_usb/` | модуль камеры дрона (YOLO11n), прошивка ESP32-CAM |
| `models/` | 3D-печатные крепления DJI Mini 2 + ESP32-CAM |
| корень (`safetrip/`, `data/`, `Dockerfile`, `tests/`) | эталонный CLI `safetrip assess/ask/serve` для проверки офлайн в Docker |
| `scripts/` | `e2e_platform.py` (контракт), `demo_story.py` (сквозной прогон) |
| `reports/`, `tasks/` | отчёты по проверкам и очередь задач |

Подробности для разработчиков (слои данных, CLI, модуль камеры): [`docs/DEVELOPERS.md`](docs/DEVELOPERS.md).

---

## English

**An offline-first safety platform for tourists in Mangystau, Kazakhstan.** A tourist plans a route and gets a risk assessment; in trouble they send an SOS that works without a network. A rescuer at the 112 console takes the call and launches a drone that searches for the person by description and logs the find to a map cell. The same grid and the same find appear in 3D/VR. It is not four separate demos but one chain carrying one incident.

AI Hackathon 2026 (Aktau, Mangystau Hub) · track **SafeTrip Mangystau** · official submission: [`safetrip_app/`](safetrip_app/) · manifest: [`SUBMISSION.md`](SUBMISSION.md)

> **Live demo, nothing to install: https://safetrip-mangystau.onrender.com** · 112 console shift code `1120` · 3D: [`/3d/?place=bozzhyra`](https://safetrip-mangystau.onrender.com/3d/?place=bozzhyra)
> Free hosting sleeps when idle, so the first load can take up to a minute. Demo SOS calls are fictional and marked as drills; the drone flight on the hosted site is simulated. The hosted assistant answers from the knowledge base without the local Gemma model (it does not fit in 512 MB); the full version with the model is the offline package.

**On-device AI, no internet.** Assistant: quantized `Gemma-3-270M` (Q4 ONNX, 308 MB, CPU via onnxruntime, ≈ 1.2 s per answer, measured in [`SUBMISSION.md`](safetrip_app/SUBMISSION.md)) on top of hybrid BM25 + TF-IDF retrieval. Drone: `YOLO11n` finds a person in the frame right on the laptop. Kilometres, minutes and facts come from the road graph and the knowledge base, not from the model, and each one is cited. The model ships in the offline package; the cloud demo lacks it only because free hosting gives 512 MB of memory. All third-party components, data and AI tools: [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md).

### One system, four links

| Link | What it does | What it takes and gives |
|---|---|---|
| **Tourist phone** | Route, 12 risk factors, assistant, SOS with location (queued if offline) | sends the call `uid`; shows the call's path: received → crew → drone searching → found → closed |
| **112 console** | Incident cards (5 statuses), sweep plan of 16 / 44 / 172 / 716 cells, projector mode `?display=wall` | changes incident status, starts a mission; "Rescued" closes the incident and stops the drone |
| **ESP32-CAM drone** | Searches for a person by description (YOLO11n + description check), writes the find with its cell id to `alerts.json` | the find reaches the console and 3D |
| **3D / VR** | Mangystau terrain (three.js, WebXR) | the same server cells, pilot marks and the find live, plus a line on the VR panel |

Honesty over spectacle: a cell position is labelled an estimate, not a coordinate. "Checked" does not mean "found". An offline colour match stays a candidate until a rescuer confirms it on site.

### See it in 1 minute, nothing to install

Everything runs on the live site: **https://safetrip-mangystau.onrender.com** (if it was asleep, the first load takes up to a minute).

| What | Link |
|---|---|
| Tourist app: route, risks, assistant, SOS, "Weather now" | https://safetrip-mangystau.onrender.com/ |
| 112 console (shift code `1120`) | https://safetrip-mangystau.onrender.com/?role=rescuer |
| Console for a projector | https://safetrip-mangystau.onrender.com/?display=wall&role=rescuer |
| 3D model of Bozzhyra | https://safetrip-mangystau.onrender.com/3d/?place=bozzhyra |
| VR: open in the Meta Quest 3 browser and press ENTER VR | https://safetrip-mangystau.onrender.com/3d/?place=bozzhyra |

End-to-end "SOS → console → drone sweep → find" right on the live site (Python only):

```bash
git clone https://github.com/otarernazar-eng/raycast.git
python raycast/scripts/demo_story.py --base https://safetrip-mangystau.onrender.com
```

On the site the drone flight is simulated and the Gemma model does not fit free hosting. The full version with on-device AI is the offline package or the local run below.

### Run it in 3 minutes

Python 3.11+ is the only requirement.

```bash
git clone https://github.com/otarernazar-eng/raycast.git
cd raycast/safetrip_app
pip install -r requirements.txt
SAFETRIP_DEMO=1 python main.py            # Windows PowerShell: $env:SAFETRIP_DEMO="1"; python main.py
```

Open http://127.0.0.1:8000. Demo rescuer sign-in: shift code `1120`. To enable the local Gemma model (308 MB, not in git): `python tools/download_slm.py`. Without it the assistant answers from the knowledge base and everything runs offline.

### Jury walk-through (≈ 1.5 minutes)

1. Open the console on the projector: `http://127.0.0.1:8000/?display=wall&role=rescuer`.
2. Open the tourist app on a phone: `http://127.0.0.1:8000/`.
3. In a third window run the end-to-end scenario:

```bash
python scripts/demo_story.py
```

It sends an SOS, assigns a crew, starts a drone mission, fills cells one by one and writes a find. The same events show on the phone, on the console, and via the "Sweep in 3D / VR" button on the mission card. **This is a flight simulation**, labelled as such in the script itself (`provider = DEMO-симуляция`); the API and file contracts are the same as on a real flight.

### 3D / VR: terrain data

The 3D scene needs open regional data (terrain, Sentinel-2 imagery, OSM roads, 30–80 MB). It is not in git; download it once while online:

```bash
cd safetrip_app/static/3d
python tools/fetch_region.py --only bozzhyra tuzbair sherkala
```

Without it the page honestly says "No region data", while the console link badge still works.

### What you can verify

| Claim | How to check | Status |
|---|---|---|
| CLI `assess` and `ask` run offline and produce identical bytes | Docker `--network none`, byte-for-byte compare with the reference (`cmp -s`) | checked in CI on every commit |
| End-to-end contract: sign-in → SOS → incident → mission → cells → find → console | `python scripts/e2e_platform.py` (7 steps, no network) | CI, 7/7 |
| Official layer | `cd safetrip_app && python -m unittest discover -s tests` | 113 tests, 1 skipped without Node |
| Root layer / drone module | `python -m pytest -q` / `cd esp32_cam_usb && python -m pytest -q tests` | 11 / 45 |
| `ask` latency on CPU | `python tools/evaluate.py` | no model: mean 39 ms, P95 66 ms (N=96); with Gemma-3-270M Q4: mean 1.2 s (N=11) |

The `val` set was generated for self-checking; it is not the jury's hidden test.

### What we did not measure

- **FPS on a Meta Quest 3 headset** — not measured (headset was not connected over ADB).
- **ESP32-CAM accuracy and latency in flight at 5 / 10 / 15 m** — not measured; the camera profile in the cell planner is an assumption, not a field figure.
- **DJI camera capture via `scrcpy`** — not measured.
- **Kazakh text** — machine translation, needs a native-speaker check.
- The drone has no onboard GPS: a find's position is a sweep-grid cell, not a coordinate.

### Repository map

| Folder | Contents |
|---|---|
| [`safetrip_app/`](safetrip_app/) | the app: tourists, 112 console, SOS, drone, 3D/VR, local model |
| `esp32_cam_usb/` | drone camera module (YOLO11n), ESP32-CAM firmware |
| `models/` | 3D-printed DJI Mini 2 + ESP32-CAM mounts |
| root (`safetrip/`, `data/`, `Dockerfile`, `tests/`) | reference CLI `safetrip assess/ask/serve` for the offline Docker check |
| `scripts/` | `e2e_platform.py` (contract), `demo_story.py` (end-to-end run) |
| `reports/`, `tasks/` | verification reports and the task queue |

Developer details (data layers, CLI, camera module): [`docs/DEVELOPERS.md`](docs/DEVELOPERS.md).
