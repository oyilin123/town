# Sim Village (AI Town)

A life-sim web game. You live in a small autumn town, talk to the residents by typing (or by voice), and
they answer in character, remember you, and get on with their own lives. In **god mode** you type a
sentence and the town changes: new roads, new buildings, new neighbours.

| The town | Inside a tavern | Blackjack at its table |
|---|---|---|
| ![map](docs/town_preview.png) | ![tavern](docs/screenshots/tavern.jpg) | ![blackjack](docs/screenshots/blackjack.jpg) |

## 中文说明

**模拟村庄**是一个用 AI 驱动居民的小镇生活游戏。

- **聊天**：在下面的输入框打字，或点麦克风说话。居民按自己的性格回答，也会记得你说过、做过的事。
- **过日子**：33 个居民有自己的家、工作、作息、朋友和对头；会恋爱结婚，也会生病去世，有葬礼。你要吃饭、睡觉、挣钱，饿久了会输。
- **上帝模式**：把输入框切到 God，打一句话，例如"往西延伸一条路，在路旁盖一个酒馆，搬来三个新居民"。
- **小游戏**：进酒馆，点绿色牌桌，和在场的居民打二十一点。
- **存档**：每个账号有自己的一座小镇，互不影响。登录后自动存，换账号、换电脑登录都能接着玩。
- **自带 AI**：点 🤖 填自己的 Claude 或 Gemini 密钥（只存在浏览器里）；不填也能玩，居民会用现成的台词。

本地运行：看下面的 "Run locally"，一条命令即可，不需要 Google 账号。

## What is in it

- **33 residents, 33 places** in the starting town (Maple Creek), three of them children who go to school.
  Everyone has a home, job, temperament, daily plan, friends and rivals.
- **Conversation** through an LLM or, without a key, through keyword rules. The model only proposes; Python
  checks and applies every action. How that works: [docs/ai-pipeline.md](docs/ai-pipeline.md).
- **Memory:** what residents remember about you and each other, and what they pass on.
- **God mode**, grounded with retrieval (RAG) on the game's own rules and measured in [evals/god](evals/god).
- **A life of your own:** needs, money, backpack, shops, work shifts, friendship, love and marriage.
- **Places to go into:** rooms, a park, pool, farm, square, festival ground and cemetery, with things to sit on and use.
- **Festivals, weather, funerals, music**, and **blackjack** in first person.
- **Saves:** one town per account.

## How it is built

```
browser   app/templates, app/static/js      map, rooms, animation, card table, voice input
   ↓ JSON API (docs/api.md)
Flask     app/api.py                        one request = one checked change
   ├─ brain.py, rag.py                      LLM providers (rules / Claude / Gemini), retrieval
   ├─ god.py, godworld.py, townmap.py       god commands → roads, houses, people; walking graph
   ├─ life.py, routine.py, social.py …      needs, days, friendships, memories, stories, love
   └─ cards.py                              blackjack
   ↓ Repository interface
Memory (tests) · Local file (your computer) · Firestore (cloud)
images and sound: app/static/assets ──upload──► Cloud Storage
```

| Document | About |
|---|---|
| [docs/api.md](docs/api.md) | every endpoint and the game rules behind it |
| [docs/ai-pipeline.md](docs/ai-pipeline.md) | prompt, retrieval, schema, validation, measurements |
| [docs/characters.md](docs/characters.md) | adding people, their sprites and poses |
| [docs/buildings.md](docs/buildings.md) | what each building is for |
| [docs/schema.md](docs/schema.md) | the database |

### Saves

| Where it runs | Where saves are |
|---|---|
| `main.py` on your computer | `.local_save/saves.json` (`LOCAL_SAVE` in the environment picks another file, one per server) |
| App Engine | Firestore, `users/<username>` |
| Tests | memory only |

The save file holds password hashes, so it is ignored by git. A town is stored compressed, because one Firestore
document can hold at most 1 MiB. `tests/strict_repo.py` checks saves against Firestore's rules without a network.
Guests have no account: their game lives in the browser session.

The starting town is data: [data/world_seed.json](data/world_seed.json). `tests/test_layout.py` checks it
(no overlaps, every place reachable on foot).

Cloud version: https://ai-town-dot-project-12b43069-ce6d-4297-80b.uc.r.appspot.com (**an earlier version** until the next deploy).

## Add an NPC
Write a JSON file like [data/new_npcs/example.json](data/new_npcs/example.json), then:
```powershell
.\.venv\Scripts\python.exe scripts\add_npc.py data\new_npcs\lily.json --avatar D:\flow_assets\lily.png
```
It validates the NPC (home / schedule places exist, times in order, relationships point to real NPCs),
cuts out and uploads the avatar, writes the NPC + relationships to Firestore and to `world_seed.json`.
Without `--avatar` a placeholder sprite is drawn. Then run `scripts\make_flow_prompts.py` to get its Flow prompt.

## 1. Run locally (no Google Cloud needed)

Python 3.12.
```powershell
git clone https://github.com/oyilin123/town.git
cd town
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest
.\.venv\Scripts\python.exe main.py
```
Open http://127.0.0.1:8080, register, and the map appears. Towns are kept in `.local_save/saves.json` (as long as
`REPO_BACKEND` in `.env` is `memory`, the default).
To make an account an admin, set `ADMIN_USERS=<username>`.

Tests: `.\.venv\Scripts\python.exe -m pytest -q`

## Current cloud setup (already done)

| Item | Value |
|---|---|
| Project | `project-12b43069-ce6d-4297-80b` (My First Project) |
| Firestore database | `ai-town` (Native mode, nam5). The project's `(default)` database is in **Datastore mode** (used by the earlier demo), so it cannot be used with the Firestore API; a separate named database was created instead and the demo's data is untouched. |
| Bucket | `gs://ai-town-assets-12b43069` (us-central1, public read) |
| Local credentials | `gcloud auth application-default login` (no key file) |

Note: Firestore's free tier only covers the `(default)` database, so `ai-town` is billed per use (a few cents a month at this scale).

The sections below describe how to do the same setup from scratch.

## 2. Set up Firebase / Firestore (manual, one time)

1. Go to https://console.firebase.google.com → **Add project**. You can pick your existing Google Cloud project here, so Firebase and App Engine share one project. Note the **Project ID**.
2. Left menu → **Build → Firestore Database → Create database** → choose **Production mode** → location **nam5 (us-central)** (pick it once; it can't be changed later).
3. Local credentials — easiest: install the Google Cloud CLI and run `gcloud auth application-default login`. Alternatively create a key: Google Cloud Console → **IAM & Admin → Service Accounts** → **Create service account** (e.g. `ai-town-dev`) → role **Cloud Datastore User** and **Storage Object Admin** → open it → **Keys → Add key → JSON**. Save it as `D:\ai-town\service-account.json`. **Never commit this file** (already in `.gitignore`).

## 3. Set up the Cloud Storage bucket (manual, one time)

1. Google Cloud Console → **Cloud Storage → Buckets → Create**.
2. Name: globally unique, e.g. `<project-id>-assets`. Location: **us-central1** (Region). Storage class: Standard.
3. Access control: **Uniform**. Uncheck **"Enforce public access prevention"**.
4. After it is created → **Permissions → Grant access** → principal `allUsers`, role **Storage Object Viewer**. This makes the game images publicly readable (needed so the browser can load them by URL). Only put game art in this bucket.

## 4. Connect the app

```powershell
copy .env.example .env
```
Edit `.env`: `GCP_PROJECT`, `FIRESTORE_DATABASE`, `GCS_BUCKET`, a random `SECRET_KEY`. Keep `REPO_BACKEND=memory` for now.

```powershell
.\.venv\Scripts\python.exe scripts\upload_assets.py
.\.venv\Scripts\python.exe scripts\seed_firestore.py
```
The first uploads `app/static/assets/**` to the bucket; the second creates the Firestore collections and writes the bucket URLs into `image_url` / `avatar_url`.

Then set `REPO_BACKEND=firestore` in `.env` and run `main.py` again. Images now load from `storage.googleapis.com`, and new users are saved in Firestore (check the Firebase console → Firestore → `users`).

## 5. Replace the placeholder art with Google Flow images

1. Open [docs/flow_prompts.md](docs/flow_prompts.md) (regenerate with `scripts\make_flow_prompts.py`). It has one prompt,
   aspect ratio and file name per image, all in the same style.
2. Generate in Google Flow, rename each download to the file name in the list, put them all in one folder.
3. Run:
```powershell
.\.venv\Scripts\python.exe scripts\import_flow_images.py D:\flow_assets --upload
```
It removes the white background, crops, fits each building to its lot (bottom-aligned so the door meets the path),
sizes sprites to 128×192, uploads to the bucket and rewrites the URLs in Firestore. Image URLs carry a content
hash (`?v=…`), so browsers show the new art immediately.

The **map background is drawn by `scripts/make_placeholder_assets.py` from the road layout**, so buildings always line up.
For the Flow look, add `grass.png` / `road.png` textures (prompts are in the list) and they are tiled in.

## 6. Deploy to App Engine

Install the Google Cloud CLI (https://cloud.google.com/sdk/docs/install), then:
```powershell
gcloud auth login
gcloud config set project <project-id>
```
`app.yaml` deploys the separate service `ai-town` (the earlier demo keeps the `default` service).
Create `env_secret.yaml` (git-ignored) containing:
```yaml
env_variables:
  SECRET_KEY: "<random string>"
```
then:
```powershell
gcloud app deploy app.yaml
```
On App Engine no key file is needed: the default service account is used. Set a budget alert first (Billing → Budgets & alerts, e.g. $5).

## Credits

Music: mostly Kevin MacLeod ([incompetech.com](https://incompetech.com)), CC BY 4.0; one recording by Laurens Goedhart,
CC BY 3.0; the rest public domain or CC0 (Musopen). Title, composer, performer, licence and source of every track are in
[app/static/assets/music/music.json](app/static/assets/music/music.json) and in the game under "Music credits".
Pictures were generated with Google Flow and Gemini, then cut and assembled by the scripts in `scripts/`.
