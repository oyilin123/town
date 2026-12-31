# Firestore schema

Firestore is a NoSQL **document** database: data lives in *collections*, each holding *documents* (JSON-like key/value maps). There are no JOINs, so documents refer to each other by id.

Image files are **not** stored in Firestore. They live in a Cloud Storage bucket; Firestore only stores their URL (`image_url`, `avatar_url`, `background_url`).

## Implemented now (baseline)

| Collection | Document id | Fields |
|---|---|---|
| `users` | username | `username`, `password_hash` (salted hash), `display_name`, `current_location` (→ locations id), `created_at`, and the save: `needs`, `clock`, `moods`, `notes`, `busy`, `saved_at`, `points`, **`world`** (everything that differs from the starting town, as zlib-compressed JSON: `app/repository/packing.py`) |
| `locations` | e.g. `bakery` | `id`, `name`, `description`, **`image_url`**, `x`, `y`, `width`, `height` (position on the 960×640 map) |
| `npcs` | e.g. `alice` | `id`, `name`, `occupation`, `personality`, `mood` (-100..100), `current_location` (→ locations id), **`avatar_url`**, `schedule` (map `"HH:MM"` → location id) |
| `relationships` | `<from>__<to>` | `from_id`, `to_id` (NPC id or `player:<username>`), `affinity` (-100..100) |
| `settings` | `map` | **`background_url`**, **`player_avatar_url`**, `width`, `height` |

## Planned for the next stages (from the design doc)

| Collection | Fields | Used for |
|---|---|---|
| `memories` | `npc_id`, `content`, `about` (player/NPC id), `importance`, `created_at` | recent memories that go into the LLM prompt |
| `dialogue_log` | `username`, `npc_id`, `player_text`, `reply`, `action`, `target`, `mood_delta`, `model`, `latency_ms`, `tokens`, `created_at` | history + Performance Estimate data |
| `events` | `type` (`party`/`gossip`), `host_id`, `location_id`, `time`, `participants` | parties and gossip |

Action list (fixed, validated in Python): `talk`, `move`, `gift`, `invite_party`, `hold_grudge`, `ignore`.

## Why Firestore (NoSQL) and not SQL here
- Each NPC is naturally one self-contained document (personality, mood, schedule as a nested map), and the game reads it whole — no JOINs needed.
- Schema changes are cheap while the design is still moving (adding a field needs no migration).
- Serverless, free tier, and works with App Engine without managing a database server.
- Trade-off: no JOINs or multi-table SQL queries; relationships are stored as their own documents with composite ids, and anything needing aggregation has to be done in Python.
