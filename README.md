<div align="center">
  <img src="static/mark.svg" width="84" alt="Muse logo" />
  <h1>Muse</h1>
  <p><strong>Self-Hosted Music Streaming Platform &amp; Multi-Stage Neural Recommendation Engine</strong></p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" />
    <img src="https://img.shields.io/badge/Flutter-3.x-02569B?style=flat-square&logo=flutter&logoColor=white" alt="Flutter" />
    <img src="https://img.shields.io/badge/RecSys_Core-Pure_Stdlib_(%3C150MB_RAM)-E63946?style=flat-square" alt="Pure Stdlib RecSys" />
    <img src="https://img.shields.io/badge/Audio_ML-CLAP_%7C_EffNet_%7C_MERT-111110?style=flat-square" alt="Audio ML" />
    <img src="https://img.shields.io/badge/SQLite-WAL-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite WAL" />
    <img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker Compose" />
  </p>
  <p>
    <a href="#mobile--interactive-map-ui">Mobile &amp; Map UI</a> &middot;
    <a href="#system-architecture">Architecture</a> &middot;
    <a href="#recommendation-engine-recsys-v2">RecSys Models</a> &middot;
    <a href="#offloaded-gpu-audio-pipeline">GPU Audio Worker</a> &middot;
    <a href="#media-sourcing--caching">Media Pipeline</a> &middot;
    <a href="#quick-start">Quick Start</a>
  </p>
</div>

<br />

<p align="center">
  <img src="design/mobile/preview.png" alt="Muse Mobile UI — Listen, Queue, and Library" width="92%" />
</p>

<p align="center">
  <em>Muse Mobile (Flutter) in Monolith dark UI: Now Playing with waveform scrubber &amp; live vibe steering, dynamic Queue with source dividers, and Library.</em>
</p>

---

## Overview

**Muse** is a personal, self-hosted music streaming server and recommendation system designed to deliver commercial-grade personalization without paid APIs, cloud lock-in, or heavy server hardware.

The system splits **online serving** from **heavy audio representation learning**:

- **Low-Memory Production Server (`< 150 MB` RAM):** Runs on Flask + Waitress + SQLite (WAL). The entire multi-stage recommendation engine — Personalized PageRank, Bayesian Thompson-Sampling Contextual Bandit, a 2-tower Sequential Neural Attention network, Spherical K-Means++, Power-Iteration PCA, and MMR diversification — is implemented in **pure Python stdlib** with zero NumPy/PyTorch runtime dependencies.
- **Offloaded Cloud GPU Feature Pipeline:** Heavy audio foundation models (`CLAP`, `Essentia / Discogs-EffNet`, `MERT`, `UMAP`) run asynchronously on free Kaggle `2x Tesla T4` GPUs (scheduled every 3 days via GitHub Actions) or locally on CPU, syncing compact `float16` embeddings and 7-axis mood vectors through Google Drive (`rclone`).
- **Cross-Platform Clients:** Native **Flutter** app for Android & iOS (with system media notifications and persistent sessions) plus a **Monolith Web UI** featuring an interactive 2D cover-art recommendation map.
- **Zero-Paywall Multi-Source Media Resolution:** Aggregates SoundCloud, YouTube Music, YouTube, OpenSubsonic, Openverse, Jamendo, ListenBrainz, and cloud/local folders with smart version matching, single-flight on-demand downloading, and an LRU disk cache that automatically promotes liked tracks to permanent storage.

---

## Mobile & Interactive Map UI

### Flutter Mobile Client (Android & iOS)

| Now Playing &amp; Live Steering | Dynamic Queue | Library &amp; Collections |
| :---: | :---: | :---: |
| <img src="mobile/preview/listen.png" width="250" alt="Muse Mobile Listen" /> | <img src="mobile/preview/queue.png" width="250" alt="Muse Mobile Queue" /> | <img src="mobile/preview/library.png" width="250" alt="Muse Mobile Library" /> |
| Waveform scrubber, Flow mode selector, live vibe steering chip, and instant feedback (`like`, `skip`, `more`, `less`). | Source-grouped queue (`Flow`, `Explore`, playlists), shuffle remaining, play-next, and live queue rebalancing. | Playlists with mosaic covers, albums, artists, tracks, search, history, and full settings. |

### Interactive 2D Cover-Art Recommendation Map

Every track in the library is projected into a 2D semantic-acoustic space (via **UMAP** on CLAP/EffNet embeddings, with a pure-Python **centered sparse Power-Iteration PCA** fallback). Users can explore genre clusters visually, filter by artist density, and click tracks to draw a custom listening route (`1 → 2 → 3`) directly into the playback queue.

<p align="center">
  <img src="design/map/references/current/desktop.png" alt="Muse Interactive 2D Cover-Art Map — Desktop" width="92%" />
</p>

<p align="center">
  <img src="design/map/references/current/phone.png" alt="Muse 2D Map — Mobile" width="38%" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="design/map/references/current/filter.png" alt="Muse 2D Map — Mobile Filter Sheet" width="38%" />
</p>

---

## System Architecture

Muse separates latency-sensitive streaming and online ranking on a lightweight VPS from batch GPU audio representation learning:

```mermaid
flowchart TB
    subgraph Clients["Clients (Cross-Platform)"]
        Mobile["Flutter Mobile App\n(Android / iOS, just_audio,\nMedia Controls)"]
        Web["Monolith Web UI\n(HTML Audio, Media Session,\nInteractive 2D Cover Map)"]
    end

    subgraph Server["Muse VPS Server — Flask + Waitress + SQLite WAL (<150 MB RAM)"]
        API["HTTP API & Auth\n(app.py, muse/routes.py)"]
        RecSys["RecSys v2 Core (Pure Stdlib)\n(engine.py, recsys_v2.py, neural_seq.py)"]
        Media["Media Pipeline & Job Queue\n(providers.py, matching.py, jobs.py,\nstream.py, covers.py)"]
        Cache["Storage & LRU Cache\n(cache.py: data/cache/ -> data/files/)"]
        Enricher["Background Enricher\n(enricher.py: ListenBrainz,\nLast.fm, YTMusic Graph)"]
        GDriveSync["Cloud Archive Sync\n(gdrive.py via rclone)"]
        DB[("SQLite WAL\nwave.db\n(tracks, events, links,\nembeddings, bandit_state)")]
    end

    subgraph Compute["Offloaded Audio ML Compute (Kaggle 2x T4 / Local CPU)"]
        GHA["GitHub Actions Cron\n(Every 3 days)"]
        Worker["Audio Feature Worker\n(worker/audio_worker.py)"]
        Models["CLAP 512-d + EffNet +\nMERT + UMAP 2D + DSP"]
        VibeSrv["Optional Live Text Vibe Server\n(LOCAL_VIBE_URL /encode)"]
    end

    GDrive[("Google Drive\nAudio Archive &\nJSONL v2 Deltas")]
    Sources["External Catalogs\nSoundCloud · YTMusic · YouTube\nOpenSubsonic · Openverse · Jamendo"]

    Mobile <-->|HTTPS / JSON / Audio Stream| API
    Web <-->|HTTPS / JSON / Audio Stream| API
    API --> RecSys
    API --> Media
    API -.->|Optional free-text vibe| VibeSrv
    RecSys <--> DB
    Media <--> DB
    Media <--> Cache
    Media <--> Sources
    Enricher <--> DB
    Enricher <--> Sources
    GDriveSync <--> DB
    GDriveSync <-->|pending_audio.json /\nfeatures_delta.jsonl| GDrive
    GHA -->|Trigger kernel| Worker
    Worker <-->|rclone batches| GDrive
    Worker --> Models
    Worker -.->|Direct push /api/features| API
```

### Architectural Decisions

| Concern | Solution | Why |
| :--- | :--- | :--- |
| **VPS Memory Budget** | Pure Python stdlib ML (`math.sumprod`, `struct` `float16` blobs, sparse dicts) | Runs comfortably in a `1 GB` Docker container (`< 150 MB` RSS) without PyTorch/NumPy overhead. |
| **Heavy Audio Inference** | Asynchronous Kaggle `2x Tesla T4` worker synced via `rclone` + Google Drive | Free `30 GPU-hrs/week` for CLAP/EffNet/MERT/UMAP while keeping the VPS stateless with respect to ML runtimes. |
| **Audio Storage Economics** | Unified LRU cache (`data/cache/`) + auto-promotion of liked tracks to `data/files/` | Bounded disk footprint (`WAVE_CACHE_MB`), while favorite tracks are never evicted and remain instantly playable. |
| **Cold-Start & Discovery** | Polite background enricher building a heterogeneous track/artist/tag graph + candidate pool (`candidate=1`) | Recommends and streams tracks the user has never imported locally, resolving audio on demand via single-flight jobs. |

---

## Recommendation Engine (`RecSys v2`)

Muse generates personalized **Flow** queues through a 6-stage ranking pipeline (`engine.py` + `muse/recsys_v2.py` + `muse/neural_seq.py`):

```mermaid
flowchart LR
    Pool["Catalog & Discovery Pool\n(Local + candidate=1)"]
    Filter["1. Hard Filters\n(Year, Genre, Language,\nVocals, AI-filter, Cooldown)"]
    Signals["2. 10-Signal Extraction\n(Sound, Taste, Lists, Related,\nSession, Mood, Social,\nPPR Graph, Cluster, Neural)"]
    Bandit["3. Contextual Bandit\n(Bayesian Linear Thompson\nSampling + Time-of-Day)"]
    Rocchio["4. Live Steering\n(Rocchio u+ / u- Contrastive\nSession Adjustment)"]
    MMR["5. MMR Diversification\n(Redundancy Penalty, Artist\nSpacing, Smooth Transitions)"]
    Queue["6. Live Rebalancing\n(Real-time Tail Re-ranking\non Skip / Like / Boost)"]

    Pool --> Filter --> Signals --> Bandit --> Rocchio --> MMR --> Queue
```

### Core Models Explained

#### 1. Pure-Python Sequential Neural Recommender (`muse/neural_seq.py`)
A compact two-tower neural sequence model trained directly on the VPS with analytical backpropagation and Adam (`< 5 MB` RAM, ~2–4 ms inference across 5,000 tracks):
- **Multi-Modal 40-d Input Sketch:** Projects each track into a unified L2-normalized space combining **20-slot CountSketch** audio embeddings (`CLAP` / spectral), **7-axis centered mood vectors**, and **13-slot `blake2b` signed feature-hashed semantic tokens** (artist, tags, genres, themed playlists, top graph neighbors). Both local audio files and unplayed discovery candidates share the same representation.
- **Item Tower:** 2-layer Residual SiLU MLP ($\mathbb{R}^{40} \to \mathbb{R}^{28} \to \mathbb{R}^{20}$, L2-normalized) with a skip projection.
- **Context Tower:** Causal Scaled Dot-Product Attention over the listener's recent interaction sequence with exponential recency decay, cyclic time-of-day conditioning ($\sin/\cos(\text{hour})$, weekend), signed action gates (`more/boost: +1.25`, `like: +1.05`, `repeat: +0.90`, `finish: +0.68`, `skip: -0.58`, `less: -0.82`, `dislike: -1.05`), and a 2-layer Residual SiLU head.
- **Training Regime:** Cold-start pretraining on themed playlist sequences and 2-hop similarity graph chains, followed by chronological event fine-tuning with hard session negatives (nearby skipped/disliked tracks).

#### 2. Heterogeneous-Graph Personalized PageRank (`PersonalizedPageRank`)
Builds a sparse multi-relation graph uniting five edge types:
- `track ↔ artist ↔ similar_artist` (`artist_links`)
- `track ↔ playlist` (weighted by $1/\sqrt{|P|}$, with generic mega-playlists like *"Favorites"* downweighted to `0.15x`)
- `track ↔ track` (bidirectional ListenBrainz & YTMusic similarity `links`)
- `track ↔ tag` (TF-IDF weighted from `track_tags` + inline genres)
- `track ↔ album` (for multi-track albums)

Runs 12 sparse power iterations ($\alpha = 0.22$) in `< 20 ms`, with log-calibration anchored on non-seed tracks so seeds do not compress candidate scores.

#### 3. Bayesian Linear Thompson-Sampling Contextual Bandit (`ContextualBandit`)
Balances exploitation of proven signals against exploration across 14 dimensions: the **10 ranking signals** (`sound`, `taste`, `lists`, `related`, `session`, `mood`, `social`, `graph`, `cluster`, `neural`) plus intercept and cyclic time-of-day context ($\sin/\cos(\text{hour})$, weekend).
- Missing signals are explicitly centered at `0.0` (neutral) rather than imputed with bias.
- Feedback triggers an exact rank-1 **Sherman-Morrison** Gaussian posterior update $(\mu, \Sigma)$ persisted in SQLite (`bandit_state`).
- At serve time, weights are sampled via $\theta \sim \mathcal{N}(\mu, \beta^2 \Sigma)$ using pure-Python **Cholesky decomposition**, where $\beta$ scales with the user's exploration slider.

#### 4. Rocchio Contrastive Live Session Steering (`SessionSteering`)
Tracks immediate session intent (likes, boosts, skips, dislikes) with exponential recency decay to form positive attractor ($u^+$) and negative repeller ($u^-$) prototypes across CLAP embeddings, tags, artists, and all 7 mood axes (`aggressive`, `sad`, `happy`, `relaxed`, `energy`, `valence`, `bpm_norm`). When a user reacts mid-session, `rebalance_queue` re-ranks the upcoming queue tail immediately without restarting playback.

#### 5. Multi-Interest Taste Clustering & 2D Song Map (`build_vibes`)
Listeners rarely have a single monolithic taste. Instead of averaging a user's library into one centroid, Muse runs deterministic **Spherical K-Means++** over L2-normalized multi-modal track vectors to discover distinct taste clusters (*"My Vibes"*). Candidates are matched against the listener's top clusters (`0.8 * best + 0.2 * second_best`). For the interactive 2D map, coordinates come from GPU **UMAP 2D** when available, seamlessly falling back to pure-Python centered sparse **Power-Iteration PCA**.

#### 6. MMR Diversification & Smooth Transitions (`mmr_select`)
Greedy **Maximal Marginal Relevance** selects the final queue by trading off relevance against pairwise artist, tag, and acoustic similarity, enforcing artist spacing constraints, novelty targets across modes (`mix`, `new`, `forgotten`, `venture`), and smooth track-to-track transitions.

---

## Offloaded GPU Audio Pipeline

The decoupled worker (`worker/audio_worker.py` + `kaggle_worker/run_muse_gpu.py`) runs outside the VPS and produces versioned **JSONL v2** deltas ingested via `POST /api/features` or synced automatically from Google Drive:

| Extractor | Output | Notes |
| :--- | :--- | :--- |
| **CLAP** (`laion/larger_clap_music_and_speech`) | 512-d L2 embeddings, zero-shot 7-axis `mood_vec`, vocal/genre tags, 8 curated vibe presets | Enables both audio-to-audio similarity and zero-shot text-to-audio vibe matching. |
| **Essentia / Discogs-EffNet** *(optional)* | BPM, dynamics, key, style tags | Complements CLAP with rhythm and production descriptors. |
| **MERT** (`m-a-p/MERT-v1-95M`) *(optional)* | Musical acoustic representations | Enabled via `--models mert`. |
| **DSP Fallback** (`dsp`) | Deterministic 64-d vector (24 log-freq band means + 24 stds + 8 onset-autocorrelation BPM lags + 8 global spectral descriptors) | Pure Python radix-2 FFT; zero ML dependencies, runs anywhere. |
| **2D Map Projection** (`--compute-map`) | `map_x`, `map_y`, `cluster_id` | UMAP 2D + K-Means (with PCA fallback). |

- **Free Cloud Automation:** `.github/workflows/kaggle-audio-worker.yml` bundles `audio_worker.py` into a self-contained Kaggle script kernel and triggers `2x Tesla T4` processing every 3 days (`0 3 */3 * *`).
- **Live Free-Text Vibes (`LOCAL_VIBE_URL`):** Running `worker/audio_worker.py --serve-vibe 127.0.0.1:8769` exposes `/encode` so users can type arbitrary mood prompts (e.g., *"dark cyberpunk in the rain"*) and steer Flow in real time via CLAP cosine similarity.

See [worker/README.md](worker/README.md) for full `rclone`, Kaggle, and local CPU setup instructions.

---

## Media Sourcing & Caching

Muse treats catalog metadata and local audio files independently: a track card can enter the catalog via playlists, imports, or background graph discovery (`candidate=1`), and its audio is resolved automatically on demand.

| Source | Role | Auth / Keys | Storage Behavior |
| :--- | :--- | :--- | :--- |
| **SoundCloud** (`yt-dlp`) | Full audio + covers | None | LRU cache (`data/cache/`), promoted to `data/files/` on like |
| **YouTube Music / YouTube** (`ytmusicapi`, `yt-dlp`) | Audio, covers, similarity graph | Optional cookies (`YTDLP_COOKIES`) | LRU cache; auto-pauses 5 min on rate limits |
| **OpenSubsonic** | Personal media server (`search3` / `download`) | `SUBSONIC_URL`, `SUBSONIC_API_KEY` | Permanent storage (`data/files/`) |
| **Openverse** | CC0 1.0 Wikimedia Commons audio | None | Permanent storage (`data/files/`) |
| **Jamendo** | Direct audio streams | `JAMENDO_CLIENT_ID` | Streamed directly (not written to disk) |
| **ListenBrainz &amp; Last.fm** | Session similarity graph, MBIDs, tags | Optional `LASTFM_API_KEY` | Enriches SQLite graph (`links`, `artist_links`, `track_tags`) |
| **Local / Cloud Folder** (`WAVE_LIBRARY`) | Read-only local or `rclone mount` library | None | Indexed on scan; cached on play/prefetch |

- **Smart Version Matching (`muse/matching.py`):** Filters out live recordings, remixes, covers, slowed/nightcore edits, instrumentals, and 30-second SoundCloud Go+ previews, while preserving manual version overrides.
- **Single-Flight Jobs &amp; Prefetch (`muse/jobs.py`, `static/prefetch.js`):** Persistent SQLite job queue with HTTP 429 exponential backoff, deduplicated on-demand preparation (`POST /api/prepare/<id>`), and configurable lookahead prefetching for the next `N` queue items.
- **Cover Art Pipeline (`muse/covers.py`):** Extracts embedded ID3/MP4 tags or fetches provider artwork, resizes, and writes atomically to `data/covers/` (`/api/cover/<id>`).

---

## Repository Structure

```text
Muse/
├── app.py                     # Flask + Waitress server, auth, API routes, background workers
├── engine.py                  # Recommendation orchestrator, filters, scoring & ranking
├── library.py                 # Catalog schema, metadata parsing, track identity & import
├── trainer.py                 # Optional local SVD + spectral feature trainer
├── muse/
│   ├── recsys_v2.py           # PPR, Thompson-Sampling Bandit, Rocchio Steering, Vibes, PCA, MMR
│   ├── neural_seq.py          # Pure-Python 2-tower Sequential Neural Attention recommender
│   ├── enricher.py            # Polite background MBID, tag, similarity-graph & cover enricher
│   ├── providers.py           # SoundCloud, YTMusic, YouTube, OpenSubsonic, Openverse, Jamendo
│   ├── matching.py            # Strict/smart version matching & filtering
│   ├── jobs.py                # Persistent SQLite search/download queue & single-flight ensure
│   ├── stream.py              # Active stream proxy & HLS manifest handling
│   ├── cache.py               # Unified LRU disk cache + like-to-permanent promotion
│   ├── gdrive.py              # rclone Google Drive audio archiving & feature delta sync
│   ├── covers.py              # Embedded & remote cover extraction/storage
│   ├── audio.py               # Audio validation & yt-dlp/HTTP downloaders
│   └── routes.py              # Source management & signed selection routes
├── mobile/                    # Flutter mobile client (Android & iOS)
│   ├── lib/                   # Player, Queue, Flow, Library, 2D Map, Media Controls, Settings
│   └── preview/               # Mobile UI screenshots
├── worker/                    # Decoupled GPU/CPU audio feature worker (CLAP, EffNet, MERT, DSP)
├── kaggle_worker/             # Self-contained Kaggle 2x T4 runner & kernel metadata
├── static/                    # Monolith Web UI & interactive 2D cover-art map
├── tests/                     # Unit tests, offline RecSys A/B eval, 50k benchmark, Playwright E2E
├── Dockerfile & compose.yaml  # Production container setup (1 GB RAM limit, loopback port)
└── .github/workflows/         # Scheduled Kaggle GPU worker automation
```

---

## Quick Start

### 1. Local Server (Python 3.12+)

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open **[http://127.0.0.1:8765](http://127.0.0.1:8765)**. Without `WAVE_PASSWORD`, access is restricted to loopback (`127.0.0.1`). Data is persisted in `data/` (override via `WAVE_DATA`).

### 2. VPS Deployment (Docker Compose)

Create a `.env` file from `.env.example` with a strong `WAVE_PASSWORD` (and optional `WAVE_HTTPS=1`, `GDRIVE_REMOTE`, `SUBSONIC_URL`, `LASTFM_API_KEY`, `LOCAL_VIBE_URL`):

```bash
cp .env.example .env
docker compose up -d --build
```

The Compose service binds only to `127.0.0.1:8765` (designed to sit behind a TLS reverse proxy such as Nginx/Caddy), caps container memory at `1 GB`, and persists state in a named Docker volume.

### 3. Flutter Mobile App (Android / iOS)

```bash
cd mobile
flutter pub get
flutter run
```

For local USB testing on Android, forward the port with `adb reverse tcp:8765 tcp:8765` and connect to `http://127.0.0.1:8765`. For remote access, use your HTTPS domain. See [mobile/README.md](mobile/README.md) for details.

### 4. Audio Feature Worker (Local CPU / DSP or Kaggle GPU)

```bash
# Zero-dependency deterministic DSP fallback
.venv/bin/python worker/audio_worker.py \
  --db data/wave.db \
  --out data/features_delta.jsonl \
  --models dsp \
  --compute-map

# Full CLAP + EffNet + UMAP 2D (GPU or multi-core CPU)
.worker-venv/bin/python worker/audio_worker.py \
  --db data/wave.db \
  --out data/features_delta.jsonl \
  --device auto \
  --models clap,effnet \
  --compute-map \
  --push-url http://127.0.0.1:8765/api/features
```

---

## Testing & Benchmarks

```bash
# Backend & RecSys unit test suite
.venv/bin/python -m unittest discover -s tests -v

# Offline RecSys v1 vs v2 holdout evaluation (Recall@30, NDCG@30, HitRate@30, Coverage, Latency)
PYTHONPATH=. .venv/bin/python tests/eval_recsys.py

# Synthetic 50,000-track ranking latency & peak RSS benchmark
PYTHONPATH=. .venv/bin/python tests/benchmark.py 50000

# Flutter mobile app static analysis & widget/session tests
cd mobile && flutter analyze && flutter test
```

Playwright end-to-end tests (`tests/sources.cjs`, `tests/mobile.cjs`, `tests/playback.cjs`) additionally verify provider resolution, Media Session playback, queue persistence, and offline/reconnect recovery.

---

<p align="center">
  <sub>UI typography and iconography powered by local <a href="static/Manrope-LICENSE.txt">Manrope</a> and <a href="static/Lucide-LICENSE.txt">Lucide</a>.</sub>
</p>
