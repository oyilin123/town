# AI 小镇 (AI Town) — baseline

A text-based life-sim web game where NPCs are driven by an LLM (see the design doc).
This baseline has: **register / login**, a **village map** drawn from database data, **Firestore** for game data and **Google Cloud Storage** for images.

```
web (Flask routes, Jinja, Bootstrap, JS)
   ↓
Repository interface ──► MemoryRepository  (local dev / tests, no Google account)
                    └──► FirestoreRepository (real database)
images: app/static/assets (local)  ──upload──►  gs://<bucket>/...  (URL stored in Firestore)
```

Schema: [docs/schema.md](docs/schema.md).

## 1. Run locally (no Google Cloud needed)

```powershell
cd D:\ai-town
.\.venv\Scripts\python.exe main.py
```
Open http://127.0.0.1:8080, register, and the map appears. Data is in memory and is lost on restart.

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

## 5. Replace the placeholder art

The images in `app/static/assets/` are drawn by `scripts/make_placeholder_assets.py`. Generate real ones with Google Flow / Gemini, **keep the same file names and folders**, then rerun `upload_assets.py`.

| File | Size | Suggested prompt idea |
|---|---|---|
| `map/village.png` | 960×640 | top-down cozy village, grass, dirt roads crossing in a central plaza, pond, trees, no buildings, no text |
| `locations/*.png` | 128×128, transparent | top-down pixel-art bakery / cafe / library / cottage / fountain plaza |
| `npcs/*.png` | 48×64, transparent | pixel-art character sprite: baker woman, cheerful man, quiet librarian, player |

## 6. Deploy to App Engine

Install the Google Cloud CLI (https://cloud.google.com/sdk/docs/install), then:
```powershell
gcloud auth login
gcloud config set project <project-id>
```
Edit `app.yaml` (`GCP_PROJECT`, `GCS_BUCKET`) and add a `SECRET_KEY` (see note in `app.yaml`), then:
```powershell
gcloud app deploy
```
On App Engine no key file is needed: the default service account is used. Set a budget alert first (Billing → Budgets & alerts, e.g. $5).

## Next stages (from the design doc)
- `DialogueService` + `LLMProvider` (Mock / Claude / OpenAI / Gemini) → `/api/chat`
- NPC picks an action from the fixed list as JSON; Python validates and applies it
- memories, schedules, gossip, parties (`memories`, `dialogue_log`, `events` collections)
