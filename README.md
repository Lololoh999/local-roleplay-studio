# Local Roleplay Studio

Локальное веб-приложение для ролевого чата в стиле Character.ai с постоянными
персонажами, сессиями, историей сообщений и асинхронной генерацией изображений
по команде `/photo` или скрытому тегу `[SCENE]`. Всё работает на локальном
компьютере: FastAPI оркестрирует KoboldCpp, BooruNL и ComfyUI, а данные
хранятся в SQLite и локальных файлах.

Текущая версия приложения: `0.9.1`.

## Содержание

1. [Обзор](#1-обзор)
2. [Архитектура и поток данных](#2-архитектура-и-поток-данных)
3. [Размещение движков и hardware.py](#3-размещение-движков-и-hardwarepy)
4. [Модели, порты и endpoints](#4-модели-порты-и-endpoints)
5. [Структура проекта](#5-структура-проекта)
6. [Установка и запуск](#6-установка-и-запуск)
7. [Переменные окружения](#7-переменные-окружения)
8. [SQLite-база данных](#8-sqlite-база-данных)
9. [REST API](#9-rest-api)
10. [WebSocket `/ws/chat`](#10-websocket-wschat)
11. [Использование](#11-использование)
12. [Ограничения текущей реализации](#12-ограничения-текущей-реализации)
13. [Безопасность и допустимое использование](#13-безопасность-и-допустимое-использование)
14. [Менеджер моделей и движков](#14-менеджер-моделей-и-движков)
15. [Быстрый старт для пользователя](#15-быстрый-старт-для-пользователя)
16. [Сборка Windows-лаунчера](#16-сборка-windows-лаунчера)

## 1. Обзор

Что уже реализовано:

- Тёмный одностраничный веб-интерфейс; подписи элементов управления —
  английские.
- Левая панель со списком персонажей, аватарами и описаниями.
- Модальное окно `Create Character`: имя, описание, начальная сцена, загрузка
  аватара.
- Редактирование и удаление персонажей из сайдбара (с каскадным удалением
  сессий и сообщений).
- Персистентные персонажи, чаты и сообщения в SQLite.
- Долговременная память сессии: периодическое фоновое резюме на русском языке,
  которое подмешивается в RP-промпт и не раздувает историю чата.
- Основной RP-чат через `WebSocket` и KoboldCpp на порту `5001`.
- Фоновая генерация изображений: перевод на английский через ту же 4B-модель,
  разметка через BooruNL на порту `5002`, рендер через ComfyUI на порту `8188`.
- Галерея сцен в правой панели с восстановлением изображений из истории
  сообщений.
- Inline-изображения в пузыре соответствующего assistant-сообщения и
  inline-skeleton во время рендера.
- Автоматическое восстановление активного персонажа/сессии через
  `localStorage` и переподключение `WebSocket`.

Основной RP-диалог не проходит через переводчик и не изменяется цепочкой
генерации изображений. Целевой язык ролевых сцен — русский; 4B RP-модель
отвечает обычными абзацами, без потоковой передачи токенов.

## 2. Архитектура и поток данных

```text
Browser (static/index.html + app.js)
  │
  ├── REST /api/*, /health ───────────────► FastAPI (main.py, порт 8000)
  │                                              │
  └── WebSocket /ws/chat?session_id=N ──────────┤
                                                 ├── SQLite (data/roleplay.db)
                                                 ├── KoboldCpp (5001)
                                                 │     /api/v1/generate
                                                 │     ├── RP-ответы на русском
                                                 │     └── stateless RU→EN перевод
                                                 ├── BooruNL (5002)
                                                 │     /completion
                                                 │     └── fallback /v1/completions
                                                 ├── ComfyUI (8188)
                                                 │     /prompt + /history/{id}
                                                 │     └── Anima Turbo
                                                 └── /images (ComfyUI output)
```

### 2.1 RP-чат

1. Пользователь отправляет `{"type":"chat","message":"..."}` по `WebSocket`
   `/ws/chat`.
2. Сервер проверяет JSON, длину сообщения (по умолчанию до `8000` символов),
   сохраняет сообщение пользователя в таблицу `messages`.
3. Отправляется событие `{"type":"status","status":"generating"}`.
4. Собирается промпт `_build_character_prompt`:
   - системная часть: имя персонажа, `description`, `initial_scenario`;
   - при наличии сохранённой памяти — блок `[Long-term memory: ...]`
     сразу после системной части;
   - последние `LRS_HISTORY_TURNS` пар сообщений (по умолчанию 10 пар);
   - текущее сообщение пользователя и финальная строка `Assistant:`.
   Общий размер ограничен `LRS_MAX_PROMPT_CHARS` (по умолчанию `12000`
   символов). Системная часть обрезается, если не помещается.
5. `KoboldClient` отправляет `POST /api/v1/generate` в KoboldCpp на порту
   `5001`. Используются значения `kobold_api.py`:
   `max_length=512` (можно изменить через `KOBOLD_MAX_LENGTH`),
   `max_context_length=4096`, `temperature=0.8`, `top_p=0.9`, `top_k=40`,
   `rep_pen=1.08`. Stop-последовательности — границы реплик
   (`\nUser:`, `\nYou:`, `\nAssistant:` и т. п.), а не одиночный перевод
   строки, поэтому многоабзацные ответы не обрезаются.
6. Ответ сохраняется как сообщение `assistant`; из него удаляется служебный
   `[SCENE]`, после чего он отправляется событием `chat`.
7. Если текущее сообщение пользователя содержит `/photo` или в ответе модели
   был `[SCENE]`, запускается фоновая задача генерации сцены. `[SCENE]` не
   попадает в видимый текст сообщения и в базу.
8. Основной `WebSocket`-цикл не блокируется задачей рендера: можно продолжать
   переписку, пока изображение генерируется.
9. После сохранения ответа assistant и отправки события `chat` сервер считает
   сообщения сессии. Если их количество кратно `LRS_SUMMARY_EVERY_MESSAGES`
   (по умолчанию 8), запускается фоновая задача обновления долговременной
   памяти через тот же 4B-сервер KoboldCpp. Подробнее — в разделе 2.5.

Если KoboldCpp недоступен или вернул ошибку, клиент получает событие `error`
с кодом; сообщение пользователя уже сохранено, ответ assistant не создаётся.
Если ответ пустой, отправляется ошибка с кодом `kobold_bad_response`.

### 2.2 Фоновая цепочка изображения

После срабатывания триггера в фоне выполняется:

```text
текущее сообщение пользователя + описание персонажа
  → stateless RU→EN перевод через KoboldCpp (4B)
  → английское описание сцены
  → BooruNL raw completion
  → очищенные Danbooru-теги (до 25)
  → BASE_IMAGE_PROMPT + теги
  → ComfyUI → файл в output-каталоге → URL /images/... → messages.image_url
```

Перевод использует тот же 4B RP-сервер и `POST /api/v1/generate`, но это
отдельный stateless-запрос с другими параметрами:

```text
max_length = 100
temperature = 0.2
stop_sequence = ["\n", "###"]
```

Промпт перевода:

```text
Translate this roleplay scene into a short English visual description for an anime image generator. Output ONLY the English phrase, no explanations.
Character: {character_description}
Action: {current_action}
English scene:
```

`/photo` вырезается из `current_action` перед переводом. Промпт и ответ перевода
**не** добавляются в RP-историю, SQLite или `WebSocket`-поток. Сырой ответ
перевода и английское описание сцены пишутся в лог приложения. Если перевод
пустой или завершился ошибкой, BooruNL не вызывается и используется
fallback-промпт.

BooruNL вызывается через `BooruNLClient.generate_tags()`:

```text
POST http://127.0.0.1:5002/completion
fallback: POST http://127.0.0.1:5002/v1/completions
```

Запрос:

```json
{
  "prompt": "### Input: Tag this prompt: {english_scene_text} ### Tags:",
  "max_tokens": 128,
  "temperature": 0.05,
  "repeat_penalty": 1.3,
  "echo": false,
  "stop": ["\n", "###"]
}
```

Клиент сначала пробует native endpoint `/completion`, а при HTTP-ошибке,
некорректном ответе или пустом тексте — `/v1/completions`. Возвращённый текст
логируется до очистки. Очистка:

- нижний регистр;
- удаление разметки, `<think>`-блоков и служебных маркеров;
- разбиение по запятым/строкам и удаление пустых элементов;
- удаление дубликатов и разговорных вставок;
- только допустимые Danbooru-подобные теги, максимум **25**;
- ограничение тега 80 символами и 6 словами;
- при отсутствии валидных тегов — запасное извлечение осмысленных слов из
  прозы (с игнорированием стоп-слов).

[BooruNLClient](tagger_api.py) предоставляет `BooruNLClient.generate_tags()`;
[qwen_api.py](qwen_api.py) — только совместимый псевдоним для старых импортов,
а не отдельный Qwen-теггер.

После успешной очистки:

- если теги непустые и `WebSocket` ещё жив, отправляется `tags_ready` с полем
  `tags`;
- если `WebSocket` ещё жив, отправляется `image_generating` с `message_id` и
  `connection_id`;
- `BASE_IMAGE_PROMPT` (по умолчанию
  `masterpiece, best quality, anime style, highly detailed`) объединяется с
  тегами через запятую;
- вызывается `ComfyClient.generate_image(prompt)`.

ComfyUI получает запрос `POST /prompt` с копией workflow, в которой заменяется
`inputs.text` у узла положительного промпта (`COMFY_PROMPT_NODE_ID`, по
умолчанию `6`), после чего клиент опрашивает `GET /history/{prompt_id}` до
появления output-изображения. `ComfyClient` через `image_web_url()` нормализует
пару `filename`/`subfolder` в URL `/images/<subfolder>/<filename>` (или
`/images/<filename>`) и не возвращает `file:///...` или абсолютные локальные
пути. `main.py` повторно проверяет ссылку перед сохранением в
`messages.image_url` того assistant-сообщения, которое вызвало сцену. Событие
`image_ready` содержит URL, имя файла, теги, итоговый промпт, флаг `fallback`,
`message_id` и `connection_id`.

На фронтенде `normalizeImageUrl(url)` дополнительно нормализует старые
`file:///...` и абсолютные локальные пути в `/images/<basename>`; ссылки
`/images/...` остаются без изменений. При старте приложения `database.py`
также переписывает старые значения `messages.image_url` такого вида в
`/images/<basename>`.

Задачи изображения хранятся в глобальном `image_tasks` и **не** отменяются при
закрытии `WebSocket`. После рендера URL всегда записывается в
`messages.image_url`; события `image_generating`/`image_ready`/`image_error`
отправляются только если соединение ещё активно. Если сокет уже закрыт,
изображение сохраняется в БД и появится при следующей загрузке истории. При
остановке приложения незавершённые задачи отменяются.

Случайный seed и настройки размеров/шагов применяются к workflow в
`ComfyClient` (см. разделы 4.3 и 7.4); это не связано с `tags_ready` или
сохранением `image_url`.

### 2.3 Fallback-поведение

| Ситуация | Поведение |
| --- | --- |
| Перевод не выполнен или пустой | BooruNL пропускается; используется fallback-промпт; ComfyUI всё равно запускается |
| BooruNL недоступен, вернул ошибку или пустые/невалидные теги | Используется fallback-промпт; ComfyUI всё равно запускается |
| ComfyUI недоступен или упал | Отправляется `image_error` с кодом ошибки; резервного генератора изображений нет; чат продолжает работать |
| Ошибка RP-модели/KoboldCpp | `error` с кодом `kobold_*`; assistant-сообщение не сохраняется; соединение остаётся открытым (кроме фатальных ошибок сессии/БД) |

Fallback-промпт:

```text
{BASE_IMAGE_PROMPT}, {character_name}, {sanitized current action}
```

Из действия удаляются `/photo` и распространённые русские разговорные
слова-заполнители (`_sanitize_image_action`). Если результата нет, возвращается
`masterpiece, best quality, anime style, highly detailed`.

При fallback:

- `tags_ready` не отправляется;
- если соединение активно, отправляется `image_generating`;
- отправленный `image_ready` имеет `"fallback": true` и пустое поле `tags`.

Текущий backend не отправляет `tags_error`: ошибки BooruNL/перевода не
прерывают генерацию, а приводят к fallback. В [static/app.js](static/app.js)
остался legacy-обработчик события `tags_error`, но сервер его больше не
испускает.

В лог пишутся:

- сырой ответ перевода (`Raw translation output ...`);
- сырой ответ BooruNL (`BooruNL raw output ...`);
- очищенные теги (`BooruNL cleaned tags ...`, `BooruNL final cleaned tags ...`);
- причина fallback и итоговый fallback-промпт.

### 2.4 Русский RP-чат

Основной чат не проходит через BooruNL и не переводится. Сообщения
пользователя и ответы 4B-модели сохраняются и отдаются как есть (с удалением
служебного `[SCENE]`). Целевой язык сценария — русский; backend не содержит
отдельного language-фильтра или принудительного перевода RP-сообщений.
Перевод используется только для краткого английского описания визуальной
сцены.

### 2.5 Долговременная память

Память хранится в `sessions.summary` (строка, по умолчанию пустая). Она не
создаёт новых моделей и не использует GPU отдельно: сводка обновляется тем же
4B-сервером KoboldCpp, который обслуживает RP-чат и перевод.

Триггер:

- срабатывает после сохранения ответа assistant и отправки `chat`;
- сервер считает строки `messages` для сессии;
- если `count > 0` и `count % LRS_SUMMARY_EVERY_MESSAGES == 0`, запускается
  фоновая задача `_update_session_summary`.

Фоновая задача:

1. Берёт последние `LRS_SUMMARY_EVERY_MESSAGES` сообщений сессии и предыдущую
   сводку.
2. Отправляет stateless-запрос `POST /api/v1/generate` в KoboldCpp с
   `max_length=200` и `temperature=0.2`.
3. Просит модель вернуть краткий маркированный список на русском языке:
   ключевые события, состояние персонажа/отношений, договорённости и важные
   факты для следующих сцен.
4. Сохраняет результат в `sessions.summary`, заменив старую сводку.

Промпт и ответ summarization **не** добавляются в `messages`, RP-историю или
`WebSocket`-поток; в БД меняется только поле `summary`. Служебных событий
памяти в WebSocket нет. Задача памяти не входит в набор фоновых задач
изображения и не отменяется при закрытии чата; при остановке приложения
незавершённые задачи отменяются. Обновления памяти сериализуются общей
`asyncio.Lock`, поэтому одновременно выполняется не более одного
summarization-запроса.

Если обновление памяти не удалось (KoboldCpp недоступен, ошибка запроса,
пустой ответ), сервер пишет предупреждение в лог и оставляет предыдущую
сводку. Чат и генерация изображений при этом продолжают работать.

При сборке RP-промпта непустая сводка добавляется после системного блока:

```text
[System: You are Aria. ...]
[Long-term memory: - Событие: ...
- Договорённость: ...]
User: ...
Assistant:
```

Блок памяти резервирует место в бюджете `LRS_MAX_PROMPT_CHARS`, чтобы
переполненная карточка персонажа не вытесняла его. История диалога при этом
остаётся ограниченной `LRS_HISTORY_TURNS` парами сообщений.

Для отладки текущая сводка доступна read-only запросом
`GET /api/sessions/{session_id}/memory` (см. раздел 9); UI-индикатор памяти
не добавлялся.

## 3. Размещение движков и hardware.py

Целевое размещение этого проекта:

| Движок | Устройство | Назначение и способ запуска |
| --- | --- | --- |
| 4B Qwen3 abliterated RP-модель | CPU | KoboldCpp, порт `5001`; RP-чат и stateless-перевод для изображений |
| BooruNL 0.8B Q4_K_M | CPU по умолчанию | `llama.exe serve` на порту `5002` с `-ngl 0`; English prose → Danbooru tags |
| ComfyUI + Anima Turbo (GGUF) | GPU | Порт `8188`; Anima Turbo вместе со встроенным Qwen3 text encoder |

`launcher.py` запускает BooruNL с `-ngl 0` по умолчанию: слои модели остаются
на CPU, чтобы не отнимать VRAM у ComfyUI на 8-ГБ картах. Значение можно
переопределить через `BOORUNL_NGL` (например, `auto`, `all` или число слоёв).
ComfyUI использует CUDA/ROCm. KoboldCpp с 4B-моделью запускается отдельно на
CPU (в локальном профиле `кофеге.kcpps` включён режим CPU и `gpulayers=0`).

BooruNL — лёгкая 0.8B Q4-модель, но её VRAM **не** учитывается в отдельном
поле рекомендации `hardware.py`: детектор рассчитывает размещение только двух
тяжёлых движков — 4B LLM и image-стека ComfyUI. По умолчанию BooruNL вообще не
занимает VRAM; GPU-режим включается только через `BOORUNL_NGL`.

### 3.1 Профили hardware.py

`hardware.py` анализирует CPU/RAM через `psutil` и VRAM через `nvidia-smi`
(NVIDIA), реестр Windows (AMD) или sysfs (AMD Linux). Результат — профиль
`Recommendation.profile`:

| Профиль | Что означает |
| --- | --- |
| `cpu-only` | GPU нет или доступной VRAM недостаточно; LLM и image-стек размещаются на CPU (рендер очень медленный) |
| `gpu-both` | Одна GPU вмещает и 4B LLM, и ComfyUI; оба движка на GPU |
| `gpu-split` | Две GPU: LLM на одной, ComfyUI на другой |
| `image-gpu` | Есть место для ComfyUI, но не для обеих моделей; image-стек на GPU, LLM на CPU. Профиль, выбираемый по умолчанию при `LRS_PRIORITY=image` |
| `llm-gpu` | Есть место только для 4B LLM; LLM на GPU, ComfyUI на CPU |

`LRS_PRIORITY` (`image` по умолчанию или `chat`) выбирает предпочтение, когда
на одной карте помещается только один тяжёлый движок. Дополнительные бюджеты:

- `LRS_LLM_VRAM_MB` — оценка для 4B-модели + контекст + overhead; в коде
  заложена оценка под Q4 (по умолчанию `4096`), хотя локальный файл RP-модели
  имеет квантизацию Q5_K_M;
- `LRS_COMFY_VRAM_MB` — оценка ComfyUI Anima Turbo + Qwen3 text encoder
  (по умолчанию `6144`);
- `LRS_VRAM_HEADROOM_MB` — запас на дисплей/драйвер (по умолчанию `768`);
- `LRS_AMD_RESERVE_MB` — резерв при оценке свободной VRAM через Windows AMD
  (по умолчанию `1024`).

Аппаратные пороги RAM: 8 ГБ — практический минимум для 4B CPU-модели, 16 ГБ —
рекомендуемый объём. Проверить рекомендацию без запуска приложения:

```powershell
python hardware.py
python hardware.py --json
```

`hardware.py` в целом рассчитывает только LLM и ComfyUI; BooruNL не входит в
их VRAM-бюджет. По умолчанию launcher запускает теггер с `-ngl 0`, то есть
полностью на CPU; если задать `BOORUNL_NGL` больше нуля, его VRAM всё равно
не учитывается детектором.

## 4. Модели, порты и endpoints

### 4.1 Модели и внешние компоненты

| Компонент | Файл / модель | Где требуется |
| --- | --- | --- |
| RP LLM | `huihui-ai.Huihui-Qwen3-4B-Instruct-2507-abliterated.Q5_K_M.gguf` | KoboldCpp, порт `5001` |
| BooruNL tagger | `BooruNL-0.8B-Q4_K_M.gguf` | `llama.exe serve`, порт `5002`, по умолчанию CPU (`-ngl 0`) |
| Anima Turbo UNet | `anima-turbo-v1.1-Q6_K.gguf` | ComfyUI; загружается через `UnetLoaderGGUF` |
| Anima text encoder | `qwen_3_06b_base.safetensors` | ComfyUI; `CLIPLoader`, type `stable_diffusion` |
| Anima VAE | `qwen_image_vae.safetensors` | ComfyUI; `VAELoader` |
| KoboldCpp executable | `koboldcpp-nocuda.exe` (присутствует в этой рабочей папке) | Внешний RP-сервер; `launcher.py` его не запускает |
| llama.cpp executable | `llama.exe` (PATH или `LLAMA_EXE`) | Запуск BooruNL на `5002` |

`BooruNL-0.8B-Q4_K_M.gguf` — специализированная модель преобразования
английской прозы в Danbooru-теги. Это **не** chat/instruct-модель: клиент
использует raw completion `/completion` (с fallback `/v1/completions`).

`qwen_3_06b_base.safetensors` — текстовый энкодер внутри Anima, он не является
старым Qwen-теггером и не обслуживается на порту `5002`. Основной RP-чат
использует отдельную 4B-модель через KoboldCpp. [qwen_api.py](qwen_api.py)
оставлен только как совместимый alias к BooruNL-клиенту.

Модели не скачиваются автоматически. `*.gguf`, `*.safetensors`, `*.pth` и
локальные веса исключены из git через `.gitignore`.

### 4.2 Порты и основные endpoints

| Сервис | Адрес по умолчанию | Endpoint | Назначение |
| --- | --- | --- | --- |
| FastAPI | `http://127.0.0.1:8000` | `/`, `/health`, `/docs` | UI, health, OpenAPI |
| FastAPI | `ws://127.0.0.1:8000` | `/ws/chat?session_id=N` | RP-чат и события изображений |
| KoboldCpp | `http://127.0.0.1:5001` | `POST /api/v1/generate` | RP-чат и RU→EN перевод |
| BooruNL | `http://127.0.0.1:5002` | `POST /completion` | raw completion для тегов |
| BooruNL fallback | `http://127.0.0.1:5002` | `POST /v1/completions` | fallback, если `/completion` недоступен |
| BooruNL | `http://127.0.0.1:5002` | `GET /health` | проверка готовности launcher-ом |
| ComfyUI | `http://127.0.0.1:8188` | `POST /prompt` | постановка workflow |
| ComfyUI | `http://127.0.0.1:8188` | `GET /history/{prompt_id}` | ожидание output-изображения |
| FastAPI | `http://127.0.0.1:8000` | `/images/...` | раздача output-каталога ComfyUI |
| FastAPI | `http://127.0.0.1:8000` | `/static/...` | UI, CSS, JS, аватары |

### 4.3 Workflow изображения

[workflows/default_workflow.json](workflows/default_workflow.json) — API-формат
ComfyUI. Основные параметры:

- `EmptyLatentImage`: по умолчанию `512x512`, `batch_size=1`; ширина/высота
  переопределяются `COMFY_WIDTH`/`COMFY_HEIGHT`;
- `KSampler`: `steps=4`, `cfg=1.0`, `sampler_name=euler`,
  `scheduler=simple`; шаги переопределяются `COMFY_STEPS`, а seed по умолчанию
  случайный (`COMFY_RANDOM_SEED=true`); при `COMFY_RANDOM_SEED=false`
  используется фиксированный seed из workflow (`42`);
- положительный промпт — узел `6`; негативный — узел `7`;
- `SaveImage`: `filename_prefix=roleplay`;
- положительный узел заменяется на `BASE_IMAGE_PROMPT + tags` (или
  fallback-промпт) для каждого запроса; остальной workflow копируется.

Негативный промпт в workflow:
`worst quality, low quality, score_1, score_2, score_3, blurry, jpeg artifacts, sepia`.

Настройки применяются к узлам workflow по `class_type`: размеры — к
`EmptyLatentImage`, шаги и seed — к `KSampler`. Если такого узла в
пользовательском workflow нет, соответствующий параметр не меняется.
Качество можно поднять, например, `COMFY_WIDTH=768`, `COMFY_HEIGHT=768`,
`COMFY_STEPS=8`; это увеличит время рендера и потребление VRAM. Для
воспроизводимых изображений задайте `COMFY_RANDOM_SEED=false`.

`ComfyClient` загружает workflow при старте. Если файл отсутствует или узел
положительного промпта не содержит `inputs.text`, Comfy-клиент не
инициализируется; health покажет ошибку.

## 5. Структура проекта

```text
.
├── main.py                         # FastAPI: REST, WebSocket, prompt/translation, фоновая генерация
├── database.py                     # SQLite: characters, sessions, messages
├── hardware.py                     # Определение CPU/GPU/VRAM и рекомендации размещения
├── kobold_api.py                   # Async-клиент KoboldCpp /api/v1/generate
├── tagger_api.py                   # BooruNL /completion + fallback + очистка тегов
├── qwen_api.py                     # Совместимый alias к tagger_api (старое имя)
├── comfy_api.py                    # ComfyUI /prompt + /history/{prompt_id}
├── launcher.py                     # Скрытый запуск BooruNL + FastAPI, health-check и логи
├── model_manager.py                # Desktop-менеджер моделей, движков и запуска Студии
├── bootstrap.py                    # Авто-установка uv/.venv/движков по GPU-бэкенду
├── build_launcher.py               # Сборка PyInstaller onedir для Windows
├── config_manager.py               # config.json, порты, валидация, frozen-aware корень
├── engine_launcher.py              # Запуск и остановка FastAPI/KoboldCpp/BooruNL/ComfyUI
├── hf_client.py                    # Поиск и скачивание GGUF с Hugging Face
├── requirements-model-manager.txt  # Зависимости desktop-менеджера
├── requirements-build.txt          # Зависимости сборки PyInstaller
├── requirements.txt                # Python-зависимости
├── BooruNL-0.8B-Q4_K_M.gguf        # Локальная BooruNL-модель
├── huihui-ai.Huihui-Qwen3-4B-Instruct-2507-abliterated.Q5_K_M.gguf  # Локальная RP-модель
├── koboldcpp-nocuda.exe            # Локальный бинарник KoboldCpp (внешний запуск)
├── кофеге.kcpps                    # Сохранённый профиль KoboldCpp (внешний запуск)
├── workflows/
│   └── default_workflow.json       # Anima Turbo workflow для ComfyUI
├── static/
│   ├── index.html                  # Разметка UI
│   ├── style.css                   # Тёмная тема и адаптивная вёрстка
│   ├── app.js                      # WebSocket-чат, галерея, персонажи, reconnect
│   └── avatars/                    # Загруженные аватары (генерируется во время работы)
├── data/
│   ├── roleplay.db                 # SQLite-база (создаётся/используется во время работы)
│   └── images/                     # Fallback-каталог, если ComfyUI output не найден
├── logs/                           # Логи launcher.py (boorunl.log, app.log), генерируется
├── README.md
└── .gitignore
```

| Файл | Ответственность |
| --- | --- |
| [main.py](main.py) | Точка входа FastAPI: lifespan, health, REST `/api/*`, WebSocket `/ws/chat`, сборка RP-промпта с `[Long-term memory: ...]`, обнаружение `/photo`/`[SCENE]`, перевод, вызов tagger/ComfyUI, глобальные реестры фоновых задач, `PUT`/`DELETE` персонажей, сохранение `image_url`, раздача `/images` и `/static`. |
| [database.py](database.py) | Асинхронная обёртка над `sqlite3`: схема, инициализация, безопасная миграция `sessions.summary`, нормализация старых `messages.image_url`, CRUD для `characters`/`sessions`/`messages`, обновление/удаление персонажей, чтение/запись сводки, подсчёт сообщений, обновление `image_url`. |
| [hardware.py](hardware.py) | Сбор информации о CPU/RAM/GPU, VRAM, профили `cpu-only`, `gpu-both`, `gpu-split`, `image-gpu`, `llm-gpu`, CLI и JSON-вывод. |
| [kobold_api.py](kobold_api.py) | Переиспользуемый `httpx.AsyncClient` для KoboldCpp, native `/api/v1/generate`, ошибки `KoboldError`, параметры сэмплирования и per-request overrides (используются переводом). |
| [tagger_api.py](tagger_api.py) | `BooruNLClient`: `/completion`, fallback `/v1/completions`, разбор native/OpenAI-ответов, очистка и дедупликация тегов до 25. |
| [qwen_api.py](qwen_api.py) | Псевдоним: `QwenClient = BooruNLClient`, `QwenError = TaggerError` и т. д. Отдельного Qwen-сервера больше нет. |
| [comfy_api.py](comfy_api.py) | Загрузка API-workflow, проверка узла промпта, `POST /prompt`, polling `/history/{prompt_id}`, поиск output-изображения и нормализация `filename`/`subfolder` в `/images/...`. |
| [launcher.py](launcher.py) | Запуск скрытых процессов BooruNL и FastAPI, проверка `/health`, логи, открытие браузера, предупреждения о внешних KoboldCpp/ComfyUI. |
| [model_manager.py](model_manager.py) | CustomTkinter-менеджер: поиск и скачивание GGUF, настройка портов/путей, управление движками, кнопки Open Studio/Auto-install, трей. |
| [bootstrap.py](bootstrap.py) | Идемпотентная авто-установка: `uv`, `.venv`, два requirements-файла, выбор `cuda`/`vulkan`/`cpu`, скачивание KoboldCpp и llama.cpp в `tools/`. |
| [build_launcher.py](build_launcher.py) | Сборка `dist/LocalRoleplayLauncher/LocalRoleplayLauncher.exe` в режиме PyInstaller onedir и копирование внешних файлов FastAPI. |
| [requirements.txt](requirements.txt) | FastAPI, Uvicorn, HTTPX, psutil, python-multipart. |
| [workflows/default_workflow.json](workflows/default_workflow.json) | Workflow Anima Turbo, в котором `main.py`/ComfyClient заменяет положительный промпт. |
| [static/index.html](static/index.html) | Разметка: сайдбар персонажей, чат, галерея, модальное окно создания персонажа. |
| [static/style.css](static/style.css) | Тёмная тема, трёхпанельная компоновка, мобильные media-query, анимации, inline-изображения и skeleton, состояния загрузки/ошибок. |
| [static/app.js](static/app.js) | REST-вызовы, `normalizeImageUrl()`, создание/редактирование/удаление персонажей, загрузка истории, dynamic WebSocket URL, inline-изображения, обработчики `image_*`/`tags_*`, восстановление активного чата, reconnect. |
| `static/avatars/` | Каталог загруженных аватаров. Файлы получают URL `/static/avatars/<uuid>.<ext>`. |
| `data/roleplay.db` | Персистентная база (путь изменяется через `LRS_DB_PATH`). |
| `data/images/` | Fallback output-каталог, если ComfyUI Desktop/портативный output не найден. |
| `logs/` | Логи `boorunl.log` и `app.log`, создаваемые `launcher.py`. |
| `koboldcpp-nocuda.exe`, `кофеге.kcpps` | Локальные артефакты KoboldCpp; Python-код их не запускает и не читает. |

`__pycache__` и `.venv` — локальные артефакты Python, не являются частью
архитектуры.

## 6. Установка и запуск

### 6.1 Требования

- Python 3.11+.
- Windows 10/11 — основная платформа; `hardware.py` также поддерживает Linux
  для определения оборудования.
- NVIDIA GPU с `nvidia-smi` или AMD GPU.
- KoboldCpp на `http://127.0.0.1:5001` с 4B RP-моделью.
- `llama.exe` и `BooruNL-0.8B-Q4_K_M.gguf` для порта `5002`.
- ComfyUI на `http://127.0.0.1:8188` с моделями Anima Turbo.
- Python-зависимости из [requirements.txt](requirements.txt), включая
  `python-multipart` для загрузки аватаров.

### 6.2 Python-окружение

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 6.3 Внешние сервисы

`launcher.py` автоматически запускает только BooruNL и FastAPI. KoboldCpp и
ComfyUI остаются внешними и должны быть запущены до или после старта
launcher-а:

1. **KoboldCpp** — порт `5001`, 4B-модель
   `huihui-ai.Huihui-Qwen3-4B-Instruct-2507-abliterated.Q5_K_M.gguf` на CPU.
   В рабочей папке лежат `koboldcpp-nocuda.exe` и сохранённый профиль
   `кофеге.kcpps`; launcher их не использует.
2. **ComfyUI** — порт `8188`, модели `anima-turbo-v1.1-Q6_K.gguf`,
   `qwen_3_06b_base.safetensors`, `qwen_image_vae.safetensors` и
   custom-node `UnetLoaderGGUF`.
3. **BooruNL** — запускается launcher-ом или вручную на порту `5002`.
4. **FastAPI** — запускается launcher-ом или вручную на порту `8000`.

Launcher проверит порты KoboldCpp/ComfyUI и напечатает предупреждение, если
они не слушают. Он не пытается угадать пути к этим двум программам.

### 6.4 Запуск через launcher.py

```powershell
python launcher.py
```

Launcher:

- запускает BooruNL в скрытом консольном окне (`CREATE_NO_WINDOW`) на порту
  `5002` с моделью по умолчанию и параметрами:

  ```powershell
  llama.exe serve -m ".\BooruNL-0.8B-Q4_K_M.gguf" -c 2048 -ngl 0 --port 5002 --reasoning-budget 0
  ```

- запускает `main.py` в скрытом окне на порту `8000` и передаёт ему
  `BOORUNL_BASE_URL=http://127.0.0.1:5002`;
- пишет stdout/stderr скрытых процессов в `logs/boorunl.log` и `logs/app.log`;
- ждёт `/health` BooruNL и `/health` приложения;
- открывает UI в браузере (если не передан `--no-browser`);
- печатает предупреждения о KoboldCpp/ComfyUI;
- при повторном запуске переиспользует уже занятые порты `5002`/`8000`;
- по `Ctrl+C` останавливает только процессы, запущенные этим launcher-ом.

По умолчанию BooruNL запускается с `-ngl 0` (CPU), чтобы сохранить VRAM для
ComfyUI. Для GPU-запуска задайте `BOORUNL_NGL`, например `4` или `auto`:

```powershell
$env:BOORUNL_NGL = "auto"
python launcher.py
```

Параметры:

```text
python launcher.py --no-browser      # не открывать браузер
python launcher.py --no-boorunl      # использовать уже запущенный сервер на 5002
python launcher.py --no-app          # запустить только BooruNL
python launcher.py --print-config    # показать итоговые команды и пути
```

Если порт `5002` занят не BooruNL, health-проверка может не пройти;
launcher предупредит, а приложение при ошибках теггера использует
fallback-промпт.

### 6.5 Ручной запуск

BooruNL:

```powershell
llama.exe serve -m ".\BooruNL-0.8B-Q4_K_M.gguf" -c 2048 -ngl 0 --port 5002 --reasoning-budget 0
```

Приложение:

```powershell
python main.py
```

`main.py` запускает Uvicorn на `LRS_HOST`/`LRS_PORT` (по умолчанию
`127.0.0.1:8000`). При ручном запуске необходимо самостоятельно обеспечить
KoboldCpp, BooruNL и ComfyUI на ожидаемых портах.

Адреса после запуска:

- UI: <http://127.0.0.1:8000/>
- Health: <http://127.0.0.1:8000/health>
- Алиас health: <http://127.0.0.1:8000/api/health>
- OpenAPI/Swagger: <http://127.0.0.1:8000/docs>
- BooruNL health: <http://127.0.0.1:5002/health>

`GET /health` возвращает статус сервиса, версию, `uptime_seconds`, отчёт
`hardware`, ошибки `hardware_error`, состояние `chat`, `kobold`, `tagger`,
`comfy`, `images` и `database`. Поля `client_ready` означают, что HTTP-клиент
инициализирован (а для ComfyUI — что workflow прочитан), но не гарантируют,
что внешний сервис сейчас отвечает на запросы.

### 6.6 Диагностика

```powershell
python hardware.py
python hardware.py --json
curl.exe http://127.0.0.1:5002/health
curl.exe http://127.0.0.1:8000/health
```

Проверить BooruNL отдельно, без чата, перевода и ComfyUI:

```powershell
$body = @{
  english_scene_text = "A silver-haired elf in a black hooded cloak sits across from a traveler in a dark tavern."
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/tagger/test" `
  -ContentType "application/json" `
  -Body $body
```

Ответ содержит `tags` и `count`; при ошибке BooruNL возвращается HTTP `502`
с деталями. `/api/qwen/test` — скрытый совместимый alias с тем же телом.

## 7. Переменные окружения

Переменные читаются при старте процесса. Файл `.env` приложением
автоматически не загружается (`.env` указан в `.gitignore`, отдельного
загрузчика `.env` в зависимостях нет). Установите переменные в оболочке или в
среде запуска.

### 7.1 LRS_*

| Переменная | По умолчанию | Назначение |
| --- | ---: | --- |
| `LRS_HOST` | `127.0.0.1` | Адрес привязки FastAPI/Uvicorn |
| `LRS_PORT` | `8000` | Порт приложения |
| `LRS_DB_PATH` | `data/roleplay.db` | Путь к SQLite-базе |
| `LRS_MAX_USER_MESSAGE_CHARS` | `8000` | Максимальная длина сообщения пользователя (минимум `100`) |
| `LRS_HISTORY_TURNS` | `10` | Сколько последних пар сообщений включать в RP-промпт |
| `LRS_SUMMARY_EVERY_MESSAGES` | `8` | Обновлять долговременную память каждые N сообщений сессии |
| `LRS_MAX_PROMPT_CHARS` | `12000` | Лимит символов истории/промпта RP |
| `LRS_BASE_IMAGE_PROMPT` | `masterpiece, best quality, anime style, highly detailed` | Префикс финального image-промпта |
| `LRS_LLM_VRAM_MB` | `4096` | Оценка VRAM для 4B-модели в `hardware.py` |
| `LRS_COMFY_VRAM_MB` | `6144` | Оценка VRAM для ComfyUI + Qwen3 text encoder в `hardware.py` |
| `LRS_VRAM_HEADROOM_MB` | `768` | Запас VRAM в рекомендациях |
| `LRS_AMD_RESERVE_MB` | `1024` | Резерв при оценке AMD VRAM |
| `LRS_PRIORITY` | `image` | Приоритет `image` или `chat`, когда на GPU помещается только один движок |

`LRS_HOST`/`LRS_PORT` меняют адрес FastAPI, а `static/app.js` строит адрес
WebSocket динамически из текущего `location.host` и протокола
(`ws://` или `wss://`); правки JavaScript для смены порта не требуются.

`LRS_CHAT_HISTORY_TURNS` поддерживается как deprecated fallback для
`LRS_HISTORY_TURNS`; новое имя имеет приоритет. Оба лимита истории — пары
сообщений; значение `LRS_HISTORY_TURNS` по умолчанию увеличено до 10.

### 7.2 KOBOLD_*

| Переменная | По умолчанию | Назначение |
| --- | ---: | --- |
| `KOBOLD_BASE_URL` | `http://127.0.0.1:5001` | Базовый URL KoboldCpp |
| `KOBOLD_TIMEOUT_SECONDS` | `180` | Таймаут HTTP-запроса генерации |
| `KOBOLD_MAX_LENGTH` | `512` | Максимум новых токенов на один ответ |
| `KOBOLD_PORT` | `5001` | Порт, который launcher проверяет и о котором предупреждает; не меняет URL клиента |

`KoboldClient` дополнительно имеет фиксированные значения по умолчанию:
`max_context_length=4096`, `temperature=0.8`, `top_p=0.9`, `top_k=40`,
`rep_pen=1.08` и stop-последовательности границ реплик. Фоновый перевод
переопределяет `max_length=100`, `temperature=0.2` и
`stop_sequence=["\n", "###"]`.

### 7.3 BooruNL, llama.cpp и launcher

| Переменная | По умолчанию | Назначение |
| --- | ---: | --- |
| `BOORUNL_BASE_URL` | `http://127.0.0.1:5002` | Базовый URL BooruNL для приложения |
| `BOORUNL_TIMEOUT_SECONDS` | `60` | Таймаут запроса к BooruNL |
| `BOORUNL_PORT` | `5002` | Порт BooruNL, который слушает `launcher.py` |
| `BOORUNL_MODEL` | `BooruNL-0.8B-Q4_K_M.gguf` в каталоге проекта | Модель BooruNL для launcher-а |
| `BOORUNL_CONTEXT` | `2048` | `-c`/контекст при запуске BooruNL |
| `BOORUNL_REASONING_BUDGET` | `0` | `--reasoning-budget` при запуске BooruNL |
| `BOORUNL_NGL` | `0` | Число GPU-слоёв llama.cpp (`-ngl`); `0` — CPU, также допустимы `auto`/`all` |
| `LLAMA_EXE` | `llama.exe` | Путь/имя llama.cpp executable |
| `LAUNCHER_STARTUP_TIMEOUT` | `120` | Ожидание готовности сервисов launcher-ом, секунды |
| `KOBOLD_PORT` | `5001` | Порт KoboldCpp для подсказок launcher-а |
| `COMFY_PORT` | `8188` | Порт ComfyUI для подсказок launcher-а |
| `TAGGER_BASE_URL` | — | Устаревший fallback для `BOORUNL_BASE_URL`, если первый не задан |

`launcher.py` при запуске приложения передаёт дочернему процессу
`BOORUNL_BASE_URL` на основе `BOORUNL_PORT`, а также `LRS_HOST`/`LRS_PORT`.
При ручном запуске `main.py` для другого порта BooruNL нужно задать
`BOORUNL_BASE_URL`.

### 7.4 COMFY_*

| Переменная | По умолчанию | Назначение |
| --- | ---: | --- |
| `COMFY_BASE_URL` | `http://127.0.0.1:8188` | Базовый URL ComfyUI |
| `COMFY_WORKFLOW_PATH` | `workflows/default_workflow.json` | API-workflow |
| `COMFY_PROMPT_NODE_ID` | `6` | ID узла положительного промпта |
| `COMFY_OUTPUT_DIR` | автоопределение | Каталог, который монтируется в `/images` |
| `COMFY_WIDTH` | `512` | Ширина `EmptyLatentImage` |
| `COMFY_HEIGHT` | `512` | Высота `EmptyLatentImage` |
| `COMFY_STEPS` | `4` | Число шагов `KSampler` |
| `COMFY_RANDOM_SEED` | `true` | Случайный seed на каждый запрос; `false` — фиксированный seed из workflow |
| `COMFY_TIMEOUT_SECONDS` | `300` | Максимальное время рендера |
| `COMFY_POLL_INTERVAL_SECONDS` | `1.0` | Интервал опроса `/history` |
| `COMFY_HTTP_TIMEOUT_SECONDS` | `30` | Таймаут отдельных HTTP-запросов ComfyUI |

Автоопределение `COMFY_OUTPUT_DIR` ищет:

- `%LOCALAPPDATA%\Comfy-Desktop\ComfyUI-Shared\output`;
- `%USERPROFILE%\ComfyUI\output`;
- `C:\ComfyUI\output`;
- `C:\ComfyUI_windows_portable\ComfyUI\output`;
- на Linux/macOS — стандартные каталоги `~/ComfyUI/output`, `~/comfyui/output`,
  `/opt/ComfyUI/output`.

Если каталог не найден, используется `data/images`, а в лог пишется
предупреждение. Для ComfyUI Desktop или портативного запуска задайте
`COMFY_OUTPUT_DIR` явно.

### 7.5 Примечания к конфигурации

- `QWEN_*` переменные текущей версией не используются: Qwen-теггер заменён на
  BooruNL, а [qwen_api.py](qwen_api.py) — только alias.
- Настройки сэмплирования BooruNL (`max_tokens=128`, `temperature=0.05`,
  `repeat_penalty=1.3`) и перевода (`max_length=100`, `temperature=0.2`) сейчас
  заданы в коде, а не через переменные окружения.
- Обновление долговременной памяти использует `max_length=200` и
  `temperature=0.2`; частота задаётся только `LRS_SUMMARY_EVERY_MESSAGES`.
- `launcher.py` наследует переменные окружения и при необходимости
  переопределяет `LRS_HOST`, `LRS_PORT`, `BOORUNL_BASE_URL` для дочернего
  FastAPI.
- HTTP-клиенты локальных движков используют `trust_env=False` и не отправляют
  запросы через системный прокси.

## 8. SQLite-база данных

По умолчанию база находится в `data/roleplay.db`. Она создаётся при старте
приложения (`Database.initialize`) и использует WAL, `synchronous=NORMAL`,
`foreign_keys=ON`, `busy_timeout=5000`. Записи сериализуются
`asyncio.Lock`; операции выполняются в рабочих потоках.

Схема из [database.py](database.py):

```sql
CREATE TABLE IF NOT EXISTS characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    initial_scenario TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (character_id) REFERENCES characters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    image_url TEXT,
    timestamp DATETIME NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sessions_character
    ON sessions(character_id);
CREATE INDEX IF NOT EXISTS idx_messages_session
    ON messages(session_id, id);
```

Описание:

- `characters` — карточка персонажа: имя, описание (используется в system
  prompt), начальная сцена, URL аватара.
- `sessions` — чат, привязанный к персонажу. Отдельного названия/заголовка
  сессии нет; список сортируется по `id DESC`, поэтому UI выбирает последнюю.
  Поле `summary` хранит последнюю долговременную сводку сессии; у новых сессий
  оно пустое.
- `messages` — сообщения сессии. `role` ограничен `user`/`assistant`/`system`;
  текущий код приложения создаёт только `user` и `assistant`. `image_url`
  заполняется для assistant-сообщения после успешного рендера и может быть
  `NULL`. `timestamp` — ISO 8601 UTC с суффиксом `+00:00`, например
  `2026-12-15T12:00:00+00:00` (точность до секунд).
- Внешние ключи с `ON DELETE CASCADE` включены; `DELETE /api/characters/{id}`
  удаляет персонажа, все его сессии и сообщения. Отдельных REST-эндпоинтов
  удаления сессии или сообщения нет.
- Список персонажей читается по `id ASC`, сообщения сессии — по `id ASC`.
- `image_url` обновляется через `Database.set_message_image` после успешного
  прохождения ComfyUI-пути и формирования `image_ready`. Если обновление не
  удалось, ошибка пишется в лог, но соединение продолжает работать.
- Файл базы и загруженные аватары не коммитятся (см. `.gitignore`).
- Для старых баз выполняется безопасная миграция: если таблица `sessions`
  существует без колонки `summary`, при инициализации выполняется
  `ALTER TABLE sessions ADD COLUMN summary TEXT NOT NULL DEFAULT ''`.
  Существующие персонажи, сессии, сообщения и аватары сохраняются.
- При инициализации старые значения `messages.image_url` вида `file:///...`,
  `C:\...` или других локальных путей переписываются в
  `/images/<basename>`; корректные `/images/...` не изменяются.

## 9. REST API

OpenAPI-документация доступна на `/docs`. Аутентификации и CORS-настройки в
приложении нет; интерфейс рассчитан на локальный запуск.

| Метод | Путь | Назначение |
| --- | --- | --- |
| `GET` | `/health` | Healthcheck: версия, hardware, состояние клиентов, БД, чата |
| `GET` | `/api/health` | Скрытый alias `/health` |
| `GET` | `/api/characters` | Список персонажей (`id ASC`) |
| `POST` | `/api/characters` | Создать персонажа; `201` |
| `PUT` | `/api/characters/{character_id}` | Обновить персонажа; `404`, если не найден |
| `DELETE` | `/api/characters/{character_id}` | Удалить персонажа с каскадом сессий/сообщений; `404`, если не найден |
| `GET` | `/api/characters/{character_id}/sessions` | Список сессий персонажа (`id DESC`); `404`, если персонаж не найден |
| `POST` | `/api/characters/{character_id}/sessions` | Создать новую сессию; `201`; `404`, если персонаж не найден |
| `GET` | `/api/sessions/{session_id}/messages` | История сообщений сессии; `404`, если сессии нет |
| `GET` | `/api/sessions/{session_id}/memory` | Текущая долговременная сводка сессии; `404`, если сессии нет |
| `POST` | `/api/upload_avatar` | Загрузка аватара (`multipart/form-data`, поле `file`) |
| `POST` | `/api/tagger/test` | Проверка BooruNL на английском тексте |
| `POST` | `/api/qwen/test` | Скрытый alias `/api/tagger/test` |

Тело создания персонажа:

```json
{
  "name": "Aria",
  "description": "A silver-haired elf ranger with a dry wit.",
  "initial_scenario": "She sits by a campfire in an ancient forest.",
  "avatar_url": "/static/avatars/uploaded-file.png"
}
```

Ограничения персонажа: `name` 1–80 символов (после `strip()` пустое имя даёт
`422`), `description` до 4000, `initial_scenario` до 4000, `avatar_url` до 500.
Поля описания/сценария/аватара необязательны (по умолчанию пустые строки).
Создание возвращает строку `characters` целиком.

`PUT /api/characters/{character_id}` принимает то же тело, что и создание, и
возвращает обновлённую строку `characters`. Поле `avatar_url` заменяется
переданным значением; UI сохраняет текущий аватар, если новый файл не выбран.

`DELETE /api/characters/{character_id}` удаляет персонажа; благодаря
`ON DELETE CASCADE` удаляются его сессии и сообщения. Ответ:
`{"deleted": true, "id": <id>}`. Файл аватара на диске при этом не удаляется.

`POST /api/upload_avatar`:

- multipart-поле называется `file`;
- лимит — 5 МБ; пустой файл — `400`, превышение — `413`;
- формат определяется по magic bytes: PNG, JPEG, WebP, GIF; иначе `400`;
- файл сохраняется как `static/avatars/<uuid>.<ext>`;
- ответ: `{"avatar_url": "/static/avatars/<uuid>.<ext>"}`.

Аватар загружается отдельным запросом; UI сначала вызывает upload, затем
создаёт персонажа с полученным `avatar_url`.

`GET /api/sessions/{session_id}/memory` — read-only отладочный endpoint:

```json
{
  "session_id": 1,
  "summary": "- Событие: ...\n- Договорённость: ..."
}
```

Для новой сессии или до первого обновления памяти `summary` — пустая строка.
Endpoint не запускает пересчёт сводки; он возвращает то, что уже сохранено в
БД. При отсутствии сессии возвращается `404`.

`POST /api/tagger/test`:

```json
{
  "english_scene_text": "A silver-haired elf in a black hooded cloak sits across from a traveler in a dark tavern."
}
```

Возвращает `{"tags": "...", "count": N}`. Текст должен быть английским:
перевод и RP-чат в этом endpoint не участвуют. При недоступности/ошибке
BooruNL возвращается HTTP `502` с `detail: {"code": "...", "message": "..."}`.

Общие ошибки REST:

- `503` — база данных не инициализирована (`_request_db`);
- `404` — отсутствующая сессия/персонаж у соответствующих endpoints;
- `422` — ошибки валидации Pydantic/имени;
- `500` — ошибки SQLite-операций, возвращаемые как JSON `detail`.

Статические маршруты:

- `/` — `static/index.html`;
- `/static/*` — файлы UI и аватары;
- `/images/*` — output-каталог ComfyUI (или `data/images` fallback).

В текущей версии нет отдельного `GET /api/characters/{id}` и эндпоинтов
удаления сессии/сообщения.

## 10. WebSocket `/ws/chat`

Подключение:

```text
ws://127.0.0.1:8000/ws/chat?session_id=1
```

`session_id` — положительное целое. Без query-параметра сервер сначала
отправляет событие `session_required` и ждёт первое JSON-сообщение с
`session_id`; им может быть:

```json
{"type": "session", "session_id": 1}
```

или сразу чат-сообщение:

```json
{"type": "chat", "session_id": 1, "message": "Привет, Aria."}
```

После загрузки сессии сервер отправляет `connected` с краткой информацией о
персонаже (`id`, `name`, `avatar_url`) и `connection_id`. Полная история
сообщений по WebSocket не передаётся: UI загружает её через
`GET /api/sessions/{session_id}/messages`, а затем подключается к сокету.

### 10.1 Входящие типы

| `type` | Поля | Поведение |
| --- | --- | --- |
| `chat` | `message` | Основной запрос. `message` должен быть непустой строкой ≤ `LRS_MAX_USER_MESSAGE_CHARS`; пробелы обрезаются. |
| `ping` | — | Ответ `{"type":"pong","active_connections":N}`. |
| `session` | `session_id` | Допустим только на этапе первичного handshake без query-параметра. |
| другой | — | `error` с кодом `unsupported_type`; сокет остаётся открытым. |

Отсутствующий `type` трактуется как `chat`. Некорректный JSON даёт
`invalid_json`. `session_required`/`invalid_session_id` на этапе handshake
могут привести к закрытию с кодом `1008`; ошибки базы — к `1011`.

### 10.2 Исходящие события

| `type` | Поля (кроме `type`) | Когда отправляется |
| --- | --- | --- |
| `connected` | `connection_id`, `active_connections`, `session_id`, `character` (`id`, `name`, `avatar_url`), `message` | После загрузки сессии/истории |
| `status` | `status: "generating"` | Перед вызовом KoboldCpp |
| `chat` | `message`, `message_id`, `connection_id` | После получения/сохранения ответа RP-модели; `[SCENE]` уже удалён |
| `tags_ready` | `tags`, `connection_id` | Если BooruNL вернул непустые теги; перед `image_generating` |
| `image_generating` | `message_id`, `connection_id` | Перед вызовом ComfyUI; только если соединение активно |
| `image_ready` | `url`, `filename`, `tags`, `prompt`, `fallback`, `message_id`, `connection_id` | После успешного рендера; URL сохраняется в assistant-сообщении (ошибка записи в БД только логируется) |
| `image_error` | `code`, `message`, `message_id`, `connection_id` | Ошибка ComfyUI; только если соединение активно |
| `pong` | `active_connections` | Ответ на `ping` |
| `error` | `code`, `message` | Ошибка запроса/генерации/сессии/БД |
| `session_required` | `message` | При подключении без `session_id` до handshake |
| `tags_error` | `message` | **Не отправляется текущим backend**; обработчик остался в UI как legacy |

Порядок при включённом `/photo`/`[SCENE]`:

```text
connected
status (generating)
chat
tags_ready         (если есть теги)
image_generating
image_ready        (или image_error)
```

Цепочка изображения выполняется в фоне; `tags_ready`, `image_generating`,
`image_ready` могут прийти уже после следующего пользовательского сообщения,
пока сокет остаётся открытым. Задача не отменяется при закрытии сокета; если
соединение уже закрыто, события не отправляются, но `image_url` сохраняется в
БД. При успешной работе события одной задачи приходят в указанном порядке.

Коды `error` из текущего кода:

- сессия/handshake: `invalid_session_id`, `session_required`,
  `session_not_found`, `database_unavailable`, `database_error`;
- валидация запроса: `invalid_json`, `unsupported_type`, `invalid_message`,
  `message_too_long`;
- KoboldCpp: `kobold_unavailable`, `kobold_timeout`, `kobold_api_error`,
  `kobold_bad_response` (а также базовый `kobold_error`);
- внутренняя ошибка: `internal_error`.

Ошибки BooruNL/перевода **не** приходят как `error`: они приводят к
fallback-изображению. Ошибка ComfyUI приходит отдельным `image_error`.
`image_error.code` — код `ComfyError` (`comfy_unavailable`, `comfy_timeout`,
`comfy_api_error`, `comfy_workflow_error`, `comfy_execution_error`,
`comfy_bad_response` или `comfy_error`).

## 11. Использование

1. Запустите KoboldCpp (порт `5001`), ComfyUI (порт `8188`), затем
   `python launcher.py` (BooruNL и FastAPI) или запустите все сервисы вручную.
2. Откройте <http://127.0.0.1:8000/>.
3. Нажмите **Create Character**, заполните `Name`, `Description`,
   `Initial Scenario`, при желании выберите аватар и нажмите
   **Create character**. Персонаж появится в сайдбаре и будет выбран.
   Кнопки **Edit**/**Delete** в сайдбаре открывают то же модальное окно для
   редактирования или удаляют персонажа с подтверждением (вместе с его чатами).
4. Если у персонажа ещё нет чатов, нажмите **Start New Chat**. Если чаты уже
   есть, загрузится последняя сессия; кнопка **New chat** создаёт новую.
5. Пишите сообщение. `Enter` отправляет, `Shift+Enter` вставляет новую строку.
   Во время ответа KoboldCpp отображается индикатор набора текста; потоковой
   выдачи токенов нет — ответ приходит целиком.
6. Чтобы запросить изображение, добавьте `/photo` в сообщение или дождитесь
   ответа модели с `[SCENE]`. Служебный `[SCENE]` удаляется из видимого
   сообщения. После ответа ассистента запускается фоновая цепочка
   translation → BooruNL → ComfyUI.
7. В пузыре assistant-сообщения появляется inline-skeleton, а справа в галерее —
   skeleton. После рендера изображение вставляется в пузырь и добавляется в
   галерею. При наличии тегов они показываются системным сообщением
   `Scene tags · ...`.
8. Изображение сохраняется в `messages.image_url` соответствующего
   assistant-сообщения и восстанавливается и inline, и в галерее при следующем
   открытии сессии. Клик по inline-изображению или элементу галереи открывает
   оригинал в новой вкладке.
9. Если BooruNL/перевод не сработали, изображение всё равно генерируется по
   fallback-промпту. Если ComfyUI вернул ошибку, появится системное сообщение
   об ошибке; чат останется доступным.
10. Каждые `LRS_SUMMARY_EVERY_MESSAGES` сообщений (по умолчанию 8) сервер в
    фоне обновляет долговременную сводку сессии. Она автоматически
    подмешивается в следующие RP-промпты; проверить текущее значение можно
    через `GET /api/sessions/{id}/memory`.

Изображение отображается дважды: inline внутри соответствующего
assistant-сообщения и в правой панели **Gallery**. DOM-сообщения отслеживаются
по `data-message-id`, поэтому inline-элемент привязывается к нужной реплике.
В разметке inline-изображение имеет класс `.chat-message-image`, а
placeholder во время рендера — `.chat-image-skeleton`.
При переключении на другую сессию галерея и inline-изображения очищаются и
загружаются из истории выбранной сессии.

## 12. Ограничения текущей реализации

- Один локальный пользователь; аутентификации, ролей, rate-limit и CORS нет.
  Не выставляйте сервер в публичную сеть.
- Текстовый ответ RP-модели не стримится: используются `status` и индикатор
  набора, затем полное `chat`.
- Нет отдельного `GET /api/characters/{id}`; UI работает со списком.
- Нет REST/UI операций удаления или переименования сессий и отдельных
  сообщений; удаление персонажа каскадно удаляет его сессии и сообщения.
- Фоновые задачи изображения живут в памяти, переживают закрытие WebSocket и
  отменяются при остановке приложения; очереди/повторов для ComfyUI нет.
- Долговременная память не имеет отдельного UI-индикатора; доступен только
  read-only endpoint `/api/sessions/{session_id}/memory`.
- Обновление памяти использует тот же 4B CPU-сервер KoboldCpp. При слишком
  малом `LRS_SUMMARY_EVERY_MESSAGES` частота дополнительных запросов растёт
  (по умолчанию — раз в 8 сообщений).
- `launcher.py` не запускает KoboldCpp и ComfyUI; он только проверяет их
  порты и печатает подсказки.
- `hardware.py` рассчитывает размещение только для LLM и ComfyUI; BooruNL не
  имеет отдельного поля в профиле и не входит в их VRAM-бюджет. По умолчанию
  BooruNL работает на CPU (`BOORUNL_NGL=0`); его GPU-режим не учитывается
  детектором.
- Модели не загружаются автоматически; `.env` не читается автоматически.
- Параметры ComfyUI (`COMFY_WIDTH`, `COMFY_HEIGHT`, `COMFY_STEPS`,
  `COMFY_RANDOM_SEED`) задаются только через env; элементов управления в UI
  для них нет.
- Файл аватара при удалении персонажа остаётся на диске (удаляются только
  запись в БД, сессии и сообщения).
- Нет встроенной модерации контента; см. следующий раздел.

## 13. Безопасность и допустимое использование

Проект предназначен для **локального персонального использования**. Он не
имеет аутентификации и не должен публиковаться в интернете или
использоваться как многопользовательский сервис без дополнительной защиты.

- Все персонажи и участники ролевых/визуальных сцен должны быть
  совершеннолетними (**18+**); допустим взрослый/mature-контент в рамках
  локальных законов и правил пользователя.
- Не создавайте, не сохраняйте и не распространяйте сексуализированный
  контент с несовершеннолетними, контент без согласия, материалы с реальными
  людьми без их согласия, а также любой иной запрещённый или вредоносный
  контент.
- Не распространяйте скачанные веса моделей и прочие локальные артефакты;
  соблюдайте лицензии и условия использования моделей, кода, workflow и
  бинарников.
- В приложении нет встроенных content-фильтров или модерации. Ответственность
  за вводимые промпты, сгенерированные ответы и изображения, а также за их
  дальнейшее использование лежит на пользователе.
- Все данные (SQLite, аватары, изображения, логи) остаются локальными. Не
  передавайте чужие персональные данные и не используйте систему для
  причинения вреда.

## 14. Менеджер моделей и движков

Отдельное desktop-приложение `model_manager.py` (CustomTkinter, тёмная тема)
упрощает поиск/скачивание GGUF-моделей с Hugging Face и запуск локальных
движков с портами из `config.json`. Оно не заменяет `launcher.py` и не
изменяет существующий RP-чат; FastAPI-движок менеджер запускает из соседнего
`main.py`.

Установите зависимости в то же Python-окружение, где работает Local Roleplay
Studio (в нём уже должен быть установлен FastAPI):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-model-manager.txt
```

Если окружение уже создано, достаточно второй команды:

```powershell
python -m pip install -r requirements-model-manager.txt
```

`requirements-model-manager.txt` добавляет `customtkinter`,
`huggingface_hub`, `tqdm`, `pywebview`, `pystray`, `pillow` и `psutil`.
PyTorch не нужен и в зависимости менеджера не входит. Для приватных или
gated-репозиториев Hugging Face
используйте `HF_TOKEN` или `huggingface-cli login`.

Запуск:

```powershell
python model_manager.py
```

В верхней части окна менеджера расположены две основные кнопки:
**Открыть студию / Open Studio** и **Авто-установка / Auto-install**.
«Открыть студию» проверяет `/health` FastAPI на настроенном порту, при
необходимости запускает сервер и открывает `Local Roleplay Studio` в
нативном окне pywebview (1400×900). Окно pywebview работает в отдельном
дочернем процессе: так его цикл событий не блокирует Tk и не конфликтует с
ним. «Авто-установка» запускает `bootstrap.py` в фоновом потоке и выводит
ход установки в журнал на вкладке «Движки»; во время установки кнопки
движков и Studio блокируются.

В настройках появились переключатели «Сворачивать в трей при закрытии» и
«Останавливать движки лаунчера при закрытии студии». В меню трея есть
Show Manager, Open Studio, Stop All и Quit. Если backend трея недоступен,
приложение продолжает работать без него и не скрывает окно в никуда.

При первом запуске используется `config.json` рядом с приложением; если файла
нет, он создаётся с портами KoboldCpp (`5001`), llama-server/BooruNL (`5002`),
ComfyUI (`8188`), FastAPI (`8000`), путями к исполняемым файлам и моделям и
языком интерфейса (`ru`/`en`). При старте
приложение проверяет занятость каждого порта, предлагает и сохраняет
следующий свободный порт. Если движок уже был запущен вами отдельно, его порт
тоже считается занятым; остановите старые сервисы, если менеджер должен
управлять именно ими.

На вкладке **Поиск моделей** можно искать GGUF с фильтрами по диапазону
параметров (`min:0,max:8B`), языку-тегу и сортировке, выбрать репозиторий,
посмотреть `.gguf`-файлы, указать целевую папку и движок (RP LLM или BooruNL)
и скачать выбранную квантизацию. После успешной загрузки приложение
спрашивает подтверждение и обновляет соответствующий путь модели. Загрузка и
поиск идут в фоновых потоках, поэтому окно не блокируется.

На вкладке **Движки** показаны порт, статус и кнопки Start/Stop для всех
четырёх движков, а также Start All/Stop All и журнал вывода процессов.
Процессы запускаются без консольного окна (`CREATE_NO_WINDOW` на Windows).
Каждый движок получает отдельный временный каталог, который удаляется после
остановки; это нужно для распаковки PyInstaller-сборки KoboldCpp и для
Python-движков, которым может быть недоступен системный `%TEMP%`. Для
ComfyUI корень проекта дополнительно исключается из `PYTHONPATH`, чтобы
`comfy_api.py` Local Roleplay Studio не перекрывал пакет `comfy_api` самого
ComfyUI.
FastAPI получает `LRS_HOST`, `LRS_PORT` и адреса KoboldCpp/BooruNL/ComfyUI,
построенные из текущих портов, поэтому после запуска веб-интерфейс доступен по
адресу `http://127.0.0.1:<порт FastAPI>/`.

Во вкладке **Настройки** редактируются порты и пути; язык переключается в
правом верхнем углу. Для запуска с альтернативным файлом конфигурации:

```powershell
python model_manager.py --config C:\path\to\config.json
```

## 15. Быстрый старт для пользователя

Ниже — сценарий для готовой Windows-сборки `LocalRoleplayLauncher`.
Устанавливать Python, pip или PyTorch на машине пользователя не требуется.

1. **Скачайте и распакуйте релиз.** Нужна папка
   `LocalRoleplayLauncher` целиком (exe, `_internal`, `static`, `workflows`
   и остальные файлы). Распакуйте её в каталог, доступный для записи,
   например `C:\LocalRoleplayStudio\`. Не запускайте exe из архива и не
   переносите один exe без остальных файлов папки.
2. **Запустите `LocalRoleplayLauncher.exe`.**
3. **Первый запуск.** Пока рядом нет `tools/.bootstrap.json`, менеджер
   автоматически запускает **Авто-установку** в фоне. В журнале на вкладке
   «Движки» видны этапы и проценты загрузки:
   - `uv` берётся из `PATH`, а если его нет — скачивается из GitHub в
     `tools/uv/uv.exe`;
   - создаётся `.venv` с Python 3.12 и устанавливаются оба файла
     зависимостей (`requirements.txt` и `requirements-model-manager.txt`);
     при недоступности uv используется резервный запуск
     `sys.executable -m venv`;
   - определяется GPU-бэкенд: `cuda` для NVIDIA, `vulkan` для подходящей
     AMD/Intel-карты, иначе `cpu`;
   - KoboldCpp и llama.cpp выбранного бэкенда скачиваются в `tools/`, а их
     пути записываются в `config.json`.

   Для первого запуска нужен интернет. Загрузки занимают несколько сотен
   мегабайт; для `cuda` — более 1,4 ГБ. После успешной установки менеджер
   сам открывает окно **Local Roleplay Studio**. При следующих запусках
   используйте кнопку **Открыть студию**.
4. **Открыть студию.** Кнопка **Открыть студию / Open Studio** проверяет
   FastAPI на порту из `config.json`, при необходимости запускает его и
   открывает Studio в нативном окне 1400×900. Если сервер уже запущен и
   отвечает на `/health`, он переиспользуется. Ручной браузер и консоль не
   нужны.
5. **Модели и движки.** Авто-установка скачивает движки, но не модели:
   GGUF-файлы найдите и скачайте на вкладке **Поиск моделей** (или укажите
   пути к уже существующим файлам в **Настройках**), затем запустите
   нужные движки кнопками **Start** / **Start All** на вкладке **Движки**.
6. **ComfyUI устанавливается отдельно.** Авто-установка его не скачивает;
   при желании она только обнаруживает уже установленный ComfyUI. Установите
   ComfyUI самостоятельно, а в **Настройках** укажите его `main.py` или
   `.bat`/`.cmd` в поле «ComfyUI (main.py или .bat)» и порт (по умолчанию
   `8188`). Без этого RP-чат и BooruNL работают, но генерация изображений
   недоступна.
7. **Трей.** По умолчанию закрытие окна менеджера сворачивает его в трей.
   В меню значка: **Show Manager**, **Open Studio**, **Stop All**, **Quit**;
   `Quit` полностью завершает лаунчер и открытое окно Studio. Снимите
   переключатель «Сворачивать в трей при закрытии», если хотите, чтобы
   крестик завершал приложение. Переключатель «Останавливать движки
   лаунчера при закрытии студии» (по умолчанию выключен) останавливает
   запущенные лаунчером серверы после закрытия окна Studio.

Кнопка **Авто-установка / Auto-install** доступна и позже — для повторной
проверки или восстановления окружения. Перед её ручным запуском остановите
движки и закройте Studio. Параметр `gpu_backend` в `config.json` можно
поставить в `auto`, `cuda`, `vulkan` или `cpu`, если нужно переопределить
автоопределение.

Ручной запуск из исходников остаётся прежним: `py main.py`,
`py launcher.py` и `py model_manager.py` работают как раньше. В исходниках
первичная авто-установка не запускается сама — для неё есть кнопка
**Авто-установка**.

## 16. Сборка Windows-лаунчера

Сборка выполняется в Python-окружении с установленными зависимостями:

```powershell
py -m pip install -r requirements-build.txt
py build_launcher.py
```

Скрипт использует PyInstaller в режиме **onedir** и создаёт
`dist/LocalRoleplayLauncher/LocalRoleplayLauncher.exe`. Вместе с exe в
папку релиза копируются `_internal`, `config.json`, `static/` (без
`static/avatars/`), `workflows/default_workflow.json`, исходники FastAPI,
менеджер и requirements-файлы. Пользовательские `data/`, `logs/`, модели
`.gguf`/`.safetensors`, аватары и `.venv` в сборку не попадают; скрипт
проверяет это после сборки.

В `config.json` релиза пути к моделям и движкам пустые: при первом запуске
их заполнит `bootstrap.py`. В скрытые импорты входят `customtkinter`,
`webview`, `huggingface_hub`, `pystray`, `PIL`, `pythonnet`, `clr_loader`,
`psutil` и модули менеджера (`bootstrap`, `config_manager`,
`engine_launcher`, `hf_client`, `hardware`). PyTorch в сборку и в
зависимости не входит.

### 16.1 Сборка единого Windows-инсталлятора (`LocalRoleplayStudioSetup.exe`)

Чтобы упаковать приложение в один установочный `.exe` для пользователей Windows:

```powershell
py build_installer.py
```

Скрипт соберёт `dist/LocalRoleplayLauncher`, упакует его внутрь
`installer_wizard.py` и создаст единый файл
`dist/LocalRoleplayStudioSetup.exe` с мастером установки (выбор папки,
выбор GPU-бэкенда `auto` / `cuda` для NVIDIA RTX / `vulkan` / `cpu`, создание
ярлыков, регистрация деинсталлятора в «Установленных приложениях» Windows).
Также в корне проекта лежит `installer.iss` для сборки через Inno Setup.

### 16.2 Запуск автотестов

```powershell
python -m unittest discover -s tests -v
```
