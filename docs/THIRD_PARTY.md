# Сторонние компоненты, данные и ИИ-инструменты (п. 5.4.5 ТЗ)

Third-party components, data and AI tools used by SafeTrip Mangystau.

## Модели, которые работают в продукте (на устройстве, без интернета)

| Компонент | Где используется | Лицензия / условия |
|---|---|---|
| `onnx-community/gemma-3-270m-it-ONNX`, квантование Q4 (Google Gemma 3 270M) | помощник туриста: короткая подсказка к готовому ответу (`safetrip/slm.py`) | Gemma Terms of Use |
| Ultralytics `YOLO11n` | дрон: поиск человека на кадре (`esp32_cam_usb/person_finder.py`) | AGPL-3.0 |

Факты, километры и минуты в ответах помощника дают не модели, а граф дорог и база знаний: гибридный поиск BM25 + TF-IDF (`safetrip/hybrid.py`, `safetrip/qa.py`), каждая цифра со ссылкой на источник.

## Библиотеки

| Компонент | Где | Лицензия |
|---|---|---|
| FastAPI, Uvicorn, Pydantic | веб-приложение и API | MIT / BSD-3-Clause / MIT |
| Requests | загрузка данных и погоды | Apache-2.0 |
| ONNX Runtime | запуск Gemma на CPU | MIT |
| Hugging Face Tokenizers | токенизатор Gemma | Apache-2.0 |
| NumPy, Pillow | расчёты, изображения | BSD-3-Clause / MIT-CMU (HPND) |
| psycopg2-binary (необязательно) | синхронизация с Neon Postgres | LGPL-3.0 |
| OpenCV, pyserial, mss, python-dotenv | дрон: кадры ESP32-CAM / экрана, связь по USB | Apache-2.0 / BSD-3-Clause / MIT / BSD-3-Clause |
| three.js (OrbitControls, VRButton) | 3D/VR-макет, WebXR | MIT |
| Leaflet | карты в приложении туриста и на пульте 112 | BSD-2-Clause |
| шрифт Golos Text | интерфейс 3D | SIL OFL 1.1 |
| cloudflared | `vr.py`: https-туннель для Quest | Apache-2.0 |

## Данные

| Источник | Что взято | Лицензия / условия |
|---|---|---|
| OpenStreetMap | дороги, обрывы, солончаки, постройки, вышки связи, часть мест | ODbL 1.0 |
| AWS Terrain Tiles (Tilezen Joerd: SRTM, GMTED2010 — USGS; ETOPO1 — NOAA) | рельеф 3D | открытые данные, с указанием источника |
| Sentinel-2 cloudless 2020, EOX IT Services (modified Copernicus Sentinel data) | спутниковая подложка 3D | CC BY-NC-SA 4.0 |
| Esri World Imagery | чёткие снимки вблизи, **только локально** (`fetch_hires.py`); в репозиторий, пакет и облачное демо не входят | условия Esri |
| Open-Meteo | кнопка «Погода сейчас» (прогноз, не замер) | CC BY 4.0 |
| Управление туризма Мангистауской области; историко-культурный заповедник-музей Мангистау; ДЧС Мангистауской области | описания мест, правила посещения, официальные контакты (`data/kb/places.jsonl`, у каждой записи поле `source` и дата) | публичные сведения |

## ИИ-инструменты, которыми пользовалась команда при разработке

| Инструмент | Для чего |
|---|---|
| Claude (Anthropic): Claude Code и Claude Pro | код, тесты, документация, ревью, координация задач |
| Gemini в Google Antigravity | код и проверки на втором ноутбуке |
| [уточнить инструмент] | машинный перевод текстов базы знаний на казахский и английский (такие записи помечены `translated: true`) |

Все решения, данные и итоговый код проверены командой; тексты на казахском, переведённые машинно, помечены в базе знаний и требуют проверки носителем.
