# Muse RecSys v2 — Аудио-воркер (GPU Kaggle / локальный CPU / DSP)

Воркер извлекает аудио-признаки для рекомендательной системы **Muse RecSys v2** вне сервера (VPS остаётся на чистом Python stdlib и укладывается в `<150 МБ` RAM):

- **CLAP (`laion/larger_clap_music_and_speech`)** — 512-мерные L2-нормированные эмбеддинги, zero-shot 7 осей настроения (`mood_vec`), теги, вокал и векторы 8 курируемых пресетов (`clap_presets`).
- **Essentia / Discogs-EffNet** *(опционально)* — точный BPM, динамика, тональность и дополнительные теги/эмбеддинги.
- **MERT (`m-a-p/MERT-v1-95M`)** *(опционально, через `--models mert`)* — музыкальные представления.
- **DSP Fallback (`dsp`)** — детерминированный 64-мерный спектрально-ритмический экстрактор без внешних зависимостей (работает даже в чистом `.venv`).
- **2D-карта (`--compute-map`)** — UMAP 2D (если установлен `umap-learn`) или PCA fallback + K-Means `cluster_id`.

---

## 1. Архитектура обмена через Google Drive (`rclone`)

```text
Muse VPS / сервер
  ├─ архивирует аудио -> gdrive:muse/audio/<sha256>.<ext>
  ├─ выгружает список необработанных треков -> gdrive:muse/audio/_meta/pending_audio.json
  └─ забирает готовые фичи <- gdrive:muse/audio/_meta/features_delta.jsonl

Kaggle 2x Tesla T4 GPU (или локальный ноутбук)
  ├─ скачивает pending_audio.json
  ├─ батчами тянет аудио во временную папку (сразу очищает после каждого батча)
  ├─ считает CLAP + EffNet + UMAP + 8 clap_presets
  └─ загружает features_delta.jsonl обратно в Google Drive (и/или пушит на /api/features)
```

---

## 2. Настройка `rclone` для Google Drive

1. Установите `rclone` на компьютере:
   ```bash
   curl https://rclone.org/install.sh | sudo bash
   ```
2. Создайте remote с именем `gdrive`:
   ```bash
   rclone config
   # n -> gdrive -> drive (Google Drive) -> оставьте client_id/secret по умолчанию -> scope 1 -> браузерная авторизация
   ```
3. Проверьте доступ:
   ```bash
   rclone lsd gdrive:
   rclone mkdir gdrive:muse/audio
   ```
4. Скопируйте конфиг в base64 (удобно для Kaggle Secrets и `.env`):
   ```bash
   base64 -w 0 ~/.config/rclone/rclone.conf
   ```
   *(На сервере Muse укажите в `.env`: `GDRIVE_REMOTE=gdrive:muse/audio` и при необходимости `GDRIVE_RCLONE_CONF=/path/to/rclone.conf`.)*

---

## 3. Запуск в облаке на Kaggle (бесплатно, 30 GPU-часов/неделю)

Целевой ускоритель: **2x NVIDIA Tesla T4** (`machine_shape: "NvidiaTeslaT4"`).

1. Откройте [kaggle.com/settings](https://www.kaggle.com/settings) -> **API** -> **Create New Token** (получите `username` и `key`).
2. В файле `kaggle_worker/kernel-metadata.json` замените `YOUR_KAGGLE_USERNAME` на ваш логин Kaggle (или оставьте как есть — GitHub Actions подставит `KAGGLE_USERNAME` автоматически).
3. На странице созданного приватного Kernel в Kaggle (Add-ons -> **Secrets**) добавьте секреты:
   - `RCLONE_CONF` — содержимое `rclone.conf` (plain text или base64)
   - `GDRIVE_REMOTE` — например, `gdrive:muse/audio`
   - *(опционально)* `MUSE_URL` — `https://ваш-домен/api/features` (для прямой отправки фич сразу после расчёта)
   - *(опционально)* `MUSE_PASSWORD` — пароль входа в Muse (если включён)
   - *(опционально)* `MUSE_MODELS` — по умолчанию `clap,effnet`
   - *(опционально)* `MUSE_PREVIEWS` — `1`, если нужно добирать 30-сек превью через Deezer/iTunes для треков без аудиофайла
4. Ручной пуш с компьютера (Kaggle `script` kernel загружает только один файл `code_file` — `run_muse_gpu.py`, поэтому перед пушем вшиваем `worker/audio_worker.py` в `EMBEDDED_WORKER_GZ_B64`):
   ```bash
   python3 kaggle_worker/run_muse_gpu.py --bundle worker/audio_worker.py
   kaggle kernels push -p kaggle_worker
   # При желании очистить вшитый base64 из рабочей копии после пуша:
   git checkout -- kaggle_worker/run_muse_gpu.py
   ```

---

## 4. Автозапуск по расписанию через GitHub Actions

Воркфлоу `.github/workflows/kaggle-audio-worker.yml` запускает Kaggle GPU-воркер **каждые 3 дня в 03:00 UTC** (`0 3 */3 * *`), а также доступен для ручного запуска (`workflow_dispatch`).

Добавьте в репозитории GitHub **Settings -> Secrets and variables -> Actions**:
- `KAGGLE_USERNAME` — ваш логин Kaggle
- `KAGGLE_KEY` — API-ключ из `kaggle.json`

---

## 5. Локальный запуск на CPU (например, Ryzen 7 7840HS, 16 потоков)

Воркер автоматически определяет отсутствие CUDA, выставляет оптимальное число потоков `torch.set_num_threads(...)` (до 16 потоков) и работает на CPU.

### Вариант A — с CLAP + UMAP (рекомендуется для качества)
```bash
python3 -m venv .worker-venv
.worker-venv/bin/pip install -r worker/requirements-gpu.txt

# По локальной базе Muse:
.worker-venv/bin/python worker/audio_worker.py \
  --db data/wave.db \
  --out data/features_delta.jsonl \
  --device cpu \
  --models clap,effnet \
  --compute-map

# Или с прямой загрузкой в локальный/удалённый Muse:
.worker-venv/bin/python worker/audio_worker.py \
  --manifest data/pending_audio.json \
  --out data/features_delta.jsonl \
  --device auto \
  --models auto \
  --compute-map \
  --push-url http://127.0.0.1:8080/api/features
```

### Вариант B — быстрый DSP без PyTorch (на базе `.venv` или `.trainer`)
```bash
.venv/bin/python worker/audio_worker.py \
  --manifest data/pending_audio.json \
  --out data/features_delta.jsonl \
  --models dsp \
  --compute-map
```

### Докачка 30-секундных превью (если аудио нет локально и на GDrive)
```bash
.worker-venv/bin/python worker/audio_worker.py \
  --db data/wave.db \
  --out data/features_delta.jsonl \
  --models clap \
  --previews \
  --limit 100 \
  --compute-map
```

---

## 6. Локальный HTTP-сервер свободных текстовых вайбов (`LOCAL_VIBE_URL`)

Чтобы в интерфейсе Muse можно было вводить произвольные текстовые запросы настроения («мрачный киберпанк в дождь», «эпичный оркестр для работы»), поднимите мини-сервер кодирования CLAP:

```bash
.worker-venv/bin/python worker/audio_worker.py --serve-vibe 127.0.0.1:8769 --device auto
```

В `.env` сервера Muse добавьте:
```dotenv
LOCAL_VIBE_URL=http://127.0.0.1:8769
```

Эндпоинты:
- `GET /health` -> `{"ok": true, "model": "..."}`
- `POST /encode` (`{"text": "..."}`) -> `{"vector": [...], "model": "..."}`

---

## 7. Контракт JSONL v2

1. **Заголовок пресетов** (при активном CLAP):
   ```json
   {"type":"clap_presets","model":"laion/larger_clap_music_and_speech","presets":[{"id":"aggressive_metal","name":"Агрессивный метал","prompt":"...","vector":[...]}]}
   ```
2. **Строка трека**:
   ```json
   {"artist":"...","title":"...","tid":42,"model":"clap+effnet","vector":[...],"mood_vec":[0.8,0.1,0.3,0.1,0.9,0.4,0.7],"energy":0.9,"valence":0.4,"bpm":158,"vocals":"Мужской","genre":"metal, rock","tags":[{"tag":"metal","weight":0.92}],"map_x":0.41,"map_y":-0.22,"cluster_id":1,"map_model":"umap:clap+effnet"}
   ```
   Порядок 7 осей `mood_vec` строго фиксирован: `[aggressive, sad, happy, relaxed, energy, valence, bpm_norm]`, все значения в `[0.0, 1.0]`.
